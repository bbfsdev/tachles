"""Short links for tachles (catalog/README.md is the contract), on the owner's own shortener: a small service of theirs that takes
POST <address>/api/shorten with "Authorization: Bearer <key>" and {"url", "name"} -> {"short": "https://..."} (401: a wrong key,
409: a taken name, 400: a bad address). The key stays here, encrypted; an address that is itself a key asks the owner first."""
import hmac
import http.client
import ipaddress
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from kept import Kept, Locked

KEEPER = os.environ.get("KEEPER", "http://tachles_keeper:8082")
FILE = os.environ.get("DATA", "/data") + "/shortlinks.json"
NAME = re.compile(r"[A-Za-z0-9_-]{3,40}")  # the shortener's own rule for a chosen ending
# An address that is itself a key: a short link is public and passed on, so the owner sees it first (as galshan did for zip1.io).
SECRET_PARAMS = re.compile(r"^(x-amz-.*|x-goog-.*|.*token.*|.*secret.*|.*passw.*|.*api_?key.*|key|sig|signature|auth.*|"
                           r"code|otp|pwd|pass|session.*|sid|resourcekey|rlkey|invite.*)$", re.I)
SHARE_HOSTS = ("photos.app.goo.gl", "dropbox.com", "1drv.ms", "onedrive.live.com", "sharepoint.com", "icloud.com", "wetransfer.com", "we.tl", "box.com", "zoom.us")
FAKE = os.environ.get("SHORTLINKS_API")  # end-to-end runs only: where calls go in place of the address
GOOGLE_FILES = ("drive.google.com", "docs.google.com")  # Google itself checks who may open the file


class Refused(Exception):
    """Said to the caller as it is."""


asking, began = threading.Lock(), threading.local()  # began: when this tool call came (at) and its X-Call (call)
cfg = Kept(FILE, KEEPER)


def sensitive(url):
    """Why this address needs the owner's Allow before it becomes a public short link, or None"""
    u = urllib.parse.urlsplit(url)
    host = (u.hostname or "").lower()
    if u.username or u.password:
        return "it holds a user name or password"
    try:
        if not ipaddress.ip_address(host).is_global:
            return "it is on a private network"
    except ValueError:
        if host.endswith((".local", ".lan", ".home", ".internal", ".home.arpa", ".localhost")):
            return "it is on a private network"
    params = urllib.parse.parse_qsl(u.query) + urllib.parse.parse_qsl(u.fragment.split("?")[-1])
    if any(SECRET_PARAMS.match(k) and not (host in GOOGLE_FILES and k.lower() == "resourcekey") for k, _ in params):
        return "it carries a key, token or code"
    if any(host == h or host.endswith("." + h) for h in SHARE_HOSTS):
        return f"{host} share links often open for anyone who has them"
    return None


def call(base, key, body):
    """POST <base>/api/shorten -> (HTTP status, its JSON)"""
    req = urllib.request.Request((FAKE or base) + "/api/shorten", json.dumps(body).encode(), {"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "tachles"})
    host = urllib.parse.urlsplit(base).hostname
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read(10000))
        except (ValueError, OSError, http.client.HTTPException):
            return e.code, {}
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise Refused(f"No answer from {host} ({type(e).__name__})") from None


# --- asking the owner

def not_now(e):
    try:
        w = json.loads(e.read(8000))
        if w["refused"] == "session":  # the owner is in claude.ai: the keeper says how to ask them there
            return str(w["say"])[:6000]
        if w["refused"] == "open":
            return "Another question of this service is open in the owner's chat. Not done: tell them to answer it first."
        return f"Not done: the owner didn't answer the {w.get('asked') or 'last'} question; none is open now. Tell them. If they then ask for it, call this again at once; by yourself not before {w.get('until') or '10 minutes after it'}."
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        return "The owner can't be asked now. Not done: tell them, and don't try again for 10 minutes."


def approve(title, text, yes):
    if not asking.acquire(timeout=100):
        raise Refused("The owner is still busy with another short-link question: try again later")
    try:
        wait = int(min(300, began.at + 330 - time.time()))
        req = urllib.request.Request(f"{KEEPER}/ask", json.dumps({"title": title, "text": text, "options": [yes, "No"], "wait": wait, "session": True}).encode(),
                                     {"Authorization": f"Bearer {os.environ['ADMIN_TOKEN']}", **({"X-Call": began.call} if getattr(began, "call", None) else {})})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=wait + 15) as r:  # the keeper is next door: never through its proxy
            answer = json.load(r)
            choice = answer["choice"]
    except urllib.error.HTTPError as e:
        raise Refused({429: not_now(e)}.get(e.code, "The owner couldn't be asked. Not done.")) from None
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        raise Refused("The owner couldn't be asked in time. Not done.") from None
    finally:
        asking.release()
    if answer.get("wrote"):
        raise Refused("The owner wrote instead of tapping. Not done: read their message first, then ask again if it still fits.")
    if choice != 0:
        raise Refused("The owner said no. Not done; don't ask again unless they bring it up." if choice == 1 else "The owner didn't answer. Not done. If they then ask for it, call this again.")


# --- the tool

def shorten(url=None, name=None):
    if not cfg.get("key"):
        raise Refused("Short links aren't connected: the owner taps Connect in /extensions, Short links")
    url = str(url or "").strip()
    u = urllib.parse.urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname or len(url) > 4000 or re.search(r"\s", url):
        raise Refused("url: a full http(s) address")
    body = {"url": url}
    if name:
        if not NAME.fullmatch(str(name)):
            raise Refused("name: 3-40 letters, digits, - or _")
        body["name"] = str(name)
    if why := sensitive(url):
        approve(f"A public short link for an address that is like a key: {why}", url, "Make it")
    st, d = call(cfg["base"], cfg["key"], body)
    host = urllib.parse.urlsplit(cfg["base"]).hostname
    if st == 200 and str(d.get("short", "")).startswith("https://"):
        return json.dumps({"short": d["short"], "url": url}, ensure_ascii=False)
    raise Refused({401: f"{host} refused the key: the owner connects again (/extensions, Short links)", 409: "That name is taken: choose another"}.get(st)
                  or f"{host} answered {st}: {d.get('error') or ''}".strip(": "))


TOOL = {"name": "shorten", "description": "Make a public short link on the owner's own shortener. Anyone holding a short link can open it; an address "
        "that is itself a key (a token, a password, a share link) asks the owner first. It can't be changed or deleted here later.",
        "inputSchema": {"type": "object", "required": ["url"], "properties": {"url": {"type": "string", "description": "The http(s) address to shorten"},
                        "name": {"type": "string", "description": "Its ending, 3-40 letters, digits, - or _ (must be free); none: 6 random letters and digits"}}}}


def mcp(msg):
    method, params = msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}}, "serverInfo": {"name": "shortlinks", "version": "1"}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method != "tools/call":
        return None
    began.at = time.time()
    try:
        cfg.load()
        if params.get("name") != "shorten":
            raise Refused("Unknown tool")
        a = params.get("arguments") or {}
        return {"content": [{"type": "text", "text": shorten(a.get("url"), a.get("name"))}]}
    except (Refused, Locked) as e:
        text = str(e)
    except Exception as e:  # noqa: BLE001
        print(f"shorten: {type(e).__name__}")
        text = "Wrong arguments"
    return {"content": [{"type": "text", "text": text}], "isError": True}


# --- the owner's actions

CONNECT = {"name": "connect", "title": "Connect", "method": "POST", "path": "/connect", "summary": "Your shortener's address and its key",
           "input": {"type": "object", "required": ["url", "key"], "properties": {
               "url": {"type": "string", "x-host": True, "description": "Your shortener's address, like https://s.example.com (it takes POST /api/shorten)"},
               "key": {"type": "string", "x-secret": True, "description": "Its key (the one it checks as Authorization: Bearer)"}}}}
FEATURES = [{"name": "status", "title": "Status", "method": "GET", "path": "/status", "summary": "Which shortener it uses"}, CONNECT,
            {"name": "disconnect", "title": "Disconnect", "method": "POST", "path": "/disconnect", "summary": "Forget the shortener and its key"}]


def connect(url, key):
    key, url = str(key or "").strip(), str(url or "").rstrip("/")
    if not key or len(key) > 500 or re.search(r"\s", key):
        raise Refused("That isn't a key: one line, no spaces")
    if not re.fullmatch(r"https://[\w.-]+(/[\w./~-]*)?", url, re.A):
        raise Refused("That isn't an address like https://s.example.com")
    st, _ = call(url, key, {"url": ""})  # its key is checked first (401); an empty address then makes no link (400)
    if st == 401:
        raise Refused("It refused that key. Not saved.")
    if st != 400:
        raise Refused(f"It answered {st}, not as a shortener with POST /api/shorten does. Not saved.")
    cfg.save(base=url, key=key)
    return {"next": {"text": f"Short links are connected: they are made on {urllib.parse.urlsplit(url).hostname}."}}


def status():
    if not cfg.get("key"):
        return {"next": {"text": "Short links aren't connected.", "action": CONNECT}}
    try:
        st, _ = call(cfg["base"], cfg["key"], {"url": ""})
    except Refused as e:
        return {"status": str(e)}
    if st == 401:
        return {"next": {"text": "Your shortener no longer takes the key: connect again.", "action": CONNECT}}
    return {"status": f"Links are made on {urllib.parse.urlsplit(cfg['base']).hostname}" + ("." if st == 400 else f"; it answers {st} now.")}


def disconnect():
    cfg.forget()
    return {"next": {"text": "Short links are disconnected; the key is deleted here. Links made before keep working."}}


class H(BaseHTTPRequestHandler):
    timeout = 60

    def log_message(self, *a):
        pass

    def reply(self, code, obj=None):
        data = b"" if obj is None else json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def may(self, key):
        return hmac.compare_digest((self.headers.get("Authorization") or "").encode(), f"Bearer {os.environ[key]}".encode())

    def answer(self, body):
        path = self.path.partition("?")[0]
        if path == "/mcp" and body is not None:
            if not self.may("ASSISTANT"):
                return self.reply(401)
            if "id" not in body:
                return self.reply(202)
            began.call = self.headers.get("X-Call")
            r = mcp(body)
            return self.reply(200, {"jsonrpc": "2.0", "id": body["id"], **({"error": {"code": -32601, "message": "no such method"}} if r is None else {"result": r})})
        if not self.may("ADMIN_TOKEN"):
            return self.reply(401)
        does = {("/features", False): lambda: {"features": FEATURES}, ("/status", False): status,
                ("/connect", True): lambda: connect(body.get("url"), body.get("key")), ("/disconnect", True): disconnect}.get((path, body is not None))
        if not does:
            return self.reply(404)
        try:
            if path in ("/features", "/disconnect"):
                try:
                    cfg.load()
                except Locked:
                    pass
            else:
                cfg.load()
            self.reply(200, does())
        except (Refused, Locked) as e:
            if path == "/connect":  # an error: the keeper leaves the address as it was
                return self.reply(400, {"error": str(e)})
            self.reply(200, {"next": {"text": str(e)}})

    def do_GET(self):
        self.answer(None)

    def do_POST(self):
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 100000)))
            assert isinstance(body, dict)
        except (ValueError, AssertionError):
            return self.reply(400)
        self.answer(body)


if __name__ == "__main__":
    ThreadingHTTPServer(("", 8000), H).serve_forever()
