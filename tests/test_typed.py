import json
from pathlib import Path

import pytest

from app import reader, typed


@pytest.mark.parametrize("key, raw, want", [
    ("phone", "+213 555 12 34 56", ("phone", "0555123456")), ("phone", "0555-12-34-56", ("phone", "0555123456")),
    ("phone", "555123456", ("phone", "0555123456")), ("phone", "12", None),
    ("email", "a.b@mail.dz", ("email", "a.b@mail.dz")), ("email", "a.b@", None),
    ("father_first_fr", "Ahmed", ("father_first_fr", "AHMED")),
    ("father_first_fr", "أحمد", ("father_first_ar", "أحمد")), ("birth_act", "x1", None),
])
def test_clean(key, raw, want):
    assert typed.clean(key, raw) == want


def test_empty_is_filled_different_is_asked_same_is_ignored():
    p = {"phone": "0555123456"}
    save, ask = typed.apply(p, {"phone": "0555 12 34 56", "email": "a@b.dz"})
    assert save == {"email": "a@b.dz"} and not ask
    save, ask = typed.apply(p, {"phone": "0666123456"})
    assert not save and ask == {"phone": {"new": "0666123456", "old": "0555123456"}}
    assert typed.apply(p, {"phone": "0666123456"}, force=True)[0] == {"phone": "0666123456"}


def test_card_information_is_never_accepted():
    assert typed.apply({}, {"nin": "1", "last_name_fr": "X", "notes": "x", "id": "x"}, force=True) == ({}, {})


@pytest.mark.parametrize("text, code", [("17 - DJELFA", 17), ("الجلفة", 17), ("M'SILA", 28), ("16 Alger", 16), ("Choisir", None)])
def test_wilaya(text, code):
    assert typed.wilaya(text) == code


def test_home_address_is_one_decision():
    save, _ = typed.apply({}, {"res_wilaya": "17 Djelfa", "res_commune": "Aïn Oussera"})
    assert save["res_wilaya"] == 17 and reader.communes()[save["res_commune"]]["fr"] == "Ain Oussera"
    save, ask = typed.apply({"res_wilaya": 16}, {"res_wilaya": "Djelfa", "res_commune": "Ain Oussera"})
    assert not save and set(ask) == {"res_wilaya", "res_commune"}
    # What the panel sends back after "Save" gives the same result.
    save, _ = typed.apply({"res_wilaya": 16}, {k: v["new"] for k, v in ask.items()}, force=True)
    assert save["res_wilaya"] == 17 and save["res_commune"] is not None


def test_new_wilaya_drops_a_commune_that_is_not_in_it():
    c = next(i for i, c in enumerate(reader.communes()) if c["wilaya"] == 16)
    assert typed.apply({"res_wilaya": 16, "res_commune": c}, {"res_wilaya": "Djelfa"}, force=True)[0] == {"res_wilaya": 17, "res_commune": None}


@pytest.mark.parametrize("text, code", [("متزوج", "M"), ("أعزب", "C"), ("Divorcé(e)", "D"), ("أرمل", "V"), ("Veuve", "V"), ("[اختيار الحالة العائلية]", None)])
def test_family_status(text, code):
    hit = typed.clean("family_status", text)
    assert (hit and hit[1]) == code


def test_mothers_full_name_is_split_and_asked_when_unclear():
    assert typed.apply({}, {"mother_full_ar": "سعيدي فاطمة"})[0] == {"mother_last_ar": "سعيدي", "mother_first_ar": "فاطمة"}
    save, ask = typed.apply({}, {"mother_full_ar": "بن علي فاطمة"})
    assert not save and ask["mother_last_ar"]["new"] == "بن علي" and ask["mother_first_ar"]["new"] == "فاطمة"


def test_the_page_script_has_the_version_of_the_extension():
    folder = Path(__file__).parent.parent / "extension"  # an open tab compares it to know that it runs an older copy
    version = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))["version"]
    assert f"VERSION = '{version}'" in (folder / "fill.js").read_text(encoding="utf-8")


def test_presumed_birth_date_reaches_the_extension():
    assert reader.fill_profile({"birth_date": "1950-01-01", "birth_presumed": True})["birth_presumed"] is True
    assert "birth_presumed" not in reader.fill_profile({"birth_date": "1990-03-04", "birth_presumed": False})


def test_newest_wilayas_carry_the_old_one_for_older_sites():
    i = next(i for i, c in enumerate(reader.communes()) if c["wilaya"] == 17)
    assert reader.fill_profile({"birth_wilaya": 60, "birth_commune": i})["birth_wilaya"]["old"]["code"] == "17"
    assert "old" not in reader.fill_profile({"birth_wilaya": 17, "birth_commune": i})["birth_wilaya"]


def test_sites_with_48_wilayas_get_the_one_from_before_2019():
    of48 = lambda w, c=None: (reader.fill_profile({"birth_wilaya": w, "birth_commune": c})["birth_wilaya"].get("of48") or {}).get("code")
    assert [of48(w) for w in range(49, 59)] == ["01", "01", "07", "08", "11", "11", "30", "33", "39", "47"]
    assert of48(26) is None and of48(60) is None
    # nearly every commune's post code still begins with the wilaya it was in before
    moved = [(c["wilaya"], c["post_code"][:2]) for c in reader.communes() if c["wilaya"] > 48]
    assert sum(of48(w) == post for w, post in moved) >= len(moved) - 1
