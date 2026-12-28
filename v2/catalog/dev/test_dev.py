"""Quick checks without the keeper or a machine; ssh is replaced by a local shell. In its image (it needs git):
docker run --rm --network none -v $PWD/catalog/dev:/w:ro <image> python -B /w/test_dev.py"""
import importlib.util as iu, io, json, os, stat, subprocess, sys, tempfile, threading, time
sys.dont_write_bytecode = True
T = tempfile.mkdtemp()
for d in ("data", "home", "bin", "srv/team"):
    os.makedirs(f"{T}/{d}")
with open(f"{T}/bin/ssh", "w") as f:  # the last argument is what would run there
    f.write(f'#!/bin/bash\nprintf "%s\\n" "$@" > {T}/args\nexport HOME={T}/home GIT_CONFIG_GLOBAL={T}/gitconfig\nexec bash -c "${{@: -1}}"\n')
os.chmod(f"{T}/bin/ssh", 0o755)
os.environ.update(DATA=T + "/data", MACHINE="box", GIT_BASE=f"file://{T}/srv", ADMIN_TOKEN="admin-token", PATH=f"{T}/bin:" + os.environ["PATH"])
sh = lambda c, d=T: subprocess.run(c, shell=True, check=True, cwd=d, capture_output=True, text=True, env={**os.environ, "GIT_CONFIG_GLOBAL": T + "/gitconfig"}).stdout.strip()
sh("""git config --global user.name bob; git config --global user.email bob@example.com; git config --global init.defaultBranch main; git config --global advice.detachedHead false
git init -q seed; cd seed; echo one > a.txt; git add .; git commit -qm first; git tag v1; git clone -q --bare . ../srv/team/app.git; git push -q ../srv/team/app.git main:refs/pull/5/head main:side""")
sp = iu.spec_from_file_location("dev", os.path.join(os.path.dirname(os.path.abspath(__file__)), "dev.py")); g = iu.module_from_spec(sp); sp.loader.exec_module(g)
g.now_.at, g.now_.call = time.time(), "c"
g.cfg.update(host="ssh-ed25519 AAAA", tokens={"team": "github_pat_secret"})
bad, asked = [], []


def ok(name, good, shown=""):
    print("ok " if good else "BAD", name, "" if good else shown)
    bad.extend([name] * (not good))


def no(name, f, *a, why="", **k):
    n = len(asked)
    try:
        r = f(*a, **k)
        ok(name, False, f"not refused: {r}")
    except g.Refused as e:
        ok(name, why in str(e) and len(asked) == n and "secret" not in str(e), e)
        return str(e)


work = T + "/home/work/t1"
r = g.run("t1", "echo hi; pwd; exit 3"); ok("run", "hi\n" + work in r and "[exit code 3]" in r, r)
args = open(T + "/args").read(); ok("ssh: nothing of the caller's on its command line", "echo hi" not in args and "StrictHostKeyChecking=yes" in args and "\n--\ntachles-dev@box\n" in args, args)
r = g.run("t1", "echo a; sleep 30; echo b", wait=1); j = r.split("job ")[1].split(",")[0]; ok("a long one goes on", "still running" in r and "a\n" in r and "\nb" not in r, r)
r = g.job(j, stop=True); ok("stopped, its children too", "stopped" in r and not subprocess.run("grep -lz '^sleep' /proc/[0-9]*/cmdline", shell=True, capture_output=True).stdout, r)
r = g.run("t1", "seq 20000"); j = r.split("job ")[1].split(" ")[0]; ok("much output: its end, the rest by the job", "20000\n" in r and "left out" in r and "\n2\n3\n" in g.job(j, start=0) and "(more: job" in g.job(j, start=0), r[:300])
for t in ("../x", "a b", "-x", "", "a/b", "A", 5, None, "x\n"):
    no(f"task {t!r}", g.run, t, "true")
no("no such job", g.job, "0" * 16, why="no such job"); no("a job's name", g.job, "../../x")
g.file_write("t1", "d/x.txt", text="one two\n"); ok("written and read", "one two" in g.file_read("t1", "d/x.txt") and open(work + "/d/x.txt").read() == "one two\n")
g.file_write("t1", "d/x.txt", old="two", new="$(id) 'q\"\n"); ok("changed, quotes and all", open(work + "/d/x.txt").read() == "one $(id) 'q\"\n\n"); no("old not there", g.file_write, "t1", "d/x.txt", old="zz", new="", why="0 times")
g.file_write("t1", "-rf; echo", text="x"); ok("a strange name is only a name", os.path.exists(work + "/-rf; echo")); no("not there", g.file_read, "t1", "nope", why="No such file"); no("a folder", g.file_read, "t1", "d", why="directory")
sent = {}


class R(io.BytesIO):
    headers = {"Content-Type": "application/octet-stream; name=..%2F..%2Fpic%20a.png", "Content-Length": "5"}


def keeper(path, body=None, size=None, timeout=60):
    if body is None:
        return R(sent["data"] if path == "/file/41" else b"\0\xff\n\r1")
    sent.update(path=path, data=body.read(), size=size)
    return io.BytesIO(b"41")


g.keeper = keeper
r = g.file_take("t1", 7); ok("a file taken: bytes as they are, its name without a path", open(work + "/pic a.png", "rb").read() == b"\0\xff\n\r1" and "pic a.png: 5" in r, r)
r = g.file_give("t1", "pic a.png"); ok("and given", r == "file 41: pic a.png" and sent == {"path": "/file?name=pic%20a.png", "data": b"\0\xff\n\r1", "size": 5}, (r, sent))
R.headers = {**R.headers, "Content-Length": "9"}; no("cut on its way", g.file_take, "t1", 7, why="whole")

r = g.git_get("t1", "https://github.com/Team/app.git", pr=5); app = work + "/app"; ok("cloned", "Cloned into app, on main" in r and sh("cat a.txt; git rev-parse v1 origin/pull/5 origin/side | uniq | wc -l; git status -s; git remote -v", app).startswith("one\n1\norigin"), r)
sh("echo three > c.txt; git add .; git commit -qm more; git push -q ../srv/team/app.git main; git push -q ../srv/team/app.git :side", T + "/seed")
r = g.git_get("t1", "team/app"); ok("fetched: only origin/* moved", "behind 1" in r and not os.path.exists(app + "/c.txt") and "side" not in sh("git branch -r", app) and sh("git show origin/main:c.txt", app) == "three", r)
for b in ("main", "MAIN", "master"):
    no(f"no push to {b}", g.git_push, "t1", "team/app", b, why="branch of its own")
for b in ("--force", "+x", "x:main", "a..b", "a b", "refs/heads/x", "HEAD", "x.lock", "/x", "x\n", None):
    no(f"branch {b!r}", g.git_push, "t1", "team/app", b, why="plain name")
for x in ("--upload-pack=x/y", "../../x", "a/..", "a/b/c", "https://evil.com/a/b", "git@github.com:a/b", "a/b;id"):
    no(f"repo {x!r}", g.git_get, "t1", x, why="owner/repo")
no("a repository that isn't there", g.git_get, "t1", "team/none"); no("folder", g.git_get, "t1", "team/app", folder="../x", why="folder")
yes = lambda title, text, b, file=None: asked.append((title, text, file))
g.approve = yes
sh("""git checkout -qb fix; echo '*.txt -diff' > .gitattributes; echo two >> a.txt; echo key > secret.txt; git add .; git commit -qm 'fix it

THE CHANGE'; git rm -q secret.txt; git commit -qm 'tidy'""", app)
os.makedirs(app + "/.git/hooks", exist_ok=True); open(app + "/.git/hooks/pre-push", "w").write(f"#!/bin/sh\ntouch {T}/hooked\n"); os.chmod(app + "/.git/hooks/pre-push", 0o755)
r = g.git_push("t1", "team/app", "fix"); q = asked.pop(); there = lambda b: sh(f"git -C srv/team/app.git rev-parse {b}")
ok("pushed as shown", "Pushed" in r and there("fix") == sh("git rev-parse fix", app) and not os.path.exists(T + "/hooked"), r)
ok("shown: commits, the change even when .gitattributes hides it, what comes and goes", all(x in q[1] for x in ("fix it", "    THE CHANGE", "tidy", "+two", "changed back", "secret.txt", "bob@example.com", "commit " + there("fix"))) and "Binary" not in q[1] and "+three" not in q[1] and "-three" not in q[1], q[1])
ok("again: nothing", "Nothing to push" in g.git_push("t1", "team/app", "fix") and not asked)


def moves(*a, **k):  # the branch moves on while the owner looks
    asked.append(a); sh("echo LATER >> a.txt; git commit -qam later", app)


sh("echo four >> a.txt; git commit -qam four", app); shown = sh("git rev-parse fix", app); g.approve = moves; g.git_push("t1", "team/app", "fix"); q = asked.pop()
ok("only what was shown goes; only the news is shown", there("fix") == shown and "+four" in q[1] and "+two" not in q[1] and "LATER" not in q[1], q[1])


def denied(*a, **k):
    raise g.Refused("The owner said no")


g.approve = denied; no("the owner says no", g.git_push, "t1", "team/app", "fix", why="said no"); ok("nothing went", there("fix") == shown)
sh("git reset -q --hard HEAD~2; echo other > o.txt; git add .; git commit -qm other", app); no("not ahead: no force", g.git_push, "t1", "team/app", "fix", why="lacks")
g.approve = yes; sh("git checkout -qb big origin/main; seq 100000 200000 > big.txt; git add .; git commit -qm big", app); r = g.git_push("t1", "team/app", "big"); ok("a big one: first its file, nothing asked", '"file": 41' in r and not asked, r)
no("another file isn't shown for it", g.git_push, "t1", "team/app", "big", file=7, why="isn't this push"); g.git_push("t1", "team/app", "big", file=41); q = asked.pop()
ok("a big change goes as a file with the question", q[2] == 41 and b"+200000" in sent["data"] and "characters in 1 files" in q[1] and len(q[1]) < 50000, (q[2], q[1][:500]))
no("a branch that isn't there", g.git_push, "t1", "team/app", "nope")
real, g.ssh = g.ssh, lambda ask, **k: {"sha": "--all"}; no("the machine lies about the commit", g.git_push, "t1", "team/app", "x", why="no commit"); g.ssh = lambda ask, **k: {"sha": "a" * 40}; no("and sends nothing", g.git_push, "t1", "team/app", "x"); g.ssh = real
old, g.GIT = g.GIT, "https://nowhere.invalid"; r = no("the token isn't in an error", g.git, "team/app", "ls-remote", g.GIT + "/github_pat_secret/admin-token"); g.GIT = old

no("a login needs a password", g.login_change, "ed", site="s", user="u"); g.login_change("ed", site="s", user="u", password="p\nx"); ok("a login kept, listed without its password", "ed | s | u" in g.logins() and "p\n" not in g.logins() and "password: p\nx" in g.logins("ed"))
g.add_login({"name": "boss", "site": "s", "user": "u", "password": "pw9", "ask": "Ask me each time"}); ok("the owner's asks", "asks the owner" in g.logins() and "pw9" in g.logins("boss") and "It will see the password" in asked.pop()[1])
g.login_change("boss", password="new8"); q = asked.pop(); ok("changing it asks, without the password", "another one" in q[1] and "new8" not in q[1]); g.approve = denied; no("no is no", g.logins, "boss", why="said no"); no("nor removed", g.login_change, "boss", remove=True, why="said no"); ok("still there", "boss" in g.logins()); g.login_change("ed", remove=True); ok("removed", "ed |" not in g.logins())
no("a classic token", g.git_sign_in, "team/app", "ghp_" + "x" * 30, why="classic")
ok("private files", stat.S_IMODE(os.stat(T + "/data/dev.json").st_mode) == 0o600)
ok("connected without root", "without root" in g.hello())
open(T + "/bin/sudo", "w").write("#!/bin/sh\n"); os.chmod(T + "/bin/sudo", 0o755); no("a user with sudo isn't taken", g.hello, why="has root"); ok("and let go", not g.cfg["host"])
g.cfg.pop("host"); no("not connected", g.run, "t1", "true", why="isn't connected"); r = g.status()["next"]["text"]; ok("the first Status says what to run", "restrict ssh-ed25519 " in r and "PRIVATE" not in r and "\\n  AuthorizedKeysFile" in r, r)
ok("forget", "forgotten" in g.forget()["next"]["text"] and sorted(os.listdir(T + "/data")) == ["dev.json"] and g.cfg == {}, os.listdir(T + "/data"))
sys.exit(bool(bad))
