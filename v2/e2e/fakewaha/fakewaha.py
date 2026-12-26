"""A stand-in for WAHA (WhatsApp Web's HTTP API), for end-to-end runs: the calls wa-gateway makes, and its webhooks
signed as WAHA signs them. A scenario plays the phone through /ctl/link (the owner typed the code) and /ctl/message
(someone wrote)."""
import hashlib
import hmac
import itertools
import json
import os
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY, HOOK, HMAC = os.environ["WAHA_API_KEY"], os.environ["WHATSAPP_HOOK_URL"], os.environ["WHATSAPP_HOOK_HMAC_KEY"].encode()
S = {"status": None, "phone": "", "names": {}}  # the one session ("default"); None: none yet
ids, lock = itertools.count(1), threading.Lock()


def hook(event, payload):
    body = json.dumps({"event": event, "session": "default", "payload": payload}).encode()
    sig = hmac.new(HMAC, body, hashlib.sha512).hexdigest()
    for _ in range(10):  # the gateway may still be starting
        try:
            urllib.request.urlopen(urllib.request.Request(HOOK, body, {"Content-Type": "application/json", "X-Webhook-Hmac": sig}), timeout=10)
            return True
        except OSError:
            time.sleep(1)
    return False


def session():
    return {"name": "default", "status": S["status"], **({"me": {"id": S["phone"] + "@c.us"}} if S["status"] == "WORKING" else {})}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, obj=None):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def body(self):
        return json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")

    def allowed(self):
        if self.path.startswith("/ctl/"):
            return True
        if not hmac.compare_digest(self.headers.get("X-Api-Key", ""), KEY):
            self.reply(401, {"error": "bad key"})
            return False
        return True

    def do_GET(self):
        if not self.allowed():
            return
        path, _, query = self.path.partition("?")
        if path == "/api/sessions/default":
            return self.reply(200, session()) if S["status"] else self.reply(404, {"error": "no session"})
        if path == "/api/contacts":
            cid = dict(p.split("=", 1) for p in query.split("&") if "=" in p).get("contactId", "").replace("%40", "@")
            return self.reply(200, {"id": cid, "name": S["names"].get(cid)})
        if path.startswith("/api/default/groups/"):
            gid = path.rsplit("/", 1)[1].replace("%40", "@")
            return self.reply(200, {"id": gid, "subject": S["names"].get(gid)})
        if path == "/ctl/state":
            return self.reply(200, session())
        self.reply(404, {"error": "not faked"})

    def do_POST(self):
        if not self.allowed():
            return
        a = self.body()
        with lock:
            if self.path == "/api/sessions":
                if S["status"]:
                    return self.reply(422, {"error": "exists"})
                S["status"] = "SCAN_QR_CODE"
                return self.reply(201, session())
            if self.path in ("/api/sessions/default/start", "/api/sessions/default/restart"):
                if not S["status"]:
                    return self.reply(404, {"error": "no session"})
                S["status"] = "WORKING" if S["phone"] and S.get("linked") else "SCAN_QR_CODE"
                return self.reply(201, session())
            if self.path == "/api/sessions/default/stop":
                S["status"] = "STOPPED" if S["status"] else None
                return self.reply(201, session())
            if self.path == "/api/default/auth/request-code":
                S["phone"] = "".join(c for c in str(a.get("phoneNumber", "")) if c.isdigit())
                return self.reply(201, {"code": "E2ECODE1"})
            if self.path == "/ctl/link":  # the owner typed the code on the phone
                if S["status"] != "SCAN_QR_CODE" or not S["phone"]:
                    return self.reply(409, {"error": f"not waiting for a code ({S['status']})"})
                S.update(status="WORKING", linked=True)
            if self.path == "/ctl/unlink":  # removed in the WhatsApp app: as the real one, FAILED; a restart then waits for a code
                S.update(status="FAILED", linked=False)
        if self.path == "/ctl/link":
            return self.reply(200, {"ok": hook("session.status", {"status": "WORKING"})})
        if self.path == "/ctl/unlink":
            return self.reply(200, {"ok": hook("session.status", {"status": "FAILED"})})
        if self.path == "/ctl/message":  # someone wrote in a chat: {chat, body, name}
            chat, n = a["chat"], next(ids)
            S["names"][chat] = a.get("name")
            m = {"id": f"false_{chat}_E2E{n:08d}", "from": chat, "to": S["phone"] + "@c.us", "fromMe": False, "timestamp": int(time.time()),
                 "body": a["body"], "hasMedia": False, "_data": {"notifyName": a.get("name"), "type": "chat"},
                 **({"participant": "999@c.us"} if chat.endswith("@g.us") else {})}
            return self.reply(200, {"ok": hook("message.any", m), "id": m["id"]})
        self.reply(404, {"error": "not faked"})


ThreadingHTTPServer(("", 3000), H).serve_forever()
