"""Offline checks of installer.py's updates (no Docker): python3 installer/test_installer.py"""
import json, os, pathlib, sys, tempfile
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "installer.py")).read().split('\nprint("installer up')[0]
I = {"__name__": "installer"}
exec(compile(src, "installer.py", "exec"), I)
bad = []
def ok(n, c, x=""):
    print("ok " if c else "BAD", n, "" if c else x)
    bad.append(n) if not c else None

t = tempfile.mkdtemp()
def tree(root, files):
    for f, text in files.items():
        p = pathlib.Path(root, f); p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text)
here = {"catalog/google/google.py": "v1", "catalog/zoom/zoom.py": "z", "catalog/slack/slack.py": "s", "bot/app.js": "a"}
tree(f"{t}/v2", here)
new = "b" * 40
tree(f"{t}/src/tachles/{new}/v2", {**here, "catalog/google/google.py": "v2", "catalog/media/media.py": "m", "catalog/slack/__pycache__/x.pyc": "junk"})
pathlib.Path(f"{t}/src/tachles/{new}.log").write_text(f"{new} Audio & Video: a catalog service\n{'c' * 40} Google: file_download\n{'a' * 40} older, live already\n")
I.update(SRC=f"{t}/src", DEPLOY=f"{t}/deploy", CATALOG=f"{t}/v2/catalog")
I["tree"] = lambda sha: f"{t}/src/tachles/{sha}/v2" if sha else f"{t}/v2"
ok("nothing live yet: this machine's own copy", I["live"]() == {"live": None, "before": []} and I["catalog_dir"]() == f"{t}/v2/catalog")
c = I["changes"](None, new)
ok("changes: the changed and new entries, not the same ones; the bot the same", c["changed"] == ["google", "media"] and c["bot"] is False, c)
ok("changes: all the commits when nothing was fetched before", c["log"][:2] == ["Audio & Video: a catalog service", "Google: file_download"], c)
ok("changes: up to what is live", I["changes"]("a" * 40, new)["log"] == ["Audio & Video: a catalog service", "Google: file_download"])
ok("go live: a fetched commit", I["go_live"](new) and I["live"]() == {"live": new, "before": [None]} and I["catalog_dir"]() == f"{t}/src/tachles/{new}/v2/catalog")
ok("go live: one not fetched is refused", not I["go_live"]("d" * 40) and I["live"]()["live"] == new)
ok("back: this machine's own copy again, the last ones kept", I["go_live"]("here") and I["live"]() == {"live": None, "before": [new]})
print("\n" + (f"{len(bad)} BAD: {bad}" if bad else "all ok"))
sys.exit(bool(bad))
