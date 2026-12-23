#!/usr/bin/env bash
set -euo pipefail

ENABLED="/etc/nginx/sites-enabled"
BACKUP_DIR="/etc/nginx/backups/weather-wallpapers"
MOVED=()

shopt -s nullglob
FILES=( "$ENABLED"/weather-wallpapers.backup-* )

if [ ${#FILES[@]} -eq 0 ]; then
  echo "No weather-wallpapers backup entries found in sites-enabled."
  nginx -t
  exit 0
fi

mkdir -p "$BACKUP_DIR"

rollback() {
  echo "Nginx validation failed; restoring moved entries." >&2
  for ((i=${#MOVED[@]}-1; i>=0; i--)); do
    mv -- "${MOVED[i]}" "$ENABLED/"
  done
}
trap rollback ERR

for file in "${FILES[@]}"; do
  mv -- "$file" "$BACKUP_DIR/"
  MOVED+=( "$BACKUP_DIR/${file##*/}" )
done

nginx -t
systemctl reload nginx
trap - ERR

echo "SUCCESS: moved ${#MOVED[@]} backup entries out of sites-enabled."
echo "Backup entries preserved in: $BACKUP_DIR"
echo "Nginx reloaded successfully."
