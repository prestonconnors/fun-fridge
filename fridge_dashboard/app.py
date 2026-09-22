"""Flask application factory."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from flask import Flask, abort, jsonify, redirect, render_template

from .service import DashboardService
from .transit import TransitClient, TransitProvider
from .weather import WeatherClient
from .photos import DrivePhotos, PhotoNotFound, PhotoUnavailable


DEFAULT_KEY_PATH = "/home/preston/transit_timer/bus_key"
PHOTO_FOLDER_ID_FILE = Path(__file__).resolve().parent.parent / ".local" / "photo_folder_id"


def create_app(dashboard_service: Any | None = None, photo_provider: Any | None = None) -> Flask:
    app = Flask(
        __name__,
        template_folder="../templates",
        static_folder="../static",
        static_url_path="/static",
    )
    service = dashboard_service or _default_service()
    photos = photo_provider or _default_photo_provider()

    @app.after_request
    def add_headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data: https://drive.google.com https://*.googleusercontent.com; "
            "connect-src 'self'; base-uri 'none'; "
            "form-action 'none'; frame-ancestors 'none'"
        )
        return response

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/dashboard")
    def dashboard():
        return jsonify(service.snapshot())

    @app.get("/api/photos")
    def photo_catalog():
        return jsonify(photos.catalog())

    @app.get("/photos/<photo_id>")
    def photo_image(photo_id):
        try:
            url = photos.photo_url(photo_id)
        except PhotoNotFound:
            abort(404)
        except PhotoUnavailable:
            return jsonify({"error": "Photo temporarily unavailable"}), 503
        return redirect(url, code=302)

    @app.get("/about")
    def about():
        return render_template("about.html")

    @app.get("/healthz")
    def healthz():
        return jsonify({"status": "ok"})

    return app


def _default_photo_provider() -> DrivePhotos:
    folder_id = os.environ.get("FRIDGE_PHOTO_FOLDER_ID")
    if folder_id is None:
        try:
            folder_id = PHOTO_FOLDER_ID_FILE.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            folder_id = ""
    return DrivePhotos(folder_id)


def _default_service() -> DashboardService:
    key_path = os.environ.get("MTA_BUS_KEY_FILE", DEFAULT_KEY_PATH)
    return DashboardService(
        WeatherClient(),
        TransitProvider(TransitClient(key_path)),
    )
