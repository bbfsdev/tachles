"""Offline test of pages.py: made-up tasks, the publisher played. Run: python3 keeper/test_pages.py"""
import json
import os
import sys
import tempfile
import time

os.environ.update(RECIPES=tempfile.mkdtemp(), HOURS_MARK="12:00-13:00 lunch")
import hours
import timers
from pages import CLOSED, GAP, PUBLISHER, Pages

bad, now = 0, [time.mktime((2026, 12, 28, 12, 0, 0, 0, 0, -1))]
timers.time.time = lambda: now.__setitem__(0, now[0] + 0.001) or now[0]


def check(name, ok):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", name)


def starts(*failed, running=("main",)):
    now[0] += 61
    return any(s["address"] == PUBLISHER for s in M.waiting(list(running), failed))


path = tempfile.mkdtemp() + "/m.db"
M = Pages(path); BOTH, M.PAGES = M.PAGES, {"board": M.PAGES["board"]}  # the hours: at the end
told, said = [], []
M.on_page, M.on_event, M.bot_name = lambda *a: told.append(a), lambda text, words, loud: said.append(text), lambda: "a_bot"
LINK = "https://claude.ai/artifact/Ab1"
M.open("main", "project", "web", "The <i>site</i>", "job"); M.open("main", "task", "a", "Reply <b>to Dana</b>", "job", pri="P1", done_when="she has an answer")
check("a bot that doesn't know the publisher gets none", not starts()); M.can_publish = True
check("something to publish: it starts, once at a time", starts() and not starts(running=("main", PUBLISHER)))
check("its key opens no mailbox", M.caller(M.publisher) is None)
p = M.give_page(); t = json.loads(p["files"]["tasks.json"])
check("the first time: all files, a new page", set(p["files"]) == {"index.html", "tasks.json", "closed.json", "at.json"} and p["slug"] is None and p["title"] == "Task board" and "sent" not in p)
check("a task as the board shows it", t["bot"] == "a_bot" and json.loads(p["files"]["at.json"]) == time.strftime("%m-%d %H:%M", time.localtime(now[0])) and t["tasks"][0]["title"] == "Reply <b>to Dana</b>" and t["tasks"][0]["done"] == "she has an answer" and "key" not in t["tasks"][0] and t["projects"] == {"web": "The <i>site</i>"})
check("what isn't a page's address is refused", not M.published("s1", "v1", "https://evil.example/artifact/Ab1") and not M.published("s 1", "v1", LINK) and not M.published(None, None, None) and not M.published(None, "v1", LINK) and not told)
check("published: the owner gets its link", M.published("s1", "v1", LINK) and told == [("Task board", LINK)] and not M.published("s1", "v1", LINK))
now[0] += GAP
check("nothing changed: nothing starts", not starts() and M.give_page() is None)
M.change("main", "main/a", "looked at it"); M.look = 0
check("a change", starts()); p = M.give_page()
check("... only the file that changed, onto the version that is there", set(p["files"]) == {"tasks.json", "at.json"} and (p["slug"], p["version"]) == ("s1", "v1") and "looked at it" in p["files"]["tasks.json"])
check("... another page's address is refused", not M.published("s2", "v2", LINK)); check("... published, without a word", M.published("s1", "v2", LINK) and len(told) == 1)
now[0] += GAP; M.change("main", "main/a", "more"); starts(); M.give_page()
check("another version is there: all of the page again, onto that one", M.published(None, None, None, "v7") and starts() and (p := M.give_page())["version"] == "v7" and len(p["files"]) == 4 and M.published("s1", "v8", LINK) and len(told) == 1)
now[0] += GAP; M.change("main", "main/a", "even more"); starts(); M.give_page(); M.published(None, None, None, "v9"); starts(); M.give_page()
check("... another version each time: that waits, as a failure", M.published(None, None, None, "v10") and not starts()); now[0] += GAP; starts(); M.give_page(); M.published("s1", "v11", LINK)
M.change("main", "main/a", "again"); check("the next change waits for its time", not starts()); now[0] += GAP; check("... then goes", starts())
check("a failed one waits too", not starts(PUBLISHER)); now[0] += GAP; check("... and is tried again", starts() and not said)
for _ in range(3):
    now[0] += 3600; starts(PUBLISHER)
check("failing for long: said once", len(said) == 1 and "page Task board at claude.ai isn't updated" in said[0])
now[0] += 3600; M = Pages(path); M.PAGES = {"board": BOTH["board"]}; M.bot_name, M.can_publish, M.on_page = lambda: "a_bot", True, lambda *a: told.append(a)
check("after a restart: the same page", starts() and M.give_page()["slug"] == "s1" and M.published("s1", "v3", LINK) and len(told) == 1)
now[0] += GAP; M.owner_spoke(); M.close("main", "main/a", "canceled", "not needed"); p = M.give_page()
check("closed: on its list, with why", json.loads(p["files"]["tasks.json"])["tasks"] == [] and (c := json.loads(p["files"]["closed.json"]))[0]["id"] == "main/a" and "not needed" in c[0]["why"] and c[0]["closed"] == time.strftime("%Y-%m-%d", time.localtime(now[0])))
M.bot_name = lambda: 1 / 0; M.given = None; check("the bot's name can't be had: sessions start anyway", all(any(s["address"] == "main" for s in M.waiting([], f)) for f in ((), (PUBLISHER,)) if not setattr(M, "look", 0)))

# the hours
M = Pages(path); M.can_publish, M.bot_name = True, lambda: "a_bot"; M.run("DELETE FROM points"); day = time.mktime((2026, 12, 29, 11, 56, 0, 0, 0, -1)); at = lambda m: now.__setitem__(0, day + m * 60)
def show(week="2026-12-27"): return [(h, t, a, m, l) for _, h, t, a, m, l in json.loads(json.dumps(M.hours()[week + ".json"]))]
for n in ("web/fix",): M.run("INSERT INTO addresses (address, type) VALUES (?, 'task')", n)
at(0); M.owner_spoke(); M.turn("main", False); M.turn("main", True); at(3); M.turn("main", False); at(5); M.turn("main", True); M.turn("main", False); M.owner_spoke("web/fix"); M.turn("web/fix", True); at(9); M.turn("web/fix", False); at(30); M.owner_spoke(); M.turn("main", True); at(50); M.turn("main", False)
check("written, and the first end of the answer: one stretch over two sessions, each its minutes; not a long pause, a turn without the owner, a slow answer", show() == [(11, "main", "main", 3, 0), (12, "web/fix", "web", 6, 6)] and len(M.rows("SELECT * FROM points")) == 5)
out = {"points": [[day - 86400 * 9, "old/one", "Old"], [day - 86400 * 9 + 300, "old/one", "Old"], [day + 32 * 60, "old/one", "Old"]], "meetings": [[day + 60 * 60, day + 90 * 60, "Plans <b>"], [day + 80 * 60, day + 90 * 60, "At the same time"]]}
hours.take(M.db, out); at(70); M.owner_spoke(); at(72); M.owner_spoke()
check("another assistant's points join: a stretch over both; a meeting counts once", ("old/one", "Old", 2) in [x[1:4] for x in show()] and [(x[0], x[3], x[4]) for x in show() if x[2] == "Meetings"] == [(12, 4, 4), (13, 26, 0)] and [x[3] for x in show() if x[1] == "main"] == [3] and show("2026-12-20") == [(12, "old/one", "Old", 5, 5)])
hours.take(M.db, {"points": [[day + 33 * 60, "old/two", "Old"]]}); check("... again: replaces from its first point on, what is older stays", [x[1] for x in show() if x[2] == "Old"] == ["old/one", "old/two"] and show("2026-12-20") and hours.take(M.db, {"points": []}) == 0 and show("2026-12-20"))
M.PAGES = {"hours": BOTH["hours"]}; at(200); starts(); p = M.give_page(); M.published("h1", "v1", LINK); at(250); M.owner_spoke(); at(253); M.owner_spoke()
check("its page: a file a week", set(p["files"]) == {"index.html", "weeks.json", "2026-12-20.json", "2026-12-27.json", "at.json"} and json.loads(p["files"]["weeks.json"]) == {"weeks": ["2026-12-20", "2026-12-27"], "mark": "lunch"})
check("... four times as long between updates, and only this week's", not starts() and (at(200 + GAP * 4 / 60 + 1) or starts()) and set(M.give_page()["files"]) == {"2026-12-27.json", "at.json"})
M.hear("web/fix", "hello"); M.run("DROP TABLE points"); M = Pages(path); check("an older mailbox: starts with what it knows", [(p["task"], p["kind"]) for p in M.rows("SELECT * FROM points")] == [("web/fix", "spoke")])
print("FAILED" if bad else "all passed")
sys.exit(bool(bad))
