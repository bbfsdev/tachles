"""End-to-end scenarios, run by e2e/run.sh against a fresh install: the owner's side through the stand-in Telegram (TG),
the AI bot's side through the keeper's bot API (AI), checks on the containers with docker. Each step stops the run on
its first failure (the later ones build on it) and shows the keeper's last messages."""
import json
import os
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request

TG, AI, P = os.environ["TG"], os.environ["AI"], os.environ["PROJECT"]
KT, AT, OWNER = "keeper:e2e-not-a-real-token", "ai:e2e-not-a-real-token", 4242
SECRET = "E2E-SECRET-COOKIE-VALUE"  # must never show up in a log, a record or the chat
COOKIES = f"# Netscape HTTP Cookie File\n.example.com\tTRUE\t/\tTRUE\t0\tsid\t{SECRET}\n"
start = cur = 0  # the bots' calls: where the step began, and after the last one a check matched


def http(url, body=None, timeout=60):
    r = urllib.request.Request(url, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=timeout) as x:
        return json.loads(x.read() or b"null")


def calls(since):
    return http(f"{TG}/ctl/sent?since={since}")


def ctl(what, token=KT, **a):
    return http(f"{TG}/ctl/{what}", {"token": token, **a})["message_id"]


def send(text, **a):
    return ctl("message", text=text, **a)


def wait(pred, what, timeout=60, since=None):
    """since=None: after the last match, which moves on; else from there, and the order of what's seen doesn't matter."""
    global cur
    end = time.time() + timeout
    while time.time() < end:
        for c in calls(cur if since is None else since):
            if pred(c):
                if since is None:
                    cur = c["n"] + 1
                return c
        time.sleep(0.3)
    raise AssertionError(f"no {what} within {timeout}s")


def to_owner(c):
    return c["token"] == KT and c["method"] in ("sendMessage", "editMessageText") and c["params"].get("chat_id") in (OWNER, str(OWNER))


def said(pattern, timeout=60):
    return wait(lambda c: to_owner(c) and re.search(pattern, c["params"].get("text", ""), re.S), f"keeper message /{pattern}/", timeout)


def ai_said(pattern, timeout=120):
    """A message from the AI bot (its own chat) to the owner."""
    return wait(lambda c: c["token"] == AT and c["method"] == "sendMessage" and str(c["params"].get("chat_id")) == str(OWNER)
                and re.search(pattern, c["params"].get("text", ""), re.S), f"AI bot message /{pattern}/", timeout, since=start)


def deleted(mid, timeout=20):
    wait(lambda c: c["method"] == "deleteMessage" and c["params"].get("message_id") == mid, f"deletion of message {mid}", timeout, since=start)


def buttons(m):
    return [b for row in m["params"].get("reply_markup", {}).get("inline_keyboard", []) for b in row]


def tap(m, label):
    for b in buttons(m):
        if re.search(label, b["text"]) and "callback_data" in b:
            return ctl("tap", message_id=m["message_id"], data=b["callback_data"])
    raise AssertionError(f"no button /{label}/ in {[b['text'] for b in buttons(m)]}")


def fill(title, answers, timeout=60):
    """Answer the questions an action asks, by what each asks; -> the action's answer text."""
    while True:
        t = said(rf"^{re.escape(title)}:", timeout)["params"]["text"]
        if t.startswith(title + ":\n"):
            return t
        pat = next((p for p in answers if re.search(p, t, re.I)), None)
        assert pat, f"unexpected question: {t}"
        v = answers[pat]
        mid = ctl("document", name="cookies.txt", content=v[1]) if isinstance(v, tuple) else send(v)
        if "deleted from this chat" in t:
            deleted(mid)


def docker(*a):
    return subprocess.run(["docker", *a], capture_output=True, text=True).stdout


def record():
    """The keeper's record: only its shape is ever printed, never its values."""
    return json.loads(docker("exec", f"{P}-keeper-1", "cat", "/home/keeper/services.json") or "{}")


def mcp_text(svc, tool, args, timeout=200):
    """A tool call as the AI bot makes it, through the keeper -> the answer's text."""
    r = urllib.request.Request(f"{AI}/mcp/{svc}", json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}}).encode(),
                               {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    with urllib.request.urlopen(r, timeout=timeout) as x:
        out = json.loads(x.read())
    return "".join(c.get("text", "") for c in out.get("result", {}).get("content", [])) or json.dumps(out)


def mcp(tool, args, timeout=200):
    return json.loads(mcp_text("galshan", tool, args, timeout))


def menu(title="Web Browsing"):
    send("/extensions")
    tap(said("Tap to turn on"), f"^✓ {re.escape(title)}$")
    return said(rf"^{re.escape(title)}(:|$)")


def current(m):
    """A message's buttons as they are now (a tick list edits them in place)."""
    edits = [c for c in calls(0) if c["method"] == "editMessageReplyMarkup" and c["params"].get("message_id") == m["message_id"]]
    return {**m, "params": {**m["params"], **(edits[-1]["params"] if edits else {})}}


def waha(name, path, body=None):
    port = docker("port", f"{P}-{name}-waha-1", "3000").split()[0]
    return http(f"http://{port}{path}", body)


def link_whatsapp(name, title, phone):
    said(f"{re.escape(title)} is on. Now link it: Send your WhatsApp number", timeout=900)
    send(phone)
    said("Enter: E2ECODE1", timeout=300)
    assert waha(name, "/ctl/link", {})["ok"], "the gateway didn't take the webhook"
    said(f"{re.escape(title)} is linked. Your assistant can read all chats", timeout=120)


# ---- the scenarios -----------------------------------------------------------------------------------------------

def pairing():
    for _ in range(60):
        r = subprocess.run(["docker", "logs", f"{P}-keeper-1"], capture_output=True, text=True)
        if m := re.search(r"start=([\w-]{12})", r.stdout + r.stderr):
            break
        time.sleep(1)
    else:
        raise AssertionError("the keeper printed no pairing link")
    send("/start wrong-code")
    send(f"/start {m[1]}")
    said("^Paired")
    said("needs its own Telegram bot")


def stranger_ignored():
    send("/extensions", **{"from": 999})
    time.sleep(3)
    assert not [c for c in calls(start) if c["params"].get("chat_id") in (999, "999") and c["token"] == KT], "the keeper answered a stranger"


def ai_token():
    deleted(send(AT))
    said("@ai_bot is your assistant's chat")
    said("Pick your assistant")


def web_browsing_on():
    send("/extensions")
    tap(said("Tap to turn on"), "Web Browsing")
    said("Starting Web Browsing")
    said("Web Browsing is on", timeout=1500)
    g = record()["galshan"]
    assert sorted(g) == ["keys"] and sorted(g["keys"]) == ["ADMIN_TOKEN", "ASSISTANT"], f"keeper record: {sorted(g)}"


def owner_buttons():
    names = [b["text"] for b in buttons(menu())]
    for want in ("Status", "Websites", "Add website", "Sign in with a password", "Sign in with cookies", "Turn off"):
        assert want in names, f"{want} missing in {names}"


def add_website():
    m = menu()
    tap(m, "^Add website$")
    assert "example.com is allowed" in fill("Add website", {"Which website": "example.com"})
    tap(m, "^Websites$")
    said("✓ example.com")


def cookies_as_file():
    tap(menu(), "^Sign in with cookies$")
    t = fill("Sign in with cookies", {"Which website": "example.com", "short name": "demo", "cookies": ("file", COOKIES)})
    assert "Account demo saved" in t, t
    assert mcp("accounts", {}) == {"accounts": {"demo": ["example.com"]}}


def cookies_pasted():
    tap(menu(), "^Add cookies$")
    tap(said("Add cookies: Which account"), "^demo$")  # an account is a choice: buttons
    mid = send(COOKIES.replace("sid", "sid2"))
    deleted(mid)
    said("Add cookies:\nAccount demo now has cookies")


def two_accounts_one_site():
    tap(menu(), "^Sign in with cookies$")
    assert "Account demo2 saved" in fill("Sign in with cookies", {"Which website": "example.com", "short name": "demo2", "cookies": ("file", COOKIES)})
    assert mcp("accounts", {})["accounts"] == {"demo": ["example.com"], "demo2": ["example.com"]}
    o = mcp("browse", {"url": "https://example.com/"})
    assert "several accounts fit" in o.get("error", ""), o
    for n in ("demo", "demo2"):
        o = mcp("browse", {"url": "https://example.com/", "account": n})
        assert o.get("status") == 200, f"{n}: {o.get('error')}"
    o = mcp("browse", {"url": "https://www.iana.org/", "account": "demo"})
    assert "only for example.com" in o.get("error", ""), o
    tap(menu(), "^Remove account$")
    tap(said("Remove account: Which account"), "^demo2$")
    said("Remove account:\nAccount demo2 removed")


def unasked_cookies_deleted():
    deleted(send(COOKIES))
    said("^Deleted: files and cookies")
    deleted(ctl("document", name="cookies.txt", content=COOKIES))


def read_allowed_site():
    o = mcp("browse", {"url": "https://example.com/"})
    assert o.get("status") == 200 and "Example Domain" in (o.get("title") or ""), o.get("error") or o.get("title")


def ask_for_new_site(choice, expect_ok):
    out = {}
    t = threading.Thread(target=lambda: out.update(r=mcp("browse", {"url": "https://www.iana.org/"})))
    t.start()
    tap(said("Your assistant wants to read iana.org", timeout=90), choice)
    t.join(200)
    r = out.get("r", {})
    assert (r.get("status") == 200) == expect_ok, r.get("error") or r.get("status")


def denied_site_not_asked_again():
    o = mcp("browse", {"url": "https://www.iana.org/"})
    assert "didn't allow" in o.get("error", ""), o
    time.sleep(2)
    assert not [c for c in calls(start) if to_owner(c) and "iana.org" in c["params"].get("text", "")], "asked again"


def off_and_on_keeps_accounts():
    tap(menu(), "^Turn off$")
    said("Web Browsing is off", timeout=300)
    send("/extensions")
    tap(said("Tap to turn on"), "Web Browsing")
    said("Web Browsing is on", timeout=600)
    assert "demo" in mcp("accounts", {})["accounts"]


def whatsapp_on_and_linked():
    send("/extensions")
    tap(said("Tap to turn on"), "^WhatsApp$")
    said("Starting WhatsApp")
    link_whatsapp("whatsapp", "WhatsApp", "+972 50 000 0001")


def whatsapp_messages_read():
    for chat, name, body in (("111@c.us", "Alice", "hello from alice"), ("333@c.us", "Bob", "hello from bob"), ("222@g.us", "Family", "hello family")):
        assert waha("whatsapp", "/ctl/message", {"chat": chat, "name": name, "body": body})["ok"]
    time.sleep(3)  # the gateway looks up the chats' names
    t = mcp_text("whatsapp", "list_chats", {})
    assert all(n in t for n in ("111@c.us", "333@c.us", "222@g.us")), t[:300]
    assert "hello from alice" in mcp_text("whatsapp", "get_messages", {"chat_id": "111@c.us"})


def choose_chats():
    m = menu("WhatsApp")
    assert "reads all chats" in m["params"]["text"], m["params"]["text"]
    tap(m, "^Choose chats$")
    lst = said("Which chats may your assistant read")
    tap(lst, "Bob|333")
    time.sleep(1)
    tap(current(lst), "Family|222")
    time.sleep(1)
    tap(current(lst), r"^Only the ticked \(1\)$")
    said("Your assistant may read 1 chats in WhatsApp")
    t = mcp_text("whatsapp", "list_chats", {})
    assert "111@c.us" in t and "333@c.us" not in t and "222@g.us" not in t, t[:300]
    assert "hello from bob" not in mcp_text("whatsapp", "get_messages", {"chat_id": "333@c.us"})
    assert "hello family" not in mcp_text("whatsapp", "search_messages", {"query": "hello"})


def second_whatsapp():
    tap(menu("WhatsApp"), "^Add another account$")
    said("A short name for the new account")
    send("work")
    said("Starting WhatsApp – work")
    link_whatsapp("whatsapp-work", "WhatsApp – work", "+972 50 000 0002")
    assert waha("whatsapp-work", "/ctl/message", {"chat": "444@c.us", "name": "Carol", "body": "work hello"})["ok"]
    time.sleep(3)
    work, home = mcp_text("whatsapp-work", "list_chats", {}), mcp_text("whatsapp", "list_chats", {})
    assert "444@c.us" in work and "111@c.us" not in work, work[:300]
    assert "444@c.us" not in home, home[:300]
    assert "work hello" not in mcp_text("whatsapp", "search_messages", {"query": "hello"})
    r = record()
    assert all(r["whatsapp"]["keys"][k] != r["whatsapp-work"]["keys"][k] for k in r["whatsapp"]["keys"]), "the two copies share a key"


def later(f, *a):
    """f(*a) in a thread -> a function that waits for its result (or its exception)."""
    out = {}

    def go():
        try:
            out["r"] = f(*a)
        except Exception as e:
            out["e"] = e
    t = threading.Thread(target=go, daemon=True)
    t.start()
    return lambda timeout=200: (t.join(timeout), out)[1]


def asked_about(host):
    return [c for c in calls(start) if to_owner(c) and f"wants to read {host}" in c["params"].get("text", "")]


def two_questions_at_once():
    a = later(mcp, "browse", {"url": "https://www.ietf.org/"})
    q = said("wants to read ietf.org", timeout=90)
    t0 = time.time()
    assert "demo" in mcp("accounts", {})["accounts"] and time.time() - t0 < 5, "another call waited for the open question"
    b = later(mcp, "browse", {"url": "https://www.w3.org/"})(30)
    assert "busy asking" in b.get("r", {}).get("error", ""), b
    tap(q, "^Just once$")
    assert a().get("r", {}).get("status") == 200, a()
    assert not asked_about("w3.org"), "the second question reached the owner"
    b = later(mcp, "browse", {"url": "https://www.w3.org/"})
    tap(said("wants to read w3.org", timeout=90), "^Deny$")
    assert "didn't allow" in b().get("r", {}).get("error", "")


def service_restarts_while_asking():
    r = later(mcp_text, "galshan", "browse", {"url": "https://www.mozilla.org/"})
    q = said("wants to read mozilla.org", timeout=90)
    docker("restart", f"{P}-galshan-galshan-1")
    out = r(120)
    assert "e" in out or "error" in out.get("r", ""), f"the cut call answered: {out}"
    time.sleep(5)
    assert len(asked_about("mozilla.org")) == 1, "the keeper sent the cut call again: the owner was asked twice"
    tap(q, "^Allow this site$")  # a tap on the question nobody waits for any more
    send("/extensions")
    said("Tap to turn on")
    assert "demo" in mcp("accounts", {})["accounts"]
    tap(menu(), "^Websites$")
    assert "mozilla.org" not in said("^Websites:")["params"]["text"], "an answer to a dead question was saved"


def keeper_restarts():
    r = later(mcp, "browse", {"url": "https://www.python.org/"})
    said("wants to read python.org", timeout=90)
    keys = json.dumps(record(), sort_keys=True)
    docker("restart", f"{P}-keeper-1")
    out = r(120).get("r", {})
    assert "can't reach the keeper" in out.get("error", "") or "e" in r(1), f"not an unreachable keeper: {out}"
    for _ in range(30):  # the keeper is back
        try:
            urllib.request.urlopen(f"{AI}/health", timeout=5).read()
            break
        except OSError:
            time.sleep(1)
    send("/extensions")
    said("Tap to turn on", timeout=30)  # still paired: no new pairing
    assert json.dumps(record(), sort_keys=True) == keys, "the keeper's record changed"
    assert "demo" in mcp("accounts", {})["accounts"]
    r = later(mcp, "browse", {"url": "https://www.python.org/"})
    tap(said("wants to read python.org", timeout=90), "^Just once$")  # not held as denied: the owner never said no
    assert r().get("r", {}).get("status") == 200


def junk_from_a_service():
    """A service (here: from inside galshan's container, with its own key) sends the keeper bad questions."""
    def ask(body, key="$OWNER_KEY"):
        py = ("import os,sys,urllib.request as u\n"
              "r=u.Request(os.environ['ASK'],sys.stdin.buffer.read(),{'Authorization':'Bearer '+(os.environ['OWNER_KEY'] if sys.argv[1]=='own' else 'x'*43)})\n"
              "try: print(u.urlopen(r,timeout=200).status, end='')\n"
              "except u.HTTPError as e: print(e.code, end='')\n")
        return subprocess.run(["docker", "exec", "-i", f"{P}-galshan-galshan-1", "python3", "-c", py, "own" if key else "bad"],
                              input=body if isinstance(body, bytes) else json.dumps(body).encode(), capture_output=True).stdout.decode()
    assert ask({"title": "t", "options": ["a"]}, key=None) == "404", "a wrong key was let in"
    assert ask(b"not json") == "400"
    assert ask({"title": "t", "options": []}) == "400"
    assert ask({"title": "t"}) == "400"
    big = later(ask, {"title": "x" * 5000, "options": [f"o{i}" for i in range(50)]})
    q = said("Web Browsing: x+", timeout=30)
    assert len(buttons(q)) <= 6 and len(q["params"]["text"]) < 700, (len(buttons(q)), len(q["params"]["text"]))
    assert ask({"title": "again", "options": ["a"]}) == "429", "a second open question was let through"
    tap(q, "^o0$")
    assert big(60).get("r") == "200"


def oversized_file():
    tap(menu(), "^Sign in with cookies$")
    said("Which website")
    send("example.com")
    said("short name")
    send("big")
    said("Send the file")
    deleted(mid := ctl("document", name="cookies.txt", content="x" * 300000))
    said("That file is too big")
    send("/extensions")  # a command ends the wait
    said("Tap to turn on")
    assert "big" not in mcp("accounts", {})["accounts"]


def stray_taps():
    m = menu()
    ctl("tap", message_id=m["message_id"], data=buttons(m)[0]["callback_data"], **{"from": 999})  # a stranger's tap
    time.sleep(2)
    assert not [c for c in calls(start) if to_owner(c) and c["n"] > m["n"]], "a stranger's tap did something"
    send("/extensions")
    lst = said("Tap to turn on")
    tap(lst, "Web Browsing")
    said(r"^Web Browsing$")
    n = len(calls(0))
    tap(lst, "Web Browsing")  # the same list again: only the first tap counts
    time.sleep(2)
    assert not [c for c in calls(n) if to_owner(c) and c["method"] == "sendMessage"], "a second tap on a used list did something"


def claude_on():
    send("/extensions")
    tap(said("Tap to turn on"), "^Claude$")
    said("Starting Claude")
    said("Claude is ready. Open @ai_bot", timeout=1500)


def ai_result(pattern):
    """The bot's answer after a tool call. Service tools need no OK by design (bridge.js allowedTools), but when Claude
    Code asks anyway (its auto mode can't run against the fake API), the owner taps Yes."""
    n = len(calls(0))
    for _ in range(120):
        if r := [c for c in calls(n) if c["token"] == AT and c["method"] == "sendMessage" and re.search(pattern, c["params"].get("text", ""), re.S)]:
            return r[0]
        for q in [c for c in calls(n) if to_owner(c) and c["method"] == "sendMessage" and c["params"].get("text", "").startswith("The bot asks")]:
            tap(q, "^Yes$")
            n = max(n, q["n"] + 1)
        time.sleep(1)
    raise AssertionError(f"no AI bot result /{pattern}/")


def bot_answers():
    send("hello from the owner", token=AT)
    ai_said("e2e echo: hello from the owner")


def bot_browses():
    send("e2e: read https://example.com/", token=AT)
    ai_result("RESULT: .*Example Domain")


def bot_reads_whatsapp_as_allowed():
    send("e2e: chats", token=AT)
    t = ai_result("RESULT: ")["params"]["text"]
    assert "111@c.us" in t and "333@c.us" not in t, t[:300]


def no_secrets_leaked():
    where = {"keeper record": json.dumps(record())}
    for c in docker("ps", "-a", "--format", "{{.Names}}").split():
        if c.startswith(P):
            r = subprocess.run(["docker", "logs", c], capture_output=True, text=True)
            where[f"{c} log"] = r.stdout + r.stderr
    where["keeper transcript"] = docker("exec", f"{P}-keeper-1", "cat", "/home/keeper/transcript.txt")
    where["chat"] = json.dumps([c["params"].get("text", "") for c in calls(0)])
    bad = [w for w, text in where.items() if SECRET in text or AT in text]
    assert not bad, f"a secret shows in: {bad}"


STEPS = [
    ("pairing with the code from the keeper's log", pairing),
    ("a stranger gets no answer", stranger_ignored),
    ("the AI bot's token: checked, kept, deleted from the chat", ai_token),
    ("Web Browsing turned on: built, started, keeper keeps its keys only", web_browsing_on),
    ("galshan's own buttons in its menu", owner_buttons),
    ("Add website, then Websites lists it", add_website),
    ("Sign in with cookies sent as a file: deleted, account listed", cookies_as_file),
    ("Add cookies pasted as text: deleted, added", cookies_pasted),
    ("two accounts on one site: must name one; each works; refused off its site; remove one", two_accounts_one_site),
    ("cookies nobody asked for: deleted", unasked_cookies_deleted),
    ("the AI reads an allowed site with no question", read_allowed_site),
    ("a new site asks the owner: Just once -> read", lambda: ask_for_new_site("^Just once$", True)),
    ("a new site asks the owner: Deny -> refused", lambda: ask_for_new_site("^Deny$", False)),
    ("a denied site is refused without asking again", denied_site_not_asked_again),
    ("Turn off and on: accounts kept", off_and_on_keeps_accounts),
    ("WhatsApp turned on and linked with a phone code", whatsapp_on_and_linked),
    ("WhatsApp messages reach the assistant, all chats", whatsapp_messages_read),
    ("Choose chats: the assistant reads only the ticked one", choose_chats),
    ("a second WhatsApp (work): own keys, own chats, no crossing", second_whatsapp),
    ("two questions at once: one reaches the owner, the other is told busy; other calls don't wait", two_questions_at_once),
    ("galshan restarts while asking: the cut call fails once, a late tap saves nothing", service_restarts_while_asking),
    ("the keeper restarts: still paired, record kept, an unanswered question isn't a no", keeper_restarts),
    ("junk questions from a service: wrong key, bad bodies, huge ones cut, a second refused", junk_from_a_service),
    ("an oversized file: deleted, refused, nothing saved", oversized_file),
    ("stray taps: a stranger's does nothing, a used list's second tap does nothing", stray_taps),
    ("Claude turned on: the real bot built and started", claude_on),
    ("the owner writes to the bot; it answers through the keeper", bot_answers),
    ("the bot reads a website with the browse tool, through the keeper", bot_browses),
    ("the bot reads WhatsApp: only the chosen chat", bot_reads_whatsapp_as_allowed),
    ("no secret in any log, record, transcript or chat message", no_secrets_leaked),
]

passed = 0
for name, f in STEPS:
    start = cur = len(calls(0))
    t0 = time.time()
    try:
        f()
    except Exception as e:
        print(f"FAIL {name} ({time.time() - t0:.0f}s): {e}")
        if not isinstance(e, AssertionError):
            traceback.print_exc()
        print("  the keeper's last messages:")
        for c in [c for c in calls(0) if to_owner(c)][-8:]:
            print("   ", json.dumps(c["params"].get("text", ""))[:200], [b["text"] for b in buttons(c)] or "")
        break
    passed += 1
    print(f"PASS {name} ({time.time() - t0:.0f}s)")
print(f"\n{passed}/{len(STEPS)} steps passed")
sys.exit(passed != len(STEPS))
