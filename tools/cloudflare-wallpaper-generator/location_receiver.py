#!/usr/bin/env python3
"""Small authenticated receiver for Projectivy location updates."""

import hmac
import json
import os
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TOKEN = os.environ.get("LOCATION_SYNC_TOKEN", "")
OUTPUT = Path.home() / "weather_location.json"


class Handler(BaseHTTPRequestHandler):
    server_version = "WeatherLocationReceiver/1.0"

    def _reply(self, status, message):
        body = json.dumps({"ok": status < 400, "message": message}).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/location":
            self._reply(404, "not found")
            return
        if not TOKEN:
            self._reply(503, "receiver token is not configured")
            return
        supplied = self.headers.get("X-Location-Token", "")
        if not hmac.compare_digest(supplied, TOKEN):
            self._reply(401, "unauthorized")
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 2 or length > 4096:
                raise ValueError("invalid request size")
            data = json.loads(self.rfile.read(length))
            label = str(data.get("label", "")).strip()[:100]
            lat = float(data["latitude"])
            lon = float(data["longitude"])
            if not label or not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
                raise ValueError("invalid location")
        except (ValueError, TypeError, KeyError, json.JSONDecodeError):
            self._reply(400, "invalid location payload")
            return

        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix="weather_location.", suffix=".tmp",
                                         dir=str(OUTPUT.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump({"label": label, "latitude": lat, "longitude": lon},
                          stream, ensure_ascii=False)
                stream.write("\n")
            os.chmod(temp_name, 0o600)
            os.replace(temp_name, OUTPUT)
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)

        print(f"Location updated: {label} ({lat:.5f}, {lon:.5f})", flush=True)
        self._reply(200, "location updated")

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args), flush=True)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("LOCATION_SYNC_TOKEN is required")
    ThreadingHTTPServer(("127.0.0.1", 8091), Handler).serve_forever()
