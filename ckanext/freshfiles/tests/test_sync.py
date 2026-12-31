import pytest

from ckan import model
from ckan.plugins import toolkit as tk
from ckan.tests import factories, helpers

from ckanext.freshfiles import sync
from ckanext.freshfiles.model import FreshFileCheck, FreshFileSource


def save(resource, server, **extra):
    data = dict(resource_id=resource["id"], source_url=server.url, frequency="weekly", **extra)
    return helpers.call_action("freshfiles_source_save", **data)


def stored_bytes(app, resource_id):
    """The file as a visitor downloads it: works with any storage backend."""
    resource = helpers.call_action("resource_show", id=resource_id)
    url = tk.url_for("dataset_resource.download", id=resource["package_id"], resource_id=resource_id)
    response = app.get(url)
    assert response.status_code == 200
    return response.get_data()


@pytest.mark.usefixtures("with_plugins", "clean_db", "storage")
class TestCheck:
    def test_first_check_turns_a_link_into_an_upload(self, app, source_server):
        resource = factories.Resource(url="https://example.org/old.csv", format="CSV")
        save(resource, source_server)

        assert sync.check(resource["id"]) == sync.UPDATED

        updated = helpers.call_action("resource_show", id=resource["id"])
        assert updated["url_type"] == "upload"
        assert updated["url"].endswith("/download/report.csv")
        assert stored_bytes(app, resource["id"]) == source_server.body
        source = FreshFileSource.get(resource["id"])
        assert (source.latest_status, source.latest_error) == ("updated", None)
        assert source.last_changed and source.next_check > source.last_checked

    def test_unchanged_source_does_not_touch_the_resource(self, source_server):
        resource = factories.Resource(format="CSV")
        save(resource, source_server)
        sync.check(resource["id"])
        before = helpers.call_action("resource_show", id=resource["id"])
        changed_at = FreshFileSource.get(resource["id"]).last_changed

        assert sync.check(resource["id"]) == sync.UNCHANGED

        after = helpers.call_action("resource_show", id=resource["id"])
        assert after["last_modified"] == before["last_modified"]
        assert after["metadata_modified"] == before["metadata_modified"]
        assert FreshFileSource.get(resource["id"]).last_changed == changed_at

    def test_changed_source_replaces_the_file_and_keeps_its_name(self, app, source_server):
        resource = factories.Resource(format="CSV")
        save(resource, source_server)
        sync.check(resource["id"])
        before = helpers.call_action("resource_show", id=resource["id"])

        source_server.body = b"a,b\n3,4\n5,6\n"
        assert sync.check(resource["id"]) == sync.UPDATED

        after = helpers.call_action("resource_show", id=resource["id"])
        assert after["url"] == before["url"]
        assert after["last_modified"] != before["last_modified"]
        assert stored_bytes(app, resource["id"]) == source_server.body

    def test_error_keeps_the_file_and_is_recorded_without_secrets(self, app, source_server):
        resource = factories.Resource(format="CSV")
        save(resource, source_server, headers="Authorization: Bearer SECRET-HEADER")
        sync.check(resource["id"])
        good = source_server.body

        source_server.status = 500
        source_server.body = b"oops"
        assert sync.check(resource["id"]) == sync.ERROR

        source = FreshFileSource.get(resource["id"])
        assert source.latest_status == "error"
        assert "500" in source.latest_error
        assert "SECRET" not in source.latest_error
        assert source.next_check > source.last_checked
        assert stored_bytes(app, resource["id"]) == good

        # and it recovers on its own
        source_server.status = 200
        source_server.body = good
        assert sync.check(resource["id"]) == sync.UNCHANGED
        assert FreshFileSource.get(resource["id"]).latest_error is None

    def test_every_check_is_kept_in_the_history(self, source_server):
        resource = factories.Resource(format="CSV")
        save(resource, source_server)
        sync.check(resource["id"])
        sync.check(resource["id"])
        source_server.status = 500
        sync.check(resource["id"])

        checks = FreshFileCheck.latest(resource["id"])
        assert [check.status for check in checks] == ["error", "unchanged", "updated"]
        assert "500" in checks[0].error
        assert checks[1].error is None
        assert checks[0].checked_at == FreshFileSource.get(resource["id"]).last_checked

    def test_history_keeps_only_the_newest_checks(self, source_server, monkeypatch):
        monkeypatch.setattr(sync, "HISTORY_SIZE", 2)
        resource = factories.Resource(format="CSV")
        save(resource, source_server)
        for _ in range(4):
            sync.check(resource["id"])
        assert [check.status for check in FreshFileCheck.latest(resource["id"])] == ["unchanged", "unchanged"]

    def test_update_is_recorded_as_the_editor_who_configured_it(self, source_server):
        editor = factories.User()
        resource = factories.Resource(format="CSV")
        helpers.call_action("freshfiles_source_save", {"user": editor["name"]}, resource_id=resource["id"],
                            source_url=source_server.url, frequency="daily")
        assert FreshFileSource.get(resource["id"]).user_id == editor["id"]
        assert sync.update_context(editor["id"])["user"] == editor["name"]
        site_user = helpers.call_action("get_site_user")["name"]
        assert sync.update_context(None)["user"] == site_user
        assert sync.update_context("deleted-account")["user"] == site_user
        assert sync.check(resource["id"]) == sync.UPDATED

    def test_private_headers_are_sent(self, source_server):
        resource = factories.Resource(format="CSV")
        save(resource, source_server, headers="Authorization: Bearer SECRET-HEADER\nX-Api-Key: abc")
        sync.check(resource["id"])
        sent = source_server.requests[-1]["headers"]
        assert sent["Authorization"] == "Bearer SECRET-HEADER"
        assert sent["X-Api-Key"] == "abc"

    def test_deleted_resource_forgets_its_source(self, source_server):
        resource = factories.Resource(format="CSV")
        save(resource, source_server)
        sync.check(resource["id"])
        helpers.call_action("resource_delete", id=resource["id"])
        assert FreshFileSource.get(resource["id"]) is None
        assert FreshFileCheck.latest(resource["id"]) == []

    def test_source_of_a_missing_resource_is_removed(self, source_server):
        model.Session.add(FreshFileSource(resource_id="gone", source_url=source_server.url, frequency="daily"))
        model.Session.commit()
        assert sync.check("gone") == sync.REMOVED
        assert FreshFileSource.get("gone") is None

    def test_due(self, source_server):
        first = factories.Resource(format="CSV")
        second = factories.Resource(format="CSV")
        save(first, source_server)
        save(second, source_server)
        assert set(sync.due_ids()) == {first["id"], second["id"]}
        sync.check(first["id"])
        assert sync.due_ids() == [second["id"]]
        assert set(sync.due_ids(everything=True)) == {first["id"], second["id"]}

    def test_changing_the_url_makes_it_due_again(self, source_server):
        resource = factories.Resource(format="CSV")
        save(resource, source_server)
        sync.check(resource["id"])
        assert sync.due_ids() == []
        helpers.call_action("freshfiles_source_save", resource_id=resource["id"],
                            source_url=source_server.origin + "/other.csv", frequency="daily")
        assert sync.due_ids() == [resource["id"]]

    def test_cli_run(self, cli, source_server):
        resource = factories.Resource(format="CSV")
        save(resource, source_server)
        from ckanext.freshfiles.cli import freshfiles
        result = cli.invoke(freshfiles, ["run"])
        assert result.exit_code == 0, result.output
        assert f"{resource['id']}: updated" in result.output
        result = cli.invoke(freshfiles, ["run"])
        assert "nothing due" in result.output
        result = cli.invoke(freshfiles, ["run", "--all"])
        assert f"{resource['id']}: unchanged" in result.output


def test_filename_for():
    upload = {"url_type": "upload", "url": "http://ckan/dataset/x/resource/y/download/escala.csv", "format": "CSV"}
    assert sync.filename_for(upload, "https://bi.example.org/api/export?id=3") == "escala.csv"
    link = {"url": "https://bi.example.org/old", "format": "CSV"}
    assert sync.filename_for(link, "https://bi.example.org/api/reporte%20mensual.csv?token=1") == "reporte mensual.csv"
    assert sync.filename_for(link, "https://bi.example.org/api/export?id=3") == "export.csv"
    assert sync.filename_for({"format": ""}, "https://bi.example.org/") == "data"


@pytest.mark.usefixtures("with_plugins", "clean_db")
def test_missing_source():
    with pytest.raises(tk.ObjectNotFound):
        sync.check("nothing")
