import json

import numpy as np
import pytest

from app import home, reader, typed
from app.server import App, only_fields
from idocr.places import communes

NIN = "109980172000420015"
CARD = {"nin": NIN, "last_name_ar": "بن علي", "first_name_ar": "ياسين", "birth_date": "1998-03-04", "flat": b"x"}
BACK = {"card_number": "200123456", "birth_date": "1998-03-04", "last_name_fr": "BENALI", "first_name_fr": "YACINE", "verified": ["birth_date"], "flat": b"x"}
MAGHRAOUA = next(i for i, c in enumerate(communes()) if c["fr"] == "Maghraoua")
AR, FR = "مغراوة العزيزية ولاية المدية", "Maghraoua EL Azizia W.MEDEA"


@pytest.fixture
def app(tmp_path, monkeypatch):
    a = App(tmp_path)
    a.vault.setup("long-password")
    monkeypatch.setattr("app.reader.decode", lambda data: np.zeros((9, 9, 3), np.uint8))

    class Cards:
        def front(self, img):
            return dict(self.fields), {}
        back = front
    a.reader = Cards()

    def shoot(side, fields, job=None):
        a.reader.fields = fields
        return a.scan(b"", side, job)
    a.shoot = shoot
    return a


# ---- the e-mail account ----
def test_a_new_customer_gets_an_address_and_a_password(app):
    d = app.shoot("front", CARD)
    f = d["fields"]
    assert (f["email"], f["email_made"]) == ("yacinebenali98@gmail.com", True) and f["email_password"].startswith("YacineBEN@")
    p = app.save_draft(d["id"], dict(f))
    assert (p["email"], p["email_password"], p["email_made"]) == (f["email"], f["email_password"], True)
    assert reader.fill_profile(p)["email_made"] is True and "email_password" not in reader.fill_profile(p)


def test_they_follow_the_exact_name_and_stay_when_it_is_the_same(app):
    d = app.shoot("front", CARD)
    first = d["fields"]["email_password"]
    same = app.shoot("back", BACK, d["id"])["fields"]
    assert (same["email"], same["email_password"]) == ("yacinebenali98@gmail.com", first)
    other = app.shoot("back", {**BACK, "last_name_fr": "BENALLI"}, app.shoot("front", {**CARD, "nin": "1" * 18})["id"])["fields"]
    assert other["email"] == "yacinebenalli98@gmail.com" and other["email_password"].startswith("YacineBEN@")


def test_what_a_person_wrote_is_never_replaced(app):
    pid = app.vault.save({"nin": NIN, "email": "own@mail.dz"})["id"]
    d = app.shoot("front", CARD)
    assert d["known"] == pid and d["fields"]["email"] == "own@mail.dz" and not d["fields"].get("email_password") and not d["fields"].get("email_made")
    app.vault.save({"id": pid, "nin": NIN, "email_password": "only-a-password"})
    assert app.shoot("front", CARD)["fields"]["email_password"] == "only-a-password"


def test_typed_over_in_the_form(app):
    d = app.shoot("front", CARD)
    p = app.save_draft(d["id"], {**d["fields"], "email": "own@mail.dz", "email_made": False})
    assert (p["email"], p["email_made"]) == ("own@mail.dz", False)
    assert only_fields({"email": "own@mail.dz"})["email_made"] is False and only_fields({"email": "", "email_made": True})["email_made"] is False


def test_an_address_saved_while_the_form_was_open_wins(app):
    pid = app.vault.save({"nin": NIN, "last_name_fr": "BENALI"})["id"]
    d = app.shoot("front", CARD)
    app.vault.save({**app.vault.people[pid], "email": "own@mail.dz", "email_made": False})
    p = app.save_draft(d["id"], dict(d["fields"]))
    assert (p["email"], p["email_made"], p.get("email_password")) == ("own@mail.dz", False, None)


def test_a_customer_found_only_when_saving_keeps_the_address(app):
    pid = app.vault.save({"nin": NIN, "email": "own@mail.dz", "address": "حي النخيل", "address_fr": "Cité Nakhil"})["id"]
    d = app.shoot("front", {**CARD, "nin": "9" * 18, "res_commune": MAGHRAOUA})
    p = app.save_draft(d["id"], {**d["fields"], "nin": NIN})
    assert p["id"] == pid and (p["email"], p["address"], p["address_fr"]) == ("own@mail.dz", "حي النخيل", "Cité Nakhil") and not p.get("email_made")


def test_no_name_no_address(app):
    f = app.shoot("front", {"nin": NIN, "flat": b"x"})["fields"]
    assert "email" not in f and "email_password" not in f


def test_drafts_with_an_account_can_be_sent(app):
    assert "yacinebenali98" in json.dumps(app.shoot("front", CARD), ensure_ascii=False)


# ---- the home address ----
def test_the_commune_brings_its_address_in_both_languages(app):
    d = app.shoot("front", {**CARD, "res_commune": MAGHRAOUA, "res_wilaya": 26})
    assert (d["fields"]["address"], d["fields"]["address_fr"]) == (AR, FR)
    d = app.shoot("front", {**CARD, "res_commune": 0}, d["id"])  # read better the second time
    assert not d["fields"].get("address") and not d["fields"].get("address_fr")


def test_a_saved_address_is_kept_and_only_the_missing_one_is_added(app):
    app.vault.save({"nin": NIN, "address": "حي النخيل"})
    f = app.shoot("front", {**CARD, "res_commune": MAGHRAOUA})["fields"]
    assert (f["address"], f["address_fr"]) == ("حي النخيل", FR)


def test_customers_saved_before_get_it_on_websites():
    assert reader.fill_profile({"res_commune": MAGHRAOUA})["address_fr"] == FR
    assert reader.fill_profile({"res_commune": MAGHRAOUA, "address_fr": "Cité"})["address_fr"] == "Cité"
    assert "address_fr" not in reader.fill_profile({"res_commune": 0}) and home.of(None) == {}


def test_an_old_latin_address_moves_to_the_french_one(tmp_path):
    a = App(tmp_path)
    a.vault.setup("long-password")
    one, two = a.vault.save({"address": "Cité 5 juillet"})["id"], a.vault.save({"address": "حي النخيل"})["id"]
    a.vault.close()
    assert a.vault.unlock("long-password")
    assert (a.vault.people[one]["address_fr"], a.vault.people[one]["address"], a.vault.people[two]["address"]) == ("Cité 5 juillet", "", "حي النخيل")


def test_an_address_typed_on_a_website_is_filed_by_its_letters():
    assert typed.apply({"address": "حي النخيل"}, {"address": "Cité Nakhil"}) == ({"address_fr": "Cité Nakhil"}, {})
    assert typed.apply({"address_fr": "Cité"}, {"address": "Autre cité"})[1] == {"address_fr": {"new": "Autre cité", "old": "Cité"}}
    assert typed.apply({}, {"address_fr": "Cité Nakhil"}, force=True)[0] == {"address_fr": "Cité Nakhil"}
