"""Download a source URL to a local file, without trusting it."""
import hashlib
import ipaddress
import socket
from urllib.parse import urljoin, urlsplit

import requests

from ckan.plugins import toolkit as tk


MAX_REDIRECTS = 5
CHUNK = 64 * 1024


class FetchError(Exception):
    """A failure that is safe to store and show.

    The message never includes the source URL or its headers: both may carry
    secrets.
    """


ORIGINS_OPTION = "ckanext.freshfiles.allowed_origins"
ALL = "ALL"


def clean_origins(value):
    """Normalize the allowed origins setting, or ValueError naming the bad item.

    It is a space separated list where each item is ``ALL`` (any public
    site) or an origin as ``scheme://host[:port]``. Empty means ``ALL``.
    """
    items = []
    for item in (value or ALL).split():
        if item.upper() == ALL:
            item = ALL
        else:
            item = item.lower().rstrip("/")
            parts = urlsplit(item)
            if parts.scheme not in ("http", "https") or not parts.hostname or item != origin(item):
                raise ValueError(item)
        if item not in items:
            items.append(item)
    return " ".join(items)


def allowed_origins():
    """Returns ``(any public site is allowed, origins allowed by name)``."""
    try:
        items = clean_origins(tk.config.get(ORIGINS_OPTION)).split()
    except ValueError:
        # a broken setting allows nothing
        return False, []
    return ALL in items, [item for item in items if item != ALL]


def max_bytes():
    megabytes = tk.config.get("ckanext.freshfiles.max_size_mb") or tk.config.get("ckan.max_resource_size") or 10
    return int(megabytes) * 1024 * 1024


def origin(url):
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}".lower()


def check_url(url):
    """Raise FetchError unless the server may fetch this URL.

    An origin listed in ``ckanext.freshfiles.allowed_origins`` is always
    accepted, also when it is an internal address. With ``ALL`` (the
    default) any other public host is accepted too, but private, loopback
    and link-local addresses are refused, so an editor cannot use the portal
    to reach the internal network.
    """
    try:
        parts = urlsplit(url)
        host = parts.hostname
        port = parts.port
    except ValueError:
        raise FetchError("The URL is not valid")
    if parts.scheme not in ("http", "https") or not host:
        raise FetchError("The URL must start with http:// or https://")
    if parts.username or parts.password:
        raise FetchError("Put credentials in the private headers, not in the URL host")

    any_public_site, origins = allowed_origins()
    if origin(url) in origins:
        return
    if not any_public_site:
        raise FetchError("This site is not in the list of allowed origins")
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, port or 80)}
    except OSError:
        raise FetchError("The host name could not be resolved")
    for address in addresses:
        if not ipaddress.ip_address(address.split("%")[0]).is_global:
            raise FetchError("Internal addresses are only allowed through the list of allowed origins")


def download(url, headers, target):
    """Stream ``url`` into the open binary file ``target``.

    Returns ``(sha256, size)``. Redirects are followed by hand so every hop
    passes ``check_url`` and the private headers never leave the first origin.
    """
    timeout = (10, int(tk.config.get("ckanext.freshfiles.timeout") or 60))
    limit = max_bytes()
    first_origin = origin(url)
    current = url
    for _hop in range(MAX_REDIRECTS + 1):
        check_url(current)
        sent = headers if origin(current) == first_origin else {}
        try:
            response = requests.get(current, headers=sent, stream=True, timeout=timeout, allow_redirects=False)
        except requests.RequestException as exc:
            raise FetchError(f"Could not connect to the source ({type(exc).__name__})")
        with response:
            if response.is_redirect and response.headers.get("Location"):
                current = urljoin(current, response.headers["Location"])
                continue
            if response.status_code != 200:
                raise FetchError(f"The source answered HTTP {response.status_code}")
            digest = hashlib.sha256()
            size = 0
            try:
                for chunk in response.iter_content(CHUNK):
                    size += len(chunk)
                    if size > limit:
                        raise FetchError(f"The file is larger than the {limit // (1024 * 1024)} MB limit")
                    digest.update(chunk)
                    target.write(chunk)
            except requests.RequestException as exc:
                raise FetchError(f"The download was interrupted ({type(exc).__name__})")
            if not size:
                raise FetchError("The source returned an empty file")
            target.flush()
            return digest.hexdigest(), size
    raise FetchError("Too many redirects")
