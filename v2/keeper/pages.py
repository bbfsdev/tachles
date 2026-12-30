"""The owner's pages at claude.ai, private to them. The keeper makes them, without AI: a page that stays (pages/<name>.html) and,
beside it, the data that changes (JSON). Only an AI's session can put them there: the publisher (bot/publish.js), a throwaway
one with nothing but these files, started when something changed."""
import hashlib
import json
import os
import re
import secrets
import time

import hours
from events import Events

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pages")
GAP = int(os.environ.get("PAGES_SECONDS", "900"))  # between updates of a page, at least; 0: no pages
CLOSED = 1000  # the last ones, on the board
PUBLISHER = ".publisher"  # no session of the mailbox can have this name
SCHEMA = """
CREATE TABLE IF NOT EXISTS pages (name TEXT PRIMARY KEY, slug TEXT, version TEXT, link TEXT, sent TEXT DEFAULT '{}');  -- sent: file -> its hash, as it is there now
"""


def clock(t, form="%m-%d %H:%M"):
    return time.strftime(form, time.localtime(t))


def lines(d):
    """JSON, a line for each of a list's: the publisher's AI reads it by lines."""
    return "[" + ",\n".join(json.dumps(x, ensure_ascii=False) for x in d) + "]" if isinstance(d, list) else json.dumps(d, ensure_ascii=False, indent=0)


class Pages(Events):
    def __init__(self, path):
        super().__init__(path)
        self.db.executescript(SCHEMA)
        if not self.row("SELECT 1 FROM sqlite_master WHERE name = 'points'"):  # the first time: what the mailbox knows
            self.db.executescript(hours.SCHEMA + "INSERT INTO points SELECT time, recipient, NULL, 'spoke', NULL FROM messages WHERE sender = 'owner' AND kind = 'said' ORDER BY id;")
        self.publisher = secrets.token_urlsafe(32)  # its key: opens nothing but the page that waits
        self.can_publish, self.look, self.given = False, 0, None  # the bot said it knows how; when to look again whether something changed; what the publisher has now
        self.on_page = lambda title, link: None  # a new page: tell the owner
        self.bot_name = lambda: ""  # for the links back to the assistant's chat

    PAGES = {"board": ("Task board", GAP), "hours": ("Hours", GAP * 4)}  # the hours change all the time the owner works

    def point(self, address, kind="spoke"):
        self.run("INSERT INTO points VALUES (?, ?, NULL, ?, NULL)", time.time(), address, kind)

    def owner_spoke(self, address=None):
        super().owner_spoke(address)
        self.point(address or "main")

    def turn(self, address, on, well=True):
        busy = self.at(address)["busy"]
        super().turn(address, on, well)
        if busy and not on and (p := self.row("SELECT * FROM points WHERE task = ? ORDER BY time DESC", address)) and p["kind"] == "spoke" and time.time() - p["time"] <= hours.ANSWER * 60:
            self.point(address, "answer")

    def hours(self):
        """A file for each week: those that ended don't change, so they aren't sent again."""
        by = hours.weeks(self.rows("SELECT * FROM points ORDER BY time"))
        return {"weeks.json": {"weeks": list(by), "mark": hours.MARK and hours.MARK[5]}, **{f"{w}.json": rows for w, rows in by.items()}}

    def board(self):
        short = lambda d: {k: v for k, v in d.items() if v is not None}
        tasks = [short({"id": a["address"], "title": a["title"], "pri": a["pri"] or "P2", "status": a["status"] or "new", "size": a["size"], "done": a["done_when"], "since": a["since"], "asker": a["asker"],
                  "blocked": a["blocked_by"], "source": a["source"], "app": a["app"], "topic": bool(a["topic"]) or None,
                  "updates": [f"{clock(u['time'])} {u['who']}: {u['text'][:300]}" for u in self.rows("SELECT * FROM (SELECT * FROM updates WHERE address = ? ORDER BY id DESC LIMIT 3) ORDER BY id", a["address"])]})
                 for a in self.rows("""SELECT * FROM addresses WHERE type = 'task' AND closed IS NULL ORDER BY ifnull(pri, 'P2'), ifnull("order", 999) + 0, since, address""")]
        closed = [{"id": a["address"], "title": a["title"], "closed": clock(a["closed"], "%Y-%m-%d"), "why": (a["ended"] or "done")[:200]}
                  for a in self.rows("SELECT * FROM addresses WHERE type = 'task' AND closed ORDER BY closed DESC LIMIT ?", CLOSED)]
        projects = {a["address"]: a["title"] for a in self.rows("SELECT address, title FROM addresses WHERE type = 'project' ORDER BY rowid")}
        return {"tasks.json": {"bot": self.bot_name(), "projects": projects, "tasks": tasks}, "closed.json": closed}

    def page(self):
        """What the publisher is to do now: the files of one page that changed; None: nothing."""
        for name, (title, gap) in self.PAGES.items() if GAP else ():
            if self.source(f"page {name}")["next"] > time.time():
                continue
            with open(f"{DIR}/{name}.html") as f:
                files = {"index.html": f.read()}
            files.update((n, lines(d)) for n, d in getattr(self, name)().items())
            was = self.row("SELECT * FROM pages WHERE name = ?", name) or {"slug": None, "version": None, "sent": "{}"}
            now = {n: hashlib.sha256(x.encode()).hexdigest() for n, x in files.items()}
            sent = json.loads(was["sent"])
            if new := {n: x for n, x in files.items() if sent.get(n) != now[n]}:
                new["at.json"] = json.dumps(clock(time.time()))  # not compared: it changes by itself
                return {"name": name, "title": title, "gap": gap, "slug": was["slug"], "version": was["version"], "files": new, "sent": now}

    def waiting(self, running, failed=()):
        out = super().waiting(running, failed)
        try:
            if PUBLISHER in failed:
                self.not_published()
            if self.can_publish and PUBLISHER not in running and self.look <= time.time():
                self.look = time.time() + 60
                if self.page():
                    out.append({"address": PUBLISHER, "type": "publisher", "ai": "claude", "key": self.publisher})
        except Exception as e:  # e.g. Telegram doesn't say the bot's name: the sessions start anyway
            print(f"pages: {type(e).__name__}")
        return out

    def give_page(self):
        self.given = self.page()
        return self.given and {k: v for k, v in self.given.items() if k not in ("sent", "gap")}

    def published(self, slug, version, link, live=None):
        """It is there; or, live: another version is, so all of the page goes again onto that one. The bot is untrusted: only what
        looks like it is kept."""
        p = self.given
        if p and p["slug"] and re.fullmatch(r"[\w-]{1,100}", str(live or "")):
            if self.run("UPDATE pages SET version = ?, sent = '{}' WHERE name = ? AND sent != '{}'", live, p["name"]).rowcount:
                self.given = None
            else:  # again: not at once
                self.not_published()
            return True
        if not p or not re.fullmatch(r"[\w-]{1,100}", str(slug or "")) or not re.fullmatch(r"[\w-]{1,100}", str(version or "")) or not re.fullmatch(r"https://claude\.ai/artifact/[\w-]{1,100}", str(link)) or p["slug"] not in (None, slug):
            return False
        self.given = None
        self.run("INSERT OR REPLACE INTO pages VALUES (?, ?, ?, ?, ?)", p["name"], slug, version, link, json.dumps(p["sent"]))
        self.worked(f"page {p['name']}", p["gap"])
        if not p["slug"]:
            self.on_page(p["title"], link)
        return True

    def not_published(self):
        p, self.given = self.given or self.page(), None  # it may have ended before it asked
        if p:
            self.failed(f"page {p['name']}", p["gap"], f"Your page {p['title']} at claude.ai isn't updated")
