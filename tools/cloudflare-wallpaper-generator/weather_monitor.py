#!/usr/bin/env python3
"""Refresh Projectivy wallpaper on changes or after two hours."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import weather_prompt_generator as gen

CITY = "Kharkiv"
STATE = Path.home() / "weather_monitor_state.json"
LOCATION_FILE = Path.home() / "weather_location.json"


def load_location():
    """Use the latest location sent by Projectivy, falling back to Kharkiv."""
    if LOCATION_FILE.exists():
        try:
            data = json.loads(LOCATION_FILE.read_text(encoding="utf-8"))
            label = str(data["label"]).strip()[:100]
            lat = float(data["latitude"])
            lon = float(data["longitude"])
            if label and -90 <= lat <= 90 and -180 <= lon <= 180:
                return lat, lon, "auto", label
        except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
            print("Warning: invalid weather_location.json; using fallback city.")
    return gen.geocode(CITY)
GENERATOR = Path(__file__).with_name("weather_prompt_generator.py")
WALLPAPERS = Path.home() / "weather-wallpapers"
RETAIN_IMAGES = 10


MAX_IMAGE_AGE_SECONDS = 2 * 60 * 60


def refresh_reason(now):
    """Use the published image, including manual updates, in the location's zone."""
    try:
        published = (WALLPAPERS / "latest.jpg").stat().st_mtime
    except FileNotFoundError:
        return "missing latest.jpg"
    previous = datetime.fromtimestamp(published, now.tzinfo)
    if previous.date() != now.date() and gen.holiday_description(previous) != gen.holiday_description(now):
        return "holiday period changed"
    if now.timestamp() - published >= MAX_IMAGE_AGE_SECONDS:
        return "wallpaper is at least 2 hours old"
    return None


def weather_category(code):
    code = int(code or 0)
    if code in (0, 1):
        return "clear"
    if code in (2, 3):
        return "cloudy"
    if code in (45, 48):
        return "fog"
    if code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        return "rain"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (95, 96, 99):
        return "storm"
    return "other-" + str(code)


def make_snapshot(weather):
    code = int(weather.get("weather_code") or 0)
    rain = max(
        float(weather.get("rain") or 0),
        float(weather.get("showers") or 0),
        float(weather.get("precipitation") or 0),
    )
    snow = float(weather.get("snowfall") or 0)
    if snow >= 0.1 or code in (71, 73, 75, 77, 85, 86):
        precipitation = "snow"
    elif rain >= 0.1 or code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        precipitation = "rain"
    elif code in (95, 96, 99):
        precipitation = "storm"
    else:
        precipitation = "none"

    cloud = weather.get("cloud_cover")
    humidity = weather.get("relative_humidity_2m")
    temperature = weather.get("temperature_2m")
    wind = weather.get("wind_speed_10m")
    gusts = weather.get("wind_gusts_10m")

    def band(value, limits, labels):
        if value is None:
            return "unknown"
        value = float(value)
        for limit, label in zip(limits, labels):
            if value < limit:
                return label
        return labels[-1]

    if code in (95, 96, 99):
        precipitation_intensity = "storm"
    elif code in (65, 67, 82, 75, 86):
        precipitation_intensity = "heavy"
    elif code in (53, 63, 73, 81):
        precipitation_intensity = "moderate"
    elif precipitation != "none":
        precipitation_intensity = "light"
    else:
        precipitation_intensity = "none"

    return {
        "category": weather_category(code),
        "precipitation": precipitation,
        "precipitation_intensity": precipitation_intensity,
        "cloud_band": band(cloud, (15, 40, 70), ("clear", "partly_cloudy", "mostly_cloudy", "overcast")),
        "humidity_band": band(humidity, (35, 60, 80), ("dry", "normal", "humid", "very_humid")),
        "temperature_band": band(temperature, (-5, 0, 5, 15, 25), ("severe_frost", "freezing", "cold", "cool", "mild", "warm")),
        "wind_band": band(wind, (10, 20, 35, 50), ("calm", "light", "moderate", "strong", "very_strong")),
        "gust_band": band(gusts, (25, 40, 60), ("light", "moderate", "strong", "severe")),
        "cloud": cloud,
        "temperature": temperature,
        "wind": wind,
        "gusts": gusts,
    }


def significant_change(old, new):
    if old["category"] != new["category"]:
        return "weather type changed"
    if old["precipitation"] != new["precipitation"]:
        return "precipitation changed"

    event_fields = (
        ("precipitation_intensity", "precipitation intensity changed"),
        ("cloud_band", "sky condition changed"),
        ("humidity_band", "air humidity category changed"),
        ("temperature_band", "temperature crossed a seasonal threshold"),
        ("wind_band", "wind strength category changed"),
        ("gust_band", "wind gust strength category changed"),
    )
    for key, reason in event_fields:
        if old.get(key) != new.get(key):
            return reason

    checks = (
        ("cloud", 25, "cloud cover changed by at least 25 percentage points"),
        ("temperature", 4, "temperature changed by at least 4 C"),
        ("wind", 15, "wind speed changed by at least 15 km/h"),
        ("gusts", 20, "wind gusts changed by at least 20 km/h"),
    )
    for key, threshold, reason in checks:
        before, after = old.get(key), new.get(key)
        if before is not None and after is not None:
            if abs(float(after) - float(before)) >= threshold:
                return reason
    return None



def day_period(now, latitude, longitude):
    """Classify actual solar-light stages from the sun's geometric altitude."""
    altitude = gen.solar_altitude_degrees(now, latitude, longitude)
    if altitude <= -18:
        return "astronomical_night"
    if altitude <= -12:
        return "nautical_twilight"
    if altitude <= -6:
        return "civil_twilight"
    if altitude < 0:
        return "sunrise_sunset_twilight"
    if altitude < 6:
        return "low_sun_golden_hour"
    return "daylight"

def save_state(state):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=STATE.name + ".", suffix=".tmp", dir=str(STATE.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(state, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.replace(temp_name, STATE)
    except Exception:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def publish_latest():
    images = [
        path for path in WALLPAPERS.glob("weather-*.jpg")
        if path.is_file() and path.name != "latest.jpg"
    ]
    if not images:
        raise RuntimeError("No generated wallpaper found to publish.")
    newest = max(images, key=lambda path: path.stat().st_mtime)
    latest = WALLPAPERS / "latest.jpg"
    temporary = WALLPAPERS / ".latest.jpg.tmp"
    try:
        temporary.unlink(missing_ok=True)
        temporary.symlink_to(newest.name)
        os.replace(temporary, latest)
    finally:
        temporary.unlink(missing_ok=True)
    print("Published latest wallpaper:", newest.name)


def cleanup_old_images():
    """Keep only the ten newest generated wallpapers."""
    images = sorted(
        (
            path for path in WALLPAPERS.glob("weather-*.jpg")
            if path.is_file()
        ),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for old_image in images[RETAIN_IMAGES:]:
        old_image.unlink()
        print("Deleted old wallpaper:", old_image.name)


def main():
    parser = argparse.ArgumentParser(
        description="Monitor Kharkiv weather and generate on changes or after two hours."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Check conditions and show the decision without saving state or generating.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Generate and publish a new wallpaper regardless of changes or image age.",
    )
    args = parser.parse_args()

    lat, lon, tz_name, place = load_location()
    location_key = f"{lat:.5f},{lon:.5f}"
    now, weather, daily, tz_name, forecast_time = gen.fetch_weather(
        lat, lon, tz_name
    )
    current = make_snapshot(weather)
    period = day_period(now, lat, lon)

    print("Location:", place)
    print("Local time:", now.isoformat())
    print("Forecast hour:", forecast_time)
    print("Weather:", gen.describe_weather(now, weather))
    print("Snapshot:", json.dumps(current, ensure_ascii=False))
    print("Day period:", period)

    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    baseline = state.get("baseline")

    due = refresh_reason(now)
    if not baseline and not (due or args.force):
        print("No baseline exists. The first normal run will save it without generating.")
        if not args.dry_run:
            save_state({
                "baseline": current,
                "period": period,
                "last_generated": None,
                "location": location_key
            })
            print("Baseline and day period saved. No image generated.")
        return

    baseline = baseline or current
    previous_period = state.get("period", period)
    if previous_period is None:
        print("No saved day period. Initializing without a time-based generation.")
        previous_period = period
        if not args.dry_run:
            state["period"] = period
            save_state(state)

    weather_reason = significant_change(baseline, current)
    time_changed = previous_period != period
    location_changed = state.get("location") != location_key

    if location_changed:
        reason = "location changed: " + place
    elif weather_reason and time_changed:
        reason = weather_reason + " and day period changed"
    elif weather_reason:
        reason = weather_reason
    elif time_changed:
        reason = "day period changed: " + previous_period + " -> " + period
    else:
        reason = None

    if due:
        reason = due
    if args.force:
        reason = "forced wallpaper refresh"

    if not reason:
        print("No significant change. Wallpaper is under 2 hours old.")
        return

    print("Significant change:", reason)

    if args.dry_run:
        print("Dry run: generation would start, but no image was generated.")
        return

    print("Starting wallpaper generator...")
    result = subprocess.run(
        [
            sys.executable, str(GENERATOR),
            "--lat", str(lat),
            "--lon", str(lon),
            "--timezone", tz_name,
            "--place", place,
        ],
        cwd=str(Path.home()),
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(result.returncode)

    publish_latest()
    cleanup_old_images()
    state["baseline"] = current
    state["period"] = period
    state["last_generated"] = datetime.now(timezone.utc).timestamp()
    state["location"] = location_key
    save_state(state)
    print("Generation succeeded. Weather baseline updated.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("ERROR:", exc, file=sys.stderr)
        sys.exit(1)
