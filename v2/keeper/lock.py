"""The services' encryption keys, all made from the owner's passphrase. On disk: a salt and a check, never the passphrase or
a key. The main key is only in memory: here, and on RAM, a disk in memory the installer holds too, so it outlives an update
of the keeper but not a restart of the machine (or of both at once): then the owner types the passphrase again.
A machine with swap may write that memory to its disk: accepted; encrypt the swap or have none."""
import base64
import hashlib
import hmac
import json
import os
import threading

FILE = "/home/keeper/lock.json"
RAM = "/ram/key"
main = None
busy = threading.Lock()  # one unlock or forget at a time


def made(key, text):
    return hmac.new(key, text.encode(), hashlib.sha256).digest()


def load():
    """After a restart of the keeper alone: the key is still in RAM."""
    global main
    try:
        with open(RAM, "rb") as f, open(FILE) as g:
            key, check = f.read(), json.load(g)["check"]
        main = key if hmac.compare_digest(made(key, "check").hex(), check) else None
    except (OSError, ValueError, KeyError):  # none, or broken: locked, or off
        main = None


def state():
    return "open" if main else "locked" if os.path.exists(FILE) else "off"


def unlock(passphrase, new=False):
    """new: sets it, if there is none. -> is it the right one?"""
    global main
    with busy:
        if main and not new:  # typed right behind the right one
            return True
        there = os.path.exists(FILE)
        if not there and not new:  # forgotten meanwhile: a guess doesn't become the new one
            return False
        if not there:
            kept = {"salt": os.urandom(16).hex()}
        else:
            with open(FILE) as f:
                kept = json.load(f)
        key = hashlib.scrypt(passphrase.encode(), salt=bytes.fromhex(kept["salt"]), n=2**17, r=8, p=1, maxmem=2**28, dklen=32)  # 128 MB, about half a second: slow to guess
        check = made(key, "check").hex()
        if not hmac.compare_digest(kept.setdefault("check", check), check):
            return False
        if not there:
            with open(FILE + ".tmp", "w") as f:
                json.dump(kept, f)
                f.flush()
                os.fsync(f.fileno())  # without the salt all is lost
            os.replace(FILE + ".tmp", FILE)
        main = key
        try:
            with open(RAM, "wb") as f:
                f.write(key)
        except OSError as e:  # works without it; the next restart of the keeper asks again
            print(f"lock: {e}")
        return True


def forget():
    """A lost passphrase: what was encrypted stays unreadable. -> done? Not once it is open."""
    with busy:
        if state() == "locked":
            os.replace(FILE, FILE + ".old")  # remembered after all: put it back by hand
            return True


def key(service):
    """This service's own, as Fernet takes it."""
    return base64.urlsafe_b64encode(made(main, "service:" + service)).decode()
