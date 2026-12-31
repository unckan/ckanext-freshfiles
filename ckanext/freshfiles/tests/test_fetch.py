import io

import pytest

from ckanext.freshfiles.fetch import FetchError, check_url, clean_origins, download


@pytest.mark.usefixtures("with_plugins")
class TestCheckUrl:
    @pytest.mark.parametrize("url", [
        "ftp://example.org/file.csv",
        "file:///etc/passwd",
        "not a url",
        "",
        "https://user:pass@example.org/file.csv",
    ])
    def test_bad_urls(self, url):
        with pytest.raises(FetchError):
            check_url(url)

    @pytest.mark.parametrize("url", [
        "http://127.0.0.1/file.csv",
        "http://localhost:8983/solr",
        "http://10.0.0.5/file.csv",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/file.csv",
    ])
    def test_internal_addresses_are_refused_by_default(self, url):
        with pytest.raises(FetchError):
            check_url(url)

    @pytest.mark.ckan_config("ckanext.freshfiles.allowed_origins", "http://10.0.0.5 https://bi.example.org:8443")
    def test_allowed_origins(self):
        check_url("http://10.0.0.5/file.csv")
        check_url("https://bi.example.org:8443/api/report?output=csv")
        for url in ("https://bi.example.org/x.csv", "http://10.0.0.5:81/x", "https://example.org/x.csv"):
            with pytest.raises(FetchError):
                check_url(url)

    @pytest.mark.ckan_config("ckanext.freshfiles.allowed_origins", "ALL http://10.0.0.5")
    def test_all_plus_a_listed_internal_origin(self, monkeypatch):
        monkeypatch.setattr("socket.getaddrinfo", lambda host, port: [(None, None, None, None, ("93.184.216.34", port))])
        check_url("http://10.0.0.5/file.csv")
        check_url("https://example.org/x.csv")
        monkeypatch.undo()
        with pytest.raises(FetchError):
            check_url("http://10.0.0.6/file.csv")

    @pytest.mark.ckan_config("ckanext.freshfiles.allowed_origins", "not-a-site")
    def test_a_broken_setting_allows_nothing(self):
        with pytest.raises(FetchError):
            check_url("https://example.org/x.csv")

    def test_clean_origins(self):
        assert clean_origins("") == "ALL"
        assert clean_origins(None) == "ALL"
        assert clean_origins(" all  HTTPS://Bi.Example.org/ http://10.0.0.5:8080 all") == \
            "ALL https://bi.example.org http://10.0.0.5:8080"
        for bad in ("example.org", "ftp://example.org", "https://example.org/path", "https://"):
            with pytest.raises(ValueError):
                clean_origins(bad)


@pytest.mark.usefixtures("with_plugins")
class TestDownload:
    def test_download_and_hash(self, source_server):
        target = io.BytesIO()
        digest, size = download(source_server.url, {"X-Key": "k"}, target)
        assert target.getvalue() == source_server.body
        assert size == len(source_server.body)
        assert len(digest) == 64
        assert source_server.requests[0]["headers"]["X-Key"] == "k"

    def test_http_error_does_not_leak_the_url(self, source_server):
        source_server.status = 403
        with pytest.raises(FetchError) as error:
            download(source_server.url, {}, io.BytesIO())
        assert "403" in str(error.value)
        assert "SECRET-TOKEN" not in str(error.value)

    def test_connection_error_does_not_leak_the_url(self, source_server):
        url = source_server.url
        source_server.close()
        with pytest.raises(FetchError) as error:
            download(url, {}, io.BytesIO())
        assert "SECRET-TOKEN" not in str(error.value)

    @pytest.mark.ckan_config("ckanext.freshfiles.max_size_mb", "1")
    def test_size_limit(self, source_server):
        source_server.body = b"x" * (1024 * 1024 + 1)
        with pytest.raises(FetchError):
            download(source_server.url, {}, io.BytesIO())

    def test_empty_file(self, source_server):
        source_server.body = b""
        with pytest.raises(FetchError):
            download(source_server.url, {}, io.BytesIO())

    def test_redirect_inside_the_origin(self, source_server):
        source_server.redirect_to = "/final.csv"
        target = io.BytesIO()
        download(source_server.origin + "/redirect", {"X-Key": "k"}, target)
        assert target.getvalue() == source_server.body
        assert source_server.requests[-1]["path"] == "/final.csv"
        assert source_server.requests[-1]["headers"]["X-Key"] == "k"

    def test_redirect_to_a_site_that_is_not_allowed(self, source_server):
        source_server.redirect_to = "http://169.254.169.254/latest/meta-data"
        with pytest.raises(FetchError):
            download(source_server.origin + "/redirect", {}, io.BytesIO())
