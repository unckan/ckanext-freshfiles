"""Check a source and replace the resource file when its content changed."""
import datetime
import logging
import os
import tempfile
from urllib.parse import unquote, urlsplit

from werkzeug.datastructures import FileStorage

from ckan import model
from ckan.plugins import toolkit as tk

from ckanext.freshfiles.fetch import FetchError, download
from ckanext.freshfiles.model import FreshFileCheck, FreshFileSource, forget, now


log = logging.getLogger(__name__)

FREQUENCIES = {
    "daily": datetime.timedelta(days=1),
    "weekly": datetime.timedelta(days=7),
    "monthly": datetime.timedelta(days=30),
}

UPDATED = "updated"
UNCHANGED = "unchanged"
ERROR = "error"
REMOVED = "removed"

# checks kept per resource; older ones are deleted
HISTORY_SIZE = 100


def site_context():
    user = tk.get_action("get_site_user")({"ignore_auth": True}, {})["name"]
    return {"user": user, "ignore_auth": True}


def update_context(user_id):
    """Context for replacing the file.

    The change is recorded as made by the editor who configured the source:
    CKAN hides the activity of the site user by default, and a data update
    should be visible. Falls back to the site user if that account is gone.
    """
    user = model.User.get(user_id) if user_id else None
    if user is None or not user.is_active:
        return site_context()
    return {"user": user.name, "ignore_auth": True}


def filename_for(resource, source_url):
    """Keep the name of the current upload; else take it from the source."""
    name = ""
    if resource.get("url_type") == "upload":
        name = os.path.basename(urlsplit(resource.get("url") or "").path)
    if not name:
        name = os.path.basename(unquote(urlsplit(source_url).path))
    name = name or "data"
    extension = (resource.get("format") or "").lower()
    if "." not in name and extension.isalnum():
        name = f"{name}.{extension}"
    return name


def _finish(resource_id, status, error=None, **fields):
    """Record the outcome: one row in the history and the latest values on
    the source. Re-reads the row: the session may have been rolled back."""
    model.Session.rollback()
    source = FreshFileSource.get(resource_id)
    if source is None:
        return status
    source.latest_status = status
    source.latest_error = error
    source.last_checked = now()
    model.Session.add(FreshFileCheck(
        resource_id=resource_id, checked_at=source.last_checked, status=status, error=error,
    ))
    model.Session.flush()
    for old in FreshFileCheck.latest(resource_id)[HISTORY_SIZE:]:
        model.Session.delete(old)
    source.next_check = source.last_checked + FREQUENCIES.get(source.frequency, FREQUENCIES["weekly"])
    for key, value in fields.items():
        setattr(source, key, value)
    model.Session.commit()
    return status


def check(resource_id):
    """Download the source of a resource and upload it if it changed.

    The resource is only touched (and an activity only recorded) when the
    downloaded content differs from the last one we uploaded. Returns the
    resulting status.
    """
    source = FreshFileSource.get(resource_id)
    if source is None:
        raise tk.ObjectNotFound("No source for this resource")
    source_url, headers, previous_hash = source.source_url, source.headers or {}, source.content_hash
    user_id = source.user_id

    try:
        resource = tk.get_action("resource_show")(site_context(), {"id": resource_id})
    except tk.ObjectNotFound:
        forget(resource_id)
        model.Session.commit()
        return REMOVED

    with tempfile.NamedTemporaryFile() as target:
        try:
            content_hash, _size = download(source_url, headers, target)
        except FetchError as exc:
            return _finish(resource_id, ERROR, str(exc))
        except Exception as exc:
            log.exception("freshfiles: unexpected error downloading the source of %s", resource_id)
            return _finish(resource_id, ERROR, f"Unexpected error ({type(exc).__name__})")

        if content_hash == previous_hash and resource.get("url_type") == "upload":
            return _finish(resource_id, UNCHANGED)

        target.seek(0)
        upload = FileStorage(stream=target, filename=filename_for(resource, source_url))
        try:
            tk.get_action("resource_patch")(update_context(user_id), {"id": resource_id, "upload": upload})
        except tk.ValidationError as exc:
            return _finish(resource_id, ERROR, f"CKAN rejected the file: {exc.error_summary or exc.error_dict}")
        except Exception as exc:
            log.exception("freshfiles: unexpected error updating resource %s", resource_id)
            return _finish(resource_id, ERROR, f"Unexpected error ({type(exc).__name__})")

    return _finish(resource_id, UPDATED, content_hash=content_hash, last_changed=now())


def due_ids(everything=False):
    query = model.Session.query(FreshFileSource.resource_id)
    if not everything:
        query = query.filter((FreshFileSource.next_check.is_(None)) | (FreshFileSource.next_check <= now()))
    return [row[0] for row in query.order_by(FreshFileSource.next_check.asc().nullsfirst())]
