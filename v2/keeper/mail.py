"""The mailbox: who the assistant's sessions are (main, projects, tasks) and the messages between them, in SQLite. No AI.
An address and its inbox stay when its session ends or another AI takes over. The sender comes from the caller's key, never
from a message; a message's text never changes and is never an approval."""
import json
import re
import secrets
import sqlite3
import threading
import time

KINDS = ("question", "answer", "task", "update", "note", "done")
OPENS = 5  # new sessions without a word from the owner
FILES = 100_000_000  # bytes one session's files may take
THEIRS = "(sender = ? OR recipient = ? AND status NOT IN ('held', 'stopped'))"  # what a session may see: not what the owner hasn't let through
SCHEMA = """
CREATE TABLE IF NOT EXISTS addresses (address TEXT PRIMARY KEY, type TEXT, title TEXT, parent TEXT, ai TEXT, max INTEGER, key TEXT UNIQUE, opened REAL, closed REAL,
  busy INTEGER DEFAULT 0, cuts INTEGER DEFAULT 0);  -- in the middle of a turn; the turn before was cut off
CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY AUTOINCREMENT, sender TEXT, recipient TEXT, pair TEXT, re INTEGER, kind TEXT, text TEXT, file INTEGER, time REAL);
CREATE TABLE IF NOT EXISTS statuses (id INTEGER PRIMARY KEY AUTOINCREMENT, message INTEGER, status TEXT, who TEXT, time REAL);
CREATE TABLE IF NOT EXISTS files (id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT, name TEXT, data BLOB, time REAL, fetched REAL);
CREATE TABLE IF NOT EXISTS times (name TEXT PRIMARY KEY, time REAL);
CREATE INDEX IF NOT EXISTS by_message ON statuses (message);
CREATE INDEX IF NOT EXISTS by_pair ON messages (pair);
CREATE VIEW IF NOT EXISTS mail AS SELECT *, (SELECT status FROM statuses WHERE message = messages.id ORDER BY id DESC LIMIT 1) AS status FROM messages;
"""


class Refused(Exception):
    """Told to the calling session as the tool's answer."""


class Mailbox:
    def __init__(self, path, on_hold=lambda message: None):
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.lock = threading.RLock()
        self.on_hold = on_hold  # a conversation reached its limit: ask the owner about this message
        self.told = set()  # messages a running session was told about
        self.cut = set()  # started again after a turn that was cut off: to be told so
        if not self.row("SELECT 1 FROM addresses WHERE address = 'main'"):
            self.run("INSERT INTO addresses (address, type, title, ai, key, opened) VALUES ('main', 'main', 'Main chat', 'claude', ?, ?)", secrets.token_urlsafe(32), time.time())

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

    # --- the keeper's side

    def caller(self, key):
        return (self.row("SELECT address FROM addresses WHERE key = ? AND closed IS NULL", key) or {}).get("address")

    def owner_spoke(self):
        """The owner wrote to the assistant: every conversation's count starts again, and what was held goes on."""
        with self.lock:
            self.time("owner", time.time())
            for m in self.rows("SELECT id FROM mail WHERE status = 'held'"):
                self.status(m["id"], "new", "owner")

    def waiting(self, running):
        """Sessions to start: main always, another one when it has new mail, or (once) when its turn was cut off."""
        with self.lock:
            for a in self.rows("SELECT * FROM addresses WHERE busy AND cuts AND address != 'main' AND closed IS NULL"):
                if a["address"] not in running:
                    self.give_up(a)
            want = {"main", *(r["recipient"] for r in self.rows("SELECT recipient FROM mail WHERE status = 'new'")),
                    *(a["address"] for a in self.rows("SELECT address FROM addresses WHERE busy"))} - set(running)
            return [a for a in self.rows("SELECT address, type, title, parent, ai, key FROM addresses WHERE closed IS NULL ORDER BY address != 'main'") if a["address"] in want]

    def give_up(self, a):
        """Its turn failed twice in a row: it waits for a new message, and its parent is told."""
        self.turn(a["address"], False)
        for m in self.rows("SELECT id FROM mail WHERE recipient = ? AND status = 'new'", a["address"]):
            self.status(m["id"], "read", "keeper")  # still open, but doesn't start it again and again
        i = self.run("INSERT INTO messages (sender, recipient, pair, kind, text, time) VALUES ('keeper', ?, 'keeper', 'note', ?, ?)", a["parent"],
                     f"{a['address']} failed twice in a row (an error, or no end after 15 minutes) and stopped. Its messages stay open. A new message makes it try again.", time.time()).lastrowid
        self.status(i, "new", "keeper")

    def started(self, address):
        """A session (re)started: what it was told before is told again."""
        with self.lock:
            self.told -= {m["id"] for m in self.rows("SELECT id FROM messages WHERE recipient = ?", address)}
            if address != "main" and self.at(address)["busy"]:
                self.cut.add(address)
                self.run("UPDATE addresses SET cuts = 1 WHERE address = ?", address)
            self.run("UPDATE addresses SET busy = 0 WHERE address = ?", address)

    def turn(self, address, on):
        """A session took up something, or ended it well."""
        self.run("UPDATE addresses SET busy = 1 WHERE address = ?" if on else "UPDATE addresses SET busy = 0, cuts = 0 WHERE address = ?", address)

    def news(self, address):
        """A line when something new came: every unread message's id and kind, never its text."""
        with self.lock:
            new = self.rows("SELECT * FROM mail WHERE recipient = ? AND status = 'new'", address)
            if {m["id"] for m in new} <= self.told:
                new = []
            self.told |= {m["id"] for m in new}
            was_cut = address in self.cut
            self.cut.discard(address)
        return " ".join(["[mailbox]"] * bool(new or was_cut) + ["Your last turn was cut off: read open shows what isn't finished."] * was_cut +
                        ["New: " + ", ".join(f"#{m['id']} ({m['kind']} from {m['sender']})" for m in new) + ". Read with the mailbox's read tool."] * bool(new))

    def decide(self, message, go):
        """The owner's tap on a held message: the conversation goes on (counted anew), or stops until they write again."""
        with self.lock:
            m = self.row("SELECT * FROM mail WHERE id = ? AND status = 'held'", message)
            if m:
                self.time(("go " if go else "stop ") + m["pair"], time.time())
                for h in self.held(m["pair"]):
                    self.status(h["id"], "new" if go else "stopped", "owner")
            return m

    def clean(self, now=None):
        """Handled mail goes 90 days after it was handled, a file 30 days after it was fetched (90 if never). Unhandled mail stays."""
        now, day = now or time.time(), 86400
        with self.lock:
            old = [m["id"] for m in self.rows("SELECT id, kind, status, (SELECT max(time) FROM statuses WHERE message = mail.id) AS last FROM mail")
                   if m["last"] < now - 90 * day and (m["status"] in ("done", "declined", "stopped") or m["status"] == "read" and m["kind"] not in ("question", "task"))]
            for i in old:
                self.run("DELETE FROM messages WHERE id = ?", i)
                self.run("DELETE FROM statuses WHERE message = ?", i)
            self.run("DELETE FROM files WHERE fetched < ? OR fetched IS NULL AND time < ? AND id NOT IN (SELECT file FROM messages WHERE file IS NOT NULL)", now - 30 * day, now - 90 * day)

    def put_file(self, who, name, data):
        """-> its number, or None when the caller's files take too much already."""
        if self.row("SELECT total(length(data)) AS n FROM files WHERE owner = ?", who)["n"] + len(data) > FILES:
            return None
        return self.run("INSERT INTO files (owner, name, data, time) VALUES (?, ?, ?, ?)", who, name, data, time.time()).lastrowid

    def take_file(self, who, i):
        """Only its owner or the receiver of a message that carries it (not one still held) gets a file."""
        f = self.row(f"SELECT * FROM files WHERE id = ? AND (owner = ? OR id IN (SELECT file FROM mail WHERE {THEIRS}))", i, who, who, who)
        if f:
            self.run("UPDATE files SET fetched = ? WHERE id = ?", time.time(), i)
        return f

    # --- limits

    pair = staticmethod(lambda a, b: "|".join(sorted((a, b))))

    def held(self, pair):
        return self.rows("SELECT * FROM mail WHERE status = 'held' AND pair = ?", pair)

    def check_stopped(self, pair):
        if self.time("stop " + pair) > self.time("owner"):
            raise Refused("the owner stopped this conversation: don't write there until they write to you again")

    def over(self, a, b):
        """Did a and b already exchange as many messages as allowed since the owner last wrote (or let them go on)?"""
        pair = self.pair(a["address"], b["address"])
        n = self.row("SELECT count(*) AS n FROM messages WHERE pair = ? AND time > ?", pair, max(self.time("owner"), self.time("go " + pair)))["n"]
        return n >= min(x["max"] for x in (a, b) if x["type"] != "main")

    # --- the sessions' tools; `me` is the caller's address

    def send(self, me, to, kind, text, re=None, file=None):
        with self.lock:
            a, b = self.at(me), self.at(to)
            if b["closed"]:
                raise Refused(f"{to} is closed; open it again if there is more to do")
            if to == me or not ("main" in (me, to) or a["type"] == b["type"] == "project" or to == a["parent"] or me == b["parent"]):
                raise Refused(f"{me} may write to main, its project and what it opened; projects also to each other")
            if kind not in KINDS:
                raise Refused(f"kind: one of {', '.join(KINDS)}")
            if re is not None and not self.row(f"SELECT 1 FROM mail WHERE id = ? AND {THEIRS}", re, me, me):
                raise Refused(f"no message #{re} of yours")
            if file is not None and not self.row("SELECT 1 FROM files WHERE id = ? AND owner = ?", file, me):
                raise Refused(f"no file {file} of yours: run mailfile put <path> first")
            self.check_stopped(pair := self.pair(me, to))
            waiting, hold = self.held(pair), self.over(a, b)
            i = self.run("INSERT INTO messages (sender, recipient, pair, re, kind, text, file, time) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", me, to, pair, re, kind, str(text)[:50000], file, time.time()).lastrowid
            self.status(i, "held" if hold else "new", "mailbox")
            if kind in ("answer", "done") and (q := self.row("SELECT * FROM mail WHERE id = ? AND recipient = ?", re, me)) and q["status"] != "done":
                self.status(re, "done", me)
        if hold and not waiting:  # one question per conversation
            self.on_hold(self.row("SELECT * FROM messages WHERE id = ?", i))
        return {"id": i, **({"held": "This conversation reached its limit without the owner. They are asked whether it goes on; don't send it again."} if hold else {})}

    def read(self, me, which="new"):
        """new: unread mail, now marked read. open: read or taken but not finished. <id>: one message, sent or received."""
        with self.lock:
            if which in ("new", "open"):
                ms = self.rows("SELECT * FROM mail WHERE recipient = ? AND " + ("status = 'new'" if which == "new" else
                               "(status = 'taken' OR status = 'read' AND kind IN ('question', 'task'))") + " ORDER BY id", me)
            else:
                ms = self.rows(f"SELECT * FROM mail WHERE id = ? AND {THEIRS}", which, me, me)
            for m in ms:
                if m["status"] == "new" and m["recipient"] == me:
                    self.status(m["id"], "read", me)
        return [{"id": m["id"], "from": m["sender"], "to": m["recipient"], "kind": m["kind"], "text": m["text"], "status": m["status"],
                 "sent": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(m["time"])), **{k: m[k] for k in ("re", "file") if m[k]}} for m in ms]

    def mark(self, me, id, status):
        if status not in ("taken", "declined", "done"):
            raise Refused("status: taken, declined or done")
        if not self.row(f"SELECT 1 FROM mail WHERE id = ? AND recipient = ? AND {THEIRS}", id, me, me, me):
            raise Refused(f"no message #{id} to you")
        self.status(id, status, me)
        return "ok"

    def who(self, me):
        return [{"address": a["address"], "title": a["title"], **({"parent": a["parent"]} if a["parent"] else {}),
                 "state": "closed" if a["closed"] else "working" if a["busy"] else "idle", **({"you": True} if a["address"] == me else {})}
                for a in self.rows("SELECT * FROM addresses ORDER BY address != 'main', address")]

    def open(self, me, type, name, title, text, parent=None):
        """A new project or task (or a closed one again), with its first message."""
        with self.lock:
            mine, parent = self.at(me), parent or me
            address = name if type == "project" else f"{parent}/{name}"  # as in v1: two projects may each have a task of the same name
            if type not in ("project", "task") or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", str(name)) or name in ("owner", "keeper"):
                raise Refused("type: project or task; name: small letters, digits and -, up to 64")
            if mine["type"] == "task" or mine["type"] == "project" and (type, parent) != ("task", me):
                raise Refused("a project may open tasks of its own; a task opens none: ask main")
            if self.at(parent)["type"] == "task" or type == "project" and parent != "main" or self.at(parent)["closed"]:
                raise Refused("a task's parent is main or an open project, a project's is main")
            old = self.row("SELECT * FROM addresses WHERE address = ?", address)
            if old and not old["closed"]:
                raise Refused(f"{address} exists: write to it")
            if self.row("SELECT count(*) AS n FROM addresses WHERE opened > ? AND address != 'main'", self.time("owner"))["n"] >= OPENS:
                raise Refused(f"{OPENS} opened since the owner last wrote: ask them first")
            self.check_stopped(self.pair(me, address))
            if old:
                self.run("UPDATE addresses SET closed = NULL, opened = ?, title = ? WHERE address = ?", time.time(), str(title)[:100], address)
            else:
                self.run("INSERT INTO addresses (address, type, title, parent, ai, max, key, opened) VALUES (?, ?, ?, ?, 'claude', 4, ?, ?)", address, type, str(title)[:100], parent, secrets.token_urlsafe(32), time.time())
            return {"address": address, **self.send(me, address, "task", text)}

    def close(self, me, address):
        with self.lock:
            if address == "main" or me not in ("main", self.at(address)["parent"]):
                raise Refused("only main or its project closes one")
            if still := self.rows("SELECT address FROM addresses WHERE parent = ? AND closed IS NULL", address):
                raise Refused("still open under it: " + ", ".join(a["address"] for a in still))
            self.turn(address, False)
            self.run("UPDATE addresses SET closed = ? WHERE address = ? AND closed IS NULL", time.time(), address)
        return "closed"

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
TOOLS = [
    tool("who", "The sessions of this assistant: main (the owner's chat), projects and tasks, and what each is doing."),
    tool("send", "Send a message to another session. It wakes up, reads it and may answer; you are told when it does, so don't wait or ask again.",
         ("to", "kind", "text"), to=TEXT, kind={"type": "string", "enum": list(KINDS)}, text=TEXT, re={**NUMBER, "description": "the message this answers"},
         file={**NUMBER, "description": "a file's number from: mailfile put <path>"}),
    tool("read", "Your messages: new (default; they are then marked read), open (questions and tasks not finished yet), or one by its number.",
         which={"type": ["string", "integer"], "description": "new, open, or a number"}),
    tool("mark", "Say what happens with a message you got: taken, declined or done. Answering it with re marks it done.",
         ("id", "status"), id=NUMBER, status={"type": "string", "enum": ["taken", "declined", "done"]}),
    tool("open", "Open a project or a task with its own session, or a closed one again. text: its first message, everything it needs to start.",
         ("type", "name", "title", "text"), type={"type": "string", "enum": ["project", "task"]}, name={**TEXT, "description": "short-name-like-this"}, title=TEXT, text=TEXT,
         parent={**TEXT, "description": "a task's project, e.g. website"}),
    tool("close", "Close a project or a task that is over. Its files and messages stay; it can be opened again.", ("address",), address=TEXT),
]
