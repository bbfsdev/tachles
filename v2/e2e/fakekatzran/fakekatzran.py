"""katzran's API without its models: every recording says the same."""
import json, os, urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer


class H(BaseHTTPRequestHandler):
    def go(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path == "/mcp":
            return self.mcp(json.loads(body))
        ok = self.headers.get("Authorization") == f"Bearer {os.environ['TOKEN']}"
        self.send_response(200 if ok else 401)
        self.end_headers()
        self.wfile.write(json.dumps({"id": "1", "status": "done", "segments": [{"start": 0, "end": 1, "lang": "en", "text": "hello"}]} if ok else {}).encode())

    def mcp(self, q):
        """The tool: it takes the file from the keeper as the real one does."""
        out = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "katzran", "version": "1"}}
        if q["method"] == "tools/list":
            out = {"tools": [{"name": "to_text", "description": "A recording as text", "inputSchema": {"type": "object", "properties": {"file": {"type": "integer"}}}}]}
        if q["method"] == "tools/call":
            r = urllib.request.Request(f"http://tachles_keeper:8082/file/{q['params']['arguments']['file']}", headers={"Authorization": f"Bearer {os.environ['ADMIN_TOKEN']}", "X-Call": self.headers["X-Call"]})
            out = {"content": [{"type": "text", "text": "hello" if urllib.request.urlopen(r).read() == b"sound" else "not the file"}]}
        self.send_response((200 if "id" in q else 202) if self.headers.get("Authorization") == f"Bearer {os.environ['ASSISTANT']}" else 401)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"jsonrpc": "2.0", "id": q.get("id"), "result": out}).encode())

    do_GET = do_POST = do_DELETE = go


HTTPServer(("", 9000), H).serve_forever()
