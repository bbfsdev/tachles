"""When the owner works, for the hours page (pages.py). A point in time: the owner wrote or tapped, or the answer to it ended (they read it
then). Points less than IDLE minutes apart, in any session, are one stretch; its minutes go to the later point's task. Only when and
which task is kept, never the words. The points of another assistant (e.g. the one before this) come in by hand or a timer there:
  docker exec -i <keeper> python3 /app/hours.py < points.json   {"points": [[seconds, task, area], ...], "meetings": [[start, end, title], ...]}
each time all of them since some day: what was there from its first point on is replaced."""
import json
import os
import re
import sqlite3
import sys
import time
from collections import defaultdict
from datetime import date, timedelta

IDLE, ANSWER = 10, 15  # minutes: a longer pause isn't work; an answer that took longer isn't waited for
MARK = re.fullmatch(r"(\d\d):(\d\d)-(\d\d):(\d\d) (.{1,30})", os.environ.get("HOURS_MARK", ""))  # e.g. "12:00-13:00 lunch": hours of each day shown apart
SCHEMA = """
CREATE TABLE IF NOT EXISTS points (time REAL, task TEXT, area TEXT, kind TEXT, mins REAL);  -- kind: spoke, answer; from outside: other, meeting (time: its end)
CREATE INDEX IF NOT EXISTS points_time ON points (time);
"""


def take(db, d):
    """The points from outside -> how many."""
    rows = [(float(t), str(task)[:100], str(area)[:30], "other", None) for t, task, area in d["points"]]
    rows += [(float(e), str(title)[:100], "Meetings", "meeting", (e - s) / 60) for s, e, title in d.get("meetings", []) if 0 < e - s < 86400]
    if rows:
        with db:
            db.execute("DELETE FROM points WHERE kind IN ('other', 'meeting') AND time >= ?", (min(r[0] for r in rows),))
            db.executemany("INSERT INTO points VALUES (?, ?, ?, ?, ?)", rows)
    return len(rows)


def weeks(points):
    """-> {a week's Sunday: [[day, hour, task, area, minutes, of them in MARK], ...]}"""
    out, met, was = defaultdict(lambda: [0, 0]), set(), None  # met: the minutes in meetings
    def add(at, p, mins):
        t = time.localtime(at)
        o = out[time.strftime("%Y-%m-%d", t), t.tm_hour, p["task"], p["area"] or p["task"].split("/")[0]]
        o[0] += mins
        if MARK and int(MARK[1]) * 60 + int(MARK[2]) <= t.tm_hour * 60 + t.tm_min < int(MARK[3]) * 60 + int(MARK[4]):
            o[1] += mins
    for p in points:
        if p["kind"] == "meeting":
            for m in range(int(p["time"] / 60 - p["mins"]), int(p["time"] / 60)):
                if m not in met:  # two at once: one time
                    met.add(m)
                    add(m * 60, p, 1)
    for p in points:
        if p["kind"] != "meeting":
            if was and 0 < (mins := (p["time"] - was) / 60) <= IDLE and int(p["time"] / 60) not in met:
                add(p["time"], p, mins)
            was = p["time"]
    by = defaultdict(list)
    for (day, *k), (mins, marked) in sorted(out.items()):
        d = date.fromisoformat(day)
        by[str(d - timedelta((d.weekday() + 1) % 7))].append([day, *k, round(mins, 1), round(marked, 1)])
    return by


if __name__ == "__main__":
    print(take(sqlite3.connect(os.environ.get("MAILBOX", "/home/keeper/mailbox.db"), timeout=30), json.load(sys.stdin)))
