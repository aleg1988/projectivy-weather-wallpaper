"""Private 496 vs 1024 TV comparison. Repeat the command to resume."""
import fcntl
import os
import json
import base64
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from PIL import Image, ImageDraw, ImageFont
import weather_monitor as tv
import weather_prompt_generator as gen

ROOT = Path.home() / "reference-test"
SEED = 251226
SIZES = (496, 1024)


def save(path, data):
    tmp = path.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def prepare():
    file = ROOT / "pair.json"
    if file.exists():
        return json.loads(file.read_text())
    lat, lon, zone, _ = tv.load_location()
    now, weather, daily, *_ = gen.fetch_weather(lat, lon, zone)
    key, ref = gen.daily_state(tv.WALLPAPERS, now)
    if not key:
        raise SystemExit("No daily scene yet. Wait for a successful TV generation.")
    latest = (tv.WALLPAPERS / "latest.jpg").resolve(strict=True)
    if not latest.name.startswith(now.strftime("weather-%Y%m%d-")):
        raise SystemExit("Wait for today's TV wallpaper.")
    source = latest.read_bytes()
    label = latest.name + " (latest)"
    for path in sorted(tv.WALLPAPERS.glob(now.strftime("weather-%Y%m%d-*.jpg"))):
        try:
            data = path.read_bytes()
            if gen.thumbnail(data) == ref:
                source, label = data, path.name + " (original daily frame)"
                break
        except OSError:
            continue
    with Image.open(BytesIO(source)) as im:
        if im.width < 1024 or im.width <= im.height:
            raise SystemExit("Full-size TV source required.")
    prompt = gen.make_prompt(now, weather, daily, gen.PLACES[key][-1], lat, lon, base_frame=False)
    pair = dict(prompt=gen.edit_prompt(prompt, ref), source=base64.b64encode(source).decode(),
                label=label, model=gen.MODEL, seed=SEED)
    save(file, json.dumps(pair).encode())
    return pair


def reference(data, size):
    if size == 496:
        return gen.thumbnail(data)
    with Image.open(BytesIO(data)) as im:
        im.thumbnail((size, size), getattr(Image, "Resampling", Image).LANCZOS)
        buf = BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=92)
        return buf.getvalue()


def compare():
    pair = prepare()
    print("Source:", pair["label"], "seed:", pair["seed"], pair["model"])
    source = base64.b64decode(pair["source"])
    build = gen.multipart_body

    def seeded(fields, boundary, reference=None):
        return build(dict(fields, seed=pair["seed"]), boundary, reference)

    frames = []
    for size in SIZES:
        path = ROOT / f"{size}.jpg"
        if not path.exists():
            ref = reference(source, size)
            print("Generating", size, flush=True)
            with patch.object(gen, "multipart_body", seeded), patch.object(gen, "MODEL", pair["model"]):
                data = gen.generate(pair["prompt"], gen.load_env("/etc/cloudflare-ai.env"),
                                    1920, 1080, 240, ref)
            with Image.open(BytesIO(data)) as im:
                im.load()
                if im.format != "JPEG":
                    buf = BytesIO()
                    im.convert("RGB").save(buf, "JPEG", quality=97, subsampling=0)
                    data = buf.getvalue()
            save(path, data)
        with Image.open(path) as im:
            frames.append(im.convert("RGB"))
            print(path, im.size)
    out = Image.new("RGB", (max(f.width for f in frames), sum(f.height+60 for f in frames)), "#12171d")
    draw = ImageDraw.Draw(out)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 32)
    except OSError:
        font = ImageFont.load_default()
    y = 0
    for size, frame in zip(SIZES, frames):
        draw.text((20,y+10), f"Reference {size} px   |   Output {frame.width} x {frame.height}", font=font, fill="white")
        out.paste(frame, (0,y+60))
        y += frame.height+60
    out.save(ROOT / "compare.jpg", quality=96, subsampling=0)
    print("Ready:", ROOT / "compare.jpg")


if __name__ == "__main__":
    os.umask(0o077)
    ROOT.mkdir(exist_ok=True)
    with (ROOT / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not all((ROOT / f"{s}.jpg").exists() for s in SIZES):
            pause = gen.cloudflare_pause()
            if pause:
                raise SystemExit(pause)
        gen.CF_PAUSE = ROOT / ".pause"
        try:
            compare()
        except Exception as exc:
            raise SystemExit(str(exc) if str(exc).startswith("Cloudflare ") else type(exc).__name__)
