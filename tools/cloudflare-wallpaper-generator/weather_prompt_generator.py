#!/usr/bin/env python3
# Automatic weather landscape generator for Projectivy / Cloudflare Workers AI.
# Python 3.10+. Credentials stay in /etc/cloudflare-ai.env.

import argparse
import base64
import json
import os
import random
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
GEOCODING = "https://geocoding-api.open-meteo.com/v1/search"
MODEL = "@cf/black-forest-labs/flux-2-klein-4b"

SNOW_COVER_M = 0.01  # Open-Meteo reports snow depth in metres; 1 cm for settled cover.

HOURLY = [
    "temperature_2m", "relative_humidity_2m", "dew_point_2m",
    "apparent_temperature", "precipitation_probability", "precipitation",
    "rain", "showers", "snowfall", "snow_depth", "weather_code",
    "pressure_msl", "cloud_cover", "cloud_cover_low", "cloud_cover_mid",
    "cloud_cover_high", "visibility", "wind_speed_10m",
    "wind_direction_10m", "wind_gusts_10m", "uv_index", "is_day",
    "sunshine_duration", "cape", "freezing_level_height",
    "lightning_potential", "shortwave_radiation"
]
DAILY = ["sunrise", "sunset", "daylight_duration"]

WMO = {
    0: "clear sky", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "moderate drizzle", 55: "dense drizzle",
    56: "light freezing drizzle", 57: "dense freezing drizzle",
    61: "light rain", 63: "moderate rain", 65: "heavy rain",
    66: "light freezing rain", 67: "heavy freezing rain",
    71: "light snow", 73: "moderate snow", 75: "heavy snow",
    77: "snow grains", 80: "light rain showers",
    81: "moderate rain showers", 82: "violent rain showers",
    85: "light snow showers", 86: "heavy snow showers",
    95: "thunderstorm", 96: "thunderstorm with slight hail",
    99: "thunderstorm with heavy hail"
}

SEASONS = {
    1: "midwinter, muted cold-season colors, bare deciduous trees",
    2: "late winter, subtle first signs of the approaching spring",
    3: "early spring transition, restrained fresh growth",
    4: "spring, fresh leaves, vivid young vegetation",
    5: "late spring, lush green vegetation and flowering details",
    6: "early summer, rich green foliage",
    7: "midsummer, dense mature greenery",
    8: "late summer, mature vegetation and warm natural tones",
    9: "early autumn, first golden and amber foliage",
    10: "autumn, rich gold, amber, copper and russet foliage",
    11: "late autumn, fading foliage and subdued earthy colors",
    12: "early winter, cold seasonal palette and dormant vegetation"
}

# Artistic seasonal guidance for distant high elevations only.
WINTER_PEAKS = "Snow caps cover the high summits and upper ridges, with exposed rock on steep faces."
SUMMER_PEAKS = "Mostly bare rocky peaks, with at most a few residual snow patches in the highest shaded gullies."
SUMMIT_SNOW = {
    1: WINTER_PEAKS,
    2: WINTER_PEAKS,
    3: "Broad winter snowfields remain high on the peaks, melting at their lower edges.",
    4: "The snowline has retreated uphill, revealing rock between broken snowfields.",
    5: "Only the highest crests and shaded gullies retain scattered spring snow.",
    6: SUMMER_PEAKS,
    7: SUMMER_PEAKS,
    8: SUMMER_PEAKS,
    9: "Mostly rocky summits with a first trace of snow on the highest tips.",
    10: "A light dusting of snow outlines the high ridges above bare rock.",
    11: "Expanding snow caps cover the summits and upper slopes in uneven bands.",
    12: WINTER_PEAKS,
}


LANDSCAPES = {
    "winter": [
        "a winding asphalt road following the shore of a cold mountain lake, dark evergreen forest, bare birches and layered snow-dusted peaks",
        "a narrow road curving beside a narrow river through a rugged mountain valley, conifers and leafless trees",
        "a quiet mountain reservoir beside a winding road, rocky banks, dark pines and distant layered ridgelines",
        "a road crossing a forested mountain valley beside a slender winter river, with bare branches and rugged peaks",
        "a scenic road along a secluded alpine lake, grassy banks and boulders, dark evergreen slopes and rocky mountains",
        "a winding road above a river gorge, detailed rock faces, winter woodland and distant mountain silhouettes",
        "a mountain pass road descending toward a cold lake, layered cliffs, spruce forests and bare deciduous trees",
        "a quiet road beside a narrow mountain river, dormant grasses, exposed stones, conifers and distant snowy summits"
    ],
    "spring": [
        "a winding road beside a clear mountain lake, budding trees, fresh grass and layered rocky peaks",
        "a narrow road following a lively river through a spring mountain valley, young leaves and flowering banks",
        "a scenic road curving along a lake reflecting fresh green slopes and distant mountains",
        "a forest road beside a stream and small waterfall, mossy rocks, ferns and newly unfurling leaves",
        "a road crossing a lush valley beside a narrow river, blossoming trees and layered mountain ridges",
        "a quiet road along a mountain reservoir, fresh woodland, flowering shrubs and rocky slopes",
        "a winding hillside road overlooking a river bend, spring meadows, young trees and distant peaks",
        "a road through a flowering mountain gorge beside clear flowing water, detailed cliffs and fresh vegetation"
    ],
    "summer": [
        "a sweeping mountain road winding beside a blue alpine lake, dense green forests and distant layered peaks",
        "a scenic asphalt road following a narrow river through a lush mountain valley, detailed banks and forested slopes",
        "a quiet road curving around a lake reflecting mature woodland, rocky cliffs and dramatic distant mountains",
        "a winding road above a clear river gorge, rich summer foliage, textured rock faces and layered peaks",
        "a road along a secluded mountain reservoir, deep green conifers, tall grasses and rugged ridgelines",
        "a forest road crossing a stream on a small stone bridge, mossy rocks, dense foliage and distant mountains",
        "a highland road beside a gently bending river, summer meadows, scattered trees and expansive mountain scenery",
        "a high mountain road above a small blue lake framed by cliffs, meadow grasses and distant ridges"
    ],
    "autumn": [
        "a winding mountain road beside a lake reflecting golden birches, copper foliage and distant layered peaks",
        "a scenic road following an autumn river through a forested mountain valley, amber trees and rocky slopes",
        "a quiet asphalt road curving along a lake, golden and russet woodland, textured cliffs and distant mountains",
        "a road above a river gorge, copper foliage, exposed rock faces and layered autumn mountain ridges",
        "a winding road beside a mountain reservoir, golden trees, dark conifers and muted rocky slopes",
        "a forest road beside a clear stream, mossy rocks, fallen leaves and distant mountain silhouettes",
        "a hillside road overlooking a narrow river bend, amber meadows, autumn woodland and distant peaks",
        "a road through an autumn mountain pass beside a flowing river, richly textured cliffs and golden trees"
    ]
}


STYLE = (
    "Create a full-screen, highly detailed stylized 2D digital environmental "
    "illustration for a large television. Match the look of sophisticated "
    "schematic-painterly landscape concept art: expressive hand-drawn contours, "
    "carefully constructed organic forms, layered shapes, intricate surface detail, "
    "visible fine texture and deliberate light-and-shadow design. The image must "
    "feel illustrated and art-directed, not like a photograph. Build a coherent "
    "panoramic composition with a winding road in the foreground or middle ground, "
    "a short stretch of river or a small lake in the middle distance, and a clearly visible mountain range "
    "in the distance. Give the road believable bends, shoulders and textured "
    "asphalt; give the water distinct banks, weather-appropriate texture and "
    "seasonally correct ice when conditions justify it; give the mountains complex "
    "rock faces, overlapping ridges and carefully shaded slopes. Use distinct "
    "foreground, middle ground and distant background, atmospheric depth, expressive "
    "cloud formations and nuanced cinematic natural light. Richly detailed but "
    "calm enough for a television wallpaper. Edge-to-edge image. Absolutely no "
    "photography, no photorealism, no 3D, no CGI, no vector-flat look, no primitive "
    "geometric shapes, no minimalism, no text, no lettering, no logos, "
    "no dominant buildings, no frame, no border, no poster and no vignette."
)


def http_json(url, timeout=45):
    req = urllib.request.Request(url, headers={"User-Agent": "ProjectivyWeather/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def geocode(city):
    params = urllib.parse.urlencode({
        "name": city, "count": 1, "language": "en", "format": "json"
    })
    data = http_json(GEOCODING + "?" + params)
    results = data.get("results") or []
    if not results:
        raise RuntimeError("City not found by Open-Meteo geocoding: " + city)
    item = results[0]
    return (
        float(item["latitude"]), float(item["longitude"]),
        item.get("timezone", "auto"), item.get("name", city)
    )


def gfs_snow_depth(lat, lon, tz_name, forecast_time):
    """Optional comparison for the same local forecast hour, in metres."""
    params = dict(latitude=lat, longitude=lon, timezone=tz_name,
                  hourly="snow_depth", past_days=1, forecast_days=2)
    try:
        data = http_json("https://api.open-meteo.com/v1/gfs?" +
                         urllib.parse.urlencode(params), timeout=5)
        if data["hourly_units"]["snow_depth"] != "m":
            return None
        hourly = data["hourly"]
        index = hourly["time"].index(forecast_time)
        depth = float(hourly["snow_depth"][index])
        return depth if depth >= 0 else None
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return None


def landscape_snow(hour, hourly, indices, gfs):
    """Visual heuristic, not a measurement. Never subtract melt from forecast depth."""
    depth = hour["snow_depth"]
    if (hour.get("snowfall") or 0) >= 0.1:
        return depth, "active snowfall"
    above_zero = 0
    rain_mm = 0.0
    snow_cm = 0.0
    samples = 0
    fresh_cm = 0.0
    for i in reversed(indices):
        snow = hourly["snowfall"][i]
        if snow is not None:
            samples += 1
            snow_cm += snow
            if i >= indices[-1] - 5:
                fresh_cm += snow
        # Count thaw since the latest appreciable snowfall, at most 48 h.
        if snow_cm < 0.1 and i >= indices[-1] - 47:
            temp = hourly["temperature_2m"][i]
            if temp is not None and temp > 0:
                above_zero += 1
                rain_mm += (hourly["rain"][i] or 0) + (hourly["showers"][i] or 0)

    if fresh_cm >= 1:
        return depth, "recent snowfall"
    mild = (hour.get("temperature_2m") or 0) > 0
    no_snow_week = samples >= 160 and snow_cm < 0.1
    thaw = above_zero >= 24 or (above_zero >= 6 and rain_mm >= 2)
    disputed = gfs is not None and gfs < SNOW_COVER_M
    shallow = depth <= 0.05
    if shallow and (thaw or (mild and no_snow_week)) and (disputed or gfs is None):
        return 0.0, "bare ground after warmth, no supporting second forecast"
    if shallow and disputed and mild and above_zero >= 6:
        return 0.0, "bare ground after thaw, models disagree"
    if disputed or (shallow and (thaw or (mild and no_snow_week))):
        return min(depth, SNOW_COVER_M / 2), "patches only, uncertain cover"
    return depth, "retain forecast cover"


def fetch_weather(lat, lon, timezone):
    params = {
        "latitude": lat, "longitude": lon, "timezone": timezone,
        "forecast_days": 2, "past_days": 7, "hourly": ",".join(HOURLY),
        "daily": ",".join(DAILY), "wind_speed_unit": "kmh",
        "precipitation_unit": "mm"
    }
    data = http_json(OPEN_METEO + "?" + urllib.parse.urlencode(params))
    tz_name = data.get("timezone", "UTC")
    now = datetime.now(ZoneInfo(tz_name))
    times = data["hourly"]["time"]
    idx = min(range(len(times)), key=lambda i: abs(
        datetime.fromisoformat(times[i]).replace(tzinfo=now.tzinfo).timestamp()
        - now.timestamp()
    ))
    hour = {
        key: values[idx] for key, values in data["hourly"].items()
        if key != "time"
    }
    day = data["daily"]
    day_idx = next(
        (i for i, value in enumerate(day["time"])
         if value == now.strftime("%Y-%m-%d")), 0
    )
    daily = {
        key: values[day_idx] for key, values in day.items()
        if key != "time"
    }
    # Track the recent cold spell so water only freezes after sustained sub-zero weather.
    past_indices = []
    for i, value in enumerate(times):
        sample_time = datetime.fromisoformat(value).replace(tzinfo=now.tzinfo)
        if sample_time <= now:
            past_indices.append(i)
    recent_indices = past_indices[-168:]
    temps = [
        data["hourly"]["temperature_2m"][i]
        for i in recent_indices
    ]
    freezing_hours_7d = sum(
        1 for value in temps if value is not None and float(value) <= -3.0
    )
    max_freezing_streak_7d = 0
    current_freezing_streak = 0
    for value in temps:
        if value is not None and float(value) <= -3.0:
            current_freezing_streak += 1
            max_freezing_streak_7d = max(
                max_freezing_streak_7d, current_freezing_streak
            )
        else:
            current_freezing_streak = 0
    consecutive_freezing_hours = 0
    for value in reversed(temps):
        if value is None or float(value) > -3.0:
            break
        consecutive_freezing_hours += 1
    consecutive_warm_hours = 0
    for value in reversed(temps):
        if value is None or float(value) < 1.0:
            break
        consecutive_warm_hours += 1
    # Use only preceding observations for residual wetness and melt cues.
    hourly = data["hourly"]
    prior = [i for i in recent_indices if i < idx]
    hour["prior_rain_mm"] = sum((hourly[k][i] or 0) for i in prior[-3:] for k in ("rain", "showers"))
    last_day = prior[-24:]
    old_depth = max((hourly["snow_depth"][i] or 0 for i in last_day), default=0)
    hour["snow_depth_loss_24h"] = max(0, old_depth - (hour.get("snow_depth") or 0))
    hour["recent_melt"] = old_depth > 0 and any((hourly["temperature_2m"][i] or 0) > 0 for i in last_day)
    hour["freezing_hours_7d"] = freezing_hours_7d
    hour["max_freezing_streak_7d"] = max_freezing_streak_7d
    hour["consecutive_freezing_hours"] = consecutive_freezing_hours
    hour["consecutive_warm_hours"] = consecutive_warm_hours
    depth = hour.get("snow_depth") or 0
    if depth > 0:
        gfs = gfs_snow_depth(lat, lon, tz_name, times[idx])
        visual, reason = landscape_snow(hour, data["hourly"], recent_indices, gfs)
        hour["landscape_snow_m"] = visual
        comparison = "unavailable" if gfs is None else f"{gfs * 100:.1f} cm"
        print(f"Snow: Open-Meteo {depth * 100:.1f} cm, GFS {comparison}, {reason}")
    return now, hour, daily, data.get("timezone", tz_name), times[idx]


def moon_description(now, weather=None, latitude=None, longitude=None):
    """Describe the Moon only when it is actually above the local horizon."""
    import math

    if latitude is None or longitude is None:
        return "moon position unavailable; do not show the Moon or moonlight"

    # Low-precision lunar coordinates (adequate for a visual above/below-horizon check).
    utc_now = now.astimezone(timezone.utc)
    j2000 = datetime(2000, 1, 1, 12, 0, tzinfo=timezone.utc)
    jd = 2451545.0 + (utc_now - j2000).total_seconds() / 86400.0
    days = jd - 2451545.0
    rad = math.pi / 180.0

    mean_longitude = (218.316 + 13.176396 * days) % 360.0
    mean_anomaly = (134.963 + 13.064993 * days) % 360.0
    argument_latitude = (93.272 + 13.229350 * days) % 360.0
    lunar_longitude = mean_longitude + 6.289 * math.sin(mean_anomaly * rad)
    lunar_latitude = 5.128 * math.sin(argument_latitude * rad)
    obliquity = 23.439 - 0.0000004 * days

    lon_r = lunar_longitude * rad
    lat_r = lunar_latitude * rad
    obl_r = obliquity * rad
    right_ascension = math.atan2(
        math.sin(lon_r) * math.cos(obl_r) - math.tan(lat_r) * math.sin(obl_r),
        math.cos(lon_r)
    )
    declination = math.asin(
        math.sin(lat_r) * math.cos(obl_r)
        + math.cos(lat_r) * math.sin(obl_r) * math.sin(lon_r)
    )

    # Greenwich mean sidereal time and local hour angle.
    t = (jd - 2451545.0) / 36525.0
    gmst = (
        280.46061837 + 360.98564736629 * days
        + 0.000387933 * t * t - t * t * t / 38710000.0
    ) % 360.0
    hour_angle = ((gmst + float(longitude)) * rad - right_ascension + math.pi) % (2 * math.pi) - math.pi
    lat_obs = float(latitude) * rad
    sin_altitude = (
        math.sin(lat_obs) * math.sin(declination)
        + math.cos(lat_obs) * math.cos(declination) * math.cos(hour_angle)
    )
    altitude = math.degrees(math.asin(max(-1.0, min(1.0, sin_altitude))))

    # Approximate illuminated fraction of the lunar disc.
    epoch = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)
    synodic_month = 29.530588853
    age = ((utc_now - epoch).total_seconds() / 86400.0) % synodic_month
    phase = age / synodic_month
    illumination = (1.0 - math.cos(2.0 * math.pi * phase)) / 2.0
    if illumination < 0.04:
        phase_name = "new moon"
    elif illumination > 0.96:
        phase_name = "full moon"
    elif phase < 0.25:
        phase_name = "waxing crescent"
    elif phase < 0.5:
        phase_name = "waxing gibbous"
    elif phase < 0.75:
        phase_name = "waning gibbous"
    else:
        phase_name = "waning crescent"

    if altitude <= 0.0:
        return (
            f"the Moon is below the local horizon (altitude {altitude:.1f} degrees); "
            "do not show the Moon or moonlight"
        )
    if illumination < 0.04:
        return "new moon; no visible lunar disc and no meaningful moonlight"

    weather = weather or {}
    cloud_values = [
        value for value in (
            weather.get("cloud_cover"), weather.get("cloud_cover_low"),
            weather.get("cloud_cover_mid"), weather.get("cloud_cover_high")
        ) if value is not None
    ]
    if (int(weather.get("weather_code") or 0) in (3, 45, 48) or
            (cloud_values and max(float(value) for value in cloud_values) >= 65)):
        return (
            f"{phase_name}, {illumination * 100:.0f}% illuminated; "
            "the Moon is above the horizon but hidden by dense cloud; "
            "do not show a visible lunar disc or direct moonlight"
        )

    if illumination < 0.08:
        light_text = "almost no natural moonlight; keep the night genuinely dark"
    elif illumination < 0.30:
        light_text = "extremely faint moonlight with only tiny restrained highlights"
    elif illumination < 0.65:
        light_text = "weak moonlight, very dark shadows and a few faint silver-blue highlights"
    else:
        light_text = "restrained moonlight with narrow dim silver-blue highlights, never broad illumination"

    return (
        f"the Moon is above the local horizon at altitude {altitude:.1f} degrees; "
        f"lunar phase {phase_name}, approximately {illumination * 100:.0f}% illuminated; "
        f"{light_text}. Show it only as a naturally placed, correctly scaled object; "
        "moonlight affects only exposed surfaces and never brightens the whole landscape"
    )


def solar_altitude_degrees(now, latitude, longitude):
    """Calculate the Sun's geometric altitude for this instant and GPS position."""
    import math

    utc_now = now.astimezone(timezone.utc)
    timestamp = utc_now.timestamp()
    julian_day = 2440587.5 + timestamp / 86400.0
    century = (julian_day - 2451545.0) / 36525.0

    mean_longitude = (280.46646 + century * (36000.76983 + 0.0003032 * century)) % 360.0
    mean_anomaly = 357.52911 + century * (35999.05029 - 0.0001537 * century)
    eccentricity = 0.016708634 - century * (0.000042037 + 0.0000001267 * century)
    anomaly_rad = math.radians(mean_anomaly)

    equation_center = (
        math.sin(anomaly_rad) * (1.914602 - century * (0.004817 + 0.000014 * century))
        + math.sin(2.0 * anomaly_rad) * (0.019993 - 0.000101 * century)
        + math.sin(3.0 * anomaly_rad) * 0.000289
    )
    true_longitude = mean_longitude + equation_center
    omega = 125.04 - 1934.136 * century
    apparent_longitude = (
        true_longitude - 0.00569 - 0.00478 * math.sin(math.radians(omega))
    )

    mean_obliquity = (
        23.0
        + (26.0 + (
            21.448 - century * (
                46.815 + century * (0.00059 - century * 0.001813)
            )
        ) / 60.0) / 60.0
    )
    corrected_obliquity = mean_obliquity + 0.00256 * math.cos(math.radians(omega))
    declination = math.asin(
        math.sin(math.radians(corrected_obliquity))
        * math.sin(math.radians(apparent_longitude))
    )

    y = math.tan(math.radians(corrected_obliquity) / 2.0) ** 2
    l0 = math.radians(mean_longitude)
    eq_time = 4.0 * math.degrees(
        y * math.sin(2.0 * l0)
        - 2.0 * eccentricity * math.sin(anomaly_rad)
        + 4.0 * eccentricity * y * math.sin(anomaly_rad) * math.cos(2.0 * l0)
        - 0.5 * y * y * math.sin(4.0 * l0)
        - 1.25 * eccentricity * eccentricity * math.sin(2.0 * anomaly_rad)
    )

    utc_minutes = (
        utc_now.hour * 60.0 + utc_now.minute
        + utc_now.second / 60.0 + utc_now.microsecond / 60000000.0
    )
    true_solar_minutes = (utc_minutes + eq_time + 4.0 * float(longitude)) % 1440.0
    hour_angle = true_solar_minutes / 4.0 - 180.0
    hour_angle_rad = math.radians(hour_angle)
    latitude_rad = math.radians(float(latitude))

    cos_zenith = (
        math.sin(latitude_rad) * math.sin(declination)
        + math.cos(latitude_rad) * math.cos(declination) * math.cos(hour_angle_rad)
    )
    return 90.0 - math.degrees(math.acos(max(-1.0, min(1.0, cos_zenith))))


def time_description(now, daily, weather=None, latitude=None, longitude=None):
    cloud = (weather or {}).get("cloud_cover")
    if cloud is None:
        light = "natural atmospheric lighting"
    elif cloud <= 20:
        light = "clear sky and direct natural sunlight"
    elif cloud <= 50:
        light = "partly cloudy sky and soft intermittent sunlight"
    elif cloud <= 85:
        light = "mostly cloudy sky and soft diffused daylight"
    else:
        light = "fully overcast sky and uniform diffused daylight, no direct sunbeams"

    def moon_suffix():
        return "; " + moon_description(now, weather, latitude, longitude)

    # Solar phases are calculated from the current timestamp and GPS coordinates.
    # Open-Meteo sunrise/sunset remain useful descriptive context, but never
    # determine a fixed-duration twilight or night cutoff.
    if latitude is not None and longitude is not None:
        altitude = solar_altitude_degrees(now, latitude, longitude)
        sunrise = daily.get("sunrise")
        sunset = daily.get("sunset")
        solar_context = ""
        if sunrise and sunset:
            sr = datetime.fromisoformat(sunrise).replace(tzinfo=now.tzinfo)
            ss = datetime.fromisoformat(sunset).replace(tzinfo=now.tzinfo)
            daylight_seconds = daily.get("daylight_duration")
            if daylight_seconds is not None:
                daylight_minutes = int(float(daylight_seconds) // 60)
                daylight_hours, daylight_remainder = divmod(daylight_minutes, 60)
                solar_context = (
                    f"local sunrise {sr:%H:%M}, sunset {ss:%H:%M}, "
                    f"daylight {daylight_hours} hours {daylight_remainder} minutes"
                )
            else:
                solar_context = f"local sunrise {sr:%H:%M}, sunset {ss:%H:%M}"
            solar_context += "; solar phase is calculated dynamically from current GPS coordinates and date"

        context = (solar_context + "; ") if solar_context else ""
        if altitude > 6.0:
            if altitude < 12.0:
                return "low-angle daylight near sunrise or sunset; " + context + light
            return "daylight; " + context + light
        if altitude > 0.0:
            return "low-angle daylight near sunrise or sunset; " + context + light
        if altitude > -6.0:
            return (
                "civil twilight, gradual natural transition between daylight and darkness; "
                + context + "keep the landscape visible with subdued horizon light"
                + moon_suffix()
            )
        if altitude > -12.0:
            return (
                "nautical twilight, noticeably dimmer blue-hour sky; "
                + context + "darkening landscape with remaining natural sky glow"
                + moon_suffix()
            )
        if altitude > -18.0:
            return (
                "astronomical twilight, very dim pre-night or post-sunset sky; "
                + context + "only a faint residual glow near the horizon"
                + moon_suffix()
            )
        return (
            "astronomical night; genuinely dark rural conditions; "
            + context + moon_suffix()
        )

    # If GPS coordinates are unavailable, do not invent a local solar phase.
    return "natural lighting phase unavailable; do not assume night from the clock alone; " + light

def _number(data, key):
    value = data.get(key)
    return float(value) if value is not None else None


def describe_weather(now, w):
    code = int(w.get("weather_code") or 0)
    parts = [WMO.get(code, "changeable weather")]
    temp = _number(w, "temperature_2m")
    feels = _number(w, "apparent_temperature")
    humidity = _number(w, "relative_humidity_2m")
    dew = _number(w, "dew_point_2m")
    cloud = _number(w, "cloud_cover")
    low = _number(w, "cloud_cover_low")
    mid = _number(w, "cloud_cover_mid")
    high = _number(w, "cloud_cover_high")
    visibility = _number(w, "visibility")
    wind = _number(w, "wind_speed_10m")
    gust = _number(w, "wind_gusts_10m")
    direction = _number(w, "wind_direction_10m")
    rain = _number(w, "rain") or 0
    showers = _number(w, "showers") or 0
    snow = _number(w, "snowfall") or 0
    precip = _number(w, "precipitation") or 0
    probability = _number(w, "precipitation_probability")
    snow_depth = w.get("landscape_snow_m", w.get("snow_depth")) or 0
    uv = _number(w, "uv_index")
    is_day = bool(w.get("is_day"))

    if temp is not None:
        parts.append(f"air temperature {temp:.1f} degrees Celsius")
    if feels is not None and temp is not None and abs(feels - temp) >= 3:
        parts.append(f"feels like {feels:.1f} degrees Celsius")
    if humidity is not None:
        if humidity >= 90:
            parts.append("very humid air")
        elif humidity <= 30:
            parts.append("dry clear-feeling air")

    if cloud is not None:
        if cloud <= 10:
            parts.append("almost cloudless sky")
        elif cloud <= 35:
            parts.append("mostly open sky with scattered clouds")
        elif cloud <= 70:
            parts.append("partly cloudy sky")
        elif cloud <= 90:
            parts.append("extensive cloud cover")
        else:
            parts.append("dense overcast cloud ceiling")
    layers = []
    if low is not None and low >= 65:
        layers.append("low cloud layer")
    if mid is not None and mid >= 65:
        layers.append("thick middle-level cloud layer")
    if high is not None and high >= 65:
        layers.append("high cloud veil")
    if layers:
        parts.append(", ".join(layers))

    if visibility is not None:
        if visibility < 1000:
            parts.append("very dense fog with strongly limited visibility")
        elif visibility < 3000:
            parts.append("fog and haze reducing distant visibility")
        elif visibility < 6000:
            parts.append("light atmospheric haze in the distance")

    if wind is not None:
        season = season_name(now.month)
        if season == "winter":
            wind_phrases = (
                "cold still air, bare branches and dormant grass nearly motionless",
                "light winter breeze stirring bare branches and dormant grass",
                "brisk winter wind swaying bare branches and moving dry grass",
                "strong winter wind bending flexible bare branches and roughening exposed water",
                "very strong winter wind bending trees and driving loose surface snow only where snow is present"
            )
        elif season == "spring":
            wind_phrases = (
                "still spring air and delicate new growth nearly motionless",
                "light spring breeze stirring fresh leaves and young grass",
                "brisk spring wind moving young tree crowns and rippling water",
                "strong spring wind bending flexible branches and roughening water",
                "very strong spring wind bending tree crowns and sweeping across open terrain"
            )
        elif season == "summer":
            wind_phrases = (
                "still summer air and nearly motionless foliage",
                "gentle summer breeze moving leaves and grass",
                "fresh summer wind visibly moving tree crowns and rippling water",
                "strong summer wind bending branches and roughening water",
                "very strong summer wind bending tree crowns and sweeping across open terrain"
            )
        else:
            wind_phrases = (
                "still autumn air and nearly motionless foliage",
                "light autumn breeze stirring fading leaves and dry grass",
                "fresh autumn wind moving tree crowns and carrying a few fallen leaves",
                "strong autumn wind bending branches and scattering fallen leaves",
                "very strong autumn wind bending trees and sweeping leaves across open ground"
            )
        if wind < 5:
            parts.append(wind_phrases[0])
        elif wind < 15:
            parts.append(wind_phrases[1])
        elif wind < 30:
            parts.append(wind_phrases[2])
        elif wind < 45:
            parts.append(wind_phrases[3])
        else:
            parts.append(wind_phrases[4])
    if gust is not None and gust >= 30:
        parts.append(f"wind gusts reaching about {gust:.0f} km/h")
    if direction is not None and wind is not None and wind >= 10:
        compass = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
        parts.append("wind coming from " + compass[int((direction + 22.5) // 45) % 8])

    if snow > 0 or code in (71, 73, 75, 77, 85, 86):
        intensity = "heavy" if code in (75, 86) or snow >= 2 else (
            "moderate" if code in (73, 85) or snow >= 0.5 else "light"
        )
        parts.append(f"{intensity} snowfall with visible snowflakes")
    elif rain > 0 or showers > 0 or precip > 0 or code in (
        51, 53, 55, 61, 63, 65, 80, 81, 82
    ):
        amount = max(rain, showers, precip)
        intensity = "heavy" if code in (65, 82) or amount >= 4 else (
            "moderate" if code in (53, 63, 81) or amount >= 1 else "light"
        )
        parts.append(
            f"{intensity} rain, wet rocks and paths, reflective puddles "
            "and visible raindrop rings on open water"
        )
    elif probability is not None and probability >= 65:
        parts.append(
            "unstable rain-threatening atmosphere, but do not show rainfall "
            "unless current conditions indicate it"
        )

    if snow_depth >= SNOW_COVER_M:
        parts.append(f"existing settled snow cover on the ground, about {snow_depth * 100:.1f} cm deep")
    elif snow_depth > 0:
        parts.append("very thin patchy remnants of snow in shaded places")
    if code in (45, 48) or (
        visibility is not None and visibility < 1500
        and humidity is not None and humidity >= 90
    ):
        parts.append("fog banks drifting through low areas and between trees")
    elif temp is not None and humidity is not None and dew is not None and humidity >= 96 and abs(temp - dew) <= 1.5:
        parts.append("moist air with possible delicate mist near water")

    if code in (56, 57, 66, 67):
        parts.append("freezing precipitation, glaze ice on exposed surfaces")
    if code in (96, 99):
        parts.append("hail in the storm, represented subtly and at realistic scale")
    if code >= 95:
        parts.append(
            "thunderstorm clouds with distant lightning; dramatic but physically "
            "plausible, only when the sky conditions support it"
        )
    if uv is not None and uv >= 6 and is_day:
        parts.append("strong daylight and crisp sunlit highlights where cloud cover allows")
    return "; ".join(parts)


def load_env(path):
    env = {}
    p = Path(path)
    if not p.exists():
        raise RuntimeError(f"Credentials file not found: {path}")
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env[key.strip()] = value.strip().strip('"').strip("'")
    env.update({
        key: value for key, value in os.environ.items()
        if key.startswith("CLOUDFLARE_")
    })
    return env



def orthodox_easter_date(year):
    """Return Orthodox Easter as a Gregorian date."""
    a = year % 4
    b = year % 7
    c = year % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    julian_month = (d + e + 114) // 31
    julian_day = (d + e + 114) % 31 + 1
    julian_date = date(year, julian_month, julian_day)
    gregorian_offset = year // 100 - year // 400 - 2
    return julian_date + timedelta(days=gregorian_offset)


def holiday_description(now):
    """Return restrained Ukrainian and widely observed seasonal holiday styling."""
    current = now.date()
    events = []

    for year in (current.year - 1, current.year, current.year + 1):
        easter = orthodox_easter_date(year)
        vyshyvanka = date(year, 5, 1)
        # The third Thursday of May.
        vyshyvanka += timedelta(days=(3 - vyshyvanka.weekday()) % 7 + 14)
        may_first = date(year, 5, 1)
        first_sunday_offset = (6 - may_first.weekday()) % 7
        mothers_day = may_first + timedelta(days=first_sunday_offset + 7)
        fixed = [
            (date(year, 1, 1), "New Year", "evergreen branches, a few tasteful warm festive lights and small celebratory details"),
            (date(year, 1, 6), "January winter tradition", "a quiet winter waterside atmosphere with evergreen branches, natural ice patterns where weather permits and subtle seasonal details; no religious symbols or ceremonies"),
            (date(year, 2, 14), "Valentine's Day", "a restrained touch of warm red accents and a few heart-shaped natural decorations, never a romantic greeting-card scene"),
            (date(year, 3, 8), "early spring celebration", "early spring flowers and delicate fresh decorative details, understated and natural"),
            (date(year, 6, 28), "Constitution Day of Ukraine", "subtle blue-and-yellow Ukrainian color accents in a small ribbon or floral arrangement, with no text or political banners"),
            (date(year, 8, 23), "Ukrainian Flag Day", "a small tasteful blue-and-yellow ribbon or fabric accent moving naturally in the breeze, no lettering"),
            (date(year, 8, 24), "Ukraine's Independence Day", "subtle blue-and-yellow festive accents and a few seasonal flowers, dignified and understated, no text or banners"),
            (date(year, 10, 31), "Halloween", "a few small carved pumpkins or warm lanterns tucked naturally near a cabin or woodland edge, atmospheric rather than frightening"),
            (date(year, 12, 6), "St Nicholas Day", "a cozy early-winter seasonal atmosphere with evergreen branches, a small lantern and a modest wrapped gift; no religious symbols or figures"),
            (date(year, 12, 25), "Christmas", "tasteful evergreen garlands, a few warm lights, natural winter greenery and understated cozy decorations; no nativity scenes, religious figures or symbols"),
        ]
        events.extend((day, name, motif) for day, name, motif in fixed)
        events.extend([
            (easter - timedelta(days=7), "Spring willow tradition", "fresh willow branches and early spring greenery arranged naturally as a subtle Ukrainian seasonal custom; no religious scenes"),
            (easter - timedelta(days=2), "Quiet spring days", "a calm, understated spring landscape with fresh greenery and a few seasonal flowers; no religious imagery or solemn staged scenes"),
            (easter, "Easter", "a few traditional Ukrainian pysanky eggs, spring flowers and willow branches as small cultural seasonal details; no crosses, churches, religious figures or ceremony"),
            (easter + timedelta(days=39), "Late-spring celebration", "a calm late-spring landscape with fresh greenery and a few seasonal flowers; no religious symbols, buildings or ceremonies"),
            (easter + timedelta(days=49), "Green holiday", "lush late-spring greenery, birch branches and fresh seasonal flowers arranged as subtle Ukrainian seasonal decorations; no religious symbols or ceremonies"),
            (vyshyvanka, "Vyshyvanka Day", "a small traditional Ukrainian embroidered textile detail with authentic restrained ornament, no text"),
            (mothers_day, "Mother's Day", "a modest arrangement of seasonal flowers and soft spring colors"),
        ])

    candidates = []
    for day, name, motif in events:
        delta = (current - day).days
        if -7 <= delta <= -1:
            phase, rank, wording = "pre-holiday", 1, "PRE-HOLIDAY ATMOSPHERE: preparations are just beginning; introduce only a few subtle decorations and signs of anticipation"
        elif 0 <= delta <= 2:
            phase, rank, wording = "holiday", 0, "HOLIDAY ATMOSPHERE: the celebration is present today; use tasteful, clearly recognizable seasonal details"
        elif 3 <= delta <= 5:
            phase, rank, wording = "post-holiday", 2, "AFTER-HOLIDAY ATMOSPHERE: let a few decorations remain naturally, slightly subdued, as the landscape gently returns to its ordinary seasonal character"
        else:
            continue
        candidates.append((rank, abs(delta), day, name, motif, wording, phase))

    if not candidates:
        return ""
    _, _, day, name, motif, wording, phase = min(candidates)
    return (
        f"{name} ({phase}, event date {day.isoformat()}). {wording}. "
        f"Visual motif: {motif}. Keep the holiday treatment integrated into the existing "
        "road, lake or river, forest and mountain landscape; preserve the actual weather, "
        "season and time of day. Decorations must be sparse, believable and secondary. "
        "No text, lettering, logos, greeting-card layout, collage, oversized ornaments "
        "or artificial snow unless the weather confirms snowfall."
    )


def landscape_details(now, w, light, flowing, season):
    """Select compatible physical cues from local conditions, independent of props."""
    code = int(w.get("weather_code") or 0)
    temp = _number(w, "temperature_2m")
    wind = _number(w, "wind_speed_10m")
    cloud = _number(w, "cloud_cover")
    visibility = _number(w, "visibility")
    humidity = _number(w, "relative_humidity_2m") or 0
    depth = w.get("landscape_snow_m", w.get("snow_depth")) or 0
    snowing = bool(w.get("snowfall")) or code in (71, 73, 75, 77, 85, 86)
    rain = max(w.get(k) or 0 for k in ("rain", "showers", "precipitation"))
    raining = not snowing and (rain > 0 or 51 <= code <= 67 or code in (80, 81, 82))
    fog = code in (45, 48) or (visibility is not None and visibility < 1500)
    night = light.startswith("astronomical night")
    day = "daylight" in light.split(";")[0] and "twilight" not in light.split(";")[0]
    calm = wind is not None and wind < 8
    thaw = temp is not None and temp > 0 and (depth or w.get("snow_depth_loss_24h", 0) >= 0.01)
    details = []
    if snowing:
        details.append("Flakes stand out against dark trees and vanish on open water. Trace the road edges through the snowfall.")
    elif raining:
        details.append("Wet asphalt and tree bark darken. Rings overlap on open water, with runoff along the road shoulder.")
        if rain >= 4 or code in (65, 82):
            details.append("Dense rain veils the ridges. Fine spray rises over the water.")
    elif w.get("prior_rain_mm", 0) >= 0.3 and temp is not None and temp > 0:
        details.append("After rain, show receding puddles, drops on branches and a trickle in a roadside rut.")
    elif thaw:
        details.append("Small melt channels cross damp roadside soil. Follow the local snow cover on the banks.")
    elif depth >= SNOW_COVER_M:
        details.append("Snow settles on shaded branches and rough verges. A pair of subdued wheel tracks follows the road.")
    elif temp is not None and temp <= 0 and humidity >= 90:
        details.append("Fine frost edges shaded grass and twigs, with a faint sheen on cold road edges.")
    else:
        details.append("Keep a narrow grass verge and subtle wear along smooth asphalt.")
    if wind is not None and wind >= 15:
        details.append("Grass, flexible branches and exposed water share one wind direction.")
        if wind >= 30 and flowing:
            details.append("Tiny flecks of foam catch against exposed stones in the current.")
    if code >= 95:
        details.append("A distant lightning flash briefly outlines a ridge, with a thin echo on exposed water.")
    elif fog:
        details.append("Fog softens the tree line and obscures distant summits. Keep the nearest road edge distinct.")
    elif not night and (w.get("cloud_cover_low") or 0) >= 75:
        details.append("Low cloud strands obscure upper slopes. Distant ridges fade into cool diffuse light.")
    elif day and cloud is not None and cloud <= 50 and code < 45 and not raining and not snowing:
        if light.startswith("low-angle"):
            details.append("Low sunlight grazes the ridges and stretches tree shadows across the road. A thin warm reflection follows the sky.")
        else:
            details.append("Sunlight filters through branches onto the road, with restrained glints on exposed water.")
        if temp is not None and temp >= 30 and humidity < 65:
            details.append("Subtle heat shimmer above distant asphalt softens the foothills.")
    elif night:
        if "the Moon is above the local horizon at altitude" in light and "almost no" not in light and cloud is not None and cloud < 65:
            details.append("A narrow dim silver reflection traces exposed water only where the Moon can reach it.")
        else:
            details.append("Water is nearly black, with faint bank silhouettes and no bright reflection.")
    elif light.startswith("civil twilight") and cloud is not None and cloud < 65:
        details.append("A muted strip of horizon color reflects on open water below silhouetted trees.")
    if calm and not fog and not raining and not snowing and not night and code < 45 and (flowing or (w.get("consecutive_freezing_hours") or 0) < 120):
        if now.hour < 10 and humidity >= 94 and temp is not None and temp < 12:
            details.append("A thin layer of cool morning mist hugs sheltered water.")
        elif wind < 5:
            details.append("Still pools mirror nearby trees and muted mountain shapes.")
    if season == "spring":
        if thaw or w.get("prior_rain_mm", 0) >= 3:
            details.append("Small feeder rivulets darken the banks and the waterline reaches the lower grasses.")
        elif temp is not None and temp > 7:
            details.append("Fresh shoots emerge through damp leaf litter at the forest edge.")
    elif season == "summer" and not flowing and temp is not None and temp >= 15 and not depth and not snowing and (w.get("max_freezing_streak_7d") or 0) < 72:
        details.append(random.choice(("A few lily pads hug a sheltered inlet.", "Slender reeds fringe a short section of the bank.")))
    elif season == "autumn" and not depth:
        details.append("A few amber leaves gather along the road verge and drift in sheltered eddies.")
    elif season == "winter" and temp is not None and temp < 0 and w.get("recent_melt"):
        details.append("Small refrozen icicles cling beneath damp, shaded rock ledges.")
    return " ".join(details)


def waterside_accents(now, w, scene, flowing, season, daylight, dry):
    """One optional bank detail, subject to the same budget as inland accents."""
    temp = _number(w, "temperature_2m")
    wind = _number(w, "wind_speed_10m")
    code = int(w.get("weather_code") or 0)
    if (not daylight or temp is None or wind is None or wind >= 20 or code >= 45
            or (w.get("wind_gusts_10m") or 0) >= 35
            or (w.get("visibility") is not None and w["visibility"] < 2000)):
        return []
    if "stone bridge" in scene:
        return []
    if any(word in scene for word in ("gorge", "waterfall", "stream", "lively", "pass")):
        return ["a short timber footbridge over the existing channel"] if flowing else []
    if (w.get("max_freezing_streak_7d") or 0) >= 72 or (w.get("consecutive_freezing_hours") or 0) >= 72:
        if temp <= -3 and (w.get("consecutive_freezing_hours") or 0) >= 120:
            return ["a bundled winter angler on solid ground beside the icy shore",
                    "a tiny fishing hut on the bank"]
        return []
    if not dry or temp < 5 or season == "winter":
        return []
    options = ["a heron standing among the shallows", "two small roe deer drinking at the far bank",
               "a lone angler on the bank", "a few small birds skimming the water",
               "a weathered fishing hut set back from the shore"]
    if flowing:
        options.append("a short rustic footbridge over the narrow river")
    else:
        options.extend(["two distant swans", "a short timber jetty", "a weathered rowboat pulled onto the bank"])
    if wind < 12 and temp >= 12:
        options.extend(["faint concentric rings left by a rising fish", "a lone paddler in a small kayak",
                        "a distant angler in a small rowboat", "one small canoe with a distant paddler"])
        if now.month in (5, 6, 7):
            options.append("a duck with a short trail of ducklings")
        if season == "summer" and temp >= 18:
            options.extend(["a dragonfly above a reed", "a tiny frog resting on a damp stone"])
    options.append("two tiny ducks on quiet open water by the far bank, with subtle wakes")
    return options


def water_description(weather, flowing):
    """Describe the single visible water surface without expanding its footprint."""
    temp = _number(weather, "temperature_2m")
    wind = _number(weather, "wind_speed_10m")
    freezing = int(weather.get("consecutive_freezing_hours") or 0)
    recent = int(weather.get("max_freezing_streak_7d") or 0)
    warm = int(weather.get("consecutive_warm_hours") or 0)
    if temp is not None and temp <= -3 and freezing >= 120:
        state = ("Show clearly frozen margins with fine cracks and a narrow flowing channel."
                 if flowing else "Show matte ice with fine cracks covering most of the lake.")
    elif temp is not None and temp <= -3 and freezing >= 72:
        state = "Show a visible thin ice shelf at sheltered banks, leaving the center open."
    elif recent >= 72 and temp is not None and temp <= 0 and not warm:
        state = "Keep visible remnants of shore ice from the recent sustained freeze."
    elif recent >= 72 and (warm >= 6 or (temp is not None and temp > 0)):
        state = "Show retreating broken ice at the banks and open meltwater between the fragments."
    else:
        state = "Keep the water liquid, with no established ice."
    if not flowing and temp is not None and temp <= -3 and freezing >= 120:
        return state + " Keep the frozen surface still and matte."
    if wind is None:
        texture = "Match the surface texture to local conditions."
    elif wind < 5 and ((weather.get("precipitation") or 0) > 0 or int(weather.get("weather_code") or 0) >= 51):
        texture = "Let precipitation interrupt the reflections."
    elif wind < 5:
        texture = "Keep sheltered water calm with soft reflections."
    elif wind < 15:
        texture = "Show fine wind ripples breaking up reflections."
    elif wind < 30:
        texture = "Show distinct wind-driven ripples and broken reflections."
    else:
        texture = "Show short choppy wavelets, scaled to the small body of water."
    return state + " On exposed liquid water only: " + texture + " Keep solid ice still."


def scene_layout(scene, flowing, portrait):
    """Give each frame a single consistent route and an asymmetric viewpoint."""
    side, far = random.choice((("left", "right"), ("right", "left")))
    angle = random.choice((
        "A hillside overlook looking diagonally across overlapping spurs.",
        "A low roadside view framed by a nearby tree on one edge.",
        "A side view across a wooded terrace beneath a long sloping ridge.",
        "A view through an opening in the forest with a steep bluff on one side.",
    ))
    if "stone bridge" in scene:
        route = (f"The asphalt enters at lower {side}, crosses the stream on one continuous stone "
                 f"bridge deck and visibly rejoins the road on the {far} bank. Show both approaches.")
    else:
        route = (f"The asphalt enters at lower {side}, stays on the {side} bank, curves inland "
                 f"behind trees and continues out of sight. Water lies to the {far}, separated "
                 "from the pavement by an unbroken strip of grass and raised bank. "
                 "No road ending in water, ford or unbridged crossing.")
    water = (f"Show a short narrow reach running obliquely across the {far} middle ground, "
             "both banks visible, at most one shallow bend. No looping meanders."
             if flowing else "Show a compact lake with an irregular receding shore, one rocky spur "
             "and a shallow inlet. The far bank is visible. Avoid a circular or oval outline.")
    frame = ("Use staggered vertical layers and keep a lateral gap between the road and water."
             if portrait else "Use the full width for unevenly spaced ridges and a broad wooded slope.")
    return (f"{angle} {frame} Place the highest peak in the {side} third with unequal slopes. "
            f"Avoid a centered V-shaped valley. {route} Keep the pavement continuous and clear. "
            f"All loose stones belong beyond the shoulder. {water}")


def make_prompt(now, weather, daily, scene, latitude=None, longitude=None, *, portrait=False):
    flowing = not any(word in scene.lower() for word in ("lake", "reservoir"))
    framing = scene_layout(scene, flowing, portrait)
    season_key = season_name(now.month)
    season = SEASONS[now.month]
    time_text = time_description(now, daily, weather, latitude, longitude)
    weather_text = describe_weather(now, weather)
    holiday_text = holiday_description(now)
    temp = _number(weather, "temperature_2m")
    snow_depth = weather.get("landscape_snow_m", weather.get("snow_depth")) or 0
    snowfall = _number(weather, "snowfall") or 0
    snow_confirmed = snow_depth >= SNOW_COVER_M or snowfall >= 0.1

    if snow_depth >= SNOW_COVER_M:
        ground = f"Local ground snow about {snow_depth * 100:.1f} cm deep, separate from the alpine snowline."
    elif snow_depth > 0:
        ground = ("Almost entirely bare valley. A few tiny shaded traces at most. "
                  "Keep the riverbanks, road and open meadow free of continuous snow.")
    else:
        ground = "Snow-free valley floor, roads and banks. Keep any high-altitude snow above the tree line."
    dark = time_text.startswith("astronomical night;")
    obscured = (max((weather.get(k) or 0) for k in ("cloud_cover", "cloud_cover_low", "cloud_cover_mid", "cloud_cover_high")) >= 65
                or int(weather.get("weather_code") or 0) in (3, 45, 48))
    exposure = "Use the same sky illumination across land, snow and water."
    if dark:
        exposure = ("Very dark rural night. Summit snow is muted charcoal grey with faint contours. "
                    "Keep clouds and shaded snow dark, without a bright rim or luminous horizon. ")
        if obscured:
            exposure += "Opaque cloud or fog obscures stars and Moon. No sky glow, blue hour or moonlit snow."
        else:
            exposure += "Only the specified lunar light may pick out exposed ridges."

    if season_key == "winter":
        rules = (
            "WINTER: bare deciduous trees, dormant vegetation, dark evergreen "
            "conifers and cold muted colors. No summer meadows, flowers or "
            "autumn foliage. "
        )
        if snow_depth >= SNOW_COVER_M:
            rules += "Match the forecast snow depth on the valley floor. "
        elif snow_depth > 0:
            rules += "Keep only thin patches of snow in shaded places, with exposed dormant grass. "
        elif snowfall > 0 or weather.get("weather_code") in (71, 73, 75, 77, 85, 86):
            rules += "Show falling snow without established ground cover. "
        else:
            rules += "Snow-free winter valley with dormant grass and bare roads and banks. "
    elif season_key == "spring":
        rules = (
            "SPRING: budding branches, young leaves, emerging grass and gradual "
            "flowering appropriate to the month. No dense midsummer foliage "
            "or autumn colors."
        )
    elif season_key == "summer":
        rules = (
            "SUMMER: mature dense foliage, rich natural greens and summer meadows. "
            "No winter dormancy or autumn leaves."
        )
    else:
        rules = (
            "AUTUMN: golden, amber, copper and russet foliage, gradual natural "
            "leaf fall appropriate to the month. No summer greenery or spring blossoms."
        )

    # Select up to three small scene accents. The main landscape always
    # remains dominant; accents are independently selected and may be combined.
    wildlife = {
        "winter": [
            "a small group of roe deer at the distant forest edge",
            "a red fox moving quietly along the natural woodland margin",
            "a brown hare partly concealed among dormant winter grasses",
            "a few small winter birds perched naturally on bare branches"
        ],
        "spring": [
            "a pair of roe deer grazing near the treeline",
            "a red fox at the far woodland edge",
            "a brown hare among young grasses beside the road",
        ],
        "summer": [
            "a pair of deer partly visible in a distant forest clearing",
            "a red fox at the woodland edge",
            "a squirrel on a nearby tree trunk",
        ],
        "autumn": [
            "a small group of roe deer among distant amber woodland",
            "a red fox crossing a quiet opening at the forest edge",
            "a brown hare among fallen leaves and dry grasses",
            "a small flock of seasonal birds above the trees"
        ]
    }
    shelters = [
        "one modest wooden forest cabin tucked naturally among trees",
        "one small cottage among distant trees",
        "one tiny rural roadside café integrated discreetly into the landscape"
    ]
    people = [
        "one lone hiker walking along a suitable trail in the middle distance",
        "two distant walkers following the road shoulder or a visible footpath"
    ]
    transport = [
        "one ordinary car travelling naturally along the road, correctly scaled",
        "one small vehicle parked discreetly at a believable roadside pull-off"
    ]
    # Cycling and motorcycles are included only when conditions are suitable.
    precipitation = _number(weather, "precipitation") or 0
    rain = _number(weather, "rain") or 0
    showers = _number(weather, "showers") or 0
    wind_speed = _number(weather, "wind_speed_10m") or 0
    dry_conditions = (precipitation == rain == showers == snowfall == 0 and not snow_confirmed
                      and not snow_depth and int(weather.get("weather_code") or 0) < 45)
    daylight = time_text.startswith(("daylight", "low-angle daylight"))
    if daylight and temp is not None and temp >= 8 and dry_conditions and wind_speed <= 25:
        transport.append("one cyclist riding naturally along the road, wearing season-appropriate clothing")
    if daylight and temp is not None and temp >= 15 and dry_conditions and wind_speed <= 25:
        transport.append("one distant motorcyclist travelling along the road")
    if temp is not None and temp >= 10 and dry_conditions:
        people.append("one cyclist resting beside the road with a bicycle")
    low_light = not daylight
    if low_light or wind_speed > 25:
        people = people[:1]
    shore = waterside_accents(now, weather, scene, flowing, season_key, daylight, dry_conditions)
    if snow_depth >= SNOW_COVER_M and season_key == "winter" and not snowfall:
        wildlife["winter"].insert(0, "a faint trail of animal tracks in snow by the bank")
    accent_pools = {
        "wildlife": wildlife[season_key],
        "shelter": shelters,
        "people": people,
        "transport": transport
    }
    if shore:
        accent_pools["shore"] = shore
    if (int(weather.get("weather_code") or 0) in (65, 75, 82, 86, 95, 96, 99) or wind_speed >= 45
            or precipitation >= 4 or snowfall >= 2):
        accent_pools = {"shelter": shelters, "transport": transport}
    accent_count = random.choices([0, 1, 2, 3], weights=[15, 35, 40, 10], k=1)[0]
    selected_categories = random.sample(list(accent_pools), k=min(accent_count, len(accent_pools)))
    # Keep one point of interest at the water's edge. A boat with its
    # occupant counts as a single vignette, without another person or car.
    if "shore" in selected_categories:
        detail = random.choice(shore)
        accent_pools["shore"] = [detail]
        conflicts = {"wildlife"}
        if any(x in detail for x in ("paddler", "angler", "boat", "canoe")):
            conflicts.update(("people", "transport"))
        if any(x in detail for x in ("hut", "jetty", "bridge")):
            conflicts.add("shelter")
        selected_categories = [key for key in selected_categories if key not in conflicts]
    if "people" in selected_categories and "transport" in selected_categories:
        # Leave bicycles to the transport category when both are selected.
        accent_pools["people"] = [p for p in people if "cyclist" not in p]
    selected_accents = []
    for category in selected_categories:
        options = accent_pools[category]
        if category == "wildlife" and low_light:
            mammal_options = options[:3]
            selected_accents.append(random.choice(mammal_options))
        else:
            selected_accents.append(random.choice(options))
    vehicle_rule = "Keep the road free of vehicles."
    if any("motorcyclist" in a for a in selected_accents):
        vehicle_rule = "One motorcycle with one rider only. No other traffic."
    elif any("cyclist" in a for a in selected_accents):
        vehicle_rule = "One bicycle with its cyclist only. No other traffic."
    elif "transport" in selected_categories:
        vehicle_rule = "Exactly one car, shown once, correctly placed on the road or its pull-off."
    print("Scene accents: " + ("; ".join(selected_accents) if selected_accents else "none"))
    if selected_accents:
        rules += (
            " SCENE ACCENTS: " + "; ".join(selected_accents) + ". "
            "These are small secondary details in the same continuous landscape, "
            "not separate scenes. Keep every person, animal and vehicle naturally "
            "posed, anatomically and mechanically plausible, correctly scaled and "
            "subordinate to the road, water, forest and mountains. People may appear "
            "only as small incidental figures, never portraits or crowds. Vehicles "
            "must fit the road, season and weather; bicycles and motorcycles only "
            "in suitable conditions. Wildlife must be native-looking and seasonally "
            "appropriate. A cabin or café must be modest and isolated, never a "
            "village or commercial complex. Include only the listed accents. Space "
            "them naturally across the scene, leaving the foreground open. Avoid visual "
            "clutter, traffic, parking lots, crowds, extra roads, fences and signs. "
        )

    else:
        rules += " Keep the scene uninhabited, without people, animals, vehicles or buildings. "
    rules += (
        " Follow the weather above. Preserve the selected landscape's single location, "
        "terrain and composition; do not introduce a second setting or unrelated "
        "landscape features. Do not add unforecast precipitation, valley snow, lightning "
        "or extreme wind. Keep all atmospheric effects physically plausible."
    )
    night_rules = ""
    if time_text.lower().startswith("astronomical night;"):
        artificial_light = (
            "Allow only a few tiny, dim, warm holiday lights, with no glow on the surroundings. "
            if holiday_text and ("lights" in holiday_text or "lantern" in holiday_text)
            else "No artificial lights. "
        )
        if "shelter" in selected_categories and "holiday lights" not in artificial_light:
            artificial_light = ("Only one faint warm window in the selected building. "
                                "If aligned with open water, allow a tiny broken reflection without ambient glow. ")
        night_rules = (
            "NIGHT EXPOSURE OVERRIDE: This is a genuinely dark rural night, not "
            "blue-hour, not dusk, not twilight and not a bright cinematic night. "
            "Render the overall image at very low nighttime luminance. The sky "
            "must be deep navy to almost black, not bright blue or glowing. "
            "Mountains, trees, road and banks must read mostly as dark silhouettes "
            "with only subtle detail visible where faint natural light reaches. "
            "Do not brighten the foreground to make details visible. No ambient "
            "fill light, no illuminated horizon, no glowing "
            "clouds and no daylight-like exposure. Moonlight, if physically "
            "available, may create only small dim highlights on a few exposed "
            "surfaces; it must not illuminate the whole landscape. Clouds block "
            "moonlight rather than glowing. Preserve deep black shadows across "
            "most of the scene. The image should look unmistakably like a quiet "
            "rural night viewed by a human eye after dark. "
            + artificial_light
        )
    return (
        STYLE + "\n\nLANDSCAPE: " + scene + ".\n"
        + "COMPOSITION RULES: Frame the road, wooded land and mountain ridges as the main subjects. "
        "Keep the foreground on land. Show one small, clearly visible water feature off-center in "
        "the middle distance, about 10-15% of the entire image including ice, at most one fifth. "
        + framing + "\n"
        + "OBJECTS: " + vehicle_rule + " Depict each selected subject or group once, "
        "respecting its specified count. No cloned figures, duplicate buildings or roadside lamps.\n"
        + "VALLEY: " + ground + "\n"
        + "LIGHTING: " + exposure + "\n"
        + "WATER SURFACE: " + water_description(weather, flowing) + "\n"
        + "LANDSCAPE DETAILS: " + landscape_details(now, weather, time_text, flowing, season_key) + "\n"
        + "SEASON: " + season + ".\n"
        + "HIGH SUMMITS: " + SUMMIT_SNOW[now.month]
        + " Keep this alpine snow separate from the road, forest, banks and valley floor, "
        "where local weather determines snow cover. Respect cloud, fog and nighttime darkness.\n"
        + ("HOLIDAY CONTEXT: " + holiday_text + "\n" if holiday_text else "")
        + "TIME AND LIGHT: " + time_text + ".\n"
        + night_rules
        + "CURRENT WEATHER: " + weather_text + ".\n"
        + "STRICT SEASONAL AND WEATHER RULES: " + rules + "\n"
        + "Create one coherent, richly detailed landscape. Integrate the actual "
        "time of day, season and combined weather conditions naturally into the "
        "entire environment."
    )


def multipart_body(fields, boundary):
    chunks = []
    for name, value in fields.items():
        chunks.extend([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
            str(value).encode(),
            b"\r\n"
        ])
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks)


def generate(prompt, env, width, height, timeout):
    account = env.get("CLOUDFLARE_ACCOUNT_ID")
    token = env.get("CLOUDFLARE_API_TOKEN")
    if not account or not token:
        raise RuntimeError(
            "CLOUDFLARE_ACCOUNT_ID or CLOUDFLARE_API_TOKEN missing in env file"
        )
    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{account}"
        f"/ai/run/{MODEL}"
    )
    boundary = "----ProjectivyWeatherBoundary7MA4YWxkTrZu0gW"
    body = multipart_body({
        "prompt": prompt, "width": width, "height": height
    }, boundary)
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Authorization": "Bearer " + token,
        "Content-Type": "multipart/form-data; boundary=" + boundary
    })
    with urllib.request.urlopen(req, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if not payload.get("success"):
        raise RuntimeError(
            "Cloudflare returned an unsuccessful response: "
            + json.dumps(payload)[:1200]
        )
    encoded = payload.get("result", {}).get("image")
    if not encoded:
        raise RuntimeError("Cloudflare response does not contain result.image")
    return base64.b64decode(encoded)


def season_name(month):
    if month in (12, 1, 2):
        return "winter"
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    return "autumn"


def choose_scene(history_path, month, *, record=True):
    path = Path(history_path)
    history = []
    try:
        history = json.loads(path.read_text())
    except (OSError, ValueError, TypeError):
        pass

    pool = LANDSCAPES[season_name(month)]

    recent = set(history[-6:])
    choices = [scene for scene in pool if scene not in recent] or pool[:]
    scene = random.choice(choices)
    if not record:
        return scene
    history.append(scene)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(history[-12:], ensure_ascii=False, indent=2))
    return scene


def main():
    parser = argparse.ArgumentParser(
        description="Generate a weather-aware illustrated landscape wallpaper."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--city", help="City name, resolved through Open-Meteo geocoding")
    group.add_argument("--lat", type=float, help="Latitude; requires --lon")
    parser.add_argument("--lon", type=float, help="Longitude")
    parser.add_argument("--place", default="custom coordinates",
                        help="Display name for custom coordinates")
    parser.add_argument("--timezone", default="auto", help="IANA timezone or auto")
    parser.add_argument("--env", default="/etc/cloudflare-ai.env")
    parser.add_argument(
        "--output-dir", default=str(Path.home() / "weather-wallpapers")
    )
    parser.add_argument("--width", type=int, default=1920)
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--timeout", type=int, default=240)
    parser.add_argument(
        "--dry-run", action="store_true", help="Print prompt without generating image"
    )
    args = parser.parse_args()

    if args.lat is not None and args.lon is None:
        parser.error("--lat requires --lon")
    if args.city:
        lat, lon, timezone, place = geocode(args.city)
    else:
        lat, lon, timezone, place = (
            args.lat, args.lon, args.timezone, args.place
        )

    now, weather, daily, timezone, forecast_time = fetch_weather(
        lat, lon, timezone
    )
    history_path = str(Path(args.output_dir) / "scene_history.json")
    scene = choose_scene(history_path, now.month, record=not args.dry_run)
    prompt = make_prompt(now, weather, daily, scene, lat, lon)

    print("Location:", place, f"({lat:.4f}, {lon:.4f})")
    print("Local time:", now.isoformat())
    print("Forecast hour:", forecast_time)
    print("Scene:", scene)
    print("Weather:", describe_weather(now, weather))
    print("\nPROMPT:\n" + prompt)

    if args.dry_run:
        return

    env = load_env(args.env)
    image_bytes = generate(prompt, env, args.width, args.height, args.timeout)
    outdir = Path(args.output_dir)
    outdir.mkdir(parents=True, exist_ok=True)
    filename = "weather-" + now.strftime("%Y%m%d-%H%M%S") + ".jpg"
    output = outdir / filename
    output.write_bytes(image_bytes)
    print("\nSaved:", output)
    print("Image bytes:", len(image_bytes))
    print("Check actual image format and dimensions with: file", str(output))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("ERROR:", exc, file=sys.stderr)
        sys.exit(1)
