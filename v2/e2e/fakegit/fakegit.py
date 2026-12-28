"""A stand-in for the Git host: git's own HTTP server behind a token, with one repository, team/app. A public one, team/open, reads without it."""
import base64
import os
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = "Basic " + base64.b64encode(b"x-access-token:github_pat_E2E_SECRET_COOKIE_VALUE_0000").decode()
sh = lambda c: subprocess.run(c, shell=True, check=True)
sh("""git config --global user.name bob; git config --global user.email bob@example.com; git config --global init.defaultBranch main
mkdir -p /w /srv/team && cd /w && git init -q && echo one > a.txt && git add . && git commit -qm first
git clone -q --bare . /srv/team/app.git && git clone -q --bare . /srv/team/open.git
git checkout -qb pr && echo pr > pr.txt && git add . && git commit -qm "a pull request" && git push -q /srv/team/app.git pr:refs/pull/5/head
for r in app open; do git -C /srv/team/$r.git config http.receivepack true; done""")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def go(self):
        path, _, q = self.path.partition("?")
        if self.headers.get("Authorization") != TOKEN and (self.headers.get("Authorization") or "/open.git/" not in path or "receive-pack" in self.path):
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="git"')
            self.end_headers()
            return
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        env = {**os.environ, "GIT_PROJECT_ROOT": "/srv", "GIT_HTTP_EXPORT_ALL": "1", "PATH_INFO": path, "QUERY_STRING": q, "REQUEST_METHOD": self.command, "CONTENT_TYPE": self.headers.get("Content-Type") or "",
               "CONTENT_LENGTH": str(len(body)), "HTTP_CONTENT_ENCODING": self.headers.get("Content-Encoding") or "", "GIT_PROTOCOL": self.headers.get("Git-Protocol") or "", "REMOTE_USER": "olga"}
        head, _, data = subprocess.run(["git", "http-backend"], input=body, capture_output=True, env=env).stdout.partition(b"\r\n\r\n")
        heads = dict(x.split(": ", 1) for x in head.decode().split("\r\n") if x)
        self.send_response(int(heads.pop("Status", "200").split()[0]))
        for k, v in heads.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = go


ThreadingHTTPServer(("", 8000), H).serve_forever()
