"""What the phone app relies on: being found, news about its own scans, correcting them while they are open, and never a customer."""

import json
import re
import random
import socket
import ssl
import threading
import urllib.error
import urllib.request

import pytest

from app import server
from app.server import App

JOB = "0123456789abcdef"
FRONT = {"nin": "109980172000420015", "last_name_ar": "بن علي", "card_number": "200123456"}


class FakeReader:
    """Reads the same card every time, without the reading models."""

    def __init__(self):
        from idocr import load_template
        self.nin = FRONT["nin"]
        self.template, self.licence = (load_template(server.ROOT / "templates" / f"dz_{x}_front.json") for x in ("id", "licence"))

    def front(self, img):
        return {**FRONT, "nin": self.nin, "flat": b"photo"}, {"nin": "Not sure about this one"}

    def back(self, img):
        return {"last_name_fr": "BENALI", "first_name_fr": "YACINE", "flat": b"photo", "verified": []}, {}

    def receipt(self, img):
        return {"last_name_ar": "بن علي", "flat": b"photo", "marks": {"ratio": 1, "boxes": {}}}, {}

    def warm(self): pass
    def rest(self): pass


@pytest.fixture(scope="module")
def photo():
    import cv2
    import numpy as np
    return cv2.imencode(".jpg", np.zeros((40, 60, 3), np.uint8))[1].tobytes()


@pytest.fixture
def app(tmp_path):
    a = App(tmp_path / "a")
    a.__dict__["reader"] = FakeReader()
    a.vault.setup("long-password")
    return a


def three_free_ports() -> int:
    """The first of three free ports in a row, below the ones Windows gives to other programs by itself."""
    while True:
        first, held = random.randrange(20000, 45000), []
        try:
            for port, kind in ((first, socket.SOCK_STREAM), (first + 1, socket.SOCK_STREAM), (first + 1, socket.SOCK_DGRAM), (first + 2, socket.SOCK_STREAM)):
                held.append(socket.socket(socket.AF_INET, kind))
                held[-1].bind(("0.0.0.0" if port == first + 1 else "127.0.0.1", port))
            return first
        except OSError:
            pass
        finally:
            for s in held:
                s.close()


@pytest.fixture
def live(app, monkeypatch):
    first = three_free_ports()
    for i, name in enumerate(("DESK", "WIFI", "USB")):
        monkeypatch.setattr(server, name, first + i)
    monkeypatch.setattr(socket, "getfqdn", lambda host="": host)  # http.server looks the address up by name, a second each
    running = server.start(app)
    trust = ssl.create_default_context()
    trust.check_hostname, trust.verify_mode = False, ssl.CERT_NONE

    def ask(path, data=None, token=None):
        url = f"https://127.0.0.1:{server.WIFI}/p/{token or app.config['phone_token']}/{path}"
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data), context=trust, timeout=20) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()
    yield ask
    stops = [threading.Thread(target=s.shutdown) for s in running]  # each may take half a second
    [t.start() for t in stops], [t.join() for t in stops]
    for s in running:
        s.server_close()


def test_a_photo_sent_twice_is_one_scan(app, photo):
    assert app.scan(photo, "front", JOB)["id"] == JOB
    assert app.scan(photo, "front", JOB)["id"] == JOB  # the first answer was lost on the way
    assert app.scan(photo, "back", JOB)["sides"] == ["front", "back"] and len(app.drafts) == 1
    app.reader.nin = "109980172000420099"
    assert app.scan(photo, "front", JOB)["id"] != JOB and len(app.drafts) == 2  # another person's card


def test_a_receipt_taken_again_replaces_the_first(app, photo):
    assert app.scan(photo, "receipt", JOB)["id"] == app.scan(photo, "receipt", JOB)["id"] == JOB
    assert len(app.drafts) == 1


@pytest.mark.parametrize("job", ["", None, "x", '"><img src=x>12', JOB.upper(), JOB + "0", JOB + "\n"])
def test_only_a_plain_id_from_the_phone_is_used(app, photo, job):
    did = app.scan(photo, "front", job)["id"]
    assert did != job and re.fullmatch("[0-9a-f]{16}", did)


def test_news_follows_a_scan_to_its_end(app, photo):
    assert app.news([JOB]) == {JOB: {"state": "gone"}}
    d = app.scan(photo, "front", JOB)
    assert app.news([JOB]) == {JOB: {"state": "open", "sides": ["front"], "to_check": len(d["checks"])}}
    app.save_draft(JOB, {"last_name_fr": "BENALI"})
    assert app.news([JOB]) == {JOB: {"state": "saved"}}
    app.lock()
    assert app.news([JOB]) == {JOB: {"state": "saved"}}  # no customer in it, so locking keeps it


def test_the_phone_never_gets_a_customer(app, photo, live):
    status, text = live("photo?side=front&job=" + JOB, photo)
    assert status == 200 and json.loads(text)["job"] == JOB
    app.vault.save({"last_name_fr": "BENALI", "nin": FRONT["nin"]})
    said = text + live("hello?jobs=" + JOB)[1]
    assert not any(secret in said for secret in ("BENALI", *FRONT.values()))
    for path in ("people", "../api/people", "api/people", "drafts", "hello/people"):
        assert live(path)[0] == 404


def test_hello(app, live):
    status, text = live("hello")
    hello = json.loads(text)
    assert status == 200 and hello["name"] == socket.gethostname() and hello["locked"] is False and hello["extension"] is False
    before, app.ext_seen = app.last_use, server.time.time()
    assert json.loads(live("hello")[1])["extension"] is True
    assert app.last_use == before  # asking for news must not keep the customers unlocked
    app.lock()
    assert json.loads(live("hello")[1])["locked"] is True
    assert live("hello", token="wrong")[0] == 404


def test_the_qr_code_names_the_certificate_the_phone_will_see(app, live):
    import base64
    import hashlib
    der = ssl.PEM_cert_to_DER_cert(ssl.get_server_certificate(("127.0.0.1", server.WIFI)))
    assert base64.urlsafe_b64encode(hashlib.sha256(der).digest()[:16]).decode().rstrip("=") == app.fingerprint
    assert re.fullmatch(r"[\w-]{22}", app.fingerprint)


def test_only_the_right_pc_answers_a_search(app, live):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(3)
        s.sendto(f"bitaqa?{app.fingerprint}".encode(), ("127.0.0.1", server.WIFI))
        assert s.recvfrom(100)[0] == f"bitaqa!{app.fingerprint}".encode()
        s.settimeout(.4)
        for other in (b"bitaqa?" + b"A" * 22, b"", b"hello", b"x" * 500):
            s.sendto(other, ("127.0.0.1", server.WIFI))
            with pytest.raises(OSError):
                s.recvfrom(100)
        s.settimeout(3)
        s.sendto(f"bitaqa?{app.fingerprint}".encode(), ("127.0.0.1", server.WIFI))  # and it still answers after junk
        assert s.recvfrom(100)[0].startswith(b"bitaqa!")


def test_the_extension_hears_about_waiting_cards_only_with_its_key(app, live, photo):
    def ask(key):
        r = urllib.request.Request(f"http://127.0.0.1:{server.DESK}/api/ext/status", headers={"X-Bitaqa-Key": key})
        with urllib.request.urlopen(r, timeout=5) as got:
            return json.loads(got.read())
    app.scan(photo, "front", JOB)
    live("hello")
    before = app.last_use
    assert ask(app.config["ext_key"]) == {"waiting": 1, "phone": True, "extension": server.extension_version()}
    assert app.last_use == before and json.loads(live("hello")[1])["extension"] is True
    with pytest.raises(urllib.error.HTTPError):
        ask("wrong")


def lines(text) -> dict:
    return {x["key"]: x for g in json.loads(text)["groups"] for x in g["lines"]}


def test_a_scan_is_checked_corrected_and_saved_on_the_phone(app, photo, live):
    def tell(**what):
        return live("scan/" + JOB, json.dumps(what).encode())
    live("photo?side=front&job=" + JOB, photo)
    status, text = live("scan/" + JOB)
    seen = lines(text)
    assert status == 200 and seen["nin"]["text"] == FRONT["nin"] and seen["nin"]["check"] == "Not sure about this one"
    assert seen["nin"]["spot"]["photo"] == "front" and len(seen["nin"]["spot"]["box"]) == 4
    assert seen["last_name_fr"]["text"] == "BENALI" and seen["last_name_fr"]["check"].startswith("Guessed")

    for wrong, why in (({"nin": "12"}, "18 digits, this one has 2"), ({"birth_date": "31/02/1998"}, "no such date"),
                       ({"birth_date": "soon"}, "like 04/03/1998"), ({"expiry_date": "XX/XX/2030"}, "whole date"),
                       ({"birth_wilaya": 99}, "from the list"), ({"sex": "?"}, "M or F"),
                       ({"email_password": "x"}, "only be changed on the PC"), ({"id": "x"}, "only be changed on the PC")):
        status, text = tell(changes=wrong)
        assert status == 422 and why in text
    assert app.drafts[JOB]["fields"]["nin"] == FRONT["nin"]

    seen = lines(tell(right=["nin"], changes={"birth_date": "04031998", "first_name_ar": "ياسين"})[1])
    assert seen["nin"]["check"] is None and seen["birth_date"]["text"] == "04/03/1998"
    assert seen["first_name_fr"]["text"] == "YACINE" and seen["first_name_fr"]["check"]  # still a guess
    assert app.drafts[JOB]["fields"]["email"] == "yacinebenali98@gmail.com"  # it follows the name, on the PC only

    seen = lines(tell(changes={"first_name_ar": "محمد", "last_name_fr": "BENALLY"}, right=[])[1])
    assert seen["first_name_fr"]["text"] == "MOHAMED" and seen["last_name_fr"]["text"] == "BENALLY" and not seen["last_name_fr"]["check"]

    assert json.loads(live(f"scan/{JOB}/save", b"")[1]) == {"ok": True}
    [p] = app.vault.people.values()
    assert (p["nin"], p["last_name_fr"], p["first_name_fr"], p["birth_date"]) == (FRONT["nin"], "BENALLY", "MOHAMED", "1998-03-04")
    assert p["email"] == "mohamedbenally98@gmail.com" and p["email_made"]
    assert app.news([JOB])[JOB]["state"] == "saved" and not app.drafts
    for path, data in (("scan/" + JOB, None), ("scan/" + JOB, b"{}"), (f"scan/{JOB}/save", b""), (f"scan/{JOB}/photo/front", None)):
        status, text = live(path, data)
        assert status == 422 and "no longer open" in text  # saved: the phone can't read it any more


def test_the_phone_sees_only_its_card(app, photo, live):
    secrets = {"phone": "0555123456", "email": "own@mail.dz", "email_password": "Secret@99", "notes": "owes 200",
               "mother_first_fr": "KHEIRA", "profession": "MASON"}
    app.vault.save({"nin": FRONT["nin"], "last_name_fr": "BENALI", **secrets})
    other = app.vault.save({"nin": "109980172000420099", "last_name_fr": "SOMEONE"})
    app.scan(photo, "front", JOB)
    said = live("scan/" + JOB)[1]
    assert json.loads(said)["saved_before"] and not any(v in said for v in (*secrets.values(), "SOMEONE"))
    for path in ("scan/" + other["id"], "scan/fedcba9876543210", f"scan/{JOB}/photo/at", f"scan/{JOB}/photo/back"):
        assert live(path)[0] == 422
    assert live("scan")[0] == live(f"scan/{JOB}/people")[0] == live("", b"")[0] == 404
    assert live(f"scan/{JOB}/save", b"")[0] == 200
    p = app.vault.by_nin(FRONT["nin"])
    assert {k: p[k] for k in secrets} == secrets  # what the phone never saw is not lost either
    app.scan(photo, "front", JOB[::-1])
    app.lock()
    for path, data in (("scan/" + JOB[::-1], None), ("scan/" + JOB[::-1], b"{}"), (f"scan/{JOB[::-1]}/save", b"")):
        assert live(path, data)[0] == 403


def test_a_correction_stays_when_the_other_side_arrives(app, photo):
    from app import onphone
    app.scan(photo, "front", JOB)
    onphone.correct(app, JOB, {"last_name_fr": "BENALLI", "nin": "109980172000420011"}, [])
    d = app.scan(photo, "back", JOB)
    assert d["fields"]["last_name_fr"] == "BENALLI" and "BENALI" in d["checks"]["last_name_fr"]  # the card says something else
    assert d["fields"]["first_name_fr"] == "YACINE" and "first_name_fr" not in d["checks"]
    d = app.scan(photo, "front", JOB)  # taken again, and the NIN is misread the same way: still this person
    assert d["id"] == JOB and len(app.drafts) == 1
    assert d["fields"]["nin"] == "109980172000420011" and d["checks"]["nin"] == "The photo says " + FRONT["nin"]


def test_a_line_found_right_is_not_asked_about_again(app, photo):
    from app import onphone
    app.scan(photo, "front", JOB)
    onphone.correct(app, JOB, {}, ["nin", "last_name_fr"])
    d = app.scan(photo, "front", JOB)
    assert not {"nin", "last_name_fr"} & set(d["checks"]) and d["fields"]["last_name_fr"] == "BENALI"


def test_only_real_blood_types_come_from_the_phone(app, photo):
    from app import onphone
    app.scan(photo, "front", JOB)
    onphone.correct(app, JOB, {"blood_type": "0 +"}, [])
    assert app.drafts[JOB]["fields"]["blood_type"] == "O+"
    with pytest.raises(ValueError, match="8 blood types"):
        onphone.correct(app, JOB, {"blood_type": "A"}, [])  # the sign is never guessed for a person
    onphone.correct(app, JOB, {"blood_type": ""}, [])
    assert app.drafts[JOB]["fields"]["blood_type"] == ""


def test_places_and_presumed_dates_on_the_phone(app, photo, live):
    from app import onphone
    from idocr.places import communes
    app.scan(photo, "front", JOB)
    fields = app.drafts[JOB]["fields"]
    algiers = next(i for i, c in enumerate(communes()) if c["wilaya"] == 16)
    seen = lines(json.dumps(onphone.correct(app, JOB, {"birth_commune": algiers}, [])))
    assert fields["birth_wilaya"] == 16 and seen["birth_wilaya"]["text"].startswith("16 ") and seen["birth_commune"]["code"] == algiers
    onphone.correct(app, JOB, {"birth_wilaya": 17}, [])
    assert fields["birth_commune"] is None  # it was in the other one
    seen = lines(json.dumps(onphone.correct(app, JOB, {"birth_date": "XX/XX/1971"}, [])))
    assert fields["birth_date"] == "1971" and seen["birth_date"]["text"] == "XX/XX/1971" and seen["birth_presumed"]["text"] == "Yes"
    onphone.correct(app, JOB, {"birth_date": "4/3/1971"}, [])
    assert fields["birth_date"] == "1971-03-04" and fields["birth_presumed"] is False
    there = json.loads(live("places")[1])
    assert len(there["communes"]) == len(communes()) and there["communes"][algiers][0] == 16 and there["wilayas"][15][0] == 16


def test_a_receipt_shows_where_its_lines_are(app, photo):
    from app import onphone
    app.scan(photo, "receipt", JOB)
    app.drafts[JOB]["marks"]["boxes"]["last_name_ar"] = [.1, .2, .3, .04]
    seen = lines(json.dumps(onphone.view(app, JOB)))
    assert seen["last_name_ar"]["spot"] == {"photo": "receipt", "box": [.1, .2, .3, .04], "shape": 1} and seen["nin"]["spot"] is None
    onphone.correct(app, JOB, {"nin": FRONT["nin"]}, [])
    assert app.scan(photo, "receipt", JOB)["fields"]["nin"] == FRONT["nin"]  # taken again: what was typed stays
