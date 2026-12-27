"""A stand-in for Slack's Web API (POST /api/<method>, forms), and the scenarios' side: POST /ctl/..."""
import json
import re
import time
import urllib.parse
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCOPES = """channels:history groups:history im:history mpim:history channels:read groups:read im:read mpim:read search:read
users:read users:read.email users.profile:read usergroups:read reactions:read pins:read bookmarks:read files:read
canvases:read lists:read emoji:read team:read dnd:read chat:write channels:write groups:write im:write mpim:write
reactions:write pins:write bookmarks:write files:write canvases:write dnd:write users.profile:write users:write lists:write""".split()
USERS = [{"id": "U00ME", "name": "olga", "real_name": "Olga", "profile": {"email": "olga@example.com"}},
         {"id": "U00BOB", "name": "bob", "real_name": "Bob", "profile": {"email": "bob@example.com"}}]
CHANNELS = [{"id": "C00DEV", "name": "dev"}, {"id": "C00OPS", "name": "ops"}, {"id": "D00BOB", "is_im": True, "user": "U00BOB"}]
FILES = {"F00CANVAS": {"name": "Plan", "filetype": "quip"}, "F00TEXT": {"name": "t.csv", "filetype": "csv", "size": 3}, "F00IMAGE": {"name": "i.png", "user": "U00BOB", "filetype": "png", "size": 2}}
msgs, writes, calls, busy, dead = [], [], Counter(), {}, []


def link(m):
    return f"https://acme.slack.com/archives/{m['channel']}/p{m['ts'].replace('.', '')}" + (f"?thread_ts={m['thread_ts']}" if m.get("thread_ts") else "")


def fits(q, m, me):
    if q.startswith("in:"):
        return f"<#{m['channel']}>" in q
    return {"is:dm": m["channel"][0] == "D", "is:thread with:me": m.get("thread_ts") in me}.get(q, q in m["text"])


def answer(method, a, host):
    if method == "auth.test":
        return {"user_id": "U00ME", "user": "olga", "team": "Acme", "team_id": "T1"}
    if method == "users.list":
        return {"members": USERS}
    if method == "users.conversations":
        return {"channels": CHANNELS}
    if method == "conversations.info":
        return {"channel": next(c for c in CHANNELS if c["id"] == a["channel"])}
    if method == "conversations.history":
        ms = [m for m in msgs if m["channel"] == a["channel"] and not m.get("thread_ts") and float(a.get("oldest", 0)) < float(m["ts"]) and float(m["ts"]) < float(a.get("latest", 9e99))]
        return {"messages": sorted(ms, key=lambda m: m["ts"], reverse=True)[:int(a["limit"])]}
    if method == "conversations.replies":
        return {"messages": sorted((m for m in msgs if m["channel"] == a["channel"] and a["ts"] in (m["ts"], m.get("thread_ts"))), key=lambda m: m["ts"])[:int(a["limit"])]}
    if method == "search.messages":  # the newest first, in pages
        q, me = re.sub(r" ?after:\S+", "", a["query"]), {m["ts"] for m in msgs if m["user"] == "U00ME"}
        ms = sorted((m for m in msgs if fits(q, m, me)), key=lambda m: float(m["ts"]), reverse=True)
        n, p = int(a["count"]), int(a.get("page", 1))
        return {"messages": {"matches": [{**m, "permalink": link(m), "channel": {"name": "U00BOB", **next(c for c in CHANNELS if c["id"] == m["channel"])}} for m in ms[(p - 1) * n:p * n]], "paging": {"pages": -(-len(ms) // n)}}}
    if method == "files.info":
        return {"file": {"id": a["file"], **FILES[a["file"]], "url_private": f"http://{host}/files/{a['file']}"}}
    if method == "canvases.getContent":
        return {"content": "the canvas"}
    if method == "chat.scheduledMessages.list":
        return {"scheduled_messages": [{"id": "Q1", "text": "see you at 5"}]}
    if method == "slackLists.items.info":
        return {"list": {"schema": ["column"] * 500}, "record": {"id": a["id"], "text": f"words of {a['id']}"}}
    if method == "bookmarks.list":
        return {"bookmarks": []}
    if method == "emoji.list":
        return {"emoji": {"eyes": "x"}}
    writes.append({"method": method, **a})
    if method == "chat.update":
        next(m for m in msgs if m["ts"] == a["ts"])["text"] = a["text"]
    return {"channel": a.get("channel", ""), "ts": "1.1", "upload_url": f"http://{host}/upload", "file_id": "F00NEW"}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, data, **headers):
        self.send_response(code)
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(data if isinstance(data, bytes) else json.dumps(data).encode())

    def do_GET(self):
        self.reply(200, b"\x89\xff" if self.path.endswith("IMAGE") else b"a,b")

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        _, side, what = (self.path + "/").split("/")[:3]
        if side == "ctl":
            a = json.loads(body)
            if what == "message":
                m = {"channel": a["channel"], "user": a["user"], "text": a["text"], "ts": f"{time.time() - a.get('ago', 0):.6f}", **({"thread_ts": a["thread"]} if a.get("thread") else {})}
                msgs.append(m)
                return self.reply(200, m)
            if what == "busy":
                busy[a["method"]] = time.time() + a["seconds"]
            if what == "revoke":
                dead.append(1)
            return self.reply(200, {"writes": writes, "calls": calls}.get(what))
        if side == "upload":
            writes.append({"method": "upload", "body": body.decode()})
            return self.reply(200, b"OK")
        token, a = self.headers["Authorization"].removeprefix("Bearer "), dict(urllib.parse.parse_qsl(body.decode()))
        calls[what] += 1
        if (left := busy.get(what, 0) - time.time()) > 0:
            return self.reply(429, b"", Retry_After=str(int(left) + 1))
        if dead or not token.endswith("COOKIE-VALUE"):
            return self.reply(200, {"ok": False, "error": "invalid_auth"})
        self.reply(200, {"ok": True, **answer(what, a, self.headers["Host"])}, X_OAuth_Scopes=",".join(SCOPES[:-1] if "few" in token else SCOPES))


ThreadingHTTPServer(("", 8000), H).serve_forever()
