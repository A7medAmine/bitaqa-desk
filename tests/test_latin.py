import numpy as np
import pytest

from app import latin
from app.server import App


@pytest.mark.parametrize("arabic, want", [
    ("بن علي", "BENALI"), ("ياسين", "YACINE"), ("محمد أمين", "MOHAMED AMINE"),
    ("عبد القادر", "ABDELKADER"), ("عبدالرحمان", "ABDERRAHMANE"), ("عبد الله", "ABDELLAH"),
    ("بن عبد الله", "BENABDELLAH"), ("فاطمة الزهراء", "FATIMA ZOHRA"), ("نور الدين", "NOUR EDDINE"),
    ("كحلوش", "KAHLOUCH"), ("عمراني", "AMRANI"), ("مُحَمَّد", "MOHAMED"), ("", ""), ("123", ""),
])
def test_spelling(arabic, want):
    assert latin.to_latin(arabic) == want


def test_saved_customers_teach_their_spelling():
    people = [{"last_name_ar": "مرزوق", "last_name_fr": "MERZOUG", "first_name_ar": "محمد", "first_name_fr": "MOHAMMED"}]
    got = latin.suggest({"last_name_ar": "مرزوق", "first_name_ar": "محمد علي"}, people)
    assert got == {"last_name_fr": "MERZOUG", "first_name_fr": "MOHAMMED ALI"}


def test_a_name_already_written_is_left_alone():
    assert latin.suggest({"last_name_ar": "بن علي", "last_name_fr": "BEN ALI"}) == {}


class Card:
    """Stands in for the OCR: the front has Arabic names, the back has the official Latin ones."""
    template = None

    def front(self, img):
        return {"nin": "109980172000420015", "card_number": "200123456",
                "last_name_ar": "بن علي", "first_name_ar": "محمد"}, {}

    def back(self, img):
        return {"card_number": "200123456", "last_name_fr": "BEN ALI", "first_name_fr": "MHAMED",
                "verified": ["card_number"]}, {}


@pytest.fixture
def app(tmp_path, monkeypatch):
    a = App(tmp_path)
    a.vault.setup("long-password")
    a.reader = Card()
    monkeypatch.setattr("app.reader.decode", lambda data: np.zeros((540, 856, 3), np.uint8))
    return a


def test_front_only_gives_a_flagged_guess_and_the_back_replaces_it(app):
    d = app.scan(b"", "front", None)
    assert d["fields"]["last_name_fr"] == "BENALI" and d["checks"]["last_name_fr"] == latin.ALWAYS
    d = app.scan(b"", "back", d["id"])
    assert (d["fields"]["last_name_fr"], d["fields"]["first_name_fr"]) == ("BEN ALI", "MHAMED")
    assert "last_name_fr" not in d["checks"] and not d["guess"]


def test_returning_customer_keeps_the_saved_spelling(app):
    app.vault.save({"nin": "109980172000420015", "last_name_fr": "BEN ALI", "first_name_fr": "MHAMED"})
    d = app.scan(b"", "front", None)
    assert d["fields"]["last_name_fr"] == "BEN ALI" and "last_name_fr" not in d["checks"]
