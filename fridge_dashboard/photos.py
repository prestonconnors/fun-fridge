"""Read the shared folder's photo list; image bytes go directly from Google to the tablet."""

from __future__ import annotations

from datetime import datetime, timedelta
from html.parser import HTMLParser
from math import ceil
import re
from typing import Any, Callable

import requests

from .cache import LastGoodCache, utc_now


CATALOG_TTL = 24 * 60 * 60
CATALOG_RETRY_SECONDS = 30
FILE_ID = re.compile(r"[A-Za-z0-9_-]{10,128}\Z")
PHOTO_EXTENSION = re.compile(r"\.(?:jpe?g|png|webp|gif|heic|heif|avif|bmp|tiff?)$", re.I)


class PhotoUnavailable(RuntimeError):
    pass


class PhotoNotFound(LookupError):
    pass


def direct_photo_url(photo_id: str) -> str:
    if not FILE_ID.fullmatch(photo_id):
        raise PhotoNotFound()
    # Bypass Drive's account-dependent thumbnail redirect for public folder images.
    return f"https://lh3.googleusercontent.com/d/{photo_id}=s1600"


class FolderParser(HTMLParser):
    """Parse Drive's public embedded folder view without executing its scripts."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.is_folder = False
        self.photos: list[dict[str, str]] = []
        self._file_id: str | None = None
        self._name: list[str] = []
        self._is_image = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "flip-entries" in attrs.get("class", "").split():
            self.is_folder = True
        if tag == "a":
            match = re.fullmatch(
                r"https://drive\.google\.com/file/d/([A-Za-z0-9_-]{10,128})/view(?:\?.*)?",
                attrs.get("href", ""),
            )
            self._file_id = match[1] if match else None
            self._name = []
            self._is_image = False
        if tag == "img" and self._file_id:
            self._is_image |= "/type/image/" in attrs.get("src", "")

    def handle_data(self, data):
        if self._file_id:
            self._name.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._file_id:
            if self._is_image or PHOTO_EXTENSION.search("".join(self._name).strip()):
                self.photos.append({"id": self._file_id, "url": direct_photo_url(self._file_id)})
            self._file_id = None


def parse_folder(html: str) -> list[dict[str, str]]:
    parser = FolderParser()
    parser.feed(html)
    if not parser.is_folder:
        raise PhotoUnavailable("Shared photo folder is unavailable")
    return list({photo["id"]: photo for photo in parser.photos}.values())


class DrivePhotos:
    def __init__(
        self,
        folder_id: str = "",
        *,
        get: Callable[..., Any] = requests.get,
        catalog_cache=None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        if folder_id and not FILE_ID.fullmatch(folder_id):
            raise ValueError("Invalid photo folder ID")
        self._folder_id = folder_id
        self._get = get
        self._clock = clock
        self._catalog = catalog_cache or LastGoodCache(CATALOG_TTL, clock=clock)

    def catalog(self) -> dict[str, Any]:
        result = self._catalog.get(self._fetch_catalog)
        refresh_after = CATALOG_RETRY_SECONDS
        if result.status == "ok" and result.updated_at:
            expires_at = result.updated_at + timedelta(seconds=CATALOG_TTL)
            # A cached response must not start another full day of browser caching.
            # Use a relative delay so the tablet's wall clock need not match the VPS.
            refresh_after = max(1, min(CATALOG_TTL, ceil((expires_at - self._clock()).total_seconds())))
        return {
            "status": result.status,
            "photos": result.value or [],
            "updated_at": result.updated_at.isoformat() if result.updated_at else None,
            "refresh_after_seconds": refresh_after,
        }

    def _fetch_catalog(self):
        if not self._folder_id:
            raise PhotoUnavailable("Photo folder is not configured")
        try:
            with self._get(
                "https://drive.google.com/embeddedfolderview",
                params={"id": self._folder_id}, timeout=(3, 8),
            ) as response:
                response.raise_for_status()
                return parse_folder(response.text)
        except Exception as exc:
            raise PhotoUnavailable("Shared photo folder is unavailable") from exc

    def photo_url(self, photo_id: str) -> str:
        """Support old photo links with a redirect, never a server-side image download."""
        if not FILE_ID.fullmatch(photo_id):
            raise PhotoNotFound()
        catalog = self.catalog()
        if catalog["status"] == "unavailable":
            raise PhotoUnavailable("Shared photo folder is unavailable")
        if photo_id not in {item["id"] for item in catalog["photos"]}:
            raise PhotoNotFound()

        return direct_photo_url(photo_id)
