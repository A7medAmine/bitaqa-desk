import json
from pathlib import Path

import pytest

from app import mrz, netguard, reader
from app.selftest import fake_mrz
from app.server import App, only_fields

NIN = "109980172000420015"


def test_mrz_good():
    m = mrz.parse(["JUNK", *fake_mrz()])
    assert (m["last_name_fr"], m["first_name_fr"], m["birth_date"]) == ("BENALI", "YACINE", "1998-03-04")
    assert set(m["verified"]) == {"birth_date", "expiry_date", "card_number"}


def test_mrz_two_word_names_and_junk():
    one, two, _ = fake_mrz()
    m = mrz.parse([one, two, "BEN<ALI<<MOHAMED<AMINE<<<<<KC"])
    assert (m["last_name_fr"], m["first_name_fr"]) == ("BEN ALI", "MOHAMED AMINE")


def test_mrz_wrong_digit_is_not_trusted():
    one, two, three = fake_mrz()
    m = mrz.parse([one, "980305" + two[6:], three])
    assert "birth_date" not in m


@pytest.mark.parametrize("code, read, want", [("71<<<<", "71<<<<", "1971"), ("71<<<<", "71<KLC", "1971"), ("7105<<", "7105<<", "1971-05"),
                                              ("710000", "710000", "1971"), ("710101", "710101", "1971-01-01")])
def test_presumed_birth_date_in_the_code_lines(code, read, want):
    one, two, three = fake_mrz()
    m = mrz.parse([one, read + str(mrz.check_digit(code)) + two[7:], three])
    assert m["birth_date"] == want and "birth_date" in m["verified"] and m.get("birth_presumed", False) is (len(want) < 10)
    assert m["last_name_fr"] == "BENALI"


def test_presumed_date_is_kept_whichever_side_comes_first():
    front, back = {"birth_date": "1971", "birth_presumed": True}, {"birth_date": "1971-01-01", "verified": ["birth_date"]}
    note = {"birth_date": reader.PRESUMED}
    for order in ("front", "back"), ("back", "front"):
        d, c = {}, {}
        for side in order:
            reader.merge(d, c, side, dict(front if side == "front" else back), dict(note) if side == "front" else {})
        assert (d["birth_date"], d["birth_presumed"], c["birth_date"]) == ("1971", True, reader.PRESUMED)
    d, c = {}, {}
    reader.merge(d, c, "front", dict(front), dict(note))
    reader.merge(d, c, "back", {"birth_date": "1984-05-06", "verified": ["birth_date"]}, {})
    assert "back says 1984-05-06" in c["birth_date"]


def test_a_year_alone_is_saved_as_presumed():
    assert only_fields({"birth_date": "1971"}) == {"birth_date": "1971", "birth_presumed": True}
    assert only_fields({"birth_date": "1971-01-01", "birth_presumed": False})["birth_presumed"] is False


def test_no_mrz():
    assert mrz.parse(["BENALI", "1998"]) is None


def test_nin_gives_act_number_and_catches_wrong_year():
    checks = {}
    assert reader.nin_hints({"nin": NIN, "birth_date": "1998-03-04"}, checks)["birth_act"] == "00042"
    checks = {}
    assert reader.nin_hints({"nin": NIN, "birth_date": "1989-03-04"}, checks) == {} and "nin" in checks


def test_sides_that_disagree_are_flagged():
    d, c = {}, {}
    reader.merge(d, c, "front", {"birth_date": "1998-03-04"}, {})
    reader.merge(d, c, "back", {"birth_date": "1998-04-03", "verified": ["birth_date"]}, {})
    assert "birth_date" in c


def test_commune_code_matches_cnas_numbers():
    i = next(i for i, c in enumerate(reader.communes()) if c["fr"] == "Ain Oussera")
    assert reader.fill_profile({"res_wilaya": 17, "res_commune": i})["res_commune"]["code"] == "1731"


def test_vault(tmp_path: Path):
    a = App(tmp_path)
    a.vault.setup("long-password")
    pid = a.vault.save({"nin": NIN, "last_name_fr": "BENALI"})["id"]
    a.visit(pid, "Attestation", 200)
    a.vault.db.close()
    raw = b"".join(f.read_bytes() for f in tmp_path.iterdir())
    assert b"BENALI" not in raw and NIN.encode() not in raw
    b = App(tmp_path)
    assert not b.vault.unlock("wrong-password") and not b.vault.people
    assert b.vault.unlock("long-password")
    assert b.vault.by_nin(NIN)["visits"][0]["price"] == 200


def test_bad_date_refused():
    with pytest.raises(ValueError):
        only_fields({"birth_date": "1998-02-31"})


def test_internet_is_blocked():
    import subprocess, sys
    code = ("from app import netguard; netguard.enable(); import socket\n"
            "s=socket.socket(); s.settimeout(1)\n"
            "try: s.connect(('8.8.8.8',53)); print('LEAK')\n"
            "except PermissionError: print('blocked')")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=Path(__file__).parent.parent)
    assert out.stdout.strip() == "blocked"
    assert netguard.is_local("192.168.1.5") and not netguard.is_local("example.com")


def test_the_server_starts_without_loading_card_reading(tmp_path):
    import subprocess, sys
    code = ("import sys, pathlib; from app.server import App; App(pathlib.Path(sys.argv[1]))\n"
            "print([m for m in ('cv2', 'numpy', 'onnxruntime', 'rapidocr') if m in sys.modules])")
    out = subprocess.run([sys.executable, "-c", code, str(tmp_path)], capture_output=True, text=True,
                         cwd=Path(__file__).parent.parent)
    assert out.stdout.strip() == "[]", out.stderr


@pytest.mark.parametrize("turn", [None, 0, 1, 2])  # cv2.ROTATE_90_CLOCKWISE, ROTATE_180, ROTATE_90_COUNTERCLOCKWISE
def test_boxes_turn_with_the_photo(turn):
    import cv2
    import numpy as np
    upright = np.zeros((300, 500, 3), np.uint8)
    corners = np.float32([[[40, 60], [200, 60], [200, 90], [40, 90]]])
    upright[60:90, 40:200] = 255
    # Photograph it turned the other way, then turn photo and box back.
    back = {None: None, 0: 2, 1: 1, 2: 0}[turn]
    img, boxes = reader.turned(upright, corners, back)
    img, boxes = reader.turned(img, boxes, turn)
    assert np.allclose(boxes, corners) and (img == upright).all()
    if turn is not None:
        shot, there = reader.turned(upright, corners, back)
        x, y = there[0].min(axis=0).astype(int), there[0].max(axis=0).astype(int)
        assert shot[x[1]:y[1], x[0]:y[0]].all() and shot.sum() == upright.sum()


def test_only_the_code_lines_are_read_in_a_quick_look():
    import numpy as np
    line = lambda x, y, w: [[x, y], [x + w, y], [x + w, y + 30], [x, y + 30]]
    boxes = np.float32([line(50, 20, 700), line(50, 100, 200), line(50, 300, 900), line(50, 350, 900),
                        line(50, 400, 300), line(400, 402, 560)])  # the name line came in two pieces
    assert reader.code_lines(boxes)[:, 0, 1].tolist() == [300, 350, 400, 402]
