#!/usr/bin/env bash
# check-generic.sh [file...] (default: all tracked files): run before every push of this repo. Fails on secrets, IPs,
# home paths and the owner's own values from owner.env; anything owner- or org-specific belongs in owner.env.
set -uo pipefail; cd "$(dirname "$0")/.."; [ -f ~/.config/tachles/owner.env ] || { echo "check-generic: no ~/.config/tachles/owner.env" >&2; exit 2; }
vals() { (set +u -a; source "$1"; printf '%s\n' "$OWNER_NAME" "$OWNER_GITHUB" "$OWNER_SLACK" "$SLACK_WORKSPACE" "$GMAIL" "$ORG" "$ORG_GITHUB" \
  $ORG_DOMAINS "$HOME_NAME" "$ASSISTANT" "${PROJECTS//, /$'\n'}" "${OWNER_LANGS//, /$'\n'}"); }   # the owner's values that differ from the example's placeholders
words=$({ vals ~/.config/tachles/owner.env | grep -vxFf <(vals owner.env.example); printf '%s\n' "$HOME" "${HOME//\//-}"; } |
  grep -v '^\s*$' | sed 's/[][\.*^$()+?{}|]/\\&/g' | paste -sd'|')
[ $# -gt 0 ] || set -- $(git ls-files ':!owner.env.example')
pat="$words|\b(10\.[0-9]+|192\.168|172\.(1[6-9]|2[0-9]|3[01]))\.[0-9]+\.[0-9]+\b|(ghp_|gho_|xox[abp]-|AKIA|glsa_|sk-ant-)[A-Za-z0-9_-]{8,}"
out=$(grep -nE "$pat" "$@"); [ $? -le 1 ] || exit 2
out=$(sed -E 's#(github|githubusercontent)\.com/[A-Za-z0-9-]+/tachles\b##g; s#"source": "https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+@[0-9a-f]{40}"##g' <<<"$out" | grep -E "$pat")   # this repo's own address and catalog sources (public repos pinned at a commit) are fine
[ -z "$out" ] && echo "check-generic: OK" || { echo "$out"; echo "check-generic: private values above; move them to owner.env" >&2; exit 1; }
