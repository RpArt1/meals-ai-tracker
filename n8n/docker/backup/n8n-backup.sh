#!/bin/sh
# Server: /usr/local/sbin/n8n-backup.sh (run as root by n8n-backup.timer)
set -eu
umask 027

DIR=/var/backups/n8n
FILE="$DIR/n8n-$(date +%F).tgz"

cd /opt/n8n
DATA=$(docker volume inspect -f '{{.Mountpoint}}' n8n_data)

# Start n8n again whatever happens below
trap 'docker compose start' EXIT
docker compose stop

tar -czf "$FILE.tmp" -C "$DATA" .
tar -tzf "$FILE.tmp" | grep -x './database.sqlite' >/dev/null
mv "$FILE.tmp" "$FILE"

# Keep 14 days on the server
find "$DIR" -name 'n8n-*.tgz' -mtime +14 -delete
