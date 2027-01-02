"""Audio & Video for tachles (catalog/README.md is the contract): one tool, cut. A file number in; its length, or pieces cut
by timecodes out as new file numbers (to transcribe, show or send). Only ffprobe and ffmpeg, with fixed arguments and no
shell; the files come from the keeper for the call that names them, and nothing else is reached. It asks nothing: no file
leaves the owner's hands here."""
import hmac
import http.client
import json
import os
import re
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEEPER = os.environ.get("KEEPER", "http://tachles_keeper:8082")
TMP = os.environ.get("DATA", "/data") + "/tmp"
BIG = 1_000_000_000  # the keeper's limit for one file
CALL = 330  # seconds of a call: the keeper gives up on it at 400
TC = re.compile(r"(\d{1,2}:)?(\d{1,2}:)?\d{1,2}(\.\d{1,3})?")
FORMATS = {"mp3": ["-vn", "-c:a", "libmp3lame", "-q:a", "4"],  # small, plays everywhere
           "m4a": ["-vn", "-c:a", "aac", "-b:a", "128k"],
           "wav": ["-vn", "-c:a", "pcm_s16le"],
           "mp4": ["-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-c:a", "aac", "-b:a", "128k"]}
web = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # the keeper is next door
began = threading.local()  # began.call: the call's X-Call


class Refused(Exception):
    """Said to the caller as it is."""


def seconds(tc):
    if not TC.fullmatch(str(tc).strip()):
        raise Refused(f"Not a timecode: {str(tc)[:20]!r} (SS, MM:SS or H:MM:SS)")
    s = 0.0
    for part in str(tc).strip().split(":"):
        s = s * 60 + float(part)
    return s


def stamp(s):
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def slug(s, n=40):
    return re.sub(r"[^\w.-]+", "_", s or "").strip("_.")[:n]


def keeper(req, timeout=200):
    req.add_header("Authorization", f"Bearer {os.environ['ADMIN_TOKEN']}")
    req.add_header("X-Call", began.call)
    return web.open(req, timeout=timeout)


def take(number, path):
    """The file the call names, to the disk here -> its name"""
    try:
        with keeper(urllib.request.Request(f"{KEEPER}/file/{int(number)}")) as r, open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as out:
            size, got = int(r.headers.get("Content-Length") or 0), 0
            if size > BIG:
                raise Refused("The file is over 1 GB")
            while chunk := r.read(1 << 20):
                got += len(chunk)
                out.write(chunk)
            if size and got != size:
                raise Refused("The file came cut short: try again")
            m = re.search(r'name="?([^";]+)', r.headers.get("Content-Type") or "")
            return urllib.parse.unquote(m[1]) if m else f"file-{int(number)}"
    except urllib.error.HTTPError as e:
        raise Refused({404: "No such file for this call: give its number as file"}.get(e.code, f"The keeper answered {e.code} for the file")) from None
    except (OSError, http.client.HTTPException) as e:
        raise Refused(f"The file didn't come ({type(e).__name__})") from None


def keep(path, name):
    """A piece to the keeper, for the session that called -> its number"""
    with open(path, "rb") as f:
        req = urllib.request.Request(f"{KEEPER}/file?name={urllib.parse.quote(name, safe='')}", f, {"Content-Length": str(os.path.getsize(path))})
        try:
            with keeper(req) as r:
                return int(r.read(100))
        except urllib.error.HTTPError as e:
            raise Refused({413: "A piece is too big, or the keeper has no room"}.get(e.code, f"The keeper answered {e.code} for a piece")) from None
        except (OSError, ValueError, http.client.HTTPException):
            raise Refused("A piece didn't get through to the keeper") from None


def length(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", "--", path], capture_output=True, timeout=60)
    try:
        return float(json.loads(r.stdout)["format"]["duration"])
    except (ValueError, KeyError, TypeError):
        raise Refused("ffmpeg can't read this file as audio or video") from None


def cut(file=None, pieces=None, format=None):
    if not getattr(began, "call", None):
        raise Refused("Files go only with a call from the assistant")
    if file is None:
        raise Refused("file: the number of a saved recording")
    fmt = format or "mp3"
    if fmt not in FORMATS:
        raise Refused(f"format: one of {', '.join(FORMATS)}")
    pieces = pieces or []
    if not isinstance(pieces, list) or len(pieces) > 50 or not all(isinstance(p, dict) for p in pieces):
        raise Refused("pieces: a list of up to 50 {start, end, name?}")
    work = f"{TMP}/{os.urandom(6).hex()}"
    os.makedirs(work, mode=0o700)
    try:
        name = take(file, f"{work}/in")
        total = length(f"{work}/in")
        if not pieces:
            return f"{name}: {stamp(total)} long."
        spans = []
        for i, p in enumerate(pieces, 1):
            start, end = seconds(p.get("start", "")), seconds(p.get("end", ""))
            if not 0 <= start < end:
                raise Refused(f"Piece {i}: its start must be before its end")
            if start >= total:
                raise Refused(f"Piece {i} starts after the end of the file ({stamp(total)})")
            spans.append((start, min(end, total), slug(str(p.get("name") or ""))))
        base, out = slug(os.path.splitext(name)[0]) or "file", []
        for i, (start, end, label) in enumerate(spans, 1):
            left = began.at + CALL - time.time()
            if left < 10:
                raise Refused(f"Out of time after {i - 1} piece(s): ask for the rest in another call" + (f" ({', '.join(out)})" if out else ""))
            piece = f"{work}/{i}.{fmt}"
            try:
                r = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-ss", str(start), "-t", str(end - start), "-i", f"{work}/in", *FORMATS[fmt], "-y", piece],
                                   capture_output=True, timeout=left)
            except subprocess.TimeoutExpired:
                raise Refused(f"Out of time in piece {i}: ask for shorter pieces, or mp3 instead of mp4" + (f" (done: {', '.join(out)})" if out else "")) from None
            if r.returncode or not os.path.exists(piece):
                raise Refused(f"Piece {i}: ffmpeg failed: {r.stderr.decode(errors='replace').strip()[-200:]}")
            mb = os.path.getsize(piece) / 1e6
            number = keep(piece, f"{base}-{i:02d}{'-' + label if label else ''}.{fmt}")
            os.remove(piece)
            out.append(f"{i}. {stamp(start)}–{stamp(end)}: file {number} ({mb:.1f} MB{', over the 50 MB that Telegram takes' if mb > 50 else ''})")
        return f"{name} ({stamp(total)} long), {len(out)} piece(s):\n" + "\n".join(out)
    finally:
        shutil.rmtree(work, ignore_errors=True)


TOOL = {"name": "cut", "description": "Cut pieces out of a saved audio or video file (a recording, a voice note, a file from a chat, Drive or Zoom) by timecodes; "
        "each piece comes back as a file number, to transcribe, show or send. With no pieces it only tells the file's length.",
        "inputSchema": {"type": "object", "required": ["file"], "properties": {
            "file": {"type": "integer", "description": "The file's number"},
            "pieces": {"type": "array", "maxItems": 50, "items": {"type": "object", "required": ["start", "end"], "properties": {
                "start": {"type": "string", "description": "SS, MM:SS or H:MM:SS, optional .fraction"}, "end": {"type": "string"},
                "name": {"type": "string", "description": "A short name for the piece"}}}},
            "format": {"enum": list(FORMATS), "description": "mp3 (default), m4a, wav, or mp4 (keeps the video)"}}}}


def mcp(msg):
    method, params = msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}}, "serverInfo": {"name": "media", "version": "1"}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method != "tools/call":
        return None
    began.at = time.time()
    try:
        if params.get("name") != "cut":
            raise Refused("Unknown tool")
        return {"content": [{"type": "text", "text": cut(**(params.get("arguments") or {}))}]}
    except Refused as e:
        text = str(e)
    except (TypeError, ValueError, OSError) as e:
        print(f"cut: {type(e).__name__}")
        text = "Wrong arguments, or the file couldn't be worked on"
    return {"content": [{"type": "text", "text": text}], "isError": True}


def sweep():
    """What a crash left behind goes at the start"""
    shutil.rmtree(TMP, ignore_errors=True)
    os.makedirs(TMP, exist_ok=True)


class H(BaseHTTPRequestHandler):
    timeout = 60

    def log_message(self, *a):
        pass

    def reply(self, code, obj=None):
        data = b"" if obj is None else json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if self.path.partition("?")[0] != "/mcp":
            return self.reply(404)
        if not hmac.compare_digest((self.headers.get("Authorization") or "").encode(), f"Bearer {os.environ['ASSISTANT']}".encode()):
            return self.reply(401)
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 100000)))
            assert isinstance(body, dict)
        except (ValueError, AssertionError):
            return self.reply(400)
        if "id" not in body:
            return self.reply(202)
        began.call = self.headers.get("X-Call")
        r = mcp(body)
        self.reply(200, {"jsonrpc": "2.0", "id": body["id"], **({"error": {"code": -32601, "message": "no such method"}} if r is None else {"result": r})})

    def do_GET(self):
        self.reply(404)


if __name__ == "__main__":
    sweep()
    ThreadingHTTPServer(("", 8000), H).serve_forever()
