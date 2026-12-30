#!/usr/bin/env python3
"""Owner's working time from Claude Code session logs (no AI). Activity points = the owner's own prompts and the end
of Claude's reply to each (he reads it then), across ALL sessions of this account. Points closer than GAP minutes,
in any session, are one working stretch; the stretch's minutes go to the session of the later point.
Writes state/timelog.json and state/time.html (dashboard). Usage: timelog.py [--since YYYY-MM-DD]"""
import glob, html, json, os, re, subprocess, sys
from collections import defaultdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

AC = os.path.expanduser("~/tachles")
SINCE = sys.argv[sys.argv.index("--since") + 1] if "--since" in sys.argv else "2026-11-01"
GAP = 10   # idle cutoff, minutes (owner, Nov 21: 10)
SKIP = re.compile(r"^(<task-notification|<local-command|<system-reminder|This session is being continued|\[mailbox\]"
                  r"|\[Cross-session|\[Your previous respons|Stop hook feedback)")

OWNER = open(os.path.expanduser("~/.config/tachles/owner.env")).read()
env = lambda k: (m := re.search(rf'^(?:[^#\n]*;\s*)?{k}="([^"]*)"', OWNER, re.M)) and m[1] or ""
pairs = lambda k: [x.split("=", 1) for x in env(k).split(";") if "=" in x]
AREAS = [(a, re.compile(r)) for a, r in pairs("TASKS_AREAS")]
TZ = ZoneInfo(env("TZ_NAME") or "UTC")
HOME_NAME, HOME = env("HOME_NAME") or "Home", os.path.expanduser("~").replace("/", "-")
LESSON = [int(t[:2]) * 60 + int(t[3:]) for t in (env("LESSON") or "00:00-00:00").split("-")]   # daily blocked window (local), minutes
DIRS = dict(pairs("TIME_DIRS"))
DESC = {HOME_NAME: "Home session: triage, digest, routing, tachles itself", "Meetings": "Technical org meetings (Calendar, state/meetings.tsv)", "Other": "Other repos and sessions", **dict(pairs("AREA_DESC"))}

task_of = {}   # session id -> task id, from tasks/<id>/session and renamed session.* files
for f in glob.glob(f"{AC}/tasks/*/*/session*"):
    for s in open(f).read().split(): task_of[s] = os.path.relpath(os.path.dirname(f), f"{AC}/tasks")

def text(c):
    if isinstance(c, str): return c
    if any(b.get("type") == "tool_result" for b in c): return None
    return "".join(b.get("text", "") for b in c if b.get("type") == "text")

def label(sid, proj, first):
    t = task_of.get(sid) or (re.search(r"tasks/([\w.-]+/[\w.-]+)", first or "") or [None, None])[1]
    if m := re.match(r"You are the (\w+) project session", first or ""): return f"{m[1]} (dispatcher)", m[1] if m[1] in dict(AREAS) else "Other"
    if t: return t, next((a for a, r in AREAS if r.search(t)), "Other")
    if proj == HOME: return f"{HOME_NAME} (home)", HOME_NAME
    if proj == HOME + "-tachles": return "tachles (other)", HOME_NAME
    d = proj.replace(HOME + "-", "")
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
MF = f"{AC}/state/meetings.tsv"   # technical meetings: the morning digest appends rows, judged like the owner's verdicts in it
MEETS = [(datetime.fromisoformat(r[0]), datetime.fromisoformat(r[1]), r[3], r[4]) for r in
         (l.rstrip("\n").split("\t") + [""] * 5 for l in (open(MF) if os.path.exists(MF) else [])) if r[2] == "yes" and r[0] >= SINCE]

def agg(gap):
    day, week, area, task, hour, ld, lw = (defaultdict(float) for _ in range(7)); notes = defaultdict(list)
    def add(b, lab, ar, mins, note):
        lt = b.astimezone(TZ); d = lt.strftime("%Y-%m-%d"); w = (lt - timedelta(days=(lt.weekday() + 1) % 7)).strftime("%Y-%m-%d")
        day[d, ar] += mins; week[w, ar] += mins; area[ar] += mins; task[lab, ar, d] += mins; hour[lt.weekday(), lt.hour] += mins
        if LESSON[0] <= lt.hour * 60 + lt.minute < LESSON[1]: ld[d, ar] += mins; lw[w, ar] += mins   # in the lesson
        if note: notes[lab] = (notes[lab] + [f"{lt:%b %d %H:%M} {note}"])[-8:]
    for (a, *_), (b, lab, ar, note) in zip(pts, pts[1:]):
        mins = (b - a).total_seconds() / 60
        if 0 < mins <= gap and not any(s <= b <= e for s, e, *_ in MEETS): add(b, lab, ar, mins, note)   # in a meeting: counted below
    for s, e, title, who in MEETS: add(e, title, "Meetings", (e - s).total_seconds() / 60, f"with {who}" if who else "")
    r = lambda x: round(x / 60, 2)
    return {"day": [[d, a, r(v), r(ld[d, a])] for (d, a), v in sorted(day.items())], "week": [[w, a, r(v), r(lw[w, a])] for (w, a), v in sorted(week.items())],
            "task": [[t, a, d, r(v)] for (t, a, d), v in task.items()], "hour": [[wd, h, r(v)] for (wd, h), v in hour.items()],
            "notes": notes, "total": r(sum(area.values()))}

data = {"since": SINCE, "gap": GAP, "updated": datetime.now(TZ).strftime("%b %d, %H:%M %Z"), "today": datetime.now(TZ).strftime("%Y-%m-%d"), "lesson": env("LESSON"),
        "areas": list(dict.fromkeys([HOME_NAME, *(a for a, _ in AREAS), *DIRS.values(), "Meetings", "Other"])), "desc": DESC, **agg(GAP)}
json.dump(data, open(f"{AC}/state/timelog.json", "w"))
tpl = open(f"{AC}/tools/time-page.html").read()
open(f"{AC}/state/time.html", "w").write(tpl.replace("__HOME__", html.escape(HOME_NAME)).replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/")))
print(f"{data['total']}h")
# v2's hours page counts both: when and which task (no words) go to its keeper, if it runs here
subprocess.run(["docker", "exec", "-i", "tachles-v2-keeper-1", "python3", "/app/hours.py"], text=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60,
               input=json.dumps({"points": [[t.timestamp(), lab, ar] for t, lab, ar, _ in pts], "meetings": [[s.timestamp(), e.timestamp(), title] for s, e, title, _ in MEETS]}))
