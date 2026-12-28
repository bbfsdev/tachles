"""A stand-in for GitHub's API: one repository, a/b, with PR 5 (by bob) and PR 6 (by olga); the scenarios' side: POST /ctl/..."""
import io
import json
import re
import time
import urllib.parse
import zipfile
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ME, BOB = {"login": "olga"}, {"login": "bob"}
now = lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
prs = {n: {"number": n, "title": t, "user": u, "state": "open", "html_url": f"https://github.com/a/b/pull/{n}", "body": "why", "labels": [], "assignees": [], "created_at": now(), "updated_at": now(), "pull_request": {"url": "x"}}
       for n, t, u in ((5, "Fix login", BOB), (6, "My change", ME), (7, "Asked later", BOB), (8, "Quiet one", BOB))}
comments, notes, writes, calls, state = [], [], [], Counter(), {"busy": 0, "dead": False}
REPO = {"full_name": "a/b", "html_url": "https://github.com/a/b"}
DIFF = "diff --git a/x.py b/x.py\n+one\ndiff --git a/y.py b/y.py\n+two\n"


def run_log(new):  # as GitHub packs one: each job whole, then by its steps
    with zipfile.ZipFile(b := io.BytesIO(), "w") as z:
        z.writestr("0_lint.txt", "\ufeff2026-01-02T03:04:05.1234567Z all fine\n")
        z.writestr("1_test _ linux.txt", "2026-01-02T03:04:05.1234567Z start " + "again" * new + "\n" + "2026-01-02T03:04:05.1234567Z more\n" * 20000 + "2026-01-02T03:04:06.1234567Z \x1b[31m##[error]boom\x1b[0m\n")
        z.writestr("test _ linux/1_Set up job.txt", "x")
    return b.getvalue()


def answer(path, q, accept):
    if path == "/repos/a/b/actions/runs/7/jobs":
        return {"total_count": 2, "jobs": [{"id": 70, "name": "lint", "status": "completed", "conclusion": "success"}, {"id": 71, "name": "test / linux", "status": "completed", "conclusion": "failure"}]}
    if path == "/repos/a/b/actions/jobs/71":
        return {"name": "test / linux", "run_attempt": 1}
    if path == "/user":
        return ME
    if path == "/notifications":
        n = sorted((x for x in notes if x["updated_at"] >= q["since"]), key=lambda x: x["updated_at"], reverse=True)
        p = int(q["page"]) - 1
        size = min(50, int(q["per_page"]))
        return n[p * size:p * size + size]
    if path == "/search/issues":
        return {"total_count": 1, "items": [prs[5]]}
    path = path.replace("/repositories/9/", "/repos/a/b/")
    if path == "/repos/a/b/contents/x.yml":
        return {"path": "x.yml"} if q.get("ref") == "dev" else None
    if path == "/repos/a/b/issues/99":
        return None
    if m := re.fullmatch(r"/repos/a/b/(issues|pulls)/(\d+)(/\w+)?", path):
        n, what = int(m[2]), m[3]
        if what == "/comments":
            return [c for c in comments if c["n"] == n and c["created_at"] >= q.get("since", "")] if m[1] == "issues" else []
        if what == "/reviews":
            return []
        if m[1] == "pulls" and "diff" in accept:
            return DIFF.encode()
        return prs[n] if m[1] == "issues" else {**prs[n], "merged": False, "head": {"sha": "f" * 40, "label": "a:fix"}, "base": {"label": "a:main"}, "additions": 2, "deletions": 0, "changed_files": 2, "requested_reviewers": [ME] if n == 7 else [], "requested_teams": []}
    if path == "/repos/a/b/pulls/comments/77":
        return {"user": BOB, "path": "x.py", "body": "inline words", "pull_request_url": "https://api.github.com/repos/a/b/pulls/5"}
    if path.endswith("/check-runs"):
        return {"check_runs": [{"name": "tests", "conclusion": "failure", "status": "completed", "html_url": "u", "output": {"title": "2 failed"}}]}
    if path == "/repos/a/b/compare/main...fix":
        return {"ahead_by": 7}
    if path == "/repos/a/b/labels/bug":
        return {"name": "bug", "description": "Something broken"}
    if path == "/repos/a/b/contents/README.md":
        return b"the readme"
    return None


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, data, **headers):
        self.send_response(code)
        for k, v in {"Content_Type": "application/vnd.github.raw" if isinstance(data, bytes) else "application/json", **headers}.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(data if isinstance(data, bytes) else json.dumps(data).encode())

    def go(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        body, (path, _, q) = json.loads(raw) if raw else None, self.path.partition("?")
        if path.startswith("/ctl/"):
            what = path[5:]
            if what == "comment":
                comments.append({"id": len(comments) + 1, "n": body["n"], "user": {"login": body.get("user", "bob")}, "body": body["text"], "created_at": now()})
            if what == "many":  # old ones, on something that is no longer there
                notes.extend({"id": f"x{k}", "reason": "review_requested", "updated_at": now(), "repository": REPO, "subject": {"type": "Issue", "title": f"gone {k}", "url": f"https://api.github.com/repos/a/b/issues/{98 + k % 2}"}} for k in range(body["n"]))
            if what in ("comment", "notify"):
                notes[:] = [x for x in notes if x["id"] != str(body["n"])] + [{"id": str(body["n"]), "reason": body["reason"], "updated_at": now(), "repository": REPO,
                    "subject": {"type": "PullRequest", "title": prs[body["n"]]["title"], "url": f"https://api.github.com/repos/a/b/pulls/{body['n']}"}}]
            if what == "merge":
                prs[body["n"]].update(state="closed", closed_at=now(), pull_request={"merged_at": now()})
            if what == "busy":
                state["busy"] = time.time() + body["seconds"]
            if what == "revoke":
                state["dead"] = True
            return self.reply(200, {"writes": writes, "calls": sum(calls.values())}.get(what))
        if path == "/kept/log":  # another host: the token isn't for it
            return self.reply(400 if self.headers["Authorization"] or "sig=1" not in q else 200, run_log("new" in q))
        calls[path] += 1
        token = self.headers["Authorization"].removeprefix("Bearer ")
        if (left := state["busy"] - time.time()) > 0:
            return self.reply(403, {"message": "You have exceeded a secondary rate limit"}, Retry_After=str(int(left) + 1))
        if state["dead"] or not token.endswith("COOKIE-VALUE"):
            return self.reply(401, {"message": "Bad credentials"})
        scopes = {"X_OAuth_Scopes": "repo" if "few" in token else "repo, read:org, workflow"}
        if path == "/graphql" and "mutation" not in body["query"]:
            t = {"id": "T1", "isResolved": False, "isOutdated": False, "path": "x.py", "line": 3, "comments": {"nodes": [{"databaseId": 77, "author": BOB, "createdAt": now(), "body": "inline words"}]}}
            return self.reply(200, {"data": {"repository": {"pullRequest": {"reviewThreads": {"totalCount": 1, "nodes": [t]}}}, "node": {**t, "pullRequest": {"number": 5, "title": "Fix login", "repository": {"nameWithOwner": "a/b"}}}}}, **scopes)
        if self.command != "GET":
            writes.append({"method": self.command, "path": path, "body": body})
            return self.reply(200, {"html_url": "https://github.com/a/b/pull/5#new", "data": {}}, **scopes)
        if path == "/repos/a/b/issues/98":
            return self.reply(301, {}, Location="http://fakegithub:8000/repositories/9/issues/5")
        if path in ("/repos/a/b/actions/runs/7/logs", "/repos/a/b/actions/runs/7/attempts/1/logs"):
            return self.reply(302, {}, Location="http://fakegithub:8000/kept/log?sig=1" + "&new" * ("attempts" not in path))
        if path.endswith("/logs"):
            return self.reply(302, {}, Location="https://elsewhere.example/log")
        out = answer(path, dict(urllib.parse.parse_qsl(q)), self.headers["Accept"])
        self.reply(404 if out is None else 200, {"message": "Not Found"} if out is None else out, **scopes)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = go


ThreadingHTTPServer(("", 8000), H).serve_forever()
