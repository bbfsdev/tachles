"""A made-up source: GET /events?after= as catalog/README.md says; POST /ctl/mail {who, text, ...} adds one (a scenario's side)."""
import json
import os
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

mails = []


class H(BaseHTTPRequestHandler):
    def reply(self, code, obj):
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(obj).encode())

    def do_GET(self):
        if self.headers.get("Authorization") != f"Bearer {os.environ['ADMIN_TOKEN']}":
            return self.reply(401, {})
        after = urllib.parse.parse_qs(self.path.partition("?")[2]).get("after", [""])[0]
        self.reply(200, {"cursor": str(len(mails)), "events": mails[int(after):] if after else []})

    def do_POST(self):
        m = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        mails.append({"key": f"mail{len(mails)}", "place": "Inbox", "thread": m["text"][:20], "time": time.time(), "to_me": True, **m})
        self.reply(200, {"ok": True})


ThreadingHTTPServer(("", 8000), H).serve_forever()
