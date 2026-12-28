"""A made-up source: GET /events?after= as catalog/README.md says; POST /ctl/mail {who, text, ...} adds one (a scenario's side).
Its one tool, attach, sends a file after the owner's OK and answers with a file it made."""
import json
import os
import time
import http.client
import base64
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

mails = []
KEEPER = "http://tachles_keeper:8082"
TOOL = {"name": "attach", "description": "Send a file", "inputSchema": {"type": "object", "properties": {"file": {"type": "integer"}, "big": {"type": "string"}}}}


def keeper(path, call, body=None):
    with urllib.request.urlopen(urllib.request.Request(KEEPER + path, body, {"Authorization": f"Bearer {os.environ['ADMIN_TOKEN']}", "X-Call": call}), timeout=135) as r:
        return r.read()


def reach(host):
    c = http.client.HTTPSConnection("tachles_keeper", 3128, timeout=20)
    c.set_tunnel(host, 443, {"Proxy-Authorization": "Basic " + base64.b64encode(f"{os.environ['NAME']}:{os.environ['ADMIN_TOKEN']}".encode()).decode()})
    try:
        c.request("HEAD", "/")
        c.getresponse()
        return "open"
    except OSError as e:
        return "closed" if "403" in str(e) else str(e)


class H(BaseHTTPRequestHandler):
    def reply(self, code, obj):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(obj).encode())

    def do_GET(self):
        if self.path == "/ctl/key":  # what the keeper says to this service
            try:
                return self.reply(200, json.loads(keeper("/key", "")))
            except urllib.error.HTTPError as e:
                return self.reply(200, {"key": e.code})
        if self.headers.get("Authorization") != f"Bearer {os.environ['ADMIN_TOKEN']}":
            return self.reply(401, {})
        if self.path == "/features":
            return self.reply(200, {"features": [{"name": "connect", "title": "Connect", "method": "POST", "path": "/connect", "input": {"required": ["url", "key"], "properties": {
                "url": {"description": "Its address", "x-host": True}, "key": {"description": "The key", "x-secret": True}}}}]})
        after = urllib.parse.parse_qs(self.path.partition("?")[2]).get("after", [""])[0]
        self.reply(200, {"cursor": str(len(mails)), "events": mails[int(after):] if after else []})

    def mcp(self, q):
        if self.headers.get("Authorization") != f"Bearer {os.environ['ASSISTANT']}":
            return self.reply(401, {})
        if "id" not in q:
            return self.reply(202, {})
        if q["method"] == "tools/call":
            call, i = self.headers.get("X-Call"), q["params"]["arguments"].get("file")
            if big := q["params"]["arguments"].get("big"):  # make one, or measure the one it gets
                text = f"made file {keeper('/file?name=big.bin', call, bytes(60_000_000)).decode()}" if big == "make" else f"it has {len(keeper(f'/file/{i}', call))} bytes"
                return self.reply(200, {"jsonrpc": "2.0", "id": q["id"], "result": {"content": [{"type": "text", "text": text}]}})
            data = keeper(f"/file/{i}", call)
            yes = json.loads(keeper("/ask", call, json.dumps({"title": "Send this file?", "options": ["Send", "No"], "file": i}).encode()))["choice"] == 0
            text = f"sent; the receipt is file {keeper('/file?name=receipt.txt', call, b'receipt for ' + data).decode()}" if yes else "not sent"
            out = {"content": [{"type": "text", "text": text}]}
        else:
            out = {"tools": [TOOL]} if q["method"] == "tools/list" else {"protocolVersion": q.get("params", {}).get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}}, "serverInfo": {"name": "fakemail", "version": "1"}}
        self.reply(200, {"jsonrpc": "2.0", "id": q["id"], "result": out})

    def do_POST(self):
        m = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/mcp":
            return self.mcp(m)
        if self.path == "/connect":  # what it reaches through the keeper: the typed host, and another
            return self.reply(200, {"next": {"text": f"{m['url']}: {reach(m['url'].split('/')[2])}, example.org: {reach('example.org')}"}})
        mails.append({"key": f"mail{len(mails)}", "place": "Inbox", "thread": m["text"][:20], "time": time.time(), "to_me": True, **m})
        self.reply(200, {"ok": True})


ThreadingHTTPServer(("", 8000), H).serve_forever()
