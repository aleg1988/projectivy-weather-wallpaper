#!/usr/bin/env python3
"""Authenticated receiver for the iPhone's current GPS coordinates."""
import hmac
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

TOKEN = os.environ["IPHONE_LOCATION_TOKEN"]
OUTPUT = "/home/ubuntu/iphone_weather_location.json"

class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/location":
            self.send_error(404)
            return
        supplied = self.headers.get("Authorization", "")
        if supplied.startswith("Bearer "):
            supplied = supplied[7:].strip()
        else:
            supplied = ""
        if not hmac.compare_digest(supplied, TOKEN):
            self.send_error(403)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size < 1 or size > 4096:
                raise ValueError("Invalid request size")
            data = json.loads(self.rfile.read(size))
            lat = float(data["latitude"])
            lon = float(data["longitude"])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError("Coordinates out of range")
            label = str(data.get("label", "iPhone GPS"))[:100]
            result = {"latitude": lat, "longitude": lon, "label": label}
            temp = OUTPUT + ".tmp"
            with open(temp, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp, OUTPUT)
            body = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception:
            self.send_error(400, "Invalid location data")

    def log_message(self, fmt, *args):
        print("iPhone location:", fmt % args, flush=True)

if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8092), Handler).serve_forever()
