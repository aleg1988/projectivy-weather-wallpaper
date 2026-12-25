"""Reuse the private 496 px reference test. Generate only the alternate TV style."""
import base64
import fcntl
import hashlib
import json
import os
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from PIL import Image, ImageDraw, ImageFont
import weather_prompt_generator as gen

PREVIOUS = Path.home() / "reference-test"
ROOT = Path.home() / "style-test"
INK = (
    "Render the same landscape in fine pen and layered gouache. Vary line weight "
    "and use short, tapered crosshatching that follows the form. Separate overlapping "
    "sprays of evergreen needles with small gaps and subtle tonal shifts. Reveal "
    "fracture lines on rocks and broken brush marks in soil where visible. "
    "Model clouds with soft overlapping washes. Concentrate the finest marks "
    "near the viewer, letting distance, darkness and fog soften detail."
)


def alternate(prompt):
    old = "schematic-painterly landscape concept art"
    keep = "Preserve the drawing style."
    if prompt.count(old) != 1 or prompt.count(keep) != 1:
        raise SystemExit("Unexpected reference prompt. No request sent.")
    return prompt.replace(keep, INK).replace(old, "hand-inked gouache landscape art")


def save(path, data):
    tmp = path.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def compare():
    pair = json.loads((PREVIOUS / "pair.json").read_text())
    if pair["model"] != gen.MODEL or pair["seed"] != 251226:
        raise SystemExit("Model or seed changed. No request sent.")
    ref = gen.thumbnail(base64.b64decode(pair["source"], validate=True))
    prompt = alternate(pair["prompt"])
    with Image.open(PREVIOUS / "496.jpg") as im:
        first = im.convert("RGB")
    key = hashlib.sha256(ref + prompt.encode() + pair["model"].encode()).hexdigest()[:20]
    path = ROOT / ("ink-" + key + ".jpg")
    if not path.exists():
        build = gen.multipart_body

        def seeded(fields, boundary, reference=None):
            return build(dict(fields, seed=pair["seed"]), boundary, reference)

        for pause in (gen.CF_PAUSE, PREVIOUS / ".pause", ROOT / ".pause"):
            with patch.object(gen, "CF_PAUSE", pause):
                reason = gen.cloudflare_pause()
                if reason:
                    raise SystemExit(reason)
        print("Reusing 496.jpg. Generating ink and gouache...", flush=True)
        with patch.object(gen, "multipart_body", seeded), patch.object(gen, "CF_PAUSE", ROOT / ".pause"):
            data = gen.generate(prompt, gen.load_env("/etc/cloudflare-ai.env"), 1920, 1080, 240, ref)
        with Image.open(BytesIO(data)) as im:
            im.load()
            if im.format != "JPEG":
                buf = BytesIO()
                im.convert("RGB").save(buf, "JPEG", quality=97, subsampling=0)
                data = buf.getvalue()
        save(path, data)
    with Image.open(path) as im:
        second = im.convert("RGB")
    out = Image.new("RGB", (max(first.width, second.width), first.height + second.height + 120), "#12171d")
    draw = ImageDraw.Draw(out)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 32)
    except OSError:
        font = ImageFont.load_default()
    y = 0
    for title, frame in (("A   Original", first), ("B   Fine ink + gouache", second)):
        draw.text((20, y+10), f"{title}    |    496 px    |    {frame.width} x {frame.height}", font=font, fill="white")
        out.paste(frame, (0, y+60))
        y += frame.height+60
    out.save(ROOT / "compare.jpg", quality=96, subsampling=0)
    print("Ready:", ROOT / "compare.jpg")


if __name__ == "__main__":
    os.umask(0o077)
    ROOT.mkdir(exist_ok=True)
    with (ROOT / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            compare()
        except FileNotFoundError as exc:
            raise SystemExit(f"Missing file: {exc.filename}")
        except Exception as exc:
            raise SystemExit(str(exc) if str(exc).startswith("Cloudflare ") else type(exc).__name__)
