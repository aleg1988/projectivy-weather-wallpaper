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
    assert len(tv.BY_SCENE) == len(tv.PLACES) == 40
    assert [sum(tag in row[1] for row in tv.PLACES.values()) for tag in "mrb"] == [28, 24, 18]
    assert sum(row[2] != "-" for row in tv.PLACES.values()) == 26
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
    with patch.object(random, "random", return_value=0):
        assert not tv.accents("pier", "rb", "l", fog, light, "summer")
        # Disable shuffling for the cap of two accents.
        with patch.object(random, "shuffle"):
            items = tv.accents("pier", "rb", "l", w, "daylight", "summer")
            assert any("rowing boat" in a for a in items)
            items = tv.accents("pier", "rb", "l", dict(w, max_freezing_streak_7d=80), "daylight", "summer")
            assert not any("rowing boat" in a for a in items)
    ice = dict(temperature_2m=-6, consecutive_freezing_hours=130, wind_speed_10m=3)
    assert "matte ice" in tv.water_description(ice, False)
    assert "flowing channel" in tv.water_description(ice, True)
    assert "reflection" not in tv.landscape_details(now, ice, "astronomical night;", "l", "winter", "m")
    assert "thin ice shelf" in tv.water_description(dict(ice, consecutive_freezing_hours=72), False)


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
                key, ref = tv.daily_state(out, now)
                assert key and max(Image.open(BytesIO(ref)).size) < 512
                snapshot = (out / ".daily-scene.json").read_bytes()
                for step in range(1, 13):
                    tv.fetch_weather.return_value = (now + timedelta(hours=step), *result[1:])
                    module.main()
                    assert generate.call_args.args[-1] == ref
                    assert "Edit image 0" in generate.call_args.args[0]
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
                               1920, 1080, 240, sample) == full
            req = urlopen.call_args.args[0]
            body = ("Content-Type: " + req.get_header("Content-type") + "\r\n\r\n").encode() + req.data
            parts = BytesParser(policy=default).parsebytes(body)
            fields = {p.get_param("name", header="content-disposition"): p.get_payload(decode=True)
                      for p in parts.iter_parts()}
            assert fields.get("input_image_0") == sample
            assert fields["width"] == b"1920" and fields["height"] == b"1080"


if __name__ == "__main__":
    check()
    check_holidays()
    check_boundaries()
    check_generation()
    check_api()
    print("Weather boundaries, dry runs, outages and successful saves passed")
