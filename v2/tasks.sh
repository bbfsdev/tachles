#!/bin/sh
# v2's tasks as JSON, for the tasks page: v2/tasks.sh | V2_BOT=<the assistant bot's name> python3 -I tools/tasks-page.py v2
exec docker exec "${KEEPER_CONTAINER:-tachles-v2-keeper-1}" python -c '
import json, sqlite3
db = sqlite3.connect("file:/home/keeper/mailbox.db?mode=ro", uri=True); db.row_factory = sqlite3.Row
rows = lambda q, *a: [dict(r) for r in db.execute(q, a)]
print(json.dumps([{**a, "updates": rows("SELECT time, who, text FROM updates WHERE address = ? ORDER BY id DESC LIMIT 3", a["address"])[::-1]} for a in rows(
    """SELECT address, title, pri, status, size, blocked_by, done_when, since, asker, source, closed, ended FROM addresses WHERE type = "task"
       ORDER BY closed DESC, ifnull(pri, "P2"), ifnull("order", 999) + 0, since, address""")]))'
