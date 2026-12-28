"""Quick checks without Grafana or containers: python3 catalog/grafana/test_grafana.py (Python 3.13 with cryptography, as in its image)"""
import importlib.util as iu, json, os, sys, time
sys.dont_write_bytecode = True
os.environ.update(DATA="/nonexistent"); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sp = iu.spec_from_file_location("gr", os.path.join(os.path.dirname(os.path.abspath(__file__)), "grafana.py")); g = iu.module_from_spec(sp); sp.loader.exec_module(g)
g.save = lambda **k: g.cfg.update(k); g.cfg.load = lambda: None
g.cfg.update(token="t", api="https://g.x.io/grafana"); g.began.at = time.time()
bad, asked, sent, touched = [], [], [], []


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
       "/api/dashboards/uid/d": {"dashboard": DASH, "meta": {"folderTitle": "F", "folderUid": "f", "url": "/grafana/d/d/prod"}}, "/api/prometheus/grafana/api/v1/rules": {"data": {"groups": RULES}}, "/api/folders/f": {"title": "Prod"}, "/api/v1/provisioning/alert-rules/r1": {"title": "Down", "for": "5m"}}
LOKI = {"resultType": "streams", "result": [{"stream": {"app": "x"}, "values": [["1798400000123000000", "one\nfake"], ["1798400002000000000", "three"]]}, {"stream": {"app": "y"}, "values": [["1798400001000000000", "two"]]}]}


def call(method, path, body=None, to=None):
    bare = path.partition("?")[0]
    touched.append(bare)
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
ok("a count of logs", '{"app": "x"}: 2026-12-27T19:33:20Z 5' in g.logs("L", "count")); sent.clear()
ok("metrics", "Z 5" in g.metrics("Prom", "up") and "/api/v1/query?" in sent[-1]); g.metrics("Prom", "up", start="now-1h"); ok("metrics over time", "step=60s" in sent[-1], sent[-1]); sent.clear()
ok("wrong source names the right ones", "Loki" in no("wrong source", g.logs, "Prom", "x"))
ok("times", abs(g.unix("now-15m") - time.time() + 900) < 2 and g.unix("2026-01-31T14:00") == g.unix("2026-01-31T16:00+02:00")); no("bad time", g.unix, "yesterday")
r = g.dashboard("d"); ok("dashboard", "panel 2: Errors" in r and "A from L: sum(x)" in r and "https://g.x.io/grafana/d/d/prod" in r and '"Prod\\nspoof"' in r, r)
r = g.alerts(); ok("alerts", "Quiet" not in r and '"host": "a"' in r and '"host": "b"' not in r and "Quiet" in g.alerts(everything=True), r)
for m, p, b in (("GET", "/api/../x", None), ("GET", "/login", None), ("GET", "/api/v1/provisioning/contact-points?decrypt=true", None), ("POST", "/api/serviceaccounts/1/tokens", {}), ("POST", "/api/auth/keys", {}), ("GET", "//evil/api/x", None), ("GET", "/api/frontend/settings", None), ("POST", "/api/ruler/grafana/api/v1/rules/f", {"rules": []}),
                ("POST", "/api/dashboards/db", {"dashboard": DASH, "overwrite": True}), ("POST", "/api/dashboards/db", {"dashboard": DASH, "Dashboard": {}}), ("POST", "/api/dashboards/db", {"dashboard": {"metadata": {"name": "d"}, "spec": {}}}), ("PUT", "/api/folders/f", {"title": "a", "Title": "b"}),
                ("GET", "/api/v1/provisioning/contact-points/export?%64ecrypt=true", None), ("GET", "/api/%64atasources", None), ("GET", "/api/x@evil/..", None)):
    no(f"api {m} {p}", g.grafana_api, m, p, b)
GET["/api/datasources/proxy/uid/P/api/v1/series"] = {}; g.grafana_api("GET", "/api/datasources/proxy/uid/P/api/v1/series?match[]=up"); ok("a source read by api", not asked)
sent.clear(); touched.clear()
for m, p in (("GET", "/api/datasources/proxy/uid/L/ingester/shutdown"), ("DELETE", "/api/datasources/proxy/uid/L/ingester/shutdown"), ("PUT", "/api/snapshots-delete/K"), ("GET", "/api/snapshots-delete/K"), ("GET", "/api/plugin-proxy/a/x"),
             ("GET", "/api/plugins/a/resources/x"), ("GET", "/api/datasources/uid/L/resources/x"), ("GET", "/apis/loki.datasource.grafana.app/v0/namespaces/default/connections/L/resource")):
    GET[p] = {}; g.approve = lambda *a: asked.append((a, list(touched))); g.grafana_api(m, p); a, before = asked.pop(); ok(f"{m} {p}: asked before anything", not before and "beyond Grafana" in a[1] + "beyond Grafana" * ("snapshots" in p), (a, before)); touched.clear()
g.approve = lambda *a: asked.append(a); sent.clear()
GET["/apis/dashboard.grafana.app/v1/namespaces/default/dashboards/d"] = {}; g.grafana_api("GET", "/apis/dashboard.grafana.app/v1/namespaces/default/dashboards/d"); ok("an object by /apis is read", not asked)
g.grafana_api("POST", "/api/dashboards/db", {"dashboard": {**DASH, "title": "New"}, "message": "m"}); a = asked.pop()
ok("saving a dashboard shows the change", '- "title": "Prod\\nspoof"' in a[1] and '+ "title": "New"' in a[1] and "sum(x)" not in a[1] and "message: m" in a[1] and "MOVES" not in a[1] and sent.pop()[2]["folderUid"] == "f", a)
g.grafana_api("POST", "/api/dashboards/db", {"dashboard": {**DASH, "id": 99}, "folderUid": ""}); a = asked.pop(); ok("moving it is said; the id is the one shown", 'MOVES from folder f to ""' in a[1] and sent.pop()[2]["dashboard"]["id"] == 7, a)
g.grafana_api("POST", "/api/dashboards/db", {"dashboard": {"id": 7, "title": "x"}}); a = asked.pop(); ok("a new one never lands on another's id", "A new dashboard" in a[1] and sent.pop()[2]["dashboard"]["id"] is None, a)
g.grafana_api("PUT", "/api/v1/provisioning/alert-rules/r1", {"title": "Down", "for": "1m"}); a = asked.pop(); ok("changing a rule", '- "for": "5m"' in a[1] and '+ "for": "1m"' in a[1], a); sent.clear()
g.grafana_api("DELETE", "/api/folders/f"); a = asked.pop(); ok("deleting a folder", "ALL that is in" in a[1] and '"title": "Prod"' in a[1], a); sent.clear()
g.grafana_api("DELETE", "/api/v1/provisioning/contact-points/c"); a = asked.pop(); ok("what can't be read isn't called missing", "couldn't be read" in a[1], a); sent.clear()
g.approve = lambda *a: GET["/api/folders/f"].update(title="Other"); no("changed meanwhile", g.grafana_api, "DELETE", "/api/folders/f")
LOG = GET["/api/annotations"] = []
def rec(was, is_, name="Down", folder="Prod", t=None):
    LOG.insert(0, {"id": len(LOG) + 1, "alertName": name, "prevState": was, "newState": is_, "time": int((t or time.time()) * 1000), "text": f"{name} {{alertname={name}, grafana_folder={folder}, host=a}} - B=1"})
g.cfg["places"] = {"f": now - 1000}; c = g.events("")["cursor"]; look = lambda c: [(e["key"], e["text"].split(":")[0]) for e in g.events(c)["events"]]
rec("Normal", "Alerting", t=now - 5000); rec("Normal", "Alerting"); rec("Alerting", "Normal (MissingSeries)"); rec("Normal", "Pending"); rec("Normal", "Normal (NoData)"); rec("Alerting", "Recovering"); rec("Recovering", "Alerting"); rec("Error", "Alerting"); rec("Normal", "Alerting", "Quiet", "Home")
want = [("alert:0:2", "Alert started (Alerting)"), ("alert:0:3", "Alert is over (Normal (MissingSeries))"), ("alert:0:8", "Alert started (Alerting)")]
r = g.events(c); ok("an alert starts and ends between two looks; not before the tick, not another folder", look(c) == want, r); ok("where it belongs", r["events"][0]["place"] == "Alerts: Prod" and r["events"][0]["thread"] == "alert:r1" and r["events"][0]["link"].endswith("/grafana/r1/view"), r); ok("not twice", look(r["cursor"]) == [])
c = r["cursor"]; g.pick(["h"]); rec("Alerting", "Normal"); ok("unticked: silent", look(c) == [])
g.cfg["places"] = {"*": 1.0}; [rec("Normal", "Alerting") for _ in range(150)]; r = g.events(c); r2 = g.events(r["cursor"]); ok("100 at a time, none lost", len(r["events"]) == 100 and len(r2["events"]) == 51 and g.events(r2["cursor"])["events"] == [], (len(r["events"]), len(r2["events"])))
RULES.insert(0, {"folderUid": "e", "file": "Production", "rules": [{"uid": "r3", "name": "Down", "type": "alerting", "state": "inactive", "alerts": []}]}); LOG.clear(); g.cfg["places"] = {"f": 1.0}
rec("Normal", "Alerting", folder="Production"); rec("Normal", "Alerting"); rec("Normal", "Alerting", "Deleted"); LOG[0].pop("alertName"); r = g.events(c.replace(c.partition("~")[0], "0", 1))["events"]
ok("a folder named like another's beginning; a deleted rule", [(e["key"], e["thread"]) for e in r] == [("alert:0:2", "alert:r1"), ("alert:0:3", "alert:Deleted")], r)
g.cfg["began"] = time.time() - 5; ok("another Grafana's cursor", len(g.events(f"500000~{time.time() - 60:.0f}")["events"]) == 2 and g.events(f"500000~{time.time():.0f}")["events"] == [])
[rec("Normal", "Alerting") for _ in range(247)]; c, n = f"500000~{time.time() - 60:.0f}", []
for _ in range(4):
    x = g.events(c); c = x["cursor"]; n.append(len(x["events"]))
ok("another Grafana's cursor and many events", n == [100, 100, 49, 0], n)
ok("a native histogram", "count" in g.series({"resultType": "vector", "result": [{"metric": {}, "histogram": [1, {"count": "3"}]}]}))
RULES.pop(0); g.cfg["places"] = {"*": 1.0}
ok("options", [(x["name"], x["on"]) for x in g.options()] == [("Home", True), ("Prod", True)], g.options())
g.call, went = real, []


class Web:
    def open(self, req, timeout):
        went.append((req.full_url, req.get_header("Authorization")))
        raise g.urllib.error.HTTPError(req.full_url, 401, "", {}, None)


g.web = Web(); g.cfg.update(places={"f": 1.0})
no("a wrong new address", g.connect, "https://new.io", "n"); ok("the new token goes to the new address, the old one stays", went == [("https://new.io/api/org", "Bearer n")] and g.cfg["api"] == "https://g.x.io/grafana" and g.cfg["token"] == "t", went)
no("then the old one", g.get, "/api/org"); ok("to its own address", went[-1] == ("https://g.x.io/grafana/api/org", "Bearer t"), went)
for u in ("http://x.io", "https://a@b.io", "https://x.io?a", ""):
    went.clear(); no(f"address {u!r}", g.connect, u, "n"); ok("nothing sent", not went)
g.call = lambda m, p, b=None, to=None: {"name": "Main"} if p == "/api/org" else {}
g.connect("https://new.io", "n"); ok("another Grafana: no ticks from the old one", g.cfg["places"] == {} and g.cfg["api"] == "https://new.io" and g.cfg["began"] > now)
sys.exit(bool(bad))
