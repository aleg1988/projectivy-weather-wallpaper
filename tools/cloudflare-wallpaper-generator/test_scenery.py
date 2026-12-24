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
    for _, flags, surface, scene in tv.PLACES.values():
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
                            assert "Christmas (pre-holiday" in prompt
                        if code or hour == 1 or "r" not in flags:
                            assert "cyclist" not in prompt
                        if surface in ("h", "s", "-"):
                            assert "matte ice" not in prompt and "frozen margins" not in prompt
                        if temp < 0 and surface == "l":
                            assert "matte ice" in prompt
    print(f"Passed {count} prompts and {len(recent)} scene selections")


if __name__ == "__main__":
    check()
