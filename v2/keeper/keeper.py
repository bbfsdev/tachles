"""Keeper: no AI, holds the keys. Runs both Telegram bots (AI chat; keeper: pairing, catalog, Allow/Deny), the bot's inbox and its egress proxy."""
import json
import os
import queue
import re
import secrets
import select
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

os.umask(0o077)  # the owner and token files: keeper only

KEEPER = os.environ["TG_KEEPER_TOKEN"]  # the only token at install; the keeper guides creating the AI bot
AI_FILE = "/home/keeper/ai_token"  # written when the owner pastes the AI bot's token here
TOKEN = os.environ.get("TG_AI_TOKEN") or (open(AI_FILE).read().strip() if os.path.exists(AI_FILE) else "")
OWNER_FILE = "/home/keeper/owner"  # written by pairing
OWNER = os.environ.get("TG_OWNER_ID") or (open(OWNER_FILE).read().strip() if os.path.exists(OWNER_FILE) else "")
PAIR = (secrets.token_urlsafe(9), time.time() + 600)  # one-time code, 10 minutes
ALLOW = set(os.environ.get("ALLOW_HOSTS", "api.anthropic.com,platform.claude.com").replace(" ", "").split(","))
inbox = queue.Queue()
told = set()  # strangers already told their ID
asks = {}  # open Allow/Deny questions: id -> Queue(1); a tap or the timeout pops it, the first one wins
slots = threading.BoundedSemaphore(3)
INSTALLER = "http://installer:8081"
want = {}  # what the keeper waits for from the owner: "token" (the AI bot's), or "signin" (an assistant's code)
offered = {}  # catalog name -> when the bot last offered it
denied = {}  # (service, site) -> until when the owner's Deny holds: asking again and again can't wear the owner down
handlers = {}  # service -> its owner actions, as its last menu showed them (GET /features with the admin key)
site_menus = {}  # message id -> (service, allowed, blocked, logins) as that menu showed them: a tap removes what it showed
read_login = {}  # service -> (login, when): the last page read behind a login
tapped = set()  # catalog messages already answered
SERVICES = "/home/keeper/services.json"  # per catalog entry: its generated keys, the assistant's token, the chats it may read
services_lock, sites_lock = threading.Lock(), threading.Lock()  # sites_lock: one change to the allowed sites at a time
picker, picker_lock = {}, threading.Lock()  # the open chat list: name, chats, on (ticked ids), page, msg; one tap at a time


def note(who, text):
    """TRANSCRIPT=1 (dev only): both chats with the owner, to a file in the keeper's volume. Pasted tokens and codes are hidden."""
    if os.environ.get("TRANSCRIPT"):
        with open("/home/keeper/transcript.txt", "a") as f:
            f.write(f"{time.strftime('%m-%d %H:%M:%S')} {who}: {text}\n")


def tg(method, token=None, **params):
    if method in ("sendMessage", "editMessageText") and params.get("chat_id") == OWNER:
        note("keeper" if token == KEEPER else "ai", params["text"])
    req = urllib.request.Request(f"https://api.telegram.org/bot{token or TOKEN}/{method}", json.dumps(params).encode(),
                                 {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)["result"]


def flat(s, n):
    """One line: the AI's text can't fake a "→ ..." result line."""
    return " ".join(str(s).split())[:n]


def say(text, rows=None):
    return tg("sendMessage", KEEPER, chat_id=OWNER, text=text, link_preview_options={"is_disabled": True},
       **({"reply_markup": {"inline_keyboard": rows}} if rows else {}))


def button(text, data):
    return [{"text": text, "callback_data": data}]


def inst(path, body=None):
    with urllib.request.urlopen(urllib.request.Request(INSTALLER + path, body), timeout=10 if body is None else 3000) as r:  # a first build can take long
        return r.read().decode()


def catalog(*more):
    return json.loads(inst("/catalog?" + ",".join([*services(), *more])))  # with the copies made here (several accounts)


cached, cache_lock = [0, {}], threading.Lock()


def bot_catalog():
    """The bot may call this in a loop: at most one installer call per 10 seconds."""
    with cache_lock:
        if time.time() - cached[0] > 10:
            cached[:] = [time.time(), catalog()]
        return cached[1]


def services():
    return json.load(open(SERVICES)) if os.path.exists(SERVICES) else {}


def sites(name):
    return services().get(name, {}).get("sites", [])


def service(name, keys=(), **change):
    """Change one entry's record, creating the keys it lists that it lacks; written whole, then renamed into place."""
    with services_lock:
        s = services()
        e = s.setdefault(name, {})
        e.update(change)
        for k in keys:
            e.setdefault("keys", {}).setdefault(k, secrets.token_urlsafe(32))
        with open(SERVICES + ".tmp", "w") as f:
            json.dump(s, f)
        os.replace(SERVICES + ".tmp", SERVICES)
        return e


def gw(name, path, body=None, method=None, timeout=120):
    """A service's admin API, with the key only the keeper has. Retries while it starts."""
    req = urllib.request.Request(bot_catalog()[name]["url"] + path, body and json.dumps(body).encode(), method=method, headers={
        "Authorization": f"Bearer {services()[name]['keys']['ADMIN_TOKEN']}", "Content-Type": "application/json"})
    for i in range(10):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except OSError as err:  # retry only while it isn't listening yet (or restarts), not a refusal or a hang
            if i == 9 or not isinstance(getattr(err, "reason", err), (ConnectionError, socket.gaierror)):
                raise
            time.sleep(3)


def linked(name, tries=30):
    """The gateway's status; after a (re)start it takes up to a minute to know "ok" (linked) or "needs_human" (not)."""
    for _ in range(tries):
        if (st := gw(name, "/admin/status")["status"]) in ("ok", "needs_human"):
            break
        time.sleep(3)
    if st == "ok" and "chats" not in services().get(name, {}):  # linked, but the assistant's token never got there
        share(name, "*")
    return st


def reads(chats):
    return "all chats" if chats == "*" else f"{len(chats)} chats"


def setup():
    """Keeper first: right after pairing (or Start), the assistant's own chat, then pick the assistant if none is on yet."""
    if not TOKEN:
        want["token"] = True
        return say("Your assistant needs its own Telegram bot:\n"
                   "1. Open @BotFather.\n2. Send /newbot and pick a name (or, to reuse a bot: /mybots, pick it, API Token).\n"
                   "3. Copy the token and paste it here. Only this chat sees it.",
                   [[{"text": "Open BotFather", "url": "https://t.me/BotFather"}]])
    for _ in range(5):  # at boot the installer may still be starting
        try:
            cat = catalog()
            break
        except OSError:
            time.sleep(3)
    else:
        cat = catalog()
    if not any(e["on"] for e in cat.values() if e["kind"] == "assistant"):
        say("Pick your assistant:", [button(e["title"], f"x:on:{n}") for n, e in cat.items() if e["kind"] == "assistant"])


def set_token(t):
    """The AI bot's token, pasted here (never in the AI chat): check it, keep it, start that chat."""
    global TOKEN
    try:
        name = t != KEEPER and tg("getMe", t)["username"]
    except Exception:
        name = None
    if not name:
        want["token"] = True
        return say("That isn't a working token for a new bot. Paste the token again.")
    with open(AI_FILE, "w") as f:
        f.write(t)
    TOKEN = t
    threading.Thread(target=poll, args=(TOKEN, on_ai), daemon=True).start()
    say(f"@{name} is your assistant's chat.")
    setup()


def extensions():
    say("Tap to turn on, or for the settings of what is on (✓):", [button(("✓ " if e["on"] else "") + e["title"], f"x:{'menu' if e['on'] else 'on'}:{n}")
                                                                 for n, e in catalog().items()])


def menu(name):
    """One service's settings: link it, or which chats the assistant reads; turn it off."""
    e, rows = catalog()[name], [button("Turn off", f"x:off:{name}")]
    rows = actions(name) + rows if e.get("features") else rows
    rows += [button("Add another account", f"x:add:{name.partition('-')[0]}")] if e.get("copies") else []
    if e.get("sites"):  # web browsing: the sites the owner allowed or blocked, each removable
        al, L = sites(name), logins(name)  # a website with a login is listed too: its logins are in its own menu
        s = sorted({*al, *(h for v in L.values() for h in v["hosts"])})[:20]
        d, ls = sorted(h for (n, h), t in list(denied.items()) if n == name and t > time.time())[:10], sorted(L)
        msg = say(f"{e['title']}: {len(s)} websites, {len(d)} blocked for now. Tap one for its options and logins; a new site asks you first.",
                  [button(f"✓ {h}" + (" 🔑" if any(h in v["hosts"] for v in L.values()) else ""), f"s:a{i}") for i, h in enumerate(s)]
                  + [button(f"⛔ {h}", f"s:d{i}") for i, h in enumerate(d)]
                  + [button("Add website", f"x:site:{name}")] + ([button("Forget all sites", f"x:forget:{name}")] if al else []) + rows)
        site_menus[msg["message_id"]] = (name, s, d, ls)
        while len(site_menus) > 20:
            site_menus.pop(next(iter(site_menus)))
        return
    if e.get("link") != "phone":
        return say(e["title"], rows)
    try:
        st = linked(name, 1)
    except Exception:  # whatever is wrong with it, Turn off stays reachable
        return say(f"{e['title']}: not answering", rows)
    if st in ("needs_human", "pairing"):  # pairing: a code given earlier may have lapsed
        return say(f"{e['title']}: not linked", [button("Link", f"x:link:{name}")] + rows)
    if st != "ok":
        return say(f"{e['title']}: not ready ({st}), try again in a minute", rows)
    say(f"{e['title']}: linked, the assistant reads {reads(services().get(name, {}).get('chats', '*'))}",
        [button("Choose chats", f"x:chats:{name}")] + rows)


def actions(name):
    """The service's own list of what the owner can do: a button each, so a new one needs no change here."""
    try:
        handlers[name] = gw(name, "/features", timeout=10)["features"]
    except Exception:  # not answering: the menu still opens
        return []
    return [button(f.get("title") or f["name"], f"h:{name}:{i}") for i, f in enumerate(handlers[name])]


def shown(x):
    """Any JSON answer as text: a list one line each, an object "key: value · ..."."""
    if isinstance(x, list):
        return "\n".join(map(shown, x)) or "(none)"
    if isinstance(x, dict):
        return " · ".join(f"{k}: {v if isinstance(v, (str, int, float, bool)) or v is None else json.dumps(v, ensure_ascii=False)}" for k, v in x.items())
    return str(x)


def run_action(name, i, args=None):
    """A tap on one: ask each input it needs in the chat, "Sure?" if it changes something, then show its answer."""
    f, args = handlers[name][i], args or {}
    title = f.get("title") or f["name"]
    if todo := [k for k in f.get("input", {}).get("required", []) if k not in args]:
        want.clear()
        want["action"] = (name, i, args, todo[0])
        return say(f"{title}: {f['input']['properties'].get(todo[0], {}).get('description') or todo[0]}?")
    if f["method"] != "GET" and choose(f"{title}: {f.get('summary', '')}. Sure?", ["Yes", "No"]) != 0:
        return say(f"{title}: not done.")
    try:
        get = f["method"] == "GET"  # a GET's inputs go in the address
        out = gw(name, f["path"] + (f"?{urllib.parse.urlencode(args)}" if get and args else ""), None if get else args, method=f["method"])
    except urllib.error.HTTPError as err:
        out = (json.loads(err.read() or b"{}") or {}).get("error") or f"HTTP {err.code}"
    say(f"{title}:\n{shown(out)}"[:4000])


def ask_phone(name, first=""):
    want.clear()  # one question at a time: the answer goes to the last one asked
    want["phone"] = name
    say(first + "Send your WhatsApp number with the country code, e.g. +44 7700 900123.")


def add(name, label=None):
    """Another account: a copy named <entry>-<label>, asked for first."""
    if label is not None and re.fullmatch(r"[a-z0-9]{1,12}", label := label.strip().lower()):
        return turn_on(f"{name}-{label}")
    want.clear()
    want["copy"] = name
    say(("That name won't do. " if label is not None else "") + "A short name for the new account, e.g. work (letters or digits, up to 12).")


def turn_on(name, code=None):
    if not TOKEN:  # the assistant's chat comes first
        return setup()
    e = catalog(name)[name]
    if code is not None:  # the owner pasted the sign-in code here, never in the AI chat
        inst(f"/signin/{name}/code", code.encode())
    say(f"Starting {e['title']}…" + (" The first time takes a few minutes." if name not in services() else ""))
    keys = service(name, e.get("keys", [])).get("keys", {})
    if link := inst(f"/start/{name}", json.dumps({k: keys[k] for k in e.get("keys", [])}).encode()):  # it needs a sign-in first
        want["signin"] = name
        return say(f"Sign in to {e['title']}: {link}\nThen paste the code you get here.")
    cached[0] = 0  # a new copy: the bot's catalog and the service calls see it now
    if e.get("link") == "phone" and (st := linked(name)) == "needs_human":
        return ask_phone(name, f"{e['title']} is on. Now link it: ")
    if e.get("link") == "phone" and st != "ok":
        return say(f"{e['title']} is on and still starting. {e['title']} in /extensions links it in a minute.")
    say(f"{e['title']} is ready. Open @{tg('getMe')['username']} and say hi." if e["kind"] == "assistant" else f"{e['title']} is on.")
    if e["kind"] == "assistant" and "galshan" not in services() and "galshan" in catalog():  # web browsing is on from the start
        bg(turn_on, "galshan")


def link(name, phone):
    """A code to type in WhatsApp (Telegram is usually on the same phone, which can't scan its own screen), then wait."""
    t = bot_catalog()[name]["title"]
    try:
        code = gw(name, "/admin/pair", {"phone": phone}, timeout=200)["code"]  # a first start of WhatsApp Web is slow
    except urllib.error.HTTPError as err:
        if err.code == 409:
            return say(f"{t} can't take a new link now: it is linked already, or still starting. Try Link again in a minute.")
        return ask_phone(name, "That number didn't work. " if err.code == 400 else "WhatsApp didn't answer, try again. ")
    say(f"On your phone: WhatsApp > Settings > Linked devices > Link a device > Link with phone number instead. Enter: {code}")
    for i in range(60):
        time.sleep(5)
        if (s := gw(name, "/admin/status"))["status"] == "needs_human" and i > 2:  # the pairing failed: say why now
            return say(f"Not linked: {flat(s['detail'], 200)}. {t} in /extensions to try again.")
        if s["status"] == "ok":
            share(name, chats := services().get(name, {}).get("chats", "*"))  # a re-link keeps the owner's limit
            return say(f"{t} is linked. Your assistant can read {reads(chats)}; {t} in /extensions changes it.")
    say(f"Not linked yet. {t} in /extensions for a new code.")


def chats(name, page=0, msg=None):
    """Checkboxes: the chats the assistant may read, newest first, 10 per page; all by default."""
    if msg is None:
        picker.clear()
        picker.update(name=name, chats=gw(name, "/admin/chats"))
        picker["on"] = {c["id"] for c in picker["chats"]} if (had := services().get(name, {}).get("chats", "*")) == "*" else set(had)
        if not picker["chats"]:
            return say("No chats yet: WhatsApp is still loading them. Try again in a few minutes.")
    picker["page"], cs = page, picker["chats"][page * 10:page * 10 + 10]
    rows = [button(("☑ " if c["id"] in picker["on"] else "☐ ") + flat(c["name"] or c["id"].split("@")[0], 40), f"c:{page * 10 + i}")
            for i, c in enumerate(cs)]
    nav = [{"text": t, "callback_data": f"c:p{p}"} for t, p, ok in (("◀", page - 1, page), ("▶", page + 1, len(picker["chats"]) > page * 10 + 10)) if ok]
    rows += [nav] if nav else []
    rows += [button("All chats, new ones too", "c:all"), button(f"Only the ticked ({len(picker['on'])})", "c:save")]
    if msg:
        return tg("editMessageReplyMarkup", KEEPER, chat_id=OWNER, message_id=msg, reply_markup={"inline_keyboard": rows})
    picker["msg"] = say("Which chats may your assistant read? Tap to tick, then Save.", rows)["message_id"]


def share(name, chats):
    """The assistant's token on the service, for these chats ("*": all, new ones too)."""
    token = service(name, ["ASSISTANT"])["keys"]["ASSISTANT"]  # made once, under the lock; never sent to the installer
    gw(name, "/admin/clients/assistant", {"token": token, "chats": chats}, "PUT")
    service(name, chats=chats)


def locked(f, *args):
    """The chat list changes one tap at a time."""
    with picker_lock:
        return f(*args)


def tick(arg, msg):
    if picker.get("msg") != msg:
        return say("That list is old: /extensions for a new one.")
    name = picker["name"]
    if arg in ("save", "all"):
        share(name, chosen := "*" if arg == "all" else sorted(picker["on"]))
        n = reads(chosen)
        picker.clear()
        return tg("editMessageText", KEEPER, chat_id=OWNER, message_id=msg, text=f"Your assistant may read {n} in {bot_catalog()[name]['title']}.")
    if arg.startswith("p"):
        return chats(name, int(arg[1:]), msg)
    picker["on"] ^= {picker["chats"][int(arg)]["id"]}
    chats(name, picker["page"], msg)


def unsite(arg, msg):
    """A tap in the Web Browsing menu: a site or login opens its own small menu; there, x = remove (or unblock), n = rename."""
    if not (m := site_menus.get(msg)):
        return say("That list is old: /extensions for a new one.")
    name, allowed, blocked, ls = m
    act, arg = (arg[0], arg[1:]) if arg[0] in "xni" else ("", arg)
    host = {"a": allowed, "d": blocked, "l": ls}[arg[0]][int(arg[1:])]
    if not act:
        return options(m, arg, {"a": f"✓ {host}", "d": f"⛔ {host}", "l": f"🔑 Login {host}"}[arg[0]])
    if act == "i":  # a login: sign in again under its name (new cookies or password)
        return add_login(name, *((logins(name).get(host, {}).get("hosts", [host])[0], host) if arg[0] == "l" else (host,)))
    if act == "n":
        want.clear()
        want["rename"] = (name, host)
        return say(f"A new name for login {host} (letters, digits or -, up to 20):")
    if arg[0] == "l":
        with sites_lock:
            service(name, logins={k: v for k, v in logins(name).items() if k != host})
        drop_session(name, host)
        return say(f"Login {host} removed: its password or cookies are gone from here.")
    if arg[0] == "d":
        denied.pop((name, host), None)
        return say(f"{host} isn't blocked any more: it asks you again.")
    with sites_lock:  # a website goes with its logins
        gone = [k for k, v in logins(name).items() if host in v["hosts"]]
        service(name, sites=[h for h in sites(name) if h != host], logins={k: v for k, v in logins(name).items() if k not in gone})
    for k in gone:
        drop_session(name, k)
    say(f"{host} isn't allowed any more: it asks you again." + (f" Its logins are gone too: {', '.join(gone)}." if gone else ""))


def options(m, arg, text):
    """One site's or login's own menu: sign in or rename, and remove (or unblock)."""
    name, allowed, _, ls = m
    L, h = (logins(name), allowed[int(arg[1:])]) if arg[0] == "a" else ({}, None)  # a website's menu: its logins, each with its own menu
    sub = say(text, [button(f"🔑 {x}", f"s:l{j}") for j, x in enumerate(ls) if h in L.get(x, {}).get("hosts", [])]
              + {"a": [button("Sign in", f"s:i{arg}")], "l": [button("Sign in again", f"s:i{arg}"), button("Rename", f"s:n{arg}")]}.get(arg[0], [])
              + [button({"d": "Unblock", "a": "Remove website"}.get(arg[0], "Remove"), f"s:x{arg}")])
    site_menus[sub["message_id"]] = m


def ask_site(name):
    want.clear()
    want["site"] = name
    say("Which website? Send its address, e.g. news.example.com.")


def add_site(name, text):
    if not (h := host_of(t if "://" in (t := text.strip()) else "https://" + t)) or " " in t:
        want["site"] = name
        return say("That isn't a website address. Send it like news.example.com.")
    with sites_lock:
        service(name, sites=sorted({*sites(name), h}))
    options((name, [h], [], sorted(logins(name))), "a0", f"✓ {h} is allowed. To read it as you, sign in:")


def rename_login(name, old, new):
    if not re.fullmatch(r"[a-z0-9-]{1,20}", new := new.strip().lower()) or new == "public" or new in logins(name):
        want["rename"] = (name, old)
        return say("Letters, digits or -, up to 20, a name not used yet, e.g. work-2.")
    with sites_lock:
        if old not in (ls := logins(name)):
            return say(f"There is no login {old} any more.")
        service(name, logins={(new if k == old else k): v for k, v in ls.items()})
    drop_session(name, old)  # its session is kept by name: the new name starts a new one
    say(f"Login {old} is now {new}.")


def drop_session(name, label):
    """galshan forgets the session it saved for a login, so a removed or replaced login leaves nothing behind."""
    try:
        gw(name, "/forget", {"site": label}, timeout=10)
    except Exception as e:
        print(f"forget {label}: {e}")


def forget(name):
    with sites_lock:
        service(name, sites=[])
    say("Forgotten: each site asks you again.")


def choose(text, options, wait=230):
    """Buttons in the keeper chat -> the index tapped, or None if no answer in time (no answer = no; the buttons go away)."""
    ask_id, choice = secrets.token_hex(4), None
    asks[ask_id] = answer = queue.Queue(1)
    deadline = time.time() + wait
    try:
        msg = tg("sendMessage", KEEPER, chat_id=OWNER, text=text, link_preview_options={"is_disabled": True}, reply_markup={"inline_keyboard": [
            [{"text": flat(o, 40) or str(i + 1), "callback_data": f"{ask_id}:{i}"}] for i, o in enumerate(options)]})
        try:
            choice = answer.get(timeout=max(0, deadline - time.time()))
        except queue.Empty:
            if asks.pop(ask_id, None):  # the timeout won
                tg("editMessageText", KEEPER, chat_id=OWNER, message_id=msg["message_id"], text=f"{text}\n→ no answer (denied)")
            else:  # a tap won at this very moment
                choice = answer.get(timeout=5)
    except Exception as e:
        print(f"telegram: {e}")
    finally:
        asks.pop(ask_id, None)
    return choice


def host_of(url):
    """The site name the browser uses: www. and Unicode folded (a look-alike shows as xn--...); "" if it can't be read."""
    try:
        return (urllib.parse.urlsplit(url).hostname or "").removeprefix("www.").encode("idna").decode()
    except (UnicodeError, ValueError):
        return ""


def logins(name):
    return services().get(name, {}).get("logins", {})


def on_site(host, login):
    return any(host == h or host.endswith("." + h) for h in login["hosts"])


def site_ok(name, body):
    """Web browsing: a page on a site the owner hasn't allowed asks first; a login name adds that login, for its own site
    only -> (True (go), False (denied), None (busy asking) or a reason, the body to send)."""
    try:
        req = json.loads(body)
        if req.get("method") != "tools/call":
            return True, body
        args = req["params"]["arguments"]
        url, label = str(args["url"]), str(args.get("site") or "public")
    except (ValueError, KeyError, TypeError, AttributeError):
        return True, body  # the service refuses what it can't read
    host = host_of(url)
    if not host or "\\" in url:  # a browser may read such an address as another site
        return "Give a full http(s) address.", body
    if "login" in args:  # only the keeper adds a login (one the owner added), never the assistant
        return "There is no login field: name a login in site.", body
    unq, al, L = urllib.parse.unquote, sites(name), logins(name)
    inner = {host_of("https://" + h) for h in re.findall(r"(?i)(?:https?:[/\\]+|(?<==)//)([^\s/\\?&#\"'<>]+)", unq(unq(url.partition("//")[2])))} - {host, None, ""}
    if new := sorted(h for h in inner if h not in al and not any(on_site(h, x) for x in L.values())):
        return f"The address carries an address on {new[0]}: open that one directly (a new site asks the owner).", body  # else a redirect could carry data there
    if label == "public":  # a page on a login's site uses that login, even if the assistant didn't name it
        if len(fit := sorted(k for k, x in L.items() if on_site(host, x))) > 1:
            return f"Several logins fit {host}: {', '.join(fit)}. Name one in site.", body
        label = fit[0] if fit else label
    if label != "public":  # adding the login was the owner's OK for its site
        if not (login := L.get(label)):
            return f"No login called {label}; the tool's description lists them.", body
        if not on_site(host, login):
            return f"The {label} login is only for {', '.join(login['hosts'])}.", body
        args["site"], args["login"] = label, {k: login[k] for k in ("page", "user", "password", "cookies") if k in login}
        read_login[name] = (label, time.time())
        return True, json.dumps(req).encode()
    if host in al:
        return True, body
    if denied.get((name, host), 0) > time.time():
        return False, body
    if not slots.acquire(False):  # a looping bot must not flood the owner
        return None, body
    last, at = read_login.get(name, ("", 0))
    try:  # right after a page behind a login: say so, the page may be what makes it ask
        choice = choose(f"Your assistant wants to read {host}" + (f" (it just read {last})" if time.time() - at < 1800 else ""),
                        ["Allow this site", "Just once", "Deny"], 120)
    finally:
        slots.release()
    if choice == 0:
        with sites_lock:
            service(name, sites=sorted({*sites(name), host}))
    elif choice != 1:  # Deny: an hour; no answer: 10 minutes, so an away owner isn't asked every 2 minutes
        denied[(name, host)] = time.time() + (3600 if choice == 2 else 600)
    return choice in (0, 1), body


def add_login(name, host=None, label=None):
    want.clear()
    if label:  # sign in again: same name and site
        want["login"] = {"name": name, "step": "kind", "host": host, "label": label}
        return say(f"Sign in to {host} again as {label}. How does the assistant log in?", [button("Username and password", f"x:lpw:{name}"),
                                                                                          button("Cookies from my browser", f"x:lck:{name}")])
    want["login"] = {"name": name, "step": "label", "host": host} if host else {"name": name, "step": "host"}
    say(f"Sign in to {host}. A short name for this login, e.g. work (letters, digits or -, up to 20)." if host else
        "Add a login. Which site? Send its address, e.g. example.com (its subdomains are included).")


def login_kind(name, kind):
    if (lg := want.get("login") or {}).get("step") != "kind":
        return say("That's from an old question: /extensions to start again.")
    lg["step"] = "page" if kind == "password" else "cookies"
    say(f"Send the address of {lg['host']}'s login page." if kind == "password" else
        f"Log in to {lg['host']} in your browser, copy its cookies (e.g. with the Get cookies.txt LOCALLY extension: cookies.txt or JSON; if it signs in on another site, "
        "add that site's cookies too) "
        "and paste them here, or send the cookies.txt file. They're deleted from this chat right away.")


def file_text(doc):
    """A file the owner sent in the keeper chat (cookies.txt or JSON) -> its text; "" if too big."""
    if doc.get("file_size", 0) > 200000:
        return ""
    path = tg("getFile", KEEPER, file_id=doc["file_id"])["file_path"]
    with urllib.request.urlopen(f"https://api.telegram.org/file/bot{KEEPER}/{path}", timeout=60) as r:
        return r.read(200000).decode(errors="replace")


TRACKERS = ("_ga", "_gid", "_gat", "_gcl", "_fbp", "_fbc", "_hj", "_clck", "_clsk", "_uet", "_tt", "__utm", "_pk_", "_scid", "_rdt")


def cookies_of(text):
    """cookies.txt lines or a JSON list from a browser extension -> the browser's cookie form: all of them, the owner
    picked what to export (the site, and its sign-in site if it signs in elsewhere)."""
    try:
        rows = [(c["domain"], c.get("path", "/"), c.get("secure", False), c.get("expirationDate", c.get("expires", -1)), c["name"], c["value"], c.get("httpOnly", False))
                for c in json.loads(text)]
    except (ValueError, TypeError, KeyError):
        rows = [(f[0].removeprefix("#HttpOnly_"), f[2], f[3] == "TRUE", f[4], f[5], f[6], f[0].startswith("#HttpOnly_"))
                for line in text.splitlines() if len(f := line.strip().split("\t")) == 7 and (not line.startswith("#") or line.startswith("#HttpOnly_"))]
    return [{"name": n, "value": v, "domain": d, "path": pa or "/", "secure": bool(se), "httpOnly": bool(ho), "expires": float(ex) if float(ex or 0) > 0 else -1}
            for d, pa, se, ex, n, v, ho in rows if d]


def login_step(lg, text):
    """One answer while adding a login: site, short name, how (buttons), then a login page + username + password, or cookies."""
    t = text.strip()
    again = lambda question: (want.update(login=lg), say(question))
    if lg["step"] == "host":
        if not (h := host_of(t if "://" in t else "https://" + t)) or " " in t:
            return again("That isn't a site address. Send it like example.com.")
        lg.update(host=h, step="label")
        return again("A short name for this login, e.g. work (letters, digits or -, up to 20).")
    if lg["step"] == "label":
        if not re.fullmatch(r"[a-z0-9-]{1,20}", t := t.lower()) or t == "public":
            return again("Letters, digits or -, up to 20, e.g. work.")
        lg.update(label=t, step="kind")
        want["login"] = lg
        return say("How does the assistant log in?", [button("Username and password", f"x:lpw:{lg['name']}"),
                                                      button("Cookies from my browser", f"x:lck:{lg['name']}")])
    if lg["step"] == "page":
        if not on_site(host_of(t), {"hosts": [lg["host"]]}) or not t.startswith("https://"):
            return again(f"Send the login page's full address on {lg['host']}, starting with https://.")
        lg.update(page=t, step="user")
        return again("The username:")
    if lg["step"] == "user":
        lg.update(user=text, step="password")  # as typed: spaces may belong to it
        return again("The password (deleted from this chat right away):")
    if lg["step"] == "password":
        entry = {"page": lg["page"], "user": lg["user"], "password": text}
    elif not (new := cookies_of(t)):
        if "more" in lg:  # not more cookies: adding is done
            return say("Use /extensions to turn things on or off; talk to your assistant in its own chat.")
        return again("No cookies in that. Paste the cookies.txt or JSON the extension gives, or send its file.")
    elif all(c["name"].startswith(TRACKERS) for c in new):
        return again(f"Only tracking cookies in that ({', '.join(sorted({c['name'] for c in new})[:4])}), no login. Export while logged in, "
                     "on the site's own tab (and then its sign-in site's), and send the file.")
    else:
        entry = {"cookies": lg.get("more", []) + new}
    if len(json.dumps(entry)) > 250000:  # it goes with every page read
        return again("Too many cookies: export only this site's (and its sign-in site's).")
    with sites_lock:
        service(lg["name"], logins={**logins(lg["name"]), lg["label"]: {"hosts": [lg["host"]], **entry}})
    drop_session(lg["name"], lg["label"])  # galshan starts again from what was just saved
    if on := sorted({c["domain"].lstrip(".") for c in entry.get("cookies", [])}):  # another site's cookies may follow
        want["login"] = {**lg, "more": entry["cookies"]}
    say(f"Login {lg['label']} saved for {lg['host']}" + (f" (cookies of {', '.join(on)})" if on else "") + ": the assistant can read its pages as you. /extensions, Web Browsing, removes it."
        + (" If it signs in on another site, paste that site's cookies now too." if on else "")
        + (" Telegram cuts pastes this long: if it doesn't work, send the file instead." if len(t) >= 4000 else ""))


def turn_off(name):
    inst(f"/stop/{name}", b"")
    say(f"{catalog()[name]['title']} is off.")


def bg(f, *args, **kw):
    """Installs take minutes: off the Telegram poller, and any failure ends with a way to retry."""
    def go():
        try:
            f(*args, **kw)
        except Exception as e:
            print(f"catalog: {e}")
            try:
                say("That didn't work. /extensions to try again.")
            except Exception:
                pass
    threading.Thread(target=go, daemon=True).start()


def poll(token, handle):
    offset = 0
    while True:
        try:
            for u in tg("getUpdates", token, offset=offset, timeout=50, allowed_updates=["message", "callback_query"]):
                offset = u["update_id"] + 1
                handle(u)
        except Exception as e:  # network blips, Telegram 5xx: log and retry
            print(f"telegram: {e}")
            time.sleep(5)


def private(u, files=False):
    m = u.get("message") or {}
    return (m, str(m["from"]["id"])) if (m.get("text") or files and m.get("document")) and m["chat"]["type"] == "private" else (None, None)


def on_ai(u):
    """Owner's private messages go to the inbox; anyone else learns their ID and nothing more."""
    m, sender = private(u)
    if not m:
        return
    if sender == OWNER:
        note("owner > ai", m["text"])
        inbox.put(m["text"])
    elif sender not in told and len(told) < 1000:
        told.add(sender)
        tg("sendMessage", chat_id=sender, text=f"Your Telegram ID is {sender}. Not allowed yet.")


def on_keeper(u):
    """Pairing (/start <code>, once), the catalog (/extensions, sign-in) and the owner's Allow/Deny taps. Ignores everyone else."""
    global OWNER
    if q := u.get("callback_query"):
        if str(q["from"]["id"]) != OWNER:
            return
        if q["data"].startswith("c:"):  # the chat list: tick, page, save
            bg(locked, tick, q["data"][2:], q["message"]["message_id"])
            return bg(tg, "answerCallbackQuery", KEEPER, callback_query_id=q["id"])
        if q["data"].startswith("h:"):  # one of a service's own actions
            _, name, i = q["data"].split(":")
            bg(run_action, name, int(i))
            return bg(tg, "answerCallbackQuery", KEEPER, callback_query_id=q["id"])
        if q["data"].startswith("s:"):  # a site in the Web Browsing menu
            bg(unsite, q["data"][2:], q["message"]["message_id"])
            return bg(tg, "answerCallbackQuery", KEEPER, callback_query_id=q["id"])
        if q["data"].startswith("x:"):  # catalog buttons: x:on|off|no|menu|link|chats|add|forget|login|lpw|lck:<name>; only the first tap counts, the buttons go away
            _, act, name = q["data"].split(":")
            if ok := q["message"]["message_id"] not in tapped:
                tapped.add(q["message"]["message_id"])
                if act != "no":
                    bg({"on": turn_on, "off": turn_off, "menu": menu, "link": ask_phone, "chats": lambda n: locked(chats, n), "add": add, "forget": forget, "site": ask_site,
                        "lpw": lambda n: login_kind(n, "password"), "lck": lambda n: login_kind(n, "cookies")}[act], name)
        else:  # Allow/Deny: <ask id>:<option>
            ask_id, _, i = q["data"].partition(":")
            if ok := asks.pop(ask_id, None):
                ok.put(int(i))
        try:  # record the choice in the chat; the buttons go away
            if ok:
                m = q["message"]
                chosen = next(b["text"] for row in m["reply_markup"]["inline_keyboard"] for b in row if b["callback_data"] == q["data"])
                tg("editMessageText", KEEPER, chat_id=OWNER, message_id=m["message_id"], text=f"{m['text']}\n→ {chosen}")
            tg("answerCallbackQuery", KEEPER, callback_query_id=q["id"], text="On it…" if ok else "too late")
        except Exception as e:
            print(f"telegram: {e}")
        return
    m, sender = private(u, files=True)
    if m:
        m.setdefault("text", "")  # a file: read only while adding a login
    if m and sender == OWNER:
        cookie_like = "document" in m or "\t" in m["text"] or m["text"].lstrip().startswith(("# Netscape", "[{"))
        if "more" in want.get("login", {}) and not cookie_like:
            want.pop("login")  # done adding cookies: this message is something else
        note("owner > keeper", m["text"].split()[0] if m["text"] == "/extensions" or m["text"].startswith("/start") else "(hidden)")  # what the owner pastes here may be a secret
        if m["text"] == "/extensions" or m["text"].startswith("/start"):
            want.clear()  # a command ends any wait for a token or code
            bg(extensions if m["text"] == "/extensions" else setup)
        elif "document" in m and not want.get("login"):
            bg(say, "Files are read only while adding a login.")
        elif want.pop("token", None):
            bg(tg, "deleteMessage", KEEPER, chat_id=OWNER, message_id=m["message_id"])  # don't keep the token in the chat
            bg(set_token, m["text"].strip())
        elif (lg := want.get("login")) and lg["step"] != "kind":
            if lg["step"] in ("password", "cookies"):
                bg(tg, "deleteMessage", KEEPER, chat_id=OWNER, message_id=m["message_id"])  # not kept in the chat
            if lg["step"] == "cookies" and "document" not in m:  # Telegram splits a long paste: its parts come within moments
                lg.setdefault("parts", []).append(m["text"])
                if len(lg["parts"]) == 1:
                    threading.Timer(3, lambda: want.get("login") is lg and (want.pop("login"), bg(login_step, lg, "\n".join(lg.pop("parts"))))).start()
            else:
                want.pop("login")  # here, not in the thread: the next message must not see it
                bg(lambda: login_step(lg, m["text"] or file_text(m["document"])))
        elif a := want.pop("action", None):  # an input an action asked for
            bg(run_action, *a[:2], {**a[2], a[3]: m["text"].strip()})
        elif name := want.pop("site", None):
            bg(add_site, name, m["text"])
        elif r := want.pop("rename", None):
            bg(rename_login, *r, m["text"])
        elif name := want.pop("copy", None):
            bg(add, name, m["text"])
        elif name := want.pop("phone", None):
            bg(link, name, m["text"].strip())
        elif "signin" in want and " " in m["text"].strip():
            bg(say, "That doesn't look like a code. Paste just the code, or /extensions to start over.")
        elif name := want.pop("signin", None):
            bg(turn_on, name, m["text"].strip())
        elif cookie_like:  # cookies, but no login is being added
            bg(tg, "deleteMessage", KEEPER, chat_id=OWNER, message_id=m["message_id"])
            bg(say, "Deleted: start with /extensions, Web Browsing, the site, Sign in, then send it.")
        else:
            bg(say, "Use /extensions to turn things on or off; talk to your assistant in its own chat.")
    elif m and not OWNER and m["text"] == f"/start {PAIR[0]}" and time.time() < PAIR[1]:
        with open(OWNER_FILE, "w") as f:
            f.write(sender)
        OWNER = sender
        say("Paired. Sign-ins, approvals and /extensions come here.")
        bg(setup)


def with_logins(name, body):
    """tools/list: the site field takes a login name, and the keeper's own logins tool names them. Fixed text: the
    assistant keeps a tool list for its whole session, so what changes is asked for when needed."""
    try:
        out = json.loads(body)
        for t in out["result"]["tools"]:
            if (f := t.get("inputSchema", {}).get("properties", {}).get("site")) is not None:
                f.pop("enum", None)
                f["description"] = "public, or one of the owner's logins (the logins tool lists them). A page on a login's site uses that login by itself."
        out["result"]["tools"].append({"name": "logins", "inputSchema": {"type": "object", "properties": {}},
                                       "description": "The owner's logins for web browsing now: each name and its sites (never what is in them)."})
        return json.dumps(out).encode()
    except (ValueError, KeyError, TypeError, AttributeError):
        return body


def logins_tool(name, body):
    """A call to the logins tool -> the keeper's answer (the logins now); anything else -> None."""
    try:
        if (req := json.loads(body)).get("method") != "tools/call" or req["params"]["name"] != "logins":
            return None
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    text = "\n".join(f"{k}: {', '.join(v['hosts'])}" for k, v in sorted(logins(name).items())) or "No logins yet: the owner adds them in the keeper bot (/extensions, Web Browsing)."
    return json.dumps({"jsonrpc": "2.0", "id": req.get("id"), "result": {"content": [{"type": "text", "text": text}]}}).encode()


class Base(BaseHTTPRequestHandler):
    def reply(self, code, body=b"", ctype=None):
        try:
            self.send_response(code)
            if ctype:
                self.send_header("Content-Type", ctype)
            self.end_headers()
            self.wfile.write(body)
        except OSError:  # the client hung up first
            pass


class Api(Base):
    """For the bot: GET /next waits for the owner's next message, POST /reply sends text to the owner only,
    GET /catalog lists what can be turned on, POST /offer suggests one to the owner (buttons here, not in the AI chat)."""
    def do_GET(self):
        if self.path.startswith("/mcp/"):
            return self.reply(405)  # no event stream: every answer comes with its request
        if self.path == "/health":
            return self.reply(200, b"ok\n")
        if self.path == "/catalog":
            try:
                return self.reply(200, json.dumps({n: {k: e[k] for k in ("title", "kind", "on", "mcp") if k in e}
                                                   for n, e in bot_catalog().items()}).encode())  # what the bot needs, no more
            except Exception:
                return self.reply(502)
        if self.path != "/next":
            return self.reply(404)
        try:
            self.reply(200, inbox.get(timeout=10).encode())
        except queue.Empty:
            self.reply(204)

    def do_POST(self):
        if self.path.startswith("/mcp/"):
            return self.mcp(self.path[5:])
        if self.path not in ("/reply", "/ask", "/offer"):
            return self.reply(404)
        if not OWNER:
            return self.reply(503)
        n = max(0, int(self.headers.get("Content-Length") or 0))  # the bot is untrusted
        text = self.rfile.read(min(n, 80000)).decode(errors="replace")[:20000]
        if self.path == "/ask":
            return self.ask(text)
        if self.path == "/offer":
            return self.offer(text.strip())
        try:
            for i in range(0, len(text), 2000):  # Telegram allows 4096 UTF-16 units; an emoji is 2
                if text[i:i + 2000].strip():  # Telegram refuses blank messages
                    tg("sendMessage", chat_id=OWNER, text=text[i:i + 2000])
        except Exception as e:
            print(f"telegram: {e}")
            return self.reply(502)
        self.reply(200)

    def mcp(self, name):
        """The assistant's MCP calls to a service, with the token only the keeper has: the chats the owner picked (its menu in /extensions)."""
        try:
            e = bot_catalog().get(name) or {}
            if not (e.get("mcp") and e["on"]):
                return self.reply(503)
            n = max(0, int(self.headers.get("Content-Length") or 0))
            body = self.rfile.read(min(n, 80000))
            if e.get("sites") and (own := logins_tool(name, body)):
                return self.reply(200, own, "application/json")
            ok, body = site_ok(name, body) if e.get("sites") else (True, body)  # with the login, if the call names one
            if ok is not True:
                text = {False: "The owner didn't allow this site.", None: "Busy asking the owner; try again in a minute."}.get(ok, ok)
                return self.reply(200, json.dumps({"jsonrpc": "2.0", "id": json.loads(body).get("id"), "result": {"isError": True, "content": [
                    {"type": "text", "text": text}]}}).encode(), "application/json")
            headers = {k: v for k in ("Content-Type", "Accept", "Mcp-Protocol-Version") if (v := self.headers.get(k))}
            req = urllib.request.Request(e["url"] + "/mcp", body, {
                **headers, "Authorization": f"Bearer {services().get(name, {}).get('keys', {}).get('ASSISTANT', '')}"})  # no token yet: refused
            with urllib.request.urlopen(req, timeout=300) as r:
                code, ctype, body = r.status, r.headers.get("Content-Type"), r.read()
            if e.get("sites") and b'"tools"' in body:
                body = with_logins(name, body)
        except urllib.error.HTTPError as err:
            code, ctype, body = err.code, err.headers.get("Content-Type"), err.read()
        except Exception:
            return self.reply(502)
        self.reply(code, body, ctype)

    def ask(self, body):
        """{title, options: [names]} -> buttons in the keeper chat -> {"choice": index, or null if no answer in time}."""
        try:
            req = json.loads(body)
            text = f'The bot asks: {flat(req["title"], 500)}'
            options = [str(o) for o in list(req["options"])[:6]]
        except Exception:
            return self.reply(400)
        if not options:
            return self.reply(400)
        if not slots.acquire(False):  # a looping bot must not hold threads or flood the owner
            return self.reply(429)
        try:  # stays under the bridge's 300 s fetch limit
            choice = choose(text, options)
        finally:
            slots.release()
        self.reply(200, json.dumps({"choice": choice}).encode())

    def offer(self, name):
        """One suggestion per entry per hour; the owner decides with a tap."""
        try:
            e = bot_catalog().get(name)
            if not e or e["on"] or time.time() - offered.get(name, 0) < 3600:
                return self.reply(409)
            offered[name] = time.time()
            say(f"Your assistant suggests turning on {e['title']}.", [button("Turn on", f"x:on:{name}"), button("No", f"x:no:{name}")])
        except Exception as e:
            offered.pop(name, None)
            print(f"catalog: {e}")
            return self.reply(502)
        self.reply(200)


class Proxy(Base):
    """HTTPS tunnel (CONNECT) to the allowed hosts only."""
    def do_CONNECT(self):
        host, _, port = self.path.rpartition(":")
        if host not in ALLOW or port != "443":
            print(f"proxy: blocked {self.path}")
            return self.reply(403)
        try:
            up = socket.create_connection((host, 443), timeout=10)
        except OSError:
            return self.reply(502)
        with up:
            up.settimeout(None)
            self.reply(200)
            ends = {self.connection: up, up: self.connection}
            try:
                while (ready := select.select(list(ends), [], [], 300)[0]):
                    for s in ready:
                        if not (data := s.recv(65536)):
                            return
                        ends[s].sendall(data)
            except OSError:  # either side reset
                pass


if TOKEN:
    threading.Thread(target=poll, args=(TOKEN, on_ai), daemon=True).start()
threading.Thread(target=poll, args=(KEEPER, on_keeper), daemon=True).start()
if not OWNER:
    try:
        name = tg("getMe", KEEPER)["username"]
    except Exception:
        name = "<keeper bot>"
    print(f"pair (once, 10 minutes; restart the keeper for a new link): https://t.me/{name}?start={PAIR[0]}")
else:  # after a restart, ask only for what is missing
    bg(setup)
BOT_SIDE = socket.gethostbyname("keeper-bot-side")  # the api and proxy listen on the AI bot's network only, not the services'
threading.Thread(target=ThreadingHTTPServer((BOT_SIDE, 3128), Proxy).serve_forever, daemon=True).start()
print("keeper up: api :8080, proxy :3128")
ThreadingHTTPServer((BOT_SIDE, 8080), Api).serve_forever()
