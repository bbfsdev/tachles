#!/bin/sh
# The tasks page (private, on claude.ai) follows v2's tasks: when they changed, the Publisher session is asked to update it.
# Run by a timer. Settings, ~/.config/tachles/v2-page.env: TASKS_PAGE_URL, TASKS_PAGE_TITLE, V2_BOT, TZ_NAME, PUBLISH_SESSION,
# PUBLISH_DIR (in the Publisher's own folder: it may publish only from there)
set -eu
cd "$(dirname "$0")/.."
set -a; . "${V2_PAGE_ENV:-$HOME/.config/tachles/v2-page.env}"; set +a
mkdir -p state
tasks=$(v2/tasks.sh)  # fails when the keeper is down: the page stays as it is
[ "$(printf %s "$tasks" | python3 -I tools/tasks-page.py v2)" = changed ] || exit 0
cp state/tasks-v2.html "$PUBLISH_DIR/"
claude -p "Use SendMessage to '$PUBLISH_SESSION': 'tachles page: republish $PUBLISH_DIR/tasks-v2.html to $TASKS_PAGE_URL'. Do nothing else." \
  --model haiku --allowedTools SendMessage,ListAgents,ToolSearch >/dev/null || { rm -f state/tasks-v2.html.sha; exit 1; }  # failed: again next time
