"""One-time 12 hour Projectivy wallpaper override on Ubuntu with nginx."""
import grp
import ipaddress
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from zoneinfo import ZoneInfo

SITE = Path('/etc/nginx/sites-enabled/weather-wallpapers').resolve()
RUN = Path('/run/projectivy-card')
CARD = RUN / 'card.jpg'
NORMAL = '/home/ubuntu/weather-wallpapers/latest.jpg'
TAG = '# projectivy-card'
ANCHOR = r'    location ~ ^/wallpapers/(latest\.jpg|weather-[0-9]+-[0-9]+\.jpg)$ {'

def check(*args):
    subprocess.run(args, check=True)

def replace(data):
    with tempfile.NamedTemporaryFile(dir='/etc/nginx', delete=False) as f:
        f.write(data.encode())
        shutil.copystat(SITE, f.name)
        os.replace(f.name, SITE)

def reload_site(data):
    old = SITE.read_text()
    replace(data)
    try:
        check('nginx', '-t')
        check('systemctl', 'reload', 'nginx')
    except BaseException:
        replace(old)
        check('systemctl', 'reload', 'nginx')
        raise

def strip(data):
    return re.sub(r'(?ms)^# projectivy-card begin\n.*?^# projectivy-card end\n', '', data)

def mark(s):
    return TAG + ' begin\n' + s + TAG + ' end\n'

def config(old, ip, end):
    # Match epoch seconds strictly below the deadline, even if cleanup fails.
    digits = str(end)
    terms = [digits[:i] + '[0-' + str(int(c)-1) + ']' + '[0-9]'*(len(digits)-i-1)
             for i,c in enumerate(digits) if c != '0']
    match = ip.replace('.', '[.]') + ':ProjectivyWeatherWallpaper:(' + '|'.join(terms) + ')[.]'
    table = mark('map "$remote_addr:$http_user_agent:$msec" $projectivy_candidate {\n'
                 '    default ' + NORMAL + ';\n    ~^' + match + ' ' + str(CARD) + ';\n}\n')
    loc = mark('''    location = /wallpapers/latest.jpg {
        root /;
        try_files $projectivy_candidate /home/ubuntu/weather-wallpapers/latest.jpg =404;
        default_type image/jpeg;
        if_modified_since off;
        etag off;
        open_file_cache off;
        add_header Cache-Control "private, no-store, no-cache, must-revalidate" always;
    }
''')
    return table + old.replace(ANCHOR, loc + ANCHOR)

def stop():
    CARD.unlink(missing_ok=True)
    old = SITE.read_text()
    if TAG in old:
        reload_site(strip(old))
    for name in ['timer.py','original','deadline']:
        (RUN / name).unlink(missing_ok=True)
    if RUN.exists():
        RUN.rmdir()

def main():
    if os.getuid() != 0:
        sys.exit('Run with sudo')
    if sys.argv[1] == 'stop':
        if len(sys.argv) > 2 and (RUN/'deadline').read_text() != sys.argv[2]:
            return
        stop()
        return
    ip = str(ipaddress.IPv4Address(sys.argv[1]))
    src = Path(sys.argv[2])
    if not src.is_file() or src.is_symlink() or src.stat().st_size > 16000000:
        sys.exit('Invalid JPEG path')
    data = src.read_bytes()
    if not data.startswith(b'\xff\xd8\xff') or not data.endswith(b'\xff\xd9'):
        sys.exit('Invalid JPEG')
    check('nginx','-t')
    old = SITE.read_text()
    if old.count(ANCHOR) != 2 or TAG in old or 'location = /wallpapers/latest.jpg' in old or RUN.exists():
        sys.exit('Check site configuration or previous timer')
    if not Path(NORMAL).is_file():
        sys.exit('Missing weather image')
    end = int(time.time()) + 43200
    new = config(old, ip, end)
    if strip(new) != old:
        sys.exit('Rollback check failed')
    RUN.mkdir(mode=0o750)
    try:
        gid = grp.getgrnam('www-data').gr_gid
        os.chown(RUN, 0, gid)
        os.chmod(RUN, 0o750)
        (RUN/'original').write_text(old)
        (RUN/'original').chmod(0o600)
        script = RUN/'timer.py'
        shutil.copyfile(__file__, script)
        script.chmod(0o700)
        (RUN/'deadline').write_text(str(end))
        CARD.write_bytes(data)
        os.chown(CARD, 0, gid)
        CARD.chmod(0o640)
        check('systemd-run','--unit=projectivy-card-'+str(end),'--on-active=12h',
              '--timer-property=AccuracySec=1s','/usr/bin/python3','-I',str(script),'stop',str(end))
        reload_site(new)
    except BaseException:
        CARD.unlink(missing_ok=True)
        if SITE.read_text() == old:
            shutil.rmtree(RUN)
        raise
    print('TV rule enabled until',datetime.fromtimestamp(end, ZoneInfo('Europe/Kyiv')))
    print('JPEG bytes:',len(data))

if __name__ == '__main__':
    main()
