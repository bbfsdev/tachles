#!/bin/sh
# End-to-end run: a clean, separate copy of tachles v2 (its own project name, volumes and networks) with Telegram faked,
# then the scenarios, then everything removed (KEEP=1 keeps it to look around).
#   e2e/run.sh                         sources of catalog entries are fetched from GitHub, as in a real install
#   SRC_galshan=~/src/galshan e2e/run.sh   ... or taken from a local clone (the pinned commit must be in it)
set -eu
cd "$(dirname "$0")/.."
export PROJECT="${PROJECT:-tachles-e2e-$(date +%s)}" V2_SECRETS="$PWD/e2e/test.env"
dc() { docker compose -f compose.yaml -f e2e/compose.e2e.yaml -p "$PROJECT" "$@"; }
clean() {
  [ -n "${KEEP:-}" ] && { echo "kept: $PROJECT"; return; }
  for p in $(docker ps -a --format '{{.Label "com.docker.compose.project"}}' | sort -u | grep "^$PROJECT-"); do
    docker compose -p "$p" down -v --remove-orphans >/dev/null 2>&1 || true
  done
  dc down -v --remove-orphans >/dev/null 2>&1 || true
  docker volume ls -q | grep "^$PROJECT[_-]" | xargs -r docker volume rm >/dev/null 2>&1 || true
  docker images --format '{{.Repository}}' | grep "^$PROJECT-" | xargs -r docker rmi >/dev/null 2>&1 || true
}
trap clean EXIT
trap 'exit 130' INT TERM  # Ctrl-C cleans up too
[ -s e2e/.tls/cert.pem ] || { mkdir -p e2e/.tls && openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj /CN=fakeclaude \
  -addext subjectAltName=DNS:fakeclaude -keyout e2e/.tls/key.pem -out e2e/.tls/cert.pem 2>/dev/null && chmod 644 e2e/.tls/key.pem; }  # the fake Claude's test certificate
docker run --rm -i -v "${PROJECT}_bot-data:/d" alpine:3 sh -c 'cat > /d/.e2e-ca.pem && chown -R 1000:1000 /d' < e2e/.tls/cert.pem  # the bot trusts it
# The bot under an organization's settings, which replace the image's own: auto mode off (AUTO=1: the image's, auto mode on;
# POLICY=<json>: other settings, e.g. '{"model": "claude-haiku-4-5"}', a model without auto mode)
put() { docker run --rm -i -v "${PROJECT}_bot-policy:/d" alpine:3 sh -c "cat > /d/$1"; }
put CLAUDE.md < bot/CLAUDE.md
off='{"disableAutoMode": "disable", "permissions": {"disableBypassPermissionsMode": "disable"}}'
if [ -n "${AUTO:-}" ]; then cat bot/claude-settings.json; else echo "${POLICY:-$off}"; fi | put managed-settings.json
docker volume create "${PROJECT}_src" >/dev/null
for d in catalog/*/; do  # local sources: SRC_<entry>=<clone>
  n=$(basename "$d"); eval "src=\${SRC_$n:-}"; [ -n "$src" ] || continue
  sha=$(grep -o '@[0-9a-f]\{40\}' "$d/entry.json" | tr -d @)
  git -C "$src" archive --format=tar "$sha" | docker run --rm -i -v "${PROJECT}_src:/src" alpine:3 sh -c "mkdir -p /src/$n/$sha && tar -x -C /src/$n/$sha"
  echo "seeded $n@$sha"
done
out=$(dc up -d --build --quiet-pull 2>&1) || { echo "$out"; exit 1; }
echo "$out" | grep -v "^ *\(Container\|Network\|Volume\)" || true
TG="http://$(dc port faketg 8081)"
for i in $(seq 30); do  # the fake Telegram listens
  curl -sf "$TG/ctl/sent?since=0" >/dev/null && break
  [ "$i" = 30 ] && { echo "the fake Telegram didn't start"; exit 1; }; sleep 1
done
TG="$TG" AI="http://$(dc port aiside 8000)" python3 -I e2e/scenarios.py
