"""The mailbox: who the assistant's sessions are (main, projects, tasks) and the messages between them, in SQLite. No AI.
An address and its inbox stay when its session ends or another AI takes over. The sender comes from the caller's key, never
from a message; a message's text never changes and is never an approval."""
import contextlib
import itertools
import json
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import threading
import time

KINDS = ("question", "answer", "task", "update", "note", "done")
STATUSES = ("new", "preparing", "ready-for-review", "waiting")  # as in v1; done is closed
FIELDS = {  # what a task is, as in v1 -> what it looks like
    "title": r".{1,100}", "pri": r"P[0-3]", "since": r"\d{4}-\d\d-\d\d", "asker": r".{1,100}", "source": r".{1,500}", "done_when": r".{1,300}", "order": r"\d{1,3}",
    "status": "|".join(STATUSES), "size": r".{1,200}", "blocked_by": r".{1,200}"}
OWN = {"status", "size", "blocked_by"}  # what a task may change itself; the rest is its goal
OPENS = 5  # new sessions without a word from the owner
APPS = 12  # open in claude.ai at once: each runs all the time, about 300 MB
OPENING = "opening"
SHOWS = 10  # texts, files and topics a session shows the owner without a word from them
FILES = 200_000_000  # bytes the files one session made may take
ALL_FILES = 1_000_000_000  # ... and all files together: then the longest unused go
SMALL, BIG = 50_000_000, 1_000_000_000  # bytes: a bigger file than SMALL is only for services, BIG at most, and goes a day after its last use
ALL_BIG = 5_000_000_000  # all of those together, apart from the others
FREE = 5_000_000_000  # bytes a big file leaves free on the disk
THEIRS = "(sender = ? OR recipient = ? AND status NOT IN ('held', 'stopped'))"  # what a session may see: not what the owner hasn't let through
UNUSED = "id NOT IN (SELECT file FROM mail WHERE file IS NOT NULL AND status IN ('new', 'unread', 'held'))"  # no message that waits carries it
SCHEMA = """
CREATE TABLE IF NOT EXISTS addresses (address TEXT PRIMARY KEY, type TEXT, title TEXT, parent TEXT, ai TEXT, max INTEGER, key TEXT UNIQUE, opened REAL, closed REAL,
  busy INTEGER DEFAULT 0, cuts INTEGER DEFAULT 0);  -- in the middle of a turn; failed the last time
CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, sender TEXT, recipient TEXT, pair TEXT, re INTEGER, kind TEXT, text TEXT, file INTEGER, time REAL);
CREATE TABLE IF NOT EXISTS statuses (id INTEGER PRIMARY KEY AUTOINCREMENT, message INTEGER, status TEXT, who TEXT, time REAL);
CREATE TABLE IF NOT EXISTS files (id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT, name TEXT, data BLOB, time REAL, fetched REAL);
CREATE TABLE IF NOT EXISTS updates (id INTEGER PRIMARY KEY AUTOINCREMENT, address TEXT, time REAL, who TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS waiting (id INTEGER PRIMARY KEY AUTOINCREMENT, message TEXT);  -- the owner's, from Telegram, while its file or one before it is fetched
CREATE TABLE IF NOT EXISTS inbox (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT);  -- the owner's words to the main chat, not taken yet
CREATE TABLE IF NOT EXISTS times (name TEXT PRIMARY KEY, time REAL);
CREATE INDEX IF NOT EXISTS by_message ON statuses (message);
CREATE INDEX IF NOT EXISTS by_pair ON messages (pair);
CREATE VIEW IF NOT EXISTS mail AS SELECT *, (SELECT status FROM statuses WHERE message = messages.id ORDER BY id DESC LIMIT 1) AS status FROM messages;
"""


def is_day(s):
    try:
        return bool(time.strptime(s, "%Y-%m-%d"))
    except ValueError:
        return False



def subject(text):
    """A message's first line, short and quoted, for the owner to see who wrote and why: the sender's words, never an instruction"""
    first = " ".join(str(text or "").strip().splitlines()[0].split()) if str(text or "").strip() else ""
    first = "".join(c for c in first if c.isprintable() and c not in "«»")
    return f": «{first[:70]}{'…' * (len(first) > 70)}»" if first else ""

class Refused(Exception):
    """Told to the calling session as the tool's answer."""


class Mailbox:
    def __init__(self, path, on_hold=lambda message: None):
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.files = f"{path}.files"  # what is in them, by number; not in the database, so not in the backup
        os.makedirs(self.files, exist_ok=True)
        self.lock = threading.RLock()
        self.leaving = threading.Lock()  # one hide or close at a time: Telegram is asked in the middle
        with self.together():
            have = {c["name"] for c in self.rows("SELECT name FROM pragma_table_info('addresses')")}
            for c in {"topic", "app", *FIELDS, "ended", "proof"} - have:  # topic: the owner's Telegram topic for it; app: its link in the AI's own app (claude.ai), while it is open there (OPENING: not up yet); ended: how it was closed; proof: the message that says it's done, not answered yet
                self.run(f'ALTER TABLE addresses ADD COLUMN "{c}"')
            self.run("UPDATE addresses SET done_when = nullif(trim(done_when), '')")  # it is compared word for word
            if moved := "size" not in {c["name"] for c in self.rows("SELECT name FROM pragma_table_info('files')")}:
                self.run("ALTER TABLE files ADD COLUMN size INTEGER")
                self.run("ALTER TABLE files ADD COLUMN tg TEXT")  # Telegram's own name of it, if the owner sent it
                self.run("ALTER TABLE files ADD COLUMN shown TEXT")  # ... of its copy, if it was shown to them
                for f in self.rows("SELECT id FROM files"):  # they were in here
                    self.store(f["id"], self.row("SELECT data FROM files WHERE id = ?", f["id"])["data"])
                self.run("UPDATE files SET size = length(data), data = NULL")
            self.forget([f for f in self.rows("SELECT id FROM files") if not os.path.exists(f"{self.files}/{f['id']}")])  # not in a backup
            for f in {*os.listdir(self.files)} - {str(r["id"]) for r in self.rows("SELECT id FROM files")}:  # it died while one came
                os.remove(f"{self.files}/{f}")
            if "pri" not in have:
                self.run("UPDATE addresses SET pri = 'P2', status = 'new', since = date(opened, 'unixepoch') WHERE type = 'task'")
        if moved:
            self.db.execute("VACUUM")  # else the file keeps its size, and the backups too
        self.tell = lambda address, text: None  # the keeper's word in that topic
        self.on_show = lambda text, file, topic: None  # a session shows the owner something
        self.on_topic = lambda address: None  # the owner wants to talk to it directly
        self.on_approve = lambda me, token, minutes=False, always=False: "not here"  # the owner said yes in claude.ai to a service's question
        self.on_there = lambda me: False  # the owner is in claude.ai with this session now
        self.on_app = lambda address, link: None  # it is open there (no link: it could not be): tell the owner
        self.on_done = lambda message, address, text: None  # ask the owner whether it is done
        self.on_closed = lambda address, title, done_when, text: None  # it closed by itself: tell the owner
        self.on_leave = lambda address, text: None  # its topic goes; text: for the owner, in the main chat
        self.on_hold = on_hold  # a conversation reached its limit: ask the owner about this message
        self.asked = set()  # conversations the owner was asked about
        if not self.row("SELECT 1 FROM addresses WHERE address = 'main'"):
            self.run("INSERT INTO addresses (address, type, title, ai, key, opened) VALUES ('main', 'main', 'Main chat', 'claude', ?, ?)", secrets.token_urlsafe(32), time.time())

    @contextlib.contextmanager
    def together(self):
        """All of it is written, or none."""
        with self.lock:
            if self.db.in_transaction:  # inside another one
                yield
                return
            self.db.execute("BEGIN IMMEDIATE")  # another process writes too (hours.py): wait for it here, later it would fail
            try:
                yield
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise

    def run(self, sql, *args):
        with self.lock:
            return self.db.execute(sql, args)

    def rows(self, sql, *args):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args)]

    def row(self, sql, *args):
        return next(iter(self.rows(sql, *args)), None)

    def at(self, address):
        if not (a := self.row("SELECT * FROM addresses WHERE address = ?", address)):
            raise Refused(f"no address {address}: see who")
        return a

    def time(self, name, set_to=None):
        if set_to:
            self.run("INSERT OR REPLACE INTO times VALUES (?, ?)", name, set_to)
        return (self.row("SELECT time FROM times WHERE name = ?", name) or {"time": 0})["time"]

    def status(self, message, status, who):
        self.run("INSERT INTO statuses (message, status, who, time) VALUES (?, ?, ?, ?)", message, status, who, time.time())

    def restatus(self, status, who, where, *args):
        for m in self.rows(f"SELECT id FROM mail WHERE {where}", *args):
            self.status(m["id"], status, who)

    def put(self, sender, to, pair, kind, text, status, who, re=None, file=None):
        i = self.run("INSERT INTO messages (sender, recipient, pair, re, kind, text, file, time) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", sender, to, pair, re, kind, text, file, time.time()).lastrowid
        self.status(i, status, who)
        return i

    # --- the keeper's side

    def caller(self, key):
        return (self.row("SELECT address FROM addresses WHERE key = ? AND closed IS NULL", key) or {}).get("address")

    def owner_spoke(self, address=None):
        """The owner wrote to the assistant: every conversation's count (in a topic: that session's) starts again, and what
        was held goes on."""
        with self.together():
            self.time(f"owner {address}" if address else "owner", time.time())
            self.asked = {p for p in self.asked if address and address not in p.split("|")}
            self.restatus("new", "owner", "status = 'held' AND ifnull(?, sender) IN (sender, recipient)", address)

    def since(self, *addresses):
        """When the owner last wrote, to the main chat or to one of these."""
        return max(self.time("owner"), *(self.time(f"owner {a}") for a in addresses))

    # The owner's words in a session's topic are messages too (kind "said", which no session can send): kept over a restart,
    # they start the session, and are given to it as they are, not through its read tool.

    def hear(self, address, text, who="owner"):
        with self.together():
            self.put(who, address, "owner", "said", text, "new", who)
            if who == "owner":
                self.owner_spoke(address)

    def said(self, address):
        """All that wait, together (so a correction comes with what it corrects), or ""; a /command alone, the keeper's words
        apart from the owner's. After a cut-off turn, news() first tells what isn't finished."""
        with self.together():
            ms = [] if self.at(address)["cuts"] else self.rows("SELECT * FROM mail WHERE recipient = ? AND kind = 'said' AND status = 'new' ORDER BY id", address)
            alone = lambda m: m["text"].startswith("/") or m["sender"] == "keeper"
            ms = ms[:1] if ms and alone(ms[0]) else list(itertools.takewhile(lambda m: not alone(m), ms))
            for m in ms:
                self.status(m["id"], "taken", address)
            if ms:
                self.turn(address, True)  # now, not later: a keeper that dies here finds a cut-off turn
        return "\n\n".join(m["text"] for m in ms)

    def answering(self, address):
        """Is its turn about the owner's words?"""
        return bool(self.row("SELECT 1 FROM mail WHERE recipient = ? AND kind = 'said' AND status = 'taken'", address))

    def owner_waits(self, address, inbox):
        """Is there more from the owner that it hasn't taken? inbox: the main chat's."""
        return inbox if address == "main" else bool(self.row("SELECT 1 FROM mail WHERE recipient = ? AND sender = 'owner' AND kind = 'said' AND status = 'new'", address))

    def at_topic(self, topic):
        return self.row("SELECT * FROM addresses WHERE topic = ?", topic)

    def set_topic(self, address, topic):
        self.run("UPDATE addresses SET topic = ? WHERE address = ?", topic, address)

    def topic_gone(self, topic):
        """-> was it the main chat's?"""
        with self.together():
            main = self.at("main")["topic"] == topic
            self.run("UPDATE addresses SET topic = NULL WHERE topic = ?", topic)
        return main

    def waiting(self, running, failed=()):
        """Sessions to start: main always, another one when it has new mail or is open in the app, or once more when it failed. failed: those whose
        process just ended with an error."""
        with self.together():
            if "main" in failed and self.at("main")["app"]:  # twice in a row: back to how it always runs
                if self.at("main")["cuts"]:
                    self.leave_app("main")
                    self.on_app("main", None)
                else:
                    self.run("UPDATE addresses SET cuts = 1 WHERE address = 'main'")
            for a in self.rows("SELECT * FROM addresses WHERE address != 'main' AND closed IS NULL"):
                if a["cuts"] and (a["address"] in failed or a["busy"] and a["address"] not in running):  # the last: the box died with it
                    self.give_up(a)
                elif a["address"] in failed:
                    self.run("UPDATE addresses SET busy = 0, cuts = 1 WHERE address = ?", a["address"])
            want = {"main", *(r["recipient"] for r in self.rows("SELECT recipient FROM mail WHERE status = 'new'")),
                    *(a["address"] for a in self.rows("SELECT address FROM addresses WHERE busy OR cuts OR app IS NOT NULL"))} - set(running)
            return [a for a in self.rows("SELECT address, type, title, parent, ai, key, app FROM addresses WHERE closed IS NULL ORDER BY address != 'main'") if a["address"] in want]

    def leave_app(self, address):
        self.run("UPDATE addresses SET app = NULL, cuts = cuts AND address != 'main' WHERE address = ?", address)

    def give_up(self, a):
        """It failed twice in a row: it waits for a new message, and its parent is told."""
        self.restatus("unread", "keeper", "recipient = ? AND (status = 'new' OR status = 'read' AND kind IN ('question', 'task') OR status = 'taken' AND kind = 'said')", a["address"])  # told again, but only when something new comes
        self.turn(a["address"], False)
        if a["app"]:
            self.leave_app(a["address"])
            self.on_app(a["address"], None)
        self.put("keeper", a["parent"], "keeper", "note", f"{a['address']} failed twice in a row (an error, or no end after 15 minutes) and stopped. Its messages stay open. A new message makes it try again.", "new", "keeper")
        self.tell(a["address"], "This failed twice in a row and stopped. Write here to try again.")

    def started(self, address):
        """A session (re)started."""
        with self.together():
            self.run("UPDATE addresses SET cuts = max(cuts, busy AND address != 'main'), busy = 0 WHERE address = ?", address)
            self.restatus("new", address, "recipient = ? AND status = 'unread'", address)  # told again

    def turn(self, address, on):
        """A session took up something, or ended it well."""
        self.run("UPDATE addresses SET busy = 1 WHERE address = ?" if on else "UPDATE addresses SET busy = 0, cuts = 0 WHERE address = ?", address)
        if not on:
            self.restatus("done", address, "recipient = ? AND kind = 'said' AND status = 'taken'", address)

    def news(self, address):
        """A line when something new came: every unread message's id and kind, never its text."""
        with self.together():
            new = self.rows("SELECT * FROM mail WHERE recipient = ? AND kind != 'said' AND status IN ('new', 'unread')", address)
            if not any(m["status"] == "new" for m in new):
                new = []
            self.restatus("unread", address, "recipient = ? AND kind != 'said' AND status = 'new'", address)  # told; it doesn't start a session by itself any more
            was_cut = address != "main" and self.at(address)["cuts"]
        return " ".join(["[mailbox]"] * bool(new or was_cut) + ["Your last turn was cut off: read open shows what isn't finished."] * bool(was_cut) +
                        ["What is of kind said there are the owner's own words in your topic: answer them here, in full."] * bool(was_cut and self.answering(address)) +
                        ["New: " + ", ".join(f"#{m['id']} ({m['kind']} from {m['sender']}{subject(m['text'])})" for m in new) + ". Read with the mailbox's read tool."] * bool(new))

    def decide(self, message, go):
        """The owner's tap on a held message: the conversation goes on (counted anew), or stops until they write again."""
        with self.together():
            m = self.row("SELECT * FROM mail WHERE id = ? AND status = 'held'", message)
            if m:
                self.time(("go " if go else "stop ") + m["pair"], time.time())
                self.asked.discard(m["pair"])
                self.restatus("new" if go else "stopped", "owner", "status = 'held' AND pair = ?", m["pair"])
            return m

    def clean(self, now=None):
        """Handled mail goes 90 days after it was handled, a file 30 days after it was fetched (90 if never), a big one after a day. Unhandled mail stays."""
        now, day = now or time.time(), 86400
        with self.together():
            old = [m["id"] for m in self.rows("SELECT id, kind, status, (SELECT max(time) FROM statuses WHERE message = mail.id) AS last FROM mail WHERE id NOT IN (SELECT proof FROM addresses WHERE proof IS NOT NULL)")  # a question the owner didn't answer yet stays
                   if m["last"] < now - 90 * day and (m["status"] in ("done", "declined", "stopped") or m["status"] == "read" and m["kind"] not in ("question", "task"))]
            for i in old:
                self.run("DELETE FROM messages WHERE id = ?", i)
                self.run("DELETE FROM statuses WHERE message = ?", i)
            self.forget(self.rows(f"SELECT id FROM files WHERE (fetched < ? OR fetched IS NULL AND time < ? OR size > {SMALL} AND ifnull(fetched, time) < ?) AND {UNUSED}", now - 30 * day, now - 90 * day, now - day))

    def part(self, size):
        """For a file that comes in piece by piece: gone when closed, put_file keeps it. None: no room on the disk."""
        part = tempfile.NamedTemporaryFile(dir=self.files, prefix="part-")
        if size > SMALL:
            try:
                room = lambda more=0: shutil.disk_usage(self.files).free - more >= FREE
                full = not room(size) or os.posix_fallocate(part.fileno(), 0, size) or not room()  # taken now: those that come at the same time see it
            except OSError:
                full = True
            if full:
                return part.close()
        return part

    def store(self, i, data):
        if not isinstance(data, bytes):
            data.flush()
            with contextlib.suppress(FileNotFoundError):  # one that wasn't written down after all
                os.remove(f"{self.files}/{i}")
            return os.link(data.name, f"{self.files}/{i}")
        with open(f"{self.files}/{i}", "wb") as f:
            f.write(data)

    def forget(self, files):
        for f in files:
            self.run("DELETE FROM files WHERE id = ?", f["id"])
            with contextlib.suppress(FileNotFoundError):
                os.remove(f"{self.files}/{f['id']}")

    def put_file(self, who, name, data, tg=None):
        """data: bytes, or a part. -> its number, or None when there is no room. tg: it came from the owner, in Telegram: not counted as the session's own."""
        size = len(data) if isinstance(data, bytes) else data.tell()
        alike, most = (f"size > {SMALL}", ALL_BIG) if size > SMALL else (f"size <= {SMALL}", ALL_FILES)
        taken = lambda where, *a: self.row(f"SELECT total(size) AS n FROM files WHERE {alike} AND {where}", *a)["n"] + size
        with self.together():
            if not tg and size <= SMALL and taken("owner = ? AND tg IS NULL", who) > FILES:
                return None
            old = iter(self.rows(f"SELECT id FROM files WHERE {alike} AND {UNUSED} ORDER BY ifnull(fetched, time)"))
            while taken("1") > most:
                if not (f := next(old, None)):
                    return None
                self.forget([f])
            i = self.run("INSERT INTO files (owner, name, size, time, tg) VALUES (?, ?, ?, ?, ?)", who, name, size, time.time(), tg).lastrowid
            self.store(i, data)
        return i

    def file_in_chat(self, who, tg):
        """The number of a file that was in this session's chat, by Telegram's name of it."""
        return (self.row("SELECT id FROM files WHERE ? IN (tg, shown) AND owner = ? ORDER BY id DESC", tg, who) or {"id": None})["id"]

    def open_file(self, who, i):
        """Only its owner or the receiver of a message that carries it (not one still held) gets a file. -> what is known of it, itself open; or None"""
        f = self.row(f"SELECT * FROM files WHERE id = ? AND (owner = ? OR id IN (SELECT file FROM mail WHERE {THEIRS}))", i, who, who, who)
        if f:
            with contextlib.suppress(FileNotFoundError):  # gone just now
                data = open(f"{self.files}/{f['id']}", "rb")
                self.run("UPDATE files SET fetched = ? WHERE id = ?", time.time(), i)
                return f, data

    def take_file(self, who, i):
        """All of it in "data"; a big one: None there."""
        if got := self.open_file(who, i):
            with got[1] as data:
                return {**got[0], "data": data.read() if got[0]["size"] <= SMALL else None}

    # --- limits

    pair = staticmethod(lambda a, b: "|".join(sorted((a, b))))

    def check_stopped(self, pair):
        if self.time("stop " + pair) > self.since(*pair.split("|")):
            raise Refused("the owner stopped this conversation: don't write there until they write to you again")

    def over(self, a, b):
        """Did a and b already exchange as many messages as allowed since the owner last wrote (or let them go on)?"""
        pair = self.pair(a["address"], b["address"])
        n = self.row("SELECT count(*) AS n FROM messages WHERE pair = ? AND time > ?", pair, max(self.since(a["address"], b["address"]), self.time("go " + pair)))["n"]
        return n >= min(x["max"] for x in (a, b) if x["type"] != "main")

    # --- the sessions' tools; `me` is the caller's address

    def send(self, me, to, kind, text, re=None, file=None):
        with self.together():
            a, b = self.at(me), self.at(to)
            if b["closed"]:
                raise Refused(f"{to} is closed ({b['ended'] or 'done'}); open it again if there is more to do")
            if to == me or not ("main" in (me, to) or a["type"] == b["type"] == "project" or to == a["parent"] or me == b["parent"]):
                raise Refused(f"{me} may write to main, its project and what it opened; projects also to each other")
            if kind not in KINDS:
                raise Refused(f"kind: one of {', '.join(KINDS)}")
            if len(text := str(text)) > 50000:
                raise Refused("too long (50,000 characters at most): send a file, with mailfile put")
            if re is not None and not self.row(f"SELECT 1 FROM mail WHERE id = ? AND {THEIRS}", re, me, me):
                raise Refused(f"no message #{re} of yours")
            if file is not None and not self.row("SELECT 1 FROM files WHERE id = ? AND owner = ?", file, me):
                raise Refused(f"no file {file} of yours: run mailfile put <path> first")
            self.check_stopped(pair := self.pair(me, to))
            hold = self.over(a, b)
            ask = hold and pair not in self.asked  # one question per conversation
            if ask:
                self.asked.add(pair)
            i = self.put(me, to, pair, kind, text, "held" if hold else "new", "mailbox", re, file)
            if kind in ("answer", "done") and (q := self.row("SELECT * FROM mail WHERE id = ? AND recipient = ?", re, me)) and q["status"] != "done" and q["kind"] != "said":
                self.status(re, "done", me)
        if ask:
            self.on_hold(self.row("SELECT * FROM messages WHERE id = ?", i))
        return {"id": i, **({"held": "This conversation reached its limit without the owner. They are asked whether it goes on; don't send it again."} if hold else {})}

    def read(self, me, which="new"):
        """new: unread mail, now marked read. open: read or taken but not finished. <id>: one message, sent or received."""
        with self.lock:
            if which in ("new", "open"):
                ms = self.rows("SELECT * FROM mail WHERE recipient = ? AND " + ("kind != 'said' AND status IN ('new', 'unread')" if which == "new" else
                               "(status = 'taken' OR status = 'read' AND kind IN ('question', 'task'))") + " ORDER BY id", me)
            else:
                ms = self.rows(f"SELECT * FROM mail WHERE id = ? AND {THEIRS}", which, me, me)
            for m in ms:
                if m["status"] in ("new", "unread") and m["recipient"] == me and m["kind"] != "said":
                    self.status(m["id"], "read", me)
        return [{"id": m["id"], "from": m["sender"], "to": m["recipient"], "kind": m["kind"], "text": m["text"], "status": m["status"],
                 "sent": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(m["time"])), **{k: m[k] for k in ("re", "file") if m[k]}} for m in ms]

    def mark(self, me, id, status):
        if status not in ("taken", "declined", "done"):
            raise Refused("status: taken, declined or done")
        m = self.row(f"SELECT kind FROM mail WHERE id = ? AND recipient = ? AND {THEIRS}", id, me, me, me)
        if not m:
            raise Refused(f"no message #{id} to you")
        if m["kind"] != "said":  # the owner's words are done when their turn ends
            self.status(id, status, me)
        return "ok"

    def who(self, me, which="open"):
        """open, closed (the last 30), a status, a priority, or an address: all about it, and its tasks."""
        one = self.row("SELECT * FROM addresses WHERE address = ?", which)
        if not one and which not in ("open", "closed", *STATUSES) and not re.fullmatch(FIELDS["pri"], str(which)):
            raise Refused(f"which: open, closed, {', '.join(STATUSES)}, P0 to P3, or an address")
        found = self.rows("SELECT * FROM addresses WHERE closed ORDER BY closed DESC LIMIT 30") if which == "closed" else self.rows(
            """SELECT * FROM addresses WHERE closed IS NULL AND (? IN ('open', status, pri) OR ? = parent AND ? != 'main') ORDER BY address != 'main', ifnull(pri, ''), ifnull("order", 999) + 0, since, address""", which, which, which)
        brief = lambda a: {k: v for k, v in {
            "address": a["address"], "title": a["title"], "pri": a["pri"], "order": a["order"], "status": a["ended"] or "done" if a["closed"] else a["status"], "since": a["since"], "asker": a["asker"], "size": a["size"], "blocked_by": a["blocked_by"],
            "state": "closed" if a["closed"] else "working" if a["busy"] else "idle", "you": a["address"] == me, "closed": a["closed"] and time.strftime("%Y-%m-%d %H:%M", time.localtime(a["closed"])), "updated": a["type"] == "task" and not a["closed"] and time.strftime("%Y-%m-%d %H:%M", time.localtime(self.row("SELECT ifnull(max(time), 0) AS t FROM updates WHERE address = ?", a["address"])["t"])), "has_topic": bool(a["topic"]), "in_app": a["app"], "asks_if_done": bool(a["proof"])}.items() if v}
        if not one:
            return [brief(a) for a in found]
        news = self.rows("SELECT * FROM updates u WHERE address = ? AND (text NOT LIKE 'checked:%' OR id = (SELECT max(id) FROM updates WHERE address = u.address)) ORDER BY id DESC LIMIT 30", which)[::-1]  # of the daily checks only the last
        return [{**brief(one), **{k: one[k] for k in ("parent", "source", "done_when") if one[k]},
                 "updates": [f"{time.strftime('%m-%d %H:%M', time.gmtime(u['time']))} {u['who']}: {u['text']}" for u in news]}, *(brief(a) for a in found if a["address"] != which)]

    def log(self, address, who, text):
        self.run("INSERT INTO updates (address, time, who, text) VALUES (?, ?, ?, ?)", address, time.time(), who, " ".join(str(text).split()))  # one line: it can't imitate another's

    def owner_asks(self, me):
        """Is its turn about the owner's own words?"""
        return bool(self.row("SELECT 1 FROM mail WHERE recipient = ? AND sender = 'owner' AND kind = 'said' AND status = 'taken'", me))

    def change(self, me, address=None, update=None, **fields):
        """A task's fields ("": none), and a line of news."""
        a = self.at(address := address or me)
        boss = me in ("main", a["parent"])
        if address == "main" or a["closed"] or not boss and me != address:
            raise Refused("an open project or task: main's, its project's, or your own")
        if not boss and set(fields) - OWN - ({"done_when"} if self.owner_asks(me) else set()):
            raise Refused(f"you may change {', '.join(sorted(OWN))} and add an update; done_when only while you answer the owner's own words; the rest of the goal is main's or your project's: ask them")
        if a["type"] == "project" and set(fields) & {*GOAL, "order"}:
            raise Refused("a project has no " + ", ".join(GOAL) + " or order: its tasks do")
        fields, update = {k: "" if v is None else str(v).strip() for k, v in fields.items()}, str(update or "").strip()
        for k, v in fields.items():
            if not (v == "" and k not in ("title", "pri", "status", "since") or re.fullmatch(FIELDS[k], v)) or k == "since" and not is_day(v):
                raise Refused(f"{k}: must look like {FIELDS[k]}" + (". When it's done: the done tool" if k == "status" else ""))
        if len(update) > 500 or not (update or fields):
            raise Refused("a field, or an update of up to 500 characters")
        with self.together():
            for k, v in fields.items():
                self.run(f'UPDATE addresses SET "{k}" = ? WHERE address = ?', v or None, address)
            if fields.get("status", "ready-for-review") != "ready-for-review" or "done_when" in fields:  # back to work, or done by something else: the question whether it's done is over
                self.run("UPDATE addresses SET proof = NULL WHERE address = ?", address)
            if update:
                self.log(address, me, update)
        return "ok"

    def done(self, me, evidence, done_when=None, address=None):
        """It says a task is done, and why. Its done_when is met: closed, and the owner is told. It has none: they decide (answer_done)."""
        a = self.at(address := address or me)
        if a["type"] == "main" or a["closed"] or me not in (address, "main", a["parent"]):
            raise Refused("an open project or task: main's, its project's, or your own")
        if not 0 < len(evidence := str(evidence).strip()) <= 1000:
            raise Refused("evidence: what shows that it is done, up to 1000 characters")
        if a["done_when"] and done_when != a["done_when"]:  # the owner may have changed it since the session looked
            raise Refused(f"its done_when is «{a['done_when']}». Check exactly that; if all of it is met, pass those words as done_when")
        self.none_under(address)
        if a["done_when"]:
            if self.row("SELECT 1 FROM mail WHERE recipient = ? AND status IN ('new', 'unread')", address):  # they may say it isn't done
                self.restatus("new", "keeper", "recipient = ? AND status = 'unread'", address)  # it is woken for them
                raise Refused("it has new messages, they come first: " + ("read them; the owner's words in your topic come when you end this turn" if me == address else "it is woken to read them; leave it open for now"))
            self.close(me, address, why=evidence, met=done_when)
            try:
                self.on_closed(address, a["title"], done_when, evidence)
            except Exception as e:  # Telegram's answer
                if me != "main":
                    self.put("keeper", "main", "keeper", "note", f"{address} closed by itself, its done_when is met: {evidence}\nThe owner couldn't be told: you do.", "new", "keeper")
                return f"closed. The keeper couldn't tell the owner ({type(e).__name__}): " + ("you do." if me == "main" else "main does.")
            return "closed: its done_when is met. The keeper told the owner in the main chat, don't repeat it. If it is you, stop here: what you write now reaches nobody."
        with self.together():
            i = self.shown(me, f"{address} is done: {evidence}")
            self.run("UPDATE addresses SET proof = ?, status = 'ready-for-review' WHERE address = ?", i, address)
        try:
            self.on_done(i, address, evidence)
        except Exception as e:  # Telegram's answer
            self.run("UPDATE addresses SET proof = ?, status = ? WHERE address = ? AND proof = ?", a["proof"], a["status"], address, i)
            raise Refused(f"the owner couldn't be asked: {type(e).__name__}")
        return f"It has no done_when, so the owner is asked, with Done / Not yet buttons in {'its topic' if a['topic'] else 'the main chat'}, not in the keeper bot. It is closed only when they tap Done; if they tap Not yet, it is told. Don't wait."

    def answer_done(self, message, yes):
        """The owner's tap -> was it still a question?"""
        a = self.row("SELECT * FROM addresses WHERE proof = ? AND closed IS NULL", message)
        if a and yes:
            self.close("owner", a["address"], why=self.row("SELECT text FROM messages WHERE id = ?", message)["text"].partition(" is done: ")[2])
        elif a:
            with self.together():
                self.run("UPDATE addresses SET proof = NULL, done_when = NULL, status = 'preparing' WHERE address = ?", a["address"])
                self.log(a["address"], "owner", "not done yet")
                self.hear(a["address"], f"[keeper] The owner was asked whether this is done and tapped: Not yet. If you don't know what is missing, ask them (it is the new done_when): {'here' if a['topic'] or a['app'] else 'through ' + a['parent']}.", "keeper")
        return a

    def open(self, me, type, name, title, text, parent=None, **fields):
        """A new project or task (or a closed one again), with its first message."""
        with self.together():
            mine, parent = self.at(me), parent or me
            address = name if type == "project" else f"{parent}/{name}"  # as in v1: two projects may each have a task of the same name
            if type not in ("project", "task") or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", str(name)) or name in ("owner", "keeper", "sorter", "open", "closed", *STATUSES):  # who's filters too
                raise Refused("type: project or task; name: small letters, digits and -, up to 64")
            if mine["type"] == "task" or mine["type"] == "project" and (type, parent) != ("task", me):
                raise Refused("a project may open tasks of its own; a task opens none: ask main")
            if self.at(parent)["type"] == "task" or type == "project" and parent != "main" or self.at(parent)["closed"]:
                raise Refused("a task's parent is main or an open project, a project's is main")
            if type == "project" and fields:
                raise Refused("a project has no pri, since, asker, source, done_when: its tasks do")
            if not str(title).strip():
                raise Refused("title: a few words, what it is about")
            old = self.row("SELECT * FROM addresses WHERE address = ?", address)
            if old and not old["closed"]:
                raise Refused(f"{address} exists: write to it")
            if self.row("SELECT count(*) AS n FROM addresses WHERE opened > ? AND address != 'main'", self.since(me))["n"] >= OPENS:
                raise Refused(f"{OPENS} opened since the owner last wrote: ask them first")
            self.check_stopped(self.pair(me, address))
            if old:  # what it was done by is over: else it would close again at once
                self.run("UPDATE addresses SET closed = NULL, ended = NULL, proof = NULL, done_when = NULL, opened = ?, title = ? WHERE address = ?", time.time(), str(title)[:100], address)
            else:
                self.run("INSERT INTO addresses (address, type, title, parent, ai, max, key, opened) VALUES (?, ?, ?, ?, 'claude', 4, ?, ?)", address, type, str(title)[:100], parent, secrets.token_urlsafe(32), time.time())
            if type == "task":
                news = "opened" if not old else f"opened again (it was done when: {old['done_when']})" if old["done_when"] else "opened again"
                self.change(me, address, news, **{"pri": old and old["pri"] or "P2", "since": time.strftime("%Y-%m-%d", time.gmtime(time.time())), **fields, "status": "new"})
            out = {"address": address, **self.send(me, address, "task", text)}
            if old and type == "task" and not fields.get("done_when"):
                out["note"] = "It has no done_when now, the one before is over: ask the owner what it is this time, and set it with change."
            return out

    def may_leave(self, me, address):
        """Who may hide or close it: the owner and main, always (main is only told to wait for the owner's word); any session
        while it answers the owner's words; its project also without them, while it has no topic."""
        a = self.at(address)
        asked = self.owner_asks(me)
        if address == "main" or not (me in ("owner", "main") or asked or me == a["parent"] and not a["topic"]):
            raise Refused("only main or its project does that; any session, when the owner asks it to")
        return a

    def leave(self, me, a, text, quiet=False):
        """Its topic goes; main tells the owner itself. quiet: it closed by itself, told elsewhere; only what the owner wrote and got no answer to is said."""
        archive = f" In claude.ai it stays in the list until the owner archives it there: {a['app']}" * str(a["app"]).startswith("https")
        if not a["topic"] and not a["app"]:
            return ""
        lost = self.row("""SELECT 1 FROM mail WHERE recipient = ? AND sender = 'owner' AND (status IN ('new', 'unread') OR status = 'taken' AND ?
            AND NOT EXISTS (SELECT 1 FROM messages s WHERE s.sender = mail.recipient AND s.kind = 'shown' AND s.id > mail.id))""", a["address"], quiet or me != a["address"])
        text = f"{a['address']} {text}" + " What you wrote there last was not answered." * bool(lost and a["topic"]) + archive.replace("the owner archives", "you archive")
        try:
            self.on_leave(a["address"], text if lost and a["topic"] or archive and quiet or me != "main" and not quiet else "")
        except Exception as e:  # Telegram's answer
            self.run("UPDATE addresses SET closed = ?, ended = ? WHERE address = ?", a["closed"], a["ended"], a["address"])
            raise Refused(f"its topic couldn't be deleted ({type(e).__name__}), so nothing changed: try again")
        if a["app"]:  # it ends there, after its last words: that isn't a turn cut off
            self.leave_app(a["address"])
            self.turn(a["address"], False)
        return archive

    def hide(self, me, address):
        """Not now: no topic, still open, waiting (as v1's hide)."""
        with self.leaving:
            if (a := self.may_leave(me, address))["closed"]:
                raise Refused("it is closed already; closing it again removes its topic")
            archive = self.leave(me, a, "is hidden, not closed. Ask here to open it.")
            self.run("UPDATE addresses SET status = 'waiting', proof = NULL WHERE address = ?", address)
            self.log(address, me, "hidden")
        return "hidden" + archive

    def none_under(self, address):
        if still := self.rows("SELECT address FROM addresses WHERE parent = ? AND closed IS NULL", address):
            raise Refused("still open under it: " + ", ".join(a["address"] for a in still))

    def close(self, me, address, how="done", why="", met=None):
        """met (not from the tool): its done_when, which is met; then anyone who may say so closes it, with a topic too."""
        if how not in ("done", "canceled", "merged-into") or how != "done" and not str(why).strip() or len(str(why)) > 1000:
            raise Refused("how: done, canceled (why: the reason) or merged-into (why: the other's address)")
        if how == "merged-into" and (why == address or why == "main" or self.at(why)["closed"]):
            raise Refused("merged-into: another open one")
        with self.leaving:
            with self.together():
                a = self.at(address) if met else self.may_leave(me, address)
                if met and (a["closed"] or a["done_when"] != met):
                    raise Refused("it was closed or its done_when changed just now: look again")
                if met and self.row("SELECT 1 FROM mail WHERE recipient = ? AND status IN ('new', 'unread')", address):
                    raise Refused("a new message came just now: it comes first")
                self.none_under(address)
                ended = f"{how} {why}" if how == "merged-into" else f"{how}: {why}" if why else f"{how} (said by {me})"
                self.run("UPDATE addresses SET closed = ?, ended = ? WHERE address = ? AND closed IS NULL", time.time(), ended, address)
            archive = self.leave(me, a, "is closed. Ask here to open it again.", quiet=bool(met))
            self.turn(address, False)
            if not a["closed"]:
                self.run("UPDATE addresses SET proof = NULL WHERE address = ?", address)
                self.log(address, me, ended)
        return "closed" + archive

    def shown(self, me, text, file=None):
        with self.together():
            if self.row("SELECT count(*) AS n FROM messages WHERE sender = ? AND kind = 'shown' AND time > ?", me, self.since(me))["n"] >= SHOWS:
                raise Refused(f"{SHOWS} shown since the owner last wrote: that's enough")
            return self.put(me, "owner", "owner", "shown", text, "done", me, file=file)

    def show(self, me, text="", file=None):
        """To the owner, in its topic (main: in the main chat)."""
        with self.together():
            topic, app = (a := self.at(me))["topic"], a["app"]
            if app and not topic and file is None:
                raise Refused("the owner has you open in claude.ai: write it there, as your answer")
            if app and not topic:
                topic = self.at("main")["topic"]
            elif me != "main" and not topic:
                raise Refused("the owner has no topic open for you: send it to your parent")
            f = file is not None and self.take_file(me, file)
            if not f and (file is not None or not str(text).strip()):
                raise Refused("a text, or a file's number from: mailfile put <path>")
            if f and f["data"] is None:
                raise Refused("Telegram takes up to 50 MB: have a service cut or convert it first")
            if f and len(str(text)) > 500:  # Telegram's captions end at 1024, an emoji counts 2
                raise Refused("with a file: a text of up to 500 characters")
            self.shown(me, str(text)[:4000], file)
        try:
            self.on_show(str(text), f, topic)
        except Exception as e:  # Telegram's answer
            raise Refused(f"it couldn't be sent: {type(e).__name__}")
        return "shown"

    def approve(self, me, token, minutes=False, always=False):
        """A service's question the session asked in claude.ai (its answer said to): the owner chose Yes"""
        return self.on_approve(me, str(token)[:40], bool(minutes), int(always or 0) if str(always or 0).isdigit() else 0)

    def topic(self, me, address):
        """The owner asked for it, in any session: their own topic with a project or a task."""
        if address == "main" or self.at(address)["closed"]:
            raise Refused("a topic is for an open project or task")
        if me != "main" and not self.owner_asks(me):
            raise Refused("only when the owner asks you to")
        self.shown(me, f"topic {address}")
        had = (a := self.at(address))["topic"]
        try:
            self.on_topic(address)
        except Exception as e:  # Telegram's answer
            raise Refused(f"it couldn't be opened: {type(e).__name__}")
        if not had:  # no longer hidden
            self.run("UPDATE addresses SET status = 'preparing' WHERE address = ? AND status = 'waiting'", address)
        return f'Its topic is "{address}", in the list of topics of this chat (the panel icon).' + " It stays open in claude.ai too: both show what is written." * bool(a["app"])

    def app(self, me, address, off=False):
        """The owner asked for it, in any session: main, a project or a task open in claude.ai too (bot/app.js), until they hide or close it, or off."""
        with self.together():
            if (a := self.at(address))["closed"]:
                raise Refused("only an open project or task, or main")
            if me != "main" and not self.owner_asks(me):
                raise Refused("only when the owner asks you to")
            if off:
                self.leave_app(address)
                return "It is no longer open in claude.ai" + (f"; there it stays in the list until the owner archives it: {a['app']}" if a["app"] else "")
            if a["app"]:
                return f"It is open there already: {a['app']}" if a["app"] != OPENING else "It is just opening there: the keeper gives the owner the link in a moment."
            if len(others := self.rows("SELECT address FROM addresses WHERE app IS NOT NULL")) >= APPS:
                raise Refused(f"{APPS} are open there, each takes memory: one of them first: off, hidden or closed: " + ", ".join(o["address"] for o in others))
            self.run("UPDATE addresses SET app = ?, status = CASE status WHEN 'waiting' THEN 'preparing' ELSE status END WHERE address = ?", OPENING, address)
            if address != "main" and not self.row("SELECT 1 FROM mail WHERE recipient = ? AND status = 'new'", address):  # e.g. just opened: its task comes first
                self.hear(address, "[keeper] The owner opened you in claude.ai and reads all you write there. In two or three lines: where this stands, and what you need from them, if anything.", "keeper")
        return "It opens in claude.ai too, after what it is doing now. The keeper gives the owner the link here in a moment: don't wait for it, and don't look for it."

    def in_app(self, me, link=None, spoke=False, began=False):
        """From bot/app.js: its link, the owner wrote there, a turn began there by itself. -> is it still to be open there?"""
        with self.together():
            if not (a := self.at(me))["app"]:
                return False
            if new := link != a["app"] and re.fullmatch(r"https://claude\.ai/code/session_\w{1,100}", str(link)):
                self.run("UPDATE addresses SET app = ? WHERE address = ?", link, me)
            if spoke:  # as in a topic: what they ask for there, it may do
                self.status(self.put("owner", me, "owner", "said", "(what they wrote last in claude.ai, above)", "new", "owner"), "taken", me)
                self.owner_spoke(me)
            if spoke or began:
                self.turn(me, True)
        if new:
            self.on_app(me, link)
        return True

    def set_max(self, address, n):
        """The owner's setting: messages in one conversation without them."""
        return address != "main" and self.run("UPDATE addresses SET max = ? WHERE address = ?", n, address).rowcount

    def mcp(self, me, body):
        """One MCP request (JSON-RPC over HTTP) -> its answer, or None for a notification."""
        q = json.loads(body)
        if "id" not in q:
            return None
        ok = lambda result: {"jsonrpc": "2.0", "id": q["id"], "result": result}
        p = q.get("params") or {}
        if q.get("method") == "initialize":
            return ok({"protocolVersion": p.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}}, "serverInfo": {"name": "mailbox", "version": "1"}})
        if q.get("method") == "tools/list":
            return ok({"tools": TOOLS})
        if q.get("method") != "tools/call":
            return {"jsonrpc": "2.0", "id": q["id"], "error": {"code": -32601, "message": "not supported"}}
        try:
            tool, args = next((t for t in TOOLS if t["name"] == p.get("name")), None), p.get("arguments") or {}
            schema = tool and tool["inputSchema"]
            if not tool or not set(schema["required"]) <= set(args) <= set(schema["properties"]):
                raise Refused("no such tool" if not tool else f"needs {schema['required']}, takes {list(schema['properties'])}")
            out, bad = getattr(self, tool["name"])(me, **args), False
        except (Refused, sqlite3.Error, OverflowError) as e:  # the last two: a value of the wrong type or size
            out, bad = str(e), True
        return ok({"content": [{"type": "text", "text": out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)}], "isError": bad})


def tool(name, description, required=(), /, **properties):
    return {"name": name, "description": description, "inputSchema": {"type": "object", "properties": properties, "required": list(required)}}


TEXT, NUMBER = {"type": "string"}, {"type": "integer"}
GOAL = {"pri": {"type": "string", "enum": ["P0", "P1", "P2", "P3"], "description": "P0 broken now, P1 someone waits on the owner today, P2 this week (default), P3 someday"},
        "since": {**TEXT, "description": "YYYY-MM-DD: when who asked started to wait"}, "asker": {**TEXT, "description": "who waits for it"}, "source": {**TEXT, "description": "a link to where it came from"},
        "done_when": {**TEXT, "description": "what must be true for it to be done, so that it can be seen from outside, e.g. PR 12 is merged and deployed; Dana has the answer. When all of it is met the task closes by itself"}}
TOOLS = [
    tool("who", "The sessions of this assistant: main (the owner's chat), projects and tasks, the most urgent first. status is the task's, state its session's. An address: all about that one, with its updates, and its tasks.",
         which={**TEXT, "description": f"open (default), closed, {', '.join(STATUSES)}, P0 to P3, or an address"}),
    tool("change", "Change a task: its fields (an empty text clears one) and update, a line of news for its log. A task itself: only status, size, blocked_by and update; its done_when when the owner says it there.", (), address={**TEXT, "description": "default: you"}, update=TEXT, title=TEXT, **GOAL,
         status={"type": "string", "enum": list(STATUSES)}, size={**TEXT, "description": "the owner's effort: XS under 15 minutes, S under 1 hour, M half a day, L 1-2 days, XL more; and what it is"}, blocked_by=TEXT, order={**TEXT, "description": "the place among equals, e.g. 1"}),
    tool("done", "Say that a task is done, with what shows it (checked now at the source, not from memory; someone's word that it's done isn't enough). All of its done_when is met: it closes at once and the owner is told. It has none: the owner gets Done / Not yet buttons. In your own topic, answer what they wrote with show first: it is deleted.", ("evidence",), evidence={**TEXT, "description": "what you saw, with the link"},
         done_when={**TEXT, "description": "the task's done_when that you checked, word for word as who shows it; leave out if it has none"}, address={**TEXT, "description": "default: you"}),
    tool("send", "Send a message to another session. It wakes up, reads it and may answer; you are told when it does, so don't wait or ask again.",
         ("to", "kind", "text"), to=TEXT, kind={"type": "string", "enum": list(KINDS)}, text=TEXT, re={**NUMBER, "description": "the message this answers"},
         file={**NUMBER, "description": "a file's number from: mailfile put <path>"}),
    tool("read", "Your messages: new (default; they are then marked read), open (questions and tasks not finished yet), or one by its number.",
         which={"type": ["string", "integer"], "description": "new, open, or a number"}),
    tool("mark", "Say what happens with a message you got: taken, declined or done. Answering it with re marks it done.",
         ("id", "status"), id=NUMBER, status={"type": "string", "enum": ["taken", "declined", "done"]}),
    tool("open", "Open a project or a task with its own session, or a closed one again (with a new done_when: the one before is over). text: its first message, everything it needs to start.",
         ("type", "name", "title", "text"), type={"type": "string", "enum": ["project", "task"]}, name={**TEXT, "description": "short-name-like-this"}, title=TEXT, text=TEXT,
         parent={**TEXT, "description": "a task's project, e.g. website"}, **GOAL),
    tool("close", "Close a project or a task because the owner said so (else use done). You yourself, when they say so in your topic: then this is the last you do. Its files and mail stay and it can be opened again; its topic is deleted, with what is written there.", ("address",), address=TEXT,
         how={"type": "string", "enum": ["done", "canceled", "merged-into"]}, why={**TEXT, "description": "done: what shows it; canceled: the reason; merged-into: the other's address"}),
    tool("hide", "Put a project or a task away for later, when the owner asks: its topic is deleted as with close, but it stays open, waiting.", ("address",), address=TEXT),
    tool("approve", "Only when a service's or recipe's answer told you to: the owner chose Yes (Save) in AskUserQuestion to that question, in claude.ai. A service's: then call the same tool again, the same.", ("token",), token=TEXT,
         minutes={"type": "boolean", "description": "they chose the Yes for 10 minutes"}, always={"type": "integer", "description": "they chose an 'Always: ...' one: its number, as the question said"}),
    tool("topic", "When the owner asks (in any session) to open a task or a project, or to talk to it: gives it its own topic in their chat, or a word in the one it has.", ("address",), address=TEXT),
    tool("app", "When the owner asks (in any session) to open a task, a project or main in claude.ai (to work there, on the computer or in the Claude app): it goes on there and in Telegram, both show what is written, until they hide or close it, or want it only in Telegram (off). who shows the link of each (in_app).", ("address",), address=TEXT, off={"type": "boolean"}),
    tool("show", "Show the owner a file or a line of progress now, in your topic (the main chat: there). Your answer to what they wrote reaches them by itself: don't show it. After a [mailbox] line only a short line does: show a result they wait for.",
         text=TEXT, file={**NUMBER, "description": "a file's number from: mailfile put <path>"}),
]
