"""A stand-in for the Telegram Bot API, for end-to-end runs. The bots call /bot<token>/<method> as on api.telegram.org;
a scenario plays the owner through /ctl/message|file|document|tap and reads every call the bots made with GET /ctl/sent?since=N."""
import itertools
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

lock = threading.Condition()
gone = set()  # deleted topics
METHODS = {"sendMessage", "editMessageText", "editMessageReplyMarkup", "deleteMessage", "answerCallbackQuery", "sendDocument", "sendPhoto", "sendVoice", "sendVideo", "sendAudio", "editForumTopic", "setMySettings", "createForumTopic", "deleteForumTopic"}  # those the keeper may use, all in the real API
updates, sent, files, shown, ids = {}, [], {}, {}, itertools.count(1000)  # token -> pending updates; the bots' calls; file_id -> bytes; message_id -> it as shown


def push(token, u):
    with lock:
        u["update_id"] = next(ids)
        updates.setdefault(token, []).append(u)
        lock.notify_all()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, obj=None, raw=None):
        b = raw if raw is not None else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        b = self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}"
        if "multipart" in self.headers.get("Content-Type", ""):  # sendDocument
            return {k: v for k, v in re.findall(r'name="(\w+)"[^\r]*(?:\r\n[^\r]+)?\r\n\r\n(.*?)\r\n--', b.decode(errors="replace"), re.S)}
        return json.loads(b)

    def do_GET(self):
        if self.path.startswith("/file/bot"):  # a document the owner sent
            fid = self.path.rsplit("/", 1)[1]
            return self.reply(200, raw=files[fid]) if fid in files else self.reply(404, {"ok": False})
        if self.path.startswith("/ctl/sent"):
            with lock:
                return self.reply(200, sent[int(self.path.partition("since=")[2] or 0):])
        self.do_POST()

    def do_POST(self):
        p = self.path.strip("/").split("/")
        if p[0] == "ctl":
            return self.ctl(p[1], self.body())
        if len(p) != 2 or not p[0].startswith("bot"):
            return self.reply(404, {"ok": False})
        token, method, a = p[0][3:], p[1], self.body()
        if method == "getUpdates":
            return self.reply(200, {"ok": True, "result": self.updates(token, a)})
        if method == "getMe":  # the username comes from the token: "keeper:..." -> @keeper_bot
            return self.reply(200, {"ok": True, "result": {"id": 1, "is_bot": True, "username": token.split(":")[0] + "_bot"}})
        if method == "getFile":
            return self.reply(200, {"ok": True, "result": {"file_id": a["file_id"], "file_path": f"documents/{a['file_id']}"}})
        if method not in METHODS:
            return self.reply(404, {"ok": False, "description": "Not Found"})
        if isinstance(a.get("reply_parameters", {}), str) and not a["reply_parameters"].startswith('{"'):  # in a form it must be JSON
            return self.reply(400, {"ok": False, "description": "Bad Request: can't parse reply parameters JSON object"})
        if a.get("message_thread_id") in gone:
            return self.reply(400, {"ok": False, "description": "Bad Request: " + ("TOPIC_ID_INVALID" if method.endswith("ForumTopic") else "message thread not found")})
        if method == "deleteForumTopic":
            gone.add(a["message_thread_id"])
        mid = next(ids) if method.startswith("send") or method == "createForumTopic" else a.get("message_id")
        with lock:
            sent.append({"n": len(sent), "token": token, "method": method, "params": a, "message_id": mid})
            if method in ("sendMessage", "editMessageText", "editMessageReplyMarkup"):  # what a tap on it carries, as in Telegram
                shown[mid] = {**shown.get(mid, {}), **{k: a[k] for k in ("text", "reply_markup") if k in a}}
                if method == "editMessageText" and "reply_markup" not in a:
                    shown[mid].pop("reply_markup", None)
        self.reply(200, {"ok": True, "result": {"message_id": mid, "chat": {"id": a.get("chat_id")}, "text": a.get("text", "")}
                         if method in ("sendMessage", "editMessageText") else {"message_id": mid, (k := method[4:].lower()): [f] if k == "photo" else f} if (f := {"file_id": f"s{mid}", "file_unique_id": f"u{mid}"}) and method.startswith("send") else {"message_thread_id": mid} if method == "createForumTopic" else True})

    def updates(self, token, a):
        off, end = a.get("offset", 0), time.time() + min(a.get("timeout", 0), 5)
        with lock:
            updates[token] = [u for u in updates.get(token, []) if u["update_id"] >= off]
            while not updates[token] and time.time() < end:
                lock.wait(end - time.time())
            return list(updates[token])

    def ctl(self, what, a):
        who = {"id": a.get("from", 4242), "is_bot": False, "first_name": "Owner"}
        m = {"message_id": (mid := next(ids)), "from": who, "chat": {"id": who["id"], "type": "private"}, "date": int(time.time()),
             **({"message_thread_id": a["thread"], "is_topic_message": True} if a.get("thread") else {})}
        if what == "message":
            push(a["token"], {"message": {**m, "text": a["text"]}})
        elif what == "file":  # one the owner sends in the assistant's chat: kind, name, content; more: what else the message has
            fid = f"f{mid}"
            files[fid] = a["content"].encode()
            f = {"file_id": fid, "file_unique_id": f"u{mid}", "file_name": a["name"], "file_size": len(files[fid]), "duration": 3}
            push(a["token"], {"message": {**m, a.get("kind", "document"): [f] if a.get("kind") == "photo" else f, **a.get("more", {})}})
        elif what == "document":
            fid = f"f{mid}"
            files[fid] = a["content"].encode()
            push(a["token"], {"message": {**m, "document": {"file_id": fid, "file_name": a.get("name", "file.txt"), "file_size": len(files[fid])}}})
        elif what == "tap":
            push(a["token"], {"callback_query": {"id": str(mid), "from": who, "message": {"message_id": a["message_id"], "chat": m["chat"], **shown.get(a["message_id"], {})}, "data": a["data"]}})
        else:
            return self.reply(404, {})
        self.reply(200, {"message_id": mid})


ThreadingHTTPServer(("", 8081), H).serve_forever()
