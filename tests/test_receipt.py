import numpy as np
import pytest

from app import receipt, server
from app.receipt import Piece, labels
from app.server import App
from idocr.places import communes


def piece(ar, fr, x0, y0, x1, y1, score=.97):
    return Piece(ar, score, fr, score, np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]]))


def paper(**change):
    """What the two models read on a made-up receipt."""
    rows = {"title": ("وصل ايداع طلب وثيقة بيومترية", "", 600, 180, 1100, 230), "wilaya": ("الولاية الجلفة", "", 1400, 90, 1640, 125),
            "file": ("رقم الملف", "0004821 :", 1300, 330, 1640, 365), "deposit": ("تاريخ ايداع الطلب", "2025/11/06 :", 700, 340, 980, 370),
            "last": ("اللقب بن علي", "", 1400, 570, 1640, 605), "first": ("الاسم ياسين", "", 1400, 640, 1640, 675),
            "line": ("الجنس ذكر تاريخ الميلاد مكان الميلاد حاسي بحبح", "1998/03/04", 500, 710, 1640, 745),
            "address": ("العنوان حي النخيل", "", 1200, 790, 1640, 825), "home": ("بلدية الاقامة عين وسارة", "", 1200, 860, 1640, 895),
            "nom": ("Nom : BENALI", "Nom：BENALI", 80, 640, 400, 675), "prenom": ("Prénom : Yacine", "Prénom : Yacine", 80, 710, 400, 745),
            "blood": ("فصيلة الدم", "O+", 200, 790, 480, 825)}
    rows |= change
    return [piece(*r) for r in rows.values() if r]


def test_every_value_is_found_by_its_label():
    f, check, where = receipt.parse(paper(), 1700, 1200)
    assert (f["last_name_ar"], f["first_name_ar"], f["last_name_fr"], f["first_name_fr"]) == ("بن علي", "ياسين", "BENALI", "YACINE")
    assert (f["birth_date"], f["birth_presumed"], f["sex"], f["blood_type"], f["address"]) == ("1998-03-04", False, "M", "O+", "حي النخيل")
    assert communes()[f["birth_commune"]]["fr"] == "Hassi Bahbah" and communes()[f["res_commune"]]["fr"] == "Ain Oussera"
    assert f["res_wilaya"] == 17 and not check and all(0 <= n <= 1 for box in where.values() for n in box)


def test_values_printed_apart_from_their_label_are_on_the_same_line():
    f, _, _ = receipt.parse(paper(last=None, a=("اللقب", ":", 1560, 570, 1640, 605), b=("بن علي", "", 1400, 574, 1500, 609),
                                  nom=None, c=("Nom :", "Nom :", 80, 640, 160, 675), d=("BENALI", "BENALI", 190, 642, 330, 677)), 1700, 1200)
    assert (f["last_name_ar"], f["last_name_fr"]) == ("بن علي", "BENALI")


@pytest.mark.parametrize("read, want", [("0-", "O-"), ("8+", "B+"), ("A8 -", "AB-"), ("AB+", "AB+"), ("2018-", None)])
def test_blood_type_is_one_of_the_eight(read, want):
    assert receipt.parse(paper(blood=("فصيلة الدم", read, 200, 790, 480, 825)), 1700, 1200)[0].get("blood_type") == want


def test_deposit_date_is_never_the_birth_date():
    f, check, _ = receipt.parse(paper(line=("الجنس ذكر تاريخ الميلاد", "", 900, 710, 1640, 745)), 1700, 1200)
    assert "birth_date" not in f and "birth_date" in check
    both = ("تاريخ الميلاد تاريخ ايداع الطلب", "2025/11/06 1998/03/04", 500, 710, 1640, 745)
    assert receipt.parse(paper(line=both, deposit=None), 1700, 1200)[0]["birth_date"] == "1998-03-04"


def test_presumed_date_and_doubtful_values_are_flagged():
    f, _, _ = receipt.parse(paper(line=("الجنس ذكر تاريخ الميلاد", "1971/XX/XX", 900, 710, 1640, 745)), 1700, 1200)
    assert (f["birth_date"], f["birth_presumed"]) == ("1971", True)
    _, check, _ = receipt.parse(paper(nom=("Nom : KHELIFI", "Nom : KHELIFI", 80, 640, 400, 675)), 1700, 1200)
    assert "don't look alike" in check["last_name_ar"] and "don't look alike" in check["last_name_fr"]
    _, check, _ = receipt.parse(paper(address=("العنوان حي رقم", "125", 1200, 790, 1640, 825)), 1700, 1200)
    assert "numbers" in check["address"]


def test_other_papers_are_refused():
    assert receipt.parse([piece("فاتورة", "Facture 2025", 0, 0, 200, 30), piece("الاسم ياسين", "", 0, 50, 200, 80)], 500, 500) is None
    assert receipt.parse([], 500, 500) is None


def test_labels_survive_ocr_and_a_cut_edge():
    assert [f for f, *_ in labels("تاريخالميلاد")] == ["birth_date"]
    assert [f for f, *_ in labels("الاقامة  طولقة")] == ["home"]
    assert labels("حي النخيل") == []


class Paper:
    def __init__(self, **change):
        self.change = change

    def receipt(self, img):
        f, c, w = receipt.parse(paper(**self.change), 1700, 1200)
        return {**f, "flat": b"photo", "marks": {"ratio": 1.4, "boxes": w}}, c

    def front(self, img):
        raise ValueError("Can't find the card")


@pytest.fixture
def app(tmp_path, monkeypatch):
    a = App(tmp_path)
    a.vault.setup("long-password")
    a.reader = Paper()
    monkeypatch.setattr("app.reader.decode", lambda data: np.zeros((9, 9, 3), np.uint8))
    return a


def test_receipt_makes_a_customer_and_the_card_joins_it_later(app):
    d = app.scan(b"", "receipt", None)
    assert d["sides"] == ["receipt"] and d["checks"] == {"nin": server.NO_NIN} and not d["known"]
    pid = app.save_draft(d["id"], d["fields"])["id"]

    class Card:
        def front(self, img):
            return {"nin": "109980172000420015", "last_name_ar": "بن علي", "first_name_ar": "ياسين", "birth_date": "1998-03-04", "flat": b"x"}, {}
    app.reader = Card()
    d = app.scan(b"", "front", None)
    assert d["known"] == pid and d["fields"]["address"] == "حي النخيل"
    assert app.save_draft(d["id"], d["fields"])["id"] == pid and len(app.vault.people) == 1


def test_receipt_never_replaces_what_is_saved(app):
    pid = app.vault.save({"nin": "109980172000420015", "last_name_fr": "BENALI", "first_name_fr": "YACINE", "birth_date": "1998-03-04",
                          "address": "حي آخر", "email_password": "keep-me"})["id"]
    d = app.scan(b"", "receipt", None)
    assert d["known"] == pid and d["fields"]["address"] == "حي آخر" and "حي النخيل" in d["checks"]["address"]
    assert d["fields"]["sex"] == "M" and "nin" not in d["checks"]
    assert app.save_draft(d["id"], d["fields"])["email_password"] == "keep-me"


def test_same_name_but_another_nin_is_another_person(app):
    app.vault.save({"nin": "1" * 18, "last_name_ar": "بن علي", "first_name_ar": "ياسين", "birth_date": "1998-03-04"})

    class Card:
        def front(self, img):
            return {"nin": "2" * 18, "last_name_ar": "بن علي", "first_name_ar": "ياسين", "birth_date": "1998-03-04", "flat": b"x"}, {}
    app.reader = Card()
    assert app.scan(b"", "front", None)["known"] is None


def test_receipt_in_the_place_of_the_card_is_recognised(app):
    assert app.scan(b"", "front", None)["sides"] == ["receipt"]
