#!/usr/bin/env python3
# Automatic weather landscape generator for Projectivy / Cloudflare Workers AI.
# Python 3.10+. Credentials stay in /etc/cloudflare-ai.env.

import argparse
import base64
import json
import os
import random
import re
import sys
import tempfile
import urllib.error
from email.utils import parsedate_to_datetime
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


# Stable keys survive changes of wording and season. Each row describes
# a complete place, so independent random props cannot break its geography.
# Flags: m mountains, r road, b structures, t railway.
# Surface: l still freshwater, f flowing, s saltwater, h thermal, - dry.
PLACES = {
    "switchback": ("alpine", "mr", "l", "a hairpin road on a granite spur high above a crescent lake, spruce tips framing the far mountain wall"),
    "hamlet": ("village", "mrb", "-", "a narrow lane descending between stone barns to a handful of slate roofs in a hanging alpine valley"),
    "gorge": ("rock", "mr", "f", "a road cut into a gorge wall, narrow rapids far below between tilted slabs, a mountain saddle beyond the cleft"),
    "plateau": ("alpine", "mrb", "-", "a faint farm road leading to a lone shepherd hut on a windswept high plateau, low tussocks and a distant sawtooth skyline"),
    "arch": ("crossing", "mrb", "f", "a single stone arch carrying a road across a fast river between wooded mountain slopes, boulders below the arch"),
    "rail": ("rail", "mt", "l", "a mountain railway curling around a rock buttress beside a long lake, timber sleepers receding towards a distant pass"),
    "oxbow": ("forest", "r", "f", "a low forest road following the outside of a meandering river, exposed roots under leaning alders on flat floodplain"),
    "pier": ("forest", "rb", "l", "a sandy access road curving inland beside a short timber pier reaching from a pine clearing into a woodland pond, a small boathouse half hidden across the inlet"),
    "timber": ("crossing", "mr", "f", "a narrow wooden road bridge across a mountain creek in dense fir woods, moss-covered abutments and a distant rocky notch"),
    "drumlins": ("fields", "r", "-", "a country road cresting rolling low hills between hedgerows, a single old elm marking the bend"),
    "ranger": ("forest", "mb", "f", "a small ranger station below a stepped waterfall in a mountain forest, spray caught between basalt shelves"),
    "beacon": ("coast", "b", "s", "a slender white lighthouse on a low rocky headland, bands of sea beyond tide pools and wind-shaped pines"),
    "fishing": ("village", "mrb", "s", "a gravel lane winding inland behind a fishing hamlet, timber sheds on stone foundations above a rocky beach below steep coastal mountains"),
    "fjord": ("coast", "mr", "s", "a cliff road above a Norwegian fjord, overlapping mountain spurs narrowing the sea inlet to a distant slit"),
    "harbour": ("coast", "b", "s", "a small sheltered harbour seen across an old breakwater, a few mooring posts and a sail loft beside the tidal basin"),
    "stacks": ("rock", "m", "s", "a rugged coast beneath a mountain range, sea stacks rising beyond a foreground shelf of dark layered rock"),
    "oldtown": ("village", "rb", "f", "the edge of an old European town on a slow river, a cobbled road tracing a low embankment beneath uneven tiled roofs"),
    "mill": ("fields", "rb", "l", "a cart road passing a timber watermill with a weathered wheel at the outlet of a millpond, willow branches framing the far field"),
    "vines": ("fields", "mr", "-", "a farm road weaving through terraced vines on limestone foothills, rows converging below layered mountain crests"),
    "station": ("rail", "rbt", "-", "a tiny country railway halt with a tiled canopy, one track through open fields and a lane ending at the platform entrance"),
    "stone": ("village", "mrb", "-", "a twisting stone lane between rustic mountain cottages, dry stone walls stepping down to an open valley"),
    "fuel": ("alpine", "mrb", "-", "a modest unbranded filling station tucked into a highway turnout, an immense mountain pass rising behind its low canopy"),
    "castle": ("heritage", "mb", "l", "a small turreted castle on a distant wooded promontory, a lake under layers of receding mountains"),
    "dome": ("heritage", "mrb", "-", "one modest observatory dome on a high mountain shoulder, an access road slipping behind outcrops beneath a wide sky"),
    "viaduct": ("rail", "mbt", "f", "a curved railway viaduct spanning a steep mountain valley, a thread of river far beneath its progressively smaller arches"),
    "suspension": ("crossing", "m", "f", "a narrow pedestrian suspension bridge sagging gently between mountain crags high above a river canyon"),
    "spring": ("rock", "m", "h", "terraced geothermal pools on a mineral shelf, a trace of steam close to the surface and distant volcanic mountains"),
    "fort": ("heritage", "mb", "-", "broken mountain fortress walls on a rocky saddle, an empty arch framing a second ridge across the valley"),
    "dam": ("crossing", "mrb", "l", "a curved concrete dam carrying a service road across the end of a mountain reservoir, scale conveyed by the steep banks"),
    "birch": ("forest", "r", "-", "a gravel road through tall birches on the edge of an open lowland heath, pale trunks in staggered rows"),
    "marsh": ("fields", "", "l", "a reed-fringed marsh with irregular pools between sedge islands, distant low woodland and a fine horizon"),
    "delta": ("coast", "", "f", "a braided river delta seen from a low bluff, pale gravel tongues dividing streams before a distant line of willows"),
    "cirque": ("alpine", "m", "l", "a high glacial cirque with a small tarn cupped in scree, a split granite boulder below sheer mountain walls"),
    "lava": ("rock", "mr", "-", "a narrow road traversing a field of dark volcanic rock, isolated twisted pines below a broad mountain cone"),
    "ravine": ("forest", "m", "f", "a mountain stream tumbling between stepped ledges in a deep cedar ravine, one fallen trunk lodged above the current"),
    "orchard": ("fields", "mr", "-", "a dirt road threading an old apple orchard, irregular rows of gnarled trees opening onto distant mountains"),
    "spit": ("coast", "mr", "s", "a coast road on a narrow dune ridge beside a tidal bay, beach grass and a distant mountainous cape"),
    "larch": ("forest", "m", "-", "an open larch grove on a mountainside, exposed roots and a diagonal strip of grass below receding peaks"),
    "cliffs": ("rock", "r", "f", "a road on top of pale chalk cliffs above a broad river bend, low terraced fields beyond the far bank"),
    "sequoia_road": ("forest", "mr", "f", "a narrow winding road disappearing between immense fluted cinnamon-red giant sequoia trunks, a rocky creek behind a mossy verge, a glimpse of distant mountain ridges through the bend"),
    "sequoia_trail": ("forest", "", "-", "a narrow national park footpath curling around the splintered end of a fallen giant sequoia several times wider than the trail, moss along its length, towering upright sequoias fading into the forest behind"),
    "sequoia_valley": ("forest", "", "f", "a sheltered giant sequoia valley, dark slate river twisting between granite boulders, one modest straight weathered plank footbridge spanning a narrow channel from bank to bank, a single rough handrail half hidden by branches, moss, fallen limbs and fern beds"),
    "meadow": ("alpine", "m", "-", "a mountain meadow broken by leaning slabs of slate, a lone pine on the near shoulder and successive ridges beyond"),
}
BY_SCENE = {place[-1]: key for key, place in PLACES.items()}
HISTORY_SIZE = 15


ILLUSTRATION_STYLE = (
    "Create a highly detailed stylized 2D digital environmental illustration "
    "in {composition}. Match the "
    "sophisticated schematic-painterly landscape concept-art style: expressive "
    "hand-drawn contours, carefully constructed organic forms, layered shapes, "
    "intricate surface detail, visible fine texture, and deliberate natural "
    "light-and-shadow design. Clearly illustrated and art-directed, never a "
    "photograph. Build one coherent continuous landscape with a strong sense of scale. "
    "Distinct foreground, middle ground and distant background; atmospheric "
    "depth; expressive clouds; nuanced natural light. No text, lettering, "
    "numbers, logos, dominant buildings, borders, frames, collage "
    "panels, photography, photorealism, 3D, CGI, flat vector art, primitive "
    "geometric forms, minimalism, or vignette."
)


def illustration_style(portrait):
    composition = ("a tall portrait composition for an iPhone lock screen" if portrait else
                   "a wide edge-to-edge panoramic composition for a TV or desktop wallpaper")
    return ILLUSTRATION_STYLE.format(composition=composition)


def http_json(url, timeout=45):
    req = urllib.request.Request(url, headers={"User-Agent": "ProjectivyWeather/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise OSError(f"Weather API {urllib.parse.urlsplit(url).hostname} HTTP {exc.code}") from exc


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
    if (low_visibility(weather) or int(weather.get("weather_code") or 0) == 3 or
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


def low_visibility(weather):
    visibility = _number(weather, "visibility")
    return (int(weather.get("weather_code") or 0) in (45, 48)
            or (visibility is not None and visibility < 1500))


def time_description(now, daily, weather=None, latitude=None, longitude=None):
    cloud = (weather or {}).get("cloud_cover")
    if low_visibility(weather or {}):
        light = "poor visibility, subdued daylight with soft edges and no direct sunbeams"
    elif cloud is None:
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
    parts = ["reduced visibility" if low_visibility(w) and code < 3 else WMO.get(code, "changeable weather")]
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

    if cloud is not None and not low_visibility(w):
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
                "strong winter wind bending flexible bare branches",
                "very strong winter wind bending trees and driving loose surface snow only where snow is present"
            )
        elif season == "spring":
            wind_phrases = (
                "still spring air and delicate new growth nearly motionless",
                "light spring breeze stirring fresh leaves and young grass",
                "brisk spring wind moving young tree crowns",
                "strong spring wind bending flexible branches",
                "very strong spring wind bending tree crowns and sweeping across open terrain"
            )
        elif season == "summer":
            wind_phrases = (
                "still summer air and nearly motionless foliage",
                "gentle summer breeze moving leaves and grass",
                "fresh summer wind visibly moving tree crowns",
                "strong summer wind bending branches",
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
            "and visible raindrop rings in puddles"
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
        parts.append("moist air with possible delicate mist in sheltered hollows")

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
            (date(year, 1, 6), "January winter tradition", "a quiet winter atmosphere with evergreen branches, natural ice patterns where weather permits and subtle seasonal details; no religious symbols or ceremonies"),
            (date(year, 2, 14), "Valentine's Day", "a restrained touch of warm red accents and a few heart-shaped natural decorations, never a romantic greeting-card scene"),
            (date(year, 3, 8), "early spring celebration", "early spring flowers and delicate fresh decorative details, understated and natural"),
            (date(year, 6, 28), "Constitution Day of Ukraine", "subtle blue-and-yellow Ukrainian color accents in a small ribbon or floral arrangement, with no text or political banners"),
            (date(year, 8, 23), "Ukrainian Flag Day", "a small tasteful blue-and-yellow ribbon or fabric accent moving naturally in the breeze, no lettering"),
            (date(year, 8, 24), "Ukraine's Independence Day", "subtle blue-and-yellow festive accents and a few seasonal flowers, dignified and understated, no text or banners"),
            (date(year, 10, 31), "Halloween", "a few small carved pumpkins or warm lanterns tucked naturally at the edge of the scene, atmospheric rather than frightening"),
            (date(year, 12, 6), "St Nicholas Day", "a cozy early-winter seasonal atmosphere with evergreen branches, a small lantern and a modest wrapped gift; no religious symbols or figures"),
            (date(year, 12, 25), "Christmas", "tasteful evergreen garlands, a few warm lights, natural winter greenery and understated cozy decorations; no nativity scenes, religious figures or symbols"),
        ]
        events.extend((day, name, motif) for day, name, motif in fixed)
        events.extend([
            (easter - timedelta(days=7), "Spring willow tradition", "fresh willow branches and early spring greenery arranged naturally as a subtle Ukrainian seasonal custom; no religious scenes"),
            (easter - timedelta(days=2), "Quiet spring days", "a calm, understated spring landscape with fresh greenery and a few seasonal flowers; no religious imagery or solemn staged scenes"),
            (easter, "Easter", "a few traditional Ukrainian pysanky eggs, spring flowers and willow branches as small cultural seasonal details; no crosses, churches, religious figures or ceremony"),
            (easter + timedelta(days=39), "Late-spring celebration", "a calm late-spring landscape with fresh greenery and a few seasonal flowers; no religious symbols or ceremonies"),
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
        "landscape; preserve the actual weather, "
        "season and time of day. Decorations must be sparse, believable and secondary. "
        "No text, lettering, logos, greeting-card layout, collage, oversized ornaments "
        "or artificial snow unless the weather confirms snowfall."
    )


# A built structure alone (e.g. a dam or a ruined fort) is not enough.
# Anchor decorations to a specific existing, accessible feature of the scene.
HOLIDAY_ANCHORS = {
    "hamlet": "one village house entrance",
    "plateau": "the shepherd hut doorway",
    "pier": "the boathouse entrance",
    "ranger": "the ranger station porch",
    "fishing": "one timber shed doorway facing the village lane",
    "harbour": "the sail loft entrance",
    "oldtown": "one riverside house entrance",
    "mill": "the mill doorway",
    "station": "the waiting area beneath the station canopy",
    "stone": "one cottage porch",
    "fuel": "the filling station entrance",
}


def scene_holiday(now, key):
    # Leave the calendar used by both monitors independent of scene selection.
    anchor = HOLIDAY_ANCHORS.get(key)
    if not anchor:
        return ""
    text = holiday_description(now)
    if not text:
        return ""
    text = text.replace("tucked naturally at the edge of the scene", "in a small cluster")
    return (f"Limit all festive details to {anchor}, only if visible. "
            "Use one small grouping fixed to the structure or resting on its threshold. "
            "Leave surrounding terrain, trees, rocks and water entirely undecorated. "
            "Keep the existing architecture and framing. " + text)


def landscape_details(now, w, light, surface, season, flags):
    """Select compatible physical cues from local conditions, independent of props."""
    code = int(w.get("weather_code") or 0)
    temp = _number(w, "temperature_2m")
    wind = _number(w, "wind_speed_10m")
    cloud = _number(w, "cloud_cover")
    humidity = _number(w, "relative_humidity_2m") or 0
    depth = w.get("landscape_snow_m", w.get("snow_depth")) or 0
    snowing = bool(w.get("snowfall")) or code in (71, 73, 75, 77, 85, 86)
    rain = max(w.get(k) or 0 for k in ("rain", "showers", "precipitation"))
    raining = not snowing and (rain > 0 or 51 <= code <= 67 or code in (80, 81, 82))
    fog = low_visibility(w)
    night = light.startswith("astronomical night")
    day = "daylight" in light.split(";")[0] and "twilight" not in light.split(";")[0]
    calm = wind is not None and wind < 8
    thaw = temp is not None and temp > 0 and (depth or w.get("snow_depth_loss_24h", 0) >= 0.01)
    details = []
    flowing = surface == "f"
    frozen = surface == "l" and temp is not None and temp <= -3 and (w.get("consecutive_freezing_hours") or 0) >= 120
    wet = surface != "-" and not frozen
    if snowing:
        details.append("Flakes stand out against dark trees and rocks, thinning with distance.")
    elif raining:
        details.append("Wet surfaces darken, with overlapping rings in puddles and tiny streams of runoff.")
        if rain >= 4 or code in (65, 82):
            details.append("A dense rain curtain veils the background.")
    elif w.get("prior_rain_mm", 0) >= 0.3 and temp is not None and temp > 0:
        details.append("Show receding puddles and drops on branches.")
    elif thaw:
        details.append("Small melt channels cross damp soil.")
    elif depth >= SNOW_COVER_M:
        details.append("Snow settles on shaded branches and rough ground.")
    elif temp is not None and temp <= 0 and humidity >= 90:
        details.append("Fine frost edges shaded grass and twigs.")
    if wind is not None and wind >= 15:
        details.append("Flexible vegetation bends consistently downwind.")
        if wind >= 30 and flowing:
            details.append("Tiny flecks of foam catch against exposed stones in the current.")
    if code >= 95:
        details.append("A distant lightning flash briefly outlines the horizon.")
    elif fog:
        details.append("Fog dissolves distant shapes. Keep nearby textures distinct.")
    elif not night and (w.get("cloud_cover_low") or 0) >= 75:
        details.append("Distant forms fade into cool diffuse light under low clouds.")
    elif day and cloud is not None and cloud <= 50 and code < 45 and not raining and not snowing:
        details.append("Low sunlight stretches shadows across the ground." if light.startswith("low-angle")
                       else "Sunlight picks out subtle relief in exposed surfaces.")
        if temp is not None and temp >= 30 and humidity < 65:
            details.append("Subtle heat shimmer softens the background.")
    if wet and night:
        details.append("Open water is nearly black. Reflections require direct moonlight on liquid areas.")
    elif wet and light.startswith("civil twilight") and cloud is not None and cloud < 65:
        details.append("A muted strip of horizon color reflects on open water.")
    if wet and surface in ("l", "f") and calm and not fog and not raining and not snowing and day and code < 45:
        if now.hour < 10 and humidity >= 94 and temp is not None and temp < 12:
            details.append("A thin layer of cool morning mist hugs sheltered water.")
        elif wind < 5:
            details.append("Only sheltered patches of open liquid water mirror nearby forms.")
    if season == "spring" and not depth and temp is not None and temp > 7:
        details.append("Fresh shoots emerge through damp leaf litter.")
    elif season == "summer" and surface == "l" and temp is not None and temp >= 15 and not depth:
        details.append("Slender reeds fringe a short sheltered section of bank.")
    elif season == "autumn" and not depth:
        details.append("A few amber leaves gather in sheltered hollows.")
    elif season == "winter" and temp is not None and temp < 0 and w.get("recent_melt"):
        details.append("Small refrozen icicles cling beneath damp shaded ledges.")
    return " ".join(details)


def water_description(weather, flowing):
    """Describe the single visible water surface without expanding its footprint."""
    temp = _number(weather, "temperature_2m")
    wind = _number(weather, "wind_speed_10m")
    freezing = int(weather.get("consecutive_freezing_hours") or 0)
    recent = int(weather.get("max_freezing_streak_7d") or 0)
    warm = int(weather.get("consecutive_warm_hours") or 0)
    if temp is not None and temp <= -3 and freezing >= 120:
        state = ("Show clearly frozen margins with fine cracks and a narrow flowing channel."
                 if flowing else "Show matte ice with fine cracks covering most of the surface.")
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


def scene_layout(key, flags, surface, portrait, base_frame=False):
    rng = random.Random(key)
    side = rng.choice(("left", "right"))
    view = rng.choice(("Eye level behind a textured foreground edge.",
                          "Slightly elevated three-quarter view.",
                          "Low viewpoint with an open sightline into depth."))
    frame = ("Stack overlapping planes diagonally around a clear central silhouette."
             if portrait else "Lead the eye across the wide frame with asymmetric masses and a quiet opposite flank.")
    parts = [view, frame, f"Place the main motif just {side} of center. Keep foreground on land."]
    parts.append("Separate a recognizable nearby plant or landform from the middle distance "
                 "with crisp natural edges and tonal contrast within the available light. "
                 "Preserve the actual sky and keep the distant view open.")
    if key.startswith("sequoia_"):
        parts.append("Show immense buttressed bases with deeply furrowed rust bark. Evergreen crowns stay green in every season.")
        parts.append("Frame one side with a massive trunk and leave room for sky above the receding trees."
                     if portrait else "Let tall trunks extend beyond the top edge, with smaller trees for scale.")
        if key == "sequoia_valley":
            parts.append("Muted natural colors, irregular banks, low flat timber deck on logs. Avoid arches, ornamental rails, turquoise water and postcard symmetry.")
    if "m" not in flags:
        parts.append("Keep the local lowland skyline, without alpine peaks.")
    if base_frame and key == "mill":
        parts.append("The cart road stays on one bank and widens into a firm yard beside the landward entrance. A raised grassy verge separates this yard from the pond. "
                     "On the opposite wall the wheel meets the pond outlet. "
                     "A narrow millrace passes beneath its lower paddles where water is open.")
    if surface != "-":
        parts.append("Keep the connected water features off-center, roughly 10–20% of the frame in total.")
    if "b" not in flags:
        parts.append("No buildings.")
    return " ".join(parts)


HOMES = {"hamlet", "stone", "plateau", "ranger", "oldtown", "mill", "fishing"}
FRESH_BANKS = {"marsh", "mill", "pier", "oxbow", "delta"}


def window_cue(key, now, light):
    if key not in HOMES:
        return ""
    morning = 8 if now.weekday() >= 5 else 6
    if not light.startswith("daylight") and (morning <= now.hour < 9 or 16 <= now.hour < 23):
        return "One small occupied window glows faint warm amber, without lighting the surroundings."
    return "Windows remain unlit, reflecting only the ambient sky."


ROAD_DECKS = {"arch", "timber", "dam"}


def road_support(key, surface):
    """Use the same physical route in the master view and each hourly edit."""
    if key in ROAD_DECKS:
        return "the solid roadway deck between its edges, aligned with the approaches above the water"
    if key == "station":
        return "the approach lane ending before the platform, separate from the rails"
    if key == "pier":
        return "the broad sandy road in the lower foreground between its grassy verges"
    if key == "mill":
        return "the visible cart road on the same bank, grass between lane and pond"
    if key in {"switchback", "gorge", "cliffs", "fjord"}:
        return "the full-width road shelf set back from the drop, following its bends"
    if surface != "-":
        return "the landward lane with a continuous strip of solid bank between road and water"
    return "the visible lane between its verges, following its bends and slope"


def route_geometry(key, flags, surface):
    """Keep structural cues in FIXED VIEW even when an edit skips camera directions."""
    parts = []
    if "r" in flags:
        parts.append("Route geometry: one continuous unbranched road, " + road_support(key, surface) + ".")
        if key in ROAD_DECKS:
            parts.append("Both ends meet solid banks at road level, with continuous approaches.")
        elif key != "station":
            parts.append("Both edges follow solid terrain into a bend or out of frame.")
            if surface != "-":
                parts.append("A continuous raised bank separates the entire road from water. Keep the walking verge inland.")
    else:
        parts.append("Keep the landscape roadless.")
    if key == "fishing":
        parts.append("From inland to sea: gravel lane, footpath, sheds, rocky beach, open bay. The lane disappears behind the sheds.")
    if key == "pier":
        parts.append("A separate narrow plank jetty starts at the bank and ends over the pond. Only a footpath connects it to the sandy road.")
    if key in ("suspension", "sequoia_valley"):
        parts.append("One footbridge spans the gap with both ends anchored to walkable banks.")
    if "t" in flags:
        parts.append("Two continuous parallel rails with sleepers narrowing into the distance.")
        if key == "viaduct":
            parts.append("Both ends of the rail deck join the hillsides, arches supported by piers down to the valley floor.")
    if "b" in flags and key not in ROAD_DECKS | {"viaduct"}:
        parts.append("Buildings rest on level foundations embedded in land, entrances reached from solid ground.")
    return " ".join(parts)


def accents(key, flags, surface, weather, light, season, now):
    """Generate a stable hourly tableau. Moving subjects cross the frame in shorter stages."""
    hour = now.hour
    weekend = now.weekday() >= 5
    seed = f"{key}:{now.date()}"
    rng = random.Random(f"{seed}:{hour}")
    day = light.startswith(("daylight", "low-angle daylight"))
    twilight = light.startswith(("low-angle daylight", "civil twilight"))
    code = int(weather.get("weather_code") or 0)
    temp = _number(weather, "temperature_2m")
    wind = _number(weather, "wind_speed_10m") or 0
    gust = _number(weather, "wind_gusts_10m") or 0
    snow = weather.get("landscape_snow_m", weather.get("snow_depth")) or 0
    if (low_visibility(weather) or code >= 95 or code in (65, 75, 82, 86)
            or wind >= 45 or gust >= 55 or (weather.get("precipitation") or 0) >= 4):
        return []
    dry = code < 45 and not any(weather.get(k) for k in ("precipitation", "snowfall", "rain", "showers"))
    outdoor = day and dry and wind <= 25 and gust < 40
    mild = outdoor and temp is not None and temp >= 8 and not snow
    unfrozen = mild and (weather.get("max_freezing_streak_7d") or 0) < 72
    rush = not weekend and hour in (7, 8, 9, 16, 17, 18)
    # Keep direction consistent through an hour. Skip intermediate stages for sparse updates.
    toward = rng.choice((True, False))
    stage = now.minute // 20
    depth = ("far", "middle", "near")[stage if toward else 2 - stage]
    motion = ("approaching the viewer" if toward else "receding from the viewer")
    travel = f" in the {depth} stretch, {motion}, small in frame"
    items = []
    traffic = "r" in flags
    # On waterfronts the distant route often collapses into the shoreline.
    # Choose one stretch of the broad approach rather than aiming at a landmark.
    shoreline = surface != "-" and key not in ROAD_DECKS
    road_depth = "foreground" if shoreline else depth
    road_travel = f" in the {road_depth} stretch, {motion}, small in frame"
    if "t" in flags and 5 <= hour < 23 and rng.random() < (.68 if rush else .30):
        items.append("a short regional train with wheels aligned on the rails" + travel + ("" if day else ", tiny marker lights"))
    if not items and key in ("harbour", "fishing"):
        if wind < 25 and dry and rng.random() < .50:
            if day and 6 <= hour < 17:
                items.append("one small fishing boat afloat in open water crossing the basin" + travel + ", a fine wake")
            else:
                items.append("one small unlit fishing boat afloat in open water at anchor offshore, no wake")
    elif not items and unfrozen and key in ("pier", "mill", "oxbow") and rng.random() < .20:
        items.append("a small rowing boat afloat in open water tied at the bank, no wake")
    if not items and traffic and rng.random() < (.62 if rush else .27 if day else .09):
        # Keep the existing odds for two-wheelers, leaving other slots empty.
        options = [None]
        if mild:
            options.append("one cyclist")
            if temp >= 15:
                options.append("one motorcyclist")
        rider = rng.choice(options)
        if rider:
            item = rider + " following the road" + road_travel + ", centered on " + road_support(key, surface)
            if shoreline:
                item += ", both road edges visible outside the tires"
            items.append(item)

    if outdoor and rng.random() < (.34 if weekend else .17) and not any("cyclist" in x for x in items):
        if key == "mill":
            items.append("one walker on the grassy verge of the foreground path, boots on dry land far from the pond")
        elif unfrozen and key in FRESH_BANKS and hour < 17 and rng.random() < .5:
            items.append("one angler in seasonal clothing on the dry bank, away from the waterline")
        elif key == "sequoia_trail":
            items.append("one hiker in weather-appropriate clothing with boots on the footpath" + travel)
        else:
            if key in ("suspension", "sequoia_valley"):
                footing = "on the solid pedestrian deck between its edges, boots resting on planks"
            elif key in ROAD_DECKS:
                footing = "on a level verge of the land approach clear of the driving lane"
            elif key == "station":
                footing = "on the platform well back from the track edge"
            elif "r" in flags:
                footing = "on the inland footpath or grassy verge, both feet outside the roadway"
            elif key == "spring":
                footing = "on the broad stable outer rim well away from the hot pools"
            elif "t" in flags:
                footing = "on a separate path well away from the rails"
            elif surface != "-":
                footing = "on a broad dry patch inland with both feet visible, clear of water, cliffs and traffic"
            else:
                footing = "on a level patch of ground clear of traffic and steep edges"
            items.append("one walker dressed for the weather " + footing + travel)

    if len(items) < 2 and dry and wind < 30 and rng.random() < (.56 if twilight else .26 if day else .14):
        animal = None
        if surface == "s":
            if day or twilight:
                animal = "one gull in flight gliding low above the shore"
        elif key.startswith("sequoia_"):
            animal = "one mule deer sheltered among the trees, clear of the route"
        elif key == "mill":
            if day and rng.random() < .5:
                animal = "one small bird perched on a low branch above the grassy bank"
            else:
                animal = "one cat on the landward doorstep, paws resting on the solid step by the entrance"
        elif key in HOMES or key in ("station", "fuel"):
            animal = "one cat sitting on the solid landward doorstep by the building door, paws visibly resting on the step"
        elif surface == "h":
            animal = "one small bird perched on a dry rock beyond the steam" if day else None
        elif key in ("cirque", "lava", "dome", "fort"):
            if day or twilight:
                animal = "a single mountain goat on solid rock"
        elif unfrozen and key in FRESH_BANKS:
            animal = "two ducks swimming in open liquid water near the bank, small wakes"
        elif key not in ("suspension", "viaduct", "dam", "arch"):
            animals = ["a fox slipping behind cover", "a hare on the grassy margin"]
            if twilight:
                animals.append("one roe deer beside the trees")
            if season == "winter" and snow >= SNOW_COVER_M:
                animals.append("a short trail of paw prints in snow")
            animal = rng.choice(animals)
        if animal:
            if not animal.startswith(("one gull", "two ducks", "one cat", "one small bird")):
                animal += ", on firm land clear of traffic and the waterline" if surface != "-" else ", on firm land clear of traffic"
            if "t" in flags and "on firm land" in animal:
                animal += ", beyond the railway embankment"
            items.append(animal + ", small in the middle ground")
    return items


def scene_continuity(key, flags, now, weather, light, base_frame):
    """Hold the camera and landmarks steady while the atmosphere changes."""
    daylight = light.startswith(("daylight", "low-angle daylight"))
    dim = "twilight" in light.split(",")[0] or light.startswith("astronomical night")
    poor = low_visibility(weather)
    fixed = ("Keep the horizon, terrain, shoreline, routes and tree positions fixed. "
             "Keep the entire scene free of cars, vans, trucks and buses, moving or parked.")
    fixed += " " + route_geometry(key, flags, PLACES[key][2])
    if "b" in flags:
        fixed += (" Preserve every structure at its original position, scale and silhouette, "
                  "including roofs, openings and attached parts. No additions or demolition.")
    if key == "mill":
        fixed += (" Keep the mill wheel attached to the same wall. Reserve the pond for water, "
                  "reflections and any listed aquatic life or boat. The entrance and yard are on the inland side.")
    if key == "beacon":
        fixed += (" One complete slender white lighthouse stands on the headland. "
                  "Retain its full height, narrow windows, gallery railing, glazed lantern "
                  "and dark cap even when unlit.")
        windows = ("The lighthouse lantern is on, a small warm point softened by haze where present. "
                   "Keep the tower and coast dark outside that light at night." if dim or poor else
                   "The lighthouse lantern is off. Its glass reflects the sky without glow or beam.")
    elif key in HOMES:
        windows = window_cue(key, now, "daylight" if daylight and not poor else "dim")
    elif key in {"pier", "harbour", "station", "fuel", "castle"}:
        windows = ("One dim window or entrance lamp only." if (dim or poor) and 6 <= now.hour < 23
                   else "Keep windows and exterior lamps unlit.")
    else:
        windows = ""

    sky = ("Let the forecast determine the entire sky. " if base_frame else
           "Redraw the sky independently of the reference cloud silhouettes. ")
    cloud = _number(weather, "cloud_cover")
    if poor:
        sky += "Obscure distant detail according to visibility."
    elif cloud is not None and cloud > 0:
        sky += ("Vary the contours and spacing of cloud layers with the wind. "
                "Shape their volume with soft tonal transitions under the current light.")
    if daylight and not poor:
        sky += (" Where visible, separate foliage into muted natural tonal groups, "
                "with small gaps, fine twig tips and broken bark texture. Where present, distinguish "
                "stone seams, road grain and grass blades with fine strokes in lit areas.")
    return "FIXED VIEW: " + fixed + "\nATMOSPHERE: " + sky + "\n", windows


def snow_cue(depth, weather):
    if depth <= 0:
        return " Remove any local ground snow inherited from the reference."
    if depth < SNOW_COVER_M:
        return (" Keep tiny traces in the same sheltered hollows at the foot of rocks "
                "or vegetation. Keep open ground bare.")
    if (weather.get("snowfall") or 0) > 0:
        return " Accumulate fresh snow over existing patches to the specified depth."
    if (weather.get("snow_depth_loss_24h") or 0) > 0 and (weather.get("temperature_2m") or 0) > 0:
        return " Melt exposed edges first, retaining snow longer in the same shaded hollows."
    return " Keep the footprint of settled snow consistent wherever the depth allows."


def make_prompt(now, weather, daily, scene, latitude=None, longitude=None, *, portrait=False, base_frame=False):
    key = BY_SCENE[scene]
    _, flags, surface, _ = PLACES[key]
    flowing = surface == "f"
    framing = scene_layout(key, flags, surface, portrait, base_frame)
    if surface == "s":
        water = "Open salt water. Scale the swell to wind and shelter, with foam only at breaking waves."
    elif surface == "h":
        water = "Liquid geothermal pools with delicate ripples. Keep steam local to the warm surface."
    elif surface != "-":
        water = water_description(weather, flowing)
    else:
        water = ""
    season_key = season_name(now.month)
    season = SEASONS[now.month]
    time_text = time_description(now, daily, weather, latitude, longitude)
    weather_text = describe_weather(now, weather)
    holiday_text = scene_holiday(now, key)
    snow_depth = weather.get("landscape_snow_m", weather.get("snow_depth")) or 0
    snowfall = _number(weather, "snowfall") or 0

    if snow_depth >= SNOW_COVER_M:
        ground = f"Local ground snow about {snow_depth * 100:.1f} cm deep, at foreground elevation."
    elif snow_depth > 0:
        ground = ("Almost entirely bare ground. A few tiny shaded traces at most. "
                  "Keep the ground free of continuous snow.")
    else:
        ground = "Snow-free local ground."
    dark = time_text.startswith("astronomical night;")
    obscured = (max((weather.get(k) or 0) for k in ("cloud_cover", "cloud_cover_low", "cloud_cover_mid", "cloud_cover_high")) >= 65
                or low_visibility(weather) or int(weather.get("weather_code") or 0) == 3)
    exposure = "Use the same sky illumination across all surfaces."
    if dark:
        exposure = ("Very dark rural night. Any snow is muted charcoal grey with faint contours. "
                    "Keep clouds and shaded snow dark, without a bright rim or luminous horizon. ")
        if obscured:
            exposure += "Opaque cloud or fog obscures stars and Moon. No sky glow, blue hour or moonlit snow."
        else:
            exposure += "Only the specified lunar light may pick out exposed edges."

    if season_key == "winter":
        rules = (
            "WINTER: bare deciduous trees, dormant vegetation, dark evergreen "
            "conifers and cold muted colors. No summer meadows, flowers or "
            "autumn foliage. "
        )
        if snow_depth >= SNOW_COVER_M:
            rules += "Match the forecast snow depth on the ground. "
        elif snow_depth > 0:
            rules += "Keep only thin patches of snow in shaded places, with exposed dormant grass. "
        elif snowfall > 0 or weather.get("weather_code") in (71, 73, 75, 77, 85, 86):
            rules += "Show falling snow without established ground cover. "
        else:
            rules += "Snow-free winter ground with dormant grass. "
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

    selected = [] if base_frame else accents(key, flags, surface, weather, time_text, season_key, now)
    continuity, windows = scene_continuity(key, flags, now, weather, time_text, base_frame)
    if not base_frame:
        ground += snow_cue(snow_depth, weather)
    else:
        framing += " Empty landscape except for the specified permanent features."
        framing += " Leave all routes and surroundings free of people, animals and vehicles."
    print("Scene accents: " + ("; ".join(selected) if selected else "none"))
    objects = ("; ".join(selected) if selected else "no people, animals or vehicles")
    if selected:
        # Give the model a single inventory, without repeating the names of subjects.
        objects = "Single moment. " + ("exactly " if objects.startswith("one ") else "") + objects + ". Show each listed group once in the entire frame"
        objects += (". Match scale, perspective and contact shadows. If cramped, shift along the same surface")
        if surface != "-":
            objects += (". Keep land subjects off water and ice on their specified surfaces")
        if any("on the road" in item or "following the road" in item for item in selected):
            objects += ". Wheels must touch the visible lane with a contact shadow directly underneath"
        if any(item.startswith(("one walker", "one hiker", "one angler")) for item in selected):
            objects += ". Place feet on the local slope with a natural stance, clear of moving traffic"
        if any("paws" in item or "on firm land" in item for item in selected):
            objects += ". Ground each standing animal naturally, paws or hooves following the terrain"
        if any("perched" in item for item in selected):
            objects += ". Show the bird gripping its perch with its feet"
        if any("train" in item for item in selected):
            objects += ". Each carriage follows the rail curvature, wheelsets on both rails"
        if any("afloat" in item for item in selected):
            objects += ". The waterline meets the hull below the gunwale, clear of obstacles"
        objects += ". Leave out only a subject with no suitable support"
    summits = ""
    if "m" in flags:
        summits = ("HIGH SUMMITS: " + SUMMIT_SNOW[now.month]
                   + " Confine alpine snow to high elevations. Respect fog, clouds and darkness.\n")
    rules += (
        " Follow the weather above. Preserve the selected landscape's single location, "
        "terrain and composition; do not introduce a second setting or unrelated "
        "landscape features. Do not add unforecast precipitation, local snow, lightning "
        "or extreme wind. Keep all atmospheric effects physically plausible."
    )
    night_rules = ""
    if time_text.lower().startswith("astronomical night;"):
        artificial_light = (
            f"Keep festive illumination to a few tiny, dim, warm holiday lights at {HOLIDAY_ANCHORS[key]}, without ambient glow. "
            if holiday_text and ("lights" in holiday_text or "lantern" in holiday_text)
            else "No artificial lights. "
        )
        if windows or any("lights" in item for item in selected):
            artificial_light = artificial_light.replace("No artificial lights.", "No additional light sources.")
        elif "b" in flags and key not in ("arch", "fort", "viaduct", "dam", "dome") and "festive illumination" not in artificial_light:
            artificial_light = "Only one faint warm window in the building. Avoid ambient glow. "
        night_rules = (
            "NIGHT EXPOSURE OVERRIDE: This is a genuinely dark rural night, not "
            "blue-hour, not dusk, not twilight and not a bright cinematic night. "
            "Render the overall image at very low nighttime luminance. The sky "
            "must be deep navy to almost black, not bright blue or glowing. "
            "Landscape forms must read mostly as dark silhouettes "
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
        illustration_style(portrait) + "\n\nLANDSCAPE: " + scene + ".\n"
        + continuity
        + "COMPOSITION RULES: " + framing + "\n"
        + ("WINDOWS: " + windows + "\n" if windows else "")
        + "SMALL ACCENTS: " + objects + ". Keep accents small. "
        "Keep the rest of the landscape uncluttered, without signs or lettering.\n"
        + "LOCAL GROUND: " + ground + "\n"
        + "LIGHTING: " + exposure + "\n"
        + ("WATER SURFACE: " + water + "\n" if water else "")
        + "LANDSCAPE DETAILS: " + landscape_details(now, weather, time_text, surface, season_key, flags) + "\n"
        + "SEASON: " + season + ".\n"
        + summits
        + ("HOLIDAY CONTEXT: " + holiday_text + "\n" if holiday_text else "")
        + "TIME AND LIGHT: " + time_text + ".\n"
        + (night_rules + "\n" if night_rules else "")
        + "CURRENT WEATHER: " + weather_text + ".\n"
        + "STRICT SEASONAL AND WEATHER RULES: " + rules + "\n"
        + "Create one coherent, richly detailed landscape. Integrate the actual "
        "time of day, season and combined weather conditions naturally into the "
        "entire environment."
    )


def daily_state(outdir, now):
    """One private snapshot per output directory, independent of JPEG pruning."""
    try:
        data = json.loads((Path(outdir) / ".daily-scene.json").read_text())
        if (isinstance(data, dict) and data.get("day") == now.date().isoformat()
                and isinstance(data.get("key"), str) and data["key"] in PLACES):
            ref = base64.b64decode(data["reference"], validate=True)
            if ref.startswith(b"\xff\xd8") and ref.endswith(b"\xff\xd9"):
                # Old village references can contain a road drawn as a pier.
                # Rebuild this scene once, retaining the old file until a successful save.
                if data["key"] == "fishing" and data.get("layout") != "inland-v1":
                    return data["key"], None
                return data["key"], ref
    except (OSError, KeyError, ValueError, TypeError):
        pass
    return None, None


def daily_plan(outdir, now):
    key, ref = daily_state(outdir, now)
    if key is None:
        scene = choose_scene(Path(outdir) / "scene_history.json", now.month, record=False)
    else:
        scene = PLACES[key][-1]
    print("Daily scene:", now.date(), BY_SCENE[scene], "reference" if ref else "new")
    return scene, ref


def thumbnail(image):
    from io import BytesIO
    from PIL import Image
    with Image.open(BytesIO(image)) as original:
        original.thumbnail((496, 496), Image.Resampling.LANCZOS if hasattr(Image, "Resampling") else Image.LANCZOS)
        result = BytesIO()
        original.convert("RGB").save(result, "JPEG", quality=92)
        return result.getvalue()


def save_daily(outdir, now, scene, reference):
    path = Path(outdir) / ".daily-scene.json"
    data = dict(day=now.date().isoformat(), key=BY_SCENE[scene],
                reference=base64.b64encode(reference).decode("ascii"))
    if data["key"] == "fishing":
        data["layout"] = "inland-v1"
    with tempfile.NamedTemporaryFile(dir=outdir, delete=False, mode="w") as stream:
        tmp = Path(stream.name)
        try:
            json.dump(data, stream)
            stream.flush()
            os.fsync(stream.fileno())
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    record_scene(Path(outdir) / "scene_history.json", scene)


def edit_prompt(prompt, reference):
    if not reference:
        return prompt
    # Lead with the changes so the model can relight even a very dark first frame.
    cues = [line for line in prompt.splitlines() if line.startswith(
        ("CURRENT WEATHER:", "TIME AND LIGHT:", "LOCAL GROUND:", "WINDOWS:", "SMALL ACCENTS:"))]
    if "\nFIXED VIEW: " in prompt:
        fixed = [line for line in prompt.splitlines() if line.startswith(("FIXED VIEW:", "ATMOSPHERE:"))]
        # Describe the edit before mentioning background objects that could be
        # mistaken for a second route. Keep the full layout for new base frames.
        inventory = [line for line in cues if line.startswith("SMALL ACCENTS:")]
        changes = [line for line in cues if line not in inventory]
        moving = any("Wheels must touch" in line for line in inventory)
        return ("Edit image 0 from the exact same camera and crop. Apply the specified illustration style.\n"
                + "\n".join(inventory + fixed + changes) + "\n"
                "Relight all surfaces, shadows and reflections for the current time. "
                "Match ground cover to LOCAL GROUND. Follow SMALL ACCENTS for the current subjects "
                "and their placement on existing terrain.\n"
                + "\n".join(line for line in prompt.splitlines() if line not in fixed + cues
                             and not (moving and line.startswith("COMPOSITION RULES:"))))
    return ("Edit image 0. Keep the exact viewpoint, framing, horizon, terrain contours, "
            "shoreline and permanent structures wherever present. Preserve the drawing style. "
            "Follow SMALL ACCENTS for the current subjects and their placement on existing terrain. "
            "Replace the original lighting, sky, weather, snow and temporary subjects "
            "with today's current conditions below. Relight the entire scene, including "
            "shadows and reflections. Do not copy the original time of day.\n"
            + "\n".join(cues + [line for line in prompt.splitlines() if line not in cues]))


def generation_lock(outdir, dry_run):
    import fcntl
    if dry_run:
        return
    outdir.mkdir(parents=True, exist_ok=True)
    lock = (outdir / ".generation.lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        raise RuntimeError("Wallpaper generation already in progress for this screen")
    return lock


def multipart_body(fields, boundary, reference=None):
    chunks = []
    for name, value in fields.items():
        chunks.extend([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
            str(value).encode(),
            b"\r\n"
        ])
    if reference:
        chunks.extend([
            f"--{boundary}\r\n".encode(),
            b'Content-Disposition: form-data; name="input_image_0"; filename="scene.jpg"\r\n',
            b'Content-Type: image/jpeg\r\n\r\n', reference, b"\r\n"
        ])
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks)


# Both screens use the same Workers AI account and model on this host.
CF_PAUSE = Path.home() / ".weather-workers-ai-until"


def cloudflare_pause():
    try:
        until = datetime.fromisoformat(CF_PAUSE.read_text().strip())
        if until > datetime.now(timezone.utc):
            return f"Cloudflare paused until {until.isoformat()}"
    except (OSError, TypeError, ValueError):
        pass
    return ""


def retry_deadline(value, code, now):
    if code == "3036":
        until = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        until = now
    try:
        value = (value or "").strip()
        if value.isdecimal():
            retry = now + timedelta(seconds=int(value))
        else:
            retry = parsedate_to_datetime(value).astimezone(timezone.utc)
        return max(until, retry), "utc-reset" if until > retry and code == "3036" else "header"
    except (TypeError, ValueError, OverflowError, OSError):
        fallback = now + timedelta(minutes=10)
        return max(until, fallback), "utc-reset" if until > fallback else "local-10m"


def retry_time(value, code, now):
    return retry_deadline(value, code, now)[0]


def diagnostic_message(error, private):
    message = error.get("message") if isinstance(error, dict) else None
    if not isinstance(message, str) or not message.strip():
        return "[missing]"
    for value in private:
        if value:
            message = message.replace(value, "[redacted]")
    message = " ".join(message.split())
    message = re.sub(r"(?i)https?://\S+|[\w.+-]+@[\w.-]+", "[redacted]", message)
    message = re.sub(r"(?i)\b(?:bearer|authorization|api[_-]?key|token|password|prompt)\b.*", "[redacted]", message)
    message = re.sub(r"[A-Za-z0-9_=-]{24,}", "[redacted]", message)
    return json.dumps(message[:320])


def cloudflare_error(status, payload, headers, private=()):
    # Log only diagnostic fields. Never dump raw response data, request URLs or credentials.
    errors = payload.get("errors") if isinstance(payload, dict) else None
    error = errors[0] if isinstance(errors, list) and errors else payload
    code = str(error.get("code")) if isinstance(error, dict) else ""
    if not code.isdecimal() or len(code) > 10:
        code = "unknown"
    reason = {"3036": "daily allocation exhausted", "3040": "capacity temporarily exceeded"}
    detail = f"Cloudflare HTTP {status} code={code} {reason.get(code, '')}"
    if code == "4006":
        detail += "message=" + diagnostic_message(error, private) + " model=" + MODEL.rsplit("/", 1)[-1]
    ray = headers.get("cf-ray", "")
    if ray and ray.replace("-", "").isalnum():
        detail += f" ray={ray[:48]}"
    if status == 429:
        until, source = retry_deadline(headers.get("Retry-After"), code, datetime.now(timezone.utc))
        detail += f" retry_source={source}"
        try:
            with tempfile.NamedTemporaryFile(mode="w", dir=CF_PAUSE.parent, delete=False) as f:
                f.write(until.isoformat())
            os.replace(f.name, CF_PAUSE)
            detail += f" retry after {until.isoformat()}"
        except OSError as exc:
            detail += f" cannot save cooldown (errno {exc.errno})"
    return RuntimeError(detail)


def generate(prompt, env, width, height, timeout, reference=None):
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
    }, boundary, reference)
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Authorization": "Bearer " + token,
        "Content-Type": "multipart/form-data; boundary=" + boundary
    })
    pause = cloudflare_pause()
    if pause:
        raise RuntimeError(pause)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        with exc:
            try:
                payload = json.loads(exc.read(65536))
            except (ValueError, OSError):
                payload = {}
            raise cloudflare_error(exc.code, payload, exc.headers or {}, (token, account, prompt)) from None
    if not payload.get("success"):
        raise cloudflare_error(200, payload, {}, (token, account, prompt))
    encoded = payload.get("result", {}).get("image")
    if not encoded:
        raise RuntimeError("Cloudflare response does not contain result.image")
    image = base64.b64decode(encoded)
    from io import BytesIO
    from PIL import Image
    with Image.open(BytesIO(image)) as decoded:
        decoded.load()
        if (decoded.width > decoded.height) != (width > height):
            raise ValueError("Wrong image orientation returned by Cloudflare")
    return image


def season_name(month):
    if month in (12, 1, 2):
        return "winter"
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    return "autumn"


def recent_places(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [k for k in data if isinstance(k, str) and k in PLACES][-HISTORY_SIZE:]


def record_scene(history_path, scene):
    path = Path(history_path)
    history = recent_places(path)
    if history[-1:] == [BY_SCENE[scene]]:
        return
    history.append(BY_SCENE[scene])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(history[-HISTORY_SIZE:], indent=2), encoding="utf-8")
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def choose_scene(history_path, month, *, record=True):
    # Season is applied by make_prompt, so a month boundary never resets rotation.
    history = recent_places(history_path)
    previous = PLACES[history[-1]][0] if history else None
    keys = [k for k, row in PLACES.items() if k not in history and row[0] != previous]
    scene = PLACES[random.choice(keys)][-1]
    if record:
        record_scene(history_path, scene)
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
    outdir = Path(args.output_dir)
    # Hold the lock through publication and history update.
    lock = generation_lock(outdir, args.dry_run)
    try:
        render(args, outdir, now, weather, daily, lat, lon, place, forecast_time)
    finally:
        if lock:
            lock.close()


def render(args, outdir, now, weather, daily, lat, lon, place, forecast_time):
    scene, reference = daily_plan(outdir, now)
    prompt = make_prompt(now, weather, daily, scene, lat, lon, base_frame=reference is None)

    prompt = edit_prompt(prompt, reference)
    print("Location:", place, f"({lat:.4f}, {lon:.4f})")
    print("Local time:", now.isoformat())
    print("Forecast hour:", forecast_time)
    print("Scene:", scene)
    print("Weather:", describe_weather(now, weather))
    print("\nPROMPT:\n" + prompt)

    if args.dry_run:
        return

    env = load_env(args.env)
    image_bytes = generate(prompt, env, args.width, args.height, args.timeout, reference)
    if reference is None:
        first_frame = thumbnail(image_bytes)
    filename = "weather-" + now.strftime("%Y%m%d-%H%M%S") + ".jpg"
    output = outdir / filename
    # Publish a complete file even when nginx reads the directory mid-write.
    with tempfile.NamedTemporaryFile(dir=outdir, delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write(image_bytes)
            stream.flush()
            os.fsync(stream.fileno())
            staged.chmod(0o644)
            staged.replace(output)
        finally:
            staged.unlink(missing_ok=True)
    if reference is None:
        save_daily(outdir, now, scene, first_frame)
    print("\nSaved:", output)
    print("Image bytes:", len(image_bytes))
    print("Check actual image format and dimensions with: file", str(output))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("ERROR:", exc, file=sys.stderr)
        sys.exit(1)
