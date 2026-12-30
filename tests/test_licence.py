import json
from pathlib import Path

import numpy as np
import pytest

from app import licence, mrz, reader, server
from app.selftest import fake_mrz
from app.server import App

ROOT = Path(__file__).resolve().parent.parent
NIN, OTHER = "109980172000420015", "109850172000420015"
NUMBER = "A01234567"
PERSON = {"nin": NIN, "last_name_ar": "بن علي", "first_name_ar": "ياسين", "birth_date": "1998-03-04", "sex": "M"}


def front(**change):
    return {**PERSON, "last_name_fr": "BENALI", "first_name_fr": "YACINE", "card_number": NUMBER, "issue_date": "2020-05-10",
            "expiry_date": "2030-05-09", "issuing_authority": "بلدية الجلفة", "categories": "B", "document": "licence", "flat": b"licence"} | change


def back(**change):
    return {"card_number": NUMBER, "birth_date": "1998-03-04", "expiry_date": "2030-05-09", "sex": "M", "last_name_fr": "BENALI",
            "first_name_fr": "YACINE", "verified": ["birth_date", "expiry_date", "card_number"], "document": "licence", "flat": b"licence back"} | change


ID_FRONT = {**PERSON, "card_number": "200123456", "issue_date": "2019-01-02", "expiry_date": "2029-01-01", "blood_type": "O+", "flat": b"front"}
ID_BACK = {"card_number": "200123456", "birth_date": "1998-03-04", "expiry_date": "2029-01-01", "sex": "M", "last_name_fr": "BEN ALI",
           "first_name_fr": "YACINE", "verified": ["birth_date", "expiry_date", "card_number"], "flat": b"back"}


def to_check(checks):  # the birth act number is always worth a look, see reader.nin_hints
    return set(checks) - {"birth_act"}


class Cards:
    """Gives what is on the table, whatever the photo."""
    def __init__(self):
        self.fields, self.checks = {}, {}

    def front(self, img):
        return dict(self.fields), dict(self.checks)

    back = front

    def receipt(self, img):
        raise ValueError("Not a receipt")


@pytest.fixture
def app(tmp_path, monkeypatch):
    a = App(tmp_path)
    a.vault.setup("long-password")
    a.reader = Cards()
    monkeypatch.setattr("app.reader.decode", lambda data: np.zeros((9, 9, 3), np.uint8))

    def shoot(side, fields, checks=None, job=None):
        a.reader.fields, a.reader.checks = fields, checks or {}
        return a.scan(b"", side, job)
    a.shoot = shoot
    return a


# ---- the code lines ----
def test_code_lines_tell_the_licence_from_the_id_card():
    m = mrz.parse(fake_mrz("DL", "A00000201"))
    assert m["document"] == "licence" and m["card_number"] == "A00000201" and len(m["verified"]) == 3
    assert "document" not in mrz.parse(fake_mrz())
    # As really read on the specimen: Z as 2, and a digit too many in the number.
    assert mrz.parse(["DLD2AA000002015<<<<", "7302127M2803308D2A<<<<6", "SPECIMEN<<SPECIMEN<<<"])["card_number"] == "A00000201"
    m = mrz.parse(["DLDZAA0000020115<<<", "7302127M2803308DZA<<<<6", "SPECIMEN<<SPECIMEN<<<"])
    assert m["document"] == "licence" and "card_number" not in m


@pytest.mark.parametrize("line", ["DLOZAAOOO002O15<<<<", "D1DZAA000002015<<<<", "DIDZAA000002015<<<"])
def test_licence_number_survives_ocr(line):
    m = mrz.parse([line, "7302127M2803308DZA<<<<6", "SPECIMEN<<SPECIMEN<<<"])
    assert (m["document"], m["card_number"]) == ("licence", "A00000201")


def test_an_unreadable_first_line_still_tells_which_card_it_is():
    one, two, three = fake_mrz("DL", NUMBER)
    assert mrz.parse(["DL7#", two, three])["document"] == "licence"
    assert "document" not in mrz.parse(["ID7#", two, three]) and "document" not in mrz.parse([two, three])


# ---- the front ----
@pytest.mark.parametrize("name, raw, want", [
    ("card_number", "A0OOO02O1", "A00000201"), ("card_number", "a 00000201", "A00000201"), ("categories", "B", "B"), ("categories", "A1,B C1E", "A1 B C1E"),
    ("categories", "BC1", "B C1"), ("categories", "B2", "B2"), ("issuing_authority", "بلدية الدار البيضاء - الجزائر", "الدار البيضاء   الجزائر"),
    ("last_name_fr", "BEN-ALI", "BEN-ALI")])
def test_text_on_the_front_is_tidied(name, raw, want):
    assert reader.licence_text(name, raw) == want


def test_template_is_whole():
    r = reader.Reader(ROOT / "templates" / "dz_id_front.json")
    assert Path(r.licence.reference).exists() and set(licence.FIELDS) < set(r.licence.fields)
    spec = r.licence.fields["categories"]
    ok = lambda raw: reader.parse_field(reader.licence_text("categories", raw), 1, spec.type, spec.pattern).valid
    assert ok("A1 A B BE C1 C1E") and ok("BC") and not ok("B2") and not ok("8")


# ---- a customer ----
def test_licence_number_and_dates_never_become_those_of_the_id_card(app):
    for side, fields in (("front", front()), ("back", back())):
        d = app.shoot(side, fields)
        f = d["fields"]
        assert not any(f.get(k) for k in ("card_number", "expiry_date", "issue_date", "issuing_authority"))
        assert (f["licence_number"], f["licence_expiry_date"], f["last_name_fr"]) == (NUMBER, "2030-05-09", "BENALI")
    assert d["sides"] == ["licence", "licence_back"] and len(app.drafts) == 1 and not to_check(d["checks"])
    p = app.save_draft(d["id"], d["fields"])
    assert (p["licence_issue_date"], p["licence_authority"], p["licence_categories"]) == ("2020-05-10", "بلدية الجلفة", "B")
    profile = reader.fill_profile(p)
    assert profile["licence_number"] == NUMBER and not profile.get("card_number")
    assert app.vault.search("a0123")[0]["id"] == p["id"]


def test_the_back_alone_is_not_an_id_card(app):
    d = app.shoot("back", back())
    assert d["sides"] == ["licence_back"] and "expiry_date" not in d["fields"] and d["checks"]["nin"] == server.NO_FRONT
    d = app.shoot("front", front(), job=d["id"])
    assert d["fields"]["nin"] == NIN and not to_check(d["checks"]) and len(app.drafts) == 1


def test_the_code_lines_correct_the_front(app):
    d = app.shoot("front", front(card_number="A01234561", sex=""), {"card_number": "Not sure about this one", "sex": "Couldn't read this clearly", "last_name_fr": "Not sure about this one"})
    assert to_check(d["checks"]) == {"licence_number", "sex", "last_name_fr"}
    d = app.shoot("back", back(), job=d["id"])
    assert (d["fields"]["licence_number"], d["fields"]["sex"]) == (NUMBER, "M") and not to_check(d["checks"])
    d = app.shoot("back", back(expiry_date="2031-05-09"), job=d["id"])
    assert "back says 2031-05-09" in d["checks"]["licence_expiry_date"]


def test_a_long_or_hyphened_name_is_kept_as_printed():
    bare = lambda f: {k: v for k, v in f.items() if k not in ("flat", "document")}
    a = {"licence": (bare(front(last_name_fr="BEN-ALI")), {}), "licence_back": (bare(back(last_name_fr="BEN ALI")), {})}
    assert licence.together(a)[0]["last_name_fr"] == "BEN-ALI" and not to_check(licence.together(a)[1])
    a["licence_back"] = bare(back(last_name_fr="KHELIFI")), {}
    assert "back says KHELIFI" in licence.together(a)[1]["last_name_fr"]


@pytest.mark.parametrize("order", [("id", "id back", "licence"), ("licence", "id", "id back"), ("id", "licence", "id back")])
@pytest.mark.parametrize("same_job", [True, False])
def test_both_cards_make_one_customer_in_any_order(app, order, same_job):
    shots, job = {"id": ("front", ID_FRONT), "id back": ("back", ID_BACK), "licence": ("front", front())}, None
    for what in order:
        d = app.shoot(*shots[what], job=job if same_job or what == "id back" else None)
        job = d["id"]
    f = d["fields"]
    assert len(app.drafts) == 1 and set(d["sides"]) == {"front", "back", "licence"}
    assert (f["card_number"], f["expiry_date"], f["licence_number"], f["licence_expiry_date"]) == ("200123456", "2029-01-01", NUMBER, "2030-05-09")
    assert f["last_name_fr"] == "BEN ALI" and f["blood_type"] == "O+"  # the ID card's spelling wins
    assert to_check(d["checks"]) == {"last_name_fr"} and d["checks"]["last_name_fr"] == "The licence says BENALI"


def test_what_differs_from_the_id_card_is_pointed_out(app):
    app.shoot("front", ID_FRONT)
    d = app.shoot("front", front(sex="F", last_name_ar="بن عليي"))
    assert d["fields"]["sex"] == "M" and d["checks"]["sex"] == "The licence says F" and "بن عليي" in d["checks"]["last_name_ar"]
    d = app.shoot("front", front())  # taken again, read right this time
    assert not {"sex", "last_name_ar"} & set(d["checks"])


def test_a_guessed_name_gives_way_to_the_licence(app):
    d = app.shoot("front", ID_FRONT)
    assert "last_name_fr" in d["guess"]
    d = app.shoot("front", front(last_name_fr="BENALLI"))
    assert d["fields"]["last_name_fr"] == "BENALLI" and "last_name_fr" not in d["checks"]


def test_a_licence_joins_the_saved_customer_and_replaces_nothing(app):
    pid = app.vault.save({**PERSON, "last_name_fr": "BEN ALI", "first_name_fr": "YACINE", "card_number": "200123456", "expiry_date": "2029-01-01",
                          "phone": "0555000000", "licence_number": "A00000009", "licence_issue_date": "2010-01-01", "licence_categories": "B"})["id"]
    d = app.shoot("front", front(issue_date="", categories="B C"), {"issue_date": "Couldn't read this clearly"})
    f = d["fields"]
    assert d["known"] == pid and (f["card_number"], f["expiry_date"], f["phone"]) == ("200123456", "2029-01-01", "0555000000")
    # A renewed licence: nothing of the old one may stay beside the new number.
    assert (f["licence_number"], f["licence_categories"], f.get("licence_issue_date")) == (NUMBER, "B C", None) and "licence_issue_date" in d["checks"]
    p = app.save_draft(d["id"], f)
    assert p["id"] == pid and len(app.vault.people) == 1 and p["last_name_fr"] == "BEN ALI"


def test_scanning_the_id_card_again_keeps_the_saved_licence(app):
    pid = app.vault.save({**PERSON, "licence_number": NUMBER, "licence_categories": "B"})["id"]
    d = app.shoot("front", ID_FRONT)
    assert app.save_draft(d["id"], d["fields"])["licence_number"] == NUMBER and list(app.vault.people) == [pid]


def test_the_back_alone_finds_the_customer_by_its_number(app):
    pid = app.vault.save({**PERSON, "licence_number": NUMBER, "licence_issue_date": "2020-05-10"})["id"]
    d = app.shoot("back", back())
    assert d["known"] == pid and d["fields"]["nin"] == NIN and d["fields"]["licence_issue_date"] == "2020-05-10" and "nin" not in d["checks"]


def test_someone_elses_licence_stays_apart(app):
    a = app.shoot("front", ID_FRONT)
    b = app.shoot("front", front(nin=OTHER, birth_date="1985-01-02"), job=a["id"])
    c = app.shoot("back", ID_BACK, job=b["id"])  # the ID card's back, sent as if it followed that licence
    assert len({a["id"], b["id"], c["id"]}) == 3
    assert "licence_number" not in a["fields"] and "card_number" not in b["fields"] and "licence_number" not in c["fields"]


def test_a_corrected_nin_never_empties_the_customer_it_belongs_to(app):
    pid = app.vault.save({**PERSON, "card_number": "200123456", "phone": "0555000000"})["id"]
    d = app.shoot("front", front(nin=OTHER, birth_date="1998-03-05"))  # misread
    assert d["known"] is None
    p = app.save_draft(d["id"], {**d["fields"], "nin": NIN, "birth_date": "1998-03-04", "card_number": "", "phone": ""})
    assert (p["id"], p["card_number"], p["phone"], p["licence_number"]) == (pid, "200123456", "0555000000", NUMBER)


def test_the_phone_app_still_knows_its_scan_after_it_joined_another(app):
    d = app.shoot("front", ID_FRONT, job="0" * 16)
    assert app.shoot("front", front(), job="1" * 16)["id"] == d["id"]
    assert app.news(["1" * 16])["1" * 16]["sides"] == ["front", "licence"]
    app.shoot("back", back(), job="1" * 16)
    d = app.drafts[d["id"]]
    assert d["sides"] == ["front", "licence", "licence_back"]
    app.save_draft(d["id"], d["fields"])
    assert app.news(["1" * 16]) == {"1" * 16: {"state": "saved"}}


def test_drafts_can_be_sent_and_photos_kept(app):
    d = app.shoot("front", front())
    json.dumps(d, ensure_ascii=False)
    p = app.save_draft(d["id"], d["fields"])
    assert app.keep_photos(p["id"]) == 1 and app.vault.files(p["id"])[0]["name"].startswith("Driving licence front")


def test_bad_licence_date_refused():
    with pytest.raises(ValueError):
        server.only_fields({"licence_expiry_date": "2030-02-31"})
