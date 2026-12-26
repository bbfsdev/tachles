"""Offline test of mail.py. Run: python3 keeper/test_mail.py"""
import json
import os
import sys
import tempfile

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
check("open: an address, a key, its first message", one["address"] == "task/one" and M.caller(key("task/one")) == "task/one" and last("task/one")["kind"] == "task")
check("a wrong key is nobody", M.caller("x") is None and M.caller("") is None)
check("main always runs; a task when it has mail", [w["address"] for w in M.waiting([])] == ["main", "task/one"] and M.waiting(["main", "task/one"]) == [])
check("news: numbers and kinds, no text, once", "#1 (task from main)" in (n := M.news("task/one")) and "do it" not in n and M.news("task/one") == "")
M.started("task/one")
check("a session started again is told again", "#1" in M.news("task/one"))
check("read: its text, once", M.read("task/one")[0]["text"] == "do it" and M.read("task/one") == [] and M.read("task/one", "open")[0]["id"] == 1)
check("a read message starts nobody", M.waiting(["main"]) == [])
M.send("task/one", "main", "answer", "done it", re=1)
check("an answer marks the question done", last("task/one")["status"] == "done" and M.read("task/one", "open") == [])
check("the answer reaches main", M.read("main")[0]["text"] == "done it")
check("others' messages aren't shown", M.read("task/one", 2) and (M.open("main", "task", "two", "Second", "x"), M.read("task/two", 2))[1] == [])
check("nobody writes as, or marks for, another", refused(M.mark, "task/two", 2, "done") and refused(M.send, "task/two", "main", "note", "x", re=2))
check("a task writes only to main, its parent and its own", refused(M.send, "task/one", "task/two", "note", "x") and refused(M.send, "task/one", "task/one", "note", "x"))
M.open("main", "project", "web", "Web", "x"); M.open("main", "project", "api", "Api", "x")
check("projects write to each other", M.send("project/web", "project/api", "question", "x")["id"])
M.owner_spoke()
check("a project opens tasks of its own only", M.open("project/web", "task", "css", "Css", "x")["address"] == "task/css" and refused(M.open, "project/web", "project", "y", "Y", "x")
      and refused(M.open, "project/web", "task", "y", "Y", "x", parent="project/api") and refused(M.open, "task/css", "task", "y", "Y", "x"))
check("its task writes to it, not to another project", M.send("task/css", "project/web", "note", "x") and refused(M.send, "task/css", "project/api", "note", "x"))
check("bad names, types, kinds, statuses", all((refused(M.open, "main", "task", "../x", "X", "x"), refused(M.open, "main", "main", "x", "X", "x"), refused(M.send, "main", "task/one", "order", "x"),
      refused(M.mark, "task/two", last("task/two")["id"], "new"), refused(M.send, "main", "task/none", "note", "x"), refused(M.open, "main", "task", "one", "One", "x"))))

M.owner_spoke(); held.clear()
for i in range(2):
    M.send("main", "task/one", "note", "x"); M.send("task/one", "main", "note", "x")
fifth = M.send("main", "task/one", "note", "five")
check("the fifth message without the owner is held, and they are asked once", "held" in fifth and "held" in M.send("task/one", "main", "note", "six") and [h["id"] for h in held] == [fifth["id"]])
check("a held message wakes nobody and can't be read", last("task/one")["status"] == "held" and M.read("task/one", fifth["id"]) == [] and "five" not in json.dumps(M.read("task/one")))
check("another conversation goes on", "held" not in M.send("main", "task/two", "note", "x"))
M.decide(fifth["id"], True)
check("Go on: what was held arrives, and the count starts again", [m["text"] for m in M.read("task/one")] == ["five"] and M.read("main")[-1]["text"] == "six" and "held" not in M.send("main", "task/one", "note", "x"))
check("a second tap changes nothing", M.decide(fifth["id"], False) is None and M.read("task/one", fifth["id"])[0]["status"] == "read")
for i in range(4):
    h = M.send("main", "task/one", "note", f"y{i}")
M.decide(h["id"], False)
check("Stop: held mail is dropped, no more until the owner writes", last("task/one")["status"] == "declined" and "owner stopped" in refused(M.send, "task/one", "main", "note", "x"))
M.owner_spoke()
check("... then it goes on", "held" not in M.send("task/one", "main", "note", "x"))
check("the owner's limit counts, main has none", M.set_max("task/one", 1) and not M.set_max("main", 9) and not M.set_max("task/none", 9) and "held" in M.send("task/one", "main", "note", "x"))
check("a session can't set limits", "set_max" not in [t["name"] for t in mail.TOOLS])

M.owner_spoke()
for i in range(5):
    M.open("main", "task", f"n{i}", "N", "x")
check("the sixth new session without the owner is refused", "ask them first" in refused(M.open, "main", "task", "n5", "N", "x"))

check("close: main or its project, not itself, not with open tasks", refused(M.close, "task/one", "task/one") and refused(M.close, "main", "project/web") and refused(M.close, "project/api", "task/css") and refused(M.close, "main", "main"))
k = key("task/css")
check("closed: its key is dead, mail to it is refused", M.close("project/web", "task/css") == "closed" and M.caller(k) is None and "closed" in refused(M.send, "project/web", "task/css", "note", "x"))
M.owner_spoke()
check("opened again: the same address and key", M.open("main", "task", "css", "Css", "more", parent="project/web")["address"] == "task/css" and M.caller(k) == "task/css")

f = M.put_file("main", "a.txt", b"abc")
check("a file: only from its owner", refused(M.send, "task/two", "main", "note", "x", file=f) and M.take_file("task/two", f) is None)
M.send("main", "task/two", "note", "x", file=f)
check("... and to who it was sent", bytes(M.take_file("task/two", f)["data"]) == b"abc" and M.take_file("task/one", f) is None)

M.read("task/two"); M.turn("task/two", True)
check("a turn cut off: started again, told so", [w["address"] for w in M.waiting(["main", *(a["address"] for a in M.who("main") if a["address"] != "task/two")])] == ["task/two"] and (M.started("task/two"), "cut off" in M.news("task/two"))[1])
M.turn("task/two", True)
check("... but only once in a row", "task/two" not in [w["address"] for w in M.waiting([])])
M.started("task/two"); M.news("task/two"); M.turn("task/two", False); M.turn("task/two", True)
check("... and again after a good turn", "task/two" in [w["address"] for w in M.waiting([])])

n = M.row("SELECT count(*) AS n FROM messages")["n"]
M.clean()
check("cleaning takes nothing new", M.row("SELECT count(*) AS n FROM messages")["n"] == n and M.take_file("main", f))
M.clean(now[0] + 91 * 86400)
left = {m["status"] for m in M.rows("SELECT status FROM mail")}
check("after 90 days: handled mail and files go, unread and unfinished mail stays", M.take_file("main", f) is None and "new" in left and not left & {"done", "declined"} and
      all(m["kind"] in ("task", "question") for m in M.rows("SELECT * FROM mail WHERE status = 'read'")))

call = lambda me, method, **p: M.mcp(me, json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": p}))
check("mcp: tools listed, a notification has no answer", len(call("main", "tools/list")["result"]["tools"]) == 6 and M.mcp("main", '{"method": "notifications/initialized"}') is None)
r = call("task/one", "tools/call", name="who", arguments={})
check("mcp: a call as the caller", '"address": "task/one"' in (t := r["result"]["content"][0]["text"]) and t.count('"you"') == 1 and "key" not in t)
check("mcp: made-up tools, arguments and values are errors, not crashes", all(call("main", "tools/call", name=n, arguments=a)["result"]["isError"] for n, a in
      (("set_max", {"address": "task/one", "n": 99}), ("run", {"sql": "x"}), ("send", {"to": "task/one"}), ("send", {"me": "x", "to": "task/one", "kind": "note", "text": "x"}),
       ("read", {"which": ["x"]}), ("mark", {"id": {"a": 1}, "status": "done"}))))
M2 = Mailbox(path)
check("a restart keeps it all", M2.caller(key("task/one")) == "task/one" and len(M2.who("main")) == len(M.who("main")))
os.remove(path)
print(f"\n{'FAILED' if bad else 'all passed'}")
sys.exit(bad)
