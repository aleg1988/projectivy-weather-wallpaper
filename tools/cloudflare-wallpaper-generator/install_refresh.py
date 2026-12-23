"""Deploy both pinned monitors as ubuntu. Preserve local TV retention."""
import hashlib
import os
import re
import shutil
import tempfile
from pathlib import Path
from urllib.request import urlopen

BASE = "https://raw.githubusercontent.com/aleg1988/projectivy-weather-wallpaper/f45d1c1ae06f17610a1ccefd7bbd869e5146885c/"
FILES = [
    ("tools/cloudflare-wallpaper-generator/weather_monitor.py",
     "1d22bf2065316c6a0472e02e7087801997e63bc846147118dea183199bd01777",
     "0f162791457d8716d00353b3d39479d2fe3f3db8df3de49f1988aa5210f4870c"),
    ("iphone/iphone_weather_monitor.py",
     "bc49571dc42196f19fb127126754d4bcdab8d3cc46dca755cb16744db03f4840",
     "aa61fd33c0084e8a022d9d9acbd8467f74a8f8e31ab332558491a459b1855ff2"),
]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def install(home):
    if b"def holiday_description(" not in (home / "weather_prompt_generator.py").read_bytes():
        raise RuntimeError("Missing holiday_description")
    pending = []
    with tempfile.TemporaryDirectory(dir=home) as stage:
        for path, old, new in FILES:
            target = home / Path(path).name
            current = target.read_bytes()
            normalized = current
            keep = None
            if target.name == "weather_monitor.py":
                keep = re.search(rb"(?m)^RETAIN_IMAGES = [1-9][0-9]*$", current)
                if keep:
                    normalized = current.replace(keep[0], b"RETAIN_IMAGES = 10", 1)
                    print(keep[0].decode())
            version = digest(normalized)
            if version == new:
                print(target.name, "already installed")
                continue
            if version != old or target.is_symlink():
                raise RuntimeError(f"Local version differs: {target.name} {digest(current)}. No changes.")
            with urlopen(BASE + path, timeout=30) as response:
                data = response.read()
            if digest(data) != new:
                raise RuntimeError("Download mismatch: " + path)
            if keep:
                data = data.replace(b"RETAIN_IMAGES = 10", keep[0], 1)
            compile(data, target.name, "exec")
            staged = Path(stage) / target.name
            staged.write_bytes(data)
            shutil.copymode(target, staged)
            pending.append((staged, target))
        if pending:
            backup = Path(tempfile.mkdtemp(prefix="wallpaper-backup-", dir=home))
            print("Backup:", backup)
            for _, target in pending:
                shutil.copy2(target, backup / target.name)
            for staged, target in pending:
                os.replace(staged, target)
                print("Installed:", target.name)


if __name__ == "__main__":
    install(Path.home())
