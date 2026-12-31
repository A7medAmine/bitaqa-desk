import re

import pytest

from app import account, reader, typed
from app.server import App, kind_of

SECRET = "PASSPORT OF BENALI".encode()


@pytest.fixture
def app(tmp_path):
    a = App(tmp_path / "a")
    a.vault.setup("long-password")
    return a


def test_files_are_unreadable_on_disk_and_come_back_whole(app):
    pid = app.vault.save({"last_name_fr": "BENALI"})["id"]
    f = app.vault.add_file(pid, "جواز السفر BENALI.pdf", SECRET * 5000)
    assert app.vault.file(pid, f["id"]) == ("جواز السفر BENALI.pdf", SECRET * 5000)
    assert [x["name"] for x in app.vault.files(pid)] == ["جواز السفر BENALI.pdf"]
    app.vault.db.commit()
    raw = b"".join(p.read_bytes() for p in app.data.iterdir())
    assert b"BENALI" not in raw and "جواز".encode() not in raw


def test_nothing_opens_when_locked(app):
    pid = app.vault.save({})["id"]
    fid = app.vault.add_file(pid, "a.txt", SECRET)["id"]
    app.lock()
    for call in (lambda: app.vault.files(pid), lambda: app.vault.file(pid, fid), lambda: app.vault.add_file(pid, "b", b"b"), lambda: app.vault.delete_file(pid, fid)):
        with pytest.raises(PermissionError):
            call()


def test_a_file_belongs_to_one_customer(app):
    a, b = app.vault.save({})["id"], app.vault.save({})["id"]
    fid = app.vault.add_file(a, "a.txt", SECRET)["id"]
    with pytest.raises(KeyError):
        app.vault.file(b, fid)
    app.vault.db.execute("UPDATE files SET person=?", (b,))  # someone changes the database by hand
    with pytest.raises(Exception):
        app.vault.file(b, fid)


def test_deleting_a_customer_deletes_the_files(app):
    a, b = app.vault.save({})["id"], app.vault.save({})["id"]
    app.vault.add_file(a, "a", SECRET), app.vault.add_file(b, "b", SECRET)
    app.vault.delete(a)
    assert app.vault.db.execute("SELECT person FROM files").fetchall() == [(b,)]


@pytest.mark.parametrize("name, want", [("..\\..\\evil.exe", "evil.exe"), ("a/b:c?.pdf", "a b c .pdf"), ("", "File"), ("x\r\ny", "x  y"), ("gpj.\u202eexe", "gpj. exe")])
def test_file_names_are_harmless(app, name, want):
    assert app.vault.add_file(app.vault.save({})["id"], name, b"x")["name"] == want


def test_empty_big_and_unknown_are_refused(app):
    pid = app.vault.save({})["id"]
    for data in (b"", b"x" * 25_000_001):
        with pytest.raises(ValueError):
            app.vault.add_file(pid, "a", data)
    with pytest.raises(KeyError):
        app.vault.add_file("nobody", "a", b"x")


def test_backup_holds_the_files_and_older_backups_still_open(app, tmp_path):
    pid = app.vault.save({"last_name_fr": "BENALI"})["id"]
    app.vault.add_file(pid, "a.txt", SECRET)
    new = App(tmp_path / "b")
    app.vault.backup_to(new.data / "restore.tmp")
    new.restore()
    assert new.vault.unlock("long-password") and new.vault.file(pid, new.vault.files(pid)[0]["id"])[1] == SECRET
    app.vault.db.execute("DROP TABLE files")
    old = App(tmp_path / "c")
    old.restore(app.vault.backup())
    assert old.vault.unlock("long-password") and old.vault.files(pid) == []


def test_card_photos_are_kept_only_when_asked_and_only_once(app):
    pid = app.vault.save({})["id"]
    app.photos[pid] = {"at": 9e9, "front": b"\xff\xd8\xff1", "names": b"\xff\xd8\xff2"}
    assert app.vault.files(pid) == []
    assert (app.keep_photos(pid), app.keep_photos(pid)) == (1, 0) and len(app.vault.files(pid)) == 1


@pytest.mark.parametrize("data, want", [(b"\xff\xd8\xff\xe0", "image/jpeg"), (b"%PDF-1.7", "application/pdf"), (b"<html><script>", None),
                                        (b"<svg onload=alert(1)>", None), (b"RIFF1234WEBPVP8", "image/webp"), (b"MZ", None)])
def test_only_pictures_and_pdf_are_shown_in_the_browser(data, want):
    assert kind_of(data) == want


def test_the_email_password_never_reaches_a_website():
    p = {"email": "a@b.dz", "email_password": "Secret123!"}
    assert "email_password" not in reader.fill_profile(p) and reader.fill_profile(p)["email"] == "a@b.dz"
    assert typed.apply({}, {"email_password": "x"}, force=True) == ({}, {})


PERSON = {"first_name_fr": "Yacine", "last_name_fr": "BEN ALI", "birth_date": "1998-03-04"}


def test_addresses_come_from_the_name_and_are_never_given_twice():
    first = account.address(PERSON)
    assert first == "yacinebenali98@gmail.com" and account.address(PERSON, taken=[first.upper()]) != first
    assert account.address(PERSON, taken=["yacine.benali98@gmail.com"]) != first  # the same mailbox for Gmail
    some = [account.address(PERSON, t) for t in range(12)]
    assert len(set(some)) > 9 and all(re.fullmatch(r"[a-z][a-z0-9]{5,29}@gmail\.com", a) for a in some)


@pytest.mark.parametrize("person", [{"last_name_ar": "بن علي", "first_name_ar": "ياسين"}, {"last_name_fr": "LI"}, {"last_name_fr": "É-D'A", "birth_date": "1971"},
                                    {"first_name_fr": "ABDELOUAHAB MOHAMED", "last_name_fr": "BENABDERRAHMANE CHERIF EL HADJ", "birth_date": "1990-01-01"}])
def test_addresses_are_valid_for_every_name(person):
    for t in range(8):
        assert re.fullmatch(r"[a-z][a-z0-9]{5,29}@outlook\.com", account.address(person, t, "outlook.com"))


def test_address_needs_a_name_and_a_known_service():
    with pytest.raises(ValueError):
        account.address({})
    with pytest.raises(ValueError):
        account.address(PERSON, domain="evil.example")


@pytest.mark.parametrize("first, last, want", [
    ("Ahmed", "ABDAMINE", r"AhmedABD@\d\d"), ("YACINE", "BEN ALI", r"YacineBEN@\d\d"), ("MOHAMED EL AMINE", "OULD-KHAOUA", r"MohamedOUL@\d\d"),
    ("Fatima-Zohra", "D'ALI", r"FatimaDAL@\d\d"), ("Élodie", "É", r"ElodieE@\d\d"), ("LI", "BA", r"LiBA@\d{3}"), ("Yacine", "", r"Yacine@\d\d"), ("", "BENALI", r"Benali@\d\d")])
def test_passwords_are_made_from_the_name(first, last, want):
    some = {account.password({"first_name_fr": first, "last_name_fr": last}) for _ in range(60)}
    assert len(some) > 20 and all(re.fullmatch(want, p) and len(p) >= 8 for p in some)


def test_a_password_from_an_arabic_name_and_never_without_one():
    assert re.fullmatch(r"YacineBEN@\d\d", account.password({"last_name_ar": "بن علي", "first_name_ar": "ياسين"}))
    with pytest.raises(ValueError):
        account.password({})


# ---- the passwords of websites ----
@pytest.mark.parametrize("shortest, longest, want", [(0, 0, r"AbderrahmaneBEN@\d\d"), (0, 12, r"AbderrBEN@\d\d"), (0, 8, r"AbBEN@\d\d"), (20, 0, r"AbderrahmaneBEN@\d{4}"), (12, 12, r"AbderrBEN@\d\d")])
def test_a_password_fits_what_the_website_asks(shortest, longest, want):
    p = account.password({"first_name_fr": "ABDERRAHMANE", "last_name_fr": "BENALI"}, shortest, longest)
    assert re.fullmatch(want, p) and len(p) >= max(shortest, 8) and (not longest or len(p) <= longest)


def test_a_website_that_takes_too_few_characters_gets_none():
    with pytest.raises(ValueError, match="only 6 characters"):
        account.on_site(PERSON, "a.dz", {"make": True, "longest": 6})


def test_a_sign_up_gets_a_password_once_and_keeps_what_it_was_opened_with():
    save, said = account.on_site(PERSON, "www.anae.dz", {"make": True, "email": " a@b.dz ", "phone": ""})
    one = save["accounts"][0]
    assert said == {"password": one["password"], "new": True, "email": "a@b.dz"} and re.fullmatch(r"YacineBEN@\d\d", one["password"])
    assert (one["site"], one["email"]) == ("anae.dz", "a@b.dz") and "phone" not in one
    p = {**PERSON, **save}
    assert account.on_site(p, "anae.dz", {"make": True, "email": "a@b.dz"}) == ({}, {**said, "new": False})
    again = account.on_site(p, "anae.dz", {"password": "Mine#2027", "username": "yacine"})[0]["accounts"]
    assert [(a["id"], a["password"], a["username"], a["email"]) for a in again] == [(one["id"], "Mine#2027", "yacine", "a@b.dz")]


def test_a_sign_in_gets_only_what_was_saved_for_that_website():
    p = {**PERSON, "email_password": "Mail@11", "accounts": [{"id": "1", "site": "anae.dz", "at": 1, "password": "Anae@22", "email": "old@b.dz"}]}
    assert account.on_site(p, "anae.dz", {"email": "new@b.dz"}) == ({}, {"password": "Anae@22", "new": False, "email": "old@b.dz"})
    for other in ("cnas.dz", "x.anae.dz", "anae.dz.evil.com", "accounts.google.com"):
        assert account.on_site(p, other, {}) == ({}, {"password": None})
    assert account.on_site(p, "cnas.dz", {"make": True})[1]["password"] not in ("Mail@11", "Anae@22")


def test_the_email_password_goes_only_to_its_own_mailbox():
    p = {**PERSON, "email": "yacine@gmail.com", "email_password": "Mail@11"}
    for ask in ({}, {"make": True}):
        assert account.on_site(p, "accounts.google.com", ask) == ({}, {"password": "Mail@11", "new": False})
    for other in ("sites.google.com", "login.yahoo.com", "signup.live.com", "accounts.google.com.evil.com", "anae.dz"):
        assert account.on_site(p, other, {})[1]["password"] is None and account.on_site(p, other, {"make": True})[1]["password"] != "Mail@11"
    assert account.on_site(p, "accounts.google.com", {"password": "Typed#99"}) == ({"email_password": "Typed#99"}, {"password": "Typed#99", "new": False})


def test_no_two_websites_share_a_password():
    p = {**PERSON, "email_password": "YacineBEN@50"}
    for n in range(60):
        p |= account.on_site(p, f"site{n}.dz", {"make": True})[0]
    assert len({p["email_password"], *(a["password"] for a in p["accounts"])}) == 61


@pytest.mark.parametrize("site", ["", "localhost", "a b.dz", "a.dz/x", "<b>.dz", "a." + "b" * 300])
def test_only_real_websites_are_kept(site):
    with pytest.raises(ValueError):
        account.on_site(PERSON, site, {"make": True})


def test_website_accounts_are_encrypted_and_stay_out_of_the_profile(app):
    pid = app.vault.save({**PERSON, "accounts": [{"id": "1", "site": "anae.dz", "at": 1, "password": "Anae@22"}]})["id"]
    assert "Anae@22" not in str(reader.fill_profile(app.vault.people[pid]))
    app.vault.db.commit()
    assert b"Anae@22" not in b"".join(f.read_bytes() for f in app.data.iterdir())
