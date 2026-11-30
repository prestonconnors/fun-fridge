from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import pytest

from fridge_dashboard.app import create_app
from fridge_dashboard.photos import DrivePhotos, PhotoNotFound, PhotoUnavailable, direct_photo_url, parse_folder


PHOTO_A = "a" * 30
PHOTO_B = "b" * 30
FOLDER = "test-folder-id"


def folder_html(ids=(PHOTO_A, PHOTO_B)):
    return '<div class="flip-entries">' + ''.join(
        f'<a href="https://drive.google.com/file/d/{photo_id}/view?usp=drive_web">'
        '<div>Picture.jpg</div></a>' for photo_id in ids
    ) + '</div>'


class Response:
    def __init__(self, text):
        self.text = text

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def raise_for_status(self):
        pass


def assert_direct_url(url, photo_id):
    parsed = urlparse(url)
    assert parsed.scheme == "https"
    assert parsed.hostname == "lh3.googleusercontent.com"
    assert parsed.path == f"/d/{photo_id}=s1600"
    assert not parsed.query


def test_public_folder_parser_filters_non_photos_and_returns_direct_google_urls():
    html = folder_html((PHOTO_A, PHOTO_A))
    html += f'<a href="https://drive.google.com/file/d/{PHOTO_B}/view">Notes.pdf</a>'
    html += '<a href="https://drive.google.com/drive/folders/elsewhere">Subfolder</a>'
    photos = parse_folder(html)
    assert len(photos) == 1
    assert photos[0]["id"] == PHOTO_A
    assert_direct_url(photos[0]["url"], PHOTO_A)
    assert parse_folder(folder_html(())) == []
    with pytest.raises(PhotoUnavailable):
        parse_folder('<html>Sign in to access this folder</html>')


@pytest.mark.parametrize("photo_id", ["../../bus_key", "https://example.com", PHOTO_A + "&id=other"])
def test_invalid_photo_ids_cannot_create_external_redirects(photo_id):
    with pytest.raises(PhotoNotFound):
        direct_photo_url(photo_id)


def test_provider_fetches_only_folder_metadata_and_refreshes_membership():
    now = datetime(2026, 9, 17, tzinfo=timezone.utc)
    members = [PHOTO_A]
    requests = []

    def get(url, **kwargs):
        assert url == "https://drive.google.com/embeddedfolderview", "VPS must never download images"
        requests.append(url)
        return Response(folder_html(members))

    provider = DrivePhotos(FOLDER, get=get, clock=lambda: now)
    first = provider.catalog()
    assert_direct_url(first["photos"][0]["url"], PHOTO_A)
    assert_direct_url(provider.photo_url(PHOTO_A), PHOTO_A)
    assert provider.catalog() == first
    assert len(requests) == 1
    with pytest.raises(PhotoNotFound):
        provider.photo_url(PHOTO_B)
    members[:] = [PHOTO_B]
    now += timedelta(days=1, minutes=1)
    assert [photo["id"] for photo in provider.catalog()["photos"]] == [PHOTO_B]
    with pytest.raises(PhotoNotFound):
        provider.photo_url(PHOTO_A)
    assert_direct_url(provider.photo_url(PHOTO_B), PHOTO_B)
    assert len(requests) == 2


def test_provider_keeps_last_good_listing_during_temporary_drive_failure():
    now = datetime(2026, 9, 17, tzinfo=timezone.utc)
    failing = False

    def get(url, **kwargs):
        if failing:
            raise TimeoutError("Drive offline")
        return Response(folder_html((PHOTO_A,)))

    provider = DrivePhotos(FOLDER, get=get, clock=lambda: now)
    first = provider.catalog()
    failing = True
    now += timedelta(days=1, minutes=1)
    result = provider.catalog()
    assert result["status"] == "stale"
    assert result["photos"] == first["photos"]
    assert result["refresh_after_seconds"] == 30


def test_default_provider_checks_google_folder_once_per_day_and_exposes_remaining_cache_lifetime():
    now = datetime(2026, 9, 22, tzinfo=timezone.utc)
    requests = []

    def get(url, **kwargs):
        assert url == "https://drive.google.com/embeddedfolderview"
        requests.append(url)
        return Response(folder_html())

    provider = DrivePhotos(FOLDER, get=get, clock=lambda: now)
    assert provider.catalog()["refresh_after_seconds"] == 86400
    now += timedelta(minutes=6)
    assert provider.catalog()["refresh_after_seconds"] == 86040
    now += timedelta(hours=24, minutes=-6, seconds=-1.25)
    assert provider.catalog()["refresh_after_seconds"] == 2
    assert len(requests) == 1
    now += timedelta(seconds=1.25)
    assert provider.catalog()["refresh_after_seconds"] == 86400
    assert len(requests) == 2


def test_photo_catalog_and_legacy_links_transfer_no_images_from_vps():
    class FailService:
        def snapshot(self):
            raise AssertionError("Photos must not fetch weather or buses")

    urls = []

    def get(url, **kwargs):
        assert url == "https://drive.google.com/embeddedfolderview"
        urls.append(url)
        return Response(folder_html((PHOTO_A,)))

    client = create_app(FailService(), DrivePhotos(FOLDER, get=get)).test_client()
    catalog = client.get("/api/photos").get_json()
    assert_direct_url(catalog["photos"][0]["url"], PHOTO_A)
    legacy = client.get(f"/photos/{PHOTO_A}")
    assert legacy.status_code == 302
    assert_direct_url(legacy.headers["Location"], PHOTO_A)
    assert legacy.mimetype == "text/html"
    assert len(legacy.data) < 1024
    assert client.get(f"/photos/{PHOTO_B}").status_code == 404
    assert len(urls) == 1


def test_browser_policy_permits_direct_google_images():
    response = create_app(object()).test_client().get("/")
    policy = response.headers["Content-Security-Policy"]
    directives = {part.strip().split()[0]: part.strip().split()[1:] for part in policy.split(";") if part.strip()}
    assert "https://drive.google.com" in directives["img-src"]
    assert "https://*.googleusercontent.com" in directives["img-src"]
    assert directives["script-src"] == ["'self'"]
    assert directives["connect-src"] == ["'self'"]
    assert response.headers["Referrer-Policy"] == "no-referrer"


def test_folder_failure_does_not_fall_back_to_proxying_images():
    def get(url, **kwargs):
        assert url == "https://drive.google.com/embeddedfolderview"
        raise TimeoutError("Drive offline")

    client = create_app(object(), DrivePhotos(FOLDER, get=get)).test_client()
    assert client.get("/api/photos").get_json() == {
        "status": "unavailable", "photos": [], "updated_at": None, "refresh_after_seconds": 30,
    }
    response = client.get(f"/photos/{PHOTO_A}")
    assert response.status_code == 503
    assert response.headers["Cache-Control"] == "no-store"


def test_unconfigured_photo_folder_does_not_make_network_requests():
    def get(*args, **kwargs):
        pytest.fail("Unconfigured photo folder must not make network requests")

    provider = DrivePhotos(get=get)
    assert provider.catalog() == {
        "status": "unavailable", "photos": [], "updated_at": None, "refresh_after_seconds": 30,
    }
