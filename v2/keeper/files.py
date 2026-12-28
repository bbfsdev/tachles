"""Files in Telegram's messages: what came with one, its name, and how one goes out. No AI, and no file is opened here."""
import re

IN, OUT = 20_000_000, 50_000_000  # bytes: Telegram gives a bot no bigger ones, and takes no bigger ones
PICTURE = 10_000_000  # a bigger one goes as a document
KINDS = {"document": "", "photo": "jpg", "voice": "ogg", "audio": "mp3", "video": "mp4", "video_note": "mp4"}  # what a message may hold, and how it's called without a name of its own
SHOWN = {"photo": "jpg jpeg png webp", "voice": "ogg oga opus", "video": "mp4", "audio": "mp3 m4a"}  # sent so, Telegram shows or plays it


def media(m):
    """-> (kind, Telegram's data about it), or None. A photo comes in several sizes: the largest."""
    return next(((k, m[k][-1] if k == "photo" else m[k]) for k in KINDS if m.get(k)), None)


def named(kind, f, n):
    """Its name, which someone else may have chosen: no path, no quotes or brackets that end what the keeper writes around it."""
    name = f.get("file_name") or f"{kind}-{n}.{KINDS[kind] or 'bin'}"
    return re.sub(r"[\x00-\x1f\x7f/\\«»\[\]\u200b-\u200f\u2028-\u202e\u2060-\u2069]", "_", name).encode()[-150:].decode(errors="ignore")  # a disk takes names of up to 255 bytes


def told(kind, f, name):
    """What the session reads about it."""
    s = f.get("duration")
    size = f"{f['file_size'] / 1e6:.1f} MB" if f.get("file_size") else ""
    return ", ".join(x for x in (f"{'video' if kind == 'video_note' else kind} «{name}»", size, f"{s // 60}:{s % 60:02}" if s is not None else "") if x)


def sender(origin):
    """Who wrote a forwarded message, by the name they gave themselves."""
    who = origin.get("sender_user") or origin.get("sender_chat") or origin.get("chat") or {}
    return origin.get("sender_user_name") or who.get("title") or f"{who.get('first_name', '')} {who.get('last_name', '')}".strip() or "someone"


def way(f):
    """How a file goes out: as what Telegram can show, by its name."""
    end = f["name"].rpartition(".")[2].lower()
    kind = next((k for k, ends in SHOWN.items() if end in ends.split()), "document")
    return "document" if kind == "photo" and len(f["data"]) > PICTURE else kind


def numbers(q):
    """The files named in a session's call of a service's tool: its arguments file (a number) and files (a list)."""
    args = q.get("params", {}).get("arguments") if isinstance(q, dict) and q.get("method") == "tools/call" else None
    args = args if isinstance(args, dict) else {}
    some = [args.get("file"), *(args["files"] if isinstance(args.get("files"), list) else [])]
    return {x for x in some if type(x) is int}
