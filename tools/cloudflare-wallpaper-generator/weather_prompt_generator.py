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
from datetime import datetime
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
        "a snow-free winter mountain valley, dark evergreen forests, bare deciduous trees and a cold winding river",
        "a quiet winter lake beneath a pale sky, leafless trees, dark conifers and rugged distant mountains",
        "a broad winter river valley with dormant vegetation, bare branches and layered hills",
        "a rugged winter coastline with dark cliffs, cold sea, wind-shaped evergreens and muted vegetation",
        "a dense winter forest of spruce and pine, bare birch trunks, a narrow stream and moss-covered rocks",
        "a winter waterfall descending through a rocky forest gorge, dormant trees and dark evergreen slopes",
        "a dramatic mountain pass with rocky slopes, conifers and bare trees under cold winter light",
        "a secluded winter forest lake framed by dark pines and leafless trees"
    ],
    "spring": [
        "a mountain valley in early spring, budding trees, fresh grass and a winding river",
        "a quiet lake surrounded by young leaves, flowering shrubs and distant mountains",
        "a forest river valley with bright spring growth, delicate foliage and fresh green banks",
        "a woodland stream among mossy rocks, ferns and newly unfurling leaves",
        "a waterfall in a lush spring forest with flowering trees and vivid young vegetation",
        "rolling spring hills with scattered blossoming trees and a distant forest",
        "a panoramic chain of lakes among fresh green woodland and gently rolling hills",
        "a countryside valley with a river, flowering meadows and young trees"
    ],
    "summer": [
        "a sweeping mountain valley with a winding river, dense green forests and distant layered peaks",
        "a quiet alpine lake reflecting lush forested slopes and dramatic distant mountains",
        "a broad forested river valley with rich mature foliage along the water",
        "rolling green summer hills, deep woodland and a distant mountain ridge",
        "a rugged coastal landscape with cliffs, a secluded bay and wind-shaped trees",
        "a dense old-growth forest opening onto a clear stream and mossy rocks",
        "a highland summer meadow with scattered trees, rocky slopes and distant peaks",
        "a waterfall descending through a richly detailed green forest gorge"
    ],
    "autumn": [
        "a mountain valley with golden birches, copper foliage, a winding river and distant peaks",
        "a quiet lake reflecting forests of amber, gold and russet trees",
        "a broad forested river valley in peak autumn color, with fallen leaves along the banks",
        "rolling hills covered in autumn woodland with golden and copper foliage",
        "a rugged coastal landscape with cliffs, a secluded bay and trees in muted autumn colors",
        "an old-growth forest opening onto a clear stream, mossy rocks and fallen autumn leaves",
        "a highland meadow bordered by golden trees, rocky slopes and distant peaks",
        "a waterfall descending through a richly colored autumn forest gorge"
    ]
}


WEATHER_SCENES = {
    "fog": [
        "a layered lowland valley with a winding river disappearing into soft banks of fog",
        "a quiet forest lake with distant shorelines and tree-covered hills fading into mist",
        "a deep woodland ravine with a stream, atmospheric fog between tree trunks and softened distant layers",
        "a broad mountain basin where overlapping ridges gradually disappear into dense atmospheric haze"
    ],
    "rain": [
        "a forest river valley with rain-darkened rocks, reflective water and a distant curtain of showers",
        "a rugged coastal inlet beneath layered rain clouds, with wet cliffs and textured water",
        "a lush woodland stream winding through rain-soaked foliage and glistening stones",
        "a broad valley with a winding river, reflective paths and distant hills softened by rainfall"
    ],
    "snow": [
        "a broad mountain valley with visible falling snow; ground cover only where measured snow depth supports it",
        "a quiet forest lake beneath delicate falling flakes, with vegetation remaining consistent with the season",
        "a winding river through a seasonal woodland valley beneath falling snow, without invented snow accumulation",
        "a rocky mountain pass with drifting snowfall, seasonal vegetation and snow accumulation limited to measured conditions"
    ],
    "thunderstorm": [
        "a vast valley beneath towering layered storm clouds, with distant lightning illuminating the far horizon",
        "a rugged mountain basin under dramatic cumulonimbus clouds and distant, restrained lightning",
        "a broad river landscape beneath a deep storm front, with wind-shaped water and dramatic cloud structure",
        "a forested ridge and open valley under immense storm clouds, with lightning confined to the distant sky"
    ],
    "wind": [
        "an exposed mountain ridge overlooking a wide valley, with tree crowns and grasses visibly swept by the wind",
        "a rugged coastline with wind-roughened water, bending vegetation and fast-moving cloud layers",
        "an open highland valley with wind-shaped trees, rippling water and sweeping atmospheric movement",
        "a broad river bend beneath moving cloud bands, with foliage and grasses visibly leaning in the wind"
    ],
    "clear": [
        "an expansive landscape beneath a clear open sky, with crisp distant visibility and strong natural depth",
        "a quiet lake and layered hills beneath a luminous clear sky, with clean reflections and precise natural detail",
        "a broad valley with sunlit terrain, distinct foreground textures and distant mountain layers",
        "a forested river landscape with clear atmospheric distance and naturally defined sunlight"
    ],
    "overcast": [
        "a broad quiet valley beneath a continuous textured cloud ceiling and softly illuminated distant hills",
        "a forest lake under layered grey clouds, with subdued reflections and rich detail in the landscape",
        "a river gorge beneath an expansive overcast sky, with even diffused light revealing rocks and foliage",
        "rolling wooded hills beneath dense layered cloud cover, with subtle tonal depth and no direct sunbeams"
    ],
    "partly_cloudy": [
        "a wide landscape beneath expressive broken cloud layers, with soft shifting light across the terrain",
        "a forested valley with sculptural clouds, alternating sunlit and shaded areas and strong atmospheric depth",
        "a quiet lake beneath large layered clouds, with restrained patches of sunlight on distant slopes",
        "a broad river landscape beneath a varied sky of cloud banks and open blue intervals"
    ]
}

STYLE = (
    "Create a breathtaking, immersive, full-screen environmental landscape illustration "
    "for a large television. Premium hand-painted 2D Japanese animated feature-film "
    "environment art, with a distinctive original visual identity. Extremely detailed "
    "natural scenery, intricate organic shapes, layered foliage, carefully painted "
    "rocks, trees, water and terrain, nuanced brushwork and rich painterly texture. "
    "Beautiful cinematic composition, wide panoramic establishing shot, expansive "
    "environment with strong foreground, middle ground and distant background, "
    "atmospheric perspective, realistic environmental scale. Sophisticated color "
    "harmony and cinematic natural lighting. The landscape is the main subject; sky "
    "and weather are integrated naturally into the whole environment. Visually rich "
    "but calm enough to work as a television wallpaper. Edge-to-edge image. "
    "Absolutely no photorealism, no 3D, no CGI, no vector art, no flat minimalism, "
    "no primitive cartoon shapes, no text, no lettering, no logos, no people, no "
    "buildings as the main subject, no frame, no border, no poster, no vignette."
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
        "forecast_days": 2, "hourly": ",".join(HOURLY),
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
    return now, hour, daily, data.get("timezone", tz_name), times[idx]


def time_description(now, daily, weather=None):
    sunrise = daily.get("sunrise")
    sunset = daily.get("sunset")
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
        light = "fully overcast sky and uniform diffused light, no direct sunbeams"

    if sunrise and sunset:
        sr = datetime.fromisoformat(sunrise).replace(tzinfo=now.tzinfo)
        ss = datetime.fromisoformat(sunset).replace(tzinfo=now.tzinfo)
        if abs((now - sr).total_seconds()) <= 45 * 60:
            tone = (
                "muted cool grey-blue dawn glow" if cloud is not None and cloud > 85
                else "subtle muted dawn colors through clouds"
                if cloud is not None and cloud > 50
                else "soft dawn colors along the horizon"
            )
            return "sunrise, " + tone + ", " + light
        if abs((now - ss).total_seconds()) <= 45 * 60:
            tone = (
                "muted cool grey-blue twilight, no vivid orange or red horizon"
                if cloud is not None and cloud > 85
                else "subdued warm twilight filtering through clouds"
                if cloud is not None and cloud > 50
                else "soft warm sunset colors along the horizon"
            )
            return "sunset, " + tone + ", " + light
        if now < sr:
            return "night before sunrise, deep blue pre-dawn atmosphere"
        if now > ss:
            return (
                "evening twilight moving into night"
                if now.hour < 23 else "night, subtle moonlit atmosphere"
            )

    h = now.hour
    if 5 <= h < 8:
        period = "dawn and early morning"
    elif 8 <= h < 11:
        period = "morning"
    elif 11 <= h < 15:
        period = "midday"
    elif 15 <= h < 18:
        period = "afternoon"
    elif 18 <= h < 20:
        period = "evening"
    elif 20 <= h < 22:
        period = "twilight"
    else:
        return "night, subtle moonlit atmosphere"
    return period + ", " + light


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


def make_prompt(now, weather, daily, scene):
    season_key = season_name(now.month)
    season = SEASONS[now.month]
    time_text = time_description(now, daily, weather)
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
        if temp is not None and temp > 0:
            rules += "Above freezing: liquid water, no frozen lakes or thick frost. "
        elif temp is not None and temp <= 0:
            rules += "Below freezing: frost or ice only where physically plausible. "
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
        + ". Do not add unforecast precipitation, snow, lightning or extreme wind. "
        "Keep all atmospheric effects physically plausible."
    )
    return (
        STYLE + "\n\nLANDSCAPE: " + scene + ".\n"
        + "SEASON: " + season + ".\n"
        + "TIME AND LIGHT: " + time_text + ".\n"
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


def weather_scene_type(weather):
    code = int(weather.get("weather_code") or 0)
    snow = _number(weather, "snowfall") or 0
    snow_depth = _number(weather, "snow_depth") or 0
    rain = max(
        _number(weather, "rain") or 0,
        _number(weather, "showers") or 0,
        _number(weather, "precipitation") or 0
    )
    visibility = _number(weather, "visibility")
    wind = _number(weather, "wind_speed_10m") or 0
    gust = _number(weather, "wind_gusts_10m") or 0
    cloud = _number(weather, "cloud_cover")
    cape = _number(weather, "cape") or 0
    lightning = _number(weather, "lightning_potential") or 0

    if code >= 95 or (cape >= 500 and lightning >= 30):
        return "thunderstorm"
    if snow > 0 or snow_depth >= 1 or code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (56, 57, 66, 67):
        return "rain"
    if rain > 0 or code in (51, 53, 55, 61, 63, 65, 80, 81, 82):
        return "rain"
    if code in (45, 48) or (
        visibility is not None and visibility < 1500
        and (_number(weather, "relative_humidity_2m") or 0) >= 90
    ):
        return "fog"
    if wind >= 30 or gust >= 45:
        return "wind"
    if cloud is not None and cloud <= 25 and code in (0, 1, 2):
        return "clear"
    if code == 3 or (cloud is not None and cloud >= 85):
        return "overcast"
    return "partly_cloudy"


def choose_scene(history_path, month, weather):
    path = Path(history_path)
    history = []
    try:
        history = json.loads(path.read_text())
    except (OSError, ValueError, TypeError):
        pass

    season_pool = LANDSCAPES[season_name(month)]
    weather_type = weather_scene_type(weather)
    weather_pool = WEATHER_SCENES[weather_type]
    pool = [
        landscape + "; " + composition
        for landscape in season_pool
        for composition in weather_pool
    ]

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
            args.lat, args.lon, args.timezone, "custom coordinates"
        )

    now, weather, daily, timezone, forecast_time = fetch_weather(
        lat, lon, timezone
    )
    history_path = str(Path(args.output_dir) / "scene_history.json")
    scene = choose_scene(history_path, now.month, weather)
    prompt = make_prompt(now, weather, daily, scene)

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
