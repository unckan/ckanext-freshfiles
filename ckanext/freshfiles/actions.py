from urllib.parse import parse_qsl, urlsplit, urlunsplit

from ckan import model
from ckan.plugins import toolkit as tk

from ckanext.freshfiles import sync
from ckanext.freshfiles.fetch import FetchError, check_url
from ckanext.freshfiles.model import FreshFileCheck, FreshFileSource, forget, now


def public_url(url):
    """The source without query string or fragment: tokens usually live there."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def masked_url(url):
    """The source with the values of its query string hidden."""
    parts = urlsplit(url)
    query = "&".join(f"{name}=***" for name, _value in parse_qsl(parts.query, keep_blank_values=True))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


def dictize(source, with_url=True):
    """Never includes secrets: no header values, no query string values."""
    iso = lambda value: value.isoformat() if value else None  # noqa: E731
    data = {
        "resource_id": source.resource_id,
        "source": public_url(source.source_url),
        "header_names": sorted(source.headers or {}),
        "frequency": source.frequency,
        "latest_status": source.latest_status,
        "latest_error": source.latest_error,
        "last_checked": iso(source.last_checked),
        "last_changed": iso(source.last_changed),
        "next_check": iso(source.next_check),
    }
    if with_url:
        data["source_url"] = masked_url(source.source_url)
    return data


def parse_headers(value):
    """Accept a dict or text with one ``Name: value`` per line."""
    if isinstance(value, dict):
        items = value.items()
    else:
        items = []
        for line in str(value).splitlines():
            if not line.strip():
                continue
            name, separator, content = line.partition(":")
            if not separator:
                raise ValueError(line)
            items.append((name, content))
    headers = {}
    for name, content in items:
        name, content = str(name).strip(), str(content).strip()
        if not name or not content or any(char in name + content for char in "\r\n") or " " in name:
            raise ValueError(name)
        headers[name] = content
    return headers


def _get(resource_id):
    source = FreshFileSource.get(resource_id)
    if source is None:
        raise tk.ObjectNotFound(tk._("This resource has no source"))
    return source


@tk.side_effect_free
def freshfiles_source_show(context, data_dict):
    """Show the source of a resource. Header values are never returned.

    :param resource_id: id of the resource
    """
    tk.check_access("freshfiles_source_show", context, data_dict)
    return dictize(_get(data_dict["resource_id"]))


def _validate(data_dict):
    """Clean values of a save, or ValidationError with every problem found."""
    source_url = (data_dict.get("source_url") or "").strip()
    frequency = data_dict.get("frequency")
    errors = {}
    try:
        check_url(source_url)
    except FetchError as exc:
        errors["source_url"] = [tk._(str(exc))]
    if frequency not in sync.FREQUENCIES:
        errors["frequency"] = [tk._("Choose daily, weekly or monthly")]
    headers = None
    if data_dict.get("headers"):
        try:
            headers = parse_headers(data_dict["headers"])
        except ValueError:
            errors["headers"] = [tk._("Write one header per line, as Name: value")]
    if errors:
        raise tk.ValidationError(errors)
    return source_url, frequency, headers


def freshfiles_source_save(context, data_dict):
    """Create or update the source of a resource.

    :param resource_id: id of the resource
    :param source_url: URL to download the file from; kept private. The
        values of its query string are never returned: send the masked URL
        back (as ``freshfiles_source_show`` gives it) to keep the stored one.
    :param frequency: ``daily``, ``weekly`` or ``monthly``
    :param headers: (optional) private request headers, as a dict or as text
        with one ``Name: value`` per line. Omit it to keep the stored ones.
    :param clear_headers: (optional) remove the stored headers
    """
    tk.check_access("freshfiles_source_save", context, data_dict)
    resource_id = data_dict["resource_id"]
    source = FreshFileSource.get(resource_id)
    if source is not None and (data_dict.get("source_url") or "").strip() == masked_url(source.source_url):
        # the form came back with the masked URL: the editor did not change it
        data_dict = dict(data_dict, source_url=source.source_url)
    source_url, frequency, headers = _validate(data_dict)

    if source is None:
        source = FreshFileSource(resource_id=resource_id)
        model.Session.add(source)
    if source.source_url != source_url:
        # a new origin is due right away
        source.next_check = None
    source.source_url = source_url
    source.frequency = frequency
    user = model.User.get(context.get("user") or "")
    if user is not None:
        source.user_id = user.id
    if tk.asbool(data_dict.get("clear_headers")):
        source.headers = None
    if headers is not None:
        source.headers = headers
    source.modified = now()
    model.Session.commit()
    return dictize(source)


def freshfiles_source_delete(context, data_dict):
    """Stop refreshing a resource and delete the history of its checks.
    Its current file stays as it is.

    :param resource_id: id of the resource
    """
    tk.check_access("freshfiles_source_delete", context, data_dict)
    forget(_get(data_dict["resource_id"]).resource_id)
    model.Session.commit()


def freshfiles_source_check(context, data_dict):
    """Check the source now and update the resource if it changed.

    :param resource_id: id of the resource
    """
    tk.check_access("freshfiles_source_check", context, data_dict)
    resource_id = data_dict["resource_id"]
    _get(resource_id)
    sync.check(resource_id)
    return dictize(_get(resource_id))


@tk.side_effect_free
def freshfiles_source_list(context, data_dict):
    """List every source with its status (sysadmins only).

    The full source URL is left out: only its address without query string.
    """
    tk.check_access("freshfiles_source_list", context, data_dict)
    rows = (
        model.Session.query(FreshFileSource, model.Resource, model.Package)
        .outerjoin(model.Resource, model.Resource.id == FreshFileSource.resource_id)
        .outerjoin(model.Package, model.Package.id == model.Resource.package_id)
        .order_by(FreshFileSource.last_checked.desc().nullsfirst())
    )
    result = []
    for source, resource, package in rows:
        item = dictize(source, with_url=False)
        item["resource_name"] = (resource.name or resource.id) if resource else None
        item["package_name"] = package.name if package else None
        item["package_title"] = (package.title or package.name) if package else None
        result.append(item)
    # errors first
    result.sort(key=lambda item: item["latest_status"] != "error")
    return result


@tk.side_effect_free
def freshfiles_check_list(context, data_dict):
    """List the checks made for a resource, newest first.

    :param resource_id: id of the resource
    :param limit: (optional) how many to return. Default: 20
    """
    tk.check_access("freshfiles_check_list", context, data_dict)
    limit = tk.asint(data_dict.get("limit") or 20)
    return [
        {"checked_at": check.checked_at.isoformat(), "status": check.status, "error": check.error}
        for check in FreshFileCheck.latest(data_dict["resource_id"], limit)
    ]


def get_actions():
    return {
        "freshfiles_source_show": freshfiles_source_show,
        "freshfiles_source_save": freshfiles_source_save,
        "freshfiles_source_delete": freshfiles_source_delete,
        "freshfiles_source_check": freshfiles_source_check,
        "freshfiles_source_list": freshfiles_source_list,
        "freshfiles_check_list": freshfiles_check_list,
    }
