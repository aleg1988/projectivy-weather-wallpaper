"""Reuse A, B and C. Render only D using the B prompt with richer color."""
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


HYBRID = (
    "Keep the original full-color digital painting, rich local colors, deep cool "
    "shadows and solid midtones under the specified light. Retain the silhouette "
    "and scale of the main landmark. Layer dark evergreen boughs in subtly different "
    "greens, with small gaps and finely tapered needle tips. Use sparse fine lines "
    "in local shadow colors along bark, rock fissures and grass tufts. Model soil "
    "with short irregular brushstrokes. Sculpt cloud layers with smooth tonal "
    "transitions. Keep distant contours soft. Use opaque color throughout, "
    "without paper grain, pale washes, crosshatching or a white veil."
)


def hybrid(prompt):
    return prompt.replace("Preserve the drawing style.", HYBRID).replace(
        "schematic-painterly landscape concept art", "finely drawn painterly landscape concept art")


def rich_ink(prompt):
    color = (
        "Lay dense, opaque gouache color beneath the fine ink strokes, edge to edge. "
        "Keep the crosshatching clearly visible over rich midtones. Use deep pine "
        "greens with distinct lighter needle clusters in shadow, earthy umber soil "
        "and slate blue water under the specified weather and light. Maintain "
        "natural contrast and deep, transparent-looking shadows with visible detail. "
        "Reserve bright whites for small highlights. No exposed paper or faded veil."
    )
    return alternate(prompt).replace(INK, INK + " " + color)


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
    with Image.open(ROOT / ("ink-" + key + ".jpg")) as im:
        second = im.convert("RGB")
    prompt = hybrid(pair["prompt"])
    key = hashlib.sha256(ref + prompt.encode() + pair["model"].encode()).hexdigest()[:20]
    with Image.open(ROOT / ("hybrid-" + key + ".jpg")) as im:
        third = im.convert("RGB")
    prompt = rich_ink(pair["prompt"])
    key = hashlib.sha256(ref + prompt.encode() + pair["model"].encode()).hexdigest()[:20]
    path = ROOT / ("rich-ink-" + key + ".jpg")
    if not path.exists():
        build = gen.multipart_body

        def seeded(fields, boundary, reference=None):
            return build(dict(fields, seed=pair["seed"]), boundary, reference)

        for pause in (gen.CF_PAUSE, PREVIOUS / ".pause", ROOT / ".pause"):
            with patch.object(gen, "CF_PAUSE", pause):
                reason = gen.cloudflare_pause()
                if reason:
                    raise SystemExit(reason)
        print("Reusing A, B and C. Generating D...", flush=True)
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
        fourth = im.convert("RGB")
    frames = [("A   Original", first), ("B   Fine ink + gouache", second),
              ("C   Full color + fine detail", third), ("D   Fine ink + rich color", fourth)]
    sheet(frames, 2, "compare_abcd.jpg")
    sheet([frames[1], frames[3]], 1, "compare_bd.jpg")


def sheet(frames, columns, name):
    w = max(f.width for _, f in frames)
    h = max(f.height for _, f in frames) + 60
    out = Image.new("RGB", (columns*w, h*(len(frames)//columns)), "#12171d")
    draw = ImageDraw.Draw(out)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 32)
    except OSError:
        font = ImageFont.load_default()
    for index, (title, frame) in enumerate(frames):
        x, y = index % columns * w, index // columns * h
        draw.text((x+20, y+10), f"{title}    |    496 px    |    {frame.width} x {frame.height}", font=font, fill="white")
        out.paste(frame, (x, y+60))
    out.save(ROOT / name, quality=96, subsampling=0)
    print("Ready:", ROOT / name)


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
