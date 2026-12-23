"""Encrypted storage. Every customer is AES-256-GCM encrypted on disk.

A random key encrypts the data; your password encrypts that key. Nothing readable is
written to disk, and nobody (including you) can open the file without the password.
"""

import json
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt


def _derive(password: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=2**16, r=8, p=1).derive(password.encode())


def _seal(key: bytes, data: bytes, label: bytes) -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, data, label)


def _open(key: bytes, blob: bytes, label: bytes) -> bytes:
    return AESGCM(key).decrypt(blob[:12], blob[12:], label)


class Vault:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("PRAGMA secure_delete=ON")  # overwrite deleted rows
        self.db.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v BLOB)")
        self.db.execute("CREATE TABLE IF NOT EXISTS people (id TEXT PRIMARY KEY, blob BLOB)")
        self.db.commit()
        self._key: bytes | None = None
        self.people: dict[str, dict] = {}

    def _meta(self, k: str):
        row = self.db.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return row and row[0]

    @property
    def is_setup(self) -> bool:
        return self._meta("key") is not None

    @property
    def unlocked(self) -> bool:
        return self._key is not None

    def setup(self, password: str) -> None:
        with self.lock:
            if self.is_setup:
                raise ValueError("Already set up")
            if len(password) < 8:
                raise ValueError("Use at least 8 characters")
            key, salt = os.urandom(32), os.urandom(16)
            self.db.execute("INSERT INTO meta VALUES ('salt', ?)", (salt,))
            self.db.execute("INSERT INTO meta VALUES ('key', ?)",
                            (_seal(_derive(password, salt), key, b"key"),))
            self.db.commit()
            self._key = key

    def unlock(self, password: str) -> bool:
        with self.lock:
            try:
                key = _open(_derive(password, self._meta("salt")), self._meta("key"), b"key")
            except InvalidTag:
                return False
            self.people = {i: json.loads(_open(key, b, i.encode()))
                           for i, b in self.db.execute("SELECT id, blob FROM people")}
            self._key = key
            return True

    def close(self) -> None:
        with self.lock:
            self._key, self.people = None, {}

    def save(self, person: dict) -> dict:
        with self.lock:
            if not self._key:
                raise PermissionError("Locked")
            person = dict(person)
            person.setdefault("id", secrets.token_hex(8))
            person.setdefault("created", time.time())
            person.setdefault("visits", [])
            person["updated"] = time.time()
            blob = _seal(self._key, json.dumps(person, ensure_ascii=False).encode(),
                         person["id"].encode())
            self.db.execute("INSERT OR REPLACE INTO people VALUES (?,?)", (person["id"], blob))
            self.db.commit()
            self.people[person["id"]] = person
            return person

    def delete(self, pid: str) -> None:
        with self.lock:
            if not self._key:
                raise PermissionError("Locked")
            self.db.execute("DELETE FROM people WHERE id=?", (pid,))
            self.db.commit()
            self.people.pop(pid, None)

    def by_nin(self, nin: str) -> dict | None:
        return next((p for p in self.people.values() if nin and p.get("nin") == nin), None)

    def by_card(self, number: str) -> dict | None:
        return next((p for p in self.people.values() if number and p.get("card_number") == number), None)

    def search(self, q: str = "", limit: int = 60) -> list[dict]:
        words = q.lower().split()
        keys = ("last_name_fr", "first_name_fr", "last_name_ar", "first_name_ar",
                "nin", "card_number", "phone")
        found = [p for p in list(self.people.values())
                 if all(any(w in str(p.get(k) or "").lower() for k in keys) for w in words)]
        return sorted(found, key=lambda p: -p["updated"])[:limit]

    def backup(self) -> bytes:
        """A consistent copy of the database. Customer data in it stays encrypted."""
        with self.lock:
            return self.db.serialize()
