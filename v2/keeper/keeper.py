"""Keeper: no AI, holds the keys. Runs both Telegram bots (AI chat; keeper: pairing, Allow/Deny), the bot's inbox and its egress proxy."""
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

TOKEN, KEEPER = os.environ["TG_AI_TOKEN"], os.environ["TG_KEEPER_TOKEN"]
OWNER_FILE = "/home/keeper/owner"  # written by pairing
OWNER = os.environ.get("TG_OWNER_ID") or (open(OWNER_FILE).read().strip() if os.path.exists(OWNER_FILE) else "")
PAIR = (secrets.token_urlsafe(9), time.time() + 600)  # one-time code, 10 minutes
ALLOW = set(os.environ.get("ALLOW_HOSTS", "api.anthropic.com,platform.claude.com").replace(" ", "").split(","))
inbox = queue.Queue()
told = set()  # strangers already told their ID
asks = {}  # open Allow/Deny questions: id -> Queue(1); a tap or the timeout pops it, the first one wins
slots = threading.BoundedSemaphore(3)


def tg(method, token=TOKEN, **params):
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", json.dumps(params).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["result"]


def flat(s, n):
    """One line: the AI's text can't fake a "→ ..." result line."""
    return " ".join(str(s).split())[:n]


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
        inbox.put(m["text"])
    elif sender not in told and len(told) < 1000:
        told.add(sender)
        tg("sendMessage", chat_id=sender, text=f"Your Telegram ID is {sender}. Not allowed yet.")


def on_keeper(u):
    """Pairing (/start <code>, once) and the owner's Allow/Deny taps. Ignores everyone else."""
    global OWNER
    if q := u.get("callback_query"):
        if str(q["from"]["id"]) != OWNER:
            return
        ask_id, _, i = q["data"].partition(":")
        if a := asks.pop(ask_id, None):
            a.put(int(i))
            try:  # record the decision in the chat
                tg("editMessageText", KEEPER, chat_id=OWNER, message_id=q["message"]["message_id"],
                   text=f'{q["message"]["text"]}\n→ {q["message"]["reply_markup"]["inline_keyboard"][int(i)][0]["text"]}')
            except Exception as e:
                print(f"telegram: {e}")
        tg("answerCallbackQuery", KEEPER, callback_query_id=q["id"], text="" if a else "too late")
        return
    m, sender = private(u)
    if m and not OWNER and m["text"] == f"/start {PAIR[0]}" and time.time() < PAIR[1]:
        with open(OWNER_FILE, "w") as f:
            f.write(sender)
        OWNER = sender
        tg("sendMessage", KEEPER, chat_id=sender, text="Paired. Approvals will come here.")


class Base(BaseHTTPRequestHandler):
    def reply(self, code, body=b""):
        try:
            self.send_response(code)
            self.end_headers()
            self.wfile.write(body)
        except OSError:  # the client hung up first
            pass


class Api(Base):
    """For the bot: GET /next waits for the owner's next message, POST /reply sends text to the owner only."""
    def do_GET(self):
        if self.path == "/health":
            return self.reply(200, b"ok\n")
        if self.path != "/next":
            return self.reply(404)
        try:
            self.reply(200, inbox.get(timeout=10).encode())
        except queue.Empty:
            self.reply(204)

    def do_POST(self):
        if self.path not in ("/reply", "/ask"):
            return self.reply(404)
        if not OWNER:
            return self.reply(503)
        n = max(0, int(self.headers.get("Content-Length") or 0))  # the bot is untrusted
        text = self.rfile.read(min(n, 80000)).decode(errors="replace")[:20000]
        if self.path == "/ask":
            return self.ask(text)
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


threading.Thread(target=poll, args=(TOKEN, on_ai), daemon=True).start()
threading.Thread(target=poll, args=(KEEPER, on_keeper), daemon=True).start()
if not OWNER:
    try:
        name = tg("getMe", KEEPER)["username"]
    except Exception:
        name = "<keeper bot>"
    print(f"pair (once, 10 minutes; restart the keeper for a new link): https://t.me/{name}?start={PAIR[0]}")
threading.Thread(target=ThreadingHTTPServer(("", 3128), Proxy).serve_forever, daemon=True).start()
print("keeper up: api :8080, proxy :3128")
ThreadingHTTPServer(("", 8080), Api).serve_forever()
