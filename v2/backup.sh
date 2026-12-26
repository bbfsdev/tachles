#!/bin/sh
# A copy of what the bot can't get back by itself: its volumes (keys, sign-ins, conversation, WhatsApp) and secrets.env.
# Each container is paused while its volume is copied (seconds), so databases are copied whole. Restore: README.md.
set -eu
umask 077   # it holds keys
P=${PROJECT:-tachles-v2} DIR=${BACKUPS:-$HOME/tachles-v2-backups}
new=$DIR/$(date +%Y-%m-%d-%H%M%S) paused=
resume() { [ -z "$paused" ] || docker unpause $paused >/dev/null; paused=; }
trap resume EXIT; trap 'exit 130' INT TERM
mkdir -p "$new.part"
cp "${V2_SECRETS:-$(dirname "$0")/secrets.env}" "$new.part/secrets.env"
for v in $(docker volume ls -q | grep "^$P[_-]" | grep -v '_src$'); do   # src: downloaded again when needed
  paused=$(docker ps -q --filter "volume=$v" --filter status=running)
  [ -z "$paused" ] || docker pause $paused >/dev/null
  docker run --rm --network none -v "$v:/d:ro" alpine:3 tar cz -C /d . > "$new.part/$v.tgz"
  resume
done
mv "$new.part" "$new"   # only a complete copy gets its name
ls -d "$DIR"/20??-??-??-?????? | head -n -7 | xargs -r rm -rf
rm -rf "$DIR"/*.part
echo "$new"
