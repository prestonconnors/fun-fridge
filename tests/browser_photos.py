"""Optional tablet browser check: PYTHONPATH=. python tests/browser_photos.py."""

from io import BytesIO
import logging
import sys
from threading import Thread
from urllib.parse import urlparse

from PIL import Image
from playwright.sync_api import expect, sync_playwright
import requests
from werkzeug.serving import make_server

from fridge_dashboard.app import create_app


def main():
    logging.getLogger("werkzeug").setLevel(logging.ERROR)
    response = requests.get("https://prestonconnors.com/fridge/api/dashboard", timeout=15)
    response.raise_for_status()
    snapshot = response.json()

    class Dashboard:
        def snapshot(self):
            return snapshot

    server = make_server("127.0.0.1", 0, create_app(Dashboard()), threaded=True)
    Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    errors = []

    try:
        with sync_playwright() as playwright:
            args = ["--disable-gpu", "--renderer-process-limit=1"]
            if "--low-memory" in sys.argv:
                args.extend(["--single-process", "--no-zygote"])
            browser = playwright.chromium.launch(headless=True, args=args)
            sizes = () if "--pair-only" in sys.argv else ((1280, 800), (1024, 600))
            if "--direct-only" in sys.argv:
                sizes = ((1280, 800),)
            for width, height in sizes:
                page = browser.new_page(viewport={"width": width, "height": height})
                # Public photos must not inherit Google session cookies.
                page.context.add_cookies([
                    {"name": "fridge-browser-test", "value": "session-present", "domain": domain,
                     "path": "/", "secure": True, "sameSite": "None"}
                    for domain in (".google.com", ".googleusercontent.com")
                ])
                page.on("pageerror", lambda error: errors.append(str(error)))
                image_requests = []
                photo_requests = []
                image_responses = []
                page.on("request", lambda request: image_requests.append(request.url) if request.resource_type == "image" else None)
                page.on("request", lambda request: photo_requests.append(request) if (urlparse(request.url).hostname or "").endswith(".googleusercontent.com") else None)
                page.on("response", lambda response: image_responses.append(response.url) if response.request.resource_type == "image" and response.status == 200 else None)
                page.clock.install()
                page.goto(url, wait_until="domcontentloaded")
                page.get_by_role("button", name="Tap to wake").click()
                page.evaluate("() => photoSlideshow.prepare()")
                expect(page.locator("#weather-screen")).to_be_visible()
                page.clock.fast_forward(20_000)
                expect(page.locator("#buses-screen")).to_be_visible()
                page.clock.fast_forward(20_000)
                expect(page.locator("#photos-screen")).to_be_visible()
                expect(page.locator("#photo-stage img").first).to_be_visible()
                expect(page.locator("#photo-status")).to_be_hidden()

                bounds = page.locator("#photo-stage img").evaluate_all("""images => images.map(image => {
                    const box = image.getBoundingClientRect();
                    return {loaded: image.complete && image.naturalWidth > 0,
                        fit: getComputedStyle(image).objectFit,
                        inside: box.x >= 0 && box.y >= 0 && box.right <= innerWidth && box.bottom <= innerHeight};
                })""")
                assert all(item == {"loaded": True, "fit": "contain", "inside": True} for item in bounds), bounds
                nav = page.locator(".bottom-nav button:visible").evaluate_all("""buttons => buttons.map(button => {
                    const box = button.getBoundingClientRect();
                    return {left: box.left, right: box.right, bottom: box.bottom};
                })""")
                assert all(0 <= box["left"] < box["right"] <= width and box["bottom"] <= height for box in nav), nav
                for first, second in zip(nav, nav[1:]):
                    assert first["right"] <= second["left"], nav

                old = page.locator("#photo-stage img").first.get_attribute("src")
                page.get_by_role("button", name="Show next random photos").click()
                page.wait_for_function("old => document.querySelector('#photo-stage img').getAttribute('src') !== old", arg=old)
                page.clock.fast_forward(20_000)
                expect(page.locator("#weather-screen")).to_be_visible()
                page.get_by_role("button", name="Photos", exact=True).click()
                expect(page.locator("#photos-screen")).to_be_visible()
                sources = page.locator("#photo-stage img").evaluate_all("images => images.map(image => image.src)")
                assert all(source.startswith("https://lh3.googleusercontent.com/d/") for source in sources), sources
                assert page.locator("#photo-stage img").evaluate_all("images => images.every(image => image.crossOrigin === 'anonymous')")
                assert not any(urlparse(image_url).hostname == "drive.google.com" for image_url in image_requests), image_requests
                assert not any(urlparse(image_url).path.startswith("/photos/") for image_url in image_requests), image_requests
                assert photo_requests
                for request in photo_requests:
                    headers = request.all_headers()
                    assert "cookie" not in headers and "authorization" not in headers, "Photo request sent credentials"
                    assert headers.get("sec-fetch-mode") == "cors"
                google_images = [image_url for image_url in image_responses if (urlparse(image_url).hostname or "").endswith(".googleusercontent.com")]
                assert google_images, image_responses
                print(f"Direct image delivery verified: {len(google_images)} image responses from Google, no credentials, zero photo requests to VPS")
                print(f"{width}x{height}: real Drive photos, navigation, next-photo button, and three-page rotation passed")
                page.close()

            if "--direct-only" in sys.argv:
                browser.close()
                assert not errors, errors
                return

            # Test portrait pairing without adding test images to the actual Drive folder.
            data = BytesIO()
            Image.new("RGB", (600, 1000), "steelblue").save(data, format="JPEG")
            portraits = [{"id": f"testportrait{i}", "url": f"https://lh3.googleusercontent.com/d/testportrait{i}=s1600"} for i in (1, 2)]
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("**/api/photos", lambda route: route.fulfill(json={"status": "ok", "photos": portraits}))
            page.route("https://lh3.googleusercontent.com/d/testportrait*", lambda route: route.fulfill(content_type="image/jpeg", headers={"Access-Control-Allow-Origin": "*"}, body=data.getvalue()))
            page.goto(url, wait_until="domcontentloaded")
            page.get_by_role("button", name="Tap to wake").click()
            page.get_by_role("button", name="Photos", exact=True).click()
            expect(page.locator("#photo-stage.photo-pair img")).to_have_count(2)
            expect(page.locator("#photo-status")).to_be_hidden()
            boxes = page.locator("#photo-stage img").evaluate_all("images => images.map(image => image.getBoundingClientRect().toJSON())")
            assert boxes[0]["right"] <= boxes[1]["left"]
            assert boxes[0]["height"] == boxes[1]["height"]
            page.screenshot(path="/tmp/fridge-portrait-pair-check.png")
            print("Two portrait photos: side-by-side layout passed")
            page.close()
            browser.close()
        assert not errors, errors
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
