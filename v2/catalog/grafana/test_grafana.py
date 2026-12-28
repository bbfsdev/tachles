"""Quick checks without Grafana or containers: python3 catalog/grafana/test_grafana.py (Python 3.13, as in its image)"""
import importlib.util as iu, json, os, sys, time
sys.dont_write_bytecode = True
os.environ.update(DATA="/nonexistent", GRAFANA_URL="https://g.x.io/grafana/")
sp = iu.spec_from_file_location("gr", os.path.join(os.path.dirname(os.path.abspath(__file__)), "grafana.py")); g = iu.module_from_spec(sp); sp.loader.exec_module(g)
g.save = lambda **k: g.cfg.update(k)
g.cfg.update(token="t"); g.began.at = time.time()
bad, asked, sent = [], [], []


def ok(name, good, shown=""):
    print("ok " if good else "BAD", name, "" if good else shown)
    bad.extend([name] * (not good))


def no(name, f, *a, **k):
    n = len(sent)
    try:
        f(*a, **k)
        ok(name, False, "not refused")
    except g.Refused as e:
        ok(name, len(sent) == n and not asked, (e, asked))
        return str(e)


DASH = {"uid": "d", "id": 7, "title": "Prod\nspoof", "version": 3, "templating": {"list": [{"name": "app", "query": "q", "current": {"value": "x"}}]},
        "panels": [{"id": 1, "type": "row", "title": "R", "panels": [{"id": 2, "title": "Errors", "type": "graph", "datasource": {"uid": "L"}, "targets": [{"refId": "A", "expr": "sum(x)"}]}]}]}
now = time.time()
A = lambda state="Alerting", t=now - 50, **l: {"state": state, "activeAt": g.stamp(t), "labels": {"alertname": "Down", "__secret__": "x", **l}, "annotations": {"summary": "it is down"}, "value": "1"}
RULES = [{"folderUid": "f", "file": "Prod", "rules": [{"uid": "r1", "name": "Down", "type": "alerting", "state": "firing", "query": "up == 0", "annotations": {}, "alerts": [A(host="a"), A("Normal (NoData)", host="b"), A(t=now - 9000, host="old")]}]},
         {"folderUid": "h", "file": "Home", "rules": [{"uid": "r2", "name": "Quiet", "type": "alerting", "state": "inactive", "alerts": []}]}]
GET = {"/api/datasources": [{"uid": "L", "name": "Loki", "type": "loki"}, {"uid": "P", "name": "Prom", "type": "prometheus", "isDefault": True}, {"uid": "S", "name": "Sql", "type": "postgres"}],
       "/api/dashboards/uid/d": {"dashboard": DASH, "meta": {"folderTitle": "F", "url": "/grafana/d/d/prod"}}, "/api/prometheus/grafana/api/v1/rules": {"data": {"groups": RULES}}, "/api/folders/f": {"title": "Prod"}, "/api/v1/provisioning/alert-rules/r1": {"title": "Down", "for": "5m"}}
LOKI = {"resultType": "streams", "result": [{"stream": {"app": "x"}, "values": [["1798400000123000000", "one\nfake"], ["1798400002000000000", "three"]]}, {"stream": {"app": "y"}, "values": [["1798400001000000000", "two"]]}]}


def call(method, path, body=None, token=None):
    bare = path.partition("?")[0]
    if method != "GET":
        return sent.append((method, path, body)) or {"done": 1}
    if "/query" in bare:
        sent.append(path)
        return {"data": LOKI if "loki" in bare and "count" not in path else {"resultType": "vector", "result": [{"metric": {"app": "x"}, "value": [1798400000, "5"]}]}}
    if "/label" in bare:
        return {"data": ["a", "b"]}
    if bare not in GET:
        raise g.Gone("404")
    return json.loads(json.dumps(GET[bare]))


real, g.call, g.approve = g.call, call, lambda *a: asked.append(a)
r = g.logs("Loki", '{app="x"}', limit=3); q = sent.pop()
ok("logs", r.index("three") < r.index("two") < r.index("one") and '[1] = {"app": "x"}' in r and ".123Z [1] one" in r and "only the last 3" in r and "/proxy/uid/L/loki/api/v1/query_range?" in q and "direction=backward" in q, (r, q))
ok("a count of logs", '{"app": "x"}: 5 at' in g.logs("L", "count")); sent.clear()
ok("metrics", "5 at" in g.metrics("Prom", "up") and "/api/v1/query?" in sent[-1]); g.metrics("Prom", "up", start="now-1h"); ok("metrics over time", "step=60s" in sent[-1], sent[-1]); sent.clear()
ok("wrong source names the right ones", "Loki" in no("wrong source", g.logs, "Prom", "x"))
ok("times", abs(g.unix("now-15m") - time.time() + 900) < 2 and g.unix("2026-01-31T14:00") == g.unix("2026-01-31T16:00+02:00")); no("bad time", g.unix, "yesterday")
r = g.dashboard("d"); ok("dashboard", "panel 2: Errors" in r and "A from L: sum(x)" in r and "https://g.x.io/grafana/d/d/prod" in r and '"Prod\\nspoof"' in r, r)
r = g.alerts(); ok("alerts", "Quiet" not in r and '"host": "a"' in r and '"host": "b"' not in r and "Quiet" in g.alerts(everything=True), r)
for m, p, b in (("GET", "/api/../x", None), ("GET", "/login", None), ("GET", "/api/v1/provisioning/contact-points?decrypt=true", None), ("POST", "/api/serviceaccounts/1/tokens", {}), ("POST", "/api/auth/keys", {}), ("GET", "//evil/api/x", None),
                ("POST", "/api/dashboards/db", {"dashboard": DASH, "overwrite": True}), ("POST", "/api/dashboards/db", {"dashboard": {"id": 7, "title": "x"}}), ("GET", "/api/%64atasources", None), ("GET", "/api/x@evil/..", None)):
    no(f"api {m} {p}", g.grafana_api, m, p, b)
GET["/api/datasources/proxy/uid/P/api/v1/series"] = {}; g.grafana_api("GET", "/api/datasources/proxy/uid/P/api/v1/series?match[]=up"); ok("a source read by api", not asked)
GET["/api/datasources/proxy/uid/P/api/v1/admin/tsdb/delete_series"] = {}; g.grafana_api("GET", "/api/datasources/proxy/uid/P/api/v1/admin/tsdb/delete_series?match[]=up"); ok("GET that may do things asks", "beyond Grafana" in asked.pop()[1]); sent.clear()
g.grafana_api("POST", "/api/dashboards/db", {"dashboard": {**DASH, "title": "New"}, "message": "m"}); a = asked.pop()
ok("saving a dashboard shows the change", '- "title": "Prod\\nspoof"' in a[1] and '+ "title": "New"' in a[1] and "sum(x)" not in a[1] and "message: m" in a[1] and sent.pop()[0] == "POST", a)
g.grafana_api("PUT", "/api/v1/provisioning/alert-rules/r1", {"title": "Down", "for": "1m"}); a = asked.pop(); ok("changing a rule", '- "for": "5m"' in a[1] and '+ "for": "1m"' in a[1], a); sent.clear()
g.grafana_api("DELETE", "/api/folders/f"); a = asked.pop(); ok("deleting a folder", "ALL that is in" in a[1] and '"title": "Prod"' in a[1], a); sent.clear()
g.approve = lambda *a: GET["/api/folders/f"].update(title="Other"); no("changed meanwhile", g.grafana_api, "DELETE", "/api/folders/f")
g.cfg["places"] = {"f": now - 1000}; c = g.events("")["cursor"]; first = g.events(str(now - 1)); e = first["events"]
ok("an alert starts", len(e) == 1 and e[0]["text"].startswith("Alert (Alerting): Down\nhost: a\nsummary: it is down") and "secret" not in e[0]["text"], first); ok("a lost answer again", [x["key"] for x in g.events(str(now - 1))["events"]] == [e[0]["key"]]); ok("not twice", g.events(first["cursor"])["events"] == [])
RULES[0]["rules"][0]["alerts"] = []; over = g.events(first["cursor"]); ok("an alert ends", [x["key"] for x in over["events"]] == [e[0]["key"] + ":over"] and g.events(over["cursor"])["events"] == [], over)
RULES[1]["rules"][0]["alerts"] = [A(host="c")]; ok("a folder not ticked", g.events(over["cursor"])["events"] == []); g.pick("*"); ok("ticked now: not what fired before", g.events(over["cursor"])["events"] == []); g.cfg["places"] = {"*": 1.0}; ok("all folders", len(g.events(over["cursor"])["events"]) == 1)
ok("options", [(x["name"], x["on"]) for x in g.options()] == [("Home", True), ("Prod", True)], g.options())
sys.exit(bool(bad))
