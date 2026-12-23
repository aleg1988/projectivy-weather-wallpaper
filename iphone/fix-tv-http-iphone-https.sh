#!/usr/bin/env bash
set -euo pipefail

CONF="/etc/nginx/sites-enabled/weather-wallpapers"
DOMAIN="aleg1988.duckdns.org"
BACKUP="${CONF}.backup-tv-http-iphone-https-$(date +%Y%m%d-%H%M%S)"
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT

if [ ! -f "$CONF" ]; then
  echo "ERROR: Nginx config not found: $CONF" >&2
  exit 1
fi

cp -a "$CONF" "$BACKUP"

python3 - "$CONF" "$TMP" "$DOMAIN" <<'PY'
import re
import sys

src, dst, domain = sys.argv[1:4]
with open(src, encoding="utf-8") as f:
    text = f.read()

# Replace only Certbot's final HTTP server block that currently returns 404.
pattern = re.compile(
    r"\nserver\s*\{\s*"
    r"if\s*\(\$host\s*=\s*" + re.escape(domain) + r"\)\s*\{.*?\n\}\s*\Z",
    re.S,
)
replacement = f"""
server {{
    listen 80;
    server_name 92.5.105.14 {domain};

    if ($host = {domain}) {{
        return 301 https://$host$request_uri;
    }}

    location ~ ^/wallpapers/(latest\\.jpg|weather-[0-9]+-[0-9]+\\.jpg)$ {{
        alias /home/ubuntu/weather-wallpapers/$1;
        default_type image/jpeg;
        add_header Cache-Control "no-cache, no-store, must-revalidate" always;
    }}

    location /wallpapers/ {{
        return 404;
    }}

    location = /wallpapers.json {{
        alias /var/www/html/weather-wallpapers.json;
        default_type application/json;
        add_header Cache-Control "no-cache, no-store, must-revalidate" always;
    }}

    location = /api/location {{
        proxy_pass http://127.0.0.1:8091/location;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }}

    location / {{
        return 404;
    }}

    location ~ /\\. {{
        deny all;
    }}
}}
"""
new_text, count = pattern.subn("\n" + replacement, text, count=1)
if count != 1:
    raise SystemExit("ERROR: expected Certbot HTTP 404 server block not found; config unchanged")

with open(dst, "w", encoding="utf-8") as f:
    f.write(new_text)
PY

install -o root -g root -m 0644 "$TMP" "$CONF"

if nginx -t; then
  systemctl reload nginx
  echo "SUCCESS: TV HTTP routes restored; DuckDNS HTTP redirects to HTTPS."
  echo "Backup: $BACKUP"
else
  cp -a "$BACKUP" "$CONF"
  echo "ERROR: Nginx validation failed; original config restored." >&2
  exit 1
fi
