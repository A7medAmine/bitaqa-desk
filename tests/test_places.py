"""Run with:  python -m pytest tests"""

from idocr.parse import parse_field
from idocr.places import communes, match_place


def test_commune_and_wilaya_with_missing_letter():
    place = match_place("ين وسارة الجلفة")  # OCR dropped the first letter of عين
    assert place.text == "عين وسارة الجلفة"
    assert (place.post_code, place.wilaya_code, place.wilaya_fr) == ("17031", 17, "Djelfa")


def test_commune_only_gets_its_wilaya():
    place = match_place("تيميمون")
    assert (place.text, place.commune_fr, place.wilaya_code) == ("تيميمون", "Timimoun", 49)


def test_multi_word_commune_with_alef_variant():
    place = match_place("اولاد سيدي ميهوب")  # أ printed or read without hamza
    assert (place.text, place.wilaya_code) == ("أولاد سيدي ميهوب", 48)


def test_same_name_in_two_wilayas():
    # عين البيضاء exists in Oum El Bouaghi (4) and Ouargla (30).
    assert match_place("عين البيضاء ورقلة").post_code == "30002"
    alone = match_place("عين البيضاء")
    assert (alone.commune_ar, alone.post_code, alone.wilaya_code) == ("عين البيضاء", None, None)


def test_new_wilaya_name_is_recognised():
    place = match_place("بوسعادة بوسعادة")
    assert (place.wilaya_code, place.wilaya_ar) == (68, "بوسعادة")


def test_unknown_place_is_left_alone():
    assert match_place("باريس") is None  # Paris, one letter from the commune اريس (Arris)
    assert match_place("اريس باتنة").commune_fr == "Arris"  # the printed wilaya confirms it
    field = parse_field("باريس", 0.99, "place", None)
    assert (field.value, field.valid, field.place) == ("باريس", False, None)


def test_parse_field_snaps_place():
    field = parse_field("ين وسارة", 0.95, "place", None)
    assert (field.value, field.valid, field.raw) == ("عين وسارة", True, "ين وسارة")


def test_lost_dots():
    place = match_place("عبن بسام")  # seen on a real card
    assert (place.text, place.commune_fr, place.wilaya_code) == ("عين بسام", "Ain Bessem", 10)
    assert match_place("عبن بسام البوبرة").text == "عين بسام البويرة"
    assert match_place("سيدي عبسى").commune_fr == match_place("سيدي عيسى").commune_fr


def test_every_official_name_is_known_when_read_perfectly():
    # Also the ones the list writes with stretches or vowels, or in two ways (أولاد يعيش, اولاد يعيش).
    lost = [c["ar"] for c in communes() if not (p := match_place(c["ar"])) or p.commune_fr not in (None, c["fr"])]
    assert not lost
    assert match_place("الولجة سطيف").commune_ar == "الولجة"


def test_printed_wilaya_guides_the_choice():
    assert match_place("أولاد يعيش البليدة").wilaya_code == 9
    assert match_place("مجالة برج بوعريريج").text == "مجانة برج بوعريريج"  # not محالمة, which is in Algiers
    assert match_place("تيميمون أدرار").commune_fr == "Timimoun"  # a card from before 2019


def test_too_close_to_call():
    assert match_place("العماربه") is None  # العمارية or العمارنة
