from ckan.plugins import toolkit as tk


def _editor(context, data_dict):
    """Whoever can edit the resource can manage its source."""
    resource_id = tk.get_or_bust(data_dict or {}, "resource_id")
    try:
        tk.check_access("resource_update", dict(context), {"id": resource_id})
    except tk.NotAuthorized:
        return {"success": False, "msg": tk._("Only editors of the resource can manage its source")}
    return {"success": True}


def freshfiles_source_show(context, data_dict):
    return _editor(context, data_dict)


def freshfiles_source_save(context, data_dict):
    return _editor(context, data_dict)


def freshfiles_source_delete(context, data_dict):
    return _editor(context, data_dict)


def freshfiles_source_check(context, data_dict):
    return _editor(context, data_dict)


def freshfiles_check_list(context, data_dict):
    return _editor(context, data_dict)


def freshfiles_source_list(context, data_dict):
    # sysadmins only
    return {"success": False}


def get_auth_functions():
    return {
        "freshfiles_source_show": freshfiles_source_show,
        "freshfiles_source_save": freshfiles_source_save,
        "freshfiles_source_delete": freshfiles_source_delete,
        "freshfiles_source_check": freshfiles_source_check,
        "freshfiles_source_list": freshfiles_source_list,
        "freshfiles_check_list": freshfiles_check_list,
    }
