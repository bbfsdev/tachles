#!/bin/sh
# tachles v2 install, one line on Linux or in Ubuntu under WSL (simple-design §2.4):
#   curl -fsSL https://raw.githubusercontent.com/bbfsdev/tachles/v2/v2/install.sh | sh
# Needs one Telegram bot, the keeper (@BotFather -> /newbot). Everything after pairing happens in Telegram.
set -eu
DIR=${TACHLES_DIR:-$HOME/tachles-v2}
command -v docker >/dev/null || { curl -fsSL https://get.docker.com | sudo sh; sudo usermod -aG docker "$USER"; }
D=; docker info >/dev/null 2>&1 || D=sudo   # until the user's next login puts them in the docker group
[ -d "$DIR/v2" ] || { mkdir -p "$DIR"; curl -fsSL https://github.com/bbfsdev/tachles/archive/refs/heads/v2.tar.gz | tar xz -C "$DIR" --strip-components 1; }
cd "$DIR/v2"
if [ ! -s secrets.env ]; then
  trap 'stty echo </dev/tty' EXIT
  printf 'Keeper bot token (from @BotFather): ' >/dev/tty
  stty -echo </dev/tty; read -r t </dev/tty; stty echo </dev/tty; echo >/dev/tty
  # check it with Telegram; the token reaches curl on stdin, not in argv (ps shows argv)
  printf 'url = "https://api.telegram.org/bot%s/getMe"\n' "$t" | curl -fs -K - >/dev/null || { echo "That token doesn't work; run again."; exit 1; }
  (umask 077; echo "TG_KEEPER_TOKEN=$t" > secrets.env)
fi
$D docker compose up -d --build --remove-orphans --force-recreate   # a fresh keeper prints a fresh pairing link
for _ in $(seq 30); do  # the keeper prints the pairing link (only when unpaired) before "keeper up"
  $D docker compose logs keeper 2>/dev/null | grep -q 'keeper up' && break
  sleep 2
done
link=$($D docker compose logs keeper 2>/dev/null | grep -o 'https://t.me/[^ ]*' | tail -1)
if [ -n "${link:-}" ]; then
  echo "Open on your phone to pair (once, 10 minutes): $link"
  command -v qrencode >/dev/null && qrencode -t ansiutf8 "$link"
elif $D docker compose logs keeper 2>/dev/null | grep -q 'keeper up'; then
  echo "Started. Already paired: open the keeper bot in Telegram."
else
  echo "The keeper didn't start; see: docker compose logs keeper"
fi
grep -qi microsoft /proc/version && echo "Windows: keep this PC on and awake; the startup task that runs it with nobody logged in is still to be verified (§2.1)."
exit 0
