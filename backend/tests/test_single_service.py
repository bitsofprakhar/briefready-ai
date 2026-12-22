"""Single-service mode: FastAPI serves the built React SPA on the same origin as /api.

Used by the Railway deployment (one container, dynamic $PORT). When FRONTEND_DIST_DIR
is unset (local dev / Caddy compose stack) nothing is mounted and behaviour is unchanged.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import FakeExtractor, make_extraction


def _dist(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "index-abc123.js").write_text("console.log('spa');", encoding="utf-8")
    (tmp_path / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path / "index.html").write_text("<!doctype html><div id='root'></div>", encoding="utf-8")
    return tmp_path


def _client(settings, tmp_path):
    settings.frontend_dist_dir = str(_dist(tmp_path))
    return TestClient(create_app(settings=settings, extractor=FakeExtractor(settings, make_extraction())))


def test_spa_index_served_at_root(settings, tmp_path):
    r = _client(settings, tmp_path).get("/")
    assert r.status_code == 200
    assert "<div id='root'>" in r.text
    assert "text/html" in r.headers["content-type"]
    assert r.headers["x-content-type-options"] == "nosniff"


def test_spa_client_route_falls_back_to_index(settings, tmp_path):
    r = _client(settings, tmp_path).get("/some/client/route")
    assert r.status_code == 200 and "<div id='root'>" in r.text


def test_hashed_assets_served_immutable(settings, tmp_path):
    r = _client(settings, tmp_path).get("/assets/index-abc123.js")
    assert r.status_code == 200 and "console.log('spa')" in r.text
    assert "immutable" in r.headers["cache-control"]


def test_static_file_in_dist_served(settings, tmp_path):
    r = _client(settings, tmp_path).get("/favicon.svg")
    assert r.status_code == 200 and "<svg/>" in r.text


def test_api_routes_still_take_precedence(settings, tmp_path):
    client = _client(settings, tmp_path)
    assert client.get("/api/health").status_code == 200
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_path_traversal_is_not_served(settings, tmp_path):
    client = _client(settings, tmp_path)
    r = client.get("/..%2f..%2fetc%2fpasswd")
    # Either a 404 or the SPA shell — never a file outside dist.
    assert r.status_code in (200, 404)
    assert "root:x:" not in r.text


def test_no_spa_mount_when_dist_dir_unset(settings):
    client = TestClient(create_app(settings=settings, extractor=FakeExtractor(settings, make_extraction())))
    assert client.get("/").status_code == 404
