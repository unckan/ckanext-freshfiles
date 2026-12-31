import pytest

from ckan.plugins import toolkit as tk
from ckan.tests import factories, helpers

from ckanext.freshfiles.model import FreshFileSource


@pytest.fixture
def setup():
    editor, member = factories.UserWithToken(), factories.UserWithToken()
    sysadmin = factories.SysadminWithToken()
    org = factories.Organization(users=[
        {"name": editor["name"], "capacity": "editor"},
        {"name": member["name"], "capacity": "member"},
    ])
    dataset = factories.Dataset(owner_org=org["id"], private=True)
    resource = factories.Resource(package_id=dataset["id"], format="CSV")
    url = tk.url_for("freshfiles.resource", id=dataset["name"], resource_id=resource["id"])
    return {"editor": editor, "member": member, "sysadmin": sysadmin, "dataset": dataset, "resource": resource,
            "url": url}


def auth(user):
    return {"Authorization": user["token"]}


@pytest.mark.usefixtures("with_plugins", "clean_db", "storage")
class TestResourceTab:
    def test_tab_is_on_the_resource_edit_page(self, app, setup):
        edit = tk.url_for("dataset_resource.edit", id=setup["dataset"]["name"], resource_id=setup["resource"]["id"])
        response = app.get(edit, headers=auth(setup["editor"]))
        assert response.status_code == 200
        assert setup["url"] in response.body

    def test_tab_is_not_on_the_public_resource_page(self, app):
        resource = factories.Resource(format="CSV")
        page = tk.url_for("dataset_resource.read", id=resource["package_id"], resource_id=resource["id"])
        response = app.get(page)
        assert response.status_code == 200
        assert "/freshfiles" not in response.body

    def test_only_editors_open_it(self, app, setup):
        assert app.get(setup["url"], headers=auth(setup["editor"])).status_code == 200
        assert app.get(setup["url"], headers=auth(setup["member"])).status_code == 404
        assert app.get(setup["url"]).status_code == 404
        assert app.post(setup["url"], headers=auth(setup["member"]),
                        data={"source_url": "https://example.org/x.csv", "frequency": "daily"}).status_code == 404
        assert FreshFileSource.get(setup["resource"]["id"]) is None

    def test_save_check_and_turn_off(self, app, setup, source_server):
        headers = auth(setup["editor"])
        response = app.post(setup["url"], headers=headers, data={
            "operation": "save", "source_url": source_server.url, "frequency": "daily",
            "headers": "Authorization: Bearer SECRET-HEADER",
        })
        assert response.status_code == 200
        assert "Not checked yet" in response.body
        # once saved, no secret comes back: neither the token of the URL nor the header values
        assert "SECRET" not in response.body
        assert "report.csv?token=***" in response.body
        assert "Authorization" in response.body

        # The page shows the outcome from the stored status (flash messages
        # depend on a browser session, which token requests do not have).
        response = app.post(setup["url"], headers=headers, data={"operation": "check"})
        assert ">Updated<" in response.body
        assert FreshFileSource.get(setup["resource"]["id"]).latest_status == "updated"

        response = app.post(setup["url"], headers=headers, data={"operation": "check"})
        assert ">No changes<" in response.body

        source_server.status = 404
        response = app.post(setup["url"], headers=headers, data={"operation": "check"})
        assert ">Error<" in response.body
        assert "HTTP 404" in response.body
        # the three checks are listed, newest first
        history = response.body.split("data-freshfiles-checks")[1]
        assert history.index(">Error<") < history.index(">No changes<") < history.index(">Updated<")

        response = app.post(setup["url"], headers=headers, data={"operation": "delete"})
        assert response.status_code == 200
        assert "data-freshfiles-status" not in response.body
        assert FreshFileSource.get(setup["resource"]["id"]) is None

    def test_form_errors_keep_what_was_typed(self, app, setup):
        response = app.post(setup["url"], headers=auth(setup["editor"]), data={
            "operation": "save", "source_url": "http://127.0.0.1/typed.csv", "frequency": "daily",
        })
        assert response.status_code == 200
        assert "http://127.0.0.1/typed.csv" in response.body
        assert "Internal addresses" in response.body
        assert FreshFileSource.get(setup["resource"]["id"]) is None


@pytest.mark.usefixtures("with_plugins", "clean_db", "storage")
class TestAdmin:
    def test_sysadmin_sees_every_source_without_secrets(self, app, setup, source_server):
        url = tk.url_for("freshfiles.admin")
        response = app.get(url, headers=auth(setup["sysadmin"]))
        assert "No resource has automatic updates yet" in response.body

        app.post(setup["url"], headers=auth(setup["editor"]), data={
            "operation": "save", "source_url": source_server.url, "frequency": "weekly", "headers": "X-Key: SECRET-HEADER",
        })
        source_server.status = 500
        app.post(setup["url"], headers=auth(setup["editor"]), data={"operation": "check"})

        response = app.get(url, headers=auth(setup["sysadmin"]))
        assert response.status_code == 200
        assert setup["url"] in response.body
        assert source_server.origin + "/report.csv" in response.body
        assert "HTTP 500" in response.body
        assert "SECRET" not in response.body

    def test_others_do_not(self, app, setup):
        url = tk.url_for("freshfiles.admin")
        assert app.get(url, headers=auth(setup["editor"])).status_code == 403
        assert app.get(url, follow_redirects=False).status_code in (302, 403)

    def test_allowed_sites_are_edited_in_the_admin_config(self, app, setup, ckan_config):
        option = "ckanext.freshfiles.allowed_origins"
        response = app.get(tk.url_for("admin.config"), headers=auth(setup["sysadmin"]))
        assert 'name="%s"' % option in response.body
        assert 'value="ALL"' in response.body

        context = {"user": setup["sysadmin"]["name"]}
        helpers.call_action("config_option_update", context, **{option: "HTTP://10.0.0.5/ all"})
        assert tk.config[option] == "http://10.0.0.5 ALL"
        response = app.get(tk.url_for("admin.config"), headers=auth(setup["sysadmin"]))
        assert 'value="http://10.0.0.5 ALL"' in response.body

        with pytest.raises(tk.ValidationError):
            helpers.call_action("config_option_update", context, **{option: "example.org"})

    def test_tab_in_the_admin_area(self, app, setup):
        response = app.get(tk.url_for("admin.index"), headers=auth(setup["sysadmin"]))
        assert tk.url_for("freshfiles.admin") in response.body
