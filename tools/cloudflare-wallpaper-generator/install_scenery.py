"""Install the two tested generators from one revision, preserving file modes."""
import hashlib
import os
from pathlib import Path
import shutil
import tempfile
from urllib.request import urlopen

BASE = ("https://raw.githubusercontent.com/aleg1988/projectivy-weather-wallpaper/"
        "13a3e419e4f1d3b81cc53b7457b59fd896258e61/tools/cloudflare-wallpaper-generator/")
FILES = {
    'weather_prompt_generator.py': (
        '5f45f40c4b4d3a3f1f651b929d33b92cec561c3bbac429a88d27a312575679cc',
        'c570b8b7864505b38a0b5a2ffe925ded614aef25e8570d0e6db862eeeb4f22f4',
        '16a85122935dbb8e10f942dcbd473c5fa5a3a16905623f58939d27527c1d9250',
        '44955f19f313f36b5fbf4b64b12cf4a6e5cb789b37fdd795934923057adc7d1d'),
    'iphone_weather_prompt_generator.py': (
        'dc1f0a7c3ed197a6bd4cb48774e4d748fc9e77729a5e67a011ced804dec1dbcd',
        '98bee22051667fd94b55c6d630530767e0969a790f46716f05409309ff160e85'),
}


def install(home):
    pending = []
    with tempfile.TemporaryDirectory(dir=home) as stage:
        for name, versions in FILES.items():
            new = versions[-1]
            target = home / name
            version = hashlib.sha256(target.read_bytes()).hexdigest()
            if target.is_symlink() or version not in versions:
                raise RuntimeError(f"Unexpected version of {name}: {version}. No changes.")
            if version == new:
                print("Already installed:", name)
                continue
            with urlopen(BASE + name, timeout=45) as response:
                data = response.read()
            if hashlib.sha256(data).hexdigest() != new:
                raise RuntimeError(f"Download mismatch: {name}. No changes.")
            compile(data, name, 'exec')
            staged = Path(stage) / name
            staged.write_bytes(data)
            shutil.copymode(target, staged)
            pending.append(name)
        if not pending:
            return
        backup = Path(tempfile.mkdtemp(prefix='wallpaper-backup-', dir=home))
        print("Backup:", backup)
        for name in FILES:
            shutil.copy2(home / name, backup / name)
        installed = []
        try:
            for name in pending:
                os.replace(Path(stage) / name, home / name)
                installed.append(name)
                print("Installed:", name)
        except BaseException:
            for name in reversed(installed):
                shutil.copy2(backup / name, Path(stage) / name)
                os.replace(Path(stage) / name, home / name)
            raise


if __name__ == '__main__':
    install(Path.home())
