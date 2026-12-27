"""Offline checks. Run with both generator modules in this directory."""
from contextlib import redirect_stdout
from datetime import datetime
from io import StringIO
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import weather_prompt_generator as tv
import iphone_weather_prompt_generator as phone


def check():
    random.seed(3456)
    assert len(tv.BY_SCENE) == len(tv.PLACES) == 43
    assert [sum(tag in row[1] for row in tv.PLACES.values()) for tag in "mrb"] == [29, 25, 18]
    assert sum(row[2] != "-" for row in tv.PLACES.values()) == 28
    assert tv.PLACES["sequoia_road"][:3] == ("forest", "mr", "f")
    assert tv.PLACES["sequoia_valley"][:3] == ("forest", "", "f")
    assert tv.PLACES["sequoia_trail"][:3] == ("forest", "", "-")
    with TemporaryDirectory() as folder:
        path = Path(folder) / "history.json"
        for bad in ("{", "null", '["old description",{},2]'):
            path.write_text(bad)
            tv.choose_scene(path, 1, record=False)
            assert path.read_text() == bad
        recent = []
        for i in range(3000):
            key = tv.BY_SCENE[tv.choose_scene(path, 1 + i % 12)]
            assert key not in recent[-15:]
            assert not recent or tv.PLACES[key][0] != tv.PLACES[recent[-1]][0]
            recent.append(key)
            assert tv.recent_places(path) == recent[-15:]
        assert set(recent) == set(tv.PLACES)
    count = 0
    for key, (_, flags, surface, scene) in tv.PLACES.items():
        for month in range(1, 13):
            for hour in (1, 12):
                now = datetime(2026, month, 24, hour, tzinfo=ZoneInfo("Europe/Kyiv"))
                for code, temp in ((0, 18), (3, 1), (45, 2), (65, 5), (75, -9), (95, 22)):
                    w = dict(weather_code=code, temperature_2m=temp, cloud_cover=100 if code else 0,
                             snow_depth=.05 if temp < 0 else 0, consecutive_freezing_hours=130 if temp < 0 else 0,
                             precipitation=5 if code >= 65 else 0, wind_speed_10m=3)
                    for make in (tv.make_prompt, phone.make_iphone_prompt):
                        with redirect_stdout(StringIO()):
                            prompt = make(now, w, {}, scene, 50, 36)
                        count += 1
                        assert scene in prompt
                        assert "Place the main motif" not in prompt and "Keep the reference camera" in prompt
                        assert "; ;" not in prompt and "LANDSCAPE DETAILS: \n" not in prompt
                        assert "existing settled snow cover" not in prompt
                        assert prompt.count("NIGHT EXPOSURE OVERRIDE") <= 1
                        assert "Reflections require direct moonlight" not in prompt
                        assert "free of cars" in prompt and "wheel tracks" not in prompt
                        assert prompt.startswith(tv.illustration_style(make is phone.make_iphone_prompt))
                        assert "schematic-painterly landscape concept-art style" in prompt
                        assert ("LOCK-SCREEN DEPTH EFFECT" in prompt) == (make is phone.make_iphone_prompt)
                        if key == "mill":
                            assert "free of road vehicles" not in prompt and "empty of traffic" not in prompt
                            assert "visible cart road" in prompt
                        edited = tv.edit_prompt(prompt, b"reference")
                        geometry = tv.route_geometry(key, flags, surface)
                        assert edited.count(geometry) == 1
                        if key == "fishing":
                            assert "pilings" not in edited and "quay" not in edited
                            assert "behind the sheds" in edited and "level foundations" in edited
                        if key in tv.ROAD_DECKS:
                            assert "Both ends meet solid banks" in edited
                        elif surface != "-" and "r" in flags:
                            assert "continuous raised bank" in edited
                        if key == "pier":
                            assert "Only a footpath connects" in edited
                        if key in ("suspension", "sequoia_valley"):
                            assert "both ends anchored" in edited
                        cue = next(line for line in edited.splitlines() if line.startswith("SMALL ACCENTS:"))
                        if "no people, animals or vehicles" not in cue:
                            assert "shift along the same surface" in cue
                            assert "contact shadows" in cue
                            if "afloat" in cue:
                                assert "waterline meets the hull" in cue
                            if "train" in cue:
                                assert "wheelsets on both rails" in cue
                            if "following the road" in cue or "on the road" in cue:
                                assert "Wheels must touch" in cue
                        if key == "sequoia_valley":
                            assert "straight weathered plank footbridge" in prompt
                            assert "low flat timber deck" in prompt
                        if key.startswith("sequoia_"):
                            assert "Evergreen crowns" in prompt
                        assert ("HIGH SUMMITS:" in prompt) == ("m" in flags)
                        assert ("WATER SURFACE:" in prompt) == (surface != "-")
                        assert ("IPHONE PORTRAIT" in prompt) == (make is phone.make_iphone_prompt)
                        assert ("NIGHT EXPOSURE OVERRIDE" in prompt) == (
                            tv.time_description(now, {}, w, 50, 36).startswith("astronomical night;"))
                        if month == 12:
                            if key in tv.HOLIDAY_ANCHORS:
                                assert "Christmas (pre-holiday" in prompt
                                assert tv.HOLIDAY_ANCHORS[key] in prompt
                            else:
                                assert "HOLIDAY CONTEXT" not in prompt
                                assert "holiday lights" not in prompt
                                assert "garlands" not in prompt
                        if code or hour == 1 or "r" not in flags:
                            assert "cyclist" not in prompt
                        if surface in ("h", "s", "-"):
                            assert "matte ice" not in prompt and "frozen margins" not in prompt
                        if temp < 0 and surface == "l":
                            assert "matte ice" in prompt
    print(f"Passed {count} prompts and {len(recent)} scene selections")


def check_holidays():
    from datetime import timedelta
    assert set(tv.HOLIDAY_ANCHORS) <= {k for k, v in tv.PLACES.items() if "b" in v[1]}
    assert "plateau" in tv.HOLIDAY_ANCHORS
    assert not set(tv.HOLIDAY_ANCHORS).intersection(
        ("stacks", "fjord", "fort", "dam", "viaduct", "beacon", "arch", "spring"))
    for i in range(365):
        now = datetime(2026, 1, 1) + timedelta(days=i)
        calendar = tv.holiday_description(now)
        for key in tv.PLACES:
            text = tv.scene_holiday(now, key)
            assert bool(text) == (bool(calendar) and key in tv.HOLIDAY_ANCHORS)
            if text:
                assert tv.HOLIDAY_ANCHORS[key] in text
                assert "at the edge of the scene" not in text


def check_boundaries():
    from unittest.mock import patch
    now = datetime(2026, 12, 24, 12, tzinfo=ZoneInfo("Europe/Kyiv"))
    w = dict(temperature_2m=18, cloud_cover=0, weather_code=0)
    fog = dict(w, visibility=800)
    light = tv.time_description(now, {}, fog, 50, 36)
    assert "poor visibility" in light and "clear sky" not in tv.describe_weather(now, fog)
    assert not tv.accents("pier", "rb", "l", fog, light, "summer", now)
    from datetime import timedelta
    boat = False
    for n in range(100):
        t = now + timedelta(days=n)
        boat |= any("rowing boat" in a for a in tv.accents("pier", "rb", "l", w, "daylight", "summer", t))
        icy = dict(w, max_freezing_streak_7d=80)
        assert not any("rowing boat" in a for a in tv.accents("pier", "rb", "l", icy, "daylight", "summer", t))
    assert boat
    ice = dict(temperature_2m=-6, consecutive_freezing_hours=130, wind_speed_10m=3)
    assert "matte ice" in tv.water_description(ice, False)
    assert "flowing channel" in tv.water_description(ice, True)
    assert "reflection" not in tv.landscape_details(now, ice, "astronomical night;", "l", "winter", "m")
    assert "thin ice shelf" in tv.water_description(dict(ice, consecutive_freezing_hours=72), False)


def check_waterfront_edits():
    import json
    now = datetime(2026, 12, 26, 9, tzinfo=ZoneInfo("Europe/Kyiv"))
    with TemporaryDirectory() as folder:
        root = Path(folder)
        scene = tv.PLACES["fishing"][-1]
        tv.save_daily(root, now, scene, b"\xff\xd8old\xff\xd9")
        path = root / ".daily-scene.json"
        old = json.loads(path.read_text())
        old.pop("layout")
        path.write_text(json.dumps(old))
        assert tv.daily_plan(root, now) == (scene, None)
        assert json.loads(path.read_text()) == old
        new = b"\xff\xd8new\xff\xd9"
        tv.save_daily(root, now, scene, new)
        assert tv.daily_plan(root, now) == (scene, new)
        assert tv.recent_places(root / "scene_history.json") == ["fishing"]
    weather = dict(temperature_2m=1, weather_code=3, cloud_cover=90)
    for make in (tv.make_prompt, phone.make_iphone_prompt):
        for minute, light in [(14, "nautical twilight"), (57, "civil twilight")]:
            now = datetime(2026, 12, 26, 6, minute, tzinfo=ZoneInfo("Europe/Kyiv"))
            from unittest.mock import patch
            with patch.object(tv, "time_description", return_value=light), redirect_stdout(StringIO()):
                prompt = make(now, weather, {}, tv.PLACES["pier"][-1], 50, 36)
            edited = tv.edit_prompt(prompt, b"reference")
            cue = edited.splitlines()[1]
            assert cue.startswith("SMALL ACCENTS:")
            assert "car" not in cue and "free of cars" in edited
            assert edited.count("roe deer") == int(minute == 57)
            assert "COMPOSITION RULES:" in edited
    print("Waterfront morning edit regressions passed")


def check_activity():
    check_waterfront_edits()
    start = datetime(2026, 6, 22, tzinfo=ZoneInfo("Europe/Kyiv"))
    w = dict(temperature_2m=18, weather_code=0, cloud_cover=0)
    def sample(key, h, minute=0, day=22, weather=w):
        now = start.replace(hour=h, minute=minute, day=day)
        _, flags, surface, _ = tv.PLACES[key]
        light = tv.time_description(now, {}, weather, 50, 36)
        return tv.accents(key, flags, surface, weather, light, "summer", now)
    roads_seen = set()
    rain = dict(weather_code=61, precipitation=0.5, temperature_2m=2, cloud_cover=100)
    for h in range(24):
        items = sample("mill", h, minute=41, day=25, weather=rain)
        assert not items
    assert "glows" in tv.window_cue("stone", start.replace(hour=20), "astronomical night")
    assert "unlit" in tv.window_cue("stone", start.replace(hour=23), "astronomical night")
    assert not tv.window_cue("fjord", start, "astronomical night")
    seen = set()
    for key, (_, flags, surface, scene) in tv.PLACES.items():
        for day in range(22, 29):
            for h in range(24):
                items = sample(key, h, day=day)
                assert len(items) <= 2 and items == sample(key, h, day=day)
                assert not sample(key, h, day=day, weather=dict(w, weather_code=95))
                for item in items:
                    if "walker" in item and "r" in flags:
                        assert any(x in item for x in ("verge", "platform", "inland footpath"))
                    if "train" in item:
                        assert "t" in flags
                    assert not any(word in item.split() for word in ("car", "sedan", "hatchback", "parked", "truck", "van", "bus"))
                    if "cyclist" in item:
                        assert "r" in flags
                        roads_seen.add(key)
                        assert tv.road_support(key, surface) in item
                    if key == "mill":
                        assert any(x in item for x in ("grassy verge", "bird perched", "rowing boat", "landward doorstep", "landward wall", "visible cart road"))
                    if "boat" in item or "angler" in item:
                        assert surface in "lsf"
                    if "cat " in item:
                        assert "landward doorstep" in item and "paws" in item
                    if "ducks" in item or "boat" in item:
                        assert "open liquid water" in item or "afloat in open water" in item
                    if any(word in item.split() for word in ("fox", "hare", "deer", "goat")):
                        assert "on firm land" in item
                    seen.update(item.split())
        for make in (tv.make_prompt, phone.make_iphone_prompt):
            with redirect_stdout(StringIO()):
                base = make(start, w, {}, scene, 50, 36, base_frame=True)
            assert "Place the main motif" in base and "Keep the reference camera" not in base
            assert "free of cars" in base
            assert "SMALL ACCENTS: no people, animals or vehicles" in base
            assert ("Route geometry:" in base) == ("r" in flags)
            if "r" in flags:
                assert tv.road_support(key, surface) in base
            if key == "mill":
                assert "raised grassy verge" in base and "millrace" in base and "firm yard" in base
    assert roads_seen == {key for key, (_, flags, _, _) in tv.PLACES.items() if "r" in flags}
    assert {"cat", "train", "cyclist", "motorcyclist", "angler", "fox", "ducks", "gull", "walker", "hiker", "mule"} <= seen
    print(f"Activity checks passed for all {len(tv.PLACES)} settings and 168 hours each")


def check_scene_continuity():
    now = datetime(2026, 12, 25, tzinfo=ZoneInfo("Europe/Kyiv"))
    for hour, visibility, lamp in [(1, 10000, "on"), (7, 10000, "on"),
                                   (8, 10000, "off"), (12, 10000, "off"), (12, 900, "on")]:
        when = now.replace(hour=hour)
        weather = dict(weather_code=3, cloud_cover=100, temperature_2m=2,
                       visibility=visibility, landscape_snow_m=.005)
        scene = tv.PLACES["beacon"][-1]
        with redirect_stdout(StringIO()):
            for base in (True, False):
                prompt = tv.make_prompt(when, weather, {}, scene, 50, 36, base_frame=base)
                result = tv.edit_prompt(prompt, None if base else b"reference")
                assert result.count("FIXED VIEW:") == 1
                assert "Retain its full height" in result
                assert "lighthouse lantern is " + lamp in result
                assert "Only one faint warm window" not in result
                if not base:
                    assert result.index("FIXED VIEW:") < result.index("CURRENT WEATHER:")
                    assert "same sheltered hollows" in result
                    assert "Redraw the sky independently" in result
                if hour == 1:
                    assert "NIGHT EXPOSURE OVERRIDE" in result
                    assert "No artificial lights." not in result
            phone_prompt = phone.make_iphone_prompt(when, weather, {}, scene, 50, 36)
            edited = tv.edit_prompt(phone_prompt, b"reference")
            assert "FIXED VIEW:" in edited and "lighthouse lantern is " + lamp in edited
            assert "Redraw the sky independently" in edited and "same sheltered hollows" in edited
    assert "Remove" in tv.snow_cue(0, {})
    assert "Melt" in tv.snow_cue(.02, dict(temperature_2m=1, snow_depth_loss_24h=.01))
    assert "Accumulate" in tv.snow_cue(.02, dict(snowfall=1))
    assert "footprint" in tv.snow_cue(.02, {})
    print("Shared landmark, visibility, light and snow continuity checks passed")


def check_generation():
    import sys
    from io import BytesIO
    from PIL import Image
    from datetime import timedelta
    from unittest.mock import patch
    now = datetime(2026, 12, 24, 1, tzinfo=ZoneInfo("Europe/Kyiv"))
    result = (now, dict(weather_code=3, temperature_2m=1, cloud_cover=100), {}, "Europe/Kyiv", "01:00")
    with TemporaryDirectory() as d, patch.object(tv, "fetch_weather", return_value=result), \
            patch.object(phone, "load_location", return_value=(50, 36, "auto", "test")), \
            patch.object(tv, "load_env", return_value={}), patch.object(tv, "generate") as generate, \
            redirect_stdout(StringIO()):
        for module in (tv, phone):
            out = Path(d) / module.__name__
            history = out / "scene_history.json"
            args = ["test", "--output-dir", str(out)]
            if module is tv:
                args += ["--lat", "50", "--lon", "36"]
            with patch.object(sys, "argv", args + ["--dry-run"]):
                module.main()
                assert not history.exists()
            with patch.object(sys, "argv", args):
                generate.side_effect = RuntimeError("simulated outage")
                try:
                    module.main()
                except RuntimeError as err:
                    assert str(err) == "simulated outage"
                else:
                    raise AssertionError("Expected generation failure")
                assert not history.exists()
                generate.side_effect = None
                buf = BytesIO()
                Image.new("RGB", (888, 1920) if module is phone else (1920, 1080)).save(buf, "JPEG")
                generate.return_value = buf.getvalue()
                module.main()
                assert len(tv.recent_places(history)) == 1
                images = list(out.glob("*weather-*.jpg"))
                assert len(images) == 1 and images[0].read_bytes() == buf.getvalue()
                assert images[0].stat().st_mode & 0o777 == 0o644
                if module is phone:
                    assert (out / "latest.jpg").resolve() == images[0]

                assert generate.call_args.args[-1] is None
                assert generate.call_args.kwargs["model"] == tv.BASE_MODEL
                assert "Empty landscape" in generate.call_args.args[0]
                key, ref = tv.daily_state(out, now)
                assert key and max(Image.open(BytesIO(ref)).size) < 512
                snapshot = (out / ".daily-scene.json").read_bytes()
                for step in range(1, 13):
                    tv.fetch_weather.return_value = (now + timedelta(hours=step), *result[1:])
                    module.main()
                    assert generate.call_args.args[-1] == ref
                    assert generate.call_args.kwargs["model"] == tv.MODEL
                    assert "Follow SMALL ACCENTS" in generate.call_args.args[0]
                    assert "Empty landscape" not in generate.call_args.args[0]
                    assert (out / ".daily-scene.json").read_bytes() == snapshot
                    assert tv.recent_places(history) == [key]
                assert not images[0].exists() if module is phone else images[0].exists()
                tomorrow = (now + timedelta(days=1)).replace(hour=0)
                tv.fetch_weather.return_value = (tomorrow, *result[1:])
                generate.side_effect = RuntimeError("simulated outage")
                try:
                    module.main()
                except RuntimeError as err:
                    assert str(err) == "simulated outage"
                assert (out / ".daily-scene.json").read_bytes() == snapshot
                generate.side_effect = None
                module.main()
                assert generate.call_args.args[-1] is None
                assert generate.call_args.kwargs["model"] == tv.BASE_MODEL
                assert "Empty landscape" in generate.call_args.args[0]
                new_key, _ = tv.daily_state(out, tomorrow)
                assert new_key and new_key != key
                assert tv.recent_places(history) == [key, new_key]
                tv.fetch_weather.return_value = result


def check_api():
    from email.parser import BytesParser
    from email.policy import default
    from io import BytesIO
    from unittest.mock import patch
    import json
    import base64
    from PIL import Image
    buf = BytesIO()
    Image.new("RGB", (1920, 1080)).save(buf, "JPEG")
    full = buf.getvalue()
    ref = tv.thumbnail(full)
    for sample in (None, ref):
        response = BytesIO(json.dumps(dict(success=True, result=dict(image=base64.b64encode(full).decode()))).encode())
        with patch.object(tv.urllib.request, "urlopen", return_value=response) as urlopen:
            assert tv.generate("test", dict(CLOUDFLARE_ACCOUNT_ID="test", CLOUDFLARE_API_TOKEN="test"),
                               1920, 1080, 240, sample, model=tv.daily_model(sample)) == full
            req = urlopen.call_args.args[0]
            expected = "9b" if sample is None else "4b"
            assert req.full_url.endswith("/ai/run/@cf/black-forest-labs/flux-2-klein-" + expected)
            body = ("Content-Type: " + req.get_header("Content-type") + "\r\n\r\n").encode() + req.data
            parts = BytesParser(policy=default).parsebytes(body)
            fields = {p.get_param("name", header="content-disposition"): p.get_payload(decode=True)
                      for p in parts.iter_parts()}
            assert fields.get("input_image_0") == sample
            assert fields["width"] == b"1920" and fields["height"] == b"1080"


def check_throttle():
    from datetime import timedelta, timezone
    from io import BytesIO
    from unittest.mock import patch
    from urllib.error import HTTPError
    now = datetime(2026, 12, 24, 10, tzinfo=timezone.utc)
    assert tv.retry_time("900", "3040", now) == now + timedelta(minutes=15)
    assert tv.retry_time("Thu, 24 Dec 2026 11:00:00 GMT", "", now) == now + timedelta(hours=1)
    assert tv.retry_time(None, "3036", now) == now + timedelta(hours=14)
    assert tv.retry_time("bad", "", now) == now + timedelta(minutes=10)
    env = dict(CLOUDFLARE_API_TOKEN="secret", CLOUDFLARE_ACCOUNT_ID="account-id")
    assert tv.retry_deadline(None, "4006", now)[1] == "local-10m"
    assert tv.retry_deadline("120", "4006", now)[1] == "header"
    assert tv.diagnostic_message({}, ()) == "[missing]"
    for body, code in [(b'{"errors":[{"code":4006,"message":"Daily limit reached. secret account-id https://private.org Bearer sensitive"}]}', "4006"),
                       (b'{"errors":[{"code":3040,"message":"secret"}]}', "3040"),
                       (b'{"errors":[{"code":3036}]}', "3036"), (b"<html>secret", "unknown")]:
        with TemporaryDirectory() as d, patch.object(tv, "CF_PAUSE", Path(d)/"pause"):
            failure = HTTPError("private", 429, "busy", {"Retry-After":"600"}, BytesIO(body))
            with patch.object(tv.urllib.request, "urlopen", side_effect=failure) as req:
                for width, height in [(1920,1080), (888,1920)]:
                    try:
                        tv.generate("test", env, width, height, 30)
                    except RuntimeError as exc:
                        assert "secret" not in str(exc)
                        if code == "4006" and width == 1920:
                            assert "Daily limit reached." in str(exc) and "retry_source=header" in str(exc)
                            assert not any(x in str(exc) for x in ("account-id", "private.org", "sensitive"))
                        assert ("code="+code if width == 1920 else "paused until") in str(exc)
                    else:
                        raise AssertionError()
                assert req.call_count == 1
                tv.CF_PAUSE.write_text("2000-01-01T00:00:00+00:00")
                assert not tv.cloudflare_pause()
    print("Cloudflare diagnostics and shared cooldown passed")


if __name__ == "__main__":
    check_throttle()
    check()
    check_holidays()
    check_boundaries()
    check_activity()
    check_scene_continuity()
    check_generation()
    check_api()
    print("Weather boundaries, dry runs, outages and successful saves passed")
