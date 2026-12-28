#!/bin/sh
# A copy of what the bot can't get back by itself: its volumes (keys, sign-ins, conversation, WhatsApp) and secrets.env.
# Each container is paused while its volume is copied (seconds), so databases are copied whole; not the files from the chats. Restore: README.md.
set -eu
umask 077   # it holds keys
P=${PROJECT:-tachles-v2} DIR=${BACKUPS:-$HOME/tachles-v2-backups}
secrets=$(realpath "${V2_SECRETS:-$(dirname "$0")/secrets.env}")
vols=$(docker volume ls -q | grep "^${P}_" | grep -Ev '_(src|ram)$') || { echo "no ${P}_ volumes" >&2; exit 1; }   # src: downloaded again when needed; ram: the key to all this
docker image inspect alpine:3 >/dev/null 2>&1 || docker pull -q alpine:3 >/dev/null   # not while a container is paused
mkdir -p "$DIR"; cd "$DIR"
exec 9>.lock; flock -n 9 || { echo "another backup is running" >&2; exit 1; }
rm -rf 20??-??-??-??????.part   # left by a run that failed
new=$(date +%Y-%m-%d-%H%M%S) paused=
resume() { [ -z "$paused" ] || docker unpause $paused >/dev/null; paused=; }
trap resume EXIT; trap 'exit 130' HUP INT TERM
mkdir "$new.part"
cp "$secrets" "$new.part/secrets.env"
for v in $vols; do
  paused=$(docker ps -q --filter "volume=$v" --filter status=running)
  [ -z "$paused" ] || docker pause $paused >/dev/null
  docker run --rm --network none -v "$v:/d:ro" alpine:3 tar cz -C /d --exclude ./mailbox.db.files . > "$new.part/$v.tgz"
  resume
done
mv "$new.part" "$new"   # only a complete copy gets its name
ls -d 20??-??-??-?????? | head -n -7 | xargs -r rm -rf
echo "$DIR/$new"
