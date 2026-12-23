"""Bitaqa Desk server. Two separate doors:

    127.0.0.1:8777   the desk app and the browser extension (this PC only)
    Wi-Fi:8778       the phone page, HTTPS, can only SEND photos, never read customers
    127.0.0.1:8779   the same phone page for a phone on a USB cable (adb reverse)
"""

import json
import logging
import os
import secrets
import socket
import ssl
import threading
import time
import webbrowser
from datetime import date, datetime, timedelta, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import segno

from . import latin, netguard, reader, typed
from .vault import Vault

ROOT = Path(__file__).resolve().parent.parent
WEB, DATA = ROOT / "web", ROOT / "data"
DESK, WIFI, USB = 8777, 8778, 8779
MAX_BODY = 25_000_000
IDLE_LOCK = 30 * 60      # lock after 30 minutes without use
PHOTO_LIFE = 2 * 60 * 60  # card photos live in memory only, 2 hours at most
PERSON_FIELDS = {
    "nin", "card_number", "last_name_fr", "first_name_fr", "last_name_ar", "first_name_ar",
    "birth_date", "birth_presumed", "sex", "birth_wilaya", "birth_commune", "birth_act",
    "issue_date", "expiry_date", "issuing_authority", "blood_type",
    "father_first_fr", "mother_last_fr", "mother_first_fr",
    "father_first_ar", "mother_last_ar", "mother_first_ar",
    "phone", "email", "address", "res_wilaya", "res_commune", "notes", "family_status", "profession"}
TYPED = {"father_first_fr", "mother_last_fr", "mother_first_fr", "father_first_ar",
         "mother_last_ar", "mother_first_ar", "phone", "email", "address", "res_wilaya",
         "res_commune", "notes", "birth_act", "family_status", "profession"}


class App:
    def __init__(self, data: Path = DATA) -> None:
        self.data = data
        self.vault = Vault(data / "customers.db")
        self.reader = reader.Reader(ROOT / "templates" / "dz_id_front.json")
        self.drafts: dict[str, dict] = {}
        self.photos: dict[str, dict] = {}
        self.sessions: set[str] = set()
        self.last_use = time.time()
        self.guard = threading.RLock()
        self.config_path = data / "config.json"
        self.config = (json.loads(self.config_path.read_text()) if self.config_path.exists() else
                       {"phone_token": secrets.token_urlsafe(18), "ext_key": secrets.token_urlsafe(18)})
        self.save_config()

    def save_config(self) -> None:
        self.config_path.write_text(json.dumps(self.config))

    def lock(self) -> None:
        with self.guard:
            self.vault.close()
            self.sessions.clear()
            self.drafts.clear()
            self.photos.clear()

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
        img = reader.decode(data)
        fields, checks = self.reader.front(img) if side == "front" else self.reader.back(img)
        flat = reader.printable(img, self.reader.template if side == "front" else None)
        with self.guard:
            if not self.vault.unlocked:
                raise PermissionError("The desk app is locked.")
            self.last_use = time.time()
            d = self.drafts.get(job or "")
            if d is None or side in d["sides"] and side == "front" and \
                    fields.get("nin") != d["fields"].get("nin"):
                d = {"id": secrets.token_hex(8), "at": time.time(), "fields": {}, "checks": {},
                     "sides": [], "known": None}
                self.drafts[d["id"]] = d
            if side == "back" and "front" not in d["sides"]:
                d["checks"]["nin"] = "Take a photo of the front too"
            for k, v in d.pop("guess", {}).items():  # a guess must never compete with the card
                if d["fields"].get(k) == v:
                    del d["fields"][k]
                    d["checks"].pop(k, None)
            reader.merge(d["fields"], d["checks"], side, fields, checks)
            if side not in d["sides"]:
                d["sides"].append(side)
            known = self.vault.by_nin(d["fields"].get("nin"))
            if not known and "front" not in d["sides"]:
                # The back came after the customer was saved: attach it to that customer.
                known = self.vault.by_card(d["fields"].get("card_number"))
                if known:
                    d["checks"].pop("nin", None)
                    d["fields"] = {**{k: v for k, v in known.items() if k in PERSON_FIELDS},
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
            d["guess"] = latin.suggest(d["fields"], self.vault.people.values())
            for k, v in d["guess"].items():
                d["fields"][k], d["checks"][k] = v, latin.ALWAYS
            self.photos.setdefault(d["id"], {"at": time.time()})[side] = flat
            return d

    def save_draft(self, did: str, fields: dict) -> dict:
        with self.guard:
            d = self.drafts[did]
            person = dict(self.vault.people.get(d["known"]) or {})
            person.update(only_fields(fields))
            twin = self.vault.by_nin(person.get("nin"))
            if twin and twin["id"] != person.get("id"):
                person = {**twin, **only_fields(fields)}
            saved = self.vault.save(person)
            del self.drafts[did]
            if did in self.photos:
                self.photos[saved["id"]] = self.photos.pop(did)
            return saved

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
    for k in ("birth_date", "issue_date", "expiry_date"):
        if out.get(k) and len(out[k]) == 10:
            date.fromisoformat(out[k])  # refuse 31 February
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
        self.send_header("Content-Type", ctype + ("" if ctype.startswith("image") else "; charset=utf-8"))
        self.send_header("Content-Length", str(len(body)))
        for k, v in {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                     "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
                     "Content-Security-Policy": "default-src 'self' 'unsafe-inline' data: blob:; frame-ancestors 'none'",
                     **{k.replace("_", "-"): v for k, v in headers.items()}}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            self.close_connection = True
            raise ValueError("That photo is too big")
        return self.rfile.read(n)

    def handle_any(self) -> None:
        self.app.tidy()
        url = urlsplit(self.path)
        self.q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            self.raw = self.body()
            self.route(self.command, [p for p in url.path.split("/") if p])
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
            self.reply({"error": "Something went wrong. See the black window for details."}, 500)

    do_GET = do_POST = do_PUT = do_DELETE = handle_any


class Phone(Base):
    """Can send photos. Gets back only "ok" or what to redo, never customer data."""

    def route(self, method: str, path: list[str]) -> None:
        if len(path) < 2 or path[0] != "p" or \
                not secrets.compare_digest(path[1].encode(), self.app.config["phone_token"].encode()):
            raise KeyError
        if method == "GET" and len(path) == 2:
            return self.reply((WEB / "phone.html").read_bytes(), ctype="text/html")
        if method == "POST" and path[2:] == ["photo"]:
            side = "back" if self.q.get("side") == "back" else "front"
            d = self.app.scan(self.raw, side, self.q.get("job"))
            return self.reply({"job": d["id"], "sides": d["sides"], "to_check": len(d["checks"])})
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
        cookie = SimpleCookie(self.headers.get("Cookie") or "").get("desk")
        signed_in = app.vault.unlocked and cookie is not None and cookie.value in app.sessions
        if path == ["api", "state"]:
            return self.reply({"setup": app.vault.is_setup, "open": signed_in})
        if method == "POST" and path in (["api", "setup"], ["api", "unlock"]):
            password = json.loads(self.raw)["password"]
            if path[1] == "setup":
                app.vault.setup(password)
            elif not app.vault.unlock(password):
                time.sleep(1)
                raise ValueError("Wrong password")
            app.last_use = time.time()
            token = secrets.token_urlsafe(24)
            app.sessions.add(token)
            return self.reply({"ok": True}, Set_Cookie=f"desk={token}; HttpOnly; SameSite=Strict; Path=/")
        if not signed_in:
            raise PermissionError("Locked")
        if path != ["api", "drafts"] or method != "GET":  # the page polls this one by itself
            app.last_use = time.time()
        self.signed_in(method, path)

    def signed_in(self, method: str, path: list[str]) -> None:
        app, vault = self.app, self.app.vault
        data = json.loads(self.raw) if self.raw and path != ["api", "scan"] else {}
        match (method, *path):
            case ("POST", "api", "lock"):
                app.lock()
                self.reply({"ok": True})
            case ("GET", "api", "places"):
                self.reply({"wilayas": [{"code": w["code"], "fr": w["fr"], "ar": w["ar"]}
                                        for w in reader.wilayas().values()],
                            "communes": [[c["wilaya"], c["fr"], c["ar"]] for c in reader.communes()]})
            case ("GET", "api", "phone"):
                token = app.config["phone_token"]
                urls = [f"https://{ip}:{WIFI}/p/{token}" for ip in lan_ips()]
                usb = f"http://localhost:{USB}/p/{token}"
                self.reply({"wifi": [{"url": u, "qr": qr(u)} for u in urls],
                            "usb": {"url": usb, "qr": qr(usb)}, "ext_key": app.config["ext_key"]})
            case ("POST", "api", "phone", "reset"):
                app.config["phone_token"] = secrets.token_urlsafe(18)
                app.save_config()
                self.reply({"ok": True})
            case ("POST", "api", "scan"):
                self.reply(app.scan(self.raw, self.q.get("side", "front"), self.q.get("job")))
            case ("POST", "api", "latin"):
                names = {k: str(v)[:80] for k, v in data.items() if k in latin.FIELDS}
                self.reply({"names": latin.suggest(names, vault.people.values()), "why": latin.ALWAYS})
            case ("GET", "api", "drafts"):
                self.reply(sorted(app.drafts.values(), key=lambda d: d["at"]))
            case ("POST", "api", "drafts", did, "save"):
                self.reply(app.save_draft(did, data))
            case ("DELETE", "api", "drafts", did):
                app.drafts.pop(did, None)
                app.photos.pop(did, None)
                self.reply({"ok": True})
            case ("GET", "api", "people"):
                self.reply({"count": len(vault.people),
                            "rows": [brief(p) for p in vault.search(self.q.get("q", ""))]})
            case ("POST", "api", "people"):
                self.reply(vault.save(only_fields(data)))
            case ("GET", "api", "people", pid):
                self.reply({**vault.people[pid], "photos": [s for s in ("front", "back")
                                                            if s in app.photos.get(pid, {})]})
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
            case ("GET", "api", "day"):
                self.reply(app.day(date.fromisoformat(self.q.get("d") or date.today().isoformat())))
            case ("GET", "api", "photo", pid, ("front" | "back") as side):
                self.reply(app.photos[pid][side], ctype="image/jpeg")
            case ("GET", "print", pid):
                sides = [s for s in ("front", "back") if s in app.photos.get(pid, {})]
                if not sides:
                    raise KeyError
                imgs = "".join(f'<img src="/api/photo/{pid}/{s}">' for s in sides)
                self.reply("<!doctype html><title>Card copy</title><style>@page{size:A4;margin:20mm}"
                           "body{margin:0;text-align:center}img{display:block;width:85.6mm;height:54mm;"
                           "object-fit:contain;margin:0 auto 12mm}</style>" + imgs +
                           "<script>onload=()=>print()</script>", ctype="text/html")
            case ("GET", "api", "backup"):
                name = f"bitaqa-backup-{date.today().isoformat()}.db"
                self.reply(vault.backup(), ctype="application/octet-stream",
                           Content_Disposition=f'attachment; filename="{name}"')
            case _:
                raise KeyError

    def extension(self, method: str, path: list[str]) -> None:
        app = self.app
        key = self.headers.get("X-Bitaqa-Key") or ""
        if not secrets.compare_digest(key.encode(), app.config["ext_key"].encode()):
            raise PermissionError("Wrong connection key")
        if not app.vault.unlocked:
            raise PermissionError("Locked")
        match (method, *path):
            case ("GET", "people"):
                self.reply([brief(p) for p in app.vault.search(self.q.get("q", ""), 12)])
            case ("GET", "person", pid):
                app.last_use = time.time()
                self.reply(reader.fill_profile(app.vault.people[pid]))
            case ("POST", "person", pid):  # typed on a website: only what the card doesn't hold
                data = json.loads(self.raw)
                with app.guard:
                    if pid not in app.vault.people:
                        return self.reply({"error": "This customer was deleted"}, 404)
                    person = app.vault.people[pid]
                    save, ask = typed.apply(person, data["values"], data.get("mode") == "force")
                    if data.get("mode") == "ask":  # not sure it is this customer: save nothing yet
                        would = {**person, **save}
                        ask |= {k: {"new": typed.shown(would, k), "old": typed.shown(person, k)}
                                for k, v in save.items() if v is not None}
                        save = {}
                    if save:
                        app.last_use = time.time()
                        app.vault.save({**person, **save})
                self.reply({"saved": [k for k, v in save.items() if v is not None], "ask": ask})
            case _:
                raise KeyError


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
    return servers


def main() -> None:
    netguard.enable()
    try:
        import onnxruntime
        onnxruntime.disable_telemetry_events()
    except Exception:
        pass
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
