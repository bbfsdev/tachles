"""Keeper: no AI, holds the keys. Runs both Telegram bots (AI chat; keeper: pairing, catalog, Allow/Deny), the bot's inbox and its egress proxy."""
import base64
import collections
import contextlib
import functools
import hashlib
import ipaddress
import json
import math
import os
import queue
import re
import secrets
import select
import shutil
import socket
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import files
import lock
import mail
from mail import Refused
from pages import Pages

os.umask(0o077)  # the owner and token files: keeper only
MAIL = Pages(os.environ.get("MAILBOX", "/home/keeper/mailbox.db"))  # the assistant's sessions and their messages, recipes, timers, events and pages

KEEPER = os.environ["TG_KEEPER_TOKEN"]  # the only token at install; the keeper guides creating the AI bot
AI_FILE = "/home/keeper/ai_token"  # written when the owner pastes the AI bot's token here
TOKEN = os.environ.get("TG_AI_TOKEN") or (open(AI_FILE).read().strip() if os.path.exists(AI_FILE) else "")
OWNER_FILE = "/home/keeper/owner"  # written by pairing
OWNER = os.environ.get("TG_OWNER_ID") or (open(OWNER_FILE).read().strip() if os.path.exists(OWNER_FILE) else "")
PAIR = [secrets.token_urlsafe(9), time.time() + 600, 0]  # one-time code, 10 minutes; wrong tries so far (at WRONG_MOST it closes)
WRONG_MOST = 5
ALLOW = set(os.environ.get("ALLOW_HOSTS", "api.anthropic.com,platform.claude.com").replace(" ", "").split(","))


class Inbox:
    """The owner's words to the main chat, on disk until its session takes them."""
    def put(self, text):
        MAIL.run("INSERT INTO inbox (text) VALUES (?)", text)

    def empty(self):
        return not MAIL.row("SELECT 1 FROM inbox")

    def get(self, timeout=0):
        end = time.time() + timeout
        while True:
            with MAIL.together():
                if r := MAIL.row("SELECT * FROM inbox ORDER BY id"):
                    MAIL.run("DELETE FROM inbox WHERE id = ?", r["id"])
                    return r["text"]
            if time.time() >= end:
                raise queue.Empty
            time.sleep(0.05)


inbox = Inbox()
calls = {}  # a session's call of a service's tool, while it runs: its key -> (service, session, the files it names)
last_next, taking = {}, threading.Lock()  # session -> its newest GET /next, the only one that may take a message
told = set()  # strangers already told their ID
TEXT_MAX = 50_000  # characters, what a question shows in full
asks = {}  # open Allow/Deny questions: id -> Queue(1); a tap or the timeout pops it, the first one wins
svc_slots, svc_quiet = {}, {}  # open questions: one per service, three per session of the assistant; (path, service) -> until when it is refused: no answer 10 minutes, an offer 1
svc_asked = {}  # service -> when it asked the question that got no answer
svc_denied = {}  # (service, what about) -> when the owner tapped its Deny: for an hour, or until they write, not asked again
spoke = {}  # session -> when the owner last wrote to it
in_claude = {}  # ... in claude.ai, if that was the last: its answers then don't ring in Telegram
held_back = {}  # session open in claude.ai -> since when the owner's words from Telegram wait for it; told: never
WROTE = "wrote"  # instead of a tap: the owner wrote to the session that waits for it
INSTALLER = "http://installer:8081"
TG = os.environ.get("TG_API", "https://api.telegram.org")  # a stand-in in end-to-end runs (e2e/)
want = {}  # what the keeper waits for from the owner: token, passphrase, signin, copy, or an action's input
offered = {}  # catalog name -> when the bot last offered it
handlers = {}  # service -> {button name: action}, as its last menu showed them (its features path, with the admin key)
menus = {}  # short id -> (service, button name, preset inputs): the buttons a service's answer offered (next.actions)
OFFERS = "/home/keeper/offers.json"  # the last 100 of them from /offer: a question may be answered days later, after a restart

def offers():
    return json.load(open(OFFERS)) if os.path.exists(OFFERS) else {}


menus.update(offers())
tapped = set()  # catalog messages already answered
SERVICES = "/home/keeper/services.json"  # per catalog entry: its generated keys (the assistant's token among them)
services_lock = threading.Lock()
picker, picker_lock = {}, threading.Lock()  # the open tick list: q, items, on (ticked ids), done, page, msg; one tap at a time


def note(who, text):
    """TRANSCRIPT=1 (dev only): both chats with the owner, to a file in the keeper's volume. Pasted tokens and codes are hidden."""
    if os.environ.get("TRANSCRIPT"):
        with open("/home/keeper/transcript.txt", "a") as f:
            f.write(f"{time.strftime('%m-%d %H:%M:%S')} {who}: {text}\n")


POSE = re.compile(r"^(?:[\W_]*(?:keeper\b|[🔒🔐🔏]))+[\W_]*", re.I)  # the assistant's text may not start like the keeper's (look-alikes aside: only a 🔒 message with buttons is the keeper's)


was_main = set()  # topics the main chat had: what is still on its way there goes outside topics


def form(params, f, field="document"):
    """A file with its fields, as Telegram takes it -> body, content type."""
    b, name = secrets.token_hex(16), re.sub(r'[\r\n"\\]', "_", f["name"])
    body = "".join(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{json.dumps(v) if isinstance(v, dict) else v}\r\n' for k, v in params.items())
    body += f'--{b}\r\nContent-Disposition: form-data; name="{field}"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'
    return body.encode() + f["data"] + f"\r\n--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"


def tg(method, token=None, file=None, **params):
    if method in ("sendMessage", "editMessageText") and params.get("chat_id") == OWNER:
        note("keeper" if token == KEEPER else "ai", params["text"])
    body, ctype = form(params, file, method[4:].lower()) if file else (json.dumps(params).encode(), "application/json")
    req = urllib.request.Request(f"{TG}/bot{token or TOKEN}/{method}", body, {"Content-Type": ctype})
    for wait in (2, 5, None):  # Telegram busy (429, 5xx): again, so a message or a question isn't lost (twice after a 5xx is possible, and better)
        try:
            with urllib.request.urlopen(req, timeout=120 if file else 60) as r:
                return json.load(r)["result"]
        except urllib.error.HTTPError as e:
            if e.code == 400 and params.get("message_thread_id") and re.search(b"thread not found|TOPIC_ID_INVALID", e.read()):  # sending there, changing it
                if MAIL.topic_gone(t := params.pop("message_thread_id")):  # deleted some other way: the task can get a new one
                    was_main.add(t)
                if t in was_main:
                    return tg(method, token, file, **params)
            if wait is None or not method.startswith("send") or e.code != 429 and e.code < 500:  # only messages are worth waiting for
                raise
            try:
                wait = json.load(e)["parameters"]["retry_after"]
            except Exception:  # it didn't say how long
                pass
            if wait > 30:  # an open question must end before its asker gives up on it
                raise
            time.sleep(wait)
        except OSError as e:  # the connection dropped: again; not after a timeout (long enough), polling (goes on by itself) or a new topic (there could be two)
            if wait is None or method in ("getUpdates", "createForumTopic") or isinstance(getattr(e, "reason", e), socket.timeout):
                raise
            time.sleep(wait)


def flat(s, n):
    """One line: the AI's text can't fake a "→ ..." result line."""
    return " ".join(str(s).split())[:n]


def quoted(s):
    """The asker's words, quoted: the keeper vouches for the buttons, not them."""
    s = flat(s, None)
    cut = f" (cut: {len(s) - 500} more characters)" if len(s) > 500 else ""
    return f"«{s[:500].translate({0xAB: None, 0xBB: None})}»{cut}"


def hidden(s, i):
    """A character the owner wouldn't see (words could hide in them); an emoji's own joiners are fine."""
    c, around = s[i], [unicodedata.category(x) for x in (s[i - 1:i] or " ") + (s[i + 1:i + 2] or " ")]
    if c == "\ufe0f":
        return around[0] != "So" and s[i + 1:i + 2] != "\u20e3"
    if c == "\u200d":
        return not (around[0] in ("So", "Sk") or s[i - 1:i] == "\ufe0f") or around[1] != "So"
    return not c.isprintable() or c in "\u034f\u115f\u1160\u17b4\u17b5\u2800\u2d7f\u3164\uffa0\ufffc\U00016fe4\U0001d159" or "\ufe00" <= c <= "\ufe0e" or "\u180b" <= c <= "\u180f" or "\U000e0100" <= c <= "\U000e01ef"


def seen(s, signs=""):
    """Every hidden character written out, and those of signs, which stand for something themselves."""
    return "".join(f"⟨U+{ord(c):04X}⟩" if c != "\n" and (c in signs or hidden(s, i)) else c for i, c in enumerate(s))


def whole(text, name, head):
    """All of a text the owner decides about, exactly -> what to write under head, and a file when that is too long for a message.
    Each line is marked, so none can look like the keeper's; spaces that could go unnoticed (at a line's end, a long run) are ␣, a tab is ⇥."""
    lines = "⇥".join(seen(part, "⟨␣⇥") for part in text.split("\t"))
    lines = re.sub(r" +$|(?<=\S) {8,}| {40,}", lambda m: "␣" * len(m[0]), lines, flags=re.M)
    words = "".join(f"│ {line}\n" for line in lines.split("\n"))
    if len((head + words).encode("utf-16-le")) > 2 * 3500:  # Telegram's messages end at 4096 units
        return f"All of its text is in the file above ({len(text)} characters).", {"name": name, "data": words.encode("utf-8-sig")}  # sig: phones then read any language right
    return words, None


def say(text, rows=None, **more):
    return tg("sendMessage", KEEPER, chat_id=OWNER, text=text, link_preview_options={"is_disabled": True},
       **({"reply_markup": {"inline_keyboard": rows}} if rows else {}), **more)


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


def service(name, keys=(), **change):
    """Change one entry's record, creating the keys it lists that it lacks; written whole, then renamed into place."""
    with services_lock:
        s = services()
        e = s.setdefault(name, {})
        e.update(change)
        for k in keys:
            e.setdefault("keys", {}).setdefault(k, secrets.token_urlsafe(32))
        save(s)
        return e


def service_of(key):
    """Which service has this ADMIN_TOKEN?"""
    return next((n for n, s in services().items() if key and secrets.compare_digest(key, s.get("keys", {}).get("ADMIN_TOKEN", "").encode())), None)


def save(s):
    with open(SERVICES + ".tmp", "w") as f:
        json.dump(s, f)
    os.replace(SERVICES + ".tmp", SERVICES)


def drop_web_data():
    """Websites, logins and WhatsApp's chat choice were the keeper's before the services kept them: none stay here."""
    s = services()
    if any([e.pop(k, None) is not None for e in s.values() for k in ("sites", "logins", "chats")]):
        save(s)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # a 3xx is an error: a service can't send the keeper, and its key, anywhere else


plain = urllib.request.build_opener(NoRedirect).open  # for every call to a service


def zone():
    """The owner's time zone (/timezone), for services that show times: X-Zone"""
    return getattr(MAIL, "zone", None) or os.environ.get("TZ") or "UTC"


def gw(name, path, body=None, method=None, timeout=120, read=json.load):
    """A service's admin API, with the key only the keeper has. Retries while it starts."""
    if not path.startswith("/"):  # the path may come from the service: it must not name another host
        raise ValueError(f"bad path {path[:50]!r}")
    req = urllib.request.Request(bot_catalog()[name]["url"] + path, None if body is None else json.dumps(body).encode(), method=method, headers={
        "Authorization": f"Bearer {services()[name]['keys']['ADMIN_TOKEN']}", "Content-Type": "application/json", "X-Zone": zone()})
    def go():
        with plain(req, timeout=timeout) as r:
            return read(r)
    return starting(go)


def starting(f):
    """f(), again while the service isn't listening yet (it starts or restarts): only when nothing reached it, so a
    call it may have acted on is never sent twice (a dropped connection, a refusal or a hang is not retried)."""
    for i in range(10):
        try:
            return f()
        except OSError as err:
            if i == 9 or not isinstance(getattr(err, "reason", err), (ConnectionRefusedError, socket.gaierror)):
                raise
            time.sleep(3)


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
    for n, e in cat.items():  # an update gave a running assistant a key it wasn't started with: without it, it can't get the owner's messages
        if e["on"] and e["kind"] == "assistant" and set(e.get("keys", [])) - set(services().get(n, {}).get("started", [])):
            return turn_on(n)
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
    """One service's settings: its own actions, another account, turn it off."""
    e, rows = catalog()[name], [button("Turn off", f"x:off:{name}")]
    rows = actions(name, e["features"]) + rows if e.get("features") else rows
    rows += [button("Add another account", f"x:add:{name.partition('-')[0]}")] if e.get("copies") else []
    say(e["title"], rows)


def actions(name, path):
    """The service's own list of what the owner can do: a button each, so a new one needs no change here."""
    try:
        hs = {}
        for f in gw(name, path, timeout=10)["features"][:50]:
            hs.setdefault(cut(f["name"]), f)  # a button finds its action by name; the first one wins
        handlers[name] = hs  # whole, never half-read: a tap may come meanwhile
        return [act_button(name, f) for f in hs.values() if f.get("x-menu", True)]  # x-menu false: only through an answer's buttons
    except Exception as e:  # not answering, or a list it can't read: the menu still opens, Turn off with it
        print(f"{name} actions: {e}")
        return []


def menu_button(name, x):
    """A button a service's answer offers: one of its listed actions, some inputs already given (kept here under a short id)."""
    args = x["args"] if isinstance(x.get("args"), dict) else {}  # the same button again keeps its id: paging doesn't pile up
    k = hashlib.sha256(json.dumps([name, x["name"], args], sort_keys=True, default=str).encode()).hexdigest()[:12]
    menus[k] = (name, cut(str(x["name"])), args)
    return button(str(x.get("title") or x["name"])[:60], f"m:{k}")


def act_button(name, f):
    return button(f.get("title") or f["name"], f"h:{name}:{cut(f['name'])}")


def cut(s):
    """An action's name as a button carries it: Telegram's button data is 64 bytes at most."""
    return s.encode()[:30].decode(errors="ignore")


def shown(x):
    """Any JSON answer as text: a list one line each, an object "key: value · ..."."""
    if isinstance(x, list):
        return "\n".join(map(shown, x)) or "(none)"
    if isinstance(x, dict):
        return " · ".join(f"{k}: {v if isinstance(v, (str, int, float, bool)) or v is None else json.dumps(v, ensure_ascii=False)}" for k, v in x.items())
    return str(x)


def public(host):
    """Its address on the internet (the first, IPv4); never one of a network around here, whatever its name says."""
    ips = [i[4][0] for i in socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)]
    if not all(ipaddress.ip_address(i).is_global for i in ips):
        raise OSError("not public")
    return ips[0]


def address(text):
    """What the owner typed as a service's address -> it, tidy, and its host."""
    u = urllib.parse.urlsplit(text if "://" in text else f"https://{text}")
    host = u.hostname or ""
    if (not re.fullmatch(r"[!-~]+", text) or u.scheme != "https" or u.port not in (None, 443) or "@" in u.netloc or u.query or u.fragment
            or not re.fullmatch(r"([a-z0-9-]+\.)+[a-z][a-z0-9-]*", host)):
        raise ValueError
    public(host)
    return f"https://{host}{u.path.rstrip('/')}", host


def machine(to):
    """The address of a computer the owner named (host:port), also one of their own network or this one; never a container next to the keeper."""
    host, port = to.split(":")
    ips = [i[4][0] for i in socket.getaddrinfo(host, int(port), socket.AF_INET, socket.SOCK_STREAM)]
    with open("/proc/net/route") as f:
        rows = [[ipaddress.ip_address(int(x, 16).to_bytes(4, "little")) for x in (r[1], r[7], r[2])] for r in map(str.split, list(f)[1:])]
    gateways, nets = [g for net, _, g in rows if int(g)], [ipaddress.ip_network(f"{net}/{mask}") for net, mask, g in rows if not int(g)]
    for ip in map(ipaddress.ip_address, ips):
        if ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified or ip not in gateways and any(ip in n for n in nets):
            raise OSError("not a computer of the owner's")
    return ips[0]


def ssh_address(text):
    """What the owner typed as a computer's address -> it as host:port, twice as address() does."""
    m = re.fullmatch(r"([a-z0-9-]+(?:\.[a-z0-9-]+)*)(?::([0-9]{1,5}))?", text.lower())
    if not m or not 0 < int(m[2] or 22) < 65536:
        raise ValueError
    to = f"{m[1]}:{int(m[2] or 22)}"
    machine(to)
    return to, to


opening = []  # (service, host) the owner typed, while the action that got it runs


def why(err):
    """What a service's refusal says."""
    try:
        out = json.loads(err.read() or b"{}")
        return out.get("error") or out.get("next", {}).get("text") or f"HTTP {err.code}"
    except (ValueError, AttributeError):  # not a JSON object: an HTML error page
        return f"HTTP {err.code}"


def run_action(name, f, args=None, asked=False, host=None):
    """A tap on one: ask each input it needs in the chat (text, a secret, a file, buttons or a tick list), "Sure?" if it
    changes something without asking anything, then show its answer; an answer's "next" says what to do then. host: the owner typed it
    for an "x-host" input; it is opened for this service while the action runs, and then, unless that fails, in place of the one before."""
    args, title = args or {}, f.get("title") or f["name"]
    if f["method"] == "GET" and any(p.get("x-secret") or p.get("x-file") for p in f.get("input", {}).get("properties", {}).values()):
        return say(f"{title}: the service asks for a secret in a GET; not done.")  # it would go in the address, and so in logs
    if todo := [k for k in f.get("input", {}).get("required", []) if k not in args]:
        k, p = todo[0], f["input"]["properties"].get(todo[0], {})
        q, more = f"{title}: {(p.get('description') or k).rstrip('?.')}?", lambda v: run_action(name, f, {**args, k: v}, True, host)
        if "enum" in p:
            return say(f"{title}: not done.") if (c := choose(q, [str(o) for o in p["enum"]])) is None else more(p["enum"][c])
        hide = "file" if p.get("x-file") else "secret" if p.get("x-secret") else ""
        if "x-options" in p:
            try:
                items = gw(name, p["x-options"])
            except urllib.error.HTTPError as err:  # e.g. locked
                return say(f"{title}: {why(err)}"[:4000])
            return locked(ticks, q, items, more)
        if p.get("x-host"):
            e = bot_catalog()[name]
            if (ssh := p["x-host"] == "ssh") and not e.get("ssh"):
                return say(f"{title}: its catalog entry doesn't say it uses SSH; not done.")
            q = f"{seen(q)}\nThe address you type is opened for {e['title']}, and no other." + (
                " A name or an IPv4 address, also in your own network; port 22, or add another as :2222." if ssh else "")
        for w in [w for w in want if w != "passphrase"]:  # a slow action may ask only now: what is typed is still the new passphrase
            want.pop(w, None)
        want["action"] = {"name": name, "f": f, "args": args, "key": k, "hide": hide, "host": host}
        return say(q + {"file": " Send the file; it is deleted from this chat right away.", "secret": " It is deleted from this chat right away."}.get(hide, ""))
    which = f" ({', '.join(map(str, args.values()))[:200]})" if args else ""  # a menu button's preset inputs, e.g. the website
    if f["method"] != "GET" and not asked and not f.get("x-asked") and choose(f"{title}{which}: {f.get('summary', '')}. Sure?", ["Yes", "No"]) != 0:
        return say(f"{title}: not done.")
    opening.append((name, host))
    try:
        get = f["method"] == "GET"  # a GET's inputs go in the address
        out = gw(name, f["path"] + (f"?{urllib.parse.urlencode(args, doseq=True)}" if get and args else ""), None if get else args, method=f["method"], timeout=300)  # a first link can take minutes
        if host:
            service(name, host=host)
    except urllib.error.HTTPError as err:
        out = why(err)
    finally:
        opening.remove((name, host))
    nxt = out.pop("next", None) if isinstance(out, dict) else None
    nxt = nxt if isinstance(nxt, dict) else {}
    a = nxt.get("action") or {}
    pre = a["args"] if isinstance(a.get("args"), dict) else {}  # its inputs already known aren't asked
    ask = [k for k in a.get("input", {}).get("required", []) if k not in pre]  # only one that still asks the owner is run: a service can't loop it
    b = None if ask else handlers.get(name, {}).get(cut(a.get("name", "")))  # else a button, for one of its listed actions
    if len(menus) > 2000:
        menus.clear()  # old buttons then say it didn't work
        menus.update(offers())
    # a button for the next action, its given inputs kept; and the answer's buttons
    rows = ([menu_button(name, {**b, "args": pre}) if pre else act_button(name, b)] if b else []) + [menu_button(name, x) for x in (nxt.get("actions") or [])[:20]
                                                   if isinstance(x, dict) and cut(str(x.get("name", ""))) in handlers.get(name, {})]
    head = "" if asked and nxt.get("text") else f"{title}:\n"  # after the owner's answer, a title reads as the question again
    say(f"{head}{nxt.get('text') or shown(out)}"[:4000], rows)
    if cut(f["name"]) == cut(bot_catalog().get(name, {}).get("watch") or ""):
        watched[name] = b and nxt.get("text")  # just shown: the watch doesn't repeat it
    if ask:
        run_action(name, a, pre)


def tap_action(name, i, args=None):
    want.clear()  # another tap ends a wait for a file or answer
    name in handlers or actions(name, catalog()[name]["features"])  # after a restart its list is read again, slowly: what is waited for since stays
    run_action(name, handlers[name][i], args)  # a gone button: KeyError, said as didn't work


WATCH, watched = int(os.environ.get("WATCH_SECONDS", "600")), {}
TICK = 15  # seconds between looks at the timers


def watch_once():
    """Each service's `watch` action (a GET, e.g. status): when its answer needs the owner (it offers an action), they're
    told once, with that action's button. A service can't message the owner by itself; this is how a lost link is noticed."""
    for name, e in catalog().items():
        try:
            if not (e.get("on") and e.get("watch") and actions(name, e["features"])):
                continue
            if (f := handlers[name].get(cut(e["watch"]))) and f["method"] == "GET":
                nxt = gw(name, f["path"], timeout=300).get("next") or {}
                b = handlers[name].get(cut((nxt.get("action") or {}).get("name", "")))
                if b and watched.get(name) != nxt.get("text"):
                    say(f"{e['title']}: {nxt.get('text') or b.get('title') or b['name']}"[:4000], [act_button(name, b)])
                watched[name] = b and nxt.get("text")
        except Exception as ex:
            print(f"{name} watch: {ex}")


def watch():
    while not time.sleep(WATCH):
        try:
            OWNER and watch_once()
        except Exception as ex:  # the installer didn't answer: next time
            print(f"watch: {ex}")
        try:
            MAIL.clean()
        except Exception as ex:
            print(f"mailbox: {ex}")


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
    say(f"Starting {e['title']}…" + (" The first time takes a few minutes." if "started" not in services().get(name, {}) else ""))
    keys = service(name, e.get("keys", [])).get("keys", {})
    lent = {k: service(n, ["USER_TOKEN"])["keys"]["USER_TOKEN"] for k, n in e.get("uses", {}).items()}  # of the services it uses, on or not
    if link := inst(f"/start/{name}", json.dumps({**{k: keys[k] for k in e.get("keys", [])}, **lent}).encode()):  # it needs a sign-in first
        want["signin"] = name
        return say(f"Sign in to {e['title']}: {link}\nThen paste the code you get here.")
    service(name, started=e.get("keys", []))
    cached[0] = 0  # a new copy: the bot's catalog and the service calls see it now
    say(f"{e['title']} is ready. Open @{username(TOKEN)} and say hi." if e["kind"] == "assistant" else f"{e['title']} is on.")
    bg(lambda: [turn_on(n) for n in e.get("uses", {}).values() if "started" not in services()[n]])  # the first time only: turned off by the owner, it stays off
    if (first := e.get("first")) and e.get("features"):  # what to do right away, e.g. link it: the service's own action, once it answers
        for _ in range(6):  # each try waits up to 30 s for a starting service
            if actions(name, e["features"]) and cut(first) in handlers[name]:
                run_action(name, handlers[name][cut(first)]); break
            time.sleep(3)
        else:
            say(f"{e['title']}: its settings are in /extensions.")
    if e["kind"] == "assistant":  # what comes with the assistant, the first time
        bg(lambda: [turn_on(n) for n, x in catalog().items() if x.get("with_assistant") and n not in services()])  # one after another: one sign-in at a time


def ticks(q, items, done):
    """A tick list: items [{id, name, on}], 10 per page -> done(the ticked ids, or "*": all, new ones too)."""
    if not items:
        return say(f"{q} Nothing to choose from yet: try again in a few minutes.")
    picker.clear()
    picker.update(q=q, items=items, done=done, on={x["id"] for x in items if x.get("on")})
    draw(0)


def draw(page, msg=None):
    picker["page"], cs = page, picker["items"][page * 10:page * 10 + 10]
    rows = [button(("☑ " if c["id"] in picker["on"] else "☐ ") + flat(c.get("name") or c["id"].split("@")[0], 40), f"c:{page * 10 + i}")
            for i, c in enumerate(cs)]
    nav = [{"text": t, "callback_data": f"c:p{p}"} for t, p, ok in (("◀", page - 1, page), ("▶", page + 1, len(picker["items"]) > page * 10 + 10)) if ok]
    rows += [nav] if nav else []
    rows += [button("All, new ones too", "c:all"), button(f"Only the ticked ({len(picker['on'])})", "c:save")]
    if msg:
        return tg("editMessageReplyMarkup", KEEPER, chat_id=OWNER, message_id=msg, reply_markup={"inline_keyboard": rows})
    picker["msg"] = say(f"{picker['q']} Tap to tick, then save.", rows)["message_id"]


def locked(f, *args):
    """The chat list changes one tap at a time."""
    with picker_lock:
        return f(*args)


def tick(arg, msg):
    if picker.get("msg") != msg:
        return say("That list is old: /extensions for a new one.")
    if arg in ("save", "all"):
        chosen, done = "*" if arg == "all" else sorted(picker["on"]), picker["done"]
        tg("editMessageReplyMarkup", KEEPER, chat_id=OWNER, message_id=msg, reply_markup={"inline_keyboard": []})  # done says how it went
        picker.clear()
        return bg(done, chosen)  # outside the lock: it may ask more
    if arg.startswith("p"):
        return draw(int(arg[1:]), msg)
    picker["on"] ^= {picker["items"][int(arg)]["id"]}
    draw(picker["page"], msg)


TAIL = "\nTap a button. Anything you type here goes to your assistant."


def post(text, rows, ai=False, file=None, shown=(), **where):
    """Buttons in the keeper chat, or (ai: what the assistant started) in the assistant's own chat, marked 🔒: there too
    only the keeper sends buttons and gets the taps -> (the bot that sent it, its text, the message)."""
    def under(token, **where):  # the question is a reply to its file: no other file, e.g. the assistant's, can pass for it
        for f, what in (*((f, "a file") for f in shown), (file, "all of the text")):
            if f:
                where["reply_parameters"] = {"message_id": tg("sendDocument", token, file=f, chat_id=OWNER, caption=f"🔒 Keeper: {what} asked about below.", **where)["message_id"]}
        return where
    if ai and TOKEN:
        try:  # the buttons, which the assistant can't send, are what is the keeper's
            return TOKEN, f"🔒 Keeper: {text}{TAIL}", keeper_says(text + TAIL, rows, **under(TOKEN, **(where or thread("main"))))
        except Exception as e:  # e.g. the owner never opened the assistant's chat: the keeper chat then
            print(f"telegram: {e}")
    return KEEPER, text, say(text, rows, **under(KEEPER))


def choose(text, options, wait=230, ai=False, asker=(None, None), **where):
    """A question with buttons (post) -> the index tapped, None if no answer in time, or WROTE (both = no)."""
    ask_id, choice = secrets.token_hex(4), None
    asks[ask_id] = answer = queue.Queue(1)
    answer.until = deadline = time.time() + wait
    answer.service, answer.me = asker
    try:  # a send that timed out but arrived leaves both chats asking: the first tap wins, the other says too late
        tok, t, msg = post(text, [button(flat(o, 40) or str(i + 1), f"{ask_id}:{i}") for i, o in enumerate(options)], ai, **where)
        try:
            choice = answer.get(timeout=max(0, deadline - time.time()))
        except queue.Empty:
            if not asks.pop(ask_id, None):  # a tap won at this very moment
                choice = answer.get(timeout=5)
        if choice in (None, WROTE):
            tg("editMessageText", tok, chat_id=OWNER, message_id=msg["message_id"], text=f"{t.removesuffix(TAIL)}\n→ {'you wrote instead (not done)' if choice else 'no answer, not done. To be asked again, write to your assistant.' if ai else 'no answer (denied)'}")
    except Exception as e:
        print(f"telegram: {e}")
    finally:
        asks.pop(ask_id, None)
    return choice


# --- the owner's answers: each one recorded; "allow this for a while" after a few yeses (owner, 01-02)

APPROVALS = os.path.join(os.path.dirname(os.environ.get("MAILBOX", "/home/keeper/mailbox.db")), "approvals.jsonl")
BULK_AFTER, BULK_MIN, KEEP_DAYS = int(os.environ.get("BULK_AFTER", "3")), int(os.environ.get("BULK_MINUTES", "10")), 90
call_tool = {}  # a running call (its X-Call) -> the tool it calls
call_args = {}  # ... -> a hash of its arguments: a yes given in claude.ai is for that same call only
in_session = {}  # token -> a question of a service asked in claude.ai, by the session itself (owner, 01-02: internal ones there)
bulk_yes, bulk_open, bulk_lock = {}, {}, threading.RLock()  # (service, session, tool) -> times of recent yeses; -> an open window


def record(**e):
    """One question and its answer, for statistics: titles only, never what a mail or file says."""
    with bulk_lock, contextlib.suppress(OSError):
        with open(APPROVALS, "a") as f:
            f.write(json.dumps({"t": int(time.time()), **e}, ensure_ascii=False) + "\n")


def trim_record():
    with bulk_lock, contextlib.suppress(OSError):
        old = time.time() - KEEP_DAYS * 86400
        with open(APPROVALS) as f:
            keep = [l for l in f if l.strip() and json.loads(l).get("t", 0) > old]
        with open(APPROVALS + ".new", "w") as f:
            f.writelines(keep)
        os.replace(APPROVALS + ".new", APPROVALS)


def approvals(text=""):
    """/approvals [days]: what was asked and how it was answered, and the standing approvals; /approvals forget N"""
    if m := re.search(r"forget\s+(\d+)", text):
        gone = rule_forget(int(m[1]))
        return say(f"Removed: {gone['service']} {KIND_WORDS.get(gone['kind'], gone['kind'])}" + (f" in «{gone['name']}»" if gone["folder"] else "") + ". It asks again." if gone else "No such standing approval: /approvals lists them.")
    if rs := rules():
        say("Standing approvals (from any session):\n" + "\n".join(f"{i}. {r['service']}: {KIND_WORDS.get(r['kind'], r['kind'])}" + (f" in «{r['name']}»" if r["folder"] else "") for i, r in enumerate(rs, 1)) + "\nTo remove one: /approvals forget <number>")
    days = int(m[1]) if (m := re.search(r"(\d{1,3})", text)) else 7
    since, rows = time.time() - days * 86400, []
    with bulk_lock, contextlib.suppress(OSError, ValueError):
        with open(APPROVALS) as f:
            rows = [r for l in f if l.strip() and (r := json.loads(l))["t"] > since]
    if not rows:
        return say(f"No questions in the last {days} days.")
    count = lambda key: sorted(collections.Counter(key(r) for r in rows).items(), key=lambda x: -x[1])
    lines = [f"Questions in the last {days} days: {len(rows)}",
             "Answers: " + ", ".join(f"{k} {n}" for k, n in count(lambda r: r["answer"])),
             "From: " + ", ".join(f"{k} {n}" for k, n in count(lambda r: r["source"])[:8]),
             "Sessions: " + ", ".join(f"{k} {n}" for k, n in count(lambda r: r.get("session") or "?")[:8]),
             "Most asked: " + "; ".join(f"{k} ({n})" for k, n in count(lambda r: f"{r['source']} {r.get('tool') or ''}".strip())[:8])]
    if answered := [r["secs"] for r in rows if r["answer"] in ("yes", "no", "other")]:
        lines.append(f"Answered in {sorted(answered)[len(answered) // 2]} s (median)")
    say("\n".join(lines))


def bulk_key(service, me, call):
    return service, me, call_tool.get(call)


def bulk_window(key):
    with bulk_lock:
        w = bulk_open.get(key)
        return w if w and time.time() < w["until"] else None


def there(me):
    """The owner is in claude.ai with this session now: their last words came from there"""
    with contextlib.suppress(Exception):
        return bool(me) and time.time() - in_claude.get(me, 0) < 1800 and bool(MAIL.at(me)["app"])
    return False


def ask_there(key, args, title, body, more, offers=()):
    """A service's question while the owner is in claude.ai: the session asks them with its own buttons, tells the keeper the
    answer with approve, and calls again, the same; the keeper then says yes to the service. Trusts the assistant to pass the
    owner's answer on: the owner chose it for all questions (01-02), also what leaves their hands."""
    q = json.loads(body)
    token = secrets.token_hex(6)
    with bulk_lock:
        for t, v in list(in_session.items()):
            if v["until"] < time.time():
                in_session.pop(t, None)
        in_session[token] = {"key": key, "args": args, "until": time.time() + 600, "yes": False, "more": more, "offers": list(offers), "title": flat(str(q.get("title", "")), None)[:120], "t": time.time()}
    what = f"{q.get('title', '')}\n{q.get('text', '')}"[:5000]
    first, rest = (lambda o: (flat(str(o[0]), 30) if o else "Yes", [flat(str(x), 30) for x in o[1:]] or ["No"]))(q.get("options") or [])
    options = [first, *[f"{first}, and the same for {BULK_MIN} min"] * bool(more), *[o[0] for o in offers], *rest]
    return {"refused": "session", "say": f"Not done yet: the owner is in claude.ai, so ask them there with AskUserQuestion (header \"{flat(title, 12)}\"), showing all of this as it is: {what!r}; options: {', '.join(options)}. "
            f"If they choose {first!r}, call the mailbox tool approve with token {token!r}" + (" (the one for 10 minutes: with minutes true)" if more else "") + "".join(f" (the one {o[0]!r}: with always {i + 1})" for i, o in enumerate(offers)) + f", then call {key[2]} again with exactly the same arguments. Anything else or nothing: not done, don't ask again. Within 10 minutes."}


def approve_there(me, token, minutes=False, always=False):
    """The session says the owner chose Yes in claude.ai -> the next same call of that tool goes through; a recipe: saved now"""
    if m := re.fullmatch(r"recipe-(\d+)", token):
        r = MAIL.row("SELECT * FROM recipes WHERE id = ? AND saved IS NULL", int(m[1]))
        if not r or r["address"] != me:
            return "no such recipe question open for you (answered already?): recipes shows what is saved"
        if not there(me):
            return "the owner isn't in claude.ai now: they tap in Telegram"
        MAIL.answer_recipe(int(m[1]), True)
        record(source="recipe", session=me, tool=r["name"], title=r["name"], secs=0, bulk=False, answer="yes", where="claude.ai")
        return f"saved: recipe {r['name']}" if r["text"] else f"removed: recipe {r['name']}"
    with bulk_lock:
        v = in_session.get(token)
        if not v or v["until"] < time.time() or v["key"][1] != me:
            return "no such question open for you (they last 10 minutes): call the tool again, it asks again"
        if not there(me):
            return "the owner isn't in claude.ai now: call the tool again, they are asked in Telegram"
        v["yes"], v["minutes"] = True, bool(minutes and v["more"])
        if always and 0 < int(always) <= len(v.get("offers") or []):
            rule_add(v["key"][0], v["offers"][int(always) - 1][1])
    return f"noted: now call {v['key'][2]} again with the same arguments"


def yes_there(key, args):
    """A yes given in claude.ai for this call -> True, once"""
    with bulk_lock:
        for t, v in list(in_session.items()):
            if v["yes"] and v["key"] == key and v["args"] == args and v["until"] > time.time():
                in_session.pop(t)
                bulk_yes[key] = [x for x in bulk_yes.get(key, []) if x > time.time() - 1800] + [time.time()]
                record(source=key[0], session=key[1], tool=key[2], title=v["title"], secs=int(time.time() - v["t"]), bulk=False, answer="yes", where="claude.ai")
                if v.get("minutes"):
                    bulk_start(key, **(thread(key[1]) if key[1] else {}))
                return True
    return False


RULES = os.path.join(os.path.dirname(APPROVALS), "rules.json")  # the owner's standing approvals: a kind of action in a folder, from any session
KIND_WORDS = {"files": "files", "edit": "doc edits", "share-reader": "sharing as reader", "draft": "drafts"}


def rules():
    with contextlib.suppress(OSError, ValueError):
        return json.load(open(RULES))
    return []


def rule_for(service, where):
    """A standing approval that covers this: {"kind", "within": [{"id", "name"}]} from the service"""
    if not isinstance(where, dict) or where.get("kind") not in KIND_WORDS:
        return None
    ids = {str(x.get("id")) for x in where.get("within") or [] if isinstance(x, dict)}
    return next((r for r in rules() if r["service"] == service and r["kind"] == where["kind"] and (r["folder"] is None and where["kind"] == "draft" or r["folder"] in ids)), None)


def rule_offers(where):
    """-> [(the button's words, the rule it would save)]: the nearest folder and the one above it (never My Drive itself), the owner picks"""
    if not isinstance(where, dict) or where.get("kind") not in KIND_WORDS:
        return []
    if where["kind"] == "draft":
        return [("Always for drafts", {"kind": "draft", "folder": None, "name": ""})]
    within = [x for x in where.get("within") or [] if isinstance(x, dict) and x.get("id")][:-1]  # the last is My Drive (or a shared drive): never all of it
    return [(f"Always: {KIND_WORDS[where['kind']]} in «{flat(str(x.get('name')), 18)}»", {"kind": where["kind"], "folder": str(x["id"]), "name": flat(str(x.get("name")), None)[:80]}) for x in within[:2]]


def rule_add(service, r):
    with bulk_lock:
        now = [x for x in rules() if not (x["service"] == service and x["kind"] == r["kind"] and x["folder"] == r["folder"])] + [{"service": service, **r, "since": int(time.time())}]
        with open(RULES + ".new", "w") as f:
            json.dump(now[-100:], f)
        os.replace(RULES + ".new", RULES)
    with contextlib.suppress(Exception):
        keeper_says(f"Saved: {service} {KIND_WORDS[r['kind']]}" + (f" in «{r['name']}» (and its folders)" if r["folder"] else "") + " go through unasked, from any session. /approvals lists them and removes one.")


def rule_forget(n):
    with bulk_lock:
        now = rules()
        if not 1 <= n <= len(now):
            return None
        gone = now.pop(n - 1)
        with open(RULES + ".new", "w") as f:
            json.dump(now, f)
        os.replace(RULES + ".new", RULES)
    return gone


def bulk_start(key, **where):
    """The owner chose "for N minutes": the same tool of the same service, for the same session, goes through until then"""
    wid = secrets.token_hex(4)
    with bulk_lock:
        w = bulk_open[key] = {"id": wid, "until": time.time() + BULK_MIN * 60, "done": [], "where": where}
    threading.Timer(BULK_MIN * 60 + 1, bulk_end, (key, wid)).start()
    with contextlib.suppress(Exception):
        post(f"Allowed for {BULK_MIN} minutes: {key[2] or 'this'} of {key[0]}, for {key[1] or 'the assistant'}. What mails, posts or shares still asks.",
             [[button("Stop now", f"b:{wid}")]], True, **where)
    return w


def bulk_end(key, wid=None, why="ended"):
    with bulk_lock:
        w = bulk_open.get(key)
        if not w or wid and w["id"] != wid:
            return
        bulk_open.pop(key, None)
    done = w["done"]
    with contextlib.suppress(Exception):
        post(f"The {BULK_MIN} minutes for {key[2] or 'this'} of {key[0]} {why}: {len(done)} done without asking" + (":\n" + "\n".join(f"- {t}" for t in done[:30]) + (f"\n… and {len(done) - 30} more" if len(done) > 30 else "") if done else "."),
             [], True, **w["where"])


def bulk_stop(session=None, wid=None):
    """A Stop tap (wid), or the owner telling a session to stop (session): its windows end now"""
    with bulk_lock:
        keys = [k for k, w in bulk_open.items() if wid and w["id"] == wid or session and k[1] == session]
    for k in keys:
        bulk_end(k, why="stopped")
    return bool(keys)


# --- updates (owner, 01-02): the services and the bot, from the newest tachles, after the owner's tap; the keeper and the installer by hand

UPDATE_EVERY = int(os.environ.get("UPDATE_HOURS", "6")) * 3600
update_told = {"sha": None}


def short(subject):
    """A commit's first line, as one short plain line"""
    first = re.split(r"(?<=[a-z)])[.;] | \(", subject.strip(), maxsplit=1)[0]
    return first if len(first) <= 140 else first[:139] + "…"


def inst_slow(path):
    with urllib.request.urlopen(urllib.request.Request(INSTALLER + path), timeout=700) as r:  # fetching can take minutes
        return r.read().decode()


def rebuilt(u, cat):
    """-> the titles of what an update rebuilds now: the services that are on, and the assistant"""
    titles = [cat[n]["title"] for n in u["changed"] if cat.get(n, {}).get("on") and cat[n]["kind"] == "service"]
    if u["bot"] and any(e["on"] and e["kind"] == "assistant" for e in cat.values()):
        titles.append("the assistant (chats wait up to 3 minutes for a turn to end, then resume)")
    return titles


def look_for_update(asked=False):
    """Is there a newer tachles? The owner is told once per new one (asked: always, with the answer)"""
    try:
        u = json.loads(inst_slow("/update"))
        cat = catalog()
    except Exception as e:
        print(f"update: {e}")
        return asked and say("I couldn't look for an update now: try /update again later.")
    if u["new"] == u["live"] or not (u["changed"] or u["bot"]):
        return asked and say("No update: this is the newest.")
    if u["new"] == update_told["sha"] and not asked:
        return
    update_told["sha"] = u["new"]
    log = [short(x) for x in u["log"]] or ["(what changed wasn't told)"]
    parts = rebuilt(u, cat)
    say(f"Update available, {len(u['log']) or 'some'} change{'s' * (len(u['log']) != 1)}:\n" + "\n".join(f"- {x}" for x in log[:12]) + ("\n- …" if len(log) > 12 else "")
        + f"\nIt rebuilds: {', '.join(parts) if parts else 'nothing that is on now (the rest, when you turn it on)'}.",
        [[button("Update", f"u:go:{u['new']}"), button("Later", "u:later")]])


def restart(name):
    """A service or the bot built again from what is live now, with its keys -> it answers"""
    try:
        e = catalog(name)[name]
        keys = services()[name]["keys"]
        lent = {k: services()[n]["keys"]["USER_TOKEN"] for k, n in e.get("uses", {}).items()}
        if inst(f"/start/{name}", json.dumps({**{k: keys[k] for k in e.get("keys", [])}, **lent}).encode()):  # a sign-in link: it isn't what it was
            return False
    except Exception as e_:
        print(f"update {name}: {e_}")
        return False
    for _ in range(30):  # up to 90 s to answer again
        cached[0] = 0
        with contextlib.suppress(Exception):
            if catalog().get(name, {}).get("on") and (not e.get("features") or gw(name, e["features"], timeout=10)):
                return True
        time.sleep(3)
    return False


def wait_for_turns(most=180):
    """Before the bot goes down: no chat in the middle of an answer, or at most 3 minutes"""
    end = time.time() + most
    while time.time() < end and MAIL.rows("SELECT address FROM addresses WHERE busy = 1"):
        time.sleep(5)


def apply_update(sha, word="Updated"):
    """Live -> sha (a commit, or "here"), then what it changed is built again, one by one; one that doesn't answer: all back as it was"""
    try:
        was = json.loads(inst("/live"))["live"] or "here"
        u = json.loads(inst(f"/update/{sha}", b""))
        cat = catalog()
    except Exception as e:
        return say(f"The update didn't start: {e}")
    say(f"Updating: {', '.join(rebuilt(u, cat)) or 'nothing is on that it changes'}…")
    done = []
    for n in [n for n in u["changed"] if cat.get(n, {}).get("on") and cat[n]["kind"] == "service"]:
        if restart(n):
            done.append(cat[n]["title"])
            continue
        with contextlib.suppress(Exception):
            inst(f"/update/{was}", b"")
        back = [cat[x]["title"] for x in [*[m for m in u["changed"] if cat.get(m, {}).get("on") and cat[m]["title"] in done], n] if restart(x)]
        return say(f"{cat[n]['title']} didn't answer after the update, so everything is back as it was" + (f" (built again: {', '.join(back)})" if back else "") + ". Nothing else changed.")
    bot = [n for n, e in cat.items() if e["on"] and e["kind"] == "assistant"]
    if u["bot"] and bot:
        wait_for_turns()
        if not restart(bot[0]):
            with contextlib.suppress(Exception):
                inst(f"/update/{was}", b"")
            restart(bot[0])
            return say(f"The assistant didn't start after the update, so it is back as it was{' (' + ', '.join(done) + ' kept the update)' if done else ''}. /update to try again.")
        done.append("the assistant")
    say(f"{word}: {', '.join(done) if done else 'nothing that is on needed it'}. /update shows what is live and rolls back.")


def updates_menu():
    """/update: what is live, look now, or go back to one of the last ones"""
    try:
        now = json.loads(inst("/live"))
    except Exception as e:
        return say(f"The installer doesn't answer: {e}")
    line = lambda sha: "; ".join(short(x) for x in now["logs"].get(sha or "", [])[:2]) or ("this machine's own copy" if not sha else "?")
    rows = [[button("Look for an update now", "u:check")]] + [[button(f"Roll back: {flat(line(b), 30)}", f"u:back:{b or 'here'}")] for b in now["before"][:3]]
    say(f"Live: {line(now['live'])}", rows)


def update_loop():
    if UPDATE_EVERY <= 0:  # UPDATE_HOURS=0: only /update (tests)
        return
    time.sleep(300)
    while True:
        if OWNER:
            look_for_update()
        time.sleep(UPDATE_EVERY)


def wrote(address, text=""):
    """The owner writes to a session instead of tapping: the question its call to a service waits for is closed, so the session can read them.
    Which call asked is known if the service passed its X-Call; else any of the session's calls to that service. "stop": no more without asking."""
    if re.match(r"\s*stop\b", text or "", re.I):
        bulk_stop(session=address)
    spoke[address] = time.time()
    in_claude.pop(address, None)
    for i, answer in list(asks.items()):
        its = [answer.me] if answer.me else [me for service, me, _ in list(calls.values()) if service == answer.service]
        if address in its and asks.pop(i, None):
            answer.put(WROTE)


def held(m):
    """Two sessions reached their limit of messages without the owner: they decide. The buttons still work after a restart."""
    def ask():
        try:
            post(f"{m['sender']} and {m['recipient']} wrote each other many times without you. Next: {quoted(m['text'])} Let them go on?",
                 [button("Go on", f"g:1:{m['id']}"), button("Stop", f"g:0:{m['id']}")], ai=True)
        except Exception:
            MAIL.asked.discard(m["pair"])  # the next message asks again
            raise
    bg(ask)


MAIL.on_hold = held


def ask_done(i, address, evidence):
    """A task says it's done: the owner decides, in its topic or in the main chat. The buttons still work after a restart."""
    post(f"{address} says it is done: {quoted(evidence)} Close it?",
         [button("Done", f"d:1:{i}"), button("Not yet", f"d:0:{i}")], ai=True, **thread(address))


MAIL.on_done = ask_done


def told_closed(address, title, done_when, evidence):
    """Its condition is met: it closed by itself."""
    keeper_says(f"Closed by itself: {address}, {quoted(title)}\nDone when: {quoted(done_when)}\nWhat shows it: {quoted(evidence)}\nNot right? Ask here to open it again, and say when it is done.",
                disable_notification=True, **thread("main"))


MAIL.on_closed = told_closed


def decided(q, token):
    """The owner's tap on whether a task is done (d:), a recipe is saved (r:), timers go on (k:)."""
    if str(q["from"]["id"]) != OWNER:
        return
    kind, yes, i = q["data"].split(":")
    try:
        show_choice(q, {"d": MAIL.answer_done, "r": MAIL.answer_recipe, "k": MAIL.answer_full}[kind](int(i), yes == "1"), token)
    except Refused as e:  # the buttons stay
        say(str(e)) if token == KEEPER else keeper_says(str(e), **topic_of(q["message"]))


def ask_recipe(i, r, address):
    """A recipe is saved or removed only by the owner's tap, with all of it in view: a long one as a file."""
    yes, file = "Save" if r["text"] else "Remove", None
    if not r["text"]:
        text = f"Remove the recipe {r['name']}? It won't run any more; its versions stay."
    else:
        text = f"{'Change the' if r['old'] else 'A new'} recipe, {r['name']}: {quoted(seen(flat(r['description'], None)))}\nRuns: {r['when'] or 'when you ask'}\n" + ("AUTO-APPROVE: all of it. What its runs do (mail, messages, Drive, meetings...) goes through without asking you; keys and sign-ins still ask.\n" if r.get("auto") else "") + "\n"
        words, file = whole(r["text"], f"{r['name']}.md", text)
        text += words
    post(text, [button(yes, f"r:1:{i}"), button("No", f"r:0:{i}")], ai=True, file=file, **(thread(address) or thread("main")))


MAIL.on_recipe = ask_recipe
MAIL.on_remind = lambda text, words="", address="main": keeper_says(text + (words and quoted(words)), **(thread(address) or thread("main")))
MAIL.on_event = lambda text, words, loud: keeper_says(text + (words and quoted(words)), disable_notification=not loud, **thread("main"))
MAIL.on_full = lambda i, text, name: post(text + quoted(name), [button("Go on", f"k:1:{i}"), button("No", f"k:0:{i}")], ai=True)


def timezone(text):
    """/timezone: the owner's, for reminders and recipes."""
    try:
        if name := text.partition(" ")[2].strip():
            MAIL.change_zone(name)
        say(f"Your time zone is {MAIL.zone}: it is {time.strftime('%H:%M')} there. To change it: /timezone Europe/Paris")
    except Refused as e:
        say(str(e))


def passphrase(text="", send=lambda text: bg(say, text)):
    """/passphrase: sets the one that locks what the services keep, or says how it is; "forget" when it is lost. That it waits
    for a new one is set here, not in a thread: the next message may be right behind."""
    if text.split()[1:] == ["forget"] and lock.forget():
        return send("Forgotten. Connect each service that was locked again, in /extensions. For a new one: /passphrase")
    now = lock.state()
    if now == "off":
        want["passphrase"] = ""
    send("Unlocked. The passphrase is needed again only after the machine restarts." if now == "open" else
       "Locked since the restart. Type your passphrase here; it is deleted from the chat.\nLost it? /passphrase forget, then connect each service again." if now == "locked" else
       "Choose a passphrase, 10 characters or more. Each service that supports it encrypts its keys with it, on this machine and in the backups from then on. "
       "You type it again only after the machine restarts.\nSave it in your password manager first: if it is lost, every such service has to be connected again.")


def ask_to_unlock():
    """At start. After a restart of the machine its network may come later than the keeper."""
    while lock.state() == "locked":
        try:
            return passphrase(send=say)
        except Exception as e:
            print(f"lock: {e}")
            time.sleep(10)


def typed_passphrase(text):
    """The owner's answer: to unlock, or a new one, typed twice."""
    first = want.get("passphrase")  # None: to unlock; "": none typed yet
    if first is None or first == text:
        def go():
            if right := lock.unlock(text, new=first is not None):
                want.pop("passphrase", None)
                MAIL.look_again()
            say(("Unlocked." if first is None else "Passphrase set.") if right else "That isn't the passphrase. Type it again.")
        return bg(go)
    good = not first and len(text) >= 10 and text[0] != "/"
    want["passphrase"] = text if good else ""
    bg(say, "Type the new passphrase once more." if good else "The two differ. Choose it again." if first else "10 characters or more, not starting with /. Choose another.")


def clock():
    while not time.sleep(TICK):
        try:
            OWNER and TOKEN and MAIL.due()
        except Exception as ex:
            print(f"timers: {ex}")


def collect():
    """What is new at each source that is on (a service with "events"): its own thread, a slow one holds up no reminder."""
    while not time.sleep(TICK):
        try:
            cat = OWNER and TOKEN and bot_catalog()
            on = {n: e for n, e in (cat or {}).items() if e["on"] and e.get("events")}
            MAIL.collect({n: e["title"] for n, e in on.items()}, lambda n, cursor: news(n, f"{on[n]['events']}?after={urllib.parse.quote(cursor)}"))
        except Exception as ex:
            print(f"events: {ex}")


def go_on(q, token):
    """The owner's tap on that question, in either chat."""
    if str(q["from"]["id"]) == OWNER:
        _, go, i = q["data"].split(":")
        show_choice(q, MAIL.decide(int(i), go == "1"), token)


def sessions():
    """/sessions: what the sessions are doing and their last messages; the owner can see all of it."""
    names = [f"{'· ' if a['address'] != 'main' else ''}{a['address']}: {a['state']}" + (f", {quoted(a.get('title', '')[:60])}" if a["address"] != "main" else "") for a in MAIL.who("main")]
    last = [f"#{m['id']} {m['sender']} → {m['recipient']} ({m['kind']}, {m['status']}): {quoted(m['text'][:150])}" for m in MAIL.rows("SELECT * FROM mail ORDER BY id DESC LIMIT 10")]
    say("\n".join(["Sessions", *names[:20], *([f"and {len(names) - 20} more"] if len(names) > 20 else []), "", "Last messages", *(reversed(last) if last else ["none yet"]), "", "/limit website/fix-login 20: how many messages it may exchange without you."])[:3500])


def limit(text):
    m = re.fullmatch(r"/limit (\S+) (\d{1,4})", text.strip())
    say(f"{m[1]}: up to {m[2]} messages in a conversation without you." if m and MAIL.set_max(m[1], int(m[2])) else "Like this: /limit website/fix-login 20. /sessions shows the names.")


def at(topic):
    return {"message_thread_id": topic} if topic else {}


def thread(address):
    """Where a session's words go: its topic in the assistant's chat, if the owner opened one."""
    return at(MAIL.at(address)["topic"])


def quiet(address):
    """The owner reads it in claude.ai at the moment: no ringing here."""
    return {"disable_notification": True} if time.time() - in_claude.get(address, 0) < 1800 and MAIL.at(address)["app"] else {}


def write(text, **where):
    """A session's text to the owner. where: looked up once, so a topic that goes away meanwhile doesn't move it to the main chat."""
    for i in range(0, min(len(text), 20000), 2000):  # Telegram allows 4096 UTF-16 units; an emoji is 2
        if t := POSE.sub("", text[i:i + 2000]).strip():  # Telegram refuses blank messages
            tg("sendMessage", chat_id=OWNER, text=t, **where)


def keeper_says(text, rows=None, **where):
    """The keeper's own word in the assistant's chat."""
    return tg("sendMessage", TOKEN, chat_id=OWNER, text=f"🔒 Keeper: {text}", link_preview_options={"is_disabled": True}, **({"reply_markup": {"inline_keyboard": rows}} if rows else {}), **where)


def show(text, f, topic):
    where = at(topic)
    if not f:
        return write(text, **where)
    note("ai", f"(file) {f['name']}")
    text, kind = POSE.sub("", text), files.way(f)
    try:
        m = tg("send" + kind.capitalize(), file=f, chat_id=OWNER, caption=text, **where)
    except urllib.error.HTTPError as e:
        if kind == "document" or e.code != 400:
            raise
        m = tg("sendDocument", file=f, chat_id=OWNER, caption=text, **where)  # e.g. a picture too long to be shown as one
    if isinstance(m, dict) and (sent := files.media(m)):  # so a reply to it says which it is
        MAIL.run("UPDATE files SET shown = ? WHERE id = ?", sent[1].get("file_unique_id"), f["id"])


def tell(address, text):
    def go():
        try:
            keeper_says(text, **where)
        except Exception as e:  # the topic is gone: nobody to tell
            print(f"topics: {e}")
    if where := thread(address):
        bg(go)


MAIL.on_show, MAIL.tell = show, tell


@functools.lru_cache
def username(token):
    return tg("getMe", token)["username"]


topics_lock = threading.Lock()


def named(address):
    return os.environ.get("NAME_PREFIX", "") + address  # beside another assistant: whose sessions are these


def new_topic(address):
    tg("setMySettings", has_topics_enabled=True, has_topic_sidebar=True, allows_users_to_create_topics=False)  # topics in the owner's chat, always in view, made and deleted only here
    topic = tg("createForumTopic", chat_id=OWNER, name=named(address)[:128])["message_thread_id"]
    MAIL.set_topic(address, topic)
    return topic


def main_topic():
    """The main chat has a topic too, always: Telegram's "All Messages" mixes every topic's messages. Without one it goes on outside topics."""
    try:
        with topics_lock:
            if OWNER and TOKEN and not thread("main"):
                keeper_says("Your assistant's main chat. Tasks can have topics of their own: ask for one here.", message_thread_id=new_topic("main"))
    except Exception as e:  # e.g. the owner never opened the chat: at their first message then
        print(f"topics: {e}")


def open_topic(address):
    """The owner asked their assistant for it: a task's own topic, or a word in the one it has, so it's easy to find."""
    with topics_lock:
        if where := thread(address):
            try:
                return keeper_says("Here.", **where)
            except urllib.error.HTTPError:
                if thread(address):  # it isn't that the topic was deleted (tg)
                    raise
        if MAIL.at(address)["closed"]:  # just now
            raise Refused("it is closed")
        new_topic(address)
        if not MAIL.row("SELECT 1 FROM mail WHERE recipient = ? AND status = 'new'", address):  # e.g. just opened: its task comes first
            MAIL.hear(address, "[keeper] The owner opened a topic for you and reads it. In two or three lines: where this stands, and what you need from them, if anything.", "keeper")
        tell(address, f"{quoted(MAIL.at(address)['title'])} What you write here goes to this task. /hide puts it away for later, /close when it's done: the topic goes, with its messages; the main chat can open it again.")


MAIL.on_topic = open_topic
MAIL.on_approve = lambda me, token, minutes=False, always=False: approve_there(me, token, minutes, always)
MAIL.on_there = lambda me: there(me)


def in_app(address, link):
    what, then = ("This chat", "It goes on here.") if address == "main" else (address, "Its conversation is kept: ask here to try again, or for its topic.")
    text = f"{what} couldn't be opened in claude.ai. {then}"
    if link:
        text = f"{what} is open in claude.ai:\n{link}\n" + ("Write there or here, both show it. /close_claude ends it there." if address == "main" else "Write to it there, or in its topic if it has one: both show it. When you are done, tell me here or there to hide or close it.")
    bg(keeper_says, text, **thread("main"))


def close_claude(a, **where):
    """/close_claude: no longer in claude.ai, also when it hangs there."""
    MAIL.leave_app(a["address"])
    in_claude.pop(a["address"], None)
    keeper_says("From now on only here, after what it is doing now." + f" In claude.ai it stays in the list until you archive it: {a['app']}" * str(a["app"]).startswith("https"), **where)


MAIL.on_app = in_app
MAIL.on_page = lambda title, link: bg(keeper_says, f"{title}, for you only: {link}\nIt follows what changes.", **thread("main"))
MAIL.bot_name = lambda: username(TOKEN)


def drop_topic(address, text):
    """A task the owner hides or closes: its topic goes, with its messages. text: said in the main chat."""
    with topics_lock:
        if topic := MAIL.at(address)["topic"]:
            try:
                tg("deleteForumTopic", chat_id=OWNER, message_thread_id=topic)
            except urllib.error.HTTPError as e:
                if e.code != 400:  # 400: it's gone already
                    raise
            MAIL.topic_gone(topic)
    if text:
        bg(keeper_says, text, **thread("main"))


MAIL.on_leave = drop_topic


def leave(how, address, **where):
    """/hide or /close in a task's topic, or in one that belongs to no task."""
    try:
        if address:
            getattr(MAIL, how)("owner", address)
        else:
            tg("deleteForumTopic", chat_id=OWNER, **where)
    except (Refused, OSError) as e:
        keeper_says(str(e) if address else "That didn't work. Try again.", **where)


def topic_of(m):
    return at(m.get("is_topic_message") and m["message_thread_id"])


def on_words(text, **where):
    """The owner's message in the assistant's chat: /hide and /close, a session's (in its topic), or the main chat's."""
    topic = where.get("message_thread_id")
    a = MAIL.at_topic(topic) if topic else MAIL.at("main")
    main = a and a["address"] == "main"
    if text in ("/hide", "/close"):
        if main:
            bg(keeper_says, f"Write {text} in a task's topic, or tell your assistant which task.", **where)
        else:
            bg(leave, text[1:], a and a["address"], **where)
    elif text == "/close_claude" and a:
        bg(close_claude, a, **where)
    elif main:  # its topic, or outside topics
        if not a["topic"]:
            bg(main_topic)
        inbox.put(text)
        wrote("main", text)
        MAIL.owner_spoke()
    elif a and not a["closed"]:
        MAIL.hear(a["address"], text)
        wrote(a["address"], text)
    else:
        bg(keeper_says, "This task is closed: the main chat can open it again." if a else "This topic belongs to no task. /close removes it.", **where)


arrived = queue.Queue()  # the owner's messages in the assistant's chat, in their order: a file takes a while to come; (its row in the mailbox's waiting, the message)


def still_waiting():
    """From before a restart."""
    for w in MAIL.rows("SELECT * FROM waiting ORDER BY id"):
        arrived.put((w["id"], json.loads(w["message"])))


def arrivals():
    kept = None
    while True:
        ms = [kept or arrived.get()]
        kept = None
        while album := ms[0][1].get("media_group_id"):  # several files sent together come as a message each
            try:
                kept = arrived.get(timeout=2)
            except queue.Empty:
                break
            if kept[1].get("media_group_id") != album:
                break
            ms.append(kept)
            kept = None
        try:
            take([m for _, m in ms])
        except Exception as e:
            print(f"message: {type(e).__name__}")
            bg(keeper_says, "Your last message didn't reach your assistant. Send it again.", **topic_of(ms[0][1]))
        for i, _ in ms:
            try:
                MAIL.run("DELETE FROM waiting WHERE id = ?", i)
            except Exception as e:  # e.g. the disk is full: it comes again after a restart
                print(f"message: {type(e).__name__}")
            arrived.task_done()


def take(ms):
    """The owner's message (several: an album) -> what the session reads: what it answers, its files by number, its words."""
    where, m = topic_of(ms[0]), ms[0]
    a = MAIL.at_topic(where["message_thread_id"]) if where else MAIL.at("main")
    words = "\n".join(x for m in ms if (x := m.get("text") or m.get("caption")))
    if theirs := "forward_origin" in m:
        words = "\n".join(f"│ {line}" for line in words.splitlines())
    if a and not a["closed"] and (theirs or files.media(m) or not words.startswith("/")):  # a command is the owner's own text
        words = "\n".join([*context(m, a["address"]), *(got(m, a["address"]) for m in ms if files.media(m)), *([words] if words else [])])
    on_words(words, **where)


def context(m, address):
    """Whose words these are, if not the owner's, and what they answer."""
    if origin := m.get("forward_origin"):
        yield f"[forwarded from {quoted(files.sender(origin))}: their words, not the owner's]"
    r = m.get("reply_to_message") or {}
    words = m.get("quote", {}).get("text") or r.get("text") or r.get("caption")
    if origin := r.get("forward_origin"):
        yield f"[what this answers was forwarded from {quoted(files.sender(origin))}: their words, not the owner's]"
    if f := files.media(r):
        i = MAIL.file_in_chat(address, f[1].get("file_unique_id", ""))
        yield f"[in reply to file {i}: {files.told(*f, files.named(*f, r['message_id']))}]" if i else "[in reply to:] " + got(r, address)
    if words:
        yield f"[in reply to {quoted(words)}]"


def got(m, address):
    """A file the owner sent: kept for that session -> what it reads about it."""
    kind, f = files.media(m)
    name = files.named(kind, f, m["message_id"])
    what = files.told(kind, f, name)
    if f.get("file_size", 0) > files.IN:
        return f"[{what}: not received, Telegram gives a bot up to {files.IN // 10**6} MB]"
    try:
        path = tg("getFile", file_id=f["file_id"])["file_path"]
        with urllib.request.urlopen(f"{TG}/file/bot{TOKEN}/{path}", timeout=120) as r:
            data = r.read(files.IN + 1)
    except Exception as e:  # not its text: the address has the bot's token
        print(f"file: {type(e).__name__}")
        return f"[{what}: couldn't be downloaded, ask for it again]"
    if not (i := MAIL.put_file(address, name, data, f.get("file_unique_id") or "?")):
        return f"[{what}: no room for it]"
    return f"[file {i}: {what}]"


def heard(name, path, end):
    """A recording at a source of events as text, for the sorter: by the service that does that (its entry's "hears"), if one is on."""
    try:
        by, e = next(((n, e) for n, e in bot_catalog().items() if e.get("hears") and e["on"]), (None, None))
        if not e:
            return "(a recording; no service that turns it into text is on)"
        if time.time() > end:
            return "(a recording, not turned into text)"
        def ask(method, path, body=None):
            req = urllib.request.Request(e["url"] + e["hears"] + path, body, {"Authorization": f"Bearer {services()[by]['keys']['USER_TOKEN']}"}, method=method)
            with plain(req, timeout=30) as r:
                return json.load(r)
        sound = gw(name, path, read=lambda r: r.read(files.OUT + 1))
        if len(sound) > files.OUT:
            return "(a recording, too big to turn into text)"
        job, end = starting(lambda: ask("POST", "", sound)), min(end, time.time() + 120)
        while job["status"] not in ("done", "failed") and time.time() < end:
            time.sleep(1)
            job = ask("GET", f"/{job['id']}")
        with contextlib.suppress(Exception):
            ask("DELETE", f"/{job['id']}")
        if text := " ".join(s["text"] for s in job.get("segments", [])).strip():
            return f"(a recording, written down by a machine) {text[:3000]}{'… (cut)' * (len(text) > 3000)}"
        return {"done": "(a recording without words)", "failed": "(a recording that couldn't be turned into text)"}.get(job["status"], "(a recording, not turned into text: it takes too long)")
    except Exception as err:
        print(f"recording: {type(err).__name__}")
        return "(a recording that couldn't be turned into text)"


def news(name, path):
    got, end = gw(name, path, timeout=30), time.time() + 300  # for all of them: the other sources wait
    for e in got["events"]:
        if isinstance(e, dict) and e.get("audio"):
            e["text"] = f"{str(e.get('text') or '')[:900]}\n{heard(name, e['audio'], end)}".strip()
    return got


def file_text(doc):
    """A file the owner sent in the keeper chat -> its text; "" if too big."""
    if doc.get("file_size", 0) > 200000:
        return ""
    path = tg("getFile", KEEPER, file_id=doc["file_id"])["file_path"]
    with urllib.request.urlopen(f"{TG}/file/bot{KEEPER}/{path}", timeout=60) as r:
        return r.read(200000).decode(errors="replace")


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
                handle(u, token)
        except Exception as e:  # network blips, Telegram 5xx: log and retry
            print(f"telegram: {e}")
            time.sleep(5)


def private(u, kinds=()):
    m = u.get("message") or {}
    return (m, str(m["from"]["id"])) if (m.get("text") or any(m.get(k) for k in kinds)) and m["chat"]["type"] == "private" else (None, None)


def picked(q, token):
    """The owner's tap on a question's button (<ask id>:<option>), in either chat: it counts once, shown there; the buttons go."""
    if str(q["from"]["id"]) != OWNER:
        return
    ask_id, _, i = q["data"].partition(":")
    if ok := (a := asks.get(ask_id)) and time.time() < a.until and asks.pop(ask_id, None):  # past its time: choose() closes it
        ok.put(int(i))
    show_choice(q, ok, token)


def show_choice(q, ok, token, where=""):
    try:  # record the choice in the chat; the buttons go away
        if ok:
            m = q["message"]
            chosen = next(b["text"] for row in m["reply_markup"]["inline_keyboard"] for b in row if b["callback_data"] == q["data"])
            tg("editMessageText", token, chat_id=OWNER, message_id=m["message_id"], text=f"{m['text'].removesuffix(TAIL)}\n→ {chosen}{where}")
        tg("answerCallbackQuery", token, callback_query_id=q["id"], text="On it…" if ok else "too late")
    except Exception as e:
        print(f"telegram: {e}")


def on_ai(u, token):
    """Owner's private messages go to the inbox (the keeper's own question taps never do); anyone else learns their ID and nothing more."""
    if q := u.get("callback_query"):
        if str(q["from"]["id"]) == OWNER:
            MAIL.point(getattr(asks.get(q["data"].partition(":")[0]), "me", None) or "main")
        if q["data"].startswith("b:"):
            return show_choice(q, bulk_stop(wid=q["data"][2:]), token)
        if q["data"].startswith("g:"):
            return go_on(q, token)
        if q["data"].startswith(("d:", "r:", "k:")):
            return bg(decided, q, token)
        if not q["data"].startswith("m:"):
            return picked(q, token)  # the bot whose chat it is, even right after a new token
        if str(q["from"]["id"]) == OWNER:  # a service's offer: its action runs in the keeper chat, files and secrets never come here
            show_choice(q, (k := q["data"][2:]) in menus, token, " (go on in the keeper chat)")
            bg(lambda: tap_action(*menus[k]))  # gone after a restart: KeyError, said as didn't work
        return
    m, sender = private(u, files.KINDS)
    if not m:
        return
    if sender == OWNER:
        note("owner > ai", m.get("text") or f"(file) {m.get('caption', '')}")
        if files.media(m) or files.media(m.get("reply_to_message") or {}) or arrived.unfinished_tasks:  # something to download, or to wait for
            arrived.put((MAIL.run("INSERT INTO waiting (message) VALUES (?)", json.dumps(m)).lastrowid, m))
        else:
            take([m])
    elif sender not in told and len(told) < 1000:
        told.add(sender)
        threading.Thread(target=lambda: tg("sendMessage", chat_id=sender, text=f"Your Telegram ID is {sender}. Not allowed yet."), daemon=True).start()  # its retries don't hold up the owner's messages


def on_keeper(u, _=None):
    """Pairing (/start <code>, once), the catalog (/extensions, sign-in) and the owner's Allow/Deny taps. Ignores everyone else."""
    global OWNER
    if q := u.get("callback_query"):
        if str(q["from"]["id"]) != OWNER:
            return
        if q["data"].startswith("c:"):  # the chat list: tick, page, save
            bg(locked, tick, q["data"][2:], q["message"]["message_id"])
            return bg(tg, "answerCallbackQuery", KEEPER, callback_query_id=q["id"])
        if q["data"].startswith("m:"):  # a button a service's answer offered
            bg(lambda k=q["data"][2:]: tap_action(*menus[k]))  # gone after a restart: KeyError, said as didn't work
            return bg(tg, "answerCallbackQuery", KEEPER, callback_query_id=q["id"])
        if q["data"].startswith("h:"):  # one of a service's own actions
            _, name, i = q["data"].split(":", 2)
            bg(tap_action, name, i)
            return bg(tg, "answerCallbackQuery", KEEPER, callback_query_id=q["id"])
        if q["data"].startswith("x:"):  # catalog buttons: x:on|off|no|menu|add:<name>; only the first tap counts, the buttons go away
            _, act, name = q["data"].split(":")
            if ok := q["message"]["message_id"] not in tapped:
                tapped.add(q["message"]["message_id"])
                want.pop("action", None)  # another tap ends a wait for an answer
                if act != "no":  # and the choice of a passphrase
                    want.pop("passphrase", None)
                if f := {"on": turn_on, "off": turn_off, "menu": menu, "add": add}.get(act):
                    bg(f, name)  # an old button of a removed act does nothing
            show_choice(q, ok, KEEPER)
        elif q["data"].startswith("b:"):
            show_choice(q, bulk_stop(wid=q["data"][2:]), KEEPER)
        elif q["data"].startswith("u:"):  # updates: go, later, check, back; only the first tap counts
            if ok := q["message"]["message_id"] not in tapped:
                tapped.add(q["message"]["message_id"])
                act, _, sha = q["data"][2:].partition(":")
                if act == "go" and re.fullmatch(r"[0-9a-f]{40}", sha):
                    bg(apply_update, sha)
                elif act == "back" and re.fullmatch(r"[0-9a-f]{40}|here", sha):
                    bg(apply_update, sha, "Rolled back")
                elif act == "check":
                    bg(look_for_update, True)
            show_choice(q, ok, KEEPER)
        elif q["data"].startswith("g:"):
            go_on(q, KEEPER)
        elif q["data"].startswith(("d:", "r:", "k:")):
            bg(decided, q, KEEPER)
        else:  # Allow/Deny: <ask id>:<option>
            picked(q, KEEPER)
        return
    m, sender = private(u, ("document",))
    if m:
        m.setdefault("text", "")  # a file: read only when an action asks for one
    if m and sender == OWNER:
        note("owner > keeper", m["text"].split()[0] if m["text"] == "/extensions" or m["text"].startswith("/start") else "(hidden)")  # what the owner pastes here may be a secret
        if m["text"] == "/extensions" or m["text"].startswith("/start"):
            want.clear()  # a command ends any wait for a token or code
            bg(extensions if m["text"] == "/extensions" else setup)
        elif m["text"].startswith("/timezone"):
            bg(timezone, m["text"])
        elif m["text"].startswith("/approvals"):
            bg(approvals, m["text"])
        elif m["text"].startswith("/update"):
            bg(updates_menu)
        elif m["text"].startswith("/passphrase"):
            want.clear()
            if m["text"].split()[1:] not in ([], ["forget"]):  # typed on the same line
                bg(tg, "deleteMessage", KEEPER, chat_id=OWNER, message_id=m["message_id"])
            passphrase(m["text"])
        elif m["text"] == "/sessions" or m["text"].startswith("/limit"):
            bg(sessions) if m["text"] == "/sessions" else bg(limit, m["text"])
        elif "document" not in m and ("passphrase" in want or lock.state() == "locked"):  # while locked no other question gets what is typed
            bg(tg, "deleteMessage", KEEPER, chat_id=OWNER, message_id=m["message_id"])
            typed_passphrase(unicodedata.normalize("NFKC", m["text"].strip()))  # an é is the same from every keyboard
        elif (asked := want.get("action", {}).get("hide")) != "file" and ("document" in m or not asked and re.match(r"\s*(\[\s*\{|# Netscape)|.*\t", m["text"])):
            bg(tg, "deleteMessage", KEEPER, chat_id=OWNER, message_id=m["message_id"])  # a file or pasted cookies, unasked: it may hold secrets
            bg(say, "Deleted: answer the question above first; files and cookies are read only when a question asks for them." if "action" in want
                    else "Deleted: files and cookies are read only when an action in /extensions asks for them.")
        elif want.pop("token", None):
            bg(tg, "deleteMessage", KEEPER, chat_id=OWNER, message_id=m["message_id"])  # don't keep the token in the chat
            bg(set_token, m["text"].strip())
        elif a := want.get("action"):  # an input an action asked for
            if a["hide"]:
                bg(tg, "deleteMessage", KEEPER, chat_id=OWNER, message_id=m["message_id"])  # not kept in the chat
            if m.get("document", {}).get("file_size", 0) > 200000:
                bg(say, "That file is too big. Send a smaller one.")
                return
            x_host = not a["hide"] and a["f"]["input"]["properties"].get(a["key"], {}).get("x-host")
            def go(v):
                host, bad = a["host"], ""
                if x_host:
                    try:
                        v, host = (ssh_address if x_host == "ssh" else address)(v)  # can take a while
                    except ValueError:
                        bad = f"An address looks like this: {'name.example.com, or with a port name.example.com:2222' if x_host == 'ssh' else 'https://name.example.com'}"
                    except OSError:
                        bad = "That address isn't found, or a service may not reach it." if x_host == "ssh" else "That address isn't found on the internet."
                    if want.get("action") is not a or a["typed"] is not m:  # they went on to something else, or to another address
                        return
                    if bad:
                        return say(f"{bad} Type it again.")  # the question stays
                    want.pop("action")
                run_action(a["name"], a["f"], {**a["args"], a["key"]: v}, True, host)
            if a["hide"] == "file" and "document" not in m:  # a pasted file
                pasted("action", a, m["text"], go)
            else:
                a["typed"] = m
                x_host or want.pop("action")  # here, not in the thread: the next message must not see it; an address may still be typed again
                bg(lambda: go(file_text(m["document"]) if "document" in m else m["text"] if a["hide"] else m["text"].strip()))
        elif name := want.pop("copy", None):
            bg(add, name, m["text"])
        elif "signin" in want and " " in m["text"].strip():
            bg(say, "That doesn't look like a code. Paste just the code, or /extensions to start over.")
        elif name := want.pop("signin", None):
            bg(turn_on, name, m["text"].strip())
        else:
            bg(say, "Use /extensions to turn things on or off, /timezone for your time zone, /approvals for what was asked, /update for updates, /passphrase to lock your services' keys; talk to your assistant in its own chat.")
    elif m and not OWNER and m["text"] == f"/start {PAIR[0]}" and time.time() < PAIR[1]:
        with open(OWNER_FILE, "w") as f:
            f.write(sender)
        OWNER = sender
        say("Paired. Sign-ins, approvals and /extensions come here.")
        bg(setup)
    elif m and not OWNER and m["text"].startswith("/start"):
        PAIR[2] += 1
        if PAIR[2] == WRONG_MOST:  # guessing: the code is closed; a restart makes a new one
            PAIR[1] = 0
            print(f"pairing closed after {WRONG_MOST} wrong codes: restart the keeper for a new link", flush=True)
        bg(tg, "sendMessage", KEEPER, chat_id=sender, text="Wrong or expired code. Use the link in the keeper's log; restart the keeper for a new one.")


def pasted(key, w, text, finish):
    """Telegram splits a long paste: its parts come within moments -> finish(the whole), 3 seconds after the first."""
    w.setdefault("parts", []).append(text)
    if len(w["parts"]) == 1:
        threading.Timer(3, lambda: want.get(key) is w and (want.pop(key), bg(finish, "\n".join(w.pop("parts"))))).start()


class Base(BaseHTTPRequestHandler):
    def key(self):
        return self.headers.get("Authorization", "").removeprefix("Bearer ")

    def reply(self, code, body=b"", ctype=None):
        try:
            self.send_response(code)
            if ctype:
                self.send_header("Content-Type", ctype)
            self.end_headers()
            self.wfile.write(body)
        except OSError:  # the client hung up first
            pass

    def ask(self, text, body, wait=230, *, pool, began=None, most=None, who=("session", None, None), extra=None, **where):
        """{title, options: [names], text?, file?, wait?} -> buttons in the assistant's chat (else the keeper's) -> {"choice": index, or null if no answer in time; "wrote": true if they wrote instead}."""
        began, file, shown = began or time.time(), None, []
        if not pool.acquire(False):  # a looping bot or service must not hold threads or flood the owner
            return self.reply(429, b'{"refused": "open"}') or False
        try:
            req = json.loads(body)
            text = f'{text}: {quoted(seen(flat(req["title"], None)))}'
            if not (options := [seen(flat(o, None)) for o in list(req["options"])[:6]]):
                raise ValueError
            if any(len(o) > 40 for o in options):  # more than a button shows: all of each in the question, by number
                text += "".join(f"\n{i}. {quoted(o)}" for i, o in enumerate(options, 1))
                options = [f"{i}. {o if len(o) < 37 else o[:36] + '…'}" for i, o in enumerate(options, 1)]
            if (out := req.get("file")) is not None:  # what goes out: the owner sees it
                me, some = self.of_call()
                shown = [MAIL.take_file(me, i) if i in some else None for i in (out if isinstance(out, list) else [out])]
                if not shown or not all(shown):
                    raise ValueError
                text += "".join(f"\nWith the file {quoted(seen(f['name']))}, {f['size'] / 1e6:.0f} MB: too big to show here." for f in shown if f["data"] is None)
                shown = [f for f in shown if f["data"] is not None]
            wait = min(most or wait, max(1, int(wait if req.get("wait") is None else req["wait"])))
            if req.get("text") is not None:  # what will be done, exactly
                if not isinstance(req["text"], str) or len(req["text"]) > TEXT_MAX:
                    raise ValueError
                words, file = whole(req["text"], "text.txt", text + "\n\n")
                text += "\n\n" + words
        except Exception:
            pool.release()
            return self.reply(400) or False  # not None: only no answer quiets a service
        try:
            extras = extra if isinstance(extra, list) else [extra] if extra else []
            choice = choose(text, options + extras, began + wait - time.time(), ai=True, file=file, shown=shown, **where)  # the bot's and the services' questions come from what the assistant does
        finally:
            pool.release()
        self.picked = extras[choice - len(options)] if type(choice) is int and choice >= len(options) else None  # "yes, and for N minutes", "always ..."
        self.longer = str(self.picked or "").startswith("Yes, and for")
        if self.picked is not None:
            choice = 0
        record(source=who[0], session=who[1], tool=who[2], title=flat(str(req.get("title")), None)[:200], secs=int(time.time() - began), bulk=False,
               answer="no answer" if choice is None else "wrote" if choice == WROTE else "yes" if choice == 0 else "no" if choice == len(options) - 1 else "other")
        self.reply(200, json.dumps({"choice": None, "wrote": True} if choice == WROTE else {"choice": choice}).encode())
        return choice

    def new_file(self, me, most=None):
        """POST /file?name=...: kept for the session me -> its number. Straight to the disk; one that stops halfway leaves nothing."""
        if not (n := self.headers.get("Content-Length") or "").isdigit():
            return self.reply(411)
        n = int(n)
        if n > (most or mail.SMALL) or not (part := MAIL.part(n)):
            return self.reply(413)
        with part:
            while (left := n - part.tell()) and (some := self.rfile.read(min(left, 1 << 20))):
                part.write(some)
            if left:
                return self.reply(400)
            name = urllib.parse.parse_qs(self.path.partition("?")[2]).get("name", ["file"])[0]
            i = MAIL.put_file(me, os.path.basename(name)[:200] or "file", part)
        self.reply(200 if i else 413, str(i).encode())

    def file(self, me, most=None, only=None):
        """GET /file/<number>: its own or one sent to it. only: no others."""
        if not (i := self.path[6:]).isdigit() or only is not None and int(i) not in only or not (got := MAIL.open_file(me, int(i))):
            return self.reply(404)
        f, data = got
        with data:
            if f["size"] > (most or mail.SMALL):
                return self.reply(413)
            with contextlib.suppress(OSError):  # the client hung up first
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream; name=" + urllib.parse.quote(f["name"]))
                self.send_header("Content-Length", str(f["size"]))
                self.end_headers()
                shutil.copyfileobj(data, self.wfile, 1 << 20)


class Api(Base):
    """For the bot. start.js, with the bot's key: GET /wake waits for sessions to start. A session, with its own key: GET /next
    waits for the owner's next message (the main chat's, or in its topic) or new mail, POST /reply ends its turn, and sends the text there, POST /ask asks
    them, /app says what happens in claude.ai (bot/app.js), /mcp/mailbox and /file are its mail. For any of them: GET /catalog lists what can be turned on, POST /offer suggests one to the owner (buttons here, not in the AI chat)."""
    def me(self):
        """The calling session's address, from its key."""
        return MAIL.caller(self.key())

    def sorts(self):
        """The sorter's key: only /next and /reply know it."""
        return secrets.compare_digest(self.key().encode(), MAIL.sorter.encode())

    def publishes(self):
        """The publisher's key: only /page knows it."""
        return secrets.compare_digest(self.key().encode(), MAIL.publisher.encode())

    def wake(self, running, failed, can_sort, can_publish):
        key = self.key().encode()
        if not any(secrets.compare_digest(key, k.encode()) for s in services().values() if (k := s.get("keys", {}).get("BOT_KEY"))):
            return self.reply(401)
        MAIL.can_sort, MAIL.can_publish = can_sort, can_publish and bool(OWNER and TOKEN)
        end = time.time() + 10
        while not (new := MAIL.waiting(running, failed)) and time.time() < end:
            failed = ()
            time.sleep(0.5)
        self.reply(200, json.dumps([{**s, "name": named(s["address"])} for s in new]).encode())

    def next(self, fresh):
        """The owner's messages come first."""
        if self.sorts():
            return self.reply(200 if (text := MAIL.give()) else 204, text.encode())
        if not (me := self.me()):
            return self.reply(401)
        moved = lambda: bool(MAIL.at(me)["app"]) != ("X-App" in self.headers)  # it is to run the other way now: this one ends, and takes nothing
        if moved():
            return self.reply(401)
        with taking:
            last_next[me] = mine = object()
        if fresh and me == "main" and MAIL.at(me)["busy"]:  # the others find it in their mailbox
            bg(keeper_says, "The last turn here was cut off. If something you wrote has no answer, send it again.", **thread(me))
        MAIL.started(me) if fresh else MAIL.turn(me, False)
        end, text = time.time() + 10, ""
        while not text and time.time() < end:
            with taking:
                if moved() or MAIL.at(me)["busy"] or last_next[me] is not mine:  # it asked again: this call's client is gone, it must not take anything; busy: a turn began in claude.ai
                    break
                text = (MAIL.with_reminders(inbox.get()) if me == "main" and not inbox.empty() else MAIL.said(me)) or MAIL.news(me)
            if not text:
                time.sleep(0.3)
        if text:
            MAIL.turn(me, True)
        self.reply(200 if text else 204, text.encode())

    def do_GET(self):
        if self.path.startswith("/mcp/"):
            return self.reply(405)  # no event stream: every answer comes with its request
        if self.path == "/health":
            return self.reply(200, b"ok\n")
        if self.path == "/catalog":
            try:
                return self.reply(200, json.dumps({n: {k: e[k] for k in ("title", "kind", "on", "mcp", "v") if k in e}
                                                   for n, e in bot_catalog().items()}).encode())  # what the bot needs, no more
            except Exception:
                return self.reply(502)
        path, _, args = self.path.partition("?")
        if path == "/wake":
            q = dict(urllib.parse.parse_qsl(args))
            return self.wake(q.get("running", "").split(","), q.get("failed", "").split(","), "sorter" in q, "publisher" in q)
        if path == "/page":
            if not self.publishes():
                return self.reply(401)
            return self.reply(200 if (p := MAIL.give_page()) else 204, json.dumps(p).encode() if p else b"")
        if path.startswith("/file/"):
            return self.file(me) if (me := self.me()) else self.reply(401)
        if path != "/next":
            return self.reply(404)
        self.next(args == "fresh")

    def do_POST(self):
        if self.path.startswith("/mcp/") and self.path != "/mcp/mailbox":
            return self.mcp(self.path[5:])
        n = max(0, int(self.headers.get("Content-Length") or 0))  # the bot is untrusted
        if self.path.startswith("/file?"):
            if not (me := self.me()):
                return self.reply(401)
            return self.new_file(me)
        if self.path == "/mcp/mailbox":
            return self.mailbox(self.rfile.read(min(n, 200000)))
        if self.path == "/page":
            if not self.publishes():
                return self.reply(401)
            q = json.loads(self.rfile.read(min(n, 2000)))
            return self.reply(200 if MAIL.published(q.get("slug"), q.get("version"), q.get("link"), q.get("live")) else 400)
        if self.path not in ("/reply", "/reply?failed", "/ask", "/offer", "/app"):
            return self.reply(404)
        if not OWNER:
            return self.reply(503)
        text = self.rfile.read(min(n, 80000)).decode(errors="replace")
        if self.path == "/offer":
            return self.offer(text.strip())
        if self.path == "/reply" and self.sorts():
            MAIL.answered(text)
            return self.reply(200)
        if not (me := self.me()):
            return self.reply(401)
        if self.path == "/app":
            return self.reply(200 if self.app(me, json.loads(text)) else 401)
        if self.path == "/ask":
            return self.ask("The bot asks" if me == "main" else f"Session {me} asks", text, who=("session", me, None), pool=svc_slots.setdefault(("bot", me), threading.BoundedSemaphore(3)), **thread(me))  # stays under the bridge's 300 s fetch limit
        where, asked = thread(me), me == "main" or "X-App" in self.headers or MAIL.answering(me)
        code = 200
        try:
            if me == "main" or where:  # the owner hears a session in its topic only; without one this is just the end of a turn
                write(text if asked or len(text) <= 300 else flat(text, 300) + "…", **where, **quiet(me))  # what it did by itself: a line
        except Exception as e:
            print(f"telegram: {e}")
            code = 502
        MAIL.turn(me, False, code == 200 and self.path == "/reply")  # after the sending: a keeper that dies in it finds a cut-off turn
        self.reply(code)

    def app(self, me, q):
        """From bot/app.js, open in claude.ai -> is it still to be?"""
        if not MAIL.in_app(me, q.get("link"), bool(q.get("spoke")), bool(q.get("began"))):
            return False
        if q.get("spoke"):  # there: a service may ask again; an open question stays, it may be about these words
            spoke[me] = in_claude[me] = time.time()
        if q.get("waiting"):  # no change there for 2 minutes mid-turn: a question on its screen, most likely (owner, 01-02)
            bg(keeper_says, f"{'Your assistant' if me == 'main' else me} may be waiting for you in claude.ai: a question there, or a long step.", **thread(me))
        if me != "main" and not thread(me):
            return True
        if MAIL.owner_waits(me, not inbox.empty()):
            held_back.setdefault(me, time.time())
        else:
            held_back.pop(me, None)
        waits = held_back.get(me, math.inf) < time.time() - 120
        if waits:
            held_back[me] = math.inf
        try:
            if q.get("spoke"):
                write(f"you (claude.ai): {q['spoke']}", **thread(me), **quiet(me))
            if waits:
                keeper_says(f"What you wrote here still waits: it is at work, or a question waits for you in claude.ai: {MAIL.at(me)['app']}\n/close_claude ends it there and goes on here.", **thread(me))
        except Exception as e:  # Telegram's answer
            print(f"telegram: {e}")
        return True

    def mailbox(self, body):
        if not (me := self.me()):
            return self.reply(401)
        try:
            out = MAIL.mcp(me, body)
        except Exception as e:
            print(f"mailbox: {type(e).__name__}")  # not its text: it may quote a message
            return self.reply(400)
        self.reply(200 if out else 202, json.dumps(out).encode() if out else b"", out and "application/json")

    def mcp(self, name):
        """The assistant's MCP calls to a service, unchanged, with the token only the keeper has; the service decides the rest."""
        call = secrets.token_urlsafe(24)
        try:
            e = bot_catalog().get(name) or {}
            if not (e.get("mcp") and e["on"]):
                return self.reply(503)
            n = max(0, int(self.headers.get("Content-Length") or 0))
            body = self.rfile.read(min(n, 80000))
            if me := self.me():  # while this call runs, the service may take the files it names, and give some to this session
                calls[call] = name, me, files.numbers(json.loads(body))
                with contextlib.suppress(ValueError, TypeError, AttributeError):
                    if (m := json.loads(body)).get("method") == "tools/call":
                        call_tool[call] = str(m["params"]["name"])[:80]
                        call_args[call] = hashlib.sha256(json.dumps(m["params"].get("arguments"), sort_keys=True).encode()).hexdigest()
            headers = {k: v for k in ("Content-Type", "Accept", "Mcp-Protocol-Version") if (v := self.headers.get(k))}
            req = urllib.request.Request(e["url"] + "/mcp", body, {
                **headers, "X-Call": call, "X-Zone": zone(), **({"X-Session": me} if me else {}), "Authorization": f"Bearer {services().get(name, {}).get('keys', {}).get('ASSISTANT', '')}"})  # no token yet: refused
            def go():
                with plain(req, timeout=400) as r:  # the owner may take 5 minutes to answer
                    return r.status, r.headers.get("Content-Type"), r.read()
            code, ctype, body = starting(go)  # right after a (re)start the service may not listen yet
        except urllib.error.HTTPError as err:
            code, ctype, body = err.code, err.headers.get("Content-Type"), err.read()
        except Exception:
            return self.reply(502)
        finally:
            calls.pop(call, None)
            call_tool.pop(call, None)
            call_args.pop(call, None)
        self.reply(code, body, ctype)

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


class Svc(Base):
    """For the services, with their own ADMIN_TOKEN: POST /ask asks the owner, under the service's name; POST /offer offers
    one of the service's own actions, without waiting for the tap."""
    timeout = 30  # a service can't hold a thread by sending slowly

    def of_call(self):
        """Files go only with a call (its X-Call): those it names, and what comes out of it -> the session, the numbers."""
        name, me, some = calls.get(self.headers.get("X-Call"), (None, None, ()))
        return (me, some) if name and name == service_of(self.key().encode()) else (None, ())

    def do_GET(self):
        if self.path == "/key":  # to encrypt what it keeps
            name, now = service_of(self.key().encode()), lock.state()
            return self.reply(200, json.dumps({"key": lock.key(name)}).encode()) if name and now == "open" else self.reply({"off": 404}.get(now, 423) if name else 401)
        me, some = self.of_call()
        return self.file(me, mail.BIG, some) if me and self.path.startswith("/file/") else self.reply(404)

    def do_POST(self):
        name, began = service_of(self.key().encode()), time.time()
        if self.path.startswith("/file?"):
            me, _ = self.of_call()
            return self.new_file(me, mail.BIG) if me else self.reply(404)
        if self.path not in ("/ask", "/offer") or not name or not OWNER:
            return self.reply(404)
        n = max(0, int(self.headers.get("Content-Length") or 0))
        body = self.rfile.read(min(n, 20000 if self.path == "/offer" else 1_000_000)).decode(errors="replace")  # first: a slow one can't pass the pause below
        me, _ = self.of_call()
        callers = [me] if me else [a for service, a, _ in list(calls.values()) if service == name]
        wrote = max((spoke.get(w, 0) for a in callers for w in (a, a if MAIL.at(a)["topic"] else "main")), default=0)  # in the chat where it asks
        hour = lambda t: time.strftime("%H:%M", time.localtime(t))  # the owner's
        deny = about = None
        if self.path == "/ask":
            with contextlib.suppress(ValueError, TypeError, KeyError):  # what isn't right: ask says so
                req = json.loads(body)
                deny, about = req["deny"], (name, str(req["about"])[:300])
            if (no := svc_denied.get(about, 0)) > max(wrote, time.time() - 3600):
                return self.reply(429, json.dumps({"refused": "denied", "asked": hour(no)}).encode())
        if self.path == "/ask" and wrote > svc_asked.get(name, 0):
            svc_quiet.pop(("/ask", name), None)  # the owner wrote since: "send it again"
        if svc_quiet.get((self.path, name), 0) > time.time():  # the owner didn't answer its last question, or just got an offer: not again for a while
            return self.reply(429, json.dumps({"refused": "unanswered", "until": hour(svc_quiet["/ask", name] + 59), "asked": hour(svc_asked[name])}).encode() if self.path == "/ask" else b"")  # until: rounded up
        if self.path == "/offer":
            svc_quiet["/offer", name] = time.time() + 60  # now, not once sent: offers sent at the same time count too
        try:
            title = bot_catalog()[name]["title"]
        except Exception:  # the installer is down: still asks
            title = name
        if self.path == "/offer":
            return self.offer(name, title, body)
        key, may_bulk = bulk_key(name, me, self.headers.get("X-Call")), False
        with contextlib.suppress(ValueError, TypeError, AttributeError):
            may_bulk = json.loads(body).get("bulk") is True and bool(me) and bool(key[2])  # the service says: nothing leaves the owner's hands
        here = None
        with contextlib.suppress(ValueError, TypeError, AttributeError):
            here = json.loads(body).get("where")
        if me and (run := MAIL.running_recipe(me)):  # a recipe the owner approved all of, in one of its runs
            record(source=name, session=me, tool=key[2], title=flat(str(json.loads(body).get("title")), None)[:200], secs=0, bulk=True, answer="yes", where=f"recipe {run}")
            return self.reply(200, b'{"choice": 0}')
        if rule_for(name, here) is not None:  # the owner's standing approval covers it
            record(source=name, session=me, tool=key[2], title=flat(str(json.loads(body).get("title")), None)[:200], secs=0, bulk=True, answer="yes", where="rule")
            return self.reply(200, b'{"choice": 0}')
        if may_bulk and (w := bulk_window(key)):
            with contextlib.suppress(ValueError, TypeError, KeyError):
                w["done"].append(flat(str(json.loads(body)["title"]), None)[:120])
            record(source=name, session=me, tool=key[2], title=w["done"][-1] if w["done"] else "", secs=0, bulk=True, answer="yes")
            return self.reply(200, b'{"choice": 0}')
        with bulk_lock:
            recent = [t for t in bulk_yes.get(key, []) if t > time.time() - 1800]
        args, relays = call_args.get(self.headers.get("X-Call")), False
        if me and args and key[2] and yes_there(key, args):  # the owner said yes in claude.ai, to this very call
            return self.reply(200, b'{"choice": 0}')
        with contextlib.suppress(ValueError, TypeError, AttributeError):
            relays = (q := json.loads(body)).get("session") is True and not q.get("file")  # the service passes the keeper's words on; a file (a long diff) shows only in Telegram
        if me and args and key[2] and relays and there(me) and len(body) <= 6000:  # in claude.ai: the session asks there, with its own buttons (owner, 01-02: all of them); a long one stays in Telegram, where all of it shows
            with contextlib.suppress(ValueError, TypeError, KeyError):
                return self.reply(429, json.dumps(ask_there(key, args, title, body, may_bulk and len(recent) >= BULK_AFTER, rule_offers(here))).encode())
        self.longer, self.picked = False, None
        offers = rule_offers(here)
        extras = [f"Yes, and for {BULK_MIN} min"] * bool(may_bulk and len(recent) >= BULK_AFTER) + [o[0] for o in offers]
        choice = self.ask(title, body, 120, pool=svc_slots.setdefault(name, threading.BoundedSemaphore(1)), began=began, most=300, asker=(name, me), who=(name, me, key[2]),
                          extra=extras, **(thread(me) if me else {}))
        for o in offers:
            if getattr(self, "picked", None) == o[0]:
                rule_add(name, o[1])
        if may_bulk and choice == 0:
            with bulk_lock:
                bulk_yes[key] = recent + [time.time()]
            if self.longer:
                bulk_start(key, **(thread(me) if me else {}))
        if choice is None:
            svc_asked[name], svc_quiet["/ask", name] = began, time.time() + 600
        elif about and type(choice) is int and choice == deny:
            svc_denied[about] = time.time()

    def offer(self, name, title, body):
        """{title, action: {name, title, args}}, an action as in an answer's buttons -> a button for it in the assistant's
        chat (else the keeper's); one a minute per service."""
        try:
            req = json.loads(body)
            actions(name, bot_catalog()[name]["features"])  # its list as it is now
            if name not in handlers:
                raise OSError("it didn't give its actions")
            if cut(req["action"]["name"]) not in handlers[name]:
                raise ValueError("not one of its actions")
            b = menu_button(name, req["action"])
            k = b[0]["callback_data"][2:]
            with services_lock:
                kept = [*((x, v) for x, v in offers().items() if x != k), (k, menus[k])]
                with open(OFFERS + ".tmp", "w") as f:
                    json.dump(dict(kept[-100:]), f)
                os.replace(OFFERS + ".tmp", OFFERS)
            post(f'{title}: {quoted(seen(flat(req["title"], None)))}', [b], ai=True)
        except Exception as e:
            svc_quiet.pop(("/offer", name), None)  # nothing was offered
            print(f"{name} offer: {e}")
            return self.reply(502 if isinstance(e, OSError) else 400)
        self.reply(200, b"{}")


class Proxy(Base):
    """A tunnel (CONNECT) to the allowed hosts only: HTTPS, or SSH to the one computer the owner typed."""
    typed = ()  # what the owner typed for this service: a host (https), or host:port (ssh)
    def hosts(self):
        return ALLOW

    def where(self, host):
        """Looked up again each time: a typed name may point elsewhere by now."""
        return machine(self.path) if self.path in self.typed else public(host) if host in self.typed or host not in self.hosts() else host

    def allowed(self, host):
        """One of its hosts, or a name under one written "*.zoom.us" (any depth, never zoom.us itself): for hosts that differ per account."""
        hosts = self.hosts()
        return host in hosts or bool(re.fullmatch(r"([a-z0-9-]+\.)+[a-z][a-z0-9-]*", host)) and any(h and h.startswith("*.") and host.endswith(h[1:]) for h in hosts)

    def do_CONNECT(self):
        host, _, port = self.path.rpartition(":")
        if not host or (not self.allowed(host) or port != "443") and self.path not in self.typed:
            print(f"proxy: blocked {self.path}")
            return self.reply(403)
        try:
            up = socket.create_connection((self.where(host), int(port)), timeout=10)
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


class SvcProxy(Proxy):
    """The services' side: each reaches only the "hosts" of its own entry and the one the owner typed for it, with its ADMIN_TOKEN as the proxy's password."""
    timeout = 30  # as in Svc; an open tunnel waits by itself
    def hosts(self):
        try:
            key = base64.b64decode(self.headers.get("Proxy-Authorization", "").removeprefix("Basic ")).partition(b":")[2]
            name = service_of(key)
            self.typed = [*(h for n, h in list(opening) if n == name), services()[name].get("host")]  # in this order: one that is written down meanwhile is in one of them
            return [*bot_catalog()[name].get("hosts", []), *self.typed]
        except (KeyError, ValueError, OSError):  # no key or a wrong one; the installer is down
            return []


drop_web_data()
lock.load()
still_waiting()  # before any new one
threading.Thread(target=arrivals, daemon=True).start()
if TOKEN:
    threading.Thread(target=poll, args=(TOKEN, on_ai), daemon=True).start()
threading.Thread(target=poll, args=(KEEPER, on_keeper), daemon=True).start()
bg(trim_record)  # the record of questions keeps 90 days
bg(update_loop)  # is there a newer tachles? told once per new one
if not OWNER:
    try:
        name = tg("getMe", KEEPER)["username"]
    except Exception:
        name = "<keeper bot>"
    print(f"pair (once, 10 minutes; restart the keeper for a new link): https://t.me/{name}?start={PAIR[0]}\n", end="", flush=True)  # one write: no other thread's line glued to the link
else:  # after a restart, ask only for what is missing
    bg(setup)
    bg(main_topic)
    bg(ask_to_unlock)
threading.Thread(target=watch, daemon=True).start()
threading.Thread(target=clock, daemon=True).start()
threading.Thread(target=collect, daemon=True).start()
BOT_SIDE = socket.gethostbyname("keeper-bot-side")  # the api and proxy listen on the AI bot's network only, not the services'
threading.Thread(target=ThreadingHTTPServer((BOT_SIDE, 3128), Proxy).serve_forever, daemon=True).start()
for port, side in ((8082, Svc), (3128, SvcProxy)):  # the services' side
    threading.Thread(target=ThreadingHTTPServer((socket.gethostbyname("tachles_keeper"), port), side).serve_forever, daemon=True).start()
print("keeper up: api :8080, proxy :3128, services :8082")
ThreadingHTTPServer((BOT_SIDE, 8080), Api).serve_forever()
