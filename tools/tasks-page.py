#!/usr/bin/env python3
"""TASKS.md -> state/tasks.html (the owner's private web page); with "v2": v2's tasks (v2/tasks.sh, stdin) -> state/tasks-v2.html.
Prints 'changed' when the output differs."""
import datetime, hashlib, html, json, os, re, sys, zoneinfo
AC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(AC, "TASKS.md")
V2 = "v2" in sys.argv[1:]
OUT = os.path.join(AC, "state", "tasks-v2.html" if V2 else "tasks.html")
TZ = zoneinfo.ZoneInfo(os.environ.get("TZ_NAME") or "UTC")
def cells(l): return [c.strip() for c in l.strip().strip("|").split("|")]
rows = [] if V2 else [cells(l) for l in open(SRC) if l.startswith("|")][2:]
LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)]+)\)")
def md(s):
    out, i = [], 0
    for m in LINK.finditer(s):
        out.append(html.escape(s[i:m.start()]))
        out.append(f'<a href="{html.escape(m.group(2))}" target="_blank" rel="noopener">{html.escape(m.group(1))}</a>')
        i = m.end()
    out.append(html.escape(s[i:]))
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", "".join(out))
tasks = []
for r in rows:
    if len(r) < 7: continue
    pri, tid, status, size, done, since, title = r[:7]
    tid = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", tid)
    st = status.split("·")[0].strip()
    tf = os.path.join(AC, "tasks", tid, "task.md"); body = open(tf).read() if os.path.exists(tf) else ""
    ups = [l[2:] for l in body.split("## Updates", 1)[-1].splitlines() if l.startswith("- ")] if "## Updates" in body else []
    sm = os.path.join(AC, "tasks", tid, "summary.md")
    tldr = " ".join(open(sm).read().split("\n\n")[1].split())[:600] if os.path.exists(sm) and "\n\n" in open(sm).read() else ""
    tasks.append(dict(pri=pri, id=tid, st=st, status=md(status), size=md(size), done=md(done), since=since, title=md(title),
                      last=ups[-1][:11] if ups else "", ups=[md(u) for u in ups[-3:]], tldr=md(tldr)))
arch = [] if V2 else [cells(l) for l in open(os.path.join(AC, "ARCHIVE.md")) if l.startswith("|")][2:]
arch = sorted((dict(closed=c[0], reason=md(c[1][:140]), id=re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", c[2]), title=md(c[3]))
               for c in arch if len(c) > 3), key=lambda a: a["closed"] or "0", reverse=True)
if V2:
    at = lambda t, f="%m-%d %H:%M": datetime.datetime.fromtimestamp(t, TZ).strftime(f)
    for a in json.load(sys.stdin):
        g = lambda k: md(a[k] or "")
        if a["closed"]:
            arch.append(dict(closed=at(a["closed"], "%Y-%m-%d"), reason=md((a["ended"] or "done")[:140]), id=html.escape(a["address"]), title=g("title")))
            continue
        ups = [f"{at(u['time'])} {u['who']}: {u['text']}" for u in a["updates"]]
        wait = " · ".join(x for x in (a["asker"] and "for " + md(a["asker"]), a["blocked_by"] and "blocked by " + md(a["blocked_by"])) if x)
        src = a["source"] or ""
        tasks.append(dict(pri=a["pri"] or "P2", id=html.escape(a["address"]), st=a["status"] or "new", status=(a["status"] or "new") + (" · " + wait if wait else ""), size=g("size"), done=g("done_when"), since=a["since"] or "",
                          title=g("title") + (f' <a href="{html.escape(src)}" target="_blank" rel="noopener">source</a>' if re.match(r"https?://", src) else ""),
                          last=ups[-1][:11] if ups else "", ups=[md(u) for u in ups[-3:]], tldr=""))
page = open(os.path.join(AC, "tools", "tasks-page.html")).read().replace("__SRC__", "the assistant's tasks" if V2 else "TASKS.md").replace("__BOT__", os.environ.get("V2_BOT", "") if V2 else "")
page = page.replace("__HOME__", html.escape(os.environ.get("HOME_NAME", "Home"))).replace("__DATA__", json.dumps(tasks, ensure_ascii=False).replace("</", "<\\/")).replace("__ARCH__", json.dumps(arch, ensure_ascii=False).replace("</", "<\\/")).replace("__TITLE__", os.environ.get("TASKS_PAGE_TITLE", "Task Board")).replace("__AREAS__", json.dumps([a.split("=", 1) for a in os.environ.get("TASKS_AREAS", "").split(";") if "=" in a]))
HASH = OUT + ".sha"   # content hash: TASKS.md is rewritten (new mtime) on every render, so compare content, not time
h = hashlib.sha256(page.encode()).hexdigest()
if os.path.exists(OUT) and os.path.exists(HASH) and open(HASH).read() == h: print("same"); sys.exit()
now = datetime.datetime.now(TZ).strftime("%Y-%m-%d %H:%M %Z")
open(OUT, "w").write(page.replace("__UPDATED__", now)); open(HASH, "w").write(h); print("changed")
