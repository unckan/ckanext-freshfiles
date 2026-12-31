from flask import Blueprint

from ckan.common import current_user, request
from ckan.plugins import toolkit as tk

from ckanext.freshfiles import sync


freshfiles = Blueprint("freshfiles", __name__)


def _context():
    return {"user": current_user.name, "auth_user_obj": current_user}


def _flash_outcome(source):
    if source["latest_status"] == sync.ERROR:
        tk.h.flash_error(tk._("The check failed: {error}").format(error=source["latest_error"]))
    elif source["latest_status"] == sync.UPDATED:
        tk.h.flash_success(tk._("The source had changes and the file was updated."))
    else:
        tk.h.flash_success(tk._("The source has no changes. The file was left as it is."))


def _load(id, resource_id):
    """Dataset and resource, or 404. Same answer for missing and forbidden,
    so the page does not reveal private datasets."""
    try:
        pkg_dict = tk.get_action("package_show")(_context(), {"id": id})
        res = tk.get_action("resource_show")(_context(), {"id": resource_id})
        tk.check_access("freshfiles_source_show", _context(), {"resource_id": resource_id})
    except (tk.ObjectNotFound, tk.NotAuthorized):
        return tk.abort(404, tk._("Resource not found"))
    if res["package_id"] != pkg_dict["id"]:
        return tk.abort(404, tk._("Resource not found"))
    return pkg_dict, res


def _post(resource_id):
    """Run the operation of the form. Returns (typed values, errors)."""
    data_dict = {"resource_id": resource_id}
    operation = request.form.get("operation")
    form = None
    try:
        if operation == "delete":
            tk.get_action("freshfiles_source_delete")(_context(), data_dict)
            tk.h.flash_success(tk._("Automatic updates were turned off. The current file was kept."))
        elif operation == "check":
            _flash_outcome(tk.get_action("freshfiles_source_check")(_context(), data_dict))
        else:
            form = {key: request.form.get(key) for key in ("source_url", "frequency", "headers", "clear_headers")}
            tk.get_action("freshfiles_source_save")(_context(), dict(form, **data_dict))
            tk.h.flash_success(tk._("Saved. The source will be checked on the next scheduled run."))
    except tk.ValidationError as exc:
        return form, exc.error_dict
    except tk.ObjectNotFound:
        pass
    return form, {}


@freshfiles.route("/dataset/<id>/resource/<resource_id>/freshfiles", methods=["GET", "POST"])
def resource(id, resource_id):
    pkg_dict, res = _load(id, resource_id)
    form, errors = None, {}
    if request.method == "POST":
        form, errors = _post(resource_id)
        if not errors:
            return tk.redirect_to("freshfiles.resource", id=pkg_dict["name"], resource_id=resource_id)

    try:
        source = tk.get_action("freshfiles_source_show")(_context(), {"resource_id": resource_id})
    except tk.ObjectNotFound:
        source = None
    checks = tk.get_action("freshfiles_check_list")(_context(), {"resource_id": resource_id, "limit": 10})
    return tk.render("freshfiles/resource.html", {
        "pkg_dict": pkg_dict, "pkg": pkg_dict, "resource": res, "dataset_type": pkg_dict["type"],
        "source": source, "checks": checks, "data": form or source or {}, "errors": errors,
        # without a source the form is only shown when the editor asks for it
        "show_form": bool(source or errors or request.args.get("setup")),
    })


@freshfiles.route("/ckan-admin/freshfiles")
def admin():
    try:
        sources = tk.get_action("freshfiles_source_list")(_context(), {})
    except tk.NotAuthorized:
        return tk.abort(403, tk._("Need to be system administrator to administer"))
    return tk.render("freshfiles/admin.html", {"sources": sources})
