"""Recipes (what to do, in words: standard skills) and timers (when), in the keeper's SQLite. No AI. A recipe is saved only by
the owner's tap; every version stays. The current ones are written as <name>/SKILL.md to a folder every AI reads and none can write."""
import glob
import json
import os
import re
import shutil
import time
import unicodedata

from mail import TEXT, TOOLS, Mailbox, Refused, tool

DIR = os.environ.get("RECIPES", "/recipes")
BUILT_IN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "recipes")
FIRST = {"morning-summary": "daily 07:00"}  # when the built-in ones run, until the owner says otherwise
RUNS = int(os.environ.get("TIMER_RUNS", "60"))  # AI runs a day that timers may start
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WHEN = '"daily 07:00", "sun,wed 09:00", "every 30m", "every 2h" (30 minutes at least), or once: "2027-01-31 09:00"'
SCHEMA = """
CREATE TABLE IF NOT EXISTS recipes (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, description TEXT, text TEXT, timing TEXT, who TEXT, saved REAL);  -- a version each; no text: removed; not saved: the owner is asked
CREATE TABLE IF NOT EXISTS timers (name TEXT PRIMARY KEY, timing TEXT, text TEXT, active INTEGER DEFAULT 1, next REAL, last REAL, run INTEGER);  -- text: a reminder; none: the recipe of that name; run: its last message
"""


def local(t):
    return time.strftime("%a %Y-%m-%d %H:%M", time.localtime(t))


def next_time(when, now):
    """The first moment after now, in the owner's time zone (TZ)."""
    if not when.isascii():
        raise Refused(f"when: {WHEN}")
    if m := re.fullmatch(r"every (\d{1,4}) ?([mh])", when):
        if (s := int(m[1]) * {"m": 60, "h": 3600}[m[2]]) >= 1800:
            return now + s
    elif m := re.fullmatch(rf"(daily|(?:{'|'.join(DAYS)})(?:,(?:{'|'.join(DAYS)}))*) ([01]\d|2[0-3]):([0-5]\d)", when):
        d = time.localtime(now)
        for i in range(8):
            t = time.mktime((d.tm_year, d.tm_mon, d.tm_mday + i, int(m[2]), int(m[3]), 0, 0, 0, -1))
            if t > now and (m[1] == "daily" or DAYS[time.localtime(t).tm_wday] in m[1].split(",")):
                return t
    else:
        try:
            t = time.mktime((*time.strptime(when, "%Y-%m-%d %H:%M")[:8], -1))
        except (ValueError, OverflowError):
            raise Refused(f"when: {WHEN}") from None
        if t > now:
            return t
        raise Refused(f"when: {when} has passed, it is {local(now)}")
    raise Refused(f"when: {WHEN}")


class Assistant(Mailbox):
    def __init__(self, path):
        super().__init__(path)
        self.db.executescript(SCHEMA)
        self.on_recipe = lambda i, recipe: None  # ask the owner whether it is saved
        self.on_remind = lambda text, words="": None  # the keeper's word in the main chat; words: the assistant's, shown as a quote
        with self.together():
            for f in sorted(glob.glob(f"{BUILT_IN}/*/SKILL.md")):
                self.built_in(*re.fullmatch(r"---\nname: (.+)\ndescription: (.+)\n---\n(.+)", open(f).read().strip(), re.S).groups())
        self.write()

    def built_in(self, name, description, text):
        """Put in once; an update replaces it as long as the owner didn't change or remove it."""
        old = self.row("SELECT * FROM recipes WHERE name = ? AND saved ORDER BY saved DESC, id DESC", name)
        if not old or old["who"] == "built-in" and (old["description"], old["text"]) != (description, text):
            self.run("INSERT INTO recipes (name, description, text, who, saved) VALUES (?, ?, ?, 'built-in', ?)", name, description, text, time.time())
        if not old and name in FIRST:
            self.set_timer(name, FIRST[name])

    def current(self, name=None):
        return self.rows("""SELECT * FROM recipes AS r WHERE text IS NOT NULL AND ifnull(?, name) = name AND
            id = (SELECT id FROM recipes WHERE name = r.name AND saved ORDER BY saved DESC, id DESC LIMIT 1) ORDER BY name""", name)

    def write(self):
        with self.lock:
            now = {r["name"]: r for r in self.current()}
            for name, r in now.items():
                os.makedirs(d := f"{DIR}/{name}", exist_ok=True)
                new = f"---\nname: {name}\ndescription: {json.dumps(r['description'], ensure_ascii=False)}\n---\n{r['text']}\n"
                if os.path.exists(f"{d}/SKILL.md") and open(f"{d}/SKILL.md").read() == new:
                    continue  # a new file makes every session load again
                with open(f"{d}/.new", "w") as f:
                    f.write(new)
                os.chmod(d, 0o755), os.chmod(f"{d}/.new", 0o644)  # the AI's side reads it
                os.replace(f"{d}/.new", f"{d}/SKILL.md")
            for name in set(os.listdir(DIR)) - set(now):
                shutil.rmtree(f"{DIR}/{name}")

    def set_timer(self, name, when, text=None, active=True):
        self.run("INSERT OR REPLACE INTO timers (name, timing, text, active, next) VALUES (?, ?, ?, ?, ?)", name, when, text, active, next_time(when, time.time()))

    def reminder_named(self, name):
        if self.row("SELECT 1 FROM timers WHERE name = ? AND text IS NOT NULL", name):
            raise Refused(f"a reminder is called {name}: another name, or remove it first")

    # --- the keeper's side

    def answer_recipe(self, i, yes):
        """The owner's tap -> was it still a question?"""
        with self.together():
            r = self.row("SELECT * FROM recipes WHERE id = ? AND saved IS NULL", i)
            if r and not yes:
                self.run("DELETE FROM recipes WHERE id = ?", i)
            elif r:
                self.reminder_named(r["name"])
                if r["text"] is None:
                    self.run("DELETE FROM timers WHERE name = ? AND text IS NULL", r["name"])
                elif r["timing"]:
                    self.set_timer(r["name"], r["timing"])  # refused: its one time has passed
                self.run("UPDATE recipes SET saved = ? WHERE id = ?", time.time(), i)
        if r and yes:
            self.write()
        return r

    def due(self):
        """Every timer whose time came: a reminder goes to the owner, a recipe to the main session. Missed ones (the keeper was down) once."""
        for t in self.rows("SELECT * FROM timers WHERE active AND next <= ? ORDER BY next", now := time.time()):
            try:
                again = None if t["timing"][0] == "2" else next_time(t["timing"], now)  # once: it goes when it's done
                if not self.run("UPDATE timers SET next = ? WHERE name = ? AND next = ?", now + 60, t["name"], t["next"]).rowcount:  # first: what fails below waits a minute
                    continue  # changed just now
                if t["text"]:
                    self.on_remind("Reminder" + f" (due {local(t['next'])})" * (now - t["next"] > 300) + ": ", t["text"])
                    self.put("keeper", "main", "keeper", "reminder", f"{local(now)}: {t['text']}", "quiet", "keeper")
                elif not self.start(t) and not again:
                    continue
                if again:
                    self.run("UPDATE timers SET next = ?, last = ? WHERE name = ? AND next = ?", again, now, t["name"], now + 60)
                else:
                    self.run("DELETE FROM timers WHERE name = ? AND next = ?", t["name"], now + 60)
            except Exception as e:
                print(f"timer {t['name']}: {type(e).__name__}")

    def start(self, t):
        """-> is the recipe's run on its way to the main session?"""
        if self.row("SELECT 1 FROM mail WHERE id = ? AND status = 'new'", t["run"]):
            return True  # the last one still waits for the assistant: one is enough
        if self.row("SELECT count(*) AS n FROM messages WHERE pair = 'timer' AND time > ?", time.time() - 86400)["n"] >= RUNS:
            if self.time("runs") < time.time() - 86400:
                self.on_remind(f"Timers started the assistant {RUNS} times in a day, the most they may. Until there is room again, recipes are skipped: {t['name']} is the first.")
                self.time("runs", time.time())
            return False
        i = self.put("keeper", "main", "timer", "said", f"[timer] The recipe {t['name']} (a skill) was due {local(t['next'])}: follow it now. The owner reads your answer.", "new", "keeper")
        self.run("UPDATE timers SET run = ? WHERE name = ?", i, t["name"])
        return True

    def started(self, address):
        """The main session died in the middle of a recipe: once more."""
        super().started(address)
        if address == "main":
            for m in self.rows("SELECT id, (SELECT count(*) FROM statuses WHERE message = mail.id AND status = 'new') AS tries FROM mail WHERE recipient = 'main' AND kind = 'said' AND status = 'taken'"):
                self.status(m["id"], "new" if m["tries"] < 2 else "done", "keeper")

    def with_reminders(self, text):
        """The owner's words to main, after the reminders they got since: they may be about one."""
        if text.startswith("/"):
            return text
        with self.together():
            got = self.rows("SELECT * FROM mail WHERE recipient = 'main' AND kind = 'reminder' AND status = 'quiet' ORDER BY id")
            self.restatus("done", "main", "recipient = 'main' AND kind = 'reminder' AND status = 'quiet'")
        return "".join(f"[keeper] The owner got a reminder, {m['text']}\n" for m in got[-10:]) + "\n" * bool(got) + text

    # --- the main session's tools

    def main_only(self, me):
        if me != "main":
            raise Refused("only the main chat's session, when the owner asks: write to main")

    def recipes(self, me, which=None):
        self.main_only(me)
        if which is None:
            timers = {t["name"]: t for t in self.rows("SELECT * FROM timers WHERE text IS NULL")}
            return [{"name": r["name"], "description": r["description"], "by": r["who"], **({"when": t["timing"] + ("" if t["active"] else " (off)")} if (t := timers.get(r["name"])) else {})} for r in self.current()]
        if str(which).isdigit():
            found = self.rows("SELECT * FROM recipes WHERE id = ? AND saved", which)
        else:
            found = self.current(which)
        if not found:
            raise Refused("no such recipe or version")
        r = found[0]
        return {"name": r["name"], "description": r["description"], "text": r["text"], "versions": [
            {"version": v["id"], "saved": local(v["saved"]), "by": v["who"], **({} if v["text"] else {"removed": True})} for v in self.rows("SELECT * FROM recipes WHERE name = ? AND saved ORDER BY saved DESC, id DESC", r["name"])]}

    def recipe(self, me, name, description="", text="", when=""):
        self.main_only(me)
        name, description, text = str(name), " ".join(str(description).split()), str(text).strip()
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) or len(name) > 64:
            raise Refused("name: small letters, digits and -, up to 64")
        if not text and not self.current(name):
            raise Refused(f"no recipe {name}; a new one needs a text")
        if text and not (0 < len(description) <= 300 and len(text) <= 3000):  # the owner sees all of it in one message
            raise Refused("description: what it does and when to use it, up to 300 characters; text: up to 3000")
        if "!`" in text or "```!" in text:  # Claude would run it while reading the skill
            raise Refused("text: no !` and no ```!")
        if odd := {c for c in description + text if unicodedata.category(c) in ("Cc", "Cf", "Co", "Cn", "Cs") and c not in "\n\t\u200d\u200e\u200f"}:
            raise Refused(f"characters the owner can't see: {', '.join(f'U+{ord(c):04X}' for c in sorted(odd)[:5])}")
        self.reminder_named(name)
        if when := str(when) if text else "":
            next_time(when, time.time())
        with self.together():
            self.shown(me, f"recipe {name}?")
            i = self.run("INSERT INTO recipes (name, description, text, timing, who) VALUES (?, ?, ?, ?, 'owner')", name, description, text or None, when).lastrowid
        try:
            self.on_recipe(i, {"name": name, "description": description, "text": text, "when": when or (self.row("SELECT timing FROM timers WHERE name = ? AND active", name) or {}).get("timing"), "old": bool(self.current(name))})
        except Exception as e:  # Telegram's answer
            self.run("DELETE FROM recipes WHERE id = ?", i)
            raise Refused(f"the owner couldn't be asked: {type(e).__name__}")
        return "The owner sees it here in the chat, with Save / No buttons (Remove / No to remove it). Nothing changes until they tap; you aren't told: recipes shows it. Don't repeat the text."

    def timers(self, me):
        self.main_only(me)
        return {"now": local(time.time()), "time_zone": os.environ.get("TZ", "UTC"), "timers": [
            {"name": t["name"], "when": t["timing"], **({"reminder": t["text"]} if t["text"] else {"recipe": t["name"]}), **({"next": local(t["next"])} if t["active"] else {"off": True}), **({"last": local(t["last"])} if t["last"] else {})}
            for t in self.rows("SELECT * FROM timers ORDER BY active DESC, next")]}

    def timer(self, me, name, when=None, text=None, on=True):
        self.main_only(me)
        name, when, text = str(name), when if when is None else str(when), text and " ".join(str(text).split())  # one line: it can't look like someone else's words
        with self.together():
            old = self.row("SELECT * FROM timers WHERE name = ?", name)
            if not old and (when == "" or not on):
                raise Refused(f"no timer {name}: see timers")
            if when == "":
                self.run("DELETE FROM timers WHERE name = ?", name)
                said = "removed"
            else:
                when, text = when or old and old["timing"], text or old and old["text"]
                if not when or not re.fullmatch(r"[^\W_][\w -]{0,63}", name) or len(text or "") > 500:
                    raise Refused("a new timer needs a name (up to 64 letters, digits, spaces) and when; a reminder's text: up to 500 characters")
                if bool(text) == bool(self.current(name)):
                    raise Refused(f"{name} is a recipe: another name for the reminder" if text else f"no recipe {name}: a reminder needs a text, a recipe is saved first (its when starts its timer)")
                if not old and self.row("SELECT count(*) AS n FROM timers")["n"] >= 100:
                    raise Refused("100 timers: remove some first")
                if on or when != old["timing"]:
                    self.set_timer(name, when, text, on)
                else:
                    self.run("UPDATE timers SET active = 0 WHERE name = ?", name)
                said = f"{when}, next {local(self.row('SELECT next FROM timers WHERE name = ?', name)['next'])}" if on else "off"
            self.shown(me, f"timer {name}: {said}")
        try:
            self.on_remind(f"Timer {name}: {said}" + ". " * bool(text), text or "")
        except Exception as e:  # Telegram's answer: it's in timers all the same
            print(f"timer {name}: {type(e).__name__}")
        return f"{name}: {said}. The keeper told the owner so in the chat: don't repeat it."


if not os.path.exists(f"/usr/share/zoneinfo/{os.environ.get('TZ', 'UTC')}"):
    print(f"timers: no time zone {os.environ['TZ']}, it counts as UTC")

TOOLS += [
    tool("timers", "Main only. The time now where the owner lives, their reminders, and which recipes run when. Look here before you set a time."),
    tool("timer", "Main only, when the owner asks. A reminder: a name, when and text; the keeper sends the text by itself, without you. A recipe's time: the recipe's name and when. An empty when removes it; on false stops it until on true.", ("name",),
         name={**TEXT, "description": "a few words; for a recipe exactly its name"}, when={**TEXT, "description": f"in the owner's time: {WHEN}"}, text={**TEXT, "description": "a reminder's words, to the owner"}, on={"type": "boolean"}),
    tool("recipes", "Main only. The owner's recipes (you have them as skills) and when they run; a name: its text and versions; a version's number: that one.", which={"type": ["string", "integer"]}),
    tool("recipe", "Main only, and only when the owner asks for it in their own words: a new recipe, a change (all of it again) or, with an empty text, its removal. The owner sees it with Save / No buttons.", ("name",),
         name={**TEXT, "description": "short-name-like-this"}, description={**TEXT, "description": "what it does and when to use it"}, text={**TEXT, "description": "what to do, in plain words and steps"},
         when={**TEXT, "description": f"if it runs by itself: {WHEN}; empty: when asked, or as it is now"}),
]
