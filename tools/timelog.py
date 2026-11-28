#!/usr/bin/env python3
"""Owner's working time from Claude Code session logs (no AI). Activity points = the owner's own prompts and the end
of Claude's reply to each (he reads it then), across ALL sessions of this account. Points closer than GAP minutes,
in any session, are one working stretch; the stretch's minutes go to the session of the later point.
Writes state/timelog.json and state/time.html (dashboard). Usage: timelog.py [--since YYYY-MM-DD]"""
import glob, json, os, re, sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone

AC = os.path.expanduser("~/auto-claude"); TZ = timezone(timedelta(hours=2))   # local time
SINCE = sys.argv[sys.argv.index("--since") + 1] if "--since" in sys.argv else "2026-11-01"
GAP = 10   # idle cutoff, minutes (owner, Nov 21: 10)
SKIP = re.compile(r"^(<task-notification|<local-command|<system-reminder|This session is being continued|\[mailbox\]"
                  r"|\[Cross-session|\[Your previous respons|Stop hook feedback)")

def env(k):
    m = re.search(rf'^{k}="([^"]*)"', open(os.path.expanduser("~/.config/auto-claude/owner.env")).read(), re.M)
    return m.group(1) if m else ""
AREAS = [(a, re.compile(r)) for a, r in (x.split("=", 1) for x in env("TASKS_AREAS").split(";") if "=" in x)]
LESSON = [int(t[:2]) * 60 + int(t[3:]) for t in (env("LESSON") or "00:00-00:00").split("-")]   # daily lesson window (local), minutes
DIRS = {"go-billing": "Billing", "go-archive": "Archive", "go-video": "Video", "go-captions": "Captions"}

task_of = {}   # session id -> task id, from tasks/<id>/session and renamed session.* files
for f in glob.glob(f"{AC}/tasks/*/*/session*"):
    for s in open(f).read().split(): task_of[s] = os.path.relpath(os.path.dirname(f), f"{AC}/tasks")

def text(c):
    if isinstance(c, str): return c
    if any(b.get("type") == "tool_result" for b in c): return None
    return "".join(b.get("text", "") for b in c if b.get("type") == "text")

def label(sid, proj, first):
    t = task_of.get(sid) or (re.search(r"tasks/([\w.-]+/[\w.-]+)", first or "") or [None, None])[1]
    if m := re.match(r"You are the (\w+) project session", first or ""): return f"{m[1]} (dispatcher)", m[1]
    if t: return t, next((a for a, r in AREAS if r.search(t)), "Other")
    if proj == "-home-owner": return "Home (home)", "Home"
    if proj == "-home-owner-auto-claude": return "auto-claude (other)", "Home"
    d = proj.replace("-home-owner-", "")
    return d, next((a for k, a in DIRS.items() if d.startswith(k)), "Other")

pts = []   # (time, session label, area, prompt or "")
since = datetime.fromisoformat(SINCE).replace(tzinfo=TZ)
for f in glob.glob(os.path.expanduser("~/.claude/projects/*/*.jsonl")):
    if os.path.getmtime(f) < since.timestamp(): continue
    sid, proj, first, last_reply, lab, prompt_ts = os.path.basename(f)[:-6], os.path.basename(os.path.dirname(f)), None, None, None, None
    for l in open(f, errors="ignore"):
        try: m = json.loads(l)
        except ValueError: continue
        if m.get("isSidechain") or "timestamp" not in m: continue
        ts = datetime.fromisoformat(m["timestamp"].replace("Z", "+00:00"))
        if m.get("type") == "assistant":   # end of Claude's reply to the owner's prompt (capped: not later peer work)
            if prompt_ts and ts - prompt_ts <= timedelta(minutes=15): last_reply = ts
            continue
        if m.get("type") != "user" or m.get("isMeta") or m.get("isCompactSummary") or m.get("entrypoint") == "sdk-cli": continue
        if (m.get("origin") or {}).get("kind", "human") != "human": continue
        t = text(m.get("message", {}).get("content"))
        if t is None or SKIP.match(t.strip()): continue
        first = first or t.strip()
        lab = lab or label(sid, proj, first)
        if last_reply and pts and pts[-1][1] == lab[0]: pts.append((last_reply, *lab, ""))
        if ts >= since: pts.append((ts, *lab, re.sub(r"(https?://\S+?)\?\S*", r"\1?…", t.strip())[:120]))   # no query strings (codes, tokens)
        last_reply, prompt_ts = None, ts
    if last_reply and lab: pts.append((last_reply, *lab, ""))
pts = sorted(p for p in pts if p[0] >= since)

def agg(gap):
    day, week, area, task, hour, ld, lw = (defaultdict(float) for _ in range(7)); notes = defaultdict(list)
    for (a, *_), (b, lab, ar, note) in zip(pts, pts[1:]):
        mins = (b - a).total_seconds() / 60
        if mins > gap or mins <= 0: continue
        lt = b.astimezone(TZ); d = lt.strftime("%Y-%m-%d"); w = (lt - timedelta(days=(lt.weekday() + 1) % 7)).strftime("%Y-%m-%d")
        day[d, ar] += mins; week[w, ar] += mins; area[ar] += mins; task[lab, ar, d] += mins; hour[lt.weekday(), lt.hour] += mins
        if LESSON[0] <= lt.hour * 60 + lt.minute < LESSON[1]: ld[d, ar] += mins; lw[w, ar] += mins   # in the lesson
        if note: notes[lab] = (notes[lab] + [f"{lt:%b %d %H:%M} {note}"])[-8:]
    r = lambda x: round(x / 60, 2)
    return {"day": [[d, a, r(v), r(ld[d, a])] for (d, a), v in sorted(day.items())], "week": [[w, a, r(v), r(lw[w, a])] for (w, a), v in sorted(week.items())],
            "task": [[t, a, d, r(v)] for (t, a, d), v in task.items()], "hour": [[wd, h, r(v)] for (wd, h), v in hour.items()],
            "notes": notes, "total": r(sum(area.values()))}

data = {"since": SINCE, "gap": GAP, "updated": datetime.now(TZ).strftime("%b %d, %H:%M"), **agg(GAP)}
json.dump(data, open(f"{AC}/state/timelog.json", "w"))
tpl = open(f"{AC}/tools/time-page.html").read()
open(f"{AC}/state/time.html", "w").write(tpl.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/")))
print(f"{data['total']}h")
