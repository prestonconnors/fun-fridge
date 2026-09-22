#!/usr/bin/env bash
set -Eeuo pipefail

APP_DIR="/home/preston/fridge-dashboard"
UNIT_SOURCE="$APP_DIR/deploy/fridge-dashboard.service"
UNIT_TARGET="/etc/systemd/system/fridge-dashboard.service"
NGINX_FRAGMENT="$APP_DIR/deploy/fridge-dashboard.nginx.conf"
NGINX_SITE="/etc/nginx/sites-available/prestonconnors.com"
KEY_FILE="/home/preston/transit_timer/bus_key"

if [[ ${EUID} -ne 0 ]]; then
  echo "Run this installer with sudo: sudo $APP_DIR/deploy/install-root.sh" >&2
  exit 1
fi

for required_file in "$UNIT_SOURCE" "$NGINX_FRAGMENT" "$APP_DIR/deploy/patch_nginx.py" "$APP_DIR/.venv/bin/gunicorn" "$KEY_FILE" "$NGINX_SITE"; do
  if [[ ! -e "$required_file" ]]; then
    echo "Required file is missing: $required_file" >&2
    exit 1
  fi
done

echo "Installing and starting fridge-dashboard.service"
install -o root -g root -m 0644 "$UNIT_SOURCE" "$UNIT_TARGET"
chown preston:preston "$KEY_FILE"
chmod 0600 "$KEY_FILE"
systemctl daemon-reload
systemctl enable --now fridge-dashboard.service

service_ready=false
for _attempt in {1..20}; do
  if curl --fail --silent --max-time 2 http://127.0.0.1:10930/healthz >/dev/null; then
    service_ready=true
    break
  fi
  sleep 0.5
done

if [[ "$service_ready" != true ]]; then
  systemctl --no-pager --full status fridge-dashboard.service || true
  echo "The dashboard service did not become healthy; nginx was not changed." >&2
  exit 1
fi

backup_path="${NGINX_SITE}.pre-fridge.$(date -u +%Y%m%dT%H%M%SZ)"
cp -a "$NGINX_SITE" "$backup_path"

python3 "$APP_DIR/deploy/patch_nginx.py" "$NGINX_SITE" "$NGINX_FRAGMENT"

if ! nginx -t; then
  cp -a "$backup_path" "$NGINX_SITE"
  nginx -t || true
  echo "nginx validation failed. The original configuration was restored from $backup_path" >&2
  exit 1
fi

systemctl reload nginx.service

https_ready=false
for _attempt in {1..20}; do
  if curl --fail --silent --max-time 2 \
    --resolve prestonconnors.com:443:127.0.0.1 \
    https://prestonconnors.com/fridge/healthz >/dev/null; then
    https_ready=true
    break
  fi
  sleep 0.25
done

if [[ "$https_ready" != true ]]; then
  echo "Deployment completed, but the HTTPS health check failed." >&2
  echo "Inspect with: journalctl -u fridge-dashboard.service -n 50" >&2
  exit 1
fi

echo "Fridge dashboard is live at https://prestonconnors.com/fridge/"
echo "nginx backup: $backup_path"
