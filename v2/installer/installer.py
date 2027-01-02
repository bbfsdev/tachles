"""Installer: no AI, the only part with Docker. Reachable by the keeper only; takes catalog names, never commands."""
import hashlib
import json
import os
import pathlib
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CATALOG = "/v2/catalog"  # one folder per entry: entry.json + compose.yaml
P = os.environ.get("PROJECT", "tachles-v2")  # the install's name: its catalog projects, networks and volumes start with it
OVERRIDES = os.environ.get("OVERRIDES", "")  # end-to-end runs only: <dir>/<entry>.yaml is added to that entry's compose file; it may hold entries of its own
SRC = "/v2/src"  # sources the fetcher downloaded: the volume <P>_src, read-only here
FETCHER = "alpine/git@sha256:9715cfe170c5ace9f686bf65e325bca30296b8ad7ba20a910e4db2df17a224d5"
FETCH = 't="/src/.tmp-$3"; rm -rf "$t" && git init -q "$t" && cd "$t" && timeout 590 git fetch -q --depth 1 "$1" "$2" && git checkout -q FETCH_HEAD && rm -rf .git && rm -rf "/src/$3" && mkdir "/src/$3" && mv "$t" "/src/$3/$2"'  # one tree per entry
pending = {}  # name -> the sign-in process waiting for its code (.link: the link it gave)
busy = threading.Lock()  # one change at a time: a double tap waits instead of racing


def catalog():
    return {n: json.loads(f.read_text()) for d in filter(None, (CATALOG, OVERRIDES)) for n in sorted(os.listdir(d)) if "-" not in n and (f := pathlib.Path(f"{d}/{n}/entry.json")).is_file()}  # "-" starts a copy's label


def base(name):
    return name.partition("-")[0]


def entry(name, cat=None):
    """An entry, or a copy of one: "<entry>-<label>" (several accounts of one service), with its own title and address."""
    b, sep, label = name.partition("-")
    if not (e := (cat or catalog()).get(b)) or sep and not (e.get("copies") and re.fullmatch(r"[a-z0-9]{1,12}", label)):
        return None
    e = {**e, "title": e["title"] + (f" – {label}" if sep else "")}
    if "url" in e:
        e["url"] = e["url"].format(name=name)
    return e


def compose(name, *args):  # each copy is its own project: containers, networks and volumes (NAME in the compose file)
    o = [f"{OVERRIDES}/{base(name)}.yaml"] if OVERRIDES and os.path.isfile(f"{OVERRIDES}/{base(name)}.yaml") else []
    d = CATALOG if os.path.isdir(f"{CATALOG}/{base(name)}") else OVERRIDES
    return ["docker", "compose", "-f", f"{d}/{base(name)}/compose.yaml", *(["-f", *o] if o else []), "-p", f"{P}-{name}", *args]


def source(name, e):
    """"source": "<github repo>@<commit>": the entry builds from that commit, ${SRC} in its compose file (a build context only:
    the path is inside this container, never a volume). -> (repo, commit, path) or None"""
    m = re.fullmatch(r"(https://github\.com/[\w.-]+/[\w.-]+)@([0-9a-f]{40})", str(e.get("source", "")))
    return m and (m[1], m[2], f"{SRC}/{name}/{m[2]}")


def env(name, e=None, keys={}):
    s = source(base(name), e or catalog()[base(name)])
    return {**os.environ, **keys, "NAME": name, **({"SRC": s[2]} if s else {})}


def fetch(name, e):
    """A throwaway container with internet but no Docker downloads the pinned commit; the build then runs offline."""
    if not (s := source(name, e)):
        return "source" not in e or print(f"{name}: bad source")
    if os.path.isdir(s[2]):
        return True
    try:
        p = subprocess.run(["docker", "run", "--rm", "--name", f"{P}-fetch-{name}", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--memory", "512m", "--pids-limit", "64",
                            "-v", f"{P}_src:/src", "--entrypoint", "sh", FETCHER, "-c", FETCH, "-", *s[:2], name],
                           capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", f"{P}-fetch-{name}"], capture_output=True)  # killing `docker run` leaves it running
        return print(f"{name} fetch: timed out")
    if p.returncode:
        print(f"{name} fetch: {p.stderr[-2000:]}")
    return p.returncode == 0


def run(name, *args, timeout=1800, keys={}):
    try:
        p = subprocess.run(compose(name, *args), capture_output=True, text=True, timeout=timeout, env=env(name, keys=keys))
    except subprocess.TimeoutExpired:
        print(f"{name} {args[0]}: timed out")
        return False
    if p.returncode:
        print(f"{name} {args[0]}: {p.stderr[-2000:]}")
    return p.returncode == 0


def signed_in(name, e):
    return "signin" not in e or run(name, "run", "--rm", "-T", e["service"], *e["signed_in"], timeout=120)


def end_signin(name):
    """Killing `compose run` leaves its container running: remove it by name."""
    if p := pending.pop(name, None):
        p.kill()
    subprocess.run(["docker", "rm", "-f", f"signin-{name}"], capture_output=True)


def expire(name, p):
    with busy:  # not while that code is being checked
        if pending.get(name) is p:
            end_signin(name)


class Api(BaseHTTPRequestHandler):
    def reply(self, code, body=""):
        self.send_response(code)
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        path, _, copies = self.path.partition("?")  # /catalog?<copies the keeper made>,...
        if path != "/catalog":
            return self.reply(404)
        up = {}  # project -> its containers' ids: they change on every rebuild, so the bot sees a service's new tools
        for line in subprocess.run(["docker", "ps", "--format", '{{.Label "com.docker.compose.project"}} {{.ID}}'], capture_output=True, text=True).stdout.splitlines():
            if len(w := line.split()) == 2:
                up.setdefault(w[0], []).append(w[1])
        cat = catalog()
        entries = {n: e for n in [*cat, *copies.split(",")] if (e := entry(n, cat))}
        self.reply(200, json.dumps({n: {"title": e["title"], "kind": e["kind"], "on": f"{P}-{n}" in up, **({"v": hashlib.sha256(" ".join(sorted(up[f"{P}-{n}"])).encode()).hexdigest()[:12]} if f"{P}-{n}" in up else {}), **{k: e[k] for k in ("keys", "url", "mcp", "copies", "features", "first", "watch", "with_assistant", "events", "hears", "hosts", "ssh", "uses") if k in e}}
                                    for n, e in entries.items()}))

    def do_POST(self):
        _, action, name, *_ = self.path.split("/") + [""]
        if not (e := entry(name)):
            return self.reply(404)
        with busy:
            self.reply(*self.change(action, name, e))

    def change(self, action, name, e):
        if action == "stop":
            return (200,) if run(name, "down") else (500,)
        if action == "signin" and self.path.endswith("/code"):  # the code the owner pasted in the keeper chat
            text = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 500)).decode().strip()
            p = pending.get(name)
            if not p or not text or "\n" in text:
                end_signin(name)
                return (400,)
            try:
                p.communicate(text + "\n", timeout=120)
            except subprocess.TimeoutExpired:
                pass
            ok = p.returncode == 0
            end_signin(name)
            return (200 if ok else 400,)
        if action != "start":
            return (404,)
        try:  # the entry's keys: the keeper generates and keeps them, and sends them with every start
            keys = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 5000)) or b"{}")
            if set(keys) != {*e.get("keys", []), *e.get("uses", {})} or not all(re.fullmatch(r"[\w-]{32,128}", v) for v in keys.values()):
                return (400,)
        except (ValueError, TypeError, AttributeError):
            return (400,)
        if not fetch(base(name), e) or not run(name, "build"):  # a failed build is an error, not "needs sign-in"
            return (500,)
        if signed_in(name, e):  # start -> "" when it runs, or the sign-in link first
            return (200,) if run(name, "up", "-d", keys=keys) else (500,)
        if (p := pending.get(name)) and p.link:  # a second tap: the same pending sign-in
            return (200, p.link)
        end_signin(name)
        p = subprocess.Popen(compose(name, "run", "--rm", "-T", "--name", f"signin-{name}", e["service"], *e["signin"]),
                             env=env(name), text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        p.link, pending[name] = "", p
        timer = threading.Timer(120, end_signin, [name])  # no link in 2 minutes: give up
        timer.start()
        for line in p.stdout:  # it prints the link, then waits for the code
            if line.startswith(e["signin_link"]) and pending.get(name) is p:  # only the provider's own sign-in page, still waiting
                timer.cancel()
                threading.Timer(900, expire, [name, p]).start()  # no code in 15 minutes
                p.link = line.split()[0]  # the address only: nothing else from that container reaches the owner
                return (200, p.link)
        timer.cancel()
        end_signin(name)
        return (500,)


print("installer up: :8081")
ThreadingHTTPServer(("", 8081), Api).serve_forever()
