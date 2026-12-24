"""One private comparison of the two TV base frames. Resume by rerunning."""
import fcntl
import os
from pathlib import Path
from io import BytesIO
from PIL import Image, ImageDraw, ImageFont
import weather_monitor as tv
import weather_prompt_generator as gen

SIZE = (1920, 1080)
ROOT = Path.home() / "klein-test"


def save(path, data):
    tmp = path.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def compare():
    prompt_file = ROOT / "prompt.txt"
    if not prompt_file.exists():
        lat, lon, zone, _ = tv.load_location()
        now, weather, daily, *_ = gen.fetch_weather(lat, lon, zone)
        scene, _ = gen.daily_plan(tv.WALLPAPERS, now)
        prompt = gen.make_prompt(now, weather, daily, scene, lat, lon, base_frame=True)
        save(prompt_file, prompt.encode())
        print(now.isoformat(), scene)
    prompt = prompt_file.read_text()
    frames = {}
    for model in ("9b", "4b"):
        path = ROOT / (model + ".jpg")
        if not path.exists():
            pause = gen.cloudflare_pause()
            if pause:
                raise SystemExit(pause)
            gen.MODEL = "@cf/black-forest-labs/flux-2-klein-" + model
            print("Generating", model, flush=True)
            data = gen.generate(prompt, gen.load_env("/etc/cloudflare-ai.env"), *SIZE, 240)
            with Image.open(BytesIO(data)) as image:
                image.load()
                if image.format != "JPEG":
                    buf = BytesIO()
                    image.convert("RGB").save(buf, "JPEG", quality=97, subsampling=0)
                    data = buf.getvalue()
            save(path, data)
        with Image.open(path) as image:
            frames[model] = image.convert("RGB")
            print(path, image.size)
    w = max(im.width for im in frames.values())
    out = Image.new("RGB", (w, sum(im.height + 68 for im in frames.values())), "#12171d")
    draw = ImageDraw.Draw(out)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 34)
    except OSError:
        font = ImageFont.load_default()
    y = 0
    for model in ("4b", "9b"):
        im = frames[model]
        draw.text((24, 14+y), f"FLUX.2 klein {model.upper()}    {im.width} x {im.height}", font=font, fill="white")
        out.paste(im, (0, y+68))
        y += im.height+68
    out.save(ROOT / "compare.jpg", quality=95, subsampling=0)
    print("Ready:", ROOT / "compare.jpg")


if __name__ == "__main__":
    os.umask(0o077)
    ROOT.mkdir(exist_ok=True)
    with (ROOT / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Respect the production pause but keep test errors isolated.
        if not all((ROOT / name).exists() for name in ("4b.jpg", "9b.jpg")):
            pause = gen.cloudflare_pause()
            if pause:
                raise SystemExit(pause)
        gen.CF_PAUSE = ROOT / ".pause"
        try:
            compare()
        except Exception as exc:
            raise SystemExit(str(exc) if str(exc).startswith("Cloudflare ") else type(exc).__name__)
