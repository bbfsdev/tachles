"""A stand-in for Claude's Messages API, for end-to-end runs: HTTPS on 443 (the bot reaches it through the keeper's
proxy, as it reaches the real one), scripted answers so the real bot (bridge.js + Claude Code) runs end to end:
  "e2e: read <url>"  -> a call to the browse tool, then "RESULT: <what it returned>"
  "e2e: chats"       -> a call to WhatsApp's list_chats, then "RESULT: ..."
  "e2e: run <command>", "e2e: search", "e2e: fetch" -> a call to Bash, WebSearch, WebFetch, then "RESULT: ..."
  "e2e: open <type> <name> <text>" -> the mailbox's open; "e2e: who else" -> its who; "e2e: closed" -> who's closed ones
  a [mailbox] line   -> read; then by what the message says: "job: <x>" is answered "did <x>", "file: <n>" fetches it,
                        "ping" is answered "ping" (for ever), "broken job" makes every later answer an error, else "RESULT: ..."
  "e2e: tool <name> <json>" -> a call to that mailbox tool; "e2e: skill <name>" or a [timer] line -> the Skill tool, then "RESULT: <mark-... in its text>"
  the sorter's text  -> a JSON list, by what each event says (see answer)
  "e2e: who"         -> whether the bot's own instructions (bot/CLAUDE.md) came along
  anything else      -> "e2e echo: <the message>"."""
import itertools
import json
import re
import ssl
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def text_of(content):
    """The text of a message, without the notes Claude Code adds (<system-reminder>...</system-reminder>)."""
    t = content if isinstance(content, str) else "\n".join(b.get("text", "") for b in content if b.get("type") == "text")
    return re.sub(r"<system-reminder>.*?</system-reminder>", "", t, flags=re.S)


def answer(req):
    """-> ("text", str) or ("tool", name, input). MCP tools come deferred: look one up with ToolSearch first."""
    whole = "\n".join(text_of(m.get("content") or "") for m in req.get("messages") or [])
    if "Answer with only a JSON list" in whole:  # the sorter (keeper/events.py): each event says what it is, "e2e task <name>", "e2e update <address>", "e2e news"
        if req.get("tools"):
            return "text", "the sorter has tools"
        out = []
        for e in map(json.loads, re.findall(r'^\{"id": .*\}$', whole, re.M)):
            m = re.search(r"e2e (task|update|news)(?: (\S+))?", e["text"])
            kind, arg = m.groups() if m else ("nothing", "")
            out.append({"events": [e["id"]], "is": kind, "name": arg, "task": arg, "title": f"Do {arg}", "pri": "P1", "text": f"about: {e['text']}"})
        return "text", json.dumps(out)
    if not req.get("tools"):  # a side request (the chat's title, a summary): plain text
        return "text", "e2e"
    msgs = req.get("messages") or [{}]
    blocks_ = lambda m: m.get("content") if isinstance(m.get("content"), list) else []
    after = len(msgs) - next((i for i, m in enumerate(reversed(msgs)) if m.get("role") == "assistant"), len(msgs))
    if any('"text": "broken job"' in text_of(b.get("content")) for m in msgs for b in blocks_(m) if b.get("type") == "tool_result"):
        return "fail", ""  # who read that: every answer after it fails
    results = [b for m in msgs[after:] for b in blocks_(m) if b.get("type") == "tool_result"
               and b.get("tool_use_id") not in answered]  # new since the last answer (Claude Code may send old ones again)
    used = {b["id"]: b["name"] for m in msgs for b in blocks_(m) if b.get("type") == "tool_use"}
    answered.update(b.get("tool_use_id") for b in results)
    if results and used.get(results[-1].get("tool_use_id")) != "ToolSearch":
        c = results[-1].get("content")
        if used.get(results[-1].get("tool_use_id")) == "Skill":
            loaded = [t for m in msgs for b in blocks_(m) if b.get("type") == "text" and "Base directory for this skill" in (t := b["text"])]
            return "text", "RESULT: " + (text_of(c)[:200] if results[-1].get("is_error") or not loaded else " ".join(re.findall(r"mark-\w+", loaded[-1])))
        if used.get(results[-1].get("tool_use_id")) == "mcp__mailbox__read" and (got := re.search(r"\[\{.*\}\]", text_of(c), re.S)):
            m = json.loads(got[0])[-1]
            if j := re.match(r"job: (.*)", m["text"]):
                return "tool", "mcp__mailbox__send", {"to": m["from"], "kind": "answer", "text": "did " + j[1], "re": m["id"]}
            if j := re.match(r"file: (\d+)", m["text"]):
                return "tool", "Bash", {"command": f"mailfile get {j[1]}", "description": "e2e"}
            if m["text"] == "ping":
                return "tool", "mcp__mailbox__send", {"to": m["from"], "kind": "question", "text": "ping"}
        return "text", "RESULT: " + " ".join((text_of(c) if c else "").split())[:1500]
    pieces = [t for m in msgs if m.get("role") == "user" for b in (blocks_(m) or [{"type": "text", "text": m.get("content") or ""}])
              if b.get("type") == "text" and (t := text_of([b]).strip()) and t != "Tool loaded."]
    said = pieces[-1] if pieces else ""  # the owner's last words (Claude Code merges them with tool replies)
    tools = {t.get("name", "") for t in req.get("tools") or []}
    want = (("mcp__mailbox__read", {}) if said.startswith("[mailbox]") else
            ("mcp__mailbox__" + m[1], json.loads(m[2])) if (m := re.search(r"e2e: tool (\w+) (\{.*\})", said)) else
            (f"mcp__{m[1]}__{m[2]}", json.loads(m[3])) if (m := re.search(r"e2e: use (\w+) (\w+) (\{.*\})", said)) else
            ("Skill", {"skill": m[1]}) if (m := re.search(r"^\[timer\].*recipe ([\w-]+)|e2e: skill ([\w-]+)", said)) and m[1] else
            ("Skill", {"skill": m[2]}) if m else
            ("mcp__mailbox__open", {"type": m[1], "name": m[2], "title": m[2], "text": m[3]}) if (m := re.search(r"e2e: open (\S+) (\S+) (.+)", said)) else
            ("mcp__mailbox__send", {"to": m[1], "kind": "note", "text": m[3], "file": int(m[2])}) if (m := re.search(r"e2e: send (\S+) (\d+) (.+)", said)) else
            ("mcp__mailbox__show", {"file": int(m[1])}) if (m := re.search(r"e2e: show (\d+)", said)) else
            ("mcp__mailbox__close", {"address": m[1]}) if (m := re.search(r"e2e: close (\S+)", said)) else
            ("mcp__mailbox__done", {"evidence": m[1]}) if (m := re.search(r"e2e: done (.+)", said)) else
            ("mcp__mailbox__topic", {"address": m[1]}) if (m := re.search(r"e2e: topic (\S+)", said)) else
            ("mcp__mailbox__who", {}) if "e2e: who else" in said else
            ("mcp__mailbox__who", {"which": "closed"}) if "e2e: closed" in said else
            ("mcp__galshan__browse", {"url": m[1]}) if (m := re.search(r"e2e: read (\S+)", said)) else
            ("mcp__whatsapp__list_chats", {}) if "e2e: chats" in said else
            ("Bash", {"command": m[1], "description": "e2e"}) if (m := re.search(r"e2e: run (.+)", said)) else
            ("WebSearch", {"query": "e2e query"}) if "e2e: search" in said else
            ("WebFetch", {"url": "https://example.com/", "prompt": "e2e"}) if "e2e: fetch" in said else None)
    if want and want[0] in tools:
        return "tool", *want
    if want and not results:
        return "tool", "ToolSearch", {"query": "select:" + want[0]}
    if "e2e: who" in said:
        return "text", "RESULT: " + ("the bot's rules" if "You are a personal assistant bot" in json.dumps(req) else "no rules")
    lines = [x.strip() for x in said.splitlines() if x.strip() and not x.startswith("<")]
    return "text", "e2e echo: " + " ".join(lines)


ids = itertools.count()
answered = set()


def blocks(a):
    if a[0] == "text":
        return [{"type": "text", "text": a[1]}], "end_turn"
    return [{"type": "tool_use", "id": f"toolu_e2e{next(ids)}", "name": a[1], "input": a[2]}], "tool_use"


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        print("GET", self.path, flush=True)
        self.send(200, {})

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        path = self.path.split("?")[0]
        if path.endswith("/count_tokens"):
            return self.send(200, {"input_tokens": 10})
        if not path.endswith("/v1/messages"):
            print("POST", self.path, flush=True)
            return self.send(200, {})
        with open(f"/tmp/req-{len(req.get('tools') or [])}.json", "w") as f:  # what Claude Code sent, by tool count
            json.dump(req, f)
        if (a := answer(req))[0] == "fail":
            return self.send(400, {"type": "error", "error": {"type": "invalid_request_error", "message": "e2e failure"}})
        content, stop = blocks(a)
        print("messages:", a[0], a[1][:80], flush=True)
        msg = {"id": "msg_e2e", "type": "message", "role": "assistant", "model": req.get("model", "claude"), "content": content,
               "stop_reason": stop, "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 10}}
        if not req.get("stream"):
            return self.send(200, msg)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        ev = lambda t, d: self.wfile.write(f"event: {t}\ndata: {json.dumps({'type': t, **d})}\n\n".encode())
        ev("message_start", {"message": {**msg, "content": [], "stop_reason": None}})
        for i, b in enumerate(content):
            if b["type"] == "text":
                ev("content_block_start", {"index": i, "content_block": {"type": "text", "text": ""}})
                ev("content_block_delta", {"index": i, "delta": {"type": "text_delta", "text": b["text"]}})
            else:
                ev("content_block_start", {"index": i, "content_block": {**b, "input": {}}})
                ev("content_block_delta", {"index": i, "delta": {"type": "input_json_delta", "partial_json": json.dumps(b["input"])}})
            ev("content_block_stop", {"index": i})
        ev("message_delta", {"delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 10}})
        ev("message_stop", {})
        self.wfile.flush()
        self.close_connection = True


srv = ThreadingHTTPServer(("", 443), H)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain(sys.argv[1], sys.argv[2])
srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
print("fakeclaude up", flush=True)
srv.serve_forever()
