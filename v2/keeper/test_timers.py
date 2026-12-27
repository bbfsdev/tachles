"""Offline test of timers.py. Run: python3 keeper/test_timers.py"""
import json
import os
import sys
import tempfile
import time

os.environ.update(TZ="Asia/Jerusalem", RECIPES=(DIR := tempfile.mkdtemp()))
time.tzset()
import timers
from mail import Refused
from timers import Assistant, local, next_time

bad, real, clock = 0, time.mktime, [0]
timers.time.time = lambda: clock.__setitem__(0, clock[0] + 0.001) or clock[0]
at = lambda s: real((*time.strptime(s, "%Y-%m-%d %H:%M")[:8], -1))
clock[0] = at("2026-12-27 12:00")  # a Sunday


def check(name, ok):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", name)


def refused(f, *a, **k):
    try:
        f(*a, **k)
    except Refused as e:
        return str(e)


nxt = lambda when, now="2026-12-27 12:00": local(next_time(when, at(now)))
check("daily: today if still ahead, else tomorrow", nxt("daily 13:00") == "Sun 2026-12-27 13:00" and nxt("daily 12:00") == "Mon 2026-12-28 12:00")
check("days of the week, over the new year", nxt("wed,sun 09:00") == "Wed 2026-12-30 09:00" and nxt("sun 09:00") == "Sun 2027-01-03 09:00")
check("the clock changes: still 09:00 there", nxt("daily 09:00", "2027-03-25 12:00") == "Fri 2027-03-26 09:00" and at("2027-03-26 09:00") - at("2027-03-25 09:00") == 23 * 3600)
check("every: 5 minutes at least", nxt("every 5m") == "Sun 2026-12-27 12:05" and nxt("every 2h") == "Sun 2026-12-27 14:00" and refused(next_time, "every 4m", 0) and refused(next_time, "every 0h", 0))
check("once: not in the past, not made up", nxt("2027-01-31 09:00") == "Sun 2027-01-31 09:00" and "passed" in refused(next_time, "2026-12-27 11:00", at("2026-12-27 12:00")) and all(
    refused(next_time, w, 0) for w in ("2027-02-30 09:00", "tomorrow", "daily 25:00", "", "daily 7:00", "sun,xyz 09:00", "every 5m; x")))

path = tempfile.mktemp()
M, reminded, asked = Assistant(path), [], []
M.on_remind, M.on_recipe = reminded.append, lambda i, r: asked.append((i, r))
skill = lambda n: open(f"{DIR}/{n}/SKILL.md").read()
M.owner_spoke()
check("the morning summary is there from the start, daily", M.timers("main")["timers"][0]["next"] == "Mon 2026-12-28 07:00" and M.recipes("main")[0]["when"] == "daily 07:00" and skill("morning-summary").startswith('---\nname: morning-summary\ndescription: "The owner'))
check("... and what the AI reads can be read by it, not changed", os.stat(f"{DIR}/morning-summary").st_mode & 0o777 == 0o755 and os.stat(f"{DIR}/morning-summary/SKILL.md").st_mode & 0o777 == 0o644)

M.open("main", "task", "one", "One", "x")
check("only main has these", all(refused(f, "main/one", *a) for f, a in ((M.timers, ()), (M.timer, ("x", "daily 09:00", "x")), (M.recipes, ()), (M.recipe, ("x", "x", "x")))))
M.recipe("main", "weekly", 'What I "wait" for', "List what I wait for.", "sun 09:00")
check("a new recipe waits for the owner's tap", asked[-1][1]["when"] == "sun 09:00" and not os.path.exists(f"{DIR}/weekly") and len(M.recipes("main")) == 1 and len(M.timers("main")["timers"]) == 1 and refused(M.timer, "main", "weekly", "daily 09:00"))
i = asked[-1][0]
check("Save: the skill and its timer; a second tap is too late", M.answer_recipe(i, True) and json.loads(skill("weekly").split("description: ")[1].split("\n")[0]) == 'What I "wait" for' and M.timers("main")["timers"][1]["recipe"] == "weekly" and not M.answer_recipe(i, True))
M.recipe("main", "weekly", "Other", "Second text."); M.answer_recipe(asked[-1][0], False)
check("No: nothing changes", "List what" in skill("weekly") and M.recipes("main", "weekly")["text"] == "List what I wait for.")
M.recipe("main", "weekly", "Other", "Second text."); M.answer_recipe(asked[-1][0], True)
v = M.recipes("main", "weekly")
check("a change: the old version stays, its time too", "Second text." in skill("weekly") and len(v["versions"]) == 2 and M.recipes("main", v["versions"][1]["version"])["text"] == "List what I wait for." and M.recipes("main")[1]["when"] == "sun 09:00")
check("no commands that run by themselves, no bad names, nothing too long", all(refused(M.recipe, "main", *a) for a in (("x", "d", "see !`rm x`"), ("x", "d", "```!\nls\n```"), ("../x", "d", "t"), ("x", "", "t"), ("x", "d", "t" * 3001), ("x", "d", "t", "sometimes"), ("nothere", "", ""))))
M.recipe("main", "once", "d", "t", "2026-12-27 12:01"); clock[0] = at("2026-12-27 12:02")
check("saved after its one time: refused, still a question", "passed" in refused(M.answer_recipe, asked[-1][0], True) and not os.path.exists(f"{DIR}/once") and M.answer_recipe(asked[-1][0], False))

M.owner_spoke()
M.timer("main", "call dana", "2026-12-27 13:00", "Call Dana")
check("a reminder's name isn't a recipe's, and the other way", refused(M.timer, "main", "weekly", "daily 09:00", "x") and M.timer("main", "dana", "daily 23:00", "x") and refused(M.recipe, "main", "dana", "d", "t") and M.timer("main", "dana", "") == "removed" and refused(M.timer, "main", "dana", ""))
M.due(); check("not before its time", not reminded)
clock[0] = at("2026-12-27 13:00")
M.on_remind = lambda t: 1 / 0
M.due(); check("one that couldn't be sent stays", len(M.timers("main")["timers"]) == 3)
M.on_remind = reminded.append
M.due(); M.due()
check("a reminder: once, word for word, no AI", reminded == ["Reminder: Call Dana"] and M.said("main") == "" and M.news("main") == "" and len(M.timers("main")["timers"]) == 2)
check("the owner's next words come with it, once; a /command alone", M.with_reminders("/model x") == "/model x" and M.with_reminders("done") == "[keeper] The owner got a reminder, Sun 2026-12-27 13:00: Call Dana\n\ndone" and M.with_reminders("hi") == "hi")
M.timer("main", "water", "every 5m", "Drink"); M.timer("main", "water", on=False); clock[0] += 3600; M.due()
check("off: silent; on again: from now", len(reminded) == 1 and M.timer("main", "water", on=True)["next"] == local(clock[0] + 300) and M.timer("main", "water", "") == "removed")

clock[0] = at("2026-12-30 10:00"); M.due()
said = M.said("main")
check("missed days: the recipe runs once, and is told it's late", said.startswith("[timer] It is Wed 2026-12-30 10:00 (due Mon 2026-12-28 07:00). Follow the recipe morning-summary") and M.said("main") == "" and M.recipes("main") and local(M.row("SELECT next FROM timers WHERE name = 'morning-summary'")["next"]) == "Thu 2026-12-31 07:00")
M.turn("main", False)
M.timer("main", "weekly", "every 5m"); n = 0
for _ in range(3):
    clock[0] += 301; M.due()
while M.said("main"): n += 1
check("the assistant is away: one waits, not one per time", n == 1)
timers.RUNS = 3; said = 0
for _ in range(5):
    clock[0] += 301; M.due(); said += bool(M.said("main"))
check("a day's limit of AI runs; the owner is told once", said == 1 and len(reminded) == 2 and "3 times in a day" in reminded[-1])
M.owner_spoke(); M.recipe("main", "weekly"); M.answer_recipe(asked[-1][0], True)
check("removed: its skill and timer go, its versions stay", not os.path.exists(f"{DIR}/weekly") and [r["name"] for r in M.recipes("main")] == ["morning-summary"] and len(M.timers("main")["timers"]) == 1 and M.row("SELECT count(*) AS n FROM recipes WHERE name = 'weekly'")["n"] == 3)

os.makedirs(f"{DIR}/stray"); M.run("UPDATE recipes SET text = 'old one' WHERE who = 'built-in'"); M.timer("main", "morning-summary", "daily 08:00")
M = Assistant(path); check("an update brings its new built-in recipe, not its time; strays go", "old one" not in skill("morning-summary") and M.timers("main")["timers"][0]["when"] == "daily 08:00" and not os.path.exists(f"{DIR}/stray"))
M.on_recipe = lambda i, r: asked.append((i, r)); M.owner_spoke()
M.recipe("main", "morning-summary", "Mine", "My own."); M.answer_recipe(asked[-1][0], True); M = Assistant(path)
check("... but never over the owner's own", "My own." in skill("morning-summary"))
M.on_recipe = lambda i, r: asked.append((i, r))
M.recipe("main", "morning-summary"); M.answer_recipe(asked[-1][0], True); M = Assistant(path)
check("... nor back after they removed it", M.recipes("main") == [] and M.timers("main")["timers"] == [] and os.listdir(DIR) == [])
call = lambda **p: M.mcp("main", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": p}))["result"]
check("mcp: wrong types are errors, not crashes", not call(name="timers", arguments={})["isError"] and all(call(name=n, arguments=a)["isError"] for n, a in (("timer", {"name": "x", "when": 5, "text": "x"}), ("timer", {"name": ["x"]}), ("timer", {"name": "x", "when": {"a": 1}, "text": "x"}), ("recipes", {"which": {"a": 1}}), ("recipe", {"name": 5}))))
os.remove(path)
print(f"\n{'FAILED' if bad else 'all passed'}")
sys.exit(bad)
