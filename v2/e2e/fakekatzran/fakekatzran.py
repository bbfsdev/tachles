"""katzran's API without its models: every recording says the same."""
import json, os
from http.server import BaseHTTPRequestHandler, HTTPServer


class H(BaseHTTPRequestHandler):
    def go(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        ok = self.headers.get("Authorization") == f"Bearer {os.environ['TOKEN']}"
        self.send_response(200 if ok else 401)
        self.end_headers()
        self.wfile.write(json.dumps({"id": "1", "status": "done", "segments": [{"start": 0, "end": 1, "lang": "en", "text": "hello"}]} if ok else {}).encode())
    do_GET = do_POST = do_DELETE = go


HTTPServer(("", 9000), H).serve_forever()
