"""What a service keeps in its one file, encrypted with its own key from the keeper (catalog/README.md, Storage)."""
import http.client
import json
import os
import threading
import time
import urllib.error
import urllib.request

from cryptography.fernet import Fernet, InvalidToken


class Locked(OSError):
    """Nothing can be read or saved now: not the same as nothing there."""


class Kept(dict):
    def __init__(self, file, keeper):
        self.file, self.keeper, self.lock = file, keeper, threading.RLock()
        self.key, self.next, self.loaded, self.unsaved = None, 0, False, False  # next: when to ask for the key again
        self.web = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def ask(self):
        """The key, the same one as long as the passphrase is; None while the owner has set none (or forgot it: what is in memory is then kept as it is)."""
        was = self.key
        try:
            with self.web.open(urllib.request.Request(self.keeper + "/key", headers={"Authorization": f"Bearer {os.environ['ADMIN_TOKEN']}"}), timeout=10) as r:
                key = json.load(r)["key"]
                Fernet(key)
            self.key, self.next = key, time.time() + 3600
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as e:
            code = getattr(e, "code", None)
            self.next = time.time() + (3600 if code == 404 else 30)
            if code == 404:
                self.key = None
            elif not self.key:  # with it in memory all goes on
                raise Locked("Locked: type your passphrase in the keeper chat" if code == 423 else "What this service keeps can't be opened now, the keeper gives no key: try again") from None
        if self.loaded and self.key != was:
            self.unsaved = True

    def load(self):
        """Before each use; also writes what couldn't be written before."""
        with self.lock:
            if self.loaded and time.time() < self.next:
                return
            try:
                self.ask()
            except Locked:
                if self.loaded:
                    return
                raise
            if not self.loaded:
                raw = b"{}"
                if there := os.path.exists(self.file):
                    with open(self.file, "rb") as f:
                        raw = f.read()
                plain = raw[:1] == b"{"
                try:
                    if not plain and not self.key:
                        raise InvalidToken
                    self.update(json.loads(raw if plain else Fernet(self.key).decrypt(raw)))
                    self.unsaved = bool(self.key and there and plain)  # plain, but the owner has set a passphrase since
                except (InvalidToken, ValueError):  # another passphrase, a wrong restore, a broken file: start empty, the old one stays
                    os.replace(self.file, f"{self.file}.{time.time_ns()}.locked")
                self.loaded = True
            if self.unsaved:
                try:
                    self.write()
                except OSError as e:
                    print(f"not saved yet: {type(e).__name__}")

    def write(self):
        self.next, data = min(self.next, time.time() + 30), json.dumps(self).encode()  # if it fails, soon again
        with open(os.open(self.file + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
            f.write(Fernet(self.key).encrypt(data) if self.key else data)
            f.flush()
            os.fsync(f.fileno())  # else a power cut could leave the new name with nothing in it
        os.replace(self.file + ".new", self.file)
        self.next, self.unsaved = time.time() + 3600, False

    def save(self, **new):
        """If it can't be written now, it holds in memory, and load writes it later."""
        with self.lock:
            self.load()
            self.update(new)
            self.unsaved = True
            self.ask()
            self.write()

    def forget(self):
        """The owner's: also while it is locked."""
        with self.lock:
            self.clear()
            self.loaded = self.unsaved = False
            d, name = os.path.split(self.file)
            for x in os.listdir(d):
                if x.startswith(name):
                    os.remove(f"{d}/{x}")
