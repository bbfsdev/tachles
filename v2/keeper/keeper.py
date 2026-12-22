"""Keeper: no AI, holds the keys. Runs both Telegram bots (AI chat; keeper: pairing, catalog, Allow/Deny), the bot's inbox and its egress proxy."""
import json
import os
import queue
import secrets
import select
import socket
import threading
import time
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
    tg("sendMessage", KEEPER, chat_id=OWNER, text=text, link_preview_options={"is_disabled": True},
       **({"reply_markup": {"inline_keyboard": rows}} if rows else {}))


def button(text, data):
    return [{"text": text, "callback_data": data}]


def inst(path, body=None):
    with urllib.request.urlopen(urllib.request.Request(INSTALLER + path, body), timeout=10 if body is None else 3000) as r:  # a first build can take long
        return r.read().decode()


def catalog():
    return json.loads(inst("/catalog"))


cached, cache_lock = [0, {}], threading.Lock()


def bot_catalog():
    """The bot may call this in a loop: at most one installer call per 10 seconds."""
    with cache_lock:
        if time.time() - cached[0] > 10:
            cached[:] = [time.time(), catalog()]
        return cached[1]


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
    say("Tap to turn on or off:", [button(("✓ " if e["on"] else "") + e["title"], f"x:{'off' if e['on'] else 'on'}:{n}")
                                   for n, e in catalog().items()])


def turn_on(name, code=None):
    if not TOKEN:  # the assistant's chat comes first
        return setup()
    e = catalog()[name]
    if code is not None:  # the owner pasted the sign-in code here, never in the AI chat
        inst(f"/signin/{name}/code", code.encode())
    say(f"Getting {e['title']} ready… the first time takes a few minutes.")
    if link := inst(f"/start/{name}", b""):  # it needs a sign-in first
        want["signin"] = name
        return say(f"Sign in to {e['title']}: {link}\nThen paste the code you get here.")
    say(f"{e['title']} is ready. Open @{tg('getMe')['username']} and say hi." if e["kind"] == "assistant" else f"{e['title']} is on.")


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
        if q["data"].startswith("x:"):  # catalog buttons: x:on|off|no:<name>; only the first tap counts, the buttons go away
            _, act, name = q["data"].split(":")
            if ok := q["message"]["message_id"] not in tapped:
                tapped.add(q["message"]["message_id"])
                if act != "no":
                    bg(turn_on if act == "on" else turn_off, name)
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
    def reply(self, code, body=b""):
        try:
            self.send_response(code)
            self.end_headers()
            self.wfile.write(body)
        except OSError:  # the client hung up first
            pass


class Api(Base):
    """For the bot: GET /next waits for the owner's next message, POST /reply sends text to the owner only,
    GET /catalog lists what can be turned on, POST /offer suggests one to the owner (buttons here, not in the AI chat)."""
    def do_GET(self):
        if self.path == "/health":
            return self.reply(200, b"ok\n")
        if self.path == "/catalog":
            try:
                return self.reply(200, json.dumps(bot_catalog()).encode())
            except Exception:
                return self.reply(502)
        if self.path != "/next":
            return self.reply(404)
        try:
            self.reply(200, inbox.get(timeout=10).encode())
        except queue.Empty:
            self.reply(204)

    def do_POST(self):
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
threading.Thread(target=ThreadingHTTPServer(("", 3128), Proxy).serve_forever, daemon=True).start()
print("keeper up: api :8080, proxy :3128")
ThreadingHTTPServer(("", 8080), Api).serve_forever()
