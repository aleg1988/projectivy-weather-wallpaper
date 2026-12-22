# iPhone Weather Wallpaper (separate generator)

This folder contains an independent portrait wallpaper job. It reuses the
existing `weather_prompt_generator.py` module and Cloudflare credentials but
does not modify the Projectivy/TV monitor, its state, its scene history, or its
output directory.

## Defaults

- Output: `/var/www/html/iphone-wallpapers/latest.jpg`
- Generation size: `888x1920` (portrait; both dimensions are within the
  Cloudflare FLUX.2 Klein 4B limit of 256–1920)
- Weather source: Open-Meteo
- Image model and credentials: same Cloudflare Workers AI setup as the TV job
- Location: reads `~/weather_location.json` without modifying it; falls back
  to Kharkiv if that file is unavailable or invalid
- Separate scene history: `/var/www/html/iphone-wallpapers/scene_history.json`

## Install on the existing VPS

Run these commands on the VPS. They create only files under the separate
iPhone output directory and a separate script under the user's home directory.

```bash
sudo mkdir -p /var/www/html/iphone-wallpapers
sudo chown ubuntu:www-data /var/www/html/iphone-wallpapers
sudo chmod 755 /var/www/html/iphone-wallpapers
curl -fsSL https://raw.githubusercontent.com/aleg1988/projectivy-weather-wallpaper/iphone-weather-wallpaper/iphone/iphone_weather_generator.py -o ~/iphone_weather_generator.py
chmod 755 ~/iphone_weather_generator.py
```

The script imports `~/weather_prompt_generator.py` and reads
`/etc/cloudflare-ai.env`; it does not copy or expose credentials.

## Test without generating

```bash
python3 ~/iphone_weather_generator.py --dry-run
```

## Generate and publish

```bash
python3 ~/iphone_weather_generator.py
```

The Nginx route must be added separately before the public URL is available:
`http://92.5.105.14/iphone/latest.jpg`. Do not change the existing
`/wallpapers/` route.
