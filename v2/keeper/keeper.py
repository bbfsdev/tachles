"""Keeper: no AI, holds the keys. Runs both Telegram bots (AI chat; keeper: pairing, catalog, Allow/Deny), the bot's inbox and its egress proxy."""
import json
import os
import queue
import re
import secrets
import select
import socket
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.umask(0o077)  # the owner and token files: keeper only

KEEPER = os.environ["TG_KEEPER_TOKEN"]  # the only token at install; the keeper guides creating the AI bot
AI_FILE = "/home/keeper/ai_token"  # written when the owner pastes the AI bot's token here
TOKEN = os.environ.get("TG_AI_TOKEN") or (open(AI_FILE).read().strip() if os.path.exists(AI_FILE) else "")
OWNER_FILE = "/home/keeper/owner"  # written by pairing
OWNER = os.environ.get("TG_OWNER_ID") or (open(OWNER_FILE).read().strip() if os.path.exists(OWNER_FILE) else "")
PAIR = (secrets.token_urlsafe(9), time.time() + 600)  # one-time code, 10 minutes
ALLOW = set(os.environ.get("ALLOW_HOSTS", "api.anthropic.com,platform.claude.com").replace(" ", "").split(","))
inbox = queue.Queue()
told = set()  # strangers already told their ID
asks = {}  # open Allow/Deny questions: id -> Queue(1); a tap or the timeout pops it, the first one wins
slots = threading.BoundedSemaphore(3)
INSTALLER = "http://installer:8081"
want = {}  # what the keeper waits for from the owner: "token" (the AI bot's), or "signin" (an assistant's code)
offered = {}  # catalog name -> when the bot last offered it
tapped = set()  # catalog messages already answered
SERVICES = "/home/keeper/services.json"  # per catalog entry: its generated keys, the assistant's token, the chats it may read
services_lock = threading.Lock()
picker, picker_lock = {}, threading.Lock()  # the open chat list: name, chats, on (ticked ids), page, msg; one tap at a time


def note(who, text):
    """TRANSCRIPT=1 (dev only): both chats with the owner, to a file in the keeper's volume. Pasted tokens and codes are hidden."""
    if os.environ.get("TRANSCRIPT"):
        with open("/home/keeper/transcript.txt", "a") as f:
            f.write(f"{time.strftime('%m-%d %H:%M:%S')} {who}: {text}\n")


def tg(method, token=None, **params):
    if method in ("sendMessage", "editMessageText") and params.get("chat_id") == OWNER:
        note("keeper" if token == KEEPER else "ai", params["text"])
    req = urllib.request.Request(f"https://api.telegram.org/bot{token or TOKEN}/{method}", json.dumps(params).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["result"]


def flat(s, n):
    """One line: the AI's text can't fake a "→ ..." result line."""
    return " ".join(str(s).split())[:n]


def say(text, rows=None):
    return tg("sendMessage", KEEPER, chat_id=OWNER, text=text, link_preview_options={"is_disabled": True},
       **({"reply_markup": {"inline_keyboard": rows}} if rows else {}))


def button(text, data):
    return [{"text": text, "callback_data": data}]


def inst(path, body=None):
    with urllib.request.urlopen(urllib.request.Request(INSTALLER + path, body), timeout=10 if body is None else 3000) as r:  # a first build can take long
        return r.read().decode()


def catalog(*more):
    return json.loads(inst("/catalog?" + ",".join([*services(), *more])))  # with the copies made here (several accounts)


cached, cache_lock = [0, {}], threading.Lock()


def bot_catalog():
    """The bot may call this in a loop: at most one installer call per 10 seconds."""
    with cache_lock:
        if time.time() - cached[0] > 10:
            cached[:] = [time.time(), catalog()]
        return cached[1]


def services():
    return json.load(open(SERVICES)) if os.path.exists(SERVICES) else {}


def service(name, keys=(), **change):
    """Change one entry's record, creating the keys it lists that it lacks; written whole, then renamed into place."""
    with services_lock:
        s = services()
        e = s.setdefault(name, {})
        e.update(change)
        for k in keys:
            e.setdefault("keys", {}).setdefault(k, secrets.token_urlsafe(32))
        with open(SERVICES + ".tmp", "w") as f:
            json.dump(s, f)
        os.replace(SERVICES + ".tmp", SERVICES)
        return e


def gw(name, path, body=None, method=None, timeout=120):
    """A service's admin API, with the key only the keeper has. Retries while it starts."""
    req = urllib.request.Request(bot_catalog()[name]["url"] + path, body and json.dumps(body).encode(), method=method, headers={
        "Authorization": f"Bearer {services()[name]['keys']['ADMIN_TOKEN']}", "Content-Type": "application/json"})
    for i in range(10):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except OSError as err:  # retry only while it isn't listening yet (or restarts), not a refusal or a hang
            if i == 9 or not isinstance(getattr(err, "reason", err), (ConnectionError, socket.gaierror)):
                raise
            time.sleep(3)


def linked(name, tries=30):
    """The gateway's status; after a (re)start it takes up to a minute to know "ok" (linked) or "needs_human" (not)."""
    for _ in range(tries):
        if (st := gw(name, "/admin/status")["status"]) in ("ok", "needs_human"):
            break
        time.sleep(3)
    if st == "ok" and "chats" not in services().get(name, {}):  # linked, but the assistant's token never got there
        share(name, "*")
    return st


def reads(chats):
    return "all chats" if chats == "*" else f"{len(chats)} chats"


def setup():
    """Keeper first: right after pairing (or Start), the assistant's own chat, then pick the assistant if none is on yet."""
    if not TOKEN:
        want["token"] = True
        return say("Your assistant needs its own Telegram bot:\n"
                   "1. Open @BotFather.\n2. Send /newbot and pick a name (or, to reuse a bot: /mybots, pick it, API Token).\n"
                   "3. Copy the token and paste it here. Only this chat sees it.",
                   [[{"text": "Open BotFather", "url": "https://t.me/BotFather"}]])
    for _ in range(5):  # at boot the installer may still be starting
        try:
            cat = catalog()
            break
        except OSError:
            time.sleep(3)
    else:
        cat = catalog()
    if not any(e["on"] for e in cat.values() if e["kind"] == "assistant"):
        say("Pick your assistant:", [button(e["title"], f"x:on:{n}") for n, e in cat.items() if e["kind"] == "assistant"])


def set_token(t):
    """The AI bot's token, pasted here (never in the AI chat): check it, keep it, start that chat."""
    global TOKEN
    try:
        name = t != KEEPER and tg("getMe", t)["username"]
    except Exception:
        name = None
    if not name:
        want["token"] = True
        return say("That isn't a working token for a new bot. Paste the token again.")
    with open(AI_FILE, "w") as f:
        f.write(t)
    TOKEN = t
    threading.Thread(target=poll, args=(TOKEN, on_ai), daemon=True).start()
    say(f"@{name} is your assistant's chat.")
    setup()


def extensions():
    say("Tap to turn on, or for the settings of what is on (✓):", [button(("✓ " if e["on"] else "") + e["title"], f"x:{'menu' if e['on'] else 'on'}:{n}")
                                                                 for n, e in catalog().items()])


def menu(name):
    """One service's settings: link it, or which chats the assistant reads; turn it off."""
    e, rows = catalog()[name], [button("Turn off", f"x:off:{name}")]
    rows += [button("Add another account", f"x:add:{name.partition('-')[0]}")] if e.get("copies") else []
    if e.get("link") != "phone":
        return say(e["title"], rows)
    try:
        st = linked(name, 1)
    except Exception:  # whatever is wrong with it, Turn off stays reachable
        return say(f"{e['title']}: not answering", rows)
    if st in ("needs_human", "pairing"):  # pairing: a code given earlier may have lapsed
        return say(f"{e['title']}: not linked", [button("Link", f"x:link:{name}")] + rows)
    if st != "ok":
        return say(f"{e['title']}: not ready ({st}), try again in a minute", rows)
    say(f"{e['title']}: linked, the assistant reads {reads(services().get(name, {}).get('chats', '*'))}",
        [button("Choose chats", f"x:chats:{name}")] + rows)


def ask_phone(name, first=""):
    want.clear()  # one question at a time: the answer goes to the last one asked
    want["phone"] = name
    say(first + "Send your WhatsApp number with the country code, e.g. +44 7700 900123.")


def add(name, label=None):
    """Another account: a copy named <entry>-<label>, asked for first."""
    if label is not None and re.fullmatch(r"[a-z0-9]{1,12}", label := label.strip().lower()):
        return turn_on(f"{name}-{label}")
    want.clear()
    want["copy"] = name
    say(("That name won't do. " if label is not None else "") + "A short name for the new account, e.g. work (letters or digits, up to 12).")


def turn_on(name, code=None):
    if not TOKEN:  # the assistant's chat comes first
        return setup()
    e = catalog(name)[name]
    if code is not None:  # the owner pasted the sign-in code here, never in the AI chat
        inst(f"/signin/{name}/code", code.encode())
    say(f"Starting {e['title']}…" + (" The first time takes a few minutes." if name not in services() else ""))
    keys = service(name, e.get("keys", [])).get("keys", {})
    if link := inst(f"/start/{name}", json.dumps({k: keys[k] for k in e.get("keys", [])}).encode()):  # it needs a sign-in first
        want["signin"] = name
        return say(f"Sign in to {e['title']}: {link}\nThen paste the code you get here.")
    cached[0] = 0  # a new copy: the bot's catalog and the service calls see it now
    if e.get("link") == "phone" and (st := linked(name)) == "needs_human":
        return ask_phone(name, f"{e['title']} is on. Now link it: ")
    if e.get("link") == "phone" and st != "ok":
        return say(f"{e['title']} is on and still starting. {e['title']} in /extensions links it in a minute.")
    say(f"{e['title']} is ready. Open @{tg('getMe')['username']} and say hi." if e["kind"] == "assistant" else f"{e['title']} is on.")


def link(name, phone):
    """A code to type in WhatsApp (Telegram is usually on the same phone, which can't scan its own screen), then wait."""
    t = bot_catalog()[name]["title"]
    try:
        code = gw(name, "/admin/pair", {"phone": phone}, timeout=200)["code"]  # a first start of WhatsApp Web is slow
    except urllib.error.HTTPError as err:
        if err.code == 409:
            return say(f"{t} can't take a new link now: it is linked already, or still starting. Try Link again in a minute.")
        return ask_phone(name, "That number didn't work. " if err.code == 400 else "WhatsApp didn't answer, try again. ")
    say(f"On your phone: WhatsApp > Settings > Linked devices > Link a device > Link with phone number instead. Enter: {code}")
    for i in range(60):
        time.sleep(5)
        if (s := gw(name, "/admin/status"))["status"] == "needs_human" and i > 2:  # the pairing failed: say why now
            return say(f"Not linked: {flat(s['detail'], 200)}. {t} in /extensions to try again.")
        if s["status"] == "ok":
            share(name, chats := services().get(name, {}).get("chats", "*"))  # a re-link keeps the owner's limit
            return say(f"{t} is linked. Your assistant can read {reads(chats)}; {t} in /extensions changes it.")
    say(f"Not linked yet. {t} in /extensions for a new code.")


def chats(name, page=0, msg=None):
    """Checkboxes: the chats the assistant may read, newest first, 10 per page; all by default."""
    if msg is None:
        picker.clear()
        picker.update(name=name, chats=gw(name, "/admin/chats"))
        picker["on"] = {c["id"] for c in picker["chats"]} if (had := services().get(name, {}).get("chats", "*")) == "*" else set(had)
        if not picker["chats"]:
            return say("No chats yet: WhatsApp is still loading them. Try again in a few minutes.")
    picker["page"], cs = page, picker["chats"][page * 10:page * 10 + 10]
    rows = [button(("☑ " if c["id"] in picker["on"] else "☐ ") + flat(c["name"] or c["id"].split("@")[0], 40), f"c:{page * 10 + i}")
            for i, c in enumerate(cs)]
    nav = [{"text": t, "callback_data": f"c:p{p}"} for t, p, ok in (("◀", page - 1, page), ("▶", page + 1, len(picker["chats"]) > page * 10 + 10)) if ok]
    rows += [nav] if nav else []
    rows += [button("All chats, new ones too", "c:all"), button(f"Only the ticked ({len(picker['on'])})", "c:save")]
    if msg:
        return tg("editMessageReplyMarkup", KEEPER, chat_id=OWNER, message_id=msg, reply_markup={"inline_keyboard": rows})
    picker["msg"] = say("Which chats may your assistant read? Tap to tick, then Save.", rows)["message_id"]


def share(name, chats):
    """The assistant's token on the service, for these chats ("*": all, new ones too)."""
    token = service(name, ["ASSISTANT"])["keys"]["ASSISTANT"]  # made once, under the lock; never sent to the installer
    gw(name, "/admin/clients/assistant", {"token": token, "chats": chats}, "PUT")
    service(name, chats=chats)


def locked(f, *args):
    """The chat list changes one tap at a time."""
    with picker_lock:
        return f(*args)


def tick(arg, msg):
    if picker.get("msg") != msg:
        return say("That list is old: /extensions for a new one.")
    name = picker["name"]
    if arg in ("save", "all"):
        share(name, chosen := "*" if arg == "all" else sorted(picker["on"]))
        n = reads(chosen)
        picker.clear()
        return tg("editMessageText", KEEPER, chat_id=OWNER, message_id=msg, text=f"Your assistant may read {n} in {bot_catalog()[name]['title']}.")
    if arg.startswith("p"):
        return chats(name, int(arg[1:]), msg)
    picker["on"] ^= {picker["chats"][int(arg)]["id"]}
    chats(name, picker["page"], msg)


def turn_off(name):
    inst(f"/stop/{name}", b"")
    say(f"{catalog()[name]['title']} is off.")


def bg(f, *args):
    """Installs take minutes: off the Telegram poller, and any failure ends with a way to retry."""
    def go():
        try:
            f(*args)
        except Exception as e:
            print(f"catalog: {e}")
            try:
                say("That didn't work. /extensions to try again.")
            except Exception:
                pass
    threading.Thread(target=go, daemon=True).start()


def poll(token, handle):
    offset = 0
    while True:
        try:
            for u in tg("getUpdates", token, offset=offset, timeout=50, allowed_updates=["message", "callback_query"]):
                offset = u["update_id"] + 1
                handle(u)
        except Exception as e:  # network blips, Telegram 5xx: log and retry
            print(f"telegram: {e}")
            time.sleep(5)


def private(u):
    m = u.get("message") or {}
    return (m, str(m["from"]["id"])) if m.get("text") and m["chat"]["type"] == "private" else (None, None)


def on_ai(u):
    """Owner's private messages go to the inbox; anyone else learns their ID and nothing more."""
    m, sender = private(u)
    if not m:
        return
    if sender == OWNER:
        note("owner > ai", m["text"])
        inbox.put(m["text"])
    elif sender not in told and len(told) < 1000:
        told.add(sender)
        tg("sendMessage", chat_id=sender, text=f"Your Telegram ID is {sender}. Not allowed yet.")


def on_keeper(u):
    """Pairing (/start <code>, once), the catalog (/extensions, sign-in) and the owner's Allow/Deny taps. Ignores everyone else."""
    global OWNER
    if q := u.get("callback_query"):
        if str(q["from"]["id"]) != OWNER:
            return
        if q["data"].startswith("c:"):  # the chat list: tick, page, save
            bg(locked, tick, q["data"][2:], q["message"]["message_id"])
            return bg(tg, "answerCallbackQuery", KEEPER, callback_query_id=q["id"])
        if q["data"].startswith("x:"):  # catalog buttons: x:on|off|no|menu|link|chats|add:<name>; only the first tap counts, the buttons go away
            _, act, name = q["data"].split(":")
            if ok := q["message"]["message_id"] not in tapped:
                tapped.add(q["message"]["message_id"])
                if act != "no":
                    bg({"on": turn_on, "off": turn_off, "menu": menu, "link": ask_phone, "chats": lambda n: locked(chats, n), "add": add}[act], name)
        else:  # Allow/Deny: <ask id>:<option>
            ask_id, _, i = q["data"].partition(":")
            if ok := asks.pop(ask_id, None):
                ok.put(int(i))
        try:  # record the choice in the chat; the buttons go away
            if ok:
                m = q["message"]
                chosen = next(b["text"] for row in m["reply_markup"]["inline_keyboard"] for b in row if b["callback_data"] == q["data"])
                tg("editMessageText", KEEPER, chat_id=OWNER, message_id=m["message_id"], text=f"{m['text']}\n→ {chosen}")
            tg("answerCallbackQuery", KEEPER, callback_query_id=q["id"], text="On it…" if ok else "too late")
        except Exception as e:
            print(f"telegram: {e}")
        return
    m, sender = private(u)
    if m and sender == OWNER:
        note("owner > keeper", "(hidden)" if want else m["text"])
        if m["text"] == "/extensions" or m["text"].startswith("/start"):
            want.clear()  # a command ends any wait for a token or code
            bg(extensions if m["text"] == "/extensions" else setup)
        elif want.pop("token", None):
            bg(tg, "deleteMessage", KEEPER, chat_id=OWNER, message_id=m["message_id"])  # don't keep the token in the chat
            bg(set_token, m["text"].strip())
        elif name := want.pop("copy", None):
            bg(add, name, m["text"])
        elif name := want.pop("phone", None):
            bg(link, name, m["text"].strip())
        elif "signin" in want and " " in m["text"].strip():
            bg(say, "That doesn't look like a code. Paste just the code, or /extensions to start over.")
        elif name := want.pop("signin", None):
            bg(turn_on, name, m["text"].strip())
        else:
            bg(say, "Use /extensions to turn things on or off; talk to your assistant in its own chat.")
    elif m and not OWNER and m["text"] == f"/start {PAIR[0]}" and time.time() < PAIR[1]:
        with open(OWNER_FILE, "w") as f:
            f.write(sender)
        OWNER = sender
        say("Paired. Sign-ins, approvals and /extensions come here.")
        bg(setup)


class Base(BaseHTTPRequestHandler):
    def reply(self, code, body=b"", ctype=None):
        try:
            self.send_response(code)
            if ctype:
                self.send_header("Content-Type", ctype)
            self.end_headers()
            self.wfile.write(body)
        except OSError:  # the client hung up first
            pass


class Api(Base):
    """For the bot: GET /next waits for the owner's next message, POST /reply sends text to the owner only,
    GET /catalog lists what can be turned on, POST /offer suggests one to the owner (buttons here, not in the AI chat)."""
    def do_GET(self):
        if self.path.startswith("/mcp/"):
            return self.reply(405)  # no event stream: every answer comes with its request
        if self.path == "/health":
            return self.reply(200, b"ok\n")
        if self.path == "/catalog":
            try:
                return self.reply(200, json.dumps({n: {k: e[k] for k in ("title", "kind", "on", "mcp") if k in e}
                                                   for n, e in bot_catalog().items()}).encode())  # what the bot needs, no more
            except Exception:
                return self.reply(502)
        if self.path != "/next":
            return self.reply(404)
        try:
            self.reply(200, inbox.get(timeout=10).encode())
        except queue.Empty:
            self.reply(204)

    def do_POST(self):
        if self.path.startswith("/mcp/"):
            return self.mcp(self.path[5:])
        if self.path not in ("/reply", "/ask", "/offer"):
            return self.reply(404)
        if not OWNER:
            return self.reply(503)
        n = max(0, int(self.headers.get("Content-Length") or 0))  # the bot is untrusted
        text = self.rfile.read(min(n, 80000)).decode(errors="replace")[:20000]
        if self.path == "/ask":
            return self.ask(text)
        if self.path == "/offer":
            return self.offer(text.strip())
        try:
            for i in range(0, len(text), 2000):  # Telegram allows 4096 UTF-16 units; an emoji is 2
                if text[i:i + 2000].strip():  # Telegram refuses blank messages
                    tg("sendMessage", chat_id=OWNER, text=text[i:i + 2000])
        except Exception as e:
            print(f"telegram: {e}")
            return self.reply(502)
        self.reply(200)

    def mcp(self, name):
        """The assistant's MCP calls to a service, with the token only the keeper has: the chats the owner picked (its menu in /extensions)."""
        try:
            e = bot_catalog().get(name) or {}
            if not (e.get("mcp") and e["on"]):
                return self.reply(503)
            n = max(0, int(self.headers.get("Content-Length") or 0))
            headers = {k: v for k in ("Content-Type", "Accept", "Mcp-Protocol-Version") if (v := self.headers.get(k))}
            req = urllib.request.Request(e["url"] + "/mcp", self.rfile.read(min(n, 80000)), {
                **headers, "Authorization": f"Bearer {services().get(name, {}).get('keys', {}).get('ASSISTANT', '')}"})  # no token yet: tools list, calls refused
            with urllib.request.urlopen(req, timeout=300) as r:
                code, ctype, body = r.status, r.headers.get("Content-Type"), r.read()
        except urllib.error.HTTPError as err:
            code, ctype, body = err.code, err.headers.get("Content-Type"), err.read()
        except Exception:
            return self.reply(502)
        self.reply(code, body, ctype)

    def ask(self, body):
        """{title, options: [names]} -> buttons in the keeper chat -> {"choice": index, or null if no answer in time}."""
        ask_id, choice = secrets.token_hex(4), None
        try:
            req = json.loads(body)
            text = f'The bot asks: {flat(req["title"], 500)}'
            buttons = [[{"text": flat(name, 40) or str(i + 1), "callback_data": f"{ask_id}:{i}"}] for i, name in enumerate(list(req["options"])[:6])]
        except Exception:
            return self.reply(400)
        if not buttons:
            return self.reply(400)
        if not slots.acquire(False):  # a looping bot must not hold threads or flood the owner
            return self.reply(429)
        asks[ask_id] = answer = queue.Queue(1)
        deadline = time.time() + 230  # counted from the request: stays under the bridge's 300 s fetch limit
        try:
            msg = tg("sendMessage", KEEPER, chat_id=OWNER, text=text, reply_markup={"inline_keyboard": buttons})
            try:
                choice = answer.get(timeout=max(0, deadline - time.time()))
            except queue.Empty:
                if asks.pop(ask_id, None):  # the timeout won: no answer = no; the buttons go away
                    tg("editMessageText", KEEPER, chat_id=OWNER, message_id=msg["message_id"], text=f"{text}\n→ no answer (denied)")
                else:  # a tap won at this very moment
                    choice = answer.get(timeout=5)
        except Exception as e:
            print(f"telegram: {e}")
        finally:
            asks.pop(ask_id, None)
            slots.release()
        self.reply(200, json.dumps({"choice": choice}).encode())

    def offer(self, name):
        """One suggestion per entry per hour; the owner decides with a tap."""
        try:
            e = bot_catalog().get(name)
            if not e or e["on"] or time.time() - offered.get(name, 0) < 3600:
                return self.reply(409)
            offered[name] = time.time()
            say(f"Your assistant suggests turning on {e['title']}.", [button("Turn on", f"x:on:{name}"), button("No", f"x:no:{name}")])
        except Exception as e:
            offered.pop(name, None)
            print(f"catalog: {e}")
            return self.reply(502)
        self.reply(200)


class Proxy(Base):
    """HTTPS tunnel (CONNECT) to the allowed hosts only."""
    def do_CONNECT(self):
        host, _, port = self.path.rpartition(":")
        if host not in ALLOW or port != "443":
            print(f"proxy: blocked {self.path}")
            return self.reply(403)
        try:
            up = socket.create_connection((host, 443), timeout=10)
        except OSError:
            return self.reply(502)
        with up:
            up.settimeout(None)
            self.reply(200)
            ends = {self.connection: up, up: self.connection}
            try:
                while (ready := select.select(list(ends), [], [], 300)[0]):
                    for s in ready:
                        if not (data := s.recv(65536)):
                            return
                        ends[s].sendall(data)
            except OSError:  # either side reset
                pass


if TOKEN:
    threading.Thread(target=poll, args=(TOKEN, on_ai), daemon=True).start()
threading.Thread(target=poll, args=(KEEPER, on_keeper), daemon=True).start()
if not OWNER:
    try:
        name = tg("getMe", KEEPER)["username"]
    except Exception:
        name = "<keeper bot>"
    print(f"pair (once, 10 minutes; restart the keeper for a new link): https://t.me/{name}?start={PAIR[0]}")
else:  # after a restart, ask only for what is missing
    bg(setup)
BOT_SIDE = socket.gethostbyname("keeper-bot-side")  # the api and proxy listen on the AI bot's network only, not the services'
threading.Thread(target=ThreadingHTTPServer((BOT_SIDE, 3128), Proxy).serve_forever, daemon=True).start()
print("keeper up: api :8080, proxy :3128")
ThreadingHTTPServer((BOT_SIDE, 8080), Api).serve_forever()
