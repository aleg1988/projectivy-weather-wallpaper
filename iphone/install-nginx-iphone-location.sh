#!/usr/bin/env bash
set -euo pipefail

CONF="/etc/nginx/sites-enabled/weather-wallpapers"
ROUTE="/api/iphone-location"
TMP="$(mktemp)"
BACKUP="${CONF}.backup-iphone-$(date +%Y%m%d-%H%M%S)"

cleanup() { rm -f "$TMP"; }
trap cleanup EXIT

if [ ! -f "$CONF" ]; then
  echo "ERROR: Nginx config not found: $CONF" >&2
  exit 1
fi

if grep -Fq "$ROUTE" "$CONF"; then
  echo "Route already exists; no changes made."
  exit 0
fi

cp -a "$CONF" "$BACKUP"
python3 - "$CONF" "$TMP" <<'PY'
import re
import sys

src, dst = sys.argv[1:3]
with open(src, encoding="utf-8") as f:
    s = f.read()

block = """    location = /api/iphone-location {
        proxy_pass http://127.0.0.1:8092/location;
        proxy_set_header Authorization $http_authorization;
        proxy_set_header Content-Type $content_type;
        client_max_body_size 4k;
    }

"""
# Insert immediately before the root location, preserving all existing routes.
pattern = re.compile(r"(?m)^[ \t]*location[ \t]+/[ \t]*\{")
match = pattern.search(s)
if not match:
    raise SystemExit("ERROR: root location block not found; original config untouched")
s = s[:match.start()] + block + s[match.start():]

with open(dst, "w", encoding="utf-8") as f:
    f.write(s)
PY

install -o root -g root -m 0644 "$TMP" "$CONF"
if nginx -t; then
  systemctl reload nginx
  echo "Installed and reloaded Nginx. Backup: $BACKUP"
else
  cp -a "$BACKUP" "$CONF"
  echo "Nginx test failed; original config restored from $BACKUP" >&2
  exit 1
fi
