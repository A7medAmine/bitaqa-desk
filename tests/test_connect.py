import json
import logging
import threading
import urllib.error
import urllib.request

import pytest

from app import server
from app.desktop import NoDetails
from app.server import App

NONCE = "n" * 40


@pytest.fixture
def app(tmp_path):
    return App(tmp_path / "a")


def test_extension_gets_the_key_only_after_a_yes_and_only_once(app):
    code = app.pair(NONCE)["code"]
    assert app.pair(NONCE) == {"code": code}
    app.pairing["answer"] = True
    assert app.pair(NONCE) == {"key": app.config["ext_key"]}
    assert "key" not in app.pair(NONCE)  # asking again starts over


def test_a_yes_is_not_given_to_another_asker(app):
    app.pair(NONCE)
    app.pairing["answer"] = True
    assert "key" not in app.pair("x" * 40)


def test_a_no_is_final(app):
    app.pair(NONCE)
    app.pairing["answer"] = False
    with pytest.raises(ValueError):
        app.pair(NONCE)


@pytest.fixture
def desk(app, monkeypatch):
    """The desk door alone, on any free port. Asks it and gives back (status, answer, session cookie)."""
    door = server.Server(("127.0.0.1", 0), type("Desk", (server.Desk,), {"app": app}))
    monkeypatch.setattr(server, "DESK", door.server_port)
    threading.Thread(target=door.serve_forever, args=(.05,), daemon=True).start()

    def ask(path, data=None, **headers):
        r = urllib.request.Request(f"http://127.0.0.1:{door.server_port}/api/{path}", data and json.dumps(data).encode(),
                                   {k.replace("_", "-"): v for k, v in headers.items()})
        try:
            with urllib.request.urlopen(r, timeout=20) as got:
                return got.status, json.loads(got.read()), (got.headers["Set-Cookie"] or "").split(";")[0]
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read()), e.headers["Set-Cookie"] or ""
    yield ask
    door.shutdown()
    door.server_close()


def test_the_password_in_the_extension_opens_the_customers_and_the_page(app, desk):
    app.vault.setup("long-password")
    app.vault.save({"last_name_fr": "BENALI"})
    app.lock()
    key = app.config["ext_key"]
    assert desk("ext/people", X_Bitaqa_Key=key)[:2] == (403, {"error": "Locked"})
    status, answer, cookie = desk("ext/unlock", {"password": "long-password"}, X_Bitaqa_Key=key)
    assert (status, answer) == (200, {"ok": True}) and cookie.startswith("desk=")
    assert desk("ext/people", X_Bitaqa_Key=key)[1][0]["name"].startswith("BENALI")
    assert desk("people", Cookie=cookie)[1]["count"] == 1  # the page of the same browser needs no password
    assert desk("people")[0] == 403                        # another browser still does
    app.lock()
    assert desk("people", Cookie=cookie)[0] == 403


def test_unlocking_needs_both_the_connection_key_and_the_password(app, desk):
    key = app.config["ext_key"]
    assert desk("ext/unlock", {"password": "long-password"}, X_Bitaqa_Key=key)[0] == 422  # no password was chosen yet
    app.vault.setup("long-password")
    app.lock()
    for headers in ({}, {"X_Bitaqa_Key": "wrong"}, {"X_Bitaqa_Pair": NONCE}):
        status, _, cookie = desk("ext/unlock", {"password": "long-password"}, **headers)
        assert status == 403 and not cookie and not app.vault.unlocked
    status, answer, cookie = desk("ext/unlock", {"password": "wrong-password"}, X_Bitaqa_Key=key)
    assert (status, answer, cookie) == (422, {"error": "Wrong password"}, "") and not app.vault.unlocked


def test_the_shop_address_goes_to_the_extension_and_never_to_a_customer(app, desk):
    app.vault.setup("long-password")
    pid = app.vault.save({"last_name_fr": "BENALI", "email": "own@mail.dz"})["id"]
    key, me = {"X_Bitaqa_Key": app.config["ext_key"]}, {"Cookie": "desk=" + app.sign_in(), "Origin": f"http://127.0.0.1:{server.DESK}"}
    assert desk(f"ext/person/{pid}", **key)[1]["shop_email"] == ""
    assert desk("shop-email", {"email": "Shop@Mail.dz"}, Origin=me["Origin"])[0] == 403  # only from the open page
    assert desk("shop-email", {"email": " Shop@Mail.dz "}, **me)[:2] == (200, {"shop_email": "shop@mail.dz"})
    assert desk("shop-email", {"email": "shop@"}, **me)[0] == 422 and app.config["shop_email"] == "shop@mail.dz"
    got = desk(f"ext/person/{pid}", **key)[1]
    assert (got["email"], got["shop_email"]) == ("own@mail.dz", "shop@mail.dz")
    said = desk(f"ext/person/{pid}", {"values": {"email": "SHOP@mail.dz", "phone": "0555123456"}, "mode": "force"}, **key)[1]
    assert said == {"saved": ["phone"], "ask": {}} and app.vault.people[pid]["email"] == "own@mail.dz"
    assert App(app.data).config["shop_email"] == "shop@mail.dz"  # after a restart
    assert desk("shop-email", {"email": ""}, **me)[1] == {"shop_email": ""}
    assert desk(f"ext/person/{pid}", {"values": {"email": "new@mail.dz"}, "mode": "force"}, **key)[1]["saved"] == ["email"]


def test_an_app_left_alone_for_hours_stays_open_after_unlocking(app, desk):
    app.vault.setup("long-password")
    app.lock()
    app.last_use = 0
    desk("ext/unlock", {"password": "long-password"}, X_Bitaqa_Key=app.config["ext_key"])
    app.tidy()
    assert app.vault.unlocked


def test_the_lock_screen_can_look_without_loading_card_reading(app, desk, monkeypatch):
    woken = []
    monkeypatch.setattr(app, "wake", lambda: woken.append(1))
    app.vault.setup("long-password")
    app.last_use = before = 5e9
    assert desk("state?peek=1")[1] == {"setup": True, "open": False} and not woken and app.last_use == before
    desk("state")
    assert woken


def test_backup_moves_to_a_new_pc(app, tmp_path):
    app.vault.setup("long-password")
    app.vault.save({"last_name_fr": "BENALI"})
    new = App(tmp_path / "b")
    new.restore(app.vault.backup())
    assert new.vault.is_setup and new.vault.unlock("long-password")
    assert [p["last_name_fr"] for p in new.vault.people.values()] == ["BENALI"]


def test_restore_never_replaces_customers_and_refuses_other_files(app, tmp_path):
    new = App(tmp_path / "b")
    for junk in (b"hello", b"", b"SQLite format 3\0" + b"\0" * 200):
        with pytest.raises(ValueError):
            new.restore(junk)
    assert not new.vault.is_setup and not (new.data / "restore.tmp").exists()
    app.vault.setup("long-password")
    with pytest.raises(ValueError):
        app.restore(app.vault.backup())


def test_error_log_never_holds_the_text():
    try:
        raise RuntimeError("BENALI 109980172000420015")
    except RuntimeError as e:
        rec = logging.LogRecord("x", logging.ERROR, "f", 1, "secret BENALI", None, (type(e), e, e.__traceback__))
    line = NoDetails().format(rec)
    assert "RuntimeError at test_connect.py" in line and "BENALI" not in line


def test_every_file_the_pages_ask_for_is_there():
    import re
    from app.server import STATIC, WEB
    for name in STATIC:
        assert (WEB / "fonts" / name if name.endswith("woff2") else WEB / name).is_file()
    text = "".join((WEB / f).read_text(encoding="utf-8") for f in ("desk.html", "desk.css", "desk.js", "phone.html"))
    assert set(re.findall(r"(?:/static/|TOKEN/)([\w.]+)", text)) <= set(STATIC)


def test_the_panel_can_show_and_copy_the_mailbox(app, desk, monkeypatch):
    copied = []
    monkeypatch.setattr(server.clip, "copy", lambda text: bool(copied.append(text) or True))
    app.vault.setup("long-password")
    mine = app.vault.save({"last_name_fr": "BENALI", "email": "own@mail.dz", "email_password": "Mail@11"})["id"]
    none = app.vault.save({"last_name_fr": "KACI", "first_name_fr": "AMEL", "birth_date": "1998-03-04"})["id"]
    own = app.vault.save({"last_name_fr": "SAIDI", "email": "saidi@mail.dz"})["id"]
    key = {"X_Bitaqa_Key": app.config["ext_key"]}
    assert desk(f"ext/person/{mine}/mailbox")[0] == 403
    assert desk(f"ext/person/{mine}/mailbox", **key)[1] == {"email": "own@mail.dz", "email_made": None, "email_password": "Mail@11"}
    assert "Mail@11" not in json.dumps(desk(f"ext/person/{mine}", **key)[1])  # this one goes into the website's page
    assert desk(f"ext/person/{mine}/clip", {"x": 1}, **key)[1] == {"ok": True} and copied == ["Mail@11"]
    assert desk(f"ext/person/{none}/clip", {"x": 1}, **key)[1] == {"ok": False} and len(copied) == 1
    made = desk(f"ext/person/{none}/mailbox", {"x": 1}, **key)[1]
    assert made["email"] == "amelkaci98@gmail.com" and made["email_made"] is True and made["email_password"].startswith("AmelKAC@")
    assert desk(f"ext/person/{none}/mailbox", {"x": 1}, **key)[1] == made == desk(f"ext/person/{none}/mailbox", **key)[1]  # only once
    assert desk(f"ext/person/{own}/mailbox", {"x": 1}, **key)[1]["email_password"] is None  # their own address is left alone
    app.lock()
    assert desk(f"ext/person/{mine}/mailbox", **key)[0] == 403


def test_a_website_password_is_made_saved_and_deleted(app, desk):
    app.vault.setup("long-password")
    pid = app.vault.save({"last_name_fr": "BENALI", "first_name_fr": "YACINE", "phone": "0555123456"})["id"]
    key, me = {"X_Bitaqa_Key": app.config["ext_key"]}, {"Cookie": f"desk={app.sign_in()}", "Origin": f"http://127.0.0.1:{server.DESK}"}
    ask = f"ext/person/{pid}/account"
    assert desk(ask, {"site": "anae.dz", "make": True})[0] == 403  # not the extension
    said = desk(ask, {"site": "anae.dz", "make": True, "email": "a@b.dz"}, **key)[1]
    assert desk(ask, {"site": "anae.dz"}, **key)[1]["password"] == said["password"]
    assert desk(ask, {"site": "cnas.dz"}, **key)[1] == {"password": None}
    assert desk(ask, {"site": "nowhere"}, **key)[0] == 422 and desk("ext/person/gone/account", {"site": "a.dz"}, **key)[1] == {"error": "This customer was deleted"}
    assert said["password"] not in json.dumps(desk(f"ext/person/{pid}", **key)[1])
    desk(f"ext/person/{pid}", {"values": {"email": "c@d.dz"}, "mode": "auto"}, **key)  # what is typed later leaves it alone
    kept = desk(f"people/{pid}", **me)[1]
    assert [(a["site"], a["email"], a["password"]) for a in kept["accounts"]] == [("anae.dz", "a@b.dz", said["password"])] and kept["email"] == "c@d.dz"
    door = f"http://127.0.0.1:{server.DESK}/api/people/{pid}/accounts/{kept['accounts'][0]['id']}"
    urllib.request.urlopen(urllib.request.Request(door, method="DELETE", headers=me), timeout=20)
    assert app.vault.people[pid]["accounts"] == [] and app.vault.people[pid]["phone"] == "0555123456"
    app.lock()
    assert desk(ask, {"site": "anae.dz", "make": True}, **key)[0] == 403
