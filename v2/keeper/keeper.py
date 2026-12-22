"""Keeper: no AI, holds the keys. Runs the Telegram AI chat, the bot's inbox and its egress proxy."""
import json
import os
import queue
import select
import socket
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = os.environ["TG_AI_TOKEN"]
OWNER = os.environ.get("TG_OWNER_ID", "")
ALLOW = set(os.environ.get("ALLOW_HOSTS", "api.anthropic.com,platform.claude.com").replace(" ", "").split(","))
inbox = queue.Queue()
told = set()  # strangers already told their ID


def tg(method, **params):
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/{method}", json.dumps(params).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["result"]


def poll():
    """Owner's private messages go to the inbox; anyone else learns their ID and nothing more."""
    offset = 0
    while True:
        try:
            for u in tg("getUpdates", offset=offset, timeout=50, allowed_updates=["message"]):
                offset = u["update_id"] + 1
                m = u.get("message") or {}
                if not m.get("text") or m["chat"]["type"] != "private":
                    continue
                sender = str(m["from"]["id"])
                if sender == OWNER:
                    inbox.put(m["text"])
                elif sender not in told and len(told) < 1000:
                    told.add(sender)
                    tg("sendMessage", chat_id=sender, text=f"Your Telegram ID is {sender}. Not allowed yet.")
        except Exception as e:  # network blips, Telegram 5xx: log and retry
            print(f"telegram: {e}")
            time.sleep(5)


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
        if self.path != "/reply":
            return self.reply(404)
        if not OWNER:
            return self.reply(503)
        n = max(0, int(self.headers.get("Content-Length") or 0))  # the bot is untrusted
        text = self.rfile.read(min(n, 80000)).decode(errors="replace")[:20000]
        try:
            for i in range(0, len(text), 2000):  # Telegram allows 4096 UTF-16 units; an emoji is 2
                if text[i:i + 2000].strip():  # Telegram refuses blank messages
                    tg("sendMessage", chat_id=OWNER, text=text[i:i + 2000])
        except Exception as e:
            print(f"telegram: {e}")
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


threading.Thread(target=poll, daemon=True).start()
threading.Thread(target=ThreadingHTTPServer(("", 3128), Proxy).serve_forever, daemon=True).start()
print("keeper up: api :8080, proxy :3128")
ThreadingHTTPServer(("", 8080), Api).serve_forever()
