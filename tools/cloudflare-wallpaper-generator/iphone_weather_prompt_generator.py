#!/usr/bin/env python3
"""Independent portrait weather wallpaper generator for iPhone."""
import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

import weather_prompt_generator as gen

HOME = Path.home()
# This file is written by the iPhone GPS shortcut and is separate from TV data.
LOCATION_FILE = HOME / "iphone_weather_location.json"
DEFAULT_OUTPUT = Path("/var/www/html/iphone-wallpapers")
ENV_FILE = Path("/etc/cloudflare-ai.env")
WIDTH = 888
HEIGHT = 1920
RETAIN_IMAGES = 8

QUIET_EXIT = 75  # Tell the monitor to keep its previous successful baseline.


def quiet_hours(now=None):
    zone = ZoneInfo("Europe/Kyiv")
    local = datetime.now(zone) if now is None else now.astimezone(zone)
    if 6 <= local.hour < 22:
        return False
    print("iPhone generation paused 22:00-06:00 Europe/Kyiv.", local.isoformat())
    return True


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


def make_iphone_prompt(now, weather, daily, scene, latitude, longitude, *, base_frame=False):
    base = gen.make_prompt(
        now, weather, daily, scene, latitude=latitude, longitude=longitude, portrait=True, base_frame=base_frame
    )
    framing = (
        "Compose for a tall 9:19.5 display. Keep the main subject comfortably inside the side edges "
        "with breathing room around its silhouette. For depth, choose one nearby feature natural to "
        "this terrain, such as a conifer crown, branching tree or sharply defined rock. Let it rise "
        "from a side or the lower foreground into the upper-middle clock area, overlapping a small "
        "part of the future digits. Leave the central opening wide enough for both pairs of digits. "
        "Let the strongest outline cross just one outer corner of this zone. Lead the eye from the "
        "lower third toward the horizon through a clear middle distance."
        if base_frame else
        "Maintain the existing vertical 9:19.5 framing. Preserve the outline and position of the "
        "foreground feature rising into the upper-middle clock area. Keep its partial overlap and "
        "the open space around it consistent as light and weather change. Put listed accents below "
        "the clock where their footing allows. Retain the layering of near branches, middle-distance "
        "landmarks and the far skyline without adding a second foreground feature."
    )
    portrait_rules = (
        "\n\nIPHONE PORTRAIT COMPOSITION: IPHONE LOCK-SCREEN DEPTH EFFECT: " + framing +
        " Use crisp natural contours and tonal separation from distant scenery for subject detection. "
        "Let finer branches remain distinct against softer layers behind them. Preserve the forecast "
        "sky even behind the clock, including cloud cover, precipitation and fog. Keep key weather "
        "features legible outside the clock area where possible. Favor a simple patch of tone for "
        "the date above the digits. Keep fine detail away from the lower corners reserved for controls. "
        "At phone scale, use subtle differences in hue and edge sharpness to distinguish adjacent forms "
        "even when their values are close. Use local contrast within the available "
        "light for readability. "
        "Keep silhouette gaps recognizable on a dimmed display. "
        "The clock area is a placement guide only. Leave the artwork free of clock graphics and interface elements."
    )
    return base + portrait_rules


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
    if not args.dry_run and quiet_hours():
        raise SystemExit(QUIET_EXIT)
    lat, lon, timezone, place = load_location()
    now, weather, daily, timezone, forecast_time = gen.fetch_weather(lat, lon, timezone)
    outdir = Path(args.output_dir)
    # Hold the lock through publication and history update.
    lock = gen.generation_lock(outdir, args.dry_run)
    try:
        render(args, outdir, now, weather, daily, lat, lon, place, forecast_time)
    finally:
        if lock:
            lock.close()


def render(args, outdir, now, weather, daily, lat, lon, place, forecast_time):
    scene, reference = gen.daily_plan(outdir, now)
    prompt = make_iphone_prompt(now, weather, daily, scene, lat, lon, base_frame=reference is None)

    print("Device: iPhone portrait")
    model = gen.daily_model(reference)
    print("Model:", model)
    prompt = gen.edit_prompt(prompt, reference)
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
    # The weather request or lock wait may have crossed 22:00.
    if quiet_hours():
        raise SystemExit(QUIET_EXIT)
    image_bytes = gen.generate(prompt, env, args.width, args.height, args.timeout, reference, model=model)
    if reference is None:
        first_frame = gen.thumbnail(image_bytes)
    saved = publish(image_bytes, outdir, now)
    if reference is None:
        gen.save_daily(outdir, now, scene, first_frame)
    print("\nSaved:", saved)
    print("Published:", outdir / "latest.jpg")
    print("Image bytes:", len(image_bytes))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("ERROR:", exc, file=sys.stderr)
        sys.exit(1)
