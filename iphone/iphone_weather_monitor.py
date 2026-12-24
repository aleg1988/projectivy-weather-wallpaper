#!/usr/bin/env python3
"""Independent iPhone GPS weather monitor; never reads or changes TV state."""

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import weather_prompt_generator as gen
import iphone_weather_prompt_generator as portrait

HOME = Path.home()
STATE = HOME / "iphone_weather_monitor_state.json"
LOCATION_FILE = HOME / "iphone_weather_location.json"
GENERATOR = HOME / "iphone_weather_prompt_generator.py"
LOCATION_CHANGE_KM = 2.0
WALLPAPERS = Path("/var/www/html/iphone-wallpapers")


def load_location():
    """Require the iPhone GPS file; never fall back to TV coordinates or a city."""
    try:
        data = json.loads(LOCATION_FILE.read_text(encoding="utf-8"))
        lat = float(data["latitude"])
        lon = float(data["longitude"])
        label = str(data.get("label") or "iPhone GPS").strip()[:100]
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            "iPhone GPS location is missing or invalid: " + str(LOCATION_FILE)
        ) from exc
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise RuntimeError("iPhone GPS coordinates are outside valid ranges.")
    return lat, lon, "auto", label


MAX_IMAGE_AGE_SECONDS = 2 * 60 * 60


def refresh_reason(now):
    """Use the published image, including manual updates, in the location's zone."""
    try:
        published = (WALLPAPERS / "latest.jpg").stat().st_mtime
    except FileNotFoundError:
        return "missing latest.jpg"
    if gen.daily_state(WALLPAPERS, now)[0] is None:
        return "new local day or missing daily reference"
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


def distance_km(lat1, lon1, lat2, lon2):
    radius = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius * math.asin(min(1.0, math.sqrt(a)))


def save_state(state):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=STATE.name + ".", suffix=".tmp", dir=str(STATE.parent))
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


def main():
    parser = argparse.ArgumentParser(description="Monitor iPhone GPS weather and refresh its wallpaper after significant changes.")
    parser.add_argument("--dry-run", action="store_true", help="Check conditions without saving state or generating.")
    parser.add_argument("--force", action="store_true", help="Generate a new iPhone wallpaper regardless of changes.")
    args = parser.parse_args()

    if portrait.quiet_hours():
        return

    lat, lon, tz_name, place = load_location()
    now, weather, daily, tz_name, forecast_time = gen.fetch_weather(lat, lon, tz_name)
    current = make_snapshot(weather)
    period = day_period(now, lat, lon)

    print("Device: iPhone")
    print("Location:", place, f"({lat:.6f}, {lon:.6f})")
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
                "latitude": lat,
                "longitude": lon,
                "last_generated": None,
            })
            print("iPhone baseline saved. No image generated.")
        return

    baseline = baseline or current
    previous_period = state.get("period", period)
    weather_reason = significant_change(baseline, current)
    time_changed = previous_period != period
    old_lat = state.get("latitude")
    old_lon = state.get("longitude")
    moved_km = (
        distance_km(float(old_lat), float(old_lon), lat, lon)
        if old_lat is not None and old_lon is not None else 0.0
    )
    location_changed = moved_km >= LOCATION_CHANGE_KM

    if location_changed:
        reason = f"iPhone location changed by {moved_km:.1f} km"
    elif weather_reason and time_changed:
        reason = weather_reason + " and solar-light phase changed"
    elif weather_reason:
        reason = weather_reason
    elif time_changed:
        reason = "solar-light phase changed: " + str(previous_period) + " -> " + period
    else:
        reason = None

    if due:
        reason = due
    if args.force:
        reason = "forced iPhone wallpaper refresh"

    if not reason:
        print("No significant change. Wallpaper is under 2 hours old.")
        return

    print("Significant change:", reason)
    pause = gen.cloudflare_pause()
    if pause:
        print(pause)
        return
    if args.dry_run:
        print("Dry run: generation would start, but no image was generated and state was not changed.")
        return

    if not GENERATOR.is_file():
        raise RuntimeError("iPhone generator not found: " + str(GENERATOR))

    print("Starting independent iPhone wallpaper generator...")
    result = subprocess.run(
        [sys.executable, str(GENERATOR)],
        cwd=str(HOME),
        check=False,
    )
    if result.returncode == portrait.QUIET_EXIT:
        return
    if result.returncode != 0:
        raise SystemExit(result.returncode)

    state.update({
        "baseline": current,
        "period": period,
        "latitude": lat,
        "longitude": lon,
        "last_generated": datetime.now(timezone.utc).timestamp(),
    })
    save_state(state)
    print("iPhone generation succeeded. Weather baseline updated.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("ERROR:", exc, file=sys.stderr)
        sys.exit(1)
