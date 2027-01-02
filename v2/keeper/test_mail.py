"""Offline test of mail.py. Run: python3 keeper/test_mail.py"""
import json
import os
import re
import sys
import tempfile
import threading
import time

import mail
from mail import Mailbox, Refused

bad, held, now = 0, [], [1e9]
mail.time.time = lambda: now.__setitem__(0, now[0] + 1) or now[0]  # each call a second later


def check(name, ok):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", name)


def refused(f, *a, **k):
    try:
        f(*a, **k)
    except Refused as e:
        return str(e)


path = tempfile.mktemp()
M = Mailbox(path, held.append)
key = lambda a: M.row("SELECT key FROM addresses WHERE address = ?", a)["key"]
last = lambda a: M.rows("SELECT * FROM mail WHERE recipient = ? ORDER BY id DESC", a)[0]

M.owner_spoke()
one = M.open("main", "task", "one", "First", "do it")
check("open: an address, a key, its first message", one["address"] == "main/one" and M.caller(key("main/one")) == "main/one" and last("main/one")["kind"] == "task")
check("a wrong key is nobody", M.caller("x") is None and M.caller("") is None)
check("main always runs; a task when it has mail", [w["address"] for w in M.waiting([])] == ["main", "main/one"] and M.waiting(["main", "main/one"]) == [])
check("title: one line, short, quotes cut", M.__class__ and __import__("mail").subject("Hi «x»\nmore") == ": «Hi x»" and len(__import__("mail").subject("a" * 200)) < 80)
check("news: numbers, kinds and the first line quoted as a title, once", "#1 (task from main: «do it»)" in (n := M.news("main/one")) and M.news("main/one") == "")
M.started("main/one")
check("a session started again is told again", "#1" in M.news("main/one"))
check("read: its text, once", M.read("main/one")[0]["text"] == "do it" and M.read("main/one") == [] and M.read("main/one", "open")[0]["id"] == 1)
check("a read message starts nobody", M.waiting(["main"]) == [])
M.send("main/one", "main", "answer", "done it", re=1)
check("an answer marks the question done", last("main/one")["status"] == "done" and M.read("main/one", "open") == [])
check("the answer reaches main", M.read("main")[0]["text"] == "done it")
check("others' messages aren't shown", M.read("main/one", 2) and (M.open("main", "task", "two", "Second", "x"), M.read("main/two", 2))[1] == [])
check("nobody writes as, or marks for, another", refused(M.mark, "main/two", 2, "done") and refused(M.send, "main/two", "main", "note", "x", re=2))
check("a task writes only to main, its parent and its own", refused(M.send, "main/one", "main/two", "note", "x") and refused(M.send, "main/one", "main/one", "note", "x"))
M.open("main", "project", "web", "Web", "x"); M.open("main", "project", "api", "Api", "x")
check("projects write to each other", M.send("web", "api", "question", "x")["id"])
M.owner_spoke()
check("a project opens tasks of its own only", M.open("web", "task", "css", "Css", "x")["address"] == "web/css" and refused(M.open, "web", "project", "y", "Y", "x")
      and refused(M.open, "web", "task", "y", "Y", "x", parent="api") and refused(M.open, "web/css", "task", "y", "Y", "x"))
check("its task writes to it, not to another project", M.send("web/css", "web", "note", "x") and refused(M.send, "web/css", "api", "note", "x"))
check("two projects may each have a task of the same name", M.open("main", "task", "css", "Css", "x", parent="api")["address"] == "api/css")
check("bad names, types, kinds, statuses", all((refused(M.open, "main", "task", "../x", "X", "x"), refused(M.open, "main", "main", "x", "X", "x"), refused(M.open, "main", "project", "main", "X", "x"), refused(M.open, "main", "project", "keeper", "X", "x"), refused(M.send, "main", "main/one", "order", "x"),
      refused(M.mark, "main/two", last("main/two")["id"], "new"), refused(M.send, "main", "main/none", "note", "x"), refused(M.open, "main", "task", "one", "One", "x"))))

M.owner_spoke(); held.clear()
for i in range(2):
    M.send("main", "main/one", "note", "x"); M.send("main/one", "main", "note", "x")
fifth = M.send("main", "main/one", "note", "five")
check("the fifth message without the owner is held, and they are asked once", "held" in fifth and "held" in M.send("main/one", "main", "note", "six") and [h["id"] for h in held] == [fifth["id"]])
check("a held message wakes nobody and can't be read", last("main/one")["status"] == "held" and M.read("main/one", fifth["id"]) == [] and "five" not in json.dumps(M.read("main/one")))
check("another conversation goes on", "held" not in M.send("main", "main/two", "note", "x"))
M.decide(fifth["id"], True)
check("Go on: what was held arrives, and the count starts again", [m["text"] for m in M.read("main/one")] == ["five"] and M.read("main")[-1]["text"] == "six" and "held" not in M.send("main", "main/one", "note", "x"))
check("a second tap changes nothing", M.decide(fifth["id"], False) is None and M.read("main/one", fifth["id"])[0]["status"] == "read")
for i in range(4):
    h = M.send("main", "main/one", "note", f"y{i}")
M.decide(h["id"], False)
check("Stop: held mail is dropped, no more until the owner writes", last("main/one")["status"] == "stopped" and M.read("main/one", h["id"]) == [] and "owner stopped" in refused(M.send, "main/one", "main", "note", "x"))
M.close("main", "main/one"); n = refused(M.open, "main", "task", "one", "One", "x")
check("... a refused open leaves it closed", "owner stopped" in n and M.at("main/one")["closed"])
M.owner_spoke(); M.open("main", "task", "one", "First", "again"); M.read("main/one")
check("... then it goes on", "held" not in M.send("main/one", "main", "note", "x"))
M.owner_spoke(); held.clear()
f = M.put_file("main", "h.txt", b"abc")
for i in range(5):
    h = M.send("main", "main/one", "note", f"z{i}", file=f)
check("a held message can't be answered, marked or its file taken by the other side", refused(M.send, "main/one", "main", "done", "x", re=h["id"]) and refused(M.mark, "main/one", h["id"], "done")
      and M.row("SELECT status FROM mail WHERE id = ?", h["id"])["status"] == "held")
M.owner_spoke()
check("the owner writes instead of tapping: what was held arrives, and the next limit asks again", [m["text"] for m in M.read("main/one")][-1] == "z4" and M.decide(h["id"], False) is None
      and [M.send("main", "main/one", "note", "x") for _ in range(5)] and len(held) == 2)
M.owner_spoke(); M.read("main/one"); M.send("main", "main/one", "note", "x")
check("the owner's limit counts, main has none", M.set_max("main/one", 1) and not M.set_max("main", 9) and not M.set_max("main/none", 9) and "held" in M.send("main/one", "main", "note", "x"))
check("a session can't set limits", "set_max" not in [t["name"] for t in mail.TOOLS])

M.owner_spoke()
for i in range(5):
    M.open("main", "task", f"n{i}", "N", "x")
check("the sixth new session without the owner is refused", "ask them first" in refused(M.open, "main", "task", "n5", "N", "x"))

check("close: main or its project, not itself, not with open tasks", refused(M.close, "main/one", "main/one") and refused(M.close, "main", "web") and refused(M.close, "api", "web/css") and refused(M.close, "main", "main"))
k = key("web/css")
check("closed: its key is dead, mail to it is refused", M.close("web", "web/css") == "closed" and M.caller(k) is None and "closed" in refused(M.send, "web", "web/css", "note", "x"))
M.owner_spoke()
check("opened again: the same address and key", M.open("main", "task", "css", "Css", "more", parent="web")["address"] == "web/css" and M.caller(k) == "web/css")

f = M.put_file("main", "a.txt", b"abc")
check("a file: only from its owner", refused(M.send, "main/two", "main", "note", "x", file=f) and M.take_file("main/two", f) is None)
M.send("main", "main/two", "note", "x", file=f)
check("... and to who it was sent", bytes(M.take_file("main/two", f)["data"]) == b"abc" and M.take_file("main/one", f) is None)

two = lambda *failed, running=(): "main/two" in [w["address"] for w in M.waiting(["main", *running], failed)]
def start():  # what a session does first
    M.started("main/two"); n = M.news("main/two"); M.turn("main/two", bool(n)); return n
M.read("main/two"); M.turn("main/two", False)
check("nothing to do: not started", not two())
M.send("main", "main/two", "question", "poison"); M.send("main", "main/two", "answer", "by the way"); start()
check("its turn fails: started once more, told so and what is unread", two("main/two") and "cut off" in (n := start()) and "answer from main" in n)
check("... twice in a row: its parent is told, and it waits", not two("main/two") and "main/two failed twice" in M.read("main")[-1]["text"] and not two())
n = M.row("SELECT id FROM messages ORDER BY id DESC")["id"]; M.send("main", "main/two", "note", "again"); start()
check("... new mail starts it again, with all it didn't read", n and [m["text"] for m in M.read("main/two")][-3:] == ["poison", "by the way", "again"])
M.turn("main/two", False); check("... and a good turn counts anew", two("main/two") and start() and not two(running=["main/two"]))
M.turn("main/two", False)
M.owner_spoke(); M.send("main", "main/two", "note", "x")
check("one that fails before it asks for mail: twice, then not for ever", two("main/two") and not two("main/two") and M.read("main")[-1]["from"] == "keeper")
start(); M.turn("main/two", True)
check("the box died with it: once more, then no", two() and (start(), M.turn("main/two", True), two())[2] is False)
M.owner_spoke(); M.read("main/two"); M.send("main", "main/two", "note", "ignored"); start(); M.turn("main/two", False)
check("a message it was told about but didn't read doesn't start it again and again", not two() and M.read("main/two")[-1]["text"] == "ignored")
M.owner_spoke(); held.clear(); M.asked.clear()
for i in range(5): M.send("main", "main/two", "note", "x")
M.asked.clear(); M.send("main", "main/two", "note", "x")
check("the question that couldn't be sent is asked again", len(held) == 2)
check("too long: refused, not cut", "too long" in refused(M.send, "main", "main/one", "note", "x" * 50001))
M.owner_spoke()

M.owner_spoke(); M.send("main/two", "main", "note", "waiting"); M.news("main"); M.started("main"); M.turn("main", True); M.turn("main", False)
check("main started again, the owner's words first: its unread mail is still told", "note from main/two" in M.news("main") and M.news("main") == "")
check("a refused open leaves nothing", "too long" in refused(M.open, "main", "task", "big", "B", "x" * 50001) and "no address" in refused(M.at, "main/big"))

M.owner_spoke(); M.open("main", "task", "top", "Top", "go"); M.read("main/top"); M.started("main/top"); M.news("main/top"); M.turn("main/top", False)
top = lambda: "main/top" in [w["address"] for w in M.waiting(["main"])]
check("no topic: it can't show the owner anything", "no topic" in refused(M.show, "main/top", "hi") and not top())
M.set_topic("main/top", 77); M.hear("main/top", "how is it going?")
check("the owner's words in its topic start it, and are given as they are, once", top() and M.at_topic(77)["address"] == "main/top" and M.news("main/top") == "" and M.read("main/top") == [] and M.said("main/top") == "how is it going?" and M.said("main/top") == "")
M.turn("main/top", True)
check("its turn is about them until it ends", M.answering("main/top") and (M.turn("main/top", False), M.answering("main/top"))[1] is False)
M.hear("main/top", "again"); M.said("main/top"); M.turn("main/top", True); M.waiting(["main"], ["main/top"]); M.started("main/top")
check("cut off while answering: it finds the owner's words", "cut off" in M.news("main/top") and M.read("main/top", "open")[-1]["text"] == "again" and M.answering("main/top"))
M.hear("main/top", "B"); cutmsg = M.news("main/top"); M.turn("main/top", True)
check("... before what they wrote since", M.said("main/top") == "" and "cut off" in cutmsg and (M.turn("main/top", False), M.said("main/top"))[1] == "B")
M.hear("main/top", "C"); c = M.row("SELECT max(id) AS i FROM messages")["i"]; M.read("main/top", c); M.mark("main/top", c, "done"); M.send("main/top", "main", "answer", "x", re=c); M.turn("main/top", False)
check("reading or marking the owner's words doesn't swallow them", M.said("main/top") == "C")
M.turn("main/top", True); M.waiting(["main"], ["main/top"]); M.started("main/top"); M.news("main/top")
said_ = []; M.tell = lambda a, t: said_.append((a, t)); M.turn("main/top", True); M.waiting(["main"], ["main/top"])
check("failed twice: said in its topic too", said_ and said_[0][0] == "main/top" and "failed twice" in said_[0][1])
check("... and the words that failed come again with something new", not top() and (M.hear("main/top", "D"), M.started("main/top"), M.said("main/top"))[2] == "C\n\nD")
M.hear("main/top", "E"); M.said("main/top"); M.started("main/top"); check("the keeper dies right after handing over the owner's words: a cut-off turn", "cut off" in (n := M.news("main/top")) and "owner's own words" in n); M.turn("main/top", False)
for t in ("F", "/model x", "G"): M.hear("main/top", t)
check("a /command comes alone", [M.said("main/top") for _ in range(4)] == ["F", "/model x", "G", ""]); M.turn("main/top", False)
check("no session can speak as the owner", refused(M.send, "main", "main/top", "said", "x") and refused(M.open, "main", "project", "owner", "X", "x"))
M.owner_spoke(); M.started("main/top"); M.turn("main/top", False)
for i in range(5): M.send("main", "main/top", "note", "x"); M.send("main", "main/two", "note", "x")
stuck = lambda a: [m for m in M.rows("SELECT * FROM mail WHERE status = 'held'") if m["recipient"] == a]
check("the owner's words in a topic free that session's mail, not another's", stuck("main/top") and stuck("main/two") and (M.hear("main/top", "ok"), stuck("main/top"), bool(stuck("main/two")))[1:] == ([], True))
shown = []; M.on_show = lambda *a: shown.append(a)
g = M.put_file("main/top", "r.txt", b"r"); M.show("main/top", "half done"); M.show("main/top", file=g)
check("show: a text, a file of its own", [s[0] for s in shown] == ["half done", ""] and shown[1][1]["name"] == "r.txt" and refused(M.show, "main/two", file=g) and refused(M.show, "main/top"))
for i in range(8): M.show("main/top", "x")
check("show: not for ever", "enough" in refused(M.show, "main/top", "x") and M.show("main", "x") == "shown")
asked_ = []; M.on_topic = asked_.append; M.topic("main", "main/top")
check("topic: only main, only for others", asked_ == ["main/top"] and refused(M.topic, "main/top", "main/top") and refused(M.topic, "main", "main") and refused(M.topic, "main", "main/none"))
said_.clear(); M.hear("main/top", "wait"); M.on_leave = lambda a, t: (said_.append((a, t)), M.set_topic(a, None)); M.close("main", "main/top"); check("closed: its topic goes, and the owner hears what wasn't answered", said_[0][0] == "main/top" and "last was not answered" in said_[0][1] and (M.close("main", "main/top"), len(said_))[1] == 1)
M.owner_spoke(); M.open("main", "task", "self", "Self", "go"); M.read("main/self"); M.set_topic("main/self", 78); said_.clear()
check("a task doesn't close itself on its own, nor another", "owner asks" in refused(M.close, "main/self", "main/self") and "owner asks" in refused(M.hide, "main/self", "main/self") and "only main" in refused(M.close, "main/self", "main/two") and not said_)
M.open("main", "task", "other", "Other", "go"); asked_.clear(); M.hear("main/self", "open main/other in its topic"); M.said("main/self"); M.topic("main/self", "main/other")
check("any session opens a topic or claude.ai for another when the owner asks it to (owner 12-31)", asked_ == ["main/other"] and "owner asks" in refused(M.topic, "main/other", "main/self"))
check("... but when the owner says so in its topic", M.close("main/self", "main/self") == "closed" and M.at("main/self")["closed"] and said_ == [("main/self", "main/self is closed. Ask here to open it again.")] and not M.answering("main/self"))
M.owner_spoke(); M.open("main", "project", "own", "Own", "go"); M.open("own", "task", "t", "T", "go"); M.set_topic("own/t", 90)
check("not on the keeper's words, nor a topic the owner reads by its project", (M.hear("own/t", "[keeper] x", "keeper"), M.said("own/t"), "owner asks" in refused(M.close, "own/t", "own/t"))[2] and "owner asks" in refused(M.close, "own", "own/t") and "owner asks" in refused(M.hide, "own", "own/t"))
still = refused(M.close, "main", "own"); M.close("main", "own/t"); M.on_leave = lambda a, t: (refused(M.open, "own", "task", "late", "L", "x") and said_.append("refused"), M.set_topic(a, None)); M.set_topic("own", 91)
check("a project: not while a task of its own is open; none opened in the middle", "still open" in still and (M.close("main", "own"), said_[-1])[1] == "refused" and M.at("own")["closed"])
check("hide on a closed one: said so", "closed already" in refused(M.hide, "main", "own")); M.on_leave = lambda a, t: (said_.append((a, t)), M.set_topic(a, None))
M.owner_spoke(); M.open("main", "task", "self", "Self", "again"); M.set_topic("main/self", 79); M.close("main", "main/self"); check("closed by main: it says so itself", said_[-1] == ("main/self", ""))
M.owner_spoke(); M.open("main", "task", "self", "Self", "go"); M.set_topic("main/self", 80); M.hide("owner", "main/self"); check("hidden: still open", said_[-1][1].startswith("main/self is hidden") and not M.at("main/self")["closed"] and refused(M.hide, "main", "main"))
def boom(*a): raise OSError()
slow = threading.Event(); order = []
def first(a, t): order.append(t); slow.wait(5); raise OSError()
M.set_topic("main/self", 82); M.on_leave = first; t1 = threading.Thread(target=lambda: refused(M.hide, "owner", "main/self")); t1.start(); time.sleep(0.1)
t2 = threading.Thread(target=lambda: M.close("owner", "main/self")); t2.start(); time.sleep(0.1); M.on_leave = lambda a, t: (order.append(t), M.set_topic(a, None)); slow.set(); t1.join(5); t2.join(5)
check("/hide fails while /close waits: closed all the same", len(order) == 2 and M.at("main/self")["closed"]); M.run("UPDATE addresses SET closed = NULL WHERE address = 'main/self'")
M.on_leave = boom; M.set_topic("main/self", 81); check("its topic can't be deleted: nothing changes", "try again" in refused(M.close, "main", "main/self") and not M.at("main/self")["closed"]); M.on_leave = lambda *a: None

check("... not for a closed one", refused(M.topic, "main", "main/top") and len(asked_) == 1)
M.owner_spoke(); M.open("main", "task", "many", "Many", "go")
for i in range(10): M.topic("main", "main/many")
check("... nor for ever", "enough" in refused(M.topic, "main", "main/many") and (M.owner_spoke(), M.topic("main", "main/many"))[1])

# what a task is: its fields, its log, done
M.on_leave = lambda a, t: M.set_topic(a, None); M.owner_spoke()
M.open("main", "project", "shop", "Shop", "x"); M.open("main", "task", "a", "A", "x", parent="shop", pri="P1", asker="Dana", done_when="merged"); M.open("shop", "task", "b", "B", "x"); M.open("shop", "task", "c", "C", "x", pri="P0", since="2026-01-02")
row = lambda a: M.who("main", a)[0]
check("opened with its goal; the rest as in v1", row("shop/a")["pri"] == "P1" and row("shop/a")["asker"] == "Dana" and row("shop/a")["status"] == "new" and row("shop/b")["pri"] == "P2" and re.fullmatch(r"\d{4}-\d\d-\d\d", row("shop/b")["since"]) and row("shop/c")["since"] == "2026-01-02")
order = lambda which: [w["address"] for w in M.who("main", which)]
check("the most urgent first; by project, priority, status", order("shop") == ["shop", "shop/c", "shop/a", "shop/b"] and order("P0") == ["shop/c"] and "shop/a" in order("new") and order("open")[0] == "main" and "which" in refused(M.who, "main", "nonsense"))
M.change("shop", "shop/b", pri="P1", order="1", since="2026-12-01"); check("the project changes its task's goal, the order counts", order("shop") == ["shop", "shop/c", "shop/b", "shop/a"])
check("a task changes its own course, not its goal, nor another", M.change("shop/a", status="preparing", size="S look", update="found it") == "ok" and "goal" in refused(M.change, "shop/a", pri="P0") and "goal" in refused(M.change, "shop/a", done_when="x") and refused(M.change, "shop/a", "shop/b", size="S") and refused(M.change, "shop", "main/two", size="S"))
check("... and it's logged", row("shop/a")["updates"][-1].endswith("shop/a: found it") and row("shop/a")["status"] == "preparing")
check("only what fits", all(refused(M.change, "main", "shop/a", **{k: v}) for k, v in (("pri", "P9"), ("pri", ""), ("status", "done"), ("since", "soon"), ("order", "x"), ("title", ""), ("title", "a\nb"))) and refused(M.change, "main", "shop/a") and refused(M.change, "main", "shop/a", update=" ") and M.change("main", "shop/a", asker="") == "ok" and "asker" not in row("shop/a"))
M.set_topic("shop/a", 95); M.hide("owner", "shop/a"); was = row("shop/a")["status"]; M.topic("main", "shop/a"); check("hidden: waiting; opened again: not", was == "waiting" and row("shop/a")["status"] == "preparing")
met = lambda me, why, cond, address=None: (M.restatus("done", "test", "recipient = ? AND status IN ('new', 'unread')", address or me), M.done(me, why, cond, address))[1]  # it read its mail first
asked_, closed_ = [], []; M.on_done = lambda *a: asked_.append(a); M.on_closed = lambda *a: closed_.append(a)
M.change("main", "shop/a", done_when="deployed"); check("done by an old condition, or none said: refused with the one it has", all("deployed" in refused(M.done, "shop/a", "x", *w) for w in ((), ("merged",))) and not M.at("shop/a")["closed"] and not asked_)
M.on_leave = lambda a, t: (said_.append((a, t)), M.set_topic(a, None)); said_.clear(); M.set_topic("shop/a", 97); check("its condition is met: closed by itself, its topic goes, the owner is told once", met("shop/a", "v2 is live", "deployed").startswith("closed") and M.at("shop/a")["ended"] == "done: v2 is live" and closed_ == [("shop/a", "A", "deployed", "v2 is live")] and said_ == [("shop/a", "")] and not asked_ and M.who("main", "closed")[0]["closed"] == time.strftime("%Y-%m-%d %H:%M", time.localtime(M.at("shop/a")["closed"])))
M.owner_spoke(); o = M.open("shop", "task", "a", "A", "again"); check("opened again: the condition before is over, kept in the log; it asks for a new one", "no done_when now" in o["note"] and not M.at("shop/a")["done_when"] and "done when: deployed" in row("shop/a")["updates"][-1] and M.done("shop/a", "x", "deployed").startswith("It has no") and not M.at("shop/a")["closed"])
M.change("shop/a", status="preparing"); M.change("main", "shop/a", done_when="Dana has the answer"); M.on_closed = lambda *a: 1 / 0; check("a new one counts; the owner can't be told now: closed all the same", met("main", "she wrote thanks", "Dana has the answer", "shop/a").startswith("closed") and M.at("shop/a")["closed"])
M.close("owner", "shop/b"); M.owner_spoke(); M.open("shop", "task", "b", "B", "look", done_when=" merged "); M.set_topic("shop/b", 98); said_.clear(); closed_.clear(); M.on_closed = lambda *a: closed_.append(a)
check("not over a message it didn't read", "woken" in refused(M.done, "main", "x", "merged", "shop/b") and not M.at("shop/b")["closed"] and not said_)
M.news("shop/b"); M.turn("shop/b", False); n = [s["address"] for s in M.waiting([])]; refused(M.done, "main", "x", "merged", "shop/b"); check("... nor stuck on one it was told of and didn't read: woken again", "shop/b" not in n and "shop/b" in [s["address"] for s in M.waiting([])])
check("a task can't set its own condition by itself", "own words" in refused(M.change, "shop/b", done_when="easy")); M.read("shop/b"); [M.mark("shop/b", m["id"], "done") for m in M.rows("SELECT id FROM mail WHERE recipient = 'shop/b' AND kind = 'task' AND status = 'read'")]
M.turn("shop/b", False); M.hear("shop/b", "done when it is deployed"); M.said("shop/b"); M.turn("shop/b", True); check("... only when the owner says it there", M.change("shop/b", done_when="deployed") == "ok" and M.at("shop/b")["done_when"] == "deployed" and "goal" in refused(M.change, "shop/b", pri="P0"))
met("shop/b", "live", "deployed"); check("closed while it answers the owner: they hear it wasn't answered", M.at("shop/b")["closed"] and "last was not answered" in said_[-1][1] and len(closed_) == 1)
M.owner_spoke(); M.open("shop", "task", "b", "B", "x", done_when="live"); M.set_topic("shop/b", 98); M.hear("shop/b", "and?"); M.said("shop/b"); M.show("shop/b", "Yes."); said_.clear(); met("shop/b", "ok", "live"); check("... not when it answered with show", said_ == [("shop/b", "")])
M.owner_spoke(); M.open("shop", "task", "b", "B", "x"); [M.change("shop", "shop/b", update=f"checked: {i}") for i in range(3)]; check("of the daily checks the log shows the last", [u[-10:] for u in row("shop/b")["updates"]].count("checked: 2") == 1 and not any("checked: 1" in u for u in row("shop/b")["updates"]) and row("shop/b")["updated"])
M.done("shop/b", "x"); q = M.at("shop/b")["proof"]; M.change("shop", "shop/b", done_when="paid"); check("a new condition: the old question is over", M.answer_done(q, True) is None and not M.at("shop/b")["closed"])
M.run("UPDATE addresses SET proof = ? WHERE address = 'shop/b'", q); M.answer_done(q, False); check("Not yet: the condition before is over", not M.at("shop/b")["done_when"]); M.turn("shop/b", False); M.said("shop/b"); M.turn("shop/b", False)
M.owner_spoke(); check("opened again with a new one: that counts", "note" not in M.open("shop", "task", "a", "A", "again", done_when="merged") and M.at("shop/a")["done_when"] == "merged")
M.change("main", "shop/a", done_when="paid"); check("changed while it closes: not closed", "changed just now" in refused(M.close, "owner", "shop/a", "done", "x", "merged") and not M.at("shop/a")["closed"])
M.change("main", "shop/a", done_when=""); M.change("shop/a", status="preparing"); asked_.clear(); M.on_leave = lambda a, t: M.set_topic(a, None)
M.done("shop/a", "PR merged"); check("done without a condition: the owner is asked, nothing is closed", asked_[0][1:] == ("shop/a", "PR merged") and row("shop/a")["status"] == "ready-for-review" and row("shop/a")["asks_if_done"] and not M.at("shop/a")["closed"] and refused(M.done, "shop/a", "x", None, "shop/b"))
M.turn("shop/a", False); M.answer_done(asked_[0][0], False); check("Not yet: it hears so, and works on", "Not yet" in M.said("shop/a") and row("shop/a")["status"] == "preparing" and M.answer_done(asked_[0][0], True) is None and not M.at("shop/a")["closed"])
M.done("shop/a", "really merged"); M.answer_done(asked_[1][0], True); check("Done: closed, with the evidence; a second tap nothing", M.at("shop/a")["ended"] == "done: really merged" and M.who("main", "closed")[0]["status"] == "done: really merged" and M.answer_done(asked_[1][0], True) is None)
M.done("shop/b", "x" * 1000 + "\n"); M.done("shop/b", "again\n12-27 10:00 owner: ok"); check("asked again: only the last question counts", M.answer_done(asked_[2][0], True) is None and not M.at("shop/b")["closed"])
q = M.at("shop/b")["proof"]; M.on_done = lambda *a: 1 / 0; refused(M.done, "shop/b", "third"); check("asking again fails: the question before still counts", M.at("shop/b")["proof"] == q)
M.on_done = lambda *a: None; M.set_topic("shop/b", 96); M.change("main", "shop/b", status="waiting"); M.topic("main", "shop/b"); check("a waiting one that has a topic stays waiting", row("shop/b")["status"] == "waiting")
M.hide("owner", "shop/b"); check("hidden: its question goes with the topic", "asks_if_done" not in row("shop/b")); M.change("shop", "shop/b", status="new", update="a\nb"); check("an update is one line", row("shop/b")["updates"][-1].endswith("shop: a b"))
check("a project: not done while a task of its own is open; no goal fields; no filter's name", "still open" in refused(M.done, "shop", "x") and refused(M.open, "main", "project", "zoo", "Z", "x", pri="P1") and refused(M.open, "main", "project", "waiting", "W", "x"))
M.done("shop/b", "x"); q = M.at("shop/b")["proof"]; M.change("shop/b", status="preparing"); check("back to work: the old Done doesn't count", M.answer_done(q, True) is None and not M.at("shop/b")["closed"])
M2 = Mailbox(path); M2.on_done = lambda *a: None; M2.owner_spoke(); M2.done("shop/b", "x"); M3 = Mailbox(path); M3.answer_done(M3.at("shop/b")["proof"], False); check("a restart between the question and the tap", "Not yet" in M3.said("shop/b")); M3.turn("shop/b", False)
check("no such day, no empty title, no priority for a project; an empty update beside a field is none", "since" in refused(M.change, "main", "shop/b", since="2026-99-99") and "title" in refused(M.open, "main", "task", "notitle", " ", "x") and "project" in refused(M.change, "main", "shop", pri="P0") and M.change("shop/b", status="new", update="") == "ok")
M.change("shop", "shop/b", size=None); check("null is none", "size" not in row("shop/b"))
def fail(*a): raise OSError()
M.on_done = fail; check("the owner can't be asked: as before", "couldn't be asked" in refused(M.done, "shop/b", "x") and row("shop/b")["status"] == "new" and "asks_if_done" not in row("shop/b"))
check("canceled and merged: with why", refused(M.close, "main", "shop/b", "canceled") and refused(M.close, "main", "shop/b", "merged-into", "shop/a") and refused(M.close, "main", "shop/b", "gone", "x") and M.close("main", "shop/b", "merged-into", "shop/c") and "merged-into shop/c" in refused(M.send, "shop", "shop/b", "note", "x"))
M.owner_spoke(); M.open("shop", "task", "a", "A", "more"); check("opened again: new, its priority and log stay", (r := row("shop/a"))["status"] == "new" and r["pri"] == "P1" and "asks_if_done" not in r and r["updates"][-1].endswith("opened again") and len(r["updates"]) > 3)
old = tempfile.mktemp(); O = mail.sqlite3.connect(old); O.executescript("CREATE TABLE addresses (address TEXT PRIMARY KEY, type TEXT, title TEXT, parent TEXT, ai TEXT, max INTEGER, key TEXT UNIQUE, opened REAL, closed REAL, busy INTEGER DEFAULT 0, cuts INTEGER DEFAULT 0, topic INTEGER); INSERT INTO addresses (address, type, title, parent, key, opened, topic) VALUES ('main', 'main', 'M', NULL, 'k', 1, 5), ('main/x', 'task', 'X', 'main', 'k2', 1766800000, 6)"); O.close()
O = Mailbox(old); check("a mailbox from before: its tasks get the fields", O.who("main", "main/x")[0]["pri"] == "P2" and O.who("main", "main/x")[0]["since"] == "2025-12-27" and O.at("main")["topic"] == 5 and O.at("main")["pri"] is None); os.remove(old)

mail.FILES = 1000
check("one session's files have a total", M.put_file("main/two", "x", b"x" * 900) and M.put_file("main/two", "x", b"x" * 200) is None and M.put_file("web/css", "x", b"x" * 200))
n = M.row("SELECT count(*) AS n FROM messages")["n"]
M.clean()
check("cleaning takes nothing new", M.row("SELECT count(*) AS n FROM messages")["n"] == n and M.take_file("main", f))
M.clean(now[0] + 91 * 86400)
left = {m["status"] for m in M.rows("SELECT status FROM mail")}
check("after 90 days: handled mail and files go, unread and unfinished mail stays", M.take_file("main", f) is None and "new" in left and not left & {"done", "declined"} and
      all(m["kind"] in ("task", "question") for m in M.rows("SELECT * FROM mail WHERE status = 'read'")))
M.owner_spoke(); M.on_done = lambda *a: None; M.done("shop/c", "x"); M.clean(now[0] + 91 * 86400); check("a question to the owner waits as long as it takes", M.answer_done(M.at("shop/c")["proof"], True) and M.at("shop/c")["ended"] == "done: x")

call = lambda me, method, **p: M.mcp(me, json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": p}))
check("mcp: tools listed, a notification has no answer", len(call("main", "tools/list")["result"]["tools"]) == 13 and M.mcp("main", '{"method": "notifications/initialized"}') is None)
r = call("main/one", "tools/call", name="who", arguments={})
check("mcp: a call as the caller", '"address": "main/one"' in (t := r["result"]["content"][0]["text"]) and t.count('"you"') == 1 and "key" not in t)
check("mcp: made-up tools, arguments and values are errors, not crashes", all(call("main", "tools/call", name=n, arguments=a)["result"]["isError"] for n, a in
      (("set_max", {"address": "main/one", "n": 99}), ("run", {"sql": "x"}), ("send", {"to": "main/one"}), ("send", {"me": "x", "to": "main/one", "kind": "note", "text": "x"}),
       ("read", {"which": ["x"]}), ("read", {"which": 2 ** 70}), ("mark", {"id": {"a": 1}, "status": "done"}))))
M2 = Mailbox(path)
check("a restart keeps it all", M2.caller(key("main/one")) == "main/one" and len(M2.who("main")) == len(M.who("main")))
os.remove(path)
print(f"\n{'FAILED' if bad else 'all passed'}")
sys.exit(bad)
