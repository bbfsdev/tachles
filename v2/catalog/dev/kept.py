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
        self.key, self.asked, self.loaded = None, 0, False
        self.web = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def ask(self):
        """The key, always the same one; None while the owner has set no passphrase."""
        try:
            with self.web.open(urllib.request.Request(self.keeper + "/key", headers={"Authorization": f"Bearer {os.environ['ADMIN_TOKEN']}"}), timeout=10) as r:
                self.key = Fernet(json.load(r)["key"])
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as e:
            code = getattr(e, "code", None)
            if code == 404:
                self.key = None
            elif not self.key:  # with it in memory all goes on
                raise Locked("Locked: type your passphrase in the keeper chat" if code == 423 else "What this service keeps can't be opened now, the keeper gives no key: try again") from None
        self.asked = time.time()

    def load(self):
        """Before each use."""
        with self.lock:
            if self.loaded and (self.key or time.time() - self.asked < 3600):
                return
            try:
                self.ask()
            except Locked:
                if self.loaded:
                    return
                raise
            raw = b""
            if os.path.exists(self.file):
                with open(self.file, "rb") as f:
                    raw = f.read()
            plain = not raw or raw[:1] == b"{"
            if not self.loaded:
                try:
                    self.update(json.loads(raw or b"{}") if plain else json.loads(self.key.decrypt(raw)) if self.key else self.aside())
                except InvalidToken:
                    self.aside()
                self.loaded = True
            if self.key and raw and plain:  # the owner has set a passphrase since
                self.write()

    def aside(self):
        """Another passphrase, or a wrong restore: start empty, but the old file stays."""
        os.replace(self.file, f"{self.file}.{time.time_ns()}.locked")
        return {}

    def write(self):
        data = json.dumps(self).encode()
        with open(os.open(self.file + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
            f.write(self.key.encrypt(data) if self.key else data)
        os.replace(self.file + ".new", self.file)

    def save(self, **new):
        with self.lock:
            self.load()
            self.ask()
            self.update(new)
            self.write()

    def forget(self):
        """The owner's: also while it is locked."""
        with self.lock:
            self.clear()
            self.loaded = False
            d, name = os.path.split(self.file)
            for x in os.listdir(d):
                if x.startswith(name):
                    os.remove(f"{d}/{x}")
