"""Keeper: holds the keys; later runs both Telegram bots and the tool proxies. Step 1: health only."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        ok = self.path == "/health"
        self.send_response(200 if ok else 404)
        self.end_headers()
        self.wfile.write(b"ok\n" if ok else b"")

    def log_message(self, *args):
        pass


print("keeper up on :8080")
ThreadingHTTPServer(("", 8080), Handler).serve_forever()
