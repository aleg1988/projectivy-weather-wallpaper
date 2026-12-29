"""Install the daily generators and monitors from one revision, preserving file modes."""
import hashlib
import os
from pathlib import Path
import shutil
import tempfile
from urllib.request import urlopen

BASE = "https://raw.githubusercontent.com/aleg1988/projectivy-weather-wallpaper/9c9f187e88bd1d71293b187e39175a06cb4cf8d1/"
FILES = {'weather_prompt_generator.py': ('5f45f40c4b4d3a3f1f651b929d33b92cec561c3bbac429a88d27a312575679cc',
                                 'c570b8b7864505b38a0b5a2ffe925ded614aef25e8570d0e6db862eeeb4f22f4',
                                 '16a85122935dbb8e10f942dcbd473c5fa5a3a16905623f58939d27527c1d9250',
                                 '44955f19f313f36b5fbf4b64b12cf4a6e5cb789b37fdd795934923057adc7d1d',
                                 'c788dd914a8c87a8d71d8e642aa7aee7e51e40d6b180d35ffead3abf137d700b',
                                 'cc01467a7f483ac2423bbb970aa9653ef4fa053c5df3e2334d5d6c1284534fc0',
                                 '718e151115bfe8c228d2eab1c2b7136769cd6ebd35181dd3ca3f007cf9f59a86',
                                  'a1460a7aa6675d7e424d9e22160d1e5e5475ef149b60d07d3fac296ae0b8beac',
                                  'aef1584a9bce693b0eb4c339215d00d264d39d188276f38c56c2799f24ccc3ed',
                                  '92eaaf8455f5d33f93d45e1ea3def894e5c9234dbbd3e07b3cf6eb089f8c5718',
                                  '21a039d765ec1881f2e42d442b456ad994ef99cd647371edaa6ec54f7d61f873',
                                  '59df19e611439a3a30105d401e649eeae633a46a136f5ed70d5f3e1249c40114',
                                  'afd4a1ed0eeac9b628b84bed7c26a508385006bf59946cf4632464790d0797fa',
                                  '2f0e37d725d274435ca1c2a2e63c7e6af866fdd3ecc71425288edf1999216f37',
                                  '2539126f06b976b01451e27e47392d3e44bb0b2de9b885ae53f6b530fa98fb0f',
                                  'b763bdd77b767a6064e428c70a19049bd600abb2700767b9df9ac663475f0e29',
                                  '7a24b74b3cb7e7b2c0b12e50cb4d46b759313d590e2369beb6aa0c8ffe1c4fca',
                                  'c5190ea503157999dd5e3484341966a2e580c5f4ef877489250b2547a99496bf',
                                  'e8117950313fa2d69c03091b740edae068d3cfc34ebc58a1e22bdf33181e0f3a',
                                  '0ad7a620bd8b64d7c55ad5f2a881c99f852b85c85eb7248ea35a6cf7a2e7fd43',
                                  '8e9f75590b415dedf76447193f66b1abad815d3c2b4d5143a72ed6ac9772480c'),
 'iphone_weather_prompt_generator.py': ('dc1f0a7c3ed197a6bd4cb48774e4d748fc9e77729a5e67a011ced804dec1dbcd',
                                        '98bee22051667fd94b55c6d630530767e0969a790f46716f05409309ff160e85',
                                        '1d5e5bbc493c48fda13c04f41a1590b29eb083c7628c7d90ba58b9493e518e35',
                                        '51969314271838cfc467f71093d9079972cacd6c3e481c9554a56308094c0edd',
                               '18d5a75599efd5713d9ffa70da2e5ff516b17620159b712facd67092ff669eba',
                                  '4d4c067496f7a910a0c31492ef94b78dd8814e6e101680372475fab297d82b30',
                                  'f4aef924e4ba3e28c0e586053a81e1d0996e37e6fac1eb19624f975dd54c34c7',
                                  'e58abd2a9cc6e95409f7b4cd0361d971fa847e4049a6ac6c453b8ef9f84c1213',
                                  'cce18e1a5ef212afcf2df3e208f33ec1b20a2b449032846d5c5193a2699d2047'),
 'weather_monitor.py': ('0f162791457d8716d00353b3d39479d2fe3f3db8df3de49f1988aa5210f4870c',
                        'c4c04a5f3ed188e801a47bde736e73c24d701970989f454d400685422140c5a9',
                         'df9fe522a99bbcb60a626c4d39d41b84d96174426abb5a57c6b442bbb3159f6a'),
 'iphone_weather_monitor.py': ('aa61fd33c0084e8a022d9d9acbd8467f74a8f8e31ab332558491a459b1855ff2',
                               'b3098641e20b980cd92dc3d5e64f131a0fb24df1c28cd85959b476590762b4ee',
                               'c8af4a80c7855613111ea703a119f6358389da17b96f8c7425c25c57c27d5d0d',
                               '02d41febf5526b96b08bd8615f417d8fabe522e2d3eaa1f573ea849b29487c62')}

def install(home):
    from PIL import features
    if not features.check("jpg"):
        raise RuntimeError("Install python3-pil with JPEG support first")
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
            folder = 'iphone/' if name == 'iphone_weather_monitor.py' else 'tools/cloudflare-wallpaper-generator/'
            with urlopen(BASE + folder + name, timeout=45) as response:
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
