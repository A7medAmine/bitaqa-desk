"""Bitaqa Desk server. Two separate doors:

    127.0.0.1:8777   the desk app and the browser extension (this PC only)
    Wi-Fi:8778       the phone (page or app), HTTPS: sends photos, and may correct the scans it sent while they are
                     open. Never the saved customers
    127.0.0.1:8779   the same phone page for a phone on a USB cable (adb reverse)
"""

import hashlib
import json
import logging
import os
import re
import secrets
import socket
import sqlite3
import ssl
import sys
import threading
import time
import webbrowser
from base64 import urlsafe_b64encode
from datetime import date, datetime, timedelta, timezone
from functools import cached_property, lru_cache
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from shutil import copyfileobj
from urllib.parse import parse_qs, quote, urlsplit

import segno

from . import account, clip, latin, licence, netguard, update
from .vault import MAX_FILE, Vault
# reader and typed are imported where they are used: they load the card reading libraries, and the page
# should not wait for those.

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
INSTALLED = getattr(sys, "frozen", False)  # running from Setup.exe, not from the source folder
# Installed: customers live apart from the program, so updating or removing it never touches them.
DATA = Path(os.environ.get("BITAQA_DATA") or
            (Path(os.environ["LOCALAPPDATA"]) / "Bitaqa Desk" if INSTALLED else ROOT / "data"))
EXTENSION = (Path(sys.executable).parent if INSTALLED else ROOT) / "extension"
DESK = int(os.environ.get("BITAQA_PORT") or 8777)  # another port is only for testing
WIFI, USB = DESK + 1, DESK + 2
PAIR_LIFE = 120
LIVE = 8  # seconds: the phone app and the extension ask for news more often than this while they are open
STATIC = {"desk.css": "text/css", "desk.js": "text/javascript", "icon.ico": "image/x-icon", "icons.svg": "image/svg+xml",
          "latin.woff2": "font/woff2", "arabic.woff2": "font/woff2"}
MAX_BODY = MAX_FILE
IDLE_LOCK = 30 * 60      # lock after 30 minutes without use
PHOTO_LIFE = 2 * 60 * 60  # card photos live in memory only, 2 hours at most
PERSON_FIELDS = {
    "nin", "card_number", "last_name_fr", "first_name_fr", "last_name_ar", "first_name_ar",
    "birth_date", "birth_presumed", "sex", "birth_wilaya", "birth_commune", "birth_act",
    "issue_date", "expiry_date", "issuing_authority", "blood_type", *licence.OWN,
    "father_first_fr", "mother_last_fr", "mother_first_fr",
    "father_first_ar", "mother_last_ar", "mother_first_ar",
    "phone", "email", "email_made", "email_password", "address", "address_fr", "res_wilaya", "res_commune", "notes", "family_status", "profession"}
# email_made: the address was made from the name by this app, and nobody said yet that the account was opened.
MAILBOX = ("email", "email_made", "email_password")
TYPED = {"father_first_fr", "mother_last_fr", "mother_first_fr", "father_first_ar",
         "mother_last_ar", "mother_first_ar", "phone", *MAILBOX, "address", "address_fr", "res_wilaya",
         "res_commune", "notes", "birth_act", "family_status", "profession"}


# What can be photographed -> the name of the file when it is kept.
PHOTOS = {"front": "ID card front", "back": "ID card back", "licence": "Driving licence front",
          "licence_back": "Driving licence back", "receipt": "Deposit receipt"}
NO_FRONT = "Take a photo of the front too"
NO_NIN = "Not printed on the receipt. Type it, or scan the card when it is ready"
# What may be shown inside the browser. Anything else is only saved to disk: a web page or a drawing with a script
# in it, opened from this address, could read the customers.
SHOWN = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"), (b"GIF8", "image/gif"), (b"BM", "image/bmp"), (b"%PDF-", "application/pdf"))


def kind_of(data: bytes) -> str | None:
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return next((kind for start, kind in SHOWN if data.startswith(start)), None)


class App:
    def __init__(self, data: Path = DATA) -> None:
        self.data = data
        self.vault = Vault(data / "customers.db")
        self.update = update.Updater(data / "update")
        self.drafts: dict[str, dict] = {}
        self.photos: dict[str, dict] = {}
        self.sessions: set[str] = set()
        self.last_use = time.time()
        self.pairing: dict | None = None
        self.phone_seen = 0.0  # when a phone last opened the camera page or sent a photo
        self.app_seen = 0.0    # when the phone app last asked for news
        self.ext_seen = 0.0    # the same for the browser extension
        self.fates: dict[str, str] = {}  # what became of a scan, for the phone app: ids only, no customer
        self.joined: dict[str, str] = {}  # a scan that turned out to belong to another open one
        self.guard = threading.RLock()
        self.config_path = data / "config.json"
        self.config = (json.loads(self.config_path.read_text()) if self.config_path.exists() else
                       {"phone_token": secrets.token_urlsafe(18), "ext_key": secrets.token_urlsafe(18)})
        self.save_config()

    @cached_property
    def reader(self):
        from . import reader
        return reader.Reader(ROOT / "templates" / "dz_id_front.json")

    @cached_property
    def fingerprint(self) -> str:
        """Short print of this PC's certificate. It is in the QR code: the phone app trusts this PC and no other."""
        crt, _ = certificate(self.data)
        return urlsafe_b64encode(hashlib.sha256(ssl.PEM_cert_to_DER_cert(crt.read_text())).digest()[:16]).decode().rstrip("=")

    def wake(self) -> None:
        """Someone opened the page: get card reading ready in the background."""
        threading.Thread(target=lambda: self.reader.warm(), daemon=True).start()

    def save_config(self) -> None:
        self.config_path.write_text(json.dumps(self.config))

    def set_shop_email(self, text: str) -> str:
        """The shop's own address. The extension writes it instead of the customer's on the websites that send the
        finished document by e-mail, so it can be printed here. Empty: the customer's own address again."""
        from . import typed
        hit = typed.clean("email", text) if text.strip() else ("email", "")
        if not hit:
            raise ValueError("That is not an e-mail address")
        self.config["shop_email"] = hit[1].lower()  # Damancom refuses capital letters
        self.save_config()
        return self.config["shop_email"]

    def unlock(self, password: str) -> str:
        """Open the customers. Returns the session for the browser this password was typed in."""
        if not self.vault.is_setup:
            raise ValueError("Open Bitaqa Desk and choose a password first")
        self.last_use = time.time()  # before opening, or an idle app could lock itself again at once
        if not self.vault.unlock(password):
            time.sleep(1)
            raise ValueError("Wrong password")
        return self.sign_in()

    def sign_in(self) -> str:
        self.last_use = time.time()
        token = secrets.token_urlsafe(24)
        self.sessions.add(token)
        return token

    def lock(self) -> None:
        with self.guard:
            self.vault.close()
            self.sessions.clear()
            self.drafts.clear()
            self.photos.clear()
        if "reader" in self.__dict__:  # loaded
            self.reader.rest()

    def tidy(self) -> None:
        now = time.time()
        if self.vault.unlocked and now - self.last_use > IDLE_LOCK:
            self.lock()
        with self.guard:
            for k in [k for k, v in self.photos.items() if now - v["at"] > PHOTO_LIFE]:
                del self.photos[k]

    def scan(self, data: bytes, side: str, job: str | None) -> dict:
        if not self.vault.unlocked:
            raise PermissionError("The desk app is locked. Unlock it on the PC first.")
        from . import reader
        img = reader.decode(data)
        job = self.joined.get(job or "", job)
        if side == "front":
            try:
                fields, checks = self.reader.front(img)
                lost = not fields.get("nin") and not fields.get("card_number")
            except ValueError as e:
                fields, checks, lost = {}, {}, e
            if lost:  # no card on the photo: a deposit receipt put in the wrong place?
                try:
                    (fields, checks), side = self.reader.receipt(img), "receipt"
                except ValueError:
                    if lost is not True:
                        raise lost from None
        else:
            fields, checks = self.reader.receipt(img) if side == "receipt" else self.reader.back(img)
        if side == "receipt":
            return self.receipt(fields, checks, job)
        name_strip = fields.pop("name_strip", None)
        flat = fields.pop("flat", None) or reader.printable(img)
        if fields.pop("document", None) == "licence":
            return self.licence(fields, checks, "licence" if side == "front" else "licence_back", job, flat, name_strip)
        with self.guard:
            if not self.vault.unlocked:
                raise PermissionError("The desk app is locked.")
            self.last_use = time.time()
            d = self.drafts.get(job or "")
            if d and "licence" in d and not licence.same_person(d["fields"], fields):
                d = None  # the licence before it was someone else's
            if d is None and side == "front" and fields.get("nin"):  # this person's licence came first
                d = next((x for x in self.drafts.values() if "licence" in x and "front" not in x["sides"]
                          and x["fields"].get("nin") == fields["nin"]), None)
                self.join(job, d)
            if d is None or side in d["sides"] and side == "front" and \
                    fields.get("nin") not in (d["fields"].get("nin"), d.get("nin_read", d["fields"].get("nin"))):
                d = {"id": self.new_id(job), "at": time.time(), "fields": {}, "checks": {},
                     "sides": [], "known": None}
                self.drafts[d["id"]] = d
            if side == "back" and "front" not in d["sides"]:
                d["checks"]["nin"] = NO_FRONT
            self.unguess(d)
            licence.withdraw(d)
            reader.merge(d["fields"], d["checks"], side, fields, checks)
            licence.lend(d)
            if side not in d["sides"]:
                d["sides"].append(side)
            known = self.vault.by_nin(d["fields"].get("nin"))
            if not known and (same := self.vault.by_person(d["fields"])) and not same.get("nin"):
                known = same  # saved from a deposit receipt, before the card was made
            if not known and "front" not in d["sides"]:
                # The back came after the customer was saved: attach it to that customer.
                known = self.vault.by_card(d["fields"].get("card_number"))
                if known:
                    d["checks"].pop("nin", None)
                    d["fields"] = {**{k: v for k, v in known.items() if k in PERSON_FIELDS and k not in licence.OWN},
                                   **{k: v for k, v in d["fields"].items() if v}}
            if known:
                d["known"] = known["id"]
                for k in TYPED:  # a returning customer: bring back what was typed last time
                    if known.get(k) not in (None, ""):
                        d["fields"][k] = known[k]
                        d["checks"].pop(k, None)
                for k in ("last_name_fr", "first_name_fr"):  # front only: keep the spelling saved before
                    if known.get(k) and not d["fields"].get(k):
                        d["fields"][k] = known[k]
                licence.remember(d["fields"], known)
            self.typed_stays(d)
            self.guess(d)
            kept = self.photos.setdefault(d["id"], {"at": time.time()})
            kept[side] = flat
            if name_strip:
                kept["names"] = name_strip
            d["pictures"] = [k for k in kept if k != "at"]
            return d

    def typed_stays(self, d: dict) -> None:
        if d.get("typed") or d.get("right"):  # corrected on the phone before this photo came
            from . import onphone
            onphone.keep(d)

    def guess(self, d: dict) -> None:
        d["guess"] = latin.suggest(d["fields"], self.vault.people.values())
        for k, v in d["guess"].items():
            d["fields"][k], d["checks"][k] = v, latin.ALWAYS
        from . import home
        d["made"] = {k: v for k, v in home.of(d["fields"].get("res_commune")).items() if not d["fields"].get(k)}
        d["fields"].update(d["made"])
        self.offer(d)

    def offer(self, d: dict) -> None:
        """An address and a password for who has no address yet. They stay the same as long as the name does."""
        fields, old = d["fields"], d.get("offer")
        if fields.get("email"):
            return
        whose = [fields.get("last_name_fr"), fields.get("first_name_fr"), (fields.get("birth_date") or "")[:4]]
        if not old or old["whose"] != whose:
            try:
                new = account.both(fields, taken=self.addresses())
            except ValueError:
                return  # no name yet
            if old and old["email_password"].split("@")[0] == new["email_password"].split("@")[0]:
                new["email_password"] = old["email_password"]
            old = d["offer"] = {**new, "whose": whose}
        new = {k: old[k] for k in ("email", "email_password") if not fields.get(k)}
        d["made"] |= new
        fields.update(new, email_made=True)

    def addresses(self) -> list:
        return [p.get("email") for p in self.vault.people.values()]

    def unguess(self, d: dict) -> None:
        for k, v in (made := d.pop("made", {})).items():
            if d["fields"].get(k) == v:
                del d["fields"][k]
        if "email" in made:
            d["fields"].pop("email_made", None)
        for k, v in d.pop("guess", {}).items():  # a guess must never compete with the card
            if d["fields"].get(k) == v:
                del d["fields"][k]
                d["checks"].pop(k, None)

    def join(self, job: str | None, d: dict | None) -> None:
        if job and d and job != d["id"]:
            self.joined[job] = d["id"]
            if len(self.joined) > 200:
                del self.joined[next(iter(self.joined))]

    def licence(self, fields: dict, checks: dict, side: str, job: str | None, flat: bytes, name_strip: bytes | None) -> dict:
        """A driving licence. It joins the open scan or the saved customer it belongs to; the ID card and what was
        saved before are worth more than what it says, except about the licence itself."""
        with self.guard:
            if not self.vault.unlocked:
                raise PermissionError("The desk app is locked.")
            self.last_use = time.time()
            d = next((x for x in self.drafts.values() if licence.belongs(x, fields, job)), None)
            self.join(job, d)
            if d is None:
                d = {"id": self.new_id(job), "at": time.time(), "fields": {}, "checks": {}, "sides": [], "known": None}
                self.drafts[d["id"]] = d
            self.unguess(d)
            licence.withdraw(d)
            d.setdefault("licence", {})[side] = fields, checks
            if side not in d["sides"]:
                d["sides"].append(side)
            read = licence.together(d["licence"])[0]
            nin = d["fields"].get("nin") or read.get("nin")
            known = self.vault.people.get(d["known"]) or self.vault.by_nin(nin)
            if not known and (same := self.vault.by_person(read)) and licence.same_person(same, {"nin": nin}):
                known = same
            if not known and not read.get("nin"):  # only the back: it has no NIN, but its number is proven
                known = self.vault.by_licence(read.get("card_number"))
            if known:
                d["known"] = known["id"]
                for k, v in known.items():
                    if k in PERSON_FIELDS and k not in licence.OWN and v not in (None, "") and d["fields"].get(k) in (None, ""):
                        d["fields"][k] = v
                        d["checks"].pop(k, None)
            licence.lend(d)
            if known:
                licence.remember(d["fields"], known)
            if not d["fields"].get("nin"):
                d["checks"].setdefault("nin", NO_FRONT)
            self.typed_stays(d)
            self.guess(d)
            kept = self.photos.setdefault(d["id"], {"at": time.time()})
            kept[side] = flat
            if name_strip and "licence" not in kept:
                kept.setdefault("names", name_strip)
            d["pictures"] = [k for k in kept if k != "at"]
            return d

    def new_id(self, job: str | None) -> str:
        """The phone app names its scans itself, so a photo sent twice after a lost answer is still one scan."""
        free = job and re.fullmatch("[0-9a-f]{16}", job) and job not in self.drafts
        return job if free else secrets.token_hex(8)

    def finish(self, did: str, fate: str) -> None:
        self.fates.pop(did, None)
        self.fates[did] = fate
        if len(self.fates) > 200:
            del self.fates[next(iter(self.fates))]

    def news(self, jobs: list[str]) -> dict:
        """What became of the phone's own scans. Never a name or a number from the card."""
        out = {}
        with self.guard:
            for j in jobs[:40]:
                there = self.joined.get(j, j)
                if d := self.drafts.get(there):
                    out[j] = {"state": "open", "sides": d["sides"], "to_check": len(d["checks"])}
                else:
                    out[j] = {"state": self.fates.get(there, "gone")}
        return out

    def receipt(self, fields: dict, checks: dict, job: str | None = None) -> dict:
        """A deposit receipt is complete by itself. What was read from a card before is worth more than what it says."""
        from . import typed
        flat, marks = fields.pop("flat"), fields.pop("marks")
        with self.guard:
            if not self.vault.unlocked:
                raise PermissionError("The desk app is locked.")
            self.last_use = time.time()
            known = self.vault.by_person(fields)
            if known:
                read, fields = fields, {k: v for k, v in known.items() if k in PERSON_FIELDS}
                for k, v in read.items():
                    now = fields.get(k)
                    if now in (None, ""):
                        fields[k] = v
                    elif v in (None, "") or now == v or k == "birth_presumed":
                        checks.pop(k, None)
                    else:
                        checks[k] = f"The receipt says {typed.shown(read, k) or v}"
                checks = {k: v for k, v in checks.items() if k in read or not fields.get(k)}
            if not fields.get("nin"):
                checks["nin"] = NO_NIN
            old = {}
            if job in self.drafts and self.drafts[job]["sides"] == ["receipt"]:
                old = self.drafts.pop(job)  # the same receipt, taken again
            d = {"id": self.new_id(job), "at": time.time(), "fields": fields, "checks": checks, "sides": ["receipt"],
                 "known": known and known["id"], "marks": marks, "pictures": ["receipt"],
                 **{k: old[k] for k in ("typed", "right") if k in old}}
            self.typed_stays(d)
            self.guess(d)
            self.drafts[d["id"]] = d
            self.photos[d["id"]] = {"at": time.time(), "receipt": flat}
            return d

    def keep_photos(self, pid: str) -> int:
        """Card photos are forgotten after 2 hours. This puts them with the customer's files instead."""
        with self.guard:
            photos, day = self.photos.get(pid, {}), date.today().isoformat()
            todo = [s for s in PHOTOS if s in photos and s not in photos.get("kept", ())]
            for s in todo:
                self.vault.add_file(pid, f"{PHOTOS[s]} {day}.jpg", photos[s])
            photos["kept"] = [*photos.get("kept", ()), *todo]
            return len(todo)

    def save_draft(self, did: str, fields: dict) -> dict:
        with self.guard:
            d, fields = self.drafts[did], only_fields(fields)

            from . import home

            def for_(saved: dict) -> dict:
                """What was saved meanwhile, or belongs to a customer found only now, was not on this form: nothing that the
                app made by itself, and no empty line, may replace it."""
                unseen = lambda k: saved.get(k) and saved[k] != d["fields"].get(k)
                skip = [k for k in ("address", "address_fr") if unseen(k) and fields.get(k) in (None, "", home.of(fields.get("res_commune")).get(k))]
                if unseen("email"):
                    skip += MAILBOX if fields.get("email_made") else () if fields.get("email") else ("email", "email_made")
                return {k: v for k, v in fields.items() if k not in skip}

            person = dict(self.vault.people.get(d["known"]) or {})
            person.update(for_(person))
            twin = self.vault.by_nin(person.get("nin"))
            if twin and twin["id"] != person.get("id"):
                # Not seen while the form was open, so an empty line there is not a wish to delete it.
                person = {**twin, **{k: v for k, v in for_(twin).items() if v not in (None, "") or not twin.get(k)}}
            saved = self.vault.save(person)
            del self.drafts[did]
            self.finish(did, "saved")
            if did in self.photos:
                self.photos[saved["id"]] = self.photos.pop(did)
            return saved

    def pair(self, nonce: str) -> dict:
        """The extension asks to connect. A person says yes in the desk app, then it gets the key once."""
        if not 20 <= len(nonce) <= 100:
            raise ValueError("Bad request")
        with self.guard:
            p = self.pairing
            if not p or p["nonce"] != nonce or time.time() - p["at"] > PAIR_LIFE:
                p = self.pairing = {"nonce": nonce, "code": f"{secrets.randbelow(10000):04d}",
                                    "at": time.time(), "answer": None}
            if p["answer"] is None:
                return {"code": p["code"]}
            self.pairing = {**p, "at": 0}
            if not p["answer"]:
                raise ValueError("Refused in Bitaqa Desk")
            return {"key": self.config["ext_key"]}

    def restore(self, data: bytes | None = None) -> None:
        """Put a backup in place. Only on a fresh install, so it can never replace existing customers."""
        with self.guard:
            if self.vault.is_setup:
                raise ValueError("This PC already has customers. Nothing was changed.")
            new = self.data / "restore.tmp"  # already there when it came from the page
            if data is not None:
                new.write_bytes(data)
            try:
                db = sqlite3.connect(new)
                try:
                    good = (db.execute("SELECT count(*) FROM meta WHERE k IN ('salt', 'key')").fetchone()[0] == 2
                            and db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
                            and db.execute("SELECT count(*) FROM people").fetchone() is not None)
                finally:
                    db.close()
            except sqlite3.DatabaseError:
                good = False
            if not good:
                new.unlink()
                raise ValueError("That file is not a Bitaqa Desk backup")
            self.vault.db.close()
            os.replace(new, self.vault.path)
            self.vault = Vault(self.vault.path)

    def visit(self, pid: str, service: str, price: float) -> dict:
        with self.guard:
            person = dict(self.vault.people[pid])
            person["visits"] = person["visits"] + [
                {"id": secrets.token_hex(4), "at": time.time(), "service": service[:120], "price": price}]
            return self.vault.save(person)

    def day(self, day: date) -> dict:
        rows = [{**v, "person": p["id"], "name": show_name(p)}
                for p in self.vault.people.values() for v in p["visits"]
                if datetime.fromtimestamp(v["at"]).date() == day]
        rows.sort(key=lambda r: -r["at"])
        return {"rows": rows, "total": sum(r["price"] for r in rows)}


def only_fields(fields: dict) -> dict:
    out = {k: v.strip() if isinstance(v, str) else v for k, v in fields.items() if k in PERSON_FIELDS}
    for k in ("birth_date", "issue_date", "expiry_date", "licence_issue_date", "licence_expiry_date"):
        if out.get(k) and len(out[k]) == 10:
            date.fromisoformat(out[k])  # refuse 31 February
    if 0 < len(out.get("birth_date") or "") < 10:
        out["birth_presumed"] = True  # only the year, or the year and month, are known
    if "email" in out:
        out["email_made"] = bool(out["email"] and out.get("email_made"))
    return out


def show_name(p: dict) -> str:
    return (f"{p.get('last_name_fr') or ''} {p.get('first_name_fr') or ''}".strip()
            or f"{p.get('last_name_ar') or ''} {p.get('first_name_ar') or ''}".strip() or "No name")


def brief(p: dict) -> dict:
    return {"id": p["id"], "name": show_name(p), "updated": p["updated"],
            "name_ar": f"{p.get('last_name_ar') or ''} {p.get('first_name_ar') or ''}".strip(),
            "birth_date": p.get("birth_date"), "expiry_date": p.get("expiry_date"),
            "nin_end": (p.get("nin") or "")[-4:], "phone": p.get("phone")}


def lan_ips() -> list[str]:
    """This PC's local addresses, the one used for the Wi-Fi/router first."""
    ips: list[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # sends nothing, only picks a network card
            ips.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        ips += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    return [ip for ip in dict.fromkeys(ips) if not ip.startswith("127.") and netguard.is_local(ip)]


def certificate(folder: Path) -> tuple[Path, Path]:
    """A self-made certificate, so photos are encrypted on the Wi-Fi."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    crt, key = folder / "phone.crt", folder / "phone.key"
    now = datetime.now(timezone.utc)
    if crt.exists() and key.exists():
        if x509.load_pem_x509_certificate(crt.read_bytes()).not_valid_after_utc > now + timedelta(days=7):
            return crt, key
    k = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Bitaqa Desk")])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(k.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=800))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("bitaqa.local")]), False)
            .sign(k, hashes.SHA256()))
    key.write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption()))
    crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return crt, key


class Base(BaseHTTPRequestHandler):
    app: App
    protocol_version = "HTTP/1.1"
    timeout = 30

    def log_message(self, *args) -> None:
        pass  # request logs could hold names from searches

    def reply(self, body, status=200, ctype="application/json", **headers) -> None:
        if not isinstance(body, bytes):
            body = (json.dumps(body, ensure_ascii=False) if ctype == "application/json" else body).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith(("text", "application/json")) else ""))
        self.send_header("Content-Length", str(len(body)))
        for k, v in {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                     "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
                     "Content-Security-Policy": "default-src 'self' 'unsafe-inline' data: blob:; frame-ancestors 'none'",
                     **{k.replace("_", "-"): v for k, v in headers.items()}}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path: Path, name: str) -> None:
        """Straight from the disk, for what may be too big for the memory."""
        with path.open("rb") as f:
            self.send_response(200)
            for k, v in {"Content-Type": "application/octet-stream", "Content-Length": str(path.stat().st_size), "Cache-Control": "no-store",
                         "X-Content-Type-Options": "nosniff", "Content-Disposition": f'attachment; filename="{name}"'}.items():
                self.send_header(k, v)
            self.end_headers()
            copyfileobj(f, self.wfile, 1 << 20)

    def receive_file(self, path: Path) -> None:
        left = int(self.headers.get("Content-Length") or 0)
        try:
            with path.open("wb") as f:
                while left > 0 and (piece := self.rfile.read(min(left, 1 << 20))):
                    left -= f.write(piece)
        except BaseException:
            path.unlink(missing_ok=True)
            raise

    def static(self, name: str) -> None:
        kind = STATIC[name]
        self.reply((WEB / "fonts" / name if name.endswith("woff2") else WEB / name).read_bytes(), ctype=kind)

    def body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            self.close_connection = True
            raise ValueError("That file is too big, 25 MB at most")
        return self.rfile.read(n)

    def handle_any(self) -> None:
        self.app.tidy()
        url = urlsplit(self.path)
        self.q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            path = [p for p in url.path.split("/") if p]
            waiting = path == ["api", "restore"] and self.command == "POST"  # big: read later, straight to the disk
            self.close_connection = self.close_connection or waiting
            self.raw = b"" if waiting else self.body()
            self.route(self.command, path)
        except PermissionError as e:
            self.reply({"error": str(e)}, 403)
        except KeyError:
            self.reply({"error": "Not found"}, 404)
        except ValueError as e:
            self.reply({"error": str(e)}, 422)
        except (ConnectionError, TimeoutError, ssl.SSLError):
            self.close_connection = True
        except Exception:
            logging.exception("Unexpected error")
            self.reply({"error": "Something went wrong. Please try again."}, 500)

    do_GET = do_POST = do_PUT = do_DELETE = handle_any


class Phone(Base):
    """The camera page and the phone app. They send photos and get back only "ok" or what to redo. The app may also read
    and correct the lines of a scan it sent, until that customer is saved: see onphone.py."""

    def route(self, method: str, path: list[str]) -> None:
        if len(path) < 2 or path[0] != "p" or \
                not secrets.compare_digest(path[1].encode(), self.app.config["phone_token"].encode()):
            raise KeyError
        self.app.phone_seen = time.time()
        if method == "GET" and len(path) == 3 and path[2] in ("latin.woff2",):
            return self.static(path[2])
        if method == "GET" and len(path) == 2:
            page = (WEB / "phone.html").read_text(encoding="utf-8").replace("TOKEN", f"/p/{path[1]}")
            return self.reply(page, ctype="text/html")
        if method == "GET" and path[2:] == ["hello"]:  # the app, every few seconds; must not keep the customers unlocked
            now = self.app.app_seen = time.time()
            return self.reply({"name": socket.gethostname(), "locked": not self.app.vault.unlocked,
                               "extension": now - self.app.ext_seen < LIVE, "check": True,  # knows /scan, below
                               "jobs": self.app.news([j for j in self.q.get("jobs", "").split(",") if j])})
        if method == "POST" and path[2:] == ["photo"]:
            side = self.q.get("side") if self.q.get("side") in ("back", "receipt") else "front"
            d = self.app.scan(self.raw, side, self.q.get("job"))
            return self.reply({"job": d["id"], "sides": d["sides"], "to_check": len(d["checks"])})
        if path[2:] == ["places"] or path[2:3] == ["scan"]:
            from . import onphone
            match (method, *path[2:]):
                case ("GET", "places"):
                    return self.reply(onphone.places())
                case ("GET", "scan", job):
                    return self.reply(onphone.view(self.app, job))
                case ("POST", "scan", job):
                    said = json.loads(self.raw)
                    return self.reply(onphone.correct(self.app, job, said.get("changes", {}), said.get("right", [])))
                case ("POST", "scan", job, "save"):
                    onphone.save(self.app, job)
                    return self.reply({"ok": True})
                case ("GET", "scan", job, "photo", side):
                    return self.reply(onphone.photo(self.app, job, side), ctype="image/jpeg")
        raise KeyError


class Desk(Base):
    def route(self, method: str, path: list[str]) -> None:
        app = self.app
        # Only pages opened from this address may talk to us (blocks other websites).
        if self.headers.get("Host") not in (f"127.0.0.1:{DESK}", f"localhost:{DESK}"):
            raise PermissionError("Wrong address")
        if path[:2] == ["api", "ext"]:
            return self.extension(method, path[2:])
        origin = self.headers.get("Origin")
        if method != "GET" and origin not in (f"http://127.0.0.1:{DESK}", f"http://localhost:{DESK}"):
            raise PermissionError("Wrong origin")

        if method == "GET" and not path:
            return self.reply((WEB / "desk.html").read_bytes(), ctype="text/html")
        if method == "GET" and len(path) == 2 and path[0] == "static":
            return self.static(path[1])
        cookie = SimpleCookie(self.headers.get("Cookie") or "").get("desk")
        signed_in = app.vault.unlocked and cookie is not None and cookie.value in app.sessions
        if path == ["api", "state"]:
            if "peek" not in self.q:  # the locked page looking whether it was unlocked from the extension
                app.wake()
            return self.reply({"setup": app.vault.is_setup, "open": signed_in})
        if method == "POST" and path == ["api", "restore"]:
            if app.vault.is_setup:
                self.receive_file(Path(os.devnull))  # read to the end, or the browser never sees the answer
                raise ValueError("This PC already has customers. Nothing was changed.")
            self.receive_file(app.data / "restore.tmp")
            app.restore()
            return self.reply({"ok": True})
        if method == "POST" and path in (["api", "setup"], ["api", "unlock"]):
            password = json.loads(self.raw)["password"]
            if path[1] == "setup":
                app.vault.setup(password)
                return self.welcome(app.sign_in())
            return self.welcome(app.unlock(password))
        if not signed_in:
            raise PermissionError("Locked")
        if path not in (["api", "drafts"], ["api", "pair"], ["api", "update"]) or method != "GET":  # the page polls these by itself
            app.last_use = time.time()
        self.signed_in(method, path)

    def welcome(self, token: str) -> None:
        self.reply({"ok": True}, Set_Cookie=f"desk={token}; HttpOnly; SameSite=Strict; Path=/")

    def signed_in(self, method: str, path: list[str]) -> None:
        app, vault = self.app, self.app.vault
        upload = path == ["api", "scan"] or path[1:2] == ["people"] and path[3:] == ["files"]
        data = json.loads(self.raw) if self.raw and not upload else {}
        match (method, *path):
            case ("POST", "api", "lock"):
                app.lock()
                self.reply({"ok": True})
            case ("GET", "api", "pair"):
                p = app.pairing
                self.reply({"code": p["code"] if p and p["answer"] is None and time.time() - p["at"] < PAIR_LIFE else None,
                            "app": time.time() - app.app_seen < LIVE, "update": app.update.version})
            case ("GET", "api", "update"):
                self.reply({**app.update.state(), "auto": app.config.get("check_updates", True)})
            case ("POST", "api", "update"):
                match data.get("do"):
                    case "check" | "get" as what:
                        app.update.start(what)
                    case "install":
                        if app.drafts:
                            raise ValueError("Save or delete the scanned cards first, or they are lost")
                        app.update.install()
                    case "auto":
                        app.config["check_updates"] = bool(data.get("on"))
                        app.save_config()
                self.reply({"ok": True})
            case ("POST", "api", "pair"):
                with app.guard:
                    if app.pairing and app.pairing["code"] == data.get("code"):
                        app.pairing["answer"] = bool(data.get("yes"))
                self.reply({"ok": True})
            case ("POST", "api", "open-extension"):
                os.startfile(EXTENSION)
                self.reply({"ok": True})
            case ("GET", "api", "places"):
                from . import home, reader
                self.reply({"homes": home.known(), "wilayas": [{"code": w["code"], "fr": w["fr"], "ar": w["ar"]}
                                        for w in reader.wilayas().values()],
                            "communes": [[c["wilaya"], c["fr"], c["ar"]] for c in reader.communes()],
                            # where each piece of information is printed on the front, as fractions
                            "boxes": {k: f.box for k, f in app.reader.template.fields.items()},
                            "licence": {licence.FIELDS.get(k, k): f.box for k, f in app.reader.licence.fields.items()}})
            case ("GET", "api", "phone"):
                token = app.config["phone_token"]
                # After the # is for the phone app only; a browser keeps it to itself.
                urls = [f"https://{ip}:{WIFI}/p/{token}#{app.fingerprint}" for ip in lan_ips()]
                usb = f"http://localhost:{USB}/p/{token}#{app.fingerprint}"
                self.reply({"wifi": [{"url": u, "qr": qr(u)} for u in urls],
                            "usb": {"url": usb, "qr": qr(usb)}, "seen": app.phone_seen,
                            "app": time.time() - app.app_seen < LIVE, "app_seen": app.app_seen, "last_backup": app.config.get("last_backup"),
                            "ext_path": str(EXTENSION), "ext_key": app.config["ext_key"],
                            "shop_email": app.config.get("shop_email", "")})
            case ("POST", "api", "shop-email"):
                self.reply({"shop_email": app.set_shop_email(str(data.get("email") or ""))})
            case ("POST", "api", "phone", "reset"):
                app.config["phone_token"] = secrets.token_urlsafe(18)
                app.save_config()
                self.reply({"ok": True})
            case ("POST", "api", "scan"):
                self.reply(app.scan(self.raw, self.q.get("side", "front"), self.q.get("job")))
            case ("POST", "api", "account"):
                make, who = data.get("make"), data.get("person") or {}
                if make == "password":
                    return self.reply({"email_password": account.password(who)})
                turn, service = int(data.get("turn") or 0), data.get("domain") or account.DOMAINS[0]
                self.reply(account.both(who, turn, service, app.addresses()) if make == "both" else
                           {"email": account.address(who, turn, service, app.addresses())})
            case ("POST", "api", "clip"):
                self.reply({"ok": clip.copy(str(data.get("text") or "")[:200])})
            case ("GET", "api", "people", pid, "files"):
                self.reply({"files": vault.files(pid)})
            case ("POST", "api", "people", pid, "files"):
                self.reply(vault.add_file(pid, self.q.get("name") or "File", self.raw))
            case ("POST", "api", "people", pid, "keep"):
                self.reply({"kept": app.keep_photos(pid)})
            case ("GET", "api", "people", pid, "files", fid):
                name, content = vault.file(pid, fid)
                kind = kind_of(content)
                way = "inline" if kind and "save" not in self.q else "attachment"
                self.reply(content, ctype=kind if way == "inline" else "application/octet-stream",
                           Content_Disposition=f"{way}; filename*=UTF-8''{quote(name, safe='')}")
            case ("DELETE", "api", "people", pid, "files", fid):
                vault.delete_file(pid, fid)
                self.reply({"ok": True})
            case ("POST", "api", "latin"):
                names = {k: str(v)[:80] for k, v in data.items() if k in latin.FIELDS}
                self.reply({"names": latin.suggest(names, vault.people.values()), "why": latin.ALWAYS})
            case ("GET", "api", "drafts"):
                self.reply(sorted(app.drafts.values(), key=lambda d: d["at"]))
            case ("POST", "api", "drafts", did, "save"):
                self.reply(app.save_draft(did, data))
            case ("DELETE", "api", "drafts", did):
                if app.drafts.pop(did, None):
                    app.finish(did, "deleted")
                app.photos.pop(did, None)
                self.reply({"ok": True})
            case ("GET", "api", "people"):
                self.reply({"count": len(vault.people),
                            "rows": [brief(p) for p in vault.search(self.q.get("q", ""))]})
            case ("POST", "api", "people"):
                self.reply(vault.save(only_fields(data)))
            case ("GET", "api", "people", pid):
                photos = app.photos.get(pid, {})
                self.reply({**vault.people[pid], "photos": [s for s in (*PHOTOS, "names") if s in photos],
                            "unkept": [s for s in PHOTOS if s in photos and s not in photos.get("kept", ())]})
            case ("PUT", "api", "people", pid):
                self.reply(vault.save({**vault.people[pid], **only_fields(data)}))
            case ("DELETE", "api", "people", pid):
                vault.delete(pid)
                app.photos.pop(pid, None)
                self.reply({"ok": True})
            case ("POST", "api", "people", pid, "visit"):
                price = float(data.get("price") or 0)
                if not 0 <= price < 1e7:
                    raise ValueError("Check the price")
                self.reply(app.visit(pid, str(data.get("service") or "Service"), price))
            case ("DELETE", "api", "people", pid, "visit", vid):
                p = vault.people[pid]
                self.reply(vault.save({**p, "visits": [v for v in p["visits"] if v["id"] != vid]}))
            case ("DELETE", "api", "people", pid, "accounts", aid):
                with app.guard:
                    p = vault.people[pid]
                    self.reply(vault.save({**p, "accounts": [a for a in p.get("accounts") or [] if a["id"] != aid]}))
            case ("GET", "api", "day"):
                self.reply(app.day(date.fromisoformat(self.q.get("d") or date.today().isoformat())))
            case ("GET", "api", "photo", pid, side) if side in PHOTOS or side == "names":
                self.reply(app.photos[pid][side], ctype="image/jpeg")
            case ("GET", "print", pid):
                sides = [s for s in PHOTOS if s != "receipt" and s in app.photos.get(pid, {})]
                if not sides:
                    raise KeyError
                imgs = "".join(f'<img src="/api/photo/{pid}/{s}">' for s in sides)
                self.reply("<!doctype html><title>Card copy</title><style>@page{size:A4;margin:20mm}"
                           "body{margin:0;text-align:center}img{display:block;width:85.6mm;height:54mm;"
                           "object-fit:contain;margin:0 auto 12mm}</style>" + imgs +
                           "<script>onload=()=>print()</script>", ctype="text/html")
            case ("GET", "api", "backup"):
                name = f"bitaqa-backup-{date.today().isoformat()}.db"
                copy = app.data / f"backup-{secrets.token_hex(4)}.tmp"
                try:
                    vault.backup_to(copy)
                    self.send_file(copy, name)
                    app.config["last_backup"] = time.time()
                    app.save_config()
                finally:
                    copy.unlink(missing_ok=True)
            case _:
                raise KeyError

    def extension(self, method: str, path: list[str]) -> None:
        app = self.app
        nonce = self.headers.get("X-Bitaqa-Pair")  # a website can't send this header here, only an extension can
        if nonce and method == "POST" and path == ["pair"]:
            if not app.vault.unlocked:
                raise PermissionError("Locked")
            return self.reply(app.pair(nonce))
        key = self.headers.get("X-Bitaqa-Key") or ""
        if not secrets.compare_digest(key.encode(), app.config["ext_key"].encode()):
            raise PermissionError("Wrong connection key")
        app.ext_seen = time.time()
        if method == "POST" and path == ["unlock"]:  # the same password and session as on the page, so the page opens too
            return self.welcome(app.unlock(json.loads(self.raw)["password"]))
        if not app.vault.unlocked:
            raise PermissionError("Locked")
        match (method, *path):
            case ("GET", "status"):  # the panel asks this by itself, so it must not count as use
                self.reply({"waiting": len(app.drafts), "phone": time.time() - app.app_seen < LIVE, "extension": extension_version()})
            case ("GET", "people"):
                self.reply([brief(p) for p in app.vault.search(self.q.get("q", ""), 12)])
            case ("GET", "person", pid):
                from . import reader
                app.last_use = time.time()
                self.reply({**reader.fill_profile(app.vault.people[pid]), "shop_email": app.config.get("shop_email", "")})
            case ("POST", "person", pid):  # typed on a website: only what the card doesn't hold
                from . import typed
                data = json.loads(self.raw)
                if str(data["values"].get("email") or "").strip().lower() == (app.config.get("shop_email") or None):
                    del data["values"]["email"]  # the shop's own address never becomes the customer's
                with app.guard:
                    if pid not in app.vault.people:
                        return self.reply({"error": "This customer was deleted"}, 404)
                    person = app.vault.people[pid]
                    made = person.get("email_made")  # not a real address yet: the one the person types takes its place
                    save, ask = typed.apply({**person, "email": None} if made else person, data["values"], data.get("mode") == "force")
                    if made and save.get("email") == person.get("email"):
                        save.pop("email", None)
                    if data.get("mode") == "ask":  # not sure it is this customer: save nothing yet
                        would = {**person, **save}
                        ask |= {k: {"new": typed.shown(would, k), "old": typed.shown(person, k)}
                                for k, v in save.items() if v is not None}
                        save = {}
                    if save:
                        app.last_use = time.time()
                        app.vault.save({**person, **save, **({"email_made": False} if "email" in save else {})})
                self.reply({"saved": [k for k, v in save.items() if v is not None], "ask": ask})
            # For the panel only, never part of what is sent into a website's page: the address and its password, to copy.
            case ("GET", "person", pid, "mailbox"):
                self.reply({k: app.vault.people[pid].get(k) for k in MAILBOX})
            case ("POST", "person", pid, "mailbox"):  # someone saved before these were made by themselves
                with app.guard:
                    person = app.vault.people[pid]
                    app.last_use = time.time()
                    if not person.get("email") and not person.get("email_password"):
                        person = app.vault.save({**person, **account.both(person, taken=app.addresses()), "email_made": True})
                self.reply({k: person.get(k) for k in MAILBOX})
            case ("POST", "person", pid, "clip"):
                secret = app.vault.people[pid].get("email_password")
                self.reply({"ok": bool(secret) and clip.copy(secret)})
            case ("POST", "person", pid, "account"):  # a website asks for a password: the one of this customer there
                data = json.loads(self.raw)
                with app.guard:
                    if pid not in app.vault.people:
                        return self.reply({"error": "This customer was deleted"}, 404)
                    person = app.vault.people[pid]
                    save, answer = account.on_site(person, str(data.get("site") or ""), data)
                    app.last_use = time.time()
                    if save:
                        app.vault.save({**person, **save})
                self.reply(answer)
            case _:
                raise KeyError


def extension_version() -> str | None:
    """The one in the folder. An update replaces the folder, but the browser goes on with the old one until it is restarted."""
    try:
        return json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        return None


@lru_cache(maxsize=16)
def qr(text: str) -> str:
    return segno.make(text, error="m").svg_data_uri(scale=6, border=2)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # on Windows, reuse would let a second copy share the port
    tls: ssl.SSLContext | None = None

    def finish_request(self, request, client_address) -> None:
        if self.tls:  # here, not in accept(), so one slow phone can't block the others
            request.settimeout(15)
            request = self.tls.wrap_socket(request, server_side=True)
        super().finish_request(request, client_address)

    def handle_error(self, request, client_address) -> None:
        pass  # phones drop connections while showing the certificate warning


def start(app: App) -> list[Server]:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(*certificate(app.data))
    servers = []
    for cls, host, port, tls in ((Desk, "127.0.0.1", DESK, None), (Phone, "0.0.0.0", WIFI, ctx),
                                 (Phone, "127.0.0.1", USB, None)):
        server = Server((host, port), type(cls.__name__, (cls,), {"app": app}))
        server.tls = tls
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
    threading.Thread(target=keep_tidy, args=(app,), daemon=True).start()
    threading.Thread(target=be_found, args=(app,), daemon=True).start()
    return servers


def be_found(app: App) -> None:
    """The router gave this PC another address: the phone app asks the whole network, and only its own PC answers."""
    ask, answer = (f"bitaqa{mark}{app.fingerprint}".encode() for mark in "?!")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.bind(("0.0.0.0", WIFI))
        except OSError:
            return  # the app still finds this PC by trying the addresses one by one
        while True:
            try:
                text, who = s.recvfrom(100)
                if text == ask:
                    s.sendto(answer, who)
            except OSError:  # Windows says here that an earlier answer did not arrive
                time.sleep(.1)


def keep_tidy(app: App) -> None:
    """Lock an unused app on time even when no page is open to ask for anything."""
    while True:
        time.sleep(30)
        app.tidy()


def main() -> None:
    netguard.enable()
    url = f"http://127.0.0.1:{DESK}"
    try:
        start(App())
    except OSError:
        print("Bitaqa Desk is already running. Opening it.")
        webbrowser.open(url)
        return
    print(f"\n  Bitaqa Desk is running: {url}\n  Keep this window open. Close it to stop.\n")
    webbrowser.open(url)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
