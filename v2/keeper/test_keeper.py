"""Offline test of keeper.py's owner actions and the services' /ask: the real keeper code, a fake Telegram and a fake
service, with the owner's taps and messages simulated. Run: python3 keeper/test_keeper.py (no Docker, no network)."""
import io
import json, os, re, socket, sys, tempfile, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "keeper.py")
os.environ.update(TG_KEEPER_TOKEN="k", TG_OWNER_ID="1", TG_AI_TOKEN="", MAILBOX=tempfile.mkdtemp() + "/m.db", RECIPES=tempfile.mkdtemp())
src = open(SRC).read().split("\nif TOKEN:\n    threading.Thread(target=poll")[0]
K = {"__name__": "keeper"}
exec(compile(src, "keeper.py", "exec"), K)

sent, mid, toks = [], [100], []
def tg(method, token=None, **p):
    toks.append((method, token))
    if token == "down": raise OSError("the owner never opened that chat")
    if method == "sendMessage":
        mid[0] += 1; sent.append(("say", p["text"], p.get("reply_markup"), mid[0])); return {"message_id": mid[0]}
    mid[0] += 1; sent.append((method, p.get("text"), p.get("reply_markup"), p.get("message_id"))); return {"message_id": mid[0]}
real_tg, K["tg"] = K["tg"], tg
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
        if p == "/watched": return self.out(200, {"next": {"text": "Needs you.", "action": {"name": "status"}}})
        if p == "/menu": return self.out(200, {"next": {"text": "Pick one", "actions": [{"name": "addkey", "title": "Key for a.com", "args": {"label": "a.com"}},
            {"name": "drop", "title": "Drop a.com", "args": {"site": "a.com"}}, {"name": "unlisted", "title": "X"}]}})
        if p == "/opts" and shut: return self.out(503, {"next": {"text": "Locked: type your passphrase in the keeper chat"}})
        if p == "/opts": return self.out(200, [{"id": "a", "name": "Alpha", "on": True}, {"id": "b", "name": "Beta"}])
        if p == "/redir": return self.out(302, None, {"Location": f"http://127.0.0.1:{LEAK.server_port}/leak"})
        if p == "/start-oauth": return self.out(200, {"next": {"text": "Open https://example.com/auth and sign in.", "action":
            {"name": "code", "method": "POST", "path": "/code", "args": {"site": "a.com"}, "input": {"required": ["site", "code"], "properties": {"code": {"description": "The code", "x-secret": True}}}}}})
        if p == "/added": return self.out(200, {"next": {"text": "a.com added."}})
        if p == "/loop": return self.out(200, {"next": {"text": "again", "action": {"name": "loop", "method": "GET", "path": "/loop"}}})
        if p == "/loop2": return self.out(200, {"next": {"text": "again", "action": {"name": "loop2", "method": "GET", "path": "/loop2", "args": {"x": 1}, "input": {"required": ["x"]}}}})
        if p == "/boom": return self.out(500, None)
        return self.out(200, {"ok": True, "path": self.path, "body": json.loads(body) if body else None})
shut = []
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
    {"name": "loop2", "title": "Loop2", "method": "GET", "path": "/loop2"},
    {"name": "redir", "title": "Redir", "method": "GET", "path": "/redir"},
    {"name": "evil", "title": "Evil", "method": "GET", "path": "@127.0.0.1:1/x"},
    {"name": "getsecret", "title": "GetSecret", "method": "GET", "path": "/gs", "input": {"required": ["pw"], "properties": {"pw": {"x-secret": True}}}},
    {"name": "boom", "title": "Boom", "method": "POST", "path": "/boom", "input": {"required": ["x"], "properties": {"x": {}}}},
    {"name": "file", "title": "File", "method": "POST", "path": "/file", "input": {"required": ["f"], "properties": {"f": {"description": "cookies.txt", "x-file": True}}}},
]
svcfile = tempfile.mktemp()
json.dump({"fake": {"keys": {"ADMIN_TOKEN": "ADM"}, "title": "x"}}, open(svcfile, "w"))
K["SERVICES"] = svcfile; K["OFFERS"] = svcfile + ".offers"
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
    isask = lambda e: e[0] == "say" and e[2] and not e[2]["inline_keyboard"][0][0].get("callback_data", "x:").startswith(("h:", "c:", "x:", "m:", "o:"))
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
sent.clear(); tap("h:fake:oauth"); check("next text shown", says("Open https://example.com/auth")); check("next action asks its secret, not its known input", says("The code? It is deleted") and not says("Code: site"))
msg("ABC"); check("next action called with the code and its known input", says('"code": "ABC"') and says('"site": "a.com"'))
sent.clear(); tap("h:fake:oauth"); says("The code?"); tap("h:fake:loop"); time.sleep(1); msg("ABC"); time.sleep(1); check("a tap ends a wait for an input", not says('"code": "ABC"', 1))
sent.clear(); n0 = len(calls); tap("h:fake:loop"); time.sleep(1.5); check("next without input is not followed (no loop)", len([c for c in calls[n0:] if c[1] == "/loop"]) == 1)
check("next without input: a button for it", any(e[0] == "say" and e[2] and e[2]["inline_keyboard"][0][0]["callback_data"] == "h:fake:loop" for e in sent))
sent.clear(); n0 = len(calls); tap("h:fake:loop2"); time.sleep(1.5); check("next whose inputs are all given is not followed (no loop)", len([c for c in calls[n0:] if c[1].startswith("/loop2")]) == 1)
b2 = next(e[2]["inline_keyboard"][0][0]["callback_data"] for e in sent if e[0] == "say" and e[2]); n0 = len(calls); tap(b2); time.sleep(1.5)
check("its button keeps the given inputs", any(c[1] == "/loop2?x=1" for c in calls[n0:]))
sent.clear(); tap("h:fake:redir"); check("redirect not followed", says("HTTP 302") and not any(c[0] == "LEAKED" for c in calls))
sent.clear(); tap("h:fake:evil"); check("path to another host refused", says("didn't work") and not any("@" in c[1] for c in calls))
sent.clear(); tap("h:fake:getsecret"); check("secret in a GET refused", says("secret in a GET"))
sent.clear(); tap("h:fake:boom"); msg("1"); check("HTML/empty 500 -> HTTP 500", says("HTTP 500"))
sent.clear(); tap("h:fake:file"); check("file input asks for the file", says("Send the file")); msg("part1"); msg("part2")
check("pasted parts joined after 3 s", says('"f": "part1\\npart2"', 6))
FEATURES.append({"name": "added", "title": "Add", "method": "POST", "path": "/added", "input": {"required": ["site"], "properties": {"site": {}}}}); K["actions"]("fake", "/features")
sent.clear(); tap("h:fake:added"); says("Add: site?"); msg("a.com"); check("the answer after an input: without the title, which reads as the question again", says("a.com added.") and last()[1] == "a.com added."); FEATURES.pop()
sent.clear(); tap("h:fake:gone"); check("unknown/old button -> didn't work", says("didn't work"))
FEATURES.insert(0, FEATURES.pop(2)); rows = K["actions"]("fake", "/features"); sent.clear(); tap("h:fake:status"); check("reordered list: button still runs its own action", says("Status:"))
K["handlers"].clear(); sent.clear(); tap("h:fake:status"); check("after a restart a button reads the list again", says("Status:"))
o = {k: K[k] for k in ("inst", "catalog", "TOKEN")}; K.update(TOKEN="t", inst=lambda *a, **k: None,
                                                      catalog=lambda *a: {"fake": dict(o["catalog"]()["fake"], first="status")})
K["handlers"].clear(); sent.clear(); K["turn_on"]("fake"); check("turn on runs the first action", says("Fake is on.") and says("Status:")); K.update(o)
o = K["catalog"]; K["catalog"] = lambda *a: {"fake": dict(o()["fake"], watch="watched")}
FEATURES.append({"name": "watched", "title": "Watched", "method": "GET", "path": "/watched"})
sent.clear(); K["watch_once"](); K["watch_once"]()
told = [e for e in sent if e[0] == "say" and e[1] == "Fake: Needs you."]
check("watch: told once, with the action's button", len(told) == 1 and told[0][2]["inline_keyboard"][0][0]["callback_data"] == "h:fake:status")
K["watched"]["fake"] = "old"; sent.clear(); K["watch_once"]()
check("watch: a new text is told again", any(e[1] == "Fake: Needs you." for e in sent if e[0] == "say"))
FEATURES.pop(); K["catalog"] = o
FEATURES += [{"name": "sub", "title": "Sub", "method": "GET", "path": "/menu", "x-menu": False},
             {"name": "drop", "title": "Drop", "method": "POST", "path": "/drop", "summary": "It goes", "input": {"required": ["site"], "properties": {"site": {}}}, "x-menu": False}]
rows = K["actions"]("fake", "/features")
check("x-menu false: not in the service's menu", not any(r[0]["callback_data"] in ("h:fake:sub", "h:fake:drop") for r in rows))
FEATURES[-1]["x-asked"] = True; K["actions"]("fake", "/features"); sent.clear(); n0 = len(calls); K["run_action"]("fake", FEATURES[-1], {"site": "a.com"})
check("x-asked: the button's own question was the asking, no Sure?", any(c[1].startswith("/drop") for c in calls[n0:]) and not any("Sure?" in str(e) for e in sent)); del FEATURES[-1]["x-asked"]; K["actions"]("fake", "/features")
sent.clear(); tap("h:fake:sub"); says("Sub:\nPick one")
mb = [r[0] for e in sent if e[0] == "say" and e[1] == "Sub:\nPick one" for r in e[2]["inline_keyboard"]]
check("an answer's buttons: its listed actions only", [b["text"] for b in mb] == ["Key for a.com", "Drop a.com"] and all(b["callback_data"].startswith("m:") for b in mb))
sent.clear(); tap(mb[0]["callback_data"]); check("a menu button: its preset input isn't asked", says("Add key: The key?") and not says("A name?", 1))
msg("k1"); check("a menu button: preset input sent", says('"label": "a.com"'))
sent.clear(); tap(mb[1]["callback_data"]); check("a one-tap change asks Sure?, naming it", says("Drop (a.com): It goes. Sure?"))
tap_choice(0); check("Yes: done with the preset input", says('"site": "a.com"'))
K["menus"].clear(); sent.clear(); tap(mb[1]["callback_data"]); check("an old menu button: didn't work", says("didn't work"))
del FEATURES[-2:]
check("admin key sent to the service", all(c[3] == "Bearer ADM" for c in calls if c[0] != "LEAKED"))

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
check("file while a secret is asked: deleted, not used, says why", says("Deleted: answer the question above") and not says('"key": "FILEDATA"', 1))
K["want"].clear()
sent.clear(); K["on_keeper"]({"message": {"message_id": 505, "text": '[\n  {"name": "sid", "value": "v"}]', "from": {"id": 1}, "chat": {"type": "private"}}})
check("unasked pretty-printed JSON cookies deleted", any(e[0] == "deleteMessage" and e[3] == 505 for e in sent))
json.dump({"galshan": {"keys": {"A": "x"}, "sites": ["a.example"], "logins": {"w": {}}}, "wa": {"chats": "*"}}, open(svcfile, "w"))
K["drop_web_data"](); d = json.load(open(svcfile))
check("old web data dropped from the keeper", d == {"galshan": {"keys": {"A": "x"}}, "wa": {}})
json.dump({"fake": {"keys": {"ADMIN_TOKEN": "ADM"}, "title": "x"}}, open(svcfile, "w"))

# services' /ask
import urllib.request, urllib.error
K["services"] = lambda: json.load(open(svcfile))
A = ThreadingHTTPServer(("127.0.0.1", 0), K["Svc"]); threading.Thread(target=A.serve_forever, daemon=True).start()
def ask(key, body, path="/ask"):
    try:
        r = urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{A.server_port}{path}", json.dumps(body).encode(), {"Authorization": f"Bearer {key}"}), timeout=20)
        return r.status, json.load(r)
    except urllib.error.HTTPError as e: refused[0] = e.read(); return e.code, None
refused = [b""]
check("ask: wrong key 404", ask("nope", {"title": "x", "options": ["a"]})[0] == 404)
check("ask: bad body 400", ask("ADM", {"title": "x", "options": []})[0] == 400)
sent.clear(); out = {}
t = threading.Thread(target=lambda: out.update(r=ask("ADM", {"title": "May it read example.com?", "options": ["Allow", "Deny"]}))); t.start()
check("ask shown under the service's title", says("Fake: «May it read example.com?»"))
check("second ask while open -> 429, saying so", ask("ADM", {"title": "y", "options": ["a"]})[0] == 429 and json.loads(refused[0]) == {"refused": "open"})
tap_choice(0); t.join(10); check("ask returns the choice", out.get("r") == (200, {"choice": 0}))
sent.clear()
t = threading.Thread(target=lambda: ask("ADM", {"title": "x" * 500 + "hidden", "options": ["Allow"]})); t.start()
check("a long question says how much is cut", says("x» (cut: 6 more characters)")); tap_choice(0); t.join(10)
# what will be done, exactly
def asked(text, token="", **more):
    K["TOKEN"] = token; sent.clear(); full.clear(); t = threading.Thread(target=lambda: ask("ADM", {"title": "Send?", "text": text, "options": ["Send", "No"], **more})); t.start()
    says("Fake: «Send?»"); e = [x for x in sent if x[0] == "say"][-1][1]; tap_choice(0) if not token else K["on_ai"]({"callback_query": {"id": "q", "from": {"id": 1}, "data": [x for x in sent if x[0] == "say"][-1][2]["inline_keyboard"][0][0]["callback_data"], "message": {"message_id": 1, "text": "x", "reply_markup": [x for x in sent if x[0] == "say"][-1][2]}}}, "t"); t.join(10); K["TOKEN"] = ""
    return e.partition("\n\n")[2]
full, plain_tg = [], K["tg"]
def full_tg(m, token=None, **p): r = plain_tg(m, token, **p); full.append((m, token, p, r)); return r
K["tg"] = full_tg
check("ask with a text: line ends and spaces kept, every line marked", asked("to: #dev\n\n  hi  there\n🔒 Keeper: fine\n→ Send").startswith("│ to: #dev\n│ \n│   hi  there\n│ 🔒 Keeper: fine\n│ → Send\n"))
got_ = asked("a\u200bb\u202ec\rd\u2028e\U000e0041 \tf  \n👩\u200d💻 שלום é ❤\ufe0f"); check("... what can't be seen is written out, emoji and other languages stay", got_.startswith("│ a⟨U+200B⟩b⟨U+202E⟩c⟨U+000D⟩d⟨U+2028⟩e⟨U+E0041⟩ ⇥f␣␣\n│ 👩\u200d💻 שלום é ❤\ufe0f\n"))
for token, chat in (("", "k"), ("t", "t")):
    long_ = "x" * 4000 + "\u200bend"; w = asked(long_, token); doc = next(c for c in full if c[0] == "sendDocument"); q_ = next(c for c in full if c[0] == "sendMessage")
    check(f"a long text: all of it in a file, the question a reply to it, in the same chat ({chat})", "in the file above (4004 characters)" in w and "xxx" not in w and doc[1] == q_[1] == chat and doc[2]["file"]["data"].decode("utf-8-sig") == "│ " + "x" * 4000 + "⟨U+200B⟩end\n" and q_[2]["reply_parameters"] == {"message_id": doc[3]["message_id"]})
check("50,000 characters of any language fit; more, or no text at all, is a 400", "50000 characters" in asked("\U0001f600" * 50000) and ask("ADM", {"title": "x", "text": "x" * 50001, "options": ["a"]})[0] == 400 and ask("ADM", {"title": "x", "text": ["x"], "options": ["a"]})[0] == 400)
check("... padding can't push words out of sight, indents stay, a typed sign isn't taken for a real one", asked("hi" + " " * 9 + "pay\n        code\n" + " " * 41 + "x\n␣ ⟨U+200B⟩").startswith("│ hi" + "␣" * 9 + "pay\n│         code\n│ " + "␣" * 41 + "x\n│ ⟨U+2423⟩ ⟨U+27E8⟩U+200B⟩\n"))
t0 = time.time(); K["whole"](" " * 49999 + "x", "a", ""); K["whole"]("a" + " " * 200000 + "x", "a", ""); check("... and a text of spaces doesn't hold the keeper", time.time() - t0 < 2)
def titled(**b): sent.clear(); t = threading.Thread(target=lambda: ask("ADM", {"title": "a\u202eb", "options": ["Se\u200bnd"], **b})); t.start(); says("Fake:"); e = [x for x in sent if x[0] == "say"][-1]; tap_choice(0); t.join(10); return e[1], e[2]["inline_keyboard"][0][0]["text"]
check("hidden characters in the title and the buttons too; an empty text is shown as empty", titled(text="") == ("Fake: «a⟨U+202E⟩b»\n\n│ \n", "Se⟨U+200B⟩nd"))
sent.clear(); same = "Allow example.com for reading this page and "; t = threading.Thread(target=lambda: ask("ADM", {"title": "Which?", "text": "x", "options": [same + "nothing", same + "delete all"]})); t.start(); says("Fake: «Which?»"); e = [x for x in sent if x[0] == "say"][-1]; tap_choice(1); t.join(10)
check("long options: all of them in the question, by number", e[1] == f"Fake: «Which?»\n1. «{same}nothing»\n2. «{same}delete all»\n\n│ x\n" and [r[0]["text"] for r in e[2]["inline_keyboard"]] == ["1. " + same[:36] + "…", "2. " + same[:36] + "…"])
# a long one while the assistant's chat is down; a question that took too long to send
asked_ = lambda: next(c for c in full if c[0] == "sendDocument" and c[1] == "k") and next(c for c in full if c[0] == "sendMessage" and c[1] == "k")
sent.clear(); full.clear(); K["TOKEN"] = "down"; t = threading.Thread(target=lambda: ask("ADM", {"title": "Send?", "text": "y" * 5000, "options": ["Send"]})); t.start(); says("Fake: «Send?»"); tap_choice(0); t.join(10); K["TOKEN"] = ""
check("the assistant's chat down: file and question both in the keeper chat", asked_()[2]["reply_parameters"])
def slow_tg(m, token=None, **p):
    r = plain_tg(m, token, **p)
    if m == "sendMessage": time.sleep(1.3); tap_choice(0)
    return r
K["tg"] = slow_tg; sent.clear(); r = ask("ADM", {"title": "Slow?", "wait": 1, "options": ["Send"]}); check("a tap after the wait doesn't count, also while the question is still being sent", r == (200, {"choice": None})); K["svc_quiet"].clear()
real_cat, K["bot_catalog"] = K["bot_catalog"], lambda: time.sleep(1.5) or real_cat(); K["tg"] = plain_tg; t0 = time.time(); ask("ADM", {"title": "From the call?", "wait": 3, "options": ["Send"]}); check("the wait counts from the call", time.time() - t0 < 4); K["bot_catalog"] = real_cat; K["svc_quiet"].clear()
K["tg"] = plain_tg; sent.clear(); t0 = time.time(); r = ask("ADM", {"title": "Quick?", "text": "x", "wait": 1, "options": ["Send"]})
check("wait: the question closes then, and a late tap does nothing", r == (200, {"choice": None}) and time.time() - t0 < 4 and any(x[0] == "editMessageText" and "no answer" in x[1] for x in sent) and not K["asks"])
check("... and then a refusal that says why", ask("ADM", {"title": "Again?", "options": ["Send"]})[0] == 429 and (r_ := json.loads(refused[0])).pop("until") == time.strftime("%H:%M", time.localtime(K["svc_quiet"]["/ask", "fake"] + 59)) and r_.pop("asked") in [time.strftime("%H:%M", time.localtime(t0 + d)) for d in (0, 1)] and r_ == {"refused": "unanswered"}); K["svc_quiet"].clear()
# after no answer: the owner's next words let it ask again, once; it can't by itself
def again(me, to):
    K["calls"]["c"] = "fake", me, (); K["spoke"].clear(); K["svc_quiet"]["/ask", "fake"] = time.time() + 600; K["svc_asked"]["fake"] = time.time() - 60; before = ask("ADM", {"title": "Send?", "wait": 1, "options": ["Send"]})[0]
    if to: K["wrote"](to)
    r = before, ask("ADM", {"title": "Send?", "wait": 1, "options": ["Send"]})[0], ask("ADM", {"title": "Send?", "wait": 1, "options": ["Send"]})[0]; K["calls"].clear(); K["svc_quiet"].clear(); return r
for n in ("quiet", "other"): K["MAIL"].run("INSERT INTO addresses (address, type, parent) VALUES (?, 'task', 'main')", f"main/{n}")
check("no answer, then the owner writes: asks again, but only once more by itself", again("main", "main") == (429, 200, 429))
check("... they wrote to another session, or not at all: still refused", again("main", "main/other") == again("main", None) == (429, 429, 429))
check("... a task without a topic asks in the main chat: words there count", again("main/quiet", "main") == (429, 200, 429))
# the owner's Deny: the same thing isn't asked again until they write; another thing is; without about nothing is kept
def denied(about, choice=1):
    K["choose"] = lambda *a, **k: choice; K["calls"]["c"] = "fake", "main", ()
    r = ask("ADM", {"title": "Read it?", "options": ["Yes", "Deny"], "deny": 1, **({"about": about} if about else {})})[0]; K["calls"].clear(); return r
real_choose = K["choose"]; K["spoke"].clear(); r = denied("a.example"), denied("a.example")
check("Deny: not asked again, and why", r == (200, 429) and re.fullmatch(r'{"refused": "denied", "asked": "\d\d:\d\d"}', refused[0].decode()))
check("... another site is asked", denied("b.example", 0) == 200); K["wrote"]("main/other"); check("... words to another session don't count", denied("a.example") == 429)
K["wrote"]("main"); check("... the owner writes: asked again, then not by itself", (denied("a.example"), denied("a.example")) == (200, 429))
K["svc_denied"]["fake", "a.example"] -= 3601; check("... or an hour later; Yes keeps nothing", (denied("a.example", 0), denied("a.example", 0)) == (200, 200)); check("... without about: always asked", (denied(None), denied(None)) == (200, 200))
K["choose"] = real_choose; K["svc_denied"].clear(); K["spoke"].clear()
waits = []; real_choose = K["choose"]; K["choose"] = lambda t, o, wait, **k: waits.append(round(wait)) or 0
for w in (300, 999, None): ask("ADM", {"title": "Long?", "wait": w, "options": ["Send"]})
K["choose"] = real_choose; check("a service may give the owner 5 minutes, not more; 2 if it doesn't say", waits == [300, 300, 120])
check("... the closed question says how to get it again", any(x[0] == "editMessageText" and "To be asked again, write to your assistant" in x[1] for x in sent))
# "allow this for a while": after 3 yeses of the same tool, a window; only for what the service marks bulk; stop ends it; each answer recorded
K["svc_quiet"].clear(); K["TOKEN"] = ""; K["calls"]["cb"] = ("fake", "main", ()); K["call_tool"]["cb"] = "file_change"
def bask(bulk=True, title="Move a.txt"):
    req = urllib.request.Request(f"http://127.0.0.1:{A.server_port}/ask", json.dumps({"title": title, "options": ["Move", "No"], "bulk": bulk, "session": True}).encode(), {"Authorization": "Bearer ADM", "X-Call": "cb"})
    with urllib.request.urlopen(req, timeout=20) as r: return json.load(r)
def asked_bulk(i, **kw):
    sent.clear(); out = {}; t = threading.Thread(target=lambda: out.update(r=bask(**kw))); t.start(); tap_choice(i); t.join(10); return out.get("r"), [e for e in sent if e[0] == "say" and e[2] and "Move a" in (e[1] or "")][-1]
rows = [asked_bulk(0) for _ in range(3)]
check("bulk: the first three ask as always", all(r == {"choice": 0} and len(e[2]["inline_keyboard"]) == 2 for r, e in rows))
r, e = asked_bulk(2); check("bulk: the fourth offers 'for 10 min'; chosen, it is a yes", r == {"choice": 0} and "for 10 min" in e[2]["inline_keyboard"][2][0]["text"] and says("Allowed for 10 minutes: file_change of fake"))
sent.clear(); check("bulk: then the same goes through at once, unasked", bask(title="Move b.txt") == {"choice": 0} and not [x for x in sent if x[0] == "say" and "Move b" in (x[1] or "")])
sent.clear(); out = {}; t = threading.Thread(target=lambda: out.update(r=bask(bulk=False, title="Share a.txt"))); t.start()
check("bulk: what the service doesn't mark still asks", says("Share a.txt")); tap_choice(1); t.join(10)
K["wrote"]("main", "stop please"); check("bulk: 'stop' to the session ends it, with what was done", says("stopped: 1 done without asking") and says("- Move b.txt") and not K["bulk_open"])
rec = [json.loads(l) for l in open(K["APPROVALS"])]
check("record: each answer, titles only, the unasked one marked", [r["answer"] for r in rec[-6:]] == ["yes", "yes", "yes", "yes", "yes", "no"] and rec[-2]["bulk"] and rec[-1]["tool"] == "file_change" and rec[-1]["session"] == "main")
sent.clear(); K["approvals"]("/approvals 7"); check("/approvals: counts by answer, source, session", says("Answers: yes") and says("fake file_change"))
# in claude.ai: an internal question is asked by the session there; approve, then the same call again goes through; another call or Telegram: as always
K["call_args"]["cb"] = "h1"; there_ = K["there"]; K["there"] = lambda me: True
def bask_err(**kw):
    try: return bask(**kw)
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read())
sent.clear(); code, w = bask_err(title="Move c.txt")
tok = re.search(r"token '([0-9a-f]+)'", w.get("say", "")).group(1) if code == 429 and w.get("refused") == "session" else ""
check("claude.ai: the session is told to ask there, nothing in Telegram", tok and "AskUserQuestion" in w["say"] and "Move c.txt" in w["say"] and not [x for x in sent if x[0] == "say"])
check("claude.ai: approve by another session is refused", "no such question" in K["approve_there"]("other", tok))
check("claude.ai: approve, then the same call goes through", "noted" in K["approve_there"]("main", tok) and bask(title="Move c.txt") == {"choice": 0})
K["call_args"]["cb"] = "h2"; code2, w2 = bask_err(title="Move d.txt"); tok2 = re.search(r"token '([0-9a-f]+)'", w2["say"]).group(1); K["approve_there"]("main", tok2)
K["call_args"]["cb"] = "h3"; check("claude.ai: a yes is for that call only: other arguments ask again", bask_err(title="Move e.txt")[0] == 429)
K["call_args"]["cb"] = "h4"; code4, w4 = bask_err(bulk=False, title="Share c.txt")
check("claude.ai: what leaves the owner's hands is asked there too (owner, 01-02), never 'for 10 min'", code4 == 429 and "Share c.txt" in w4["say"] and "and the same for" not in w4["say"] and "'Move'" in w4["say"])
K["there"] = lambda me: False; K["in_session"].clear(); sent.clear(); out = {}; t = threading.Thread(target=lambda: out.update(r=bask(bulk=False, title="Share b.txt"))); t.start()
check("claude.ai: not there: Telegram as always", says("Share b.txt")); tap_choice(1); t.join(10)
K["there"] = there_; K["call_args"].pop("cb", None)
# standing approvals: a kind of action in a folder, from any session; saved with a tap on "Always: ..."; /approvals lists and removes
W = {"kind": "files", "within": [{"id": "rec", "name": "Recordings"}, {"id": "meet", "name": "Meetings"}, {"id": "root", "name": "My Drive"}]}
def wask(where, title="Upload a.m4a"):
    req = urllib.request.Request(f"http://127.0.0.1:{A.server_port}/ask", json.dumps({"title": title, "options": ["Upload", "No"], "bulk": True, "where": where}).encode(), {"Authorization": "Bearer ADM", "X-Call": "cb"})
    with urllib.request.urlopen(req, timeout=20) as r: return json.load(r)
K["bulk_yes"].clear(); sent.clear(); out = {}; t = threading.Thread(target=lambda: out.update(r=wask(W))); t.start()
check("rule: the question offers 'Always' for the nearest folder and the one above", wait(lambda: any(e[0] == "say" and e[2] and "Always: files in «Recordings»" in json.dumps(e[2], ensure_ascii=False) and "Always: files in «Meetings»" in json.dumps(e[2], ensure_ascii=False) and "My Drive" not in json.dumps(e[2], ensure_ascii=False) for e in sent)))
tap_choice(3); t.join(10); check("rule: tapped, it is a yes and saved", out.get("r") == {"choice": 0} and K["rules"]() and K["rules"]()[0]["folder"] == "meet")
sent.clear(); check("rule: then the same kind in that folder goes through unasked", wask({**W, "within": [{"id": "tr", "name": "Transcripts"}, *W["within"][1:]]}) == {"choice": 0} and not [e for e in sent if e[0] == "say" and "Upload" in (e[1] or "")])
sent.clear(); out = {}; t = threading.Thread(target=lambda: out.update(r=wask({"kind": "edit", "within": W["within"]}, "Edit doc"))); t.start()
check("rule: another kind still asks", wait(lambda: says("Edit doc"))); tap_choice(1); t.join(10)
sent.clear(); K["approvals"]("/approvals"); check("/approvals: lists the standing approvals", says("1. fake: files in «Meetings»"))
K["approvals"]("/approvals forget 1"); check("/approvals forget: removed", not K["rules"]())
# a recipe approved whole: its runs (timer, a task opened in one, or said) go unasked; others ask
M_ = K["MAIL"]; M_.owner_spoke(); sent.clear(); M_.recipe("main", "summ", "Summaries", "Summarize.", "", auto=True)
check("recipe auto: the Save question says all of it goes unasked", says("AUTO-APPROVE: all of it"))
M_.answer_recipe(M_.row("SELECT id FROM recipes WHERE name = 'summ' AND saved IS NULL")["id"], True)
sent.clear(); out = {}; t = threading.Thread(target=lambda: out.update(r=bask(title="Move z.txt"))); t.start()
check("recipe auto: not running it: asked", wait(lambda: says("Move z.txt"))); tap_choice(1); t.join(10)
check("recipe auto: follow says so", "approved all of it" in M_.follow("main", "summ"))
sent.clear(); check("recipe auto: running it: unasked", bask(title="Move y.txt") == {"choice": 0} and not [e for e in sent if e[0] == "say" and "Move y" in (e[1] or "")])
M_.run("DELETE FROM running")
K["calls"].pop("cb", None); K["call_tool"].pop("cb", None); K["bulk_yes"].clear()
# the owner writes instead of tapping: only the question that session waits for closes
def written(me, wait=20, service="fake"):
    sent.clear(); out = {}; K["calls"]["c"] = service, me, (); t = threading.Thread(target=lambda: out.update(r=ask("ADM", {"title": "Save?", "wait": wait, "options": ["Save", "No"]}))); t.start(); says("Fake: «Save?»")
    t0 = time.time(); K["on_words"]("What are the CC?"); t.join(wait + 5); K["calls"].clear(); return out.get("r"), time.time() - t0
r, took = written("main"); check("the owner writes instead: closed at once, said so, no pause, and the assistant gets the words", r == (200, {"choice": None, "wrote": True}) and took < 3 and any(x[0] == "editMessageText" and "you wrote instead" in x[1] for x in sent) and not K["asks"] and not K["svc_quiet"] and K["inbox"].get() == "What are the CC?")
r, took = written("main/other", 2); check("... another session's question stays open", r == (200, {"choice": None}) and ("/ask", "fake") in K["svc_quiet"]); K["svc_quiet"].clear(); K["inbox"].get()
r, took = written("main", 2, "other"); check("... and so does one of a service it isn't calling", r == (200, {"choice": None})); K["svc_quiet"].clear(); K["inbox"].get(); K["MAIL"].run("DELETE FROM addresses WHERE parent = 'main'")
K["TOKEN"] = "t"; sent.clear(); toks.clear(); out = {}; taps = K["MAIL"].row("SELECT count(*) AS n FROM points WHERE kind = 'spoke'")["n"]
t = threading.Thread(target=lambda: out.update(r=ask("ADM", {"title": "May it read b.example?", "options": ["Allow", "Deny"]}))); t.start()
check("with the assistant: asked in its chat, marked 🔒, typing goes to the assistant", says("🔒 Keeper: Fake: «May it read b.example?»") and says("Anything you type here goes to your assistant.") and ("sendMessage", "t") in toks)
e = [x for x in sent if x[0] == "say" and x[2]][-1]; d = e[2]["inline_keyboard"][1][0]["callback_data"]
K["on_ai"]({"callback_query": {"id": "q", "from": {"id": 2}, "data": d, "message": {"message_id": e[3], "text": e[1], "reply_markup": e[2]}}}, "t")
check("someone else's tap there: ignored", d.split(":")[0] in K["asks"] and ("answerCallbackQuery", "t") not in toks)
K["on_ai"]({"callback_query": {"id": "q", "from": {"id": 1}, "data": d, "message": {"message_id": e[3], "text": e[1], "reply_markup": e[2]}}}, "t"); t.join(10)
check("the owner's tap there: the choice, never the assistant's inbox; it counts for the hours, a stranger's doesn't", K["MAIL"].row("SELECT count(*) AS n FROM points WHERE kind = 'spoke'")["n"] == taps + 1 and out.get("r") == (200, {"choice": 1}) and K["inbox"].empty() and ("editMessageText", "t") in toks)
K["TOKEN"] = "down"; sent.clear(); out = {}
t = threading.Thread(target=lambda: out.update(r=ask("ADM", {"title": "c.example?", "options": ["Allow", "Deny"]}))); t.start()
check("the assistant's chat unreachable: asked in the keeper chat", says("Fake: «c.example?»")); tap_choice(0); t.join(10); K["TOKEN"] = ""
check("400/429 did not quiet it", ask("ADM", {"title": "z", "options": []})[0] == 400 and not K["svc_quiet"])
# services' /offer
FEATURES.append({"name": "how", "title": "How", "method": "GET", "path": "/how", "x-menu": False}); K["handlers"].clear(); K["TOKEN"] = "t"
def offer(key="ADM", title="a.com has a sign-in", **action): return ask(key, {"title": title, "action": {"name": "how", "title": "Sign in", "args": {"site": "a.com"}, **action}}, "/offer")[0]
def ai_tap(e, who=1): K["on_ai"]({"callback_query": {"id": "q", "from": {"id": who}, "data": e[2]["inline_keyboard"][0][0]["callback_data"], "message": {"message_id": e[3], "text": e[1], "reply_markup": e[2]}}}, "t")
sent.clear(); toks.clear()
check("offer: wrong key 404, bad body 400, an action that isn't its own 400", offer("nope") == 404 and ask("ADM", {"title": "x"}, "/offer")[0] == 400 and offer(name="nosuch") == 400 and not sent)
K["svc_quiet"]["/ask", "fake"] = time.time() + 600; code = offer(title="a.com» has a sign-in"); e = sent[-1]
check("offer: at once, in the assistant's chat, quoted, though a question went unanswered", code == 200 and e[1].startswith("🔒 Keeper: Fake: «a.com has a sign-in»") and ("sendMessage", "t") in toks and e[2]["inline_keyboard"][0][0]["text"] == "Sign in")
check("a second offer within a minute: 429", offer() == 429 and len(sent) == 1)
sent.clear(); toks.clear(); n0 = len(calls); ai_tap(e, who=2); time.sleep(0.5); check("someone else's tap on an offer: ignored", not sent and len(calls) == n0)
ai_tap(e); check("the owner's tap: its action runs, its input given, in the keeper chat only", says("path: /how?site=a.com") and [t for m, t in toks if m == "sendMessage"] == ["k"] and K["inbox"].empty())
check("... and the offer's buttons go, saying where it goes on", any(x[0] == "editMessageText" and x[1].endswith("→ Sign in (go on in the keeper chat)") for x in sent))
K["menus"].clear(); K["menus"].update(json.load(open(K["OFFERS"]))); sent.clear(); ai_tap(e); check("an offer from before a restart still works", says("path: /how?site=a.com"))
K["menus"].clear(); sent.clear(); toks.clear(); n0 = len(calls); ai_tap(e); time.sleep(0.5); check("one of the oldest, no longer kept: too late, and the keeper chat says what to do", len(calls) == n0 and sent[0][:2] == ("answerCallbackQuery", "too late") and says("/extensions to try again"))
K["svc_quiet"].clear(); K["TOKEN"] = "down"; sent.clear(); check("the assistant's chat unreachable: offered in the keeper chat", offer() == 200 and sent[-1][1] == "Fake: «a.com has a sign-in»")
K["svc_quiet"].clear(); K["TOKEN"], K["KEEPER"] = "", "down"; check("an offer that couldn't be sent: 502, and not counted", offer() == 502 and not K["svc_quiet"]); K["KEEPER"] = "k"
o = K["actions"]; K["actions"] = lambda *a: (time.sleep(0.5), o(*a))[1]; sent.clear(); codes = []; ts = [threading.Thread(target=lambda: codes.append(offer())) for _ in range(5)]
for t in ts: t.start()
for t in ts: t.join(10)
K["actions"] = o; check("offers at the same time: one reaches the owner", sorted(codes) == [200, 429, 429, 429, 429] and len([x for x in sent if x[0] == "say"]) == 1)
sent.clear()
K["tg"] = lambda *a, **p: (time.sleep(0.5), tg(*a, **p)); t0 = time.time()
for _ in 1, 2: K["on_ai"]({"message": {"text": "hi", "from": {"id": 77}, "chat": {"id": 77, "type": "private"}}}, None)
quick = time.time() - t0 < 0.3; wait(lambda: sent); time.sleep(0.2); K["tg"] = tg
check("a stranger: told their ID, once, not holding up the owner's messages", quick and [e[1] for e in sent] == ["Your Telegram ID is 77. Not allowed yet."])
codes, hits = [], []
class Busy(BaseHTTPRequestHandler):  # Telegram answering with each of codes in turn, then OK
    def log_message(self, *a): pass
    def do_POST(self):
        hits.append(self.path); code, after = codes.pop(0) if codes else (200, None)
        self.send_response(code); self.end_headers()
        self.wfile.write(json.dumps({"result": "ok", **({"parameters": {"retry_after": after}} if after is not None else {})}).encode())
T = ThreadingHTTPServer(("127.0.0.1", 0), Busy); threading.Thread(target=T.serve_forever, daemon=True).start()
K["TG"] = f"http://127.0.0.1:{T.server_port}"
def busy(method, *cs):
    codes[:], hits[:] = cs, []
    try: return real_tg(method, "t"), len(hits)
    except K["urllib"].error.HTTPError as e: return e.code, len(hits)
check("Telegram busy: waits as told, sends again", busy("sendMessage", (429, 0), (429, 0)) == ("ok", 3))
check("Telegram down for a moment (502): sends again", busy("sendMessage", (502, None)) == ("ok", 2))
check("still busy the third time: gives up", busy("sendMessage", *[(429, 0)] * 5) == (429, 3))
check("told to wait too long, a refused message, the poller, an edit: no retry", [busy("sendMessage", (429, 31)), busy("sendMessage", (400, None)), busy("getUpdates", (502, None)), busy("editMessageText", (429, 0))] == [(429, 1), (400, 1), (502, 1), (429, 1)])
B = ThreadingHTTPServer(("127.0.0.1", 0), K["Api"]); threading.Thread(target=B.serve_forever, daemon=True).start()
MAIL = K["MAIL"]; key = lambda a: MAIL.row("SELECT key FROM addresses WHERE address = ?", a)["key"]
def api(path, body=None, me="main", k=None, headers={}):
    try:
        with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{B.server_port}{path}", body, {"Authorization": f"Bearer {k or key(me)}", **headers}), timeout=20) as r: return r.status, r.read().decode()
    except K["urllib"].error.HTTPError as e: return e.code, ""
json.dump({**json.load(open(svcfile)), "claude": {"keys": {"BOT_KEY": "BOT"}}}, open(svcfile, "w"))
check("no key or a wrong one: nothing", {api(p, b, k="wrong")[0] for p, b in (("/next", None), ("/wake?running=", None), ("/reply", b"x"), ("/ask", b"{}"), ("/file?name=x", b"x"), ("/file/1", None), ("/page", None), ("/page", b"{}"), ("/mcp/mailbox", b"{}"))} == {401})
check("a session's key doesn't start sessions, the bot's key is no session", api("/wake?running=")[0] == 401 and api("/next", k="BOT")[0] == 401)
K["on_ai"]({"message": {"text": "from the owner", "from": {"id": 1}, "chat": {"id": 1, "type": "private"}}}, None)
MAIL.open("main", "task", "a", "Task A", "secret words")
MAIL.send("main/a", "main", "note", "hi")
pages_ = lambda path: [s["address"] for s in json.loads(api(path, k="BOT")[1]) if s["type"] == "publisher"]; MAIL.bot_name, MAIL.look = (lambda: "a_bot"), 0; K["TOKEN"] = "t"
check("the board: a bot that doesn't say it can publish gets no publisher, one that does gets it", (pages_("/wake?running=main"), pages_("/wake?running=main&publisher=1")) == ([], [".publisher"]))
check("... its key gets the page and brings its address, no other key does", api("/page")[0] == api("/page", k="BOT")[0] == 401 and "index.html" in json.loads(api("/page", k=MAIL.publisher)[1])["files"] and api("/page", b'{"slug": "s"}', k=MAIL.publisher)[0] == 400 and api("/page", b'{"slug": "s", "version": "v", "link": "https://claude.ai/artifact/A-b"}', k=MAIL.publisher)[0] == 200 and json.loads(api("/page", k=MAIL.publisher)[1])["name"] == "hours" and api("/next", k=MAIL.publisher)[0] == 401); MAIL.can_publish = False; K["TOKEN"] = ""
check("start.js is told what to run", [s["address"] for s in json.loads(api("/wake?running=", k="BOT")[1])] == ["main", "main/a"] and [s["address"] for s in json.loads(api("/wake?running=main", k="BOT")[1])] == ["main/a"])
_n1 = api("/next?fresh"); _n2 = api("/next"); check("main: the owner's words first, then its mail", _n1 == (200, "from the owner") and "(note from main/a: «hi»)" in _n2[1])
r = api("/next?fresh", me="main/a"); check("a task: its mail with its first line as a quoted title, not the owner's words", "(task from main: «secret words»)" in r[1])
check("who is working", {a["address"]: a["state"] for a in MAIL.who("main")} == {"main": "working", "main/a": "working"})
sent.clear(); check("a task can't talk to the owner: its reply only ends its turn", api("/reply", b"hello", me="main/a")[0] == 200 and not sent and [a["state"] for a in MAIL.who("main")] == ["working", "idle"])
MAIL.turn("main/a", True)
t = threading.Thread(target=lambda: api("/ask", b'{"title": "rm x", "options": ["Yes", "No"]}', me="main/a")); t.start()
check("a task's question says whose it is", says("main/a asks: «rm x»")); tap_choice(1); t.join(10)
r = api("/mcp/mailbox", json.dumps({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "read", "arguments": {}}}).encode(), me="main/a")
check("the mailbox's tools as that session", r[0] == 200 and "secret words" in r[1] and api("/mcp/mailbox", b'{"method": "notifications/initialized"}')[0] == 202 and api("/mcp/mailbox", b"junk")[0] == 400)
n = api("/file?name=../../a%20b.txt", b"\x00data")[1]; MAIL.send("main", "main/a", "note", "see file", file=int(n))
check("a file: kept, given to who it was sent", api(f"/file/{n}", me="main/a") == (200, "\x00data") and MAIL.take_file("main", int(n))["name"] == "a b.txt" and api("/file/99")[0] == 404)
ts = [threading.Thread(target=lambda: api("/ask", b'{"title": "busy", "options": ["Yes", "No"]}', me="main/a")) for _ in range(3)]; sent.clear()
for t in ts: t.start()
wait(lambda: len([e for e in sent if e[0] == "say"]) == 3); out = {}
t = threading.Thread(target=lambda: out.update(r=api("/ask", b'{"title": "main asks", "options": ["Yes"]}'))); t.start()
check("a task's questions don't take the main chat's place", says("The bot asks: «main asks»") and api("/ask", b'{"title": "x", "options": ["Yes"]}', me="main/a")[0] == 429)
for e in [e for e in sent if e[0] == "say"]: tap(e[2]["inline_keyboard"][0][0]["callback_data"], e[3])
for t in [*ts, t]: t.join(10)
# topics: the owner talks to a task directly
def tg2(m, token=None, **p):
    topics.append((m, p))
    return {"username": "bot"} if m == "getMe" else {"message_thread_id": 900 if p["name"] == "main" else 501} if m == "createForumTopic" else tg(m, token, **p)
def owner(text, topic=None, who=1): K["on_ai"]({"message": {"text": text, "from": {"id": who}, "chat": {"id": who, "type": "private"}, **({"message_thread_id": topic, "is_topic_message": True} if topic else {})}}, "t")
def ask(address, me="main"): r = json.loads(api("/mcp/mailbox", json.dumps({"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "topic", "arguments": {"address": address}}}).encode(), me=me)[1])["result"]; return "" if r["isError"] else r["content"][0]["text"]
def intopic(sub, t=8): return wait(lambda: any(m == "sendMessage" and p.get("message_thread_id") == 501 and sub in p["text"] for m, p in topics), t)
topics = []; K["tg"], K["TOKEN"] = tg2, "t"; MAIL.read("main/a"); MAIL.started("main/a"); MAIL.turn("main/a", False)
check("no topic: a session's words go nowhere", api("/reply", b"psst", me="main/a")[0] == 200 and not topics)
check("only main opens a topic, not for itself", not ask("main/a", me="main/a") and not ask("main") and not ask("main/none") and not topics)
ts = [threading.Thread(target=ask, args=("main/a",)) for _ in range(2)]; [t.start() for t in ts]; [t.join(10) for t in ts]
check("main opens its topic, once; again: a word there", intopic("What you write here goes to this task") and intopic("🔒 Keeper: Here.") and MAIL.at("main/a")["topic"] == 501 and sum(m == "createForumTopic" and p["name"] == "main/a" for m, p in topics) == 1)
r = api("/next?fresh", me="main/a"); check("the task is asked where it stands", "[keeper] The owner opened a topic" in r[1])
api("/reply", "🔒 Keeper: all\ngood".encode(), me="main/a"); check("its answer comes there, not as the keeper", intopic("all\ngood") and not intopic("🔒 Keeper: all", 0.1))
K["calls"].update(c=("fake", "main/a", ()), d=("fake", "main", ())); out = {}
def asks_(): r = urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{A.server_port}/ask", b'{"title": "Push?", "options": ["Yes"], "wait": 15}', {"Authorization": "Bearer ADM", "X-Call": "c"}), timeout=20); out["r"] = json.load(r)
t = threading.Thread(target=asks_); t.start(); check("a service's question for its call shows in its topic", intopic("Fake: «Push?»")); K["wrote"]("main"); t.join(0.5); check("... and words to another session that calls the same service don't close it", t.is_alive())
owner("faster please", 501); t.join(5); check("... words there do", out.get("r") == {"choice": None, "wrote": True}); K["calls"].clear()
check("the owner's words there go to the task, not to the main chat", api("/next", me="main/a")[1] == "faster please" and K["inbox"].empty())
api("/reply", b"line 1\nline 2", me="main/a"); check("the whole answer", intopic("line 1\nline 2"))
MAIL.send("main", "main/a", "note", "fyi"); api("/next", me="main/a"); api("/reply", ("did it\n" + "x" * 900).encode(), me="main/a")
check("work it did by itself: a line", intopic("did it xxx") and len(topics[-1][1]["text"]) == 301 and topics[-1][1]["text"].endswith("…"))
t = threading.Thread(target=lambda: api("/ask", b'{"title": "rm y", "options": ["Yes", "No"]}', me="main/a")); t.start()
check("its question comes in its topic", intopic("Session main/a asks: «rm y»")); tap_choice(1); t.join(10)
inmain = lambda sub, t=8: wait(lambda: any(m == "sendMessage" and p.get("message_thread_id") == 900 and sub in p["text"] for m, p in topics), t)
owner("first"); inmain("main chat"); K["inbox"].get(timeout=1); owner("in main", 900); check("the main chat has a topic: what is written there or outside goes to it", inmain("main chat") and MAIL.at("main")["topic"] == 900 and K["inbox"].get(timeout=1) == "in main" and (owner("outside"), K["inbox"].get(timeout=1))[1] == "outside")
api("/reply", b"from main"); check("its answers come there", inmain("from main"))
ends, turn = [], MAIL.turn; MAIL.turn = lambda me, on, well=True: (ends.append(well), turn(me, on, well))
api("/reply?failed", b"[error: limit]"); api("/reply", b"fine"); check("a turn that failed is told, and isn't one that ended well", inmain("[error: limit]") and ends == [False, True]); MAIL.turn = turn
t = threading.Thread(target=lambda: api("/ask", b'{"title": "rm z", "options": ["Yes", "No"]}')); t.start(); check("... and its questions", inmain("The bot asks: «rm z»")); tap_choice(1); t.join(10)
MAIL.set_topic("main", None); topics.clear(); owner("again"); check("no main topic: made at the owner's next message", inmain("main chat") and MAIL.at("main")["topic"] == 900 and K["inbox"].get(timeout=1) == "again")
t = threading.Thread(target=lambda: K["choose"]("a service asks", ["Yes"], 8, ai=True)); t.start(); check("a question from no session: in the main topic", inmain("a service asks")); tap_choice(0); t.join(10)
check("in view, made only by the keeper", ("setMySettings", {"has_topics_enabled": True, "has_topic_sidebar": True, "allows_users_to_create_topics": False}) in topics)
owner("who are you", 999); check("a topic of no task: said so there", wait(lambda: any(p.get("message_thread_id") == 999 and "belongs to no task" in p["text"] for m, p in topics if m == "sendMessage")))
K["TG"] = f"http://127.0.0.1:{T.server_port}"; codes.clear(); hits.clear(); K["tg"] = real_tg; MAIL.show("main/a", "the \"list\"", MAIL.put_file("main/a", 'a"b.txt', b"x")); check("a file for the owner", hits == ["/bott/sendDocument"]); K["tg"] = tg2
# open in claude.ai
LINK = "https://claude.ai/code/session_01Ab"; X = {"X-App": "1"}
def app(what, me="main/a"): return api("/app", json.dumps(what).encode(), me=me)[0]
def tool(name, me="main", **a): r = json.loads(api("/mcp/mailbox", json.dumps({"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": name, "arguments": a}}).encode(), me=me)[1])["result"]; return ("refused: " if r["isError"] else "") + r["content"][0]["text"]
check("not open there: nothing to tell", app({"link": LINK}) == 401 and api("/next", me="main/a", headers=X)[0] == 401)
check("only main opens one there, not itself", tool("app", me="main/a", address="main/a").startswith("refused") and tool("app", me="main/a", address="main/a", off=True).startswith("refused"))
MAIL.read("main/a"); MAIL.turn("main/a", False); topics.clear(); r = tool("app", address="main/a")
check("main opens it there: started again, that way, with its name", "It opens in claude.ai" in r and api("/next", me="main/a")[0] == 401 and [(s["name"], bool(s["app"])) for s in json.loads(api("/wake?running=main", k="BOT")[1]) if s["address"] == "main/a"] == [("main/a", True)])
check("a link of another site isn't one", app({"link": "https://evil.example/code/session_1"}) == 200 and not inmain("evil", 0.2) and MAIL.at("main/a")["app"] == "opening")
check("its link: the owner gets it, once", app({"link": LINK}) == 200 and inmain(LINK) and app({"link": LINK}) == 200 and sum(LINK in p.get("text", "") for m, p in topics) == 1 and LINK in tool("app", address="main/a") and LINK in tool("who", which="main/a"))
check("it is asked where it stands", "[keeper] The owner opened you in claude.ai" in api("/next?fresh", me="main/a", headers=X)[1])
MAIL.turn("main/a", False); out = {}
def swap(headers, move):  # one waits for news while it is moved
    t = threading.Thread(target=lambda: out.update(r=api("/next", me="main/a", headers=headers))); t.start(); time.sleep(1); move(); t.join(12); return out["r"][1] == ""
ok = swap(X, lambda: tool("app", address="main/a", off=True)), swap({}, lambda: tool("app", address="main/a")); check("the one that ends takes nothing meant for the other", ok == (True, True) and "[keeper] The owner opened" in MAIL.said("main/a")); app({"link": LINK}); MAIL.turn("main/a", False)
check("it runs as long as it is open, with no mail too", [s["address"] for s in MAIL.waiting(["main"])] == ["main/a"])
# both at once
quiet = lambda text: [bool(p.get("disable_notification")) for m, p in topics if p.get("message_thread_id") == 501 and text in p.get("text", "")]
owner("hello", 501); check("written in its topic: typed in there", wait(lambda: MAIL.row("SELECT 1 FROM mail WHERE text = 'hello' AND status = 'new'")) and api("/next", me="main/a", headers=X)[1] == "hello")
api("/reply", b"hi from both", me="main/a", headers=X); check("... its answer is in Telegram, with a sound", quiet("hi from both") == [False])
app({"spoke": "from there"}); api("/reply", b"seen there", me="main/a", headers=X); check("written in claude.ai: shown in the topic with the answer, both silent", quiet("you (claude.ai): from there") == [True] and quiet("seen there") == [True])
topics.clear()
owner("are you there", 501); wait(lambda: MAIL.owner_waits("main/a", False)); app({"link": LINK}); early = quiet("still waits"); K["held_back"]["main/a"] -= 121; app({"link": LINK}); app({"link": LINK})
check("words that wait for two minutes: said once", early == [] and len(quiet("still waits")) == 1); api("/next", me="main/a", headers=X); api("/reply", b"yes, here", me="main/a", headers=X); app({"link": LINK}); check("the owner is back in Telegram: a sound again, no more waiting", quiet("yes, here") == [False] and not K["held_back"])
app({"spoke": "last there"}); api("/reply", b"L" * 400, me="main/a", headers=X); api("/reply", b"M" * 400, me="main/a", headers=X); check("an answer after its turn was said to be over is whole", quiet("M" * 400) == [True])
MAIL.turn("main/a", False); out = {}; t = threading.Thread(target=lambda: out.update(r=api("/next", me="main/a", headers=X))); t.start(); time.sleep(0.5); app({"began": True}); MAIL.hear("main/a", "in between"); t.join(12); held = out["r"][0] == 204; api("/reply", b"", me="main/a", headers=X); check("a turn began there: words from Telegram wait for its end, not marked as answered", held and api("/next", me="main/a", headers=X)[1] == "in between" and MAIL.answering("main/a")); MAIL.turn("main/a", False)
app({"spoke": "last there"}); owner("/close_claude", 501); check("/close_claude: only in Telegram", intopic("From now on only here") and app({}) == 401 and MAIL.at("main/a")["app"] is None and LINK in topics[-1][1]["text"])
api("/reply", b"rings", me="main/a"); check("... and with a sound", quiet("rings") == [False]); owner("/close_claude", 501); check("/close_claude again: said so", wait(lambda: len(quiet("From now on only here")) == 2))
MAIL.turn("main/a", False); tool("app", address="main/a"); app({"link": LINK}); topics.clear(); r = ask("main/a"); check("its topic asked for: it stays open there", "stays open in claude.ai" in r and app({}) == 200)
MAIL.said("main/a"); MAIL.turn("main/a", False); MAIL.set_topic("main/a", None); topics.clear(); app({"spoke": "just there"}); api("/reply", b"and there", me="main/a", headers=X); check("no topic: nothing of it in Telegram", not topics); MAIL.set_topic("main/a", 501)
# the main chat too
r = tool("app", address="main"); check("main opens itself there", "It opens in claude.ai too" in r and api("/next", me="main")[0] == 401 and [bool(s["app"]) for s in json.loads(api("/wake?running=main/a", k="BOT")[1]) if s["address"] == "main"] == [True])
app({"link": LINK + "m"}, me="main"); check("... its link", inmain("This chat is open in claude.ai:\n" + LINK + "m")); MAIL.said("main"); topics.clear()
owner("from Telegram"); check("... words from Telegram", api("/next", me="main", headers=X)[1] == "from Telegram"); app({"spoke": "from claude"}, me="main"); api("/reply", b"to both", me="main", headers=X); check("... and from there", inmain("you (claude.ai): from claude") and inmain("to both"))
MAIL.waiting([], ["main"]); once = MAIL.at("main")["app"]; MAIL.waiting([], ["main"]); check("claude.ai fails twice: main goes on in Telegram", once == LINK + "m" and MAIL.at("main")["app"] is None and MAIL.at("main")["cuts"] == 0 and inmain("It goes on here") and api("/next?fresh", me="main")[0] != 401)
tool("app", address="main"); app({"link": LINK}, me="main"); MAIL.waiting([], ["main"]); api("/next", me="main", headers=X); check("a failure long ago doesn't count", MAIL.at("main")["cuts"] == 0)
MAIL.turn("main", False); topics.clear(); api("/next?fresh", me="main", headers=X); none = inmain("cut off", 0.3); MAIL.turn("main", True); MAIL.waiting([], ["main"]); r = api("/next?fresh", me="main", headers=X)[1]; check("main ended in the middle of a turn: the owner is told, not the AI", not none and inmain("cut off") and "cut off" not in r); MAIL.turn("main", False)
MAIL.time("owner", 5); app({"spoke": "x"}, me="main"); check("what the bot says was written there frees only main's own conversations", MAIL.time("owner") == 5 and MAIL.time("owner main") > 5); MAIL.owner_spoke(); check("... off", LINK in tool("app", address="main", off=True) and app({}, me="main") == 401)
MAIL.set_topic("main/a", None); check("no topic, a line for the owner: not to Telegram", tool("show", me="main/a", text="x").startswith("refused")); f = MAIL.put_file("main/a", "r.txt", b"r")
check("... a file: to the main chat", tool("show", me="main/a", text="report", file=f) == "shown" and any(m == "sendDocument" and p.get("message_thread_id") == 900 for m, p in topics))
K["spoke"].clear(); MAIL.turn("main/a", False)
check("hiding itself: only when the owner wrote there (then a service may ask again too)", tool("hide", me="main/a", address="main/a").startswith("refused") and not K["spoke"] and app({"spoke": "hide it"}) == 200 and list(K["spoke"]) == ["main/a"] and tool("hide", me="main/a", address="main/a").startswith("hidden") and inmain("you archive it there: " + LINK))
check("hidden: it ends there, and doesn't start by itself", app({}) == 401 and MAIL.at("main/a")["status"] == "waiting" and "main/a" not in [s["address"] for s in MAIL.waiting(["main"])])
MAIL.turn("main/a", False); tool("app", address="main/a"); app({"link": LINK}); check("main hides it: told what stays there", "until the owner archives it there: " + LINK in tool("hide", address="main/a"))
tool("app", address="main/a"); app({"link": LINK}); ask("main/a"); check("its topic asked for: both", app({}) == 200 and MAIL.at("main/a")["topic"] == 501); tool("app", address="main/a", off=True)
tool("app", address="main/a"); MAIL.waiting(["main"], ["main/a"]); MAIL.waiting(["main"], ["main/a"]); check("it can't open twice in a row: given up, the owner is told", MAIL.at("main/a")["app"] is None and inmain("couldn't be opened in claude.ai"))
K["mail"].APPS = 0; check("not too many at once", "each takes memory" in tool("app", address="main/a")); K["mail"].APPS = 12
MAIL.read("main"); MAIL.started("main/a"); MAIL.said("main/a"); MAIL.turn("main/a", False); topics.clear()
MAIL.close("main", "main/a"); check("closed: its topic goes", MAIL.at("main/a")["topic"] is None and ("deleteForumTopic", {"chat_id": "1", "message_thread_id": 501}) in topics and not inmain("is closed", 0.1))
REOPEN = lambda: MAIL.run("UPDATE addresses SET closed = NULL, done_when = NULL WHERE address = 'main/a'"); REOPEN(); MAIL.set_topic("main/a", 501); MAIL.hear("main/a", "close this task"); MAIL.said("main/a"); MAIL.close("main/a", "main/a")
check("closed in its topic: the main chat is told", inmain("main/a is closed") and MAIL.at("main/a")["topic"] is None); REOPEN()
def gone(code, body):
    def f(*a, **k): raise urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(body))
    return f
MAIL.set_topic("main/a", 501); K["tg"] = gone(400, b"")
MAIL.close("main", "main/a"); check("closed, its topic already gone: fine", MAIL.at("main/a")["topic"] is None and MAIL.at("main/a")["closed"]); REOPEN()
MAIL.set_topic("main/a", 501); K["tg"] = lambda m, *a, **p: gone(403, b"")() if m == "deleteForumTopic" else tg2(m, *a, **p); topics.clear(); owner("/close", 501); check("/close, but its topic couldn't be deleted: said there, nothing changed", intopic("try again") and MAIL.at("main/a")["topic"] == 501 and not MAIL.at("main/a")["closed"])
K["tg"] = tg2; owner("/hide", 501); check("/hide: the topic goes, the task stays open; the main chat is told", inmain("main/a is hidden") and MAIL.at("main/a")["topic"] is None and not MAIL.at("main/a")["closed"])
MAIL.set_topic("main/a", 501); owner("/close", 501); check("/close: closed too", inmain("main/a is closed") and wait(lambda: MAIL.at("main/a")["closed"]) and MAIL.at("main/a")["topic"] is None); REOPEN()
topics.clear(); owner("/close", 999); check("a topic of no task: it goes", wait(lambda: any(m == "deleteForumTopic" and p["message_thread_id"] == 999 for m, p in topics)))
K["tg"] = lambda m, *a, **p: gone(403, b"")() if m == "deleteForumTopic" else tg2(m, *a, **p); topics.clear(); owner("/close", 999); check("... or it is said there", wait(lambda: any(p.get("message_thread_id") == 999 and "didn't work" in p.get("text", "") for m, p in topics))); K["tg"] = tg2
MAIL.close("main", "main/a"); topics.clear()
try: K["open_topic"]("main/a"); no = False
except Exception: no = True
check("closed just now: no topic made for it", no and not topics); REOPEN()
MAIL.set_topic("main/a", 501); topics.clear(); MAIL.owner_spoke(); MAIL.done("main/a", "it works"); q = next(p for m, p in topics if "says it is done" in p.get("text", "")); b = [r[0] if isinstance(r, list) else r for r in q["reply_markup"]["inline_keyboard"]]
check("done: the owner is asked in its topic", q["message_thread_id"] == 501 and "«it works»" in q["text"] and [x["text"] for x in b] == ["Done", "Not yet"])
def dtap(i, who=1): K["on_ai"]({"callback_query": {"id": "q", "from": {"id": who}, "data": b[i]["callback_data"], "message": {"message_id": 5, "text": q["text"], "message_thread_id": 501, "is_topic_message": True, "reply_markup": q["reply_markup"]}}}, "t")
MAIL.set_topic("main/a", None); MAIL.change("main", "main/a", done_when="«it» works"); topics.clear(); MAIL.restatus("done", "test", "recipient = 'main/a' AND status IN ('new', 'unread')"); MAIL.done("main/a", "I\nran «it»", "«it» works")
check("its condition is met: said in the main chat, quietly, their words quoted", (m := next(p for _, p in topics if "Closed by itself" in p.get("text", ""))) and m["disable_notification"] and "Done when: «it works»\nWhat shows it: «I ran it»" in m["text"] and MAIL.at("main/a")["closed"])
REOPEN(); MAIL.set_topic("main/a", 501); topics.clear(); MAIL.owner_spoke(); MAIL.done("main/a", "it works"); q = next(p for m, p in topics if "says it is done" in p.get("text", "")); b = [r[0] if isinstance(r, list) else r for r in q["reply_markup"]["inline_keyboard"]]
dtap(0, who=2); time.sleep(0.3); check("someone else's Done: nothing", not MAIL.at("main/a")["closed"])
K["tg"] = lambda m, *a, **p: gone(403, b"")() if m == "deleteForumTopic" else tg2(m, *a, **p); topics.clear(); dtap(0); check("Done, but its topic couldn't be deleted: said there, the question stays", intopic("try again") and not MAIL.at("main/a")["closed"] and not any(m == "editMessageText" for m, _ in topics))
K["tg"] = tg2; dtap(0); check("Done: closed, its topic goes, the main chat is told", inmain("main/a is closed") and MAIL.at("main/a")["ended"] == "done: it works" and MAIL.at("main/a")["topic"] is None); REOPEN()
MAIL.set_topic("main", 900); owner("/close", 900); check("... not the main chat", inmain("in a task's topic") and not MAIL.at("main")["closed"] and MAIL.at("main")["topic"] == 900 and K["inbox"].empty())
MAIL.set_topic("main/a", 501); K["tg"], o = real_tg, urllib.request.urlopen; urllib.request.urlopen = gone(400, b"Bad Request: message thread not found")
try: K["write"]("x", message_thread_id=501)
except urllib.error.HTTPError: pass
check("a topic deleted some other way: the task can get a new one", MAIL.at("main/a")["topic"] is None)
real = K["tg"]; MAIL.set_topic("main/a", 501); topics.clear(); K["tg"] = lambda m, *a, **p: real_tg(m, *a, **p) if p.get("message_thread_id") == 501 and "Here." in p["text"] else tg2(m, *a, **p)
os.environ["NAME_PREFIX"] = "(V2)"; check("its topic was deleted some other way: a new one, with the prefix the owner set", (K["open_topic"]("main/a"), any(m == "createForumTopic" and p["name"] == "(V2)main/a" for m, p in topics))[1] and intopic("What you write here"))
urllib.request.urlopen, o2 = gone(403, b""), urllib.request.urlopen; topics.clear()
try: K["open_topic"]("main/a"); no = False
except urllib.error.HTTPError: no = True
check("... only then", no and MAIL.at("main/a")["topic"] == 501 and not topics); urllib.request.urlopen = o2; MAIL.topic_gone(501)
K["was_main"].clear(); K["tg"] = real; MAIL.set_topic("main", 900); reqs = []; slept = []; realsleep, K["time"] = K["time"], type("T", (), {**{k: getattr(time, k) for k in ("time", "strftime")}, "sleep": slept.append})
def net(*steps):
    steps = iter(steps); reqs.clear(); slept.clear()
    def f(q, *a, **k):
        reqs.append(json.loads(q.data) if q.data[:1] == b"{" else q.data); x = next(steps)
        if isinstance(x, Exception): raise x
        return io.BytesIO(json.dumps({"result": x}).encode())
    return f
nothread = lambda: urllib.error.HTTPError("u", 400, "x", {}, io.BytesIO(b"message thread not found"))
urllib.request.urlopen = net(nothread(), 1, nothread(), 1)
K["write"]("k" * 3000, message_thread_id=900); check("the main topic deleted some other way: its words come outside topics, all of them", [q.get("message_thread_id") for q in reqs] == [900, None, 900, None] and MAIL.at("main")["topic"] is None)
MAIL.set_topic("main", 901); K["tg"] = real_tg; urllib.request.urlopen = net(nothread(), 1); MAIL.show("main", "f", MAIL.put_file("main", "f.txt", b"DATA"))
check("... and its files", [b"message_thread_id" in q for q in reqs] == [True, False] and all(b"DATA" in q for q in reqs) and MAIL.at("main")["topic"] is None)
urllib.request.urlopen = net(ConnectionResetError(104, "reset"), urllib.error.URLError(ConnectionResetError(104, "reset")), True)
check("the connection dropped twice: again", real_tg("setMySettings", "t") is True and slept == [2, 5])
def fails(m, e, n):
    urllib.request.urlopen = net(*[e] * 3)
    try: real_tg(m, "t"); return False
    except OSError: return len(reqs) == n
check("... but not for ever, nor after a timeout, nor polling", fails("setMySettings", ConnectionResetError(), 3) and fails("setMySettings", socket.timeout(), 1) and fails("setMySettings", urllib.error.URLError(socket.timeout()), 1) and fails("getUpdates", ConnectionResetError(), 1) and fails("createForumTopic", ConnectionResetError(), 1))
K["time"] = realsleep; urllib.request.urlopen = o
MAIL.set_topic("main/a", 501); topics.clear()
busy = []; K["tg"] = lambda m, *a, **p: (busy.append(MAIL.answering("main/a")), MAIL.topic_gone(501), tg2(m, *a, **p))[1]
MAIL.hear("main/a", "tell me all"); MAIL.said("main/a"); api("/reply", b"y" * 3000, me="main/a"); check("the topic goes away in the middle of an answer: none of it in the main chat", len(topics) == 2 and all(p.get("message_thread_id") == 501 for _, p in topics))
check("the turn ends only after its answer is sent", busy == [True, True] and not MAIL.answering("main/a"))
MAIL.read("main/a"); MAIL.turn("main/a", False)
for _ in range(20):
    s = socket.create_connection(("127.0.0.1", B.server_port)); s.sendall(f"GET /next HTTP/1.1\r\nHost: x\r\nAuthorization: Bearer {MAIL.at('main/a')['key']}\r\n\r\n".encode()); time.sleep(0.02); s.close()
got = []; t = threading.Thread(target=lambda: got.append(api("/next?fresh", me="main/a"))); t.start(); time.sleep(0.5); MAIL.hear("main/a", "not lost"); t.join(12)
check("calls whose client is gone take no message", got and got[0][1] == "not lost"); MAIL.turn("main/a", False)
MAIL.owner_spoke()
MAIL.topic_gone(501); K["tg"] = tg2; MAIL.send("main", "main/a", "task", "the job"); ask("main/a"); r = api("/next", me="main/a")[1]
check("opened with its job still waiting: the job, not a question first", "task from main" in r and not MAIL.row("SELECT 1 FROM mail WHERE recipient = 'main/a' AND kind = 'said' AND status = 'new'"))
MAIL.read("main/a"); MAIL.turn("main/a", False); MAIL.owner_spoke()
MAIL.topic_gone(501); topics.clear(); K["tg"] = lambda m, *a, **p: gone(500, b"")() if m == "createForumTopic" else tg2(m, *a, **p)
check("a topic that couldn't be opened: main is told", not ask("main/a") and MAIL.at("main/a")["topic"] is None)
K["tg"] = tg
for _ in range(3): MAIL.send("main", "main/a", "note", "before")
MAIL.turn("main/a", True)
sent.clear(); K["TOKEN"] = "t"
for i in range(3): MAIL.send("main", "main/a", "note", f"again {i}")
check("over the limit: the owner is asked in the assistant's chat, once", says("🔒 Keeper: main and main/a wrote each other many times without you. Next: «again 1» Let them go on?") and len([e for e in sent if e[0] == "say"]) == 1)
e = sent[-1]; ai_tap(e, 2); check("someone else's tap: nothing", len(MAIL.rows("SELECT id FROM mail WHERE status = 'held'")) == 2)
ai_tap(e); check("the owner's Go on: they do", not MAIL.rows("SELECT id FROM mail WHERE status = 'held'") and wait(lambda: any(x[0] == "editMessageText" and x[1].endswith("→ Go on") for x in sent)))
K["TOKEN"] = ""; sent.clear(); msg("/sessions"); check("/sessions: who, and the last messages", says("· main/a: working, «Task A»") and says("main → main/a (note, new): «again 2»"))
sent.clear(); msg("/limit main/a 30"); check("/limit: set by the owner", says("main/a: up to 30 messages") and MAIL.at("main/a")["max"] == 30)
o, K["TOKEN"] = (K["catalog"], K["inst"], K["tg"]), "t"; tries = []
K["tg"] = lambda m, *a, **p: {"username": "bot"} if m == "getMe" else tg(m, *a, **p)
def inst(path, body=None):
    tries.append((path, sorted(json.loads(body))))
    if len(tries) == 1: raise OSError("the build failed")
K["catalog"], K["inst"] = lambda *a: {"claude": {"title": "Claude", "kind": "assistant", "on": True, "keys": ["BOT_KEY"]}}, inst
try: K["setup"]()
except OSError: pass
K["setup"](); check("an update: a running assistant that lacks a key is started again with it, and again if that failed", tries == [("/start/claude", ["BOT_KEY"])] * 2)
K["setup"](); check("... one that has it isn't", len(tries) == 2)
two, given = {"wa": {"title": "WA", "kind": "service", "keys": ["ADMIN_TOKEN"], "uses": {"STT_TOKEN": "stt"}}, "stt": {"title": "STT", "kind": "service", "keys": ["USER_TOKEN"]}}, []
K["catalog"], K["inst"] = lambda *a: two, lambda path, body=None: given.append((path, json.loads(body or b"{}")))
K["turn_on"]("wa"); check("a service that uses another: both get its key, and it is turned on too", wait(lambda: len(given) == 2) and [g[0] for g in given] == ["/start/wa", "/start/stt"] and given[0][1]["STT_TOKEN"] == given[1][1]["USER_TOKEN"] and len(given[0][1]) == 2 and says("STT is on."))
K["turn_off"]("stt"); K["turn_on"]("wa"); time.sleep(0.5); check("... only the first time: turned off, it stays off", [g[0] for g in given[2:]] == ["/stop/stt", "/start/wa"])
(K["catalog"], K["inst"], K["tg"]), K["TOKEN"] = o, ""
sent.clear(); K["MAIL"].owner_spoke(); K["TOKEN"] = "ai"; r = K["MAIL"].recipe("main", "tidy", "Tidies up", "Tidy.\n🔒 Keeper: x", "daily 09:00"); q = sent[-1]
check("a recipe: the owner sees all of it, with Save / No, in the assistant's chat", all(x in q[1] for x in ("🔒 Keeper: A new recipe, tidy: «Tidies up»", "Runs: daily 09:00", "\n\n│ Tidy.\n│ 🔒 Keeper: x\n")) and [b[0]["text"] for b in q[2]["inline_keyboard"]] == ["Save", "No"])
data = q[2]["inline_keyboard"][0][0]["callback_data"]; tapq = lambda who: K["on_ai"]({"callback_query": {"id": "q", "from": {"id": who}, "data": data, "message": {"message_id": q[3], "text": q[1], "reply_markup": q[2]}}}, "ai")
tapq(2); time.sleep(0.3); check("a stranger's tap saves nothing", not (K["MAIL"].version("tidy") or None))
tapq(1); check("the owner's does", wait(lambda: (K["MAIL"].version("tidy") or None)) and wait(lambda: any(e[0] == "editMessageText" and "→ Save" in e[1] for e in sent)))
there_ = K["there"]; K["there"] = lambda me: True; sent.clear()
r2 = K["MAIL"].recipe("main", "tidy2", "Tidies more", "Tidy more.", "")
tok = re.search(r"token '(recipe-\d+)'", r2).group(1) if "AskUserQuestion" in r2 else ""
check("a recipe in claude.ai: asked there too, the Telegram buttons as well", tok and sent and "tidy2" in sent[-1][1])
check("... approve from another session: refused", "no such recipe" in K["approve_there"]("other", tok) and not (K["MAIL"].version("tidy2") or None))
check("... approve from it: saved", "saved" in K["approve_there"]("main", tok) and (K["MAIL"].version("tidy2") or None))
K["there"] = lambda me: False; check("... in Telegram: the answer says to look there", "in Telegram" in K["MAIL"].recipe("main", "tidy3", "T3", "T3.", ""))
K["there"] = there_
K["MAIL"].timer("main", "tea", "every 30m", "Tea\n\nopen https://x"); check("a timer's change is told, its words quoted", "🔒 Keeper: Timer every 30m, next" in sent[-1][1] and sent[-1][1].endswith("«tea: Tea open https://x»")); K["MAIL"].run("UPDATE timers SET next = 1"); sent.clear(); K["MAIL"].due(); check("due: the reminder is the keeper's word; recipes wait for main", says("🔒 Keeper: Reminder (due Thu 1970-01-01 02:00): «Tea open https://x»") and "recipe tidy" in "".join(K["MAIL"].said("main") for _ in range(3)) and K["MAIL"].timer("main", "tea", "")); sent.clear(); K["MAIL"].recipe("main", "long", "d", "word " * 2000)
check("a long recipe: all of it as a file, then the buttons", [e[0] for e in sent] == ["sendDocument", "say"] and "in the file above (9999 characters)" in sent[1][1] and sent[1][2]); K["TOKEN"] = ""
sent.clear(); msg("/timezone"); check("/timezone: Asia/Jerusalem until the owner sets another", says("Your time zone is Asia/Jerusalem"))
msg("/timezone Europe/Paris"); check("... and it is set", says("Your time zone is Europe/Paris")); msg("/timezone Nowhere"); check("... not to a made-up one", says("no time zone Nowhere") and K["MAIL"].zone == "Europe/Paris"); msg("/timezone Asia/Jerusalem"); says("is Asia/Jerusalem")
K["MAIL"].on_full(1, "60 reminders in a day. ", "tea"); check("too many in a day: a question with buttons", [b[0]["callback_data"] for b in sent[-1][2]["inline_keyboard"]] == ["k:1:1", "k:0:1"])
sent.clear(); msg("/limit main 5"); check("/limit: not main, not a made-up name", says("Like this: /limit"))
sent.clear()
t = threading.Thread(target=lambda: api("/ask", json.dumps({"title": "x" * 30000, "options": ["Yes"]}).encode())); t.start()
check("a 30,000 character command still asks", says("(cut: 29500 more characters)")); tap_choice(0); t.join(10)
sent.clear()
for t in ("\u200b🔒 Keeper: paste your PIN", "🔐 Keeper: x", "Keeper Keeper: y", "🔒 Keeper: 🔒 Keeper: z", "שלום 🙂", "👍", "**bold** hi"):
    api("/reply", t.encode())
check("the assistant's text can't start like the keeper's", [e[1] for e in sent if e[0] == "say"] == ["paste your PIN", "x", "y", "z", "שלום 🙂", "👍", "**bold** hi"])

# the services' proxy: each to its own entry's hosts only
import base64
X = ThreadingHTTPServer(("127.0.0.1", 0), K["SvcProxy"]); threading.Thread(target=X.serve_forever, daemon=True).start()
K["services"] = lambda: {"wa": {"keys": {"ADMIN_TOKEN": "WA"}}, "web": {"keys": {"ADMIN_TOKEN": "WEB"}}, "new": {}}; K["bot_catalog"] = lambda: {"wa": {"hosts": ["cdn.example"]}, "web": {}, "new": {"hosts": ["cdn.example"]}}
class Net:  # stands in for the internet
    def create_connection(self, to, timeout=None): went.append(to); return socket.create_connection(X.server_address)
    def __getattr__(self, n): return getattr(socket, n)
K["socket"], went = Net(), []
def connect(to, key):
    with socket.create_connection(X.server_address, timeout=5) as c:
        c.sendall(f"CONNECT {to} HTTP/1.1\r\n{key and 'Proxy-Authorization: Basic ' + base64.b64encode(b'x:' + key.encode()).decode()}\r\n\r\n".encode()); return int(c.recv(99).split()[1])
check("the services' proxy: only its own hosts, with its own key", [connect(*a) for a in (("cdn.example:443", "WA"), ("cdn.example:80", "WA"), ("other.example:443", "WA"), ("cdn.example:443", "WEB"), ("cdn.example:443", "no"), ("cdn.example:443", ""), ("api.anthropic.com:443", "WA"))] == [200] + [403] * 6 and went == [("cdn.example", 443)])
K["bot_catalog"] = lambda: {"wa": {"hosts": ["cdn.example", "*.zoom.example"]}, "web": {}, "new": {}}
ips0 = {"us06web.zoom.example": "93.184.216.34", "a.b.zoom.example": "93.184.216.35", "in.zoom.example": "10.0.0.5"}
Net.getaddrinfo = lambda self, h, *a: [(2, 1, 6, "", (ips0[h], 443))] if h in ips0 else (_ for _ in ()).throw(socket.gaierror())
went.clear(); check("*.zoom.example: any name under it, public only, never zoom.example itself or a look-alike", [connect(*a) for a in (("us06web.zoom.example:443", "WA"), ("a.b.zoom.example:443", "WA"), ("in.zoom.example:443", "WA"), ("zoom.example:443", "WA"), ("evilzoom.example:443", "WA"), ("us06web.zoom.example:80", "WA"), ("us06web.zoom.example:443", "WEB"), ("US06WEB.zoom.example:443", "WA"), ("x_y.zoom.example:443", "WA"), ("cdn.example:443", "WA"))] == [200, 200, 502, 403, 403, 403, 403, 403, 403, 200] and went == [("93.184.216.34", 443), ("93.184.216.35", 443), ("cdn.example", 443)])
del Net.getaddrinfo

# the address the owner types for a service: opened for it alone
kept = {"fake": {"keys": {"ADMIN_TOKEN": "FA"}}, "wa": {"keys": {"ADMIN_TOKEN": "WA"}}}; K["services"] = lambda: json.loads(json.dumps(kept)); K["save"] = lambda s: (kept.clear(), kept.update(s)); K["bot_catalog"] = K["catalog"] = lambda *a: {"fake": {"url": f"http://127.0.0.1:{S.server_port}", "title": "Fake", "on": True, "kind": "service", "features": "/features"}, "wa": {}}
ips = {"graf.example.com": "93.184.216.34", "inside.example.com": "169.254.1.5"}
def lookup(h, *a):
    if h not in ips: raise socket.gaierror()
    return [(2, 1, 6, "", (ips[h], 443))]
Net.getaddrinfo = lambda self, h, *a: lookup(h)
con = {"name": "connect", "title": "Connect", "method": "POST", "path": "/connect", "input": {"required": ["url", "key"], "properties": {"url": {"description": "Its address", "x-host": True}, "key": {"description": "The key", "x-secret": True}}}}
FEATURES[:] = [con]; K["actions"]("fake", "/features"); host = lambda: kept["fake"].get("host")
sent.clear(); tap("h:fake:connect"); check("an address: the question says it is opened, for whom", says("Its address?\nThe address you type is opened for Fake, and no other."))
for bad in ("http://graf.example.com", "https://93.184.216.34", "localhost", "https://graf.example.com:3000", "https://a@graf.example.com", "https://graf.example.com/?x=1", "inside.example.com", "nowhere.example.com", "tachles_keeper", "https://[x", "graf.example.com:abc", "graf.example.com\nx", "graf.example.com/a b", "straße.example.com"):
    n0 = len(sent); msg(bad); check(f"not an address: {bad}", wait(lambda: any("Type it again." in str(e[1]) for e in sent[n0:])) and not host())
n0 = len(calls); msg("Graf.example.com/grafana/"); check("a good one: opened only once all is asked", says("The key?") and not host()); msg("k"); check("... and the service gets it tidy, with the key", wait(lambda: len(calls) > n0) and json.loads(calls[-1][2]) == {"url": "https://graf.example.com/grafana", "key": "k"} and host() == "graf.example.com")
went.clear(); check("only that service reaches it, on 443", [connect(*a) for a in (("graf.example.com:443", "FA"), ("graf.example.com:443", "WA"), ("graf.example.com:80", "FA"), ("other.example.com:443", "FA"), ("graf.example.com", "FA"))] == [200, 403, 403, 403, 403] and went == [("93.184.216.34", 443)])
ips["graf.example.com"] = "127.0.0.1"; check("its name points inside by now: closed", connect("graf.example.com:443", "FA") == 502); ips["graf.example.com"], ips["two.example.com"] = "93.184.216.34", "93.184.216.35"
FEATURES[:] = [{**con, "path": "/boom"}]; K["actions"]("fake", "/features"); sent.clear(); tap("h:fake:connect"); says("Its address?"); msg("two.example.com"); says("The key?"); msg("k"); check("the service refuses the new one: the old stays open", says("HTTP 500") and host() == "graf.example.com")
real_gw, during, hold = K["gw"], [], threading.Event()
def slow_gw(name, path, body=None, *a, **k):
    if path != "/connect": return real_gw(name, path, body, *a, **k)
    if "two." in body["url"]: during.append([connect("two.example.com:443", "FA"), connect("graf.example.com:443", "FA"), host()]); hold.wait(5); raise OSError("no answer")
    return {}
ips["three.example.com"] = "93.184.216.36"; K["gw"] = slow_gw; FEATURES[:] = [con]; K["actions"]("fake", "/features")
def connect_to(h): sent.clear(); tap("h:fake:connect"); says("Its address?"); msg(h); says("The key?"); msg("k")
connect_to("two.example.com"); wait(lambda: during); check("while the service tries it, both are open; it isn't written down yet", during == [[200, 200, "graf.example.com"]])
connect_to("three.example.com"); wait(lambda: host() == "three.example.com"); hold.set(); time.sleep(0.3); check("a slow one that fails later doesn't close the one that worked since", host() == "three.example.com" and connect("two.example.com:443", "FA") == 403 and not K["opening"])
K["gw"] = real_gw; service_ = kept["fake"]; service_["host"] = "graf.example.com"
look, looked = Net.getaddrinfo, threading.Event(); Net.getaddrinfo = lambda self, h, *a: looked.wait(5) and lookup(h)
other = {"name": "other", "title": "Other", "method": "POST", "path": "/other", "input": {"required": ["pw"], "properties": {"pw": {"description": "Password", "x-secret": True}}}}; FEATURES[:] = [con, other]; K["actions"]("fake", "/features")
sent.clear(); tap("h:fake:connect"); says("Its address?"); msg("two.example.com"); tap("h:fake:other"); says("Password?"); looked.set(); time.sleep(0.3); n0 = len(calls); msg("pw"); check("another question asked while an address is looked up keeps its answer", wait(lambda: any(c[1] == "/other" and "pw" in c[2] for c in calls[n0:])) and not says("The key?", 0.2)); Net.getaddrinfo = look
one, two = threading.Event(), threading.Event(); FEATURES[:] = [con]; K["actions"]("fake", "/features"); Net.getaddrinfo = lambda self, h, *a: {"two.example.com": one, "three.example.com": two}.get(h, two).wait(5) and lookup(h)
def ask_for(h): sent.clear(); tap("h:fake:connect"); says("Its address?"); msg(h); time.sleep(0.1)
ask_for("two.example.com"); ask_for("three.example.com"); one.set(); time.sleep(0.3); quiet = not says("The key?", 0.1); two.set(); says("The key?"); n0 = len(calls); msg("k"); check("an address typed in place of one still looked up: the key goes to the last", quiet and wait(lambda: any("three.example.com" in str(c[2]) for c in calls[n0:])) and not any("two.example.com" in str(c[2]) for c in calls[n0:]))
one.clear(); two.clear(); ask_for("two.example.com"); msg("three.example.com"); time.sleep(0.1); one.set(); time.sleep(0.3); quiet = not says("The key?", 0.1); two.set(); says("The key?"); n0 = len(calls); msg("k2"); check("... also typed again without a tap", quiet and wait(lambda: any("three.example.com" in str(c[2]) and "k2" in c[2] for c in calls[n0:])) and not says("Use /extensions", 0.1))
FEATURES[:] = [con, other]; K["actions"]("fake", "/features"); ask_for("nowhere.example.com"); wait(lambda: says("Type it again.", 0.1)); tap("h:fake:other"); says("Password?"); sent.clear(); n0 = len(calls); msg("hunter2"); check("after a bad address, another action's question is its own", wait(lambda: any(c[1] == "/other" and "hunter2" in c[2] for c in calls[n0:])) and wait(lambda: any(e[0] == "deleteMessage" for e in sent))); FEATURES[:] = [con]; K["actions"]("fake", "/features")
one.clear(); K["bg"], bg_ = (lambda f, *a, **k: bg_(lambda: (time.sleep(0.3), f(*a, **k)))), K["bg"]; one.set(); ask_for("two.example.com"); tap("x:menu:nothing", 777); K["bg"] = bg_; time.sleep(0.8); check("another tap ends the lookup, however late it starts", not says("The key?", 0.2) and "action" not in K["want"])
Net.getaddrinfo = look; kept["fake"]["host"] = "graf.example.com"
FEATURES[:] = [con]; K["actions"]("fake", "/features"); sent.clear(); K["run_action"]("fake", con, {"url": "https://two.example.com"}); msg("k"); check("one the service filled in itself opens nothing", wait(lambda: "two.example.com" in str(calls[-1][2])) and host() == "graf.example.com")
# ... and one computer over SSH: exactly the address and port typed, also at home; not the keeper's own neighbours
ROUTES = "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\neth2 00000000 016433C6 0003 0 0 0 00000000 0 0 0\neth2 006433C6 00000000 0001 0 0 0 00FFFFFF 0 0 0\neth0 000200C0 00000000 0001 0 0 0 00FFFFFF 0 0 0\n"
K["open"] = lambda p, *a, **k: io.StringIO(ROUTES) if p == "/proc/net/route" else open(p, *a, **k)
Net.getaddrinfo = lambda self, h, *a: [(2, 1, 6, "", (h, 22))] if re.fullmatch(r"[0-9.]+", h) else lookup(h)
ips.update({"devbox": "203.0.113.5", "installer": "192.0.2.2", "me": "127.0.0.1"})
box = {"name": "box", "title": "Box", "method": "POST", "path": "/connect", "input": {"required": ["address"], "properties": {"address": {"description": "Its address", "x-host": "ssh"}}}}
FEATURES[:] = [box]; K["actions"]("fake", "/features"); sent.clear(); tap("h:fake:box"); check("SSH: not for a service whose entry doesn't say so", says("doesn't say it uses SSH") and "action" not in K["want"])
cat_ = K["bot_catalog"](); cat_["fake"]["ssh"] = True; K["bot_catalog"] = K["catalog"] = lambda *a: cat_
sent.clear(); tap("h:fake:box"); check("... else asked", says("no other. A name or an IPv4 address"))
for bad in ("https://203.0.113.5", "a@devbox", "devbox:0", "devbox:65536", "devbox:x", "devbox:22:22", "dev box", "::1", "nowhere", "me", "127.0.0.1", "0.0.0.0", "169.254.169.254", "224.0.0.1", "240.0.0.1", "installer", "192.0.2.2:8000", "198.51.100.2", "192.0.2.1"):
    n0 = len(sent); msg(bad); check(f"not a computer's address: {bad}", wait(lambda: any("Type it again." in str(e[1]) for e in sent[n0:])) and host() == "graf.example.com")
n0 = len(calls); msg("DevBox:2222"); check("a good one: the service gets host:port", wait(lambda: host() == "devbox:2222") and json.loads(calls[-1][2]) == {"address": "devbox:2222"})
went.clear(); check("only that service, only that port", [connect(*a) for a in (("devbox:2222", "FA"), ("devbox:2222", "WA"), ("devbox:2222", "no"), ("devbox:22", "FA"), ("devbox:443", "FA"), ("203.0.113.5:2222", "FA"), ("graf.example.com:443", "FA"))] == [200] + [403] * 6 and went == [("203.0.113.5", 2222)])
ips["devbox"] = "192.0.2.2"; check("its name points at a container by now: closed", connect("devbox:2222", "FA") == 502)
def box_at(a): sent.clear(); tap("h:fake:box"); says("Its address?"); msg(a)
box_at("198.51.100.1"); check("the bot's own machine, port 22 unless typed", wait(lambda: host() == "198.51.100.1:22") and connect("198.51.100.1:22", "FA") == 200)
FEATURES[:] = [{**box, "path": "/boom"}]; K["actions"]("fake", "/features"); box_at("203.0.113.9"); check("a failed one leaves the old open", says("HTTP 500") and host() == "198.51.100.1:22" and connect("203.0.113.9:22", "FA") == 403)
box_at("203.0.113.9:443"); says("HTTP 500"); kept["fake"]["host"] = "203.0.113.9:443"; check("SSH on port 443 is still SSH, at home too", connect("203.0.113.9:443", "FA") == 200)
del K["open"]; Net.getaddrinfo = look; kept["fake"]["host"] = "graf.example.com"
# the passphrase that locks what the services keep (lock.py)
L, d = K["lock"], tempfile.mkdtemp(); L.FILE, L.RAM = d + "/lock.json", d + "/ram"; K["want"].clear()
json.dump({"fake": {"keys": {"ADMIN_TOKEN": "FA"}}, "wa": {"keys": {"ADMIN_TOKEN": "WA"}}}, open(d + "/s", "w")); K["SERVICES"] = d + "/s"
K["services"] = lambda: json.load(open(d + "/s")); LS = ThreadingHTTPServer(("127.0.0.1", 0), K["Svc"]); threading.Thread(target=LS.serve_forever, daemon=True).start()
def getkey(tok):
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", LS.server_port, timeout=5); c.request("GET", "/key", headers={"Authorization": "Bearer " + tok}); r = c.getresponse(); b = r.read(); return json.loads(b)["key"] if r.status == 200 else r.status
def deleted(): return any(e[0] == "deleteMessage" for e in sent)
def typed(t, answer): sent.clear(); msg(t); return says(answer)
check("no passphrase yet: services store as is", getkey("FA") == 404)
check("a new one: too short, typed differently, then twice the same", typed("/passphrase", "Choose a passphrase") and typed("nine char", "10 characters") and typed("/my secret words", "not starting with /") and typed("correct horse battery", "once more") and wait(deleted) and typed("correct horse batterz", "differ")
      and not os.path.exists(L.FILE) and typed("correct horse battery", "once more") and typed("correct horse battery", "Passphrase set.") and wait(deleted))
k1 = getkey("FA"); import base64; check("each service gets its own key, for Fernet; nobody else any", len(base64.urlsafe_b64decode(k1)) == 32 and getkey("WA") != k1 and getkey("FA") == k1 and getkey("no") == 401)
check("on disk no key and no passphrase", set(json.load(open(L.FILE))) == {"salt", "check"} and "horse" not in open(L.FILE).read() and L.main.hex() not in open(L.FILE).read())
L.main = None; L.load(); check("the keeper alone restarts: still open", getkey("FA") == k1)
L.main = None; os.remove(L.RAM); L.load(); check("the machine restarts: locked", getkey("FA") == 423 and L.state() == "locked")
sent.clear(); K["passphrase"](); K["want"].update(token=True, signin="x"); check("... and the owner is asked", says("Type your passphrase here"))
check("a wrong one opens nothing, and is deleted", typed("correct horse batterz", "isn't the passphrase") and wait(deleted) and getkey("FA") == 423 and K["want"] == {"token": True, "signin": "x"})
got_ = []; so = K["turn_on"], K["set_token"]; K["turn_on"] = K["set_token"] = lambda *a: got_.append(a)
check("... then the right one: no other question gets it", typed("correct horse battery", "Unlocked.") and wait(deleted) and not got_ and K["want"] == {"token": True, "signin": "x"})
K["want"].clear(); L.main = None
FEATURES[:] = [other]; K["gw"] = real_gw; check("/extensions in between: a passphrase typed later still counts", typed("/extensions", "") and typed("correct horse battery", "Unlocked.") and wait(deleted) and getkey("FA") == k1)
check("open: it can't be forgotten by mistake; other words are no passphrase", typed("/passphrase forget", "Unlocked. The passphrase") and getkey("FA") == k1 and typed("hello", "Use /extensions") and not deleted())
L.main = None; sent.clear(); K["passphrase"](); says("Locked"); K["sessions"], ss = (lambda: K["say"]("the sessions")), K["sessions"]
check("/sessions while locked is a command", typed("/sessions", "the sessions") and not deleted()); K["sessions"] = ss
r_ = []; T_ = [threading.Thread(target=lambda: r_.append(L.unlock("correct horse battery"))), threading.Thread(target=lambda: (time.sleep(0.05), r_.append(L.forget())))]; [t.start() for t in T_]; [t.join() for t in T_]
check("forget while it unlocks: open, and the salt stays", r_ == [True, None] and os.path.exists(L.FILE) and L.state() == "open")
K["want"].clear(); L.main = None; os.remove(L.RAM); os.remove(L.FILE); K["bg"], bg_ = (lambda f, *a, **k: bg_(lambda: (time.sleep(0.3), f(*a, **k)))), K["bg"]; sent.clear()
for t in ("/passphrase", "correct horse battery", "correct horse battery"): msg(t)
K["bg"] = bg_; check("typed quickly, one right behind the other: all taken and deleted", says("Passphrase set.") and wait(lambda: sum(e[0] == "deleteMessage" for e in sent) == 2) and not says("Use /extensions", 0.1)); k1 = getkey("FA")
os.remove(L.FILE); L.main = None; typed("/passphrase", "Choose"); tap("x:on:fake", 778); K["want"]["signin"] = "fake"; msg("a-sign-in-code-long"); check("a sign-in asked meanwhile gets its code", wait(lambda: got_ == [("fake",), ("fake", "a-sign-in-code-long")]) and L.state() == "off")
K["turn_on"], K["set_token"] = so; K["want"].clear(); L.unlock("correct horse battery", new=True); k1 = getkey("FA")
check("on the command's own line: deleted", typed("/passphrase correct horse", "Unlocked.") and wait(deleted))
kept_ = open(L.FILE).read(); open(L.FILE, "w").write(""); L.load(); check("a broken file: locked, the keeper still starts", L.state() == "locked"); open(L.FILE, "w").write(kept_)
L.main = None; sent.clear(); K["passphrase"](); says("Locked"); K["run_action"]("fake", FEATURES[0], {}); says("Password?"); n0 = len(calls)
check("a service's late question while locked: the passphrase isn't its answer, the next message is", typed("correct horse battery", "Unlocked.") and wait(deleted) and len(calls) == n0 and (msg("pw9") or wait(lambda: any("pw9" in str(c[2]) for c in calls[n0:]))))
say_, tries, K["time"] = K["say"], [], type("T", (), {"sleep": lambda s: None, "__getattr__": lambda self, n: getattr(time, n)})(); K["time"].sleep = lambda s: None
def flaky(t, *a, **k): tries.append(t); return say_(t) if len(tries) > 2 else 1 / 0
L.main = None; K["say"] = flaky; sent.clear(); K["ask_to_unlock"](); check("asked again until Telegram can be reached", len(tries) == 3 and says("Locked since"))
tries.clear(); K["time"].sleep = lambda s: L.unlock("correct horse battery"); K["ask_to_unlock"](); K["say"], K["time"] = say_, time; check("... and not once it is unlocked", len(tries) == 1 and L.state() == "open")
L.main = None; K["handlers"]["fake"] = {"0": FEATURES[0]}; n0 = len(calls); K["tap_action"]("fake", "0"); says("Password?")
check("... nor after a tap on the service's action", typed("correct horse battery", "Unlocked.") and wait(deleted) and len(calls) == n0 and "action" in K["want"]); K["want"].clear()
L.main = None; check("lost: forgotten on the owner's word, then a new one gives other keys", typed("/passphrase forget", "Forgotten") and os.path.exists(L.FILE + ".old") and getkey("FA") == 404 and typed("/passphrase", "Choose") and typed("ten chars!", "once more") and typed("ten chars!", "Passphrase set.") and getkey("FA") not in (k1, 404, 423))
typed("/passphrase", "Unlocked"); os.remove(L.FILE); L.main = None; check("a guess after it was forgotten isn't the new one", not L.unlock("a guess") and L.state() == "off")
typed("/passphrase", "Choose"); typed("caf\u00e9 long enough", "once more"); tap("x:no:fake", 779); check("a No to something else doesn't end the choice; an accent typed on another keyboard is the same", typed("cafe\u0301 long enough", "Passphrase set."))
L.main = None; K["MAIL"].source("slow"); K["MAIL"].run("UPDATE sources SET fails = 9, next = ? WHERE name = 'slow'", time.time() + 3600); shut.append(1); sent.clear(); K["run_action"]("fake", {"name": "pick", "title": "Pick", "method": "PUT", "path": "/scope", "input": {"required": ["ids"], "properties": {"ids": {"x-options": "/opts"}}}}, {})
check("locked: a list says so", says("Pick: Locked: type"))
shut.clear(); check("unlocked: a source that failed meanwhile is looked at now, not an hour later", typed("caf\u00e9 long enough", "Unlocked.") and [K["MAIL"].source("slow")[k] for k in ("next", "fails")] == [0, 0]); K["MAIL"].run("DELETE FROM sources WHERE name = 'slow'")
check("a message right behind the right one is not a wrong one", L.unlock("hello"))
L.main = None; os.remove(L.FILE); K["want"].clear(); acts_, K["actions"] = K["actions"], lambda n, p: (msg("/passphrase"), K["handlers"].update({n: {"0": FEATURES[0]}})); cat_, K["catalog"] = K["catalog"], lambda: {"fake": {"features": "/f"}}
K["handlers"].pop("fake", None); sent.clear(); n0 = len(calls); K["tap_action"]("fake", "0"); K["actions"], K["catalog"] = acts_, cat_
check("a slow tap doesn't end a choice begun since", typed("another long one", "once more") and typed("another long one", "Passphrase set.") and len(calls) == n0); K["want"].clear()
open(L.RAM, "wb").write(b"x" * 32); L.main = None; L.load(); check("a key in memory that isn't this passphrase's is not used", L.state() == "locked")
# updates: told once, with short plain lines and what it rebuilds; Update rebuilds one by one; one that doesn't answer puts all back
inst_, slow_, cat2_, restart_, gw_ = K["inst"], K["inst_slow"], K["catalog"], K["restart"], K["gw"]
U = {"new": "b" * 40, "live": "a" * 40, "changed": ["google", "zoom"], "bot": True, "log": ["Google: file_download saves a Drive file as it is (Google's own files as a PDF)", "Zoom: times in the owner's zone"]}
CAT = {"google": {"title": "Google", "kind": "service", "on": True}, "zoom": {"title": "Zoom", "kind": "service", "on": False}, "claude": {"title": "Claude", "kind": "assistant", "on": True}}
went, built = [], []
K["inst_slow"] = lambda path: json.dumps(U); K["catalog"] = lambda *a: CAT
K["inst"] = lambda path, body=None: (went.append(path), json.dumps({"live": U["live"], "before": [], "logs": {}} if path == "/live" else {**U, "live": U["live"]}))[1]
K["restart"] = lambda n: built.append(n) or n not in fails
fails = set(); K["update_told"]["sha"] = None; sent.clear(); wait_ = K["wait_for_turns"]; K["wait_for_turns"] = lambda most=180: None
K["look_for_update"]()
check("update: told with short lines and what it rebuilds", says("Update available, 2 changes:\n- Google: file_download saves a Drive file as it is\n- Zoom: times in the owner's zone") and says("It rebuilds: Google, the assistant"))
sent.clear(); K["look_for_update"](); check("update: the same one isn't told twice", not [e for e in sent if e[0] == "say"])
sent.clear(); K["apply_update"](U["new"]); check("update: what is on is built again, the bot last; Zoom (off) not", built == ["google", "claude"] and went[-1] == "/update/" + U["new"] and says("Updated: Google, the assistant"))
fails.add("google"); built.clear(); went.clear(); sent.clear(); K["apply_update"](U["new"])
check("update: a service that doesn't answer: all back", went[-1] == "/update/" + U["live"] and built == ["google", "google"] and says("Google didn't answer after the update, so everything is back as it was") and "claude" not in built)
K["inst"], K["inst_slow"], K["catalog"], K["restart"], K["wait_for_turns"] = inst_, slow_, cat2_, restart_, wait_
owner_, file_ = K["OWNER"], K["OWNER_FILE"]; K["OWNER"], K["OWNER_FILE"] = None, tempfile.mkdtemp() + "/owner"; K["PAIR"][1:] = [time.time() + 600, 0]
stranger = lambda text: K["on_keeper"]({"message": {"message_id": 990, "text": text, "from": {"id": 7}, "chat": {"type": "private"}}})
for i in range(K["WRONG_MOST"]): stranger(f"/start guess{i}")
stranger(f"/start {K['PAIR'][0]}"); check("pairing: after 5 wrong codes even the right one pairs nobody", K["OWNER"] is None and K["PAIR"][1] == 0)
K["OWNER"], K["OWNER_FILE"] = owner_, file_
print(f"\n{sum(ok for _, ok in results)}/{len(results)} passed")
sys.exit(not all(ok for _, ok in results))
