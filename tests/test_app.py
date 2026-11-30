import json
import struct
from pathlib import Path

import fridge_dashboard.app as app_module
from fridge_dashboard.app import create_app


class FakeService:
    def snapshot(self):
        return {
            "generated_at": "2026-08-31T00:00:00+00:00",
            "location": "Sutton Place",
            "weather": {"status": "unavailable", "updated_at": None, "data": None},
            "transit": {"status": "unavailable", "updated_at": None, "stops": []},
        }


def test_health_does_not_call_external_services():
    app = create_app(FakeService())
    response = app.test_client().get("/healthz")
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_dashboard_contract_and_security_headers():
    app = create_app(FakeService())
    response = app.test_client().get("/api/dashboard")
    assert response.status_code == 200
    assert response.get_json()["location"] == "Sutton Place"
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]


def test_index_references_only_local_assets():
    app = create_app(FakeService())
    response = app.test_client().get("/")
    body = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "<title>Preston and Kathy's Fun Fridge</title>" in body
    assert 'name="application-name" content="Preston and Kathy\'s Fun Fridge"' in body
    assert 'name="apple-mobile-web-app-title" content="Fun Fridge"' in body
    assert 'src="static/dashboard.js"' in body
    assert 'href="static/dashboard.css"' in body
    assert 'rel="manifest" href="static/manifest.webmanifest"' in body
    assert 'id="wake-dashboard" type="button">Tap to wake</button>' in body
    assert '<div class="dashboard-shell" hidden>' in body
    assert 'id="display-mode-button"' in body
    assert "HOME DASHBOARD" not in body
    assert 'class="topbar"' not in body
    assert 'id="clock-time"' not in body
    assert 'id="freshness"' not in body
    assert 'id="current-wind"' not in body
    assert 'href="#icon-umbrella"' in body
    assert 'href="#icon-sunscreen"' in body
    assert 'id="clothing-accessories"' in body
    assert 'id="icon-outerwear"' in body
    assert 'id="icon-hat"' in body
    assert 'id="icon-gloves"' in body
    assert 'id="icon-shoes"' in body
    assert 'id="icon-sunglasses"' in body
    assert "Weather data by Open-Meteo" not in body
    assert "cdnjs" not in body


def test_sources_page_carries_provider_attribution():
    app = create_app(FakeService())
    response = app.test_client().get("/about")
    body = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "<title>Sources — Preston and Kathy's Fun Fridge</title>" in body
    assert "SUTTON PLACE DASHBOARD" not in body
    assert "Open-Meteo" in body
    assert "MTA Bus Time" in body


def test_fullscreen_manifest_meets_chrome_install_requirements():
    app = create_app(FakeService())
    response = app.test_client().get("/static/manifest.webmanifest")
    manifest = json.loads(response.get_data(as_text=True))
    assert response.status_code == 200
    assert response.mimetype == "application/manifest+json"
    assert manifest["name"] == "Preston and Kathy's Fun Fridge"
    assert manifest["short_name"] == "Fun Fridge"
    assert manifest["id"] == "/fridge/"
    assert manifest["start_url"].startswith("/fridge/")
    assert manifest["scope"] == "/fridge/"
    assert manifest["display"] == "fullscreen"
    assert manifest["orientation"] == "landscape"
    assert {icon["sizes"] for icon in manifest["icons"]} == {"192x192", "512x512"}


def test_pwa_icons_have_declared_png_dimensions():
    icon_directory = Path(__file__).parents[1] / "static" / "icons"
    for size in (192, 512):
        data = (icon_directory / f"icon-{size}.png").read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n"
        width, height = struct.unpack(">II", data[16:24])
        assert (width, height) == (size, size)


def test_photo_configuration_reads_local_file_and_prioritizes_environment(tmp_path, monkeypatch):
    config_file = tmp_path / "photo_folder_id"
    config_file.write_text("local-folder-id\n", encoding="utf-8")
    monkeypatch.setattr(app_module, "PHOTO_FOLDER_ID_FILE", config_file)
    monkeypatch.delenv("FRIDGE_PHOTO_FOLDER_ID", raising=False)
    assert app_module._default_photo_provider()._folder_id == "local-folder-id"
    monkeypatch.setenv("FRIDGE_PHOTO_FOLDER_ID", "environment-folder-id")
    assert app_module._default_photo_provider()._folder_id == "environment-folder-id"


def test_app_remains_available_without_private_photo_configuration(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "PHOTO_FOLDER_ID_FILE", tmp_path / "not-configured")
    monkeypatch.delenv("FRIDGE_PHOTO_FOLDER_ID", raising=False)
    client = create_app(FakeService()).test_client()
    assert client.get("/healthz").get_json() == {"status": "ok"}
    assert client.get("/api/photos").get_json()["status"] == "unavailable"
    assert client.get("/api/dashboard").status_code == 200
