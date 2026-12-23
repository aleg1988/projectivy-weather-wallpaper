#!/usr/bin/env python3
"""Independent portrait weather wallpaper generator for iPhone."""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

import weather_prompt_generator as gen

HOME = Path.home()
# This file is written by the iPhone GPS shortcut and is separate from TV data.
LOCATION_FILE = HOME / "iphone_weather_location.json"
DEFAULT_OUTPUT = Path("/var/www/html/iphone-wallpapers")
ENV_FILE = Path("/etc/cloudflare-ai.env")
WIDTH = 888
HEIGHT = 1920
RETAIN_IMAGES = 8

IPHONE_STYLE = (
    "Create a highly detailed stylized 2D digital environmental illustration "
    "in a tall portrait composition for an iPhone lock screen. Match the "
    "sophisticated schematic-painterly landscape concept-art style: expressive "
    "hand-drawn contours, carefully constructed organic forms, layered shapes, "
    "intricate surface detail, visible fine texture, and deliberate natural "
    "light-and-shadow design. Clearly illustrated and art-directed, never a "
    "photograph. Build one coherent continuous landscape with a winding road, "
    "a small area of visible water, and a clearly visible mountain range. "
    "Use complex rock faces, overlapping ridgelines, detailed shorelines, "
    "weather-dependent water texture and seasonally correct ice. "
    "Distinct foreground, middle ground and distant background; atmospheric "
    "depth; expressive clouds; nuanced natural light. No text, lettering, "
    "numbers, logos, people, dominant buildings, borders, frames, collage "
    "panels, photography, photorealism, 3D, CGI, flat vector art, primitive "
    "geometric forms, minimalism, or vignette."
)


def load_location():
    """Read the current iPhone GPS file; never silently substitute another city."""
    try:
        data = json.loads(LOCATION_FILE.read_text(encoding="utf-8"))
        lat = float(data["latitude"])
        lon = float(data["longitude"])
        label = str(data.get("label") or "iPhone GPS").strip()[:100]
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            "iPhone GPS location is missing or invalid. Run the iPhone "
            "location shortcut first; expected file: " + str(LOCATION_FILE)
        ) from exc

    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise RuntimeError("iPhone GPS coordinates are outside valid latitude/longitude ranges.")
    return lat, lon, "auto", label


def make_iphone_prompt(now, weather, daily, scene, latitude, longitude):
    base = gen.make_prompt(
        now, weather, daily, scene, latitude=latitude, longitude=longitude
    )
    marker = "\n\nLANDSCAPE:"
    if marker not in base:
        raise RuntimeError("Unexpected base prompt format; refusing to generate.")
    _, weather_context = base.split(marker, 1)
    portrait_rules = (
        "\n\nIPHONE PORTRAIT COMPOSITION: Compose specifically for a tall "
        "vertical 9:19.5 screen, not a cropped landscape image. The road enters "
        "from the lower edge or lower foreground and makes a natural, readable "
        "curve through the lower-middle of the image, guiding the eye toward the "
        "small lake or narrow river in the middle distance. Keep both banks in view "
        "and leave the lower foreground to the road, rocks and vegetation. Keep any selected wildlife, boats or buildings small, below the clock area. "
        "Place the layered mountain range across the upper-middle distance, with "
        "a naturally proportioned sky above it. Preserve clear separation between "
        "road, water, forested banks and mountains. Keep the main landscape "
        "elements away from the extreme side edges so they are not visually "
        "cramped on a phone. Use a single continuous scene, not stacked panels. "
        "IPHONE LOCK-SCREEN DEPTH EFFECT: deliberately design a clear, "
        "recognizable foreground subject that iOS can separate from the "
        "background, such as a nearby conifer crown, a distinct tree with "
        "branching silhouette, or a sharply defined foreground rock formation. "
        "Let this foreground subject rise from a side or lower foreground and "
        "extend into the upper-middle clock area, overlapping part of where the "
        "lock-screen clock would sit. The sky must always depict the actual "
        "forecast conditions and time of day: preserve the correct cloud cover, "
        "cloud layers, cloud shapes, precipitation, fog, visibility, sky color, "
        "sunlight or moonlight, and atmospheric character from the weather "
        "context. Never replace overcast, stormy, rainy, snowy, foggy or otherwise "
        "active weather with a clear, empty or artificially calm sky just to make "
        "room for the clock. Keep the clock readable through thoughtful placement "
        "and tonal contrast, not by changing the weather. The foreground subject "
        "must have crisp natural edges and strong visual separation from the "
        "distant mountains and sky; do not merge it into the background. Avoid "
        "placing the most important weather features directly behind the clock. "
        "This layered "
        "foreground-over-background arrangement is essential; do not make the "
        "whole scene uniformly distant or flat. Do not add any text, numbers, "
        "clock graphics, UI elements or frames. iOS decides whether to enable "
        "Depth Effect, so compose to support its subject detection without "
        "guaranteeing that the phone will activate it. "
        "NIGHT EXPOSURE: retain the existing weather- and moon-dependent night "
        "lighting rules exactly; do not brighten the scene for phone visibility."
    )
    return IPHONE_STYLE + marker + weather_context + portrait_rules


def publish(image_bytes, outdir, timestamp):
    outdir.mkdir(parents=True, exist_ok=True)
    filename = "iphone-weather-" + timestamp.strftime("%Y%m%d-%H%M%S") + ".jpg"
    target = outdir / filename
    fd, temp_name = tempfile.mkstemp(prefix=".iphone-", suffix=".tmp", dir=outdir)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(image_bytes)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, target)
        target.chmod(0o644)
    except Exception:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise

    latest_tmp = outdir / ".latest.jpg.tmp"
    latest = outdir / "latest.jpg"
    latest_tmp.unlink(missing_ok=True)
    latest_tmp.symlink_to(target.name)
    os.replace(latest_tmp, latest)

    images = sorted(
        (p for p in outdir.glob("iphone-weather-*.jpg") if p.is_file()),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for old in images[RETAIN_IMAGES:]:
        old.unlink()
    return target


def main():
    parser = argparse.ArgumentParser(description="Generate an independent iPhone weather wallpaper.")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT))
    parser.add_argument("--env", default=str(ENV_FILE))
    parser.add_argument("--width", type=int, default=WIDTH)
    parser.add_argument("--height", type=int, default=HEIGHT)
    parser.add_argument("--timeout", type=int, default=240)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not (256 <= args.width <= 1920 and 256 <= args.height <= 1920):
        parser.error("Width and height must be from 256 to 1920.")
    lat, lon, timezone, place = load_location()
    now, weather, daily, timezone, forecast_time = gen.fetch_weather(lat, lon, timezone)
    outdir = Path(args.output_dir)
    scene = gen.choose_scene(str(outdir / "scene_history.json"), now.month, record=not args.dry_run)
    prompt = make_iphone_prompt(now, weather, daily, scene, lat, lon)

    print("Device: iPhone portrait")
    print("Location:", place, f"({lat:.6f}, {lon:.6f})")
    print("Local time:", now.isoformat())
    print("Forecast hour:", forecast_time)
    print("Scene:", scene)
    print("Weather:", gen.describe_weather(now, weather))
    print("Image size:", f"{args.width}x{args.height}")
    if args.dry_run:
        print("\nPROMPT:\n" + prompt)
        return

    env = gen.load_env(args.env)
    image_bytes = gen.generate(prompt, env, args.width, args.height, args.timeout)
    saved = publish(image_bytes, outdir, now)
    print("\nSaved:", saved)
    print("Published:", outdir / "latest.jpg")
    print("Image bytes:", len(image_bytes))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("ERROR:", exc, file=sys.stderr)
        sys.exit(1)
