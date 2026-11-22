"""The installable-app pieces are public and well formed."""
from __future__ import annotations


def test_manifest(client):
    r = client.get("/manifest.webmanifest")
    assert r.status_code == 200 and r.mimetype == "application/manifest+json"
    data = r.get_json()
    assert data["display"] == "standalone" and data["start_url"] == "/"
    assert {"192x192", "512x512"} <= {i["sizes"] for i in data["icons"]}


def test_service_worker_from_root(client):
    r = client.get("/sw.js")
    assert r.status_code == 200 and "javascript" in r.mimetype
    assert "no-cache" in r.headers["Cache-Control"]


def test_offline_page_and_icons(client):
    assert "No connection" in client.get("/offline").get_data(as_text=True)
    for name in ("icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png"):
        assert client.get(f"/static/icons/{name}").status_code == 200


def test_pages_link_the_manifest(client):
    assert 'rel="manifest"' in client.get("/login").get_data(as_text=True)
