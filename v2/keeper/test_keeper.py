"""Offline test of keeper.py's owner actions and the services' /ask: the real keeper code, a fake Telegram and a fake
service, with the owner's taps and messages simulated. Run: python3 keeper/test_keeper.py (no Docker, no network)."""
import json, os, sys, tempfile, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "keeper.py")
os.environ.update(TG_KEEPER_TOKEN="k", TG_OWNER_ID="1", TG_AI_TOKEN="")
src = open(SRC).read().split("\nif TOKEN:\n    threading.Thread(target=poll")[0]
K = {"__name__": "keeper"}
exec(compile(src, "keeper.py", "exec"), K)

sent, mid = [], [100]
def tg(method, token=None, **p):
    if method == "sendMessage":
        mid[0] += 1; sent.append(("say", p["text"], p.get("reply_markup"), mid[0])); return {"message_id": mid[0]}
    sent.append((method, p.get("text"), p.get("reply_markup"), p.get("message_id"))); return {}
K["tg"] = tg
calls = []
class Svc(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def out(self, code, obj=None, hdr=None):
        self.send_response(code)
        for k, v in (hdr or {}).items(): self.send_header(k, v)
        self.end_headers(); self.wfile.write(json.dumps(obj).encode() if obj is not None else b"")
    def do_GET(self): self.handle_("GET")
    def do_POST(self): self.handle_("POST")
    def do_PUT(self): self.handle_("PUT")
    def handle_(self, m):
        n = int(self.headers.get("Content-Length") or 0); body = self.rfile.read(n).decode() if n else None
        calls.append((m, self.path, body, self.headers.get("Authorization")))
        p = self.path.split("?")[0]
        if p == "/features": return self.out(200, {"features": FEATURES})
        if p == "/admin/chats": return self.out(200, [{"id": "1@c.us", "name": "Mom"}, {"id": "2@g.us", "name": ""}])
        if p == "/opts": return self.out(200, [{"id": "a", "name": "Alpha", "on": True}, {"id": "b", "name": "Beta"}])
        if p == "/redir": return self.out(302, None, {"Location": f"http://127.0.0.1:{LEAK.server_port}/leak"})
        if p == "/start-oauth": return self.out(200, {"next": {"text": "Open https://example.com/auth and sign in.", "action":
            {"name": "code", "method": "POST", "path": "/code", "input": {"required": ["code"], "properties": {"code": {"description": "The code", "x-secret": True}}}}}})
        if p == "/loop": return self.out(200, {"next": {"text": "again", "action": {"name": "loop", "method": "GET", "path": "/loop"}}})
        if p == "/boom": return self.out(500, None)
        return self.out(200, {"ok": True, "path": self.path, "body": json.loads(body) if body else None})
class Leak(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self): calls.append(("LEAKED", self.path, None, self.headers.get("Authorization"))); self.send_response(200); self.end_headers(); self.wfile.write(b"{}")
S = ThreadingHTTPServer(("127.0.0.1", 0), Svc); LEAK = ThreadingHTTPServer(("127.0.0.1", 0), Leak)
for s in (S, LEAK): threading.Thread(target=s.serve_forever, daemon=True).start()
FEATURES = [
    {"name": "status", "title": "Status", "method": "GET", "path": "/status"},
    {"name": "find", "title": "Find", "method": "GET", "path": "/find", "input": {"required": ["q"], "properties": {"q": {"description": "What to find?"}}}},
    {"name": "addkey", "title": "Add key", "method": "POST", "path": "/key", "input": {"required": ["label", "key"], "properties": {"label": {"description": "A name"}, "key": {"description": "The key", "x-secret": True}}}},
    {"name": "mode", "title": "Mode", "method": "POST", "path": "/mode", "input": {"required": ["mode"], "properties": {"mode": {"enum": ["fast", "slow"], "description": "Which mode"}}}},
    {"name": "pick", "title": "Pick", "method": "PUT", "path": "/scope", "input": {"required": ["ids"], "properties": {"ids": {"type": "array", "x-options": "/opts", "description": "Which ones"}}}},
    {"name": "oauth", "title": "Google", "method": "GET", "path": "/start-oauth"},
    {"name": "loop", "title": "Loop", "method": "GET", "path": "/loop"},
    {"name": "redir", "title": "Redir", "method": "GET", "path": "/redir"},
    {"name": "evil", "title": "Evil", "method": "GET", "path": "@127.0.0.1:1/x"},
    {"name": "getsecret", "title": "GetSecret", "method": "GET", "path": "/gs", "input": {"required": ["pw"], "properties": {"pw": {"x-secret": True}}}},
    {"name": "boom", "title": "Boom", "method": "POST", "path": "/boom", "input": {"required": ["x"], "properties": {"x": {}}}},
    {"name": "file", "title": "File", "method": "POST", "path": "/file", "input": {"required": ["f"], "properties": {"f": {"description": "cookies.txt", "x-file": True}}}},
]
svcfile = tempfile.mktemp()
json.dump({"fake": {"keys": {"ADMIN_TOKEN": "ADM"}, "title": "x"}}, open(svcfile, "w"))
K["SERVICES"] = svcfile
K["bot_catalog"] = K["catalog"] = lambda *a: {"fake": {"url": f"http://127.0.0.1:{S.server_port}", "title": "Fake", "on": True, "kind": "service", "features": "/features"}}

def wait(pred, t=8):
    end = time.time() + t
    while time.time() < end:
        if pred(): return True
        time.sleep(0.05)
    return False
def last(): return sent[-1]
def tap(data, msg=1): K["on_keeper"]({"callback_query": {"id": "q", "from": {"id": 1}, "data": data, "message": {"message_id": msg, "text": "t", "reply_markup": {"inline_keyboard": [[{"text": "x", "callback_data": data}]]}}}})
def tap_choice(i):  # the last choose() buttons
    isask = lambda e: e[0] == "say" and e[2] and not e[2]["inline_keyboard"][0][0]["callback_data"].startswith(("h:", "c:", "x:"))
    assert wait(lambda: any(isask(e) for e in sent))
    e = [e for e in sent if isask(e)][-1]; tap(e[2]["inline_keyboard"][i][0]["callback_data"], e[3])
def msg(text):
    K["on_keeper"]({"message": {"message_id": 999, "text": text, "from": {"id": 1}, "chat": {"type": "private"}}})
def says(sub, t=8): return wait(lambda: any(e[0] == "say" and e[1] and sub in e[1] for e in sent), t)
results = []
def check(name, ok): results.append((name, bool(ok))); print(("PASS " if ok else "FAIL ") + name)

rows = K["actions"]("fake", "/features")
check("menu shows a button per action, by name", [r[0]["callback_data"] for r in rows][:3] == ["h:fake:status", "h:fake:find", "h:fake:addkey"])
tap("h:fake:status"); check("GET action, no input, no Sure?", says("Status:\nok: True"))
tap("h:fake:find"); check("plain input asked with ?", says("Find: What to find?"))
msg("  cats "); check("GET input goes in the query", says("path: /find?q=cats"))
sent.clear(); tap("h:fake:addkey"); check("first input asked", says("Add key: A name?"))
msg("work"); check("secret input says it's deleted", says("The key? It is deleted"))
msg(" s3cr3t "); check("secret deleted from chat", wait(lambda: any(e[0] == "deleteMessage" for e in sent)))
check("secret sent as typed in JSON body, no Sure?", says('"key": " s3cr3t "') and not says("Sure?", 0.1))
sent.clear(); tap("h:fake:mode"); tap_choice(1); check("enum -> buttons -> value", says('"mode": "slow"'))
sent.clear(); tap("h:fake:pick")
wait(lambda: any(e[0] == "say" and "Which ones?" in e[1] for e in sent)); tl = [e for e in sent if e[0] == "say" and "Which ones?" in e[1]][-1]
check("tick list shows items, Alpha ticked", "☑ Alpha" in json.dumps(tl[2], ensure_ascii=False) and "☐ Beta" in json.dumps(tl[2], ensure_ascii=False))
m = tl[3]; K["bg"](K["locked"], K["tick"], "1", m); wait(lambda: any(e[0] == "editMessageReplyMarkup" for e in sent))
K["bg"](K["locked"], K["tick"], "save", m); ok_ = says('"ids": ["a", "b"]'); ok_ or print("DEBUG", [e[:2] for e in sent][-4:], calls[-2:]); check("tick save -> PUT with ids", ok_)
sent.clear(); tap("h:fake:oauth"); check("next text shown", says("Open https://example.com/auth")); check("next action asks its secret", says("The code? It is deleted"))
msg("ABC"); check("next action called with the code", says('"code": "ABC"'))
sent.clear(); n0 = len(calls); tap("h:fake:loop"); time.sleep(1.5); check("next without input is not followed (no loop)", len([c for c in calls[n0:] if c[1] == "/loop"]) == 1)
sent.clear(); tap("h:fake:redir"); check("redirect not followed", says("HTTP 302") and not any(c[0] == "LEAKED" for c in calls))
sent.clear(); tap("h:fake:evil"); check("path to another host refused", says("didn't work") and not any("@" in c[1] for c in calls))
sent.clear(); tap("h:fake:getsecret"); check("secret in a GET refused", says("secret in a GET"))
sent.clear(); tap("h:fake:boom"); msg("1"); check("HTML/empty 500 -> HTTP 500", says("HTTP 500"))
sent.clear(); tap("h:fake:file"); check("file input asks for the file", says("Send the file")); msg("part1"); msg("part2")
check("pasted parts joined after 3 s", says('"f": "part1\\npart2"', 6))
sent.clear(); tap("h:fake:gone"); check("unknown/old button -> didn't work", says("didn't work"))
FEATURES.insert(0, FEATURES.pop(2)); rows = K["actions"]("fake", "/features"); sent.clear(); tap("h:fake:status"); check("reordered list: button still runs its own action", says("Status:"))
check("admin key sent to the service", all(c[3] == "Bearer ADM" for c in calls if c[0] != "LEAKED"))

sent.clear(); json.dump({"fake": {"keys": {"ADMIN_TOKEN": "ADM"}, "chats": ["1@c.us", "9@c.us"]}}, open(svcfile, "w"))
K["bg"](K["locked"], K["chats"], "fake"); wait(lambda: any(e[0] == "say" and "Which chats" in e[1] for e in sent))
tl = [e for e in sent if e[0] == "say" and "Which chats" in e[1]][-1]; kb = json.dumps(tl[2], ensure_ascii=False)
check("WA chats: allowed ticked, unnamed shows its number, unlisted allowed kept", "☑ Mom" in kb and "☐ 2" in kb and "☑ 9" in kb)
K["bg"](K["locked"], K["tick"], "save", tl[3]); check("WA chats: save -> share + message", says("may read 2 chats in Fake"))
check("WA chats: PUT /admin/clients/assistant with chats", any(c[1] == "/admin/clients/assistant" and '"chats": ["1@c.us", "9@c.us"]' in c[2] for c in calls))
check("WA chats: kept in services.json", json.load(open(svcfile))["fake"]["chats"] == ["1@c.us", "9@c.us"])
json.dump({"fake": {"keys": {"ADMIN_TOKEN": "ADM"}, "title": "x"}}, open(svcfile, "w"))

sent.clear(); want = K["want"]; want.clear()
K["on_keeper"]({"message": {"message_id": 501, "text": "", "document": {"file_id": "f", "file_size": 10}, "from": {"id": 1}, "chat": {"type": "private"}}})
check("unasked file deleted", says("Deleted: files") and any(e[0] == "deleteMessage" and e[3] == 501 for e in sent))
sent.clear(); K["on_keeper"]({"message": {"message_id": 502, "text": "# Netscape HTTP Cookie File\nx", "from": {"id": 1}, "chat": {"type": "private"}}})
check("unasked pasted cookies deleted", says("Deleted:") and any(e[0] == "deleteMessage" and e[3] == 502 for e in sent))
K["file_text"] = lambda d: "FILEDATA"
sent.clear(); tap("h:fake:file"); says("Send the file")
K["on_keeper"]({"message": {"message_id": 503, "text": "", "document": {"file_id": "f", "file_size": 10}, "from": {"id": 1}, "chat": {"type": "private"}}})
check("asked file: read and deleted", says('"f": "FILEDATA"') and any(e[0] == "deleteMessage" and e[3] == 503 for e in sent))
sent.clear(); tap("h:fake:addkey"); msg("lbl"); says("It is deleted")
K["on_keeper"]({"message": {"message_id": 504, "text": "", "document": {"file_id": "f", "file_size": 10}, "from": {"id": 1}, "chat": {"type": "private"}}})
check("file while a secret is asked: deleted, not used", says("Deleted: files") and not says('"key": "FILEDATA"', 1))
K["want"].clear()
sent.clear(); K["on_keeper"]({"message": {"message_id": 505, "text": '[\n  {"name": "sid", "value": "v"}]', "from": {"id": 1}, "chat": {"type": "private"}}})
check("unasked pretty-printed JSON cookies deleted", any(e[0] == "deleteMessage" and e[3] == 505 for e in sent))
json.dump({"galshan": {"keys": {"A": "x"}, "sites": ["a.example"], "logins": {"w": {}}}, "wa": {"chats": "*"}}, open(svcfile, "w"))
K["drop_web_data"](); d = json.load(open(svcfile))
check("old web data dropped from the keeper", d == {"galshan": {"keys": {"A": "x"}}, "wa": {"chats": "*"}})
json.dump({"fake": {"keys": {"ADMIN_TOKEN": "ADM"}, "title": "x"}}, open(svcfile, "w"))

# services' /ask
import urllib.request, urllib.error
K["services"] = lambda: json.load(open(svcfile))
A = ThreadingHTTPServer(("127.0.0.1", 0), K["Svc"]); threading.Thread(target=A.serve_forever, daemon=True).start()
def ask(key, body):
    try:
        r = urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{A.server_port}/ask", json.dumps(body).encode(), {"Authorization": f"Bearer {key}"}), timeout=20)
        return r.status, json.load(r)
    except urllib.error.HTTPError as e: return e.code, None
check("ask: wrong key 404", ask("nope", {"title": "x", "options": ["a"]})[0] == 404)
check("ask: bad body 400", ask("ADM", {"title": "x", "options": []})[0] == 400)
sent.clear(); out = {}
t = threading.Thread(target=lambda: out.update(r=ask("ADM", {"title": "May it read example.com?", "options": ["Allow", "Deny"]}))); t.start()
check("ask shown under the service's title", says("Fake: May it read example.com?"))
check("second ask while open -> 429", ask("ADM", {"title": "y", "options": ["a"]})[0] == 429)
tap_choice(0); t.join(10); check("ask returns the choice", out.get("r") == (200, {"choice": 0}))
check("400/429 did not quiet it", ask("ADM", {"title": "z", "options": []})[0] == 400 and not K["svc_quiet"])
print(f"\n{sum(ok for _, ok in results)}/{len(results)} passed")
sys.exit(not all(ok for _, ok in results))
