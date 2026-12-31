import json

import pytest

from ckan.plugins import toolkit as tk
from ckan.tests import factories, helpers

from ckanext.freshfiles.actions import parse_headers


URL = "https://example.org/report.csv?token=SECRET-TOKEN"


def call(action, user=None, **data):
    context = {"user": user["name"] if user else "", "ignore_auth": False}
    return helpers.call_action(action, context, **data)


@pytest.fixture
def setup():
    """An organization with an editor and a member, and a private dataset with one resource."""
    editor, member, outsider = factories.User(), factories.User(), factories.User()
    org = factories.Organization(users=[
        {"name": editor["name"], "capacity": "editor"},
        {"name": member["name"], "capacity": "member"},
    ])
    dataset = factories.Dataset(owner_org=org["id"], private=True)
    resource = factories.Resource(package_id=dataset["id"], format="CSV")
    return {"editor": editor, "member": member, "outsider": outsider, "dataset": dataset, "resource": resource}


@pytest.mark.usefixtures("with_plugins", "clean_db")
@pytest.mark.ckan_config("ckanext.freshfiles.allowed_origins", "https://example.org")
class TestActions:
    def save(self, setup, user="editor", **extra):
        data = dict(resource_id=setup["resource"]["id"], source_url=URL, frequency="weekly", **extra)
        return call("freshfiles_source_save", setup[user], **data)

    def test_editor_saves_and_reads(self, setup):
        saved = self.save(setup, headers="Authorization: Bearer SECRET-HEADER")
        assert saved["source_url"] == "https://example.org/report.csv?token=***"
        assert saved["source"] == "https://example.org/report.csv"
        assert saved["header_names"] == ["Authorization"]
        assert saved["latest_status"] is None
        shown = call("freshfiles_source_show", setup["editor"], resource_id=setup["resource"]["id"])
        assert shown == saved
        assert "SECRET" not in json.dumps(shown)

    def test_saving_the_masked_url_keeps_the_real_one(self, setup):
        from ckanext.freshfiles.model import FreshFileSource
        masked = self.save(setup)["source_url"]
        again = call("freshfiles_source_save", setup["editor"], resource_id=setup["resource"]["id"],
                     source_url=masked, frequency="daily")
        assert again["frequency"] == "daily"
        assert FreshFileSource.get(setup["resource"]["id"]).source_url == URL
        # a different URL replaces it
        call("freshfiles_source_save", setup["editor"], resource_id=setup["resource"]["id"],
             source_url="https://example.org/other.csv?token=NEW", frequency="daily")
        assert FreshFileSource.get(setup["resource"]["id"]).source_url == "https://example.org/other.csv?token=NEW"

    @pytest.mark.parametrize("who", ["member", "outsider", None])
    @pytest.mark.parametrize("action", [
        "freshfiles_source_show", "freshfiles_source_save", "freshfiles_source_delete", "freshfiles_source_check",
        "freshfiles_check_list",
    ])
    def test_only_editors(self, setup, who, action):
        self.save(setup)
        user = setup[who] if who else None
        with pytest.raises((tk.NotAuthorized, tk.ObjectNotFound)):
            call(action, user, resource_id=setup["resource"]["id"], source_url=URL, frequency="daily")

    def test_the_source_is_not_part_of_the_resource(self, setup):
        self.save(setup, headers="X-Key: SECRET-HEADER")
        sysadmin = factories.Sysadmin()
        for data in (
            call("resource_show", sysadmin, id=setup["resource"]["id"]),
            call("package_show", sysadmin, id=setup["dataset"]["id"]),
            call("package_search", sysadmin, q="*:*", include_private=True),
        ):
            dumped = json.dumps(data)
            assert "SECRET" not in dumped
            assert "example.org/report.csv" not in dumped

    def test_headers_are_kept_unless_replaced_or_cleared(self, setup):
        self.save(setup, headers={"X-Key": "one"})
        assert self.save(setup)["header_names"] == ["X-Key"]
        assert self.save(setup, headers="X-Other: two")["header_names"] == ["X-Other"]
        assert self.save(setup, clear_headers="true")["header_names"] == []

    def test_validation(self, setup):
        resource_id = setup["resource"]["id"]
        with pytest.raises(tk.ValidationError) as error:
            call("freshfiles_source_save", setup["editor"], resource_id=resource_id,
                 source_url="https://not-allowed.example.com/x.csv", frequency="hourly", headers="no separator")
        assert set(error.value.error_dict) == {"source_url", "frequency", "headers"}
        with pytest.raises(tk.ObjectNotFound):
            call("freshfiles_source_show", setup["editor"], resource_id=resource_id)

    def test_delete(self, setup):
        self.save(setup)
        call("freshfiles_source_delete", setup["editor"], resource_id=setup["resource"]["id"])
        with pytest.raises(tk.ObjectNotFound):
            call("freshfiles_source_show", setup["editor"], resource_id=setup["resource"]["id"])

    def test_list_is_for_sysadmins_and_hides_secrets(self, setup):
        self.save(setup, headers="X-Key: SECRET-HEADER")
        with pytest.raises(tk.NotAuthorized):
            call("freshfiles_source_list", setup["editor"])
        listed = call("freshfiles_source_list", factories.Sysadmin())
        assert len(listed) == 1
        assert listed[0]["source"] == "https://example.org/report.csv"
        assert listed[0]["package_name"] == setup["dataset"]["name"]
        assert "SECRET" not in json.dumps(listed)


@pytest.mark.usefixtures("with_plugins", "clean_db", "storage")
def test_check_action(source_server):
    sysadmin = factories.Sysadmin()
    resource = factories.Resource(format="CSV")
    call("freshfiles_source_save", sysadmin, resource_id=resource["id"], source_url=source_server.url, frequency="daily")
    assert call("freshfiles_source_check", sysadmin, resource_id=resource["id"])["latest_status"] == "updated"
    assert call("freshfiles_source_check", sysadmin, resource_id=resource["id"])["latest_status"] == "unchanged"

    checks = call("freshfiles_check_list", sysadmin, resource_id=resource["id"])
    assert [check["status"] for check in checks] == ["unchanged", "updated"]
    assert len(call("freshfiles_check_list", sysadmin, resource_id=resource["id"], limit=1)) == 1

    call("freshfiles_source_delete", sysadmin, resource_id=resource["id"])
    assert call("freshfiles_check_list", sysadmin, resource_id=resource["id"]) == []


def test_masked_url():
    from ckanext.freshfiles.actions import masked_url
    assert masked_url("https://h/p.csv?token=abc&id=3#x") == "https://h/p.csv?token=***&id=***"
    assert masked_url("https://h/p.csv") == "https://h/p.csv"


def test_parse_headers():
    assert parse_headers("Authorization: Bearer a:b\n\n X-Key :  v ") == {"Authorization": "Bearer a:b", "X-Key": "v"}
    assert parse_headers({"X-Key": "v"}) == {"X-Key": "v"}
    for bad in ("no separator", "Name:", ": value", "Bad Name: v", {"X": "a\r\nInjected: 1"}):
        with pytest.raises(ValueError):
            parse_headers(bad)
