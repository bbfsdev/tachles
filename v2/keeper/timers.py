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
FIRST = {"done-check": "daily 07:00", "morning-summary": "daily 07:15"}  # when the built-in ones run, until the owner says otherwise
RUNS = 60  # recipes that timers start in a day, and reminders in a day: then the owner is asked whether it goes on
ZONE, ZONES = "Asia/Jerusalem", "/usr/share/zoneinfo"  # until the owner sets another
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WHEN = '"daily 07:00", "sun,wed 09:00", "every 30m", "every 2h" (5 minutes at least), or once: "2027-01-31 09:00"'
SCHEMA = """
CREATE TABLE IF NOT EXISTS recipes (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, description TEXT, text TEXT, timing TEXT, address TEXT, who TEXT, saved REAL);  -- a version each; no text: removed; not saved: the owner is asked
CREATE TABLE IF NOT EXISTS timers (name TEXT PRIMARY KEY, timing TEXT, text TEXT, active INTEGER DEFAULT 1, next REAL, last REAL, run INTEGER, address TEXT);  -- text: a reminder; none: the recipe of that name; run: its last message; address: the session it was set in
CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS running (address TEXT PRIMARY KEY, recipe TEXT, until REAL);  -- a session running a recipe (its timer, a task opened in its run, or said so): for the recipe's auto-approve
"""
RUN_HOURS = 3  # a run, or a task opened in one, counts as the recipe's this long after it began (a task: until it closes)


def local(t):
    return time.strftime("%a %Y-%m-%d %H:%M", time.localtime(t))


def next_time(when, now):
    """The first moment after now, in the owner's time zone."""
    when = when if when.isascii() else ""
    if m := re.fullmatch(r"every (\d{1,4}) ?([mh])", when):
        if (s := int(m[1]) * {"m": 60, "h": 3600}[m[2]]) >= 300:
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
        if "auto" not in {c["name"] for c in self.rows("SELECT name FROM pragma_table_info('recipes')")}:
            self.run("ALTER TABLE recipes ADD COLUMN auto INTEGER DEFAULT 0")  # owner, 01-02: the whole recipe approved once, on Save
        self.on_recipe = lambda i, recipe, address: None  # ask the owner whether it is saved
        self.on_remind = lambda text, words="", address="main": None  # the keeper's word in that chat; words: the assistant's, shown as a quote
        self.on_full = lambda i, text, name: None  # ask the owner whether timers go on today
        self.set_zone((self.row("SELECT value FROM settings WHERE name = 'zone'") or {"value": ZONE})["value"])
        with self.together():
            for f in sorted(glob.glob(f"{BUILT_IN}/*/SKILL.md")):
                self.built_in(*re.fullmatch(r"---\nname: (.+)\ndescription: (.+)\n---\n(.+)", open(f).read().strip(), re.S).groups())
        self.write()

    def set_zone(self, name):
        os.environ["TZ"] = self.zone = name
        time.tzset()

    def change_zone(self, name):
        """The owner's setting: timers keep their hours, there."""
        if not re.fullmatch(r"[A-Za-z][\w+-]*(/[\w+-]+)*", name) or not os.path.isfile(f"{ZONES}/{name}"):
            raise Refused(f"no time zone {name}: like Asia/Jerusalem or Europe/Paris")
        with self.together():
            self.run("INSERT OR REPLACE INTO settings VALUES ('zone', ?)", name)
            self.set_zone(name)
            for t in self.rows("SELECT * FROM timers WHERE active AND timing NOT LIKE 'every%'"):
                try:
                    at = next_time(t["timing"], time.time())
                except Refused:  # there its one time has just passed
                    at = time.time()
                self.run("UPDATE timers SET next = ? WHERE name = ?", at, t["name"])

    def built_in(self, name, description, text):
        """Put in once; an update replaces it as long as the owner didn't change or remove it."""
        old = self.version(name)
        if not old or old["who"] == "built-in" and (old["description"], old["text"]) != (description, text):
            self.run("INSERT INTO recipes (name, description, text, who, saved) VALUES (?, ?, ?, 'built-in', ?)", name, description, text, time.time())
        if not old and name in FIRST:
            self.set_timer("main", name, FIRST[name])

    def open(self, me, type, name, title, text, parent=None, **fields):
        """A task opened in a recipe's run is part of that run (its auto-approve too), for a day"""
        out = super().open(me, type, name, title, text, parent, **fields)
        if type == "task" and (r := self.row("SELECT recipe FROM running WHERE address = ? AND until > ?", me, time.time())):
            self.runs(out["address"], r["recipe"], 24)
        return out

    def runs(self, address, recipe, hours=RUN_HOURS):
        self.run("INSERT OR REPLACE INTO running (address, recipe, until) VALUES (?, ?, ?)", address, recipe, time.time() + hours * 3600)

    def running_recipe(self, address):
        """-> the recipe this session runs now, if the owner approved all of it (auto); else None"""
        r = self.row("SELECT recipe FROM running WHERE address = ? AND until > ?", address, time.time())
        v = r and self.version(r["recipe"])
        return r["recipe"] if v and v["text"] and v["auto"] else None

    def follow(self, me, name):
        """The session says it follows a recipe now (the owner asked for it by hand): its auto-approve counts for this session"""
        v = self.version(str(name))
        if not v or not v["text"]:
            raise Refused("no such recipe")
        self.runs(me, v["name"])
        return f"noted: you follow {v['name']} now" + (" (the owner approved all of it: its service questions go through unasked for 3 hours)" if v["auto"] else " (its questions are asked as usual)")

    def version(self, name):
        """The last saved one; without a text: removed."""
        return self.row("SELECT * FROM recipes WHERE name = ? AND saved ORDER BY saved DESC, id DESC", name)

    def current(self):
        return [r for n in self.rows("SELECT DISTINCT name FROM recipes WHERE saved ORDER BY name") if (r := self.version(n["name"]))["text"]]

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

    def set_timer(self, address, name, when, text=None, active=True):
        """A new one belongs to the session it is set in; changed from elsewhere, it stays there."""
        self.run("""INSERT INTO timers (address, name, timing, text, active, next) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (name) DO UPDATE SET
            timing = excluded.timing, text = excluded.text, active = excluded.active, next = excluded.next""", address, name, when, text, active, next_time(when, time.time()))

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
                    self.run("DELETE FROM timers WHERE name = ?", r["name"])
                elif r["timing"]:
                    self.set_timer("main" if self.at(r["address"])["closed"] else r["address"], r["name"], r["timing"])  # refused: its one time has passed
                self.run("UPDATE recipes SET saved = ? WHERE id = ?", time.time(), i)
        if r and yes:
            self.write()
        return r

    def due(self):
        """Every timer whose time came: a reminder goes to the owner, a recipe to its session. Missed ones (the keeper was down) once."""
        for t in self.rows("SELECT * FROM timers WHERE active AND next <= ? ORDER BY next", now := time.time()):
            try:
                again = None if t["timing"][0] == "2" else next_time(t["timing"], now)  # once: it goes when it's done
                if not self.run("UPDATE timers SET next = ? WHERE name = ? AND next = ?", now + 60, t["name"], t["next"]).rowcount:  # first: what fails below waits a minute
                    continue  # changed just now
                if self.full("reminder" if t["text"] else "timer", t["name"]):
                    if not again:
                        continue
                elif t["text"]:
                    self.remind(t, now)
                elif not self.row("SELECT 1 FROM mail WHERE id = ? AND status = 'new'", t["run"]):  # else the last one still waits for its session: one is enough
                    reads = "The owner reads your answer." if t["address"] == "main" or (a := self.at(t["address"]))["topic"] or a["app"] else "The owner has no topic open for you: send main what they should know."
                    with self.together():
                        self.restatus("done", "keeper", "id = ? AND status = 'unread'", t["run"])  # its session failed on it: this one instead
                        i = self.put("keeper", t["address"], "timer", "said", f"[timer] The recipe {t['name']} (a skill) was due {local(t['next'])}: follow it now. {reads}", "new", "keeper")
                        self.runs(t["address"], t["name"])
                        self.run("UPDATE timers SET run = ? WHERE name = ?", i, t["name"])
                        self.move(t, now, again)
                    continue
                self.move(t, now, again)
            except Exception as e:
                print(f"timer {t['name']}: {type(e).__name__}")

    def move(self, t, now, again):
        """It ran: to its next time, or gone. Not if it was changed meanwhile."""
        if again:
            self.run("UPDATE timers SET next = ?, last = ? WHERE name = ? AND next = ?", again, now, t["name"], now + 60)
        else:
            self.run("DELETE FROM timers WHERE name = ? AND next = ?", t["name"], now + 60)

    def remind(self, t, now):
        """In the chat it was set in; a hidden task's in the main chat."""
        to = t["address"] if self.at(t["address"])["topic"] else "main"
        self.on_remind("Reminder" + f" from {t['address']}" * (to != t["address"]) + f" (due {local(t['next'])})" * (now - t["next"] > 300) + ": ", t["text"], to)
        self.put("keeper", to, "reminder", "reminder", f"{local(now)}: {t['text']}", "quiet", "keeper")

    WHAT = {"timer": "recipes started by timers", "reminder": "reminders"}  # what is counted

    def full(self, what, name, most=None):
        """As many in a day as may be? The owner is asked once a day whether it goes on."""
        now, most = time.time(), most or RUNS
        if self.row("SELECT count(*) AS n FROM messages WHERE pair = ? AND time > ?", what, max(now - 86400, self.time(f"go {what}")))["n"] < most:
            return False
        if self.time(f"full {what}") < now - 86400:
            try:
                self.on_full(list(self.WHAT).index(what), f"{most} {self.WHAT[what]} in a day. Go on? Until you say so they stop, first: ", name)
                self.time(f"full {what}", now)
            except Exception as e:  # Telegram is down: asked the next time
                print(f"too many: {type(e).__name__}")
        return True

    def answer_full(self, i, yes):
        what = list(self.WHAT)[i]
        asked = self.time(f"full {what}")
        if asked and yes:
            self.time(f"go {what}", time.time())
            self.run("DELETE FROM times WHERE name = ?", f"full {what}")
        return asked

    def started(self, address):
        """The main session died in the middle of a recipe: once more. (The others: mail.py.)"""
        super().started(address)
        if address == "main":
            for m in self.rows("SELECT id, text, (SELECT count(*) FROM statuses WHERE message = mail.id AND status = 'new') AS tries FROM mail WHERE recipient = 'main' AND kind = 'said' AND status = 'taken'"):
                self.status(m["id"], "new" if m["tries"] < 2 else "done", "keeper")
                if m["tries"] >= 2:
                    self.on_remind("Cut off twice, so it is skipped: ", m["text"])

    def close(self, me, address, how="done", why="", met=None):
        out = super().close(me, address, how, why, met)
        with self.together():
            gone = self.rows("SELECT name FROM timers WHERE address = ?", address)
            self.run("DELETE FROM timers WHERE address = ?", address)
        if gone:
            try:
                self.on_remind(f"{address} is closed, so its timers stopped: ", ", ".join(t["name"] for t in gone))
            except Exception as e:  # Telegram's answer
                print(f"timers: {type(e).__name__}")
        return out

    def said(self, address):
        text = super().said(address)
        return self.with_reminders(text, address) if self.owner_asks(address) else text

    def with_reminders(self, text, address="main"):
        """The owner's words, then the reminders they got there since the last ones: they may be about one."""
        if not text or text.startswith("/"):
            return text
        with self.together():
            got = self.rows("SELECT * FROM mail WHERE recipient = ? AND kind = 'reminder' AND status = 'quiet' ORDER BY id", address)
            self.restatus("done", address, "recipient = ? AND kind = 'reminder' AND status = 'quiet'", address)
        return text + "\n" * bool(got) + "".join(f"\n[keeper] Before this they got a reminder, {m['text']}" for m in got[-10:])

    # --- the sessions' tools

    def may_set(self, me):
        if me != "main" and not self.owner_asks(me):
            raise Refused("only while you answer the owner's own words in your topic; otherwise tell main")

    def recipes(self, me, which=None):
        if which is None:
            timers = {t["name"]: t for t in self.rows("SELECT * FROM timers WHERE text IS NULL")}
            return [{"name": r["name"], "description": r["description"], "by": r["who"], **({"auto": True} if r["auto"] else {}), **({"when": t["timing"] + ("" if t["active"] else " (off)"), "in": t["address"]} if (t := timers.get(r["name"])) else {})} for r in self.current()]
        if not (r := self.version(str(which)) or self.row("SELECT * FROM recipes WHERE id = ? AND saved", str(which))):
            raise Refused("no such recipe or version")
        return {"name": r["name"], "description": r["description"], "text": r["text"], "versions": [
            {"version": v["id"], "saved": local(v["saved"]), "by": v["who"], **({} if v["text"] else {"removed": True})} for v in self.rows("SELECT * FROM recipes WHERE name = ? AND saved ORDER BY saved DESC, id DESC", r["name"])]}

    def recipe(self, me, name, description="", text="", when="", auto=False):
        self.may_set(me)
        name, description, text, old = str(name), " ".join(str(description).split()), str(text).strip(), (self.version(str(name)) or {}).get("text")
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) or len(name) > 64:
            raise Refused("name: small letters, digits and -, up to 64")
        if not text and not old:
            raise Refused(f"no recipe {name}; a new one needs a text")
        if text and not 0 < len(description) <= 300:
            raise Refused("description: what it does and when to use it, up to 300 characters")
        if "!`" in text or "```!" in text:  # Claude would run it while reading the skill
            raise Refused("text: no !` and no ```!")
        if odd := {c for c in description + text if unicodedata.category(c) in ("Cc", "Cf", "Co", "Cn", "Cs") and c not in "\n\t\u200d\u200e\u200f"
                   or c in "\u115f\u1160\u2800\u3164\uffa0" or "\ufe00" <= c <= "\ufe0e" or "\U000e0100" <= c <= "\U000e01ef"}:
            raise Refused(f"characters the owner can't see: {', '.join(f'U+{ord(c):04X}' for c in sorted(odd)[:5])}")
        self.reminder_named(name)
        if when := str(when) if text else "":
            next_time(when, time.time())
        with self.together():
            self.shown(me, f"recipe {name}?")
            i = self.run("INSERT INTO recipes (name, description, text, timing, address, who, auto) VALUES (?, ?, ?, ?, ?, 'owner', ?)", name, description, text or None, when, me, int(bool(auto) and bool(text))).lastrowid
        try:
            self.on_recipe(i, {"name": name, "description": description, "text": text, "when": when or (self.row("SELECT timing FROM timers WHERE name = ? AND active", name) or {}).get("timing"), "old": bool(old), "auto": bool(auto) and bool(text)}, me)
        except Exception as e:  # Telegram's answer
            self.run("DELETE FROM recipes WHERE id = ?", i)
            raise Refused(f"the owner couldn't be asked: {type(e).__name__}")
        if self.on_there(me):  # owner, 01-02: recipes from anywhere; the keeper's buttons stay in Telegram too
            yes = "Save" if text else "Remove"
            return (f"The owner is in claude.ai: ask them there with AskUserQuestion (header \"Recipe\"): {'change the' if old else 'a new'} recipe {name}" + (f": {description}; runs {when or 'when asked'}" + ("; AUTO-APPROVE: everything its runs do goes through unasked (keys and sign-ins still ask)" if auto else "") if text else ": remove it")
                    + f"; options {yes}, No. The text is in Telegram as a 🔒 Keeper message with the same buttons. If they choose {yes}, call the mailbox tool approve with token 'recipe-{i}'. Nothing changes until one of them is chosen.")
        return "The owner sees it in Telegram, as a 🔒 Keeper message with Save / No buttons (Remove / No to remove it): tell them to look there. Nothing changes until they tap; you aren't told: recipes shows it. Don't repeat the text."

    def timers(self, me):
        return {"now": local(time.time()), "time_zone": self.zone, "timers": [
            {"name": t["name"], "when": t["timing"], "in": t["address"], **({"reminder": t["text"]} if t["text"] else {"recipe": t["name"]}), **({"next": local(t["next"])} if t["active"] else {"off": True}), **({"last": local(t["last"])} if t["last"] else {})}
            for t in self.rows("SELECT * FROM timers ORDER BY active DESC, next")]}

    def timer(self, me, name, when=None, text=None, on=True):
        self.may_set(me)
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
                if bool(text) == bool((self.version(name) or {}).get("text")):
                    raise Refused(f"{name} is a recipe: another name for the reminder" if text else f"no recipe {name}: a reminder needs a text, a recipe is saved first (its when starts its timer)")
                if not old and self.row("SELECT count(*) AS n FROM timers")["n"] >= 100:
                    raise Refused("100 timers: remove some first")
                if on or when != old["timing"]:
                    self.set_timer(me, name, when, text, on)
                else:
                    self.run("UPDATE timers SET active = 0 WHERE name = ?", name)
                said = f"{when}, next {local(self.row('SELECT next FROM timers WHERE name = ?', name)['next'])}" if on else "off"
            self.shown(me, f"timer {name}: {said}")
        try:
            self.on_remind(f"Timer {said}: ", name + f": {text}" * bool(text), me)
        except Exception as e:  # Telegram's answer
            return f"{name}: {said}. The keeper couldn't tell the owner ({type(e).__name__}): you do."
        return f"{name}: {said}. The keeper told the owner so in the chat: don't repeat it."


WHO = "Only when the owner asks, in their own words, in this chat."
TOOLS += [
    tool("timers", "The time now where the owner lives, their reminders, and which recipes run when and in which session. Look here before you set a time."),
    tool("timer", f"{WHO} A reminder: a name, when and text; the keeper sends the text here by itself, without you. A recipe's time: the recipe's name and when; it runs in this session. An empty when removes it; on false stops it until on true. A changed one stays in its session: to move it, remove it and set it again.", ("name",),
         name={**TEXT, "description": "a few words; for a recipe exactly its name"}, when={**TEXT, "description": f"in the owner's time: {WHEN}"}, text={**TEXT, "description": "a reminder's words, to the owner"}, on={"type": "boolean"}),
    tool("recipes", "The owner's recipes (you have them as skills) and when they run; a name: its text and versions; a version's number: that one.", which={"type": ["string", "integer"]}),
    tool("recipe", f"{WHO} A new recipe, a change (all of it again) or, with an empty text, its removal. The owner is asked (Save / No): its answer says where.", ("name",),
         name={**TEXT, "description": "short-name-like-this"}, description={**TEXT, "description": "what it does and when to use it"}, text={**TEXT, "description": "what to do, in plain words and steps"},
         when={**TEXT, "description": f"if it runs by itself, in this session: {WHEN}; empty: when asked, or as it is now"},
         auto={"type": "boolean", "description": "only when the owner asks for it: approve all of the recipe at once, so what its runs do goes through unasked"}),
    tool("follow", "You follow a recipe now because the owner asked for it by hand (not by its timer): if they approved all of it, its service questions go through unasked.", ("name",), name=TEXT),
]
