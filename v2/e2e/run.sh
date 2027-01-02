#!/bin/sh
# End-to-end run: a clean, separate copy of tachles v2 (its own project name, volumes and networks) with Telegram faked,
# then the scenarios, then everything removed (KEEP=1 keeps it to look around).
#   e2e/run.sh                         sources of catalog entries are fetched from GitHub, as in a real install
#   SRC_galshan=~/src/galshan e2e/run.sh   ... or taken from a local clone (the pinned commit must be in it)
#   LANE=tasks ONLY=topic e2e/run.sh   one lane, and only the steps that match; without LANE all lanes run side by side
set -eu
cd "$(dirname "$0")/.."
export PROJECT="${PROJECT:-tachles-e2e-$(date +%s)}" V2_SECRETS="$PWD/e2e/test.env" AUTO="${AUTO-1}"
export BRIDGE="$(docker network inspect bridge --format "{{(index .IPAM.Config 0).Gateway}}")"  # this machine, on a network only containers see
for k in catalog/*/kept.py; do cmp catalog/dev/kept.py "$k"; done  # one file, copied: each service is built from its own folder
[ -s e2e/.tls/cert.pem ] || { mkdir -p e2e/.tls && openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj /CN=fakeclaude \
  -addext subjectAltName=DNS:fakeclaude -keyout e2e/.tls/key.pem -out e2e/.tls/cert.pem 2>/dev/null && chmod 644 e2e/.tls/key.pem; }  # the fake Claude's test certificate
if [ -z "${LANE:-}" ]; then
  lanes="web bot tasks slow events slack github google grafana zoom dev files-dev prod"  # no name the start of another: each cleans up all that starts with its own
  logs=$(mktemp -d) pids="" bad=0
  trap 'kill $pids 2>/dev/null; wait; exit 130' INT TERM
  for l in $lanes; do LANE=$l PROJECT="$PROJECT-$l" e2e/run.sh > "$logs/$l" 2>&1 & pids="$pids $!"; done
  for p in $pids; do wait "$p" || bad=1; done
  for l in $lanes; do echo "== $l"; cat "$logs/$l"; done
  rm -r "$logs"; [ $bad = 0 ] && echo "all lanes passed" || echo "FAILED: see above"
  exit $bad
fi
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
trap 'kill ${!:-} 2>/dev/null; exit 130' INT TERM  # Ctrl-C cleans up too
docker run --rm -i -v "${PROJECT}_bot-data:/d" alpine:3 sh -c 'cat > /d/.e2e-ca.pem && chown -R 1000:1000 /d' < e2e/.tls/cert.pem  # the bot trusts it
# The bot under its image's own settings: auto mode on (AUTO= : an organization's, which switch it off, or POLICY=<json>)
put() { docker run --rm -i -v "${PROJECT}_bot-policy:/d" alpine:3 sh -c "cat > /d/$1"; }
put CLAUDE.md < bot/CLAUDE.md
docker run --rm -v "${PROJECT}_bot-policy:/d" alpine:3 mkdir -p /d/.claude/skills   # the recipes are mounted there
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
TG="$TG" AI="http://$(dc port aiside 8000)" python3 -uI e2e/scenarios.py &
wait $!
