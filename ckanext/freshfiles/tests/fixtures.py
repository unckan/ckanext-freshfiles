from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

import pytest

import ckan.lib.uploader as uploader


@pytest.fixture
def clean_db(reset_db, migrate_db_for):
    reset_db()
    migrate_db_for("freshfiles")


@pytest.fixture
def storage(ckan_config, monkeypatch, tmp_path):
    """Uploads go to a temporary folder."""
    monkeypatch.setitem(ckan_config, "ckan.storage_path", str(tmp_path))
    monkeypatch.setattr(uploader, "_storage_path", str(tmp_path), raising=False)
    return tmp_path


class FakeSource:
    """A tiny HTTP server standing in for the private origin of a file."""

    def __init__(self):
        self.body = b"a,b\n1,2\n"
        self.status = 200
        self.redirect_to = None
        self.requests = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                fake.requests.append({"path": self.path, "headers": dict(self.headers)})
                if self.path.startswith("/redirect") and fake.redirect_to:
                    self.send_response(302)
                    self.send_header("Location", fake.redirect_to)
                    self.end_headers()
                    return
                self.send_response(fake.status)
                self.send_header("Content-Length", str(len(fake.body)))
                self.end_headers()
                self.wfile.write(fake.body)

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.origin = f"http://127.0.0.1:{self.server.server_port}"
        self.url = self.origin + "/report.csv?token=SECRET-TOKEN"
        Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def source_server(ckan_config, monkeypatch):
    """A running fake source, allowed through the origins list."""
    fake = FakeSource()
    monkeypatch.setitem(ckan_config, "ckanext.freshfiles.allowed_origins", fake.origin)
    yield fake
    fake.close()
