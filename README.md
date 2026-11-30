# Preston and Kathy's Fun Fridge

A three-screen, high-contrast departure dashboard for a Samsung Galaxy Tab A7 Lite in landscape mode. It combines Open-Meteo weather and recommendations, live MTA Bus Time arrivals, and photos from the shared Fridge Pics folder.

Tap anywhere on the black **Tap to wake** screen to open Weather and fetch current
departure information. Touch or keyboard activity extends the session. After ten
minutes of inactivity, or when Chrome goes into the background, the dashboard goes
back to sleep. Sleep pauses page rotation, arrival countdowns, data requests, and
photo loading, and releases the screen wake lock so Android can turn off the display.
If Android has already turned the display off, wake or unlock the tablet first.

## Photos

While awake, the pages rotate Weather → Buses → Photos every 20 seconds. The Photos button jumps
directly to the pictures; **Next photos** shows another random selection. Landscape
and square photos appear individually, and portrait photos are paired when another
portrait is available in the shuffled deck. Photos use `object-fit: contain` so
the entire picture stays visible. Each picture is used once per shuffled deck.

Configure your own shared Google Drive folder using `FRIDGE_PHOTO_FOLDER_ID` in the
service environment, or put just its folder ID in `.local/photo_folder_id` inside
the project directory. The environment variable takes precedence. The `.local/`
directory is ignored by Git; this repository does not include a personal folder ID
or any photos. Without a folder configured, weather and buses still run and the
Photos page reports that photos are unavailable.

Add/remove photos directly in that folder; the catalog refreshes once every 24 hours
(without changing slideshow rotation). The tablet schedules its next check using
the server's remaining cache lifetime, not a separate 24-hour timer. Newly discovered
photos go ahead of the remaining old photos in the queue; the old photos are still
shown afterward. Keep the folder and its photos viewable by anyone with the link. Only
image files directly in this folder are included; subfolders and videos are ignored.

The server reads only Drive's public embedded folder listing (no Google login or API
key). `/api/photos` returns small JSON records containing direct Google thumbnail
URLs. The tablet downloads 1600-pixel previews directly from Google's
`lh3.googleusercontent.com` image server, bypassing Drive's login-dependent redirects.
Images use `crossorigin="anonymous"` so Google cookies and login credentials are
not sent, even when the browser is signed in. No photo bytes are downloaded, processed,
cached, or served by this VPS, and there is no image-proxy fallback. The legacy
`/photos/<id>` endpoint only redirects valid folder members to Google.

Google and the tablet handle image orientation and browser caching. The dashboard's
image policy allows Google's image hosts and sends no referrer. The folder listing
is a public web page, not a versioned API; changes to Google's format may require a
parser update. Catalog requests are independent of weather and transit, refresh
once every 24 hours, and keep the last good listing during temporary Drive failures.
Failed checks are retried after 30 seconds instead of delaying another day.

Each bus card shows the three soonest catchable arrivals across its routes. The server
requests all available stop visits and keeps later timed arrivals in its cache and API
response, including both Downtown stops. The browser reapplies the walking allowance
and selects three arrivals on every countdown update, so later buses fill vacated
slots between refreshes. Fewer than three appear only when the available snapshot
has fewer than three catchable predictions; missing arrival times are never invented.
The optional visit limits are documented in the
[MTA Stop Monitoring API](https://bustime.mta.info/developers/siri/stop-monitoring).

## Local setup and checks

Requires Python 3.12+; Node.js is used only for the JavaScript tests. Keep your MTA
API key in a file outside the repository and set `MTA_BUS_KEY_FILE` to its path.
It defaults to `/home/preston/transit_timer/bus_key` for the original deployment.

```bash
git clone https://github.com/prestonconnors/fun-fridge.git fridge-dashboard
cd fridge-dashboard
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest -q
node --test tests/*.test.js
```

Optional real-browser check (includes live Drive images and synthetic portrait-pair
layout checks; does not modify the folder):

```bash
.venv/bin/pip install playwright==1.63.0 Pillow==12.3.0
.venv/bin/playwright install chromium --only-shell
PYTHONPATH=. .venv/bin/python tests/browser_photos.py
```

Run locally with:

```bash
.venv/bin/gunicorn --config gunicorn.conf.py wsgi:app
```

The app listens only on `127.0.0.1:10930`. Its health endpoint is `http://127.0.0.1:10930/healthz`.

## One-time deployment

The deployment files target the original EC2 setup: the `preston` account,
`/home/preston/fridge-dashboard`, and the existing `prestonconnors.com` nginx site.
For another installation, adjust those paths, account names, hostname, and the
nginx insertion marker in `deploy/patch_nginx.py` before running the installer.
Location and bus stop defaults are in `fridge_dashboard/config.py`.

The application account cannot make root-level nginx or systemd changes. Review `deploy/install-root.sh`, then run:

```bash
sudo /home/preston/fridge-dashboard/deploy/install-root.sh
```

The installer starts the system service, adds an idempotent `/fridge/` nginx proxy, validates nginx before reloading it, and leaves a timestamped nginx backup. The public URL is:

`https://prestonconnors.com/fridge/`

Service troubleshooting:

```bash
systemctl status fridge-dashboard.service
journalctl -u fridge-dashboard.service -n 100 --no-pager
```

The MTA key remains in `/home/preston/transit_timer/bus_key` and is never returned to the browser.

## Private configuration

Do not commit API keys, `.env` files, `.local/` settings, or personal photo files.
The shared photo folder must allow access to anyone with its link; Google photo
URLs are sent to dashboard visitors, so do not treat the public dashboard as
private photo storage. The source repository does not include those URLs.
