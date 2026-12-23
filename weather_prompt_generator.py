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
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"
GEOCODING = "https://geocoding-api.open-meteo.com/v1/search"
MODEL = "@cf/black-forest-labs/flux-2-klein-4b"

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

LANDSCAPES = {
    "winter": [
        "a winding asphalt road following the shore of a cold mountain lake, dark evergreen forest, bare birches and layered snow-dusted peaks",
        "a narrow road curving beside a partly frozen river through a rugged mountain valley, conifers and leafless trees",
        "a quiet mountain reservoir beside a winding road, rocky banks, dark pines and distant layered ridgelines",
        "a road crossing a forested mountain valley beside a broad winter river, with bare branches and rugged peaks",
        "a scenic road along a secluded alpine lake, ice gathering naturally at sheltered edges, dark evergreen slopes and rocky mountains",
        "a winding road above a river gorge, detailed rock faces, winter woodland and distant mountain silhouettes",
        "a mountain pass road descending toward a cold lake, layered cliffs, spruce forests and bare deciduous trees",
        "a quiet road beside a broad mountain river, frosted grasses, exposed stones, conifers and distant snowy summits"
    ],
    "spring": [
        "a winding road beside a clear mountain lake, budding trees, fresh grass and layered rocky peaks",
        "a narrow road following a lively river through a spring mountain valley, young leaves and flowering banks",
        "a scenic road curving along a lake reflecting fresh green slopes and distant mountains",
        "a forest road beside a stream and small waterfall, mossy rocks, ferns and newly unfurling leaves",
        "a road crossing a lush valley beside a broad river, blossoming trees and layered mountain ridges",
        "a quiet road along a mountain reservoir, fresh woodland, flowering shrubs and rocky slopes",
        "a winding hillside road overlooking a river bend, spring meadows, young trees and distant peaks",
        "a road through a flowering mountain gorge beside clear flowing water, detailed cliffs and fresh vegetation"
    ],
    "summer": [
        "a sweeping mountain road winding beside a blue alpine lake, dense green forests and distant layered peaks",
        "a scenic asphalt road following a broad river through a lush mountain valley, detailed banks and forested slopes",
        "a quiet road curving around a lake reflecting mature woodland, rocky cliffs and dramatic distant mountains",
        "a winding road above a clear river gorge, rich summer foliage, textured rock faces and layered peaks",
        "a road along a secluded mountain reservoir, deep green conifers, sunlit grasses and rugged ridgelines",
        "a forest road crossing a stream on a small stone bridge, mossy rocks, dense foliage and distant mountains",
        "a highland road beside a winding river, summer meadows, scattered trees and expansive mountain scenery",
        "a dramatic coastal mountain road beside a deep blue bay, rugged cliffs, textured water and distant headlands"
    ],
    "autumn": [
        "a winding mountain road beside a lake reflecting golden birches, copper foliage and distant layered peaks",
        "a scenic road following an autumn river through a forested mountain valley, amber trees and rocky slopes",
        "a quiet asphalt road curving along a lake, golden and russet woodland, textured cliffs and distant mountains",
        "a road above a river gorge, copper foliage, exposed rock faces and layered autumn mountain ridges",
        "a winding road beside a mountain reservoir, golden trees, dark conifers and muted rocky slopes",
        "a forest road beside a clear stream, mossy rocks, fallen leaves and distant mountain silhouettes",
        "a hillside road overlooking a broad river bend, amber meadows, autumn woodland and distant peaks",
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
    "a substantial river or lake beside it, and a clearly visible mountain range "
    "in the distance. Give the road believable bends, shoulders and textured "
    "asphalt; give the water readable reflections, ripples, shoreline detail and "
    "seasonally correct ice when conditions justify it; give the mountains complex "
    "rock faces, overlapping ridges and carefully shaded slopes. Use distinct "
    "foreground, middle ground and distant background, atmospheric depth, expressive "
    "cloud formations and nuanced cinematic natural light. Richly detailed but "
    "calm enough for a television wallpaper. Edge-to-edge image. Absolutely no "
    "photography, no photorealism, no 3D, no CGI, no vector-flat look, no primitive "
    "geometric shapes, no minimalism, no text, no lettering, no logos, no people, "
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
    hour["freezing_hours_7d"] = freezing_hours_7d
    hour["max_freezing_streak_7d"] = max_freezing_streak_7d
    hour["consecutive_freezing_hours"] = consecutive_freezing_hours
    hour["consecutive_warm_hours"] = consecutive_warm_hours
    return now, hour, daily, data.get("timezone", tz_name), times[idx]


def moon_altitude_degrees(now, latitude, longitude):
    """Approximate topocentric-independent lunar altitude; adequate for horizon visibility."""
    import math

    utc_now = now.astimezone(timezone.utc)
    j2000 = datetime(2000, 1, 1, 12, 0, tzinfo=timezone.utc)
    days = (utc_now - j2000).total_seconds() / 86400.0
    rad = math.radians

    # Low-precision lunar orbital elements (Schlyter), with principal perturbations.
    node = 125.1228 - 0.0529538083 * days
    inclination = 5.1454
    periapsis = 318.0634 + 0.1643573223 * days
    eccentricity = 0.054900
    mean_anomaly = 115.3654 + 13.0649929509 * days

    E = mean_anomaly + eccentricity * (180.0 / math.pi) * math.sin(rad(mean_anomaly)) * (
        1.0 + eccentricity * math.cos(rad(mean_anomaly))
    )
    for _ in range(3):
        E -= (
            E - eccentricity * (180.0 / math.pi) * math.sin(rad(E)) - mean_anomaly
        ) / (1.0 - eccentricity * math.cos(rad(E)))

    xv = math.cos(rad(E)) - eccentricity
    yv = math.sqrt(1.0 - eccentricity * eccentricity) * math.sin(rad(E))
    true_anomaly = math.degrees(math.atan2(yv, xv))
    radius = math.sqrt(xv * xv + yv * yv)
    xh = radius * (
        math.cos(rad(node)) * math.cos(rad(true_anomaly + periapsis))
        - math.sin(rad(node)) * math.sin(rad(true_anomaly + periapsis)) * math.cos(rad(inclination))
    )
    yh = radius * (
        math.sin(rad(node)) * math.cos(rad(true_anomaly + periapsis))
        + math.cos(rad(node)) * math.sin(rad(true_anomaly + periapsis)) * math.cos(rad(inclination))
    )
    zh = radius * math.sin(rad(true_anomaly + periapsis)) * math.sin(rad(inclination))
    ecliptic_lon = math.degrees(math.atan2(yh, xh))
    ecliptic_lat = math.degrees(math.atan2(zh, math.sqrt(xh * xh + yh * yh)))

    sun_periapsis = 282.9404 + 4.70935e-5 * days
    sun_anomaly = 356.0470 + 0.9856002585 * days
    sun_longitude = sun_periapsis + sun_anomaly
    moon_longitude = node + periapsis + mean_anomaly
    elongation = moon_longitude - sun_longitude
    argument_latitude = moon_longitude - node

    ecliptic_lon += (
        -1.274 * math.sin(rad(mean_anomaly - 2 * elongation))
        + 0.658 * math.sin(rad(2 * elongation))
        - 0.186 * math.sin(rad(sun_anomaly))
        - 0.059 * math.sin(rad(2 * mean_anomaly - 2 * elongation))
        - 0.057 * math.sin(rad(mean_anomaly - 2 * elongation + sun_anomaly))
        + 0.053 * math.sin(rad(mean_anomaly + 2 * elongation))
        + 0.046 * math.sin(rad(2 * elongation - sun_anomaly))
        + 0.041 * math.sin(rad(mean_anomaly - sun_anomaly))
        - 0.035 * math.sin(rad(elongation))
        - 0.031 * math.sin(rad(mean_anomaly + sun_anomaly))
        - 0.015 * math.sin(rad(2 * argument_latitude - 2 * elongation))
        + 0.011 * math.sin(rad(mean_anomaly - 4 * elongation))
    )
    ecliptic_lat += (
        -0.173 * math.sin(rad(argument_latitude - 2 * elongation))
        - 0.055 * math.sin(rad(mean_anomaly - argument_latitude - 2 * elongation))
        - 0.046 * math.sin(rad(mean_anomaly + argument_latitude - 2 * elongation))
        + 0.033 * math.sin(rad(argument_latitude + 2 * elongation))
        + 0.017 * math.sin(rad(2 * mean_anomaly + argument_latitude))
    )

    obliquity = 23.4393 - 3.563e-7 * days
    lon = rad(ecliptic_lon)
    lat = rad(ecliptic_lat)
    eps = rad(obliquity)
    xe = math.cos(lon) * math.cos(lat)
    ye = math.sin(lon) * math.cos(lat) * math.cos(eps) - math.sin(lat) * math.sin(eps)
    ze = math.sin(lon) * math.cos(lat) * math.sin(eps) + math.sin(lat) * math.cos(eps)
    right_ascension = math.atan2(ye, xe)
    declination = math.asin(max(-1.0, min(1.0, ze)))

    julian_date = 2451545.0 + days
    centuries = (julian_date - 2451545.0) / 36525.0
    gmst = (
        280.46061837
        + 360.98564736629 * (julian_date - 2451545.0)
        + 0.000387933 * centuries * centuries
        - centuries * centuries * centuries / 38710000.0
    ) % 360.0
    hour_angle = rad((gmst + longitude) % 360.0) - right_ascension
    observer_lat = rad(latitude)
    altitude = math.asin(
        math.sin(observer_lat) * math.sin(declination)
        + math.cos(observer_lat) * math.cos(declination) * math.cos(hour_angle)
    )
    return math.degrees(altitude)


def moon_description(now, weather=None, latitude=None, longitude=None, twilight=False):
    # Approximate lunar phase from the synodic month and calculate its actual local altitude.
    import math

    if latitude is None or longitude is None:
        return "lunar position unavailable; do not show a visible moon or moonlight"

    altitude = moon_altitude_degrees(now, latitude, longitude)
    if altitude <= 1.0:
        return (
            f"the moon is below the local horizon (calculated altitude {altitude:.1f} degrees); "
            "do not show the moon or moonlight"
        )

    epoch = datetime(2000, 1, 6, 18, 14, tzinfo=now.tzinfo)
    synodic_month = 29.530588853
    age = ((now - epoch).total_seconds() / 86400.0) % synodic_month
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

    weather = weather or {}
    cloud_values = [
        value for value in (
            weather.get("cloud_cover"),
            weather.get("cloud_cover_low"),
            weather.get("cloud_cover_mid"),
            weather.get("cloud_cover_high"),
        ) if value is not None
    ]
    cloud_text = (
        "cloud layers may obscure or diffuse the moon"
        if cloud_values and max(float(value) for value in cloud_values) >= 65
        else "relatively clear sky allows the moon to be seen"
    )

    if illumination < 0.08:
        light_text = "very little natural moonlight; keep the night genuinely dark"
    elif illumination < 0.30:
        light_text = "extremely faint moonlight; most of the landscape remains nearly black, with only tiny restrained highlights"
    elif illumination < 0.65:
        light_text = "weak moonlight only; preserve very dark shadows and near-black terrain, with a few faint silver-blue highlights"
    else:
        light_text = "even under a bright moon, keep the overall landscape dark; moonlight creates only narrow dim silver-blue highlights, never broad illumination"

    visibility = (
        f"the moon is genuinely above the local horizon at altitude {altitude:.1f} degrees"
    )
    twilight_text = (
        "during twilight, keep the moon naturally subdued and subordinate to the remaining sky glow; "
        if twilight else ""
    )
    return (
        f"local clock time {now:%H:%M}; {visibility}; lunar phase {phase_name}, "
        f"approximately {illumination * 100:.0f}% illuminated; {light_text}; "
        f"{cloud_text}; {twilight_text}show the moon only if cloud layers do not hide it. "
        "Moonlight must affect only surfaces that could naturally receive it; "
        "never invent a bright moonlit sky during a new moon."
    )


def time_description(now, daily, weather=None, latitude=None, longitude=None):
    sunrise = daily.get("sunrise")
    sunset = daily.get("sunset")
    cloud = (weather or {}).get("cloud_cover")

    def lunar(twilight=False):
        return moon_description(now, weather, latitude, longitude, twilight)

    if cloud is None:
        light = "natural atmospheric lighting"
    elif cloud <= 20:
        light = "clear sky and direct natural sunlight"
    elif cloud <= 50:
        light = "partly cloudy sky and soft intermittent sunlight"
    elif cloud <= 85:
        light = "mostly cloudy sky and soft diffused daylight"
    else:
        light = "fully overcast sky and uniform diffused light, no direct sunbeams"

    if sunrise and sunset:
        sr = datetime.fromisoformat(sunrise).replace(tzinfo=now.tzinfo)
        ss = datetime.fromisoformat(sunset).replace(tzinfo=now.tzinfo)
        daylight_seconds = daily.get("daylight_duration")
        if daylight_seconds is not None:
            daylight_minutes = int(float(daylight_seconds) // 60)
            daylight_hours, daylight_remainder = divmod(daylight_minutes, 60)
            solar_context = (
                f"seasonally accurate local daylight: sunrise at {sr:%H:%M}, "
                f"sunset at {ss:%H:%M}, total daylight {daylight_hours} hours "
                f"{daylight_remainder} minutes; daylight duration changes "
                "naturally through the year"
            )
        else:
            solar_context = (
                f"follow the actual local sunrise at {sr:%H:%M} and "
                f"sunset at {ss:%H:%M}, not fixed clock-hour lighting"
            )
        if abs((now - sr).total_seconds()) <= 45 * 60:
            tone = (
                "muted cool grey-blue dawn glow" if cloud is not None and cloud > 85
                else "subtle muted dawn colors through clouds"
                if cloud is not None and cloud > 50
                else "soft dawn colors along the horizon"
            )
            return "sunrise, " + tone + ", " + light + "; " + solar_context + "; " + lunar(True)
        if abs((now - ss).total_seconds()) <= 45 * 60:
            tone = (
                "muted cool grey-blue twilight, no vivid orange or red horizon"
                if cloud is not None and cloud > 85
                else "subdued warm twilight filtering through clouds"
                if cloud is not None and cloud > 50
                else "soft warm sunset colors along the horizon"
            )
            return "sunset, " + tone + ", " + light + "; " + solar_context + "; " + lunar(True)
        if now < sr:
            return "night before sunrise, deep blue pre-dawn atmosphere; " + solar_context + "; " + lunar(True)
        if now > ss:
            if (now - ss).total_seconds() <= 90 * 60:
                return "evening twilight fading into night; " + solar_context + "; " + lunar(True)
            return "night; " + solar_context + "; " + lunar(False)

        # Between sunrise and sunset: do not include lunar instructions at all.
        return "daylight; " + light + "; " + solar_context

    # Fallback when solar times are unavailable: allow moon instructions only in
    # plausible dawn/evening twilight or night hours, never during the daytime.
    hour = now.hour
    if 5 <= hour < 8:
        return "dawn and early morning, " + light + "; " + lunar(True)
    if 8 <= hour < 18:
        return (
            ("morning" if hour < 11 else "midday" if hour < 15 else "afternoon")
            + ", " + light
        )
    if 18 <= hour < 22:
        return "evening twilight; " + light + "; " + lunar(True)
    return "night; " + lunar(False)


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
    snow_depth = _number(w, "snow_depth") or 0
    cape = _number(w, "cape")
    lightning = _number(w, "lightning_potential")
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
                "light winter breeze stirring bare branches and dry dormant grass",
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
            "and visible ripples on water"
        )
    elif probability is not None and probability >= 65:
        parts.append(
            "unstable rain-threatening atmosphere, but do not show rainfall "
            "unless current conditions indicate it"
        )

    if snow_depth >= 1:
        parts.append("existing settled snow cover on the ground")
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
    if code >= 95 or (
        cape is not None and cape >= 500
        and lightning is not None and lightning >= 30
    ):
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


def make_prompt(now, weather, daily, scene, latitude=None, longitude=None):
    season_key = season_name(now.month)
    season = SEASONS[now.month]
    time_text = time_description(now, daily, weather, latitude, longitude)
    weather_text = describe_weather(now, weather)
    temp = _number(weather, "temperature_2m")
    snow_depth = _number(weather, "snow_depth") or 0
    snowfall = _number(weather, "snowfall") or 0
    snow_confirmed = snow_depth >= 1.0 or snowfall >= 0.1

    if season_key == "winter":
        rules = (
            "WINTER: bare deciduous trees, dormant vegetation, dark evergreen "
            "conifers and cold muted colors. No summer meadows, flowers or "
            "autumn foliage. "
        )
        rules += (
            "Forecast confirms snow: show realistic snow cover and snow on branches. "
            if snow_confirmed else
            "No meaningful snow cover: snow-free winter ground and dormant grass; "
            "do not invent a snowy landscape. "
        )
        freezing_streak = int(weather.get("consecutive_freezing_hours", 0) or 0)
        freezing_week = int(weather.get("max_freezing_streak_7d", 0) or 0)
        warm_streak = int(weather.get("consecutive_warm_hours", 0) or 0)
        if temp is not None and temp <= -3 and freezing_streak >= 120:
            rules += (
                "WATER FREEZE: sustained freezing weather for at least five days; "
                "show the sheltered lake mostly frozen with detailed ice patterns, "
                "subtle cracks and snow or frost near the banks. Keep a flowing river "
                "partly open where current would prevent uniform ice. "
            )
        elif temp is not None and temp <= -3 and freezing_streak >= 72:
            rules += (
                "EARLY WATER FREEZE: sustained freezing weather for at least three "
                "days; show ice forming along sheltered lake edges and coves, while "
                "the central water remains dark and partly open. Do not depict a "
                "solid frozen river. "
            )
        elif freezing_week >= 72 and (warm_streak >= 6 or (temp is not None and temp > 0)):
            rules += (
                "THAW: recent sustained freezing is now easing; show broken and "
                "retreating ice near the shore, irregular open-water patches and "
                "subtle meltwater. Do not show a uniformly frozen lake. "
            )
        else:
            rules += (
                "OPEN WATER: no sustained freeze is established; keep lakes and "
                "rivers visibly liquid, with realistic reflections and ripples. "
                "Cold air alone must not freeze the whole water body. "
            )
        if temp is not None and temp > 0:
            rules += "Above freezing: no new ice formation; retain liquid water except for remnants during a documented thaw. "
        elif temp is not None and temp <= 0:
            rules += "Sub-zero air: frost may form on shaded banks and rocks; lake ice depends on the sustained-freeze rules above. "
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

    rules += (
        " Match the measured weather: " + weather_text
        + ". Let weather change only the sky, cloud structure, visibility, "
        "lighting, surface reflections and the movement or wetness of existing "
        "natural elements. Preserve the selected landscape's single location, "
        "terrain and composition; do not introduce a second setting or unrelated "
        "landscape features. Do not add unforecast precipitation, snow, lightning "
        "or extreme wind. Keep all atmospheric effects physically plausible."
    )
    night_rules = ""
    if "night" in time_text.lower() or "twilight" in time_text.lower():
        night_rules = (
            "NIGHT EXPOSURE OVERRIDE: This is a genuinely dark rural night, not "
            "blue-hour, not dusk, not twilight and not a bright cinematic night. "
            "Render the overall image at very low nighttime luminance. The sky "
            "must be deep navy to almost black, not bright blue or glowing. "
            "Mountains, trees, road and banks must read mostly as dark silhouettes "
            "with only subtle detail visible where faint natural light reaches. "
            "Do not brighten the foreground to make details visible. No ambient "
            "fill light, no artificial lights, no illuminated horizon, no glowing "
            "clouds and no daylight-like exposure. Moonlight, if physically "
            "available, may create only small dim highlights on a few exposed "
            "surfaces; it must not illuminate the whole landscape. Clouds block "
            "moonlight rather than glowing. Preserve deep black shadows across "
            "most of the scene. The image should look unmistakably like a quiet "
            "rural night viewed by a human eye after dark. "
        )
    return (
        STYLE + "\n\nLANDSCAPE: " + scene + ".\n"
        + "SEASON: " + season + ".\n"
        + "TIME AND LIGHT: " + time_text + ".\n"
        + night_rules
        + "CURRENT WEATHER: " + weather_text + ".\n"
        + "STRICT SEASONAL AND WEATHER RULES: " + rules + "\n"
        + "COMPOSITION RULES: Keep all three signature elements clearly readable "
        "in every image: a winding road, a substantial river or lake, and distant "
        "mountains. They must belong to one continuous landscape, not separate "
        "collage panels. Let the road lead the eye through the scene toward the "
        "water and mountain range. Water must visibly respond to the actual season "
        "and recent temperature history, following the freeze and thaw rules. "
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


def choose_scene(history_path, month):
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
    scene = choose_scene(history_path, now.month)
    prompt = make_prompt(now, weather, daily, scene, latitude=lat, longitude=lon)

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
