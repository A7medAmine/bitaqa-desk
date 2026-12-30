"""Encrypted storage. Every customer is AES-256-GCM encrypted on disk.

A random key encrypts the data; your password encrypts that key. Nothing readable is
written to disk, and nobody (including you) can open the file without the password.
Customers' files (scans, documents) are in the same database, encrypted the same way, names included.
"""

import json
import os
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt


MAX_FILE = 25_000_000


def fold_name(s: str) -> str:
    """One way of writing a name, to compare two."""
    return re.sub(r"[\W_]+", " ", re.sub("[ً-ْـ]", "", s).translate(str.maketrans("أإآٱىة", "اااايه"))).strip().upper()


def _same_name(p: dict, q: dict) -> bool:
    return any(all(p.get(k + lang) and fold_name(p[k + lang]) == fold_name(q.get(k + lang) or "") for k in ("last_name_", "first_name_")) for lang in ("ar", "fr"))


def _sort_address(p: dict) -> dict:
    """There was one address, in either alphabet. Now the French one has its own place."""
    if p.get("address") and not p.get("address_fr") and re.search("[A-Za-z]", p["address"]) and not re.search("[\u0621-\u064a]", p["address"]):
        p["address_fr"], p["address"] = p["address"], ""
    return p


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
        self.db.execute("CREATE TABLE IF NOT EXISTS files (id TEXT PRIMARY KEY, person TEXT, meta BLOB, data BLOB)")
        self.db.execute("CREATE INDEX IF NOT EXISTS files_of ON files (person)")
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
            self.people = {i: _sort_address(json.loads(_open(key, b, i.encode())))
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
            self.db.execute("DELETE FROM files WHERE person=?", (pid,))
            self.db.execute("DELETE FROM people WHERE id=?", (pid,))
            self.db.commit()
            self.people.pop(pid, None)

    def by_nin(self, nin: str) -> dict | None:
        return next((p for p in self.people.values() if nin and p.get("nin") == nin), None)

    def by_card(self, number: str) -> dict | None:
        return next((p for p in self.people.values() if number and p.get("card_number") == number), None)

    def by_licence(self, number: str) -> dict | None:
        return next((p for p in self.people.values() if number and p.get("licence_number") == number), None)

    def by_person(self, fields: dict) -> dict | None:
        """The one saved customer with this name and birth date, for papers without a NIN."""
        born = fields.get("birth_date")
        found = [p for p in self.people.values() if born and p.get("birth_date") == born and _same_name(fields, p)]
        return found[0] if len(found) == 1 else None

    # Every piece is sealed with the customer and file it belongs to, so none can be moved to someone else unnoticed.
    def add_file(self, pid: str, name: str, data: bytes) -> dict:
        with self.lock:
            if not self._key:
                raise PermissionError("Locked")
            if pid not in self.people:
                raise KeyError(pid)
            if not data:
                raise ValueError("That file is empty")
            if len(data) > MAX_FILE:
                raise ValueError("That file is too big, 25 MB at most")
            name = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*\u200e\u200f\u202a-\u202e\u2066-\u2069]', " ", name).strip(" .")[:120] or "File"
            fid, meta = secrets.token_hex(8), {"name": name, "size": len(data), "at": time.time()}
            self.db.execute("INSERT INTO files VALUES (?,?,?,?)", (
                fid, pid, _seal(self._key, json.dumps(meta, ensure_ascii=False).encode(), f"{pid}/{fid}/meta".encode()),
                _seal(self._key, data, f"{pid}/{fid}/data".encode())))
            self.db.commit()
            return {"id": fid, **meta}

    def files(self, pid: str) -> list[dict]:
        with self.lock:
            if not self._key:
                raise PermissionError("Locked")
            rows = [{"id": i, **json.loads(_open(self._key, m, f"{pid}/{i}/meta".encode()))}
                    for i, m in self.db.execute("SELECT id, meta FROM files WHERE person=?", (pid,))]
            return sorted(rows, key=lambda f: -f["at"])

    def file(self, pid: str, fid: str) -> tuple[str, bytes]:
        with self.lock:
            if not self._key:
                raise PermissionError("Locked")
            row = self.db.execute("SELECT meta, data FROM files WHERE id=? AND person=?", (fid, pid)).fetchone()
            if not row:
                raise KeyError(fid)
            name = json.loads(_open(self._key, row[0], f"{pid}/{fid}/meta".encode()))["name"]
            return name, _open(self._key, row[1], f"{pid}/{fid}/data".encode())

    def delete_file(self, pid: str, fid: str) -> None:
        with self.lock:
            if not self._key:
                raise PermissionError("Locked")
            self.db.execute("DELETE FROM files WHERE id=? AND person=?", (fid, pid))
            self.db.commit()

    def search(self, q: str = "", limit: int = 60) -> list[dict]:
        words = q.lower().split()
        keys = ("last_name_fr", "first_name_fr", "last_name_ar", "first_name_ar",
                "nin", "card_number", "licence_number", "phone")
        found = [p for p in list(self.people.values())
                 if all(any(w in str(p.get(k) or "").lower() for k in keys) for w in words)]
        return sorted(found, key=lambda p: -p["updated"])[:limit]

    def backup(self) -> bytes:
        """A consistent copy of the database. Customer data in it stays encrypted."""
        with self.lock:
            return self.db.serialize()

    def backup_to(self, path: Path) -> None:
        """The same straight to a file: with the customers' files it can be too big for the memory."""
        out = sqlite3.connect(path)
        try:
            with self.lock:
                self.db.backup(out)
        finally:
            out.close()
