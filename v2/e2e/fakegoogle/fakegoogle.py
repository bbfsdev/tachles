"""A stand-in for Google's sign-in, Gmail and Calendar, for olga@example.com; the scenarios' side: POST /ctl/..."""
import base64
import email
import email.policy
import json
import re
import time
import urllib.parse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ME = "olga@example.com"
SCOPES = "https://www.googleapis.com/auth/gmail.modify https://www.googleapis.com/auth/gmail.settings.basic https://www.googleapis.com/auth/calendar"
LABELS = {"INBOX": "INBOX", "UNREAD": "UNREAD", "TRASH": "TRASH", "SENT": "SENT", "CATEGORY_PROMOTIONS": "CATEGORY_PROMOTIONS", "Label_1": "Work"}
mails, events, writes, state = [], {}, [], {"access": 0, "refresh": "r1", "busy": 0, "old": 0, "challenge": None}
b64 = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")
now = lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def add_mail(text, who="Bob <bob@example.com>", to=ME, subject="Hi", labels=("INBOX",), thread=None, html=None, attach=None):
    id_ = f"m{len(mails) + 1}"
    hs = [{"name": k, "value": v} for k, v in (("From", who), ("To", to), ("Subject", subject), ("Date", "today"), ("Message-ID", f"<{id_}@x>"))]
    body = {"mimeType": "text/html" if html else "text/plain", "filename": "", "body": {"data": b64((html or text).encode())}}
    raw = f"From: {who}\r\nTo: {to}\r\nSubject: {subject}\r\nDate: today\r\nMIME-Version: 1.0\r\nContent-Type: multipart/mixed; boundary=B\r\n\r\n--B\r\nContent-Type: text/plain\r\n\r\n{text}\r\n"
    if attach:
        raw += f"--B\r\nContent-Type: text/csv\r\nContent-Disposition: attachment; filename={attach}\r\n\r\n1,2\r\n"
    mails.append({"id": id_, "threadId": thread or id_, "labelIds": list(labels), "internalDate": str(int(time.time() * 1000)), "history": len(mails) + 101, "raw": b64((raw + "--B--\r\n").encode()),
                  "payload": {"mimeType": "multipart/mixed", "headers": hs, "parts": [body] + [{"mimeType": "text/csv", "filename": attach, "body": {"attachmentId": "a"}}] * bool(attach)}})
    return mails[-1]


def put_event(id_, **e):
    old = events.get(id_, {"id": id_, "kind": "calendar#event", "status": "confirmed", "htmlLink": f"https://calendar.google.com/{id_}", "organizer": {"email": "bob@example.com"}})
    events[id_] = {**old, **e, "updated": now(), "etag": f'"{time.time()}"'}
    return events[id_]


def gmail(method, path, q, body):
    if path == "/profile":
        return {"emailAddress": ME, "historyId": str(100 + len(mails))}
    if path == "/labels":
        return {"labels": [{"id": i, "name": n} for i, n in LABELS.items()]}
    if path == "/history":
        if int(q["startHistoryId"]) < state["old"]:
            return None
        size, page = 3, int(q.get("pageToken", 0))
        h = [m for m in mails if m["history"] > int(q["startHistoryId"])]
        return {"historyId": str(100 + len(mails)), "history": [{"id": str(m["history"]), "messagesAdded": [{"message": {"id": m["id"], "threadId": m["threadId"]}}]} for m in h[page:page + size]], **({"nextPageToken": str(page + size)} if len(h) > page + size else {})}
    if path == "/messages" and method == "GET":
        after = re.search(r"after:(\d+)", q.get("q", ""))
        return {"messages": [{"id": m["id"], "threadId": m["threadId"]} for m in reversed(mails) if not after or int(m["internalDate"]) >= int(after[1]) * 1000]}
    if path in ("/messages/send", "/drafts", "/messages/batchModify"):
        return {"id": "sent1"}
    if m := re.fullmatch(r"/(messages|threads)/(\w+)", path):
        got = [x for x in mails if x["id" if m[1] == "messages" else "threadId"] == m[2]]
        return None if not got else {"messages": got} if m[1] == "threads" else got[0]
    if path == "/settings/vacation":
        return {"enableAutoReply": False}
    return None


def calendar(method, path, q, body):
    if path == "/users/me/calendarList":
        return {"items": [{"id": ME, "summary": "Olga"}, {"id": "team@group", "summary": "Team"}]}
    if path == "/freeBusy":
        return {"calendars": {p["id"]: {"busy": [{"start": "10:00", "end": "11:00"}]} for p in body["items"]}}
    if m := re.fullmatch(r"/calendars/([^/]+)(/events)?(?:/(\w+))?", path):
        if not m[2]:
            return {"id": m[1], "timeZone": "Asia/Jerusalem"}
        if m[1] == "team@group":
            return {"items": []}
        if m[3]:
            return events.get(m[3], {}) if method != "DELETE" else {}
        if method == "POST":
            return {"id": "new", "htmlLink": "https://calendar.google.com/new"}
        return {"items": [e for e in events.values() if ("updatedMin" not in q or e["updated"] >= q["updatedMin"]) and (q.get("showDeleted") or e["status"] != "cancelled")]}
    return None


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, data=None, **headers):
        self.send_response(code)
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def go(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        path, _, q = self.path.partition("?")
        path, q = urllib.parse.unquote(path), dict(urllib.parse.parse_qsl(q))
        if path == "/token":
            f = dict(urllib.parse.parse_qsl(raw))
            if not f["client_secret"].endswith("COOKIE-VALUE") or f["grant_type"] == "authorization_code" and (f["code"] != "good" or not f.get("code_verifier")) or f["grant_type"] == "refresh_token" and f["refresh_token"] != state["refresh"]:
                return self.reply(400, {"error": "invalid_grant", "error_description": "Bad Request"})
            state["access"] += 1
            return self.reply(200, {"access_token": f"at{state['access']}", "expires_in": 3599, "scope": SCOPES, **({"refresh_token": state["refresh"]} if "code" in f else {})})
        body = json.loads(raw) if raw else None
        if path.startswith("/ctl/"):
            what = path[5:]
            r = add_mail(**body) if what == "mail" else put_event(**{**body, "id_": body["id_"]}) if what == "event" else {"writes": writes}.get(what)
            if what == "state":
                state.update(body)
            return self.reply(200, r)
        if self.headers["Authorization"] != f"Bearer at{state['access']}":
            return self.reply(401, {"error": {"code": 401, "message": "Invalid Credentials"}})
        if state["busy"] > time.time():
            return self.reply(429, {"error": {"code": 429, "message": "Too many", "errors": [{"reason": "rateLimitExceeded"}]}}, Retry_After="3")
        side = gmail if path.startswith("/gmail/v1/users/me/") else calendar
        inner = path.removeprefix("/gmail/v1/users/me").removeprefix("/calendar/v3")
        if self.command != "GET" and inner != "/freeBusy":
            w = {"method": self.command, "path": inner, "q": q, "body": body, "etag": self.headers.get("If-Match")}
            if "raw" in ((body or {}).get("message") or body or {}):
                m = email.message_from_bytes(base64.urlsafe_b64decode(((body.get("message") or body)["raw"]) + "=="), policy=email.policy.default)
                w["mail"] = {**{k: str(v) for k, v in m.items()}, "text": m.get_body(("plain",)).get_content(), "files": [a.get_filename() for a in m.iter_attachments()]}
            writes.append(w)
        out = side(self.command, inner, q, body)
        self.reply(404 if out is None else 200, {"error": {"code": 404, "message": "Not Found"}} if out is None else out)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = go


ThreadingHTTPServer(("", 8000), H).serve_forever()
