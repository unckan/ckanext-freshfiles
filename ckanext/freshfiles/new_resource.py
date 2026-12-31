"""Automatic update set from the form (or the API call) that creates a resource.

The form of a new resource has three extra fields, ``freshfiles_source_url``,
``freshfiles_frequency`` and ``freshfiles_headers``. They travel with the
rest of the resource to ``resource_create``, where CKAN would store them as
public fields of the resource. So they are taken out before the resource is
saved, kept aside in the context, and stored as its private source once the
resource exists.
"""
import logging
import mimetypes
from urllib.parse import urlsplit

from flask import has_request_context

from ckan.plugins import toolkit as tk

from ckanext.freshfiles import sync
from ckanext.freshfiles.actions import _validate

log = logging.getLogger(__name__)

FIELDS = ("freshfiles_source_url", "freshfiles_frequency", "freshfiles_headers")
PENDING = "freshfiles_pending_source"


def drop_fields(resource):
    for field in FIELDS:
        resource.pop(field, None)


def placeholder_url(package_id):
    """Public URL of the resource until its file is downloaded: the dataset page."""
    return tk.url_for("dataset.read", id=package_id, _external=True, locale="default")


def take_source(context, resource):
    """Move the source out of ``resource`` (the dict about to be saved) into
    ``context``. Raises ValidationError, leaving the dict as it came, if the
    source is not valid."""
    source_url = (resource.get("freshfiles_source_url") or "").strip()
    if not source_url:
        drop_fields(resource)
        return
    source = {
        "source_url": source_url,
        "frequency": resource.get("freshfiles_frequency") or "weekly",
        "headers": resource.get("freshfiles_headers"),
    }
    try:
        _validate(source)
    except tk.ValidationError as exc:
        raise tk.ValidationError({f"freshfiles_{field}": messages for field, messages in exc.error_dict.items()})

    drop_fields(resource)
    if not resource.get("format"):
        # CKAN guesses the format from the public URL, which is not the source
        mimetype, _encoding = mimetypes.guess_type(urlsplit(source_url).path)
        if mimetype:
            resource["format"] = tk.h.unified_resource_format(mimetype)
    # A resource needs a URL. The real one is private, so it gets one that
    # says nothing until the first download replaces it with the file.
    resource["url"] = placeholder_url(resource["package_id"])
    resource["url_type"] = ""
    context[PENDING] = source


def save_source(context, resource):
    """Store the source set aside by ``take_source`` and download the file.

    Never fails: the resource already exists, and a source that cannot be
    downloaded is reported in the Automatic update tab of the resource.
    """
    source = context.pop(PENDING, None)
    if not source:
        return
    data = {key: value for key, value in source.items() if value}
    tk.get_action("freshfiles_source_save")(
        {"user": context.get("user"), "ignore_auth": True}, dict(data, resource_id=resource["id"]),
    )
    try:
        status = sync.check(resource["id"])
    except Exception:
        log.exception("freshfiles: first check of the new resource %s failed", resource["id"])
        status = sync.ERROR
    if has_request_context() and (tk.request.endpoint or "").endswith("resource.new"):
        # the editor used the form: say how the first download went
        if status == sync.UPDATED:
            tk.h.flash_success(tk._("The file was downloaded from the source. It will be updated automatically."))
        else:
            tk.h.flash_error(tk._(
                "The resource was created, but its file could not be downloaded from the source. "
                "See the Automatic update tab of the resource."
            ))
