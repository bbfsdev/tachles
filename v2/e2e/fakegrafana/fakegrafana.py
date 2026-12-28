"""A stand-in for Grafana with one Loki, one Prometheus and one alert; the scenarios' side: POST /ctl/..."""
import json
import time
import urllib.parse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

writes, log, state = [], [], {"firing": None, "revoked": False}
SOURCES = [{"uid": "L", "name": "Loki", "type": "loki"}, {"uid": "P", "name": "Prom", "type": "prometheus", "isDefault": True}]
DASH = {"uid": "d1", "title": "Prod", "version": 1, "panels": [{"id": 1, "title": "Errors", "type": "graph", "datasource": {"uid": "P"}, "targets": [{"refId": "A", "expr": "rate(errors[5m])"}]}]}


def answer(path, q):
    if path.startswith("/api/datasources/proxy/uid/L/loki/api/v1/query_range"):
        return {"data": {"resultType": "streams", "result": [{"stream": {"app": "web"}, "values": [[str(time.time_ns()), "boom " + q["query"]]]}]}}
    if path.startswith("/api/datasources/proxy/uid/P/api/v1/query"):
        return {"data": {"resultType": "vector", "result": [{"metric": {"job": "web"}, "value": [time.time(), "1"]}]}}
    if path == "/api/annotations":
        return log[::-1][:int(q["limit"])]
    alert = [{"state": "Alerting", "activeAt": state["firing"], "labels": {"alertname": "Down", "host": "web1"}, "annotations": {"summary": "web is down"}, "value": "1"}] if state["firing"] else []
    return {"/api/org": {"id": 1, "name": "Main"}, "/api/datasources": SOURCES, "/api/search": [{"uid": "d1", "title": "Prod", "folderTitle": "Team"}],
            "/api/dashboards/uid/d1": {"dashboard": DASH, "meta": {"folderTitle": "Team", "folderUid": "f1", "url": "/d/d1/prod"}},
            "/api/prometheus/grafana/api/v1/rules": {"data": {"groups": [{"folderUid": "f1", "file": "Team", "rules": [
                {"uid": "r1", "name": "Down", "type": "alerting", "state": "firing" if alert else "inactive", "query": "up == 0", "annotations": {}, "alerts": alert}]}]}}}.get(path)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, data=None):
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def go(self):
        raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        body = json.loads(raw) if raw else None
        path, _, q = self.path.partition("?")
        if path == "/ctl/writes":
            return self.reply(200, writes)
        if path == "/ctl/fire":
            state["firing"] = datetime.now(timezone.utc).isoformat() if body["on"] else None
            log.append({"id": len(log) + 1, "alertName": "Down", "prevState": "Normal" if body["on"] else "Alerting", "newState": "Alerting" if body["on"] else "Normal", "time": int(time.time() * 1000), "text": "Down {alertname=Down, grafana_folder=Team, host=web1} - B=1"})
            return self.reply(200)
        if path == "/ctl/revoke":
            state["revoked"] = True
            return self.reply(200)
        token = (self.headers["Authorization"] or "").removeprefix("Bearer ")
        if state["revoked"] or not token.startswith("glsa_") or not token.endswith("COOKIE-VALUE"):
            return self.reply(401, {"message": "Invalid API key"})
        if path == "/api/access-control/user/permissions":
            return self.reply(200, {"datasources:query": [], **({} if "view" in token else {"dashboards:write": []})})
        if self.command != "GET":
            writes.append({"method": self.command, "path": path, "body": body})
            return self.reply(200, {"status": "success"})
        out = answer(path, dict(urllib.parse.parse_qsl(q)))
        self.reply(404 if out is None else 200, {"message": "Not found"} if out is None else out)

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = go


ThreadingHTTPServer(("", 8000), H).serve_forever()
