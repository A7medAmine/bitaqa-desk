"""Run once by install.bat: gets the OCR models, then reads a FAKE card and licence to prove it works."""

import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import licence, mrz
from .reader import Reader, merge

FAKE = {"card_number": "200123456", "nin": "109980172000420015", "birth_date": "1998.03.04",
        "issue_date": "2020.05.10", "expiry_date": "2030.05.09", "sex": "ذكر",
        "last_name_ar": "بن علي", "first_name_ar": "ياسين", "birth_place_ar": "الجلفة",
        "issuing_authority": "الجلفة", "blood_type": "O+"}
LICENCE = {**FAKE, "card_number": "A01234567", "last_name_fr": "BENALI", "first_name_fr": "YACINE", "categories": "A B C1",
           "sex": "M", "issuing_authority": "بلدية الجلفة"}


def font(size: int):
    for name in ("arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size, layout_engine=ImageFont.Layout.BASIC)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def fake_front(template, values=FAKE) -> np.ndarray:
    import arabic_reshaper
    from bidi.algorithm import get_display
    card = Image.fromarray(cv2.cvtColor(cv2.imread(template.reference), cv2.COLOR_BGR2RGB))
    d = ImageDraw.Draw(card)
    for name, spec in template.fields.items():
        x, y, w, h = template.pixel_box(name)
        text, left = values[name], name in ("last_name_fr", "first_name_fr", "categories")
        if spec.lang == "arabic":
            text = get_display(arabic_reshaper.reshape(text))
        d.text((x + 6 if left else x + w - 6, y + h // 2), text, font=font(int(h * .62)), fill=(25, 25, 25), anchor="lm" if left else "rm")
    return photo(cv2.cvtColor(np.array(card), cv2.COLOR_RGB2BGR))


def fake_mrz(kind: str = "ID", number: str = "200123456") -> list[str]:
    c = mrz.check_digit
    one = f"{kind}DZA{number}{c(number)}"
    two = "980304" + str(c("980304")) + "M300509" + str(c("300509")) + "DZA"
    return [one.ljust(30, "<"), two.ljust(29, "<") + "0", "BENALI<<YACINE".ljust(30, "<")]


def fake_back(lines=None) -> np.ndarray:
    card = Image.new("RGB", (856, 540), (228, 234, 230))
    d = ImageDraw.Draw(card)
    d.text((40, 60), "DEMO", font=font(40), fill=(120, 140, 130))
    f = next((ImageFont.truetype(n, 42) for n in ("consola.ttf", "DejaVuSansMono.ttf") if has(n)), font(42))
    for i, line in enumerate(lines or fake_mrz()):
        d.text((45, 340 + i * 58), line, font=f, fill=(20, 20, 20))
    return photo(cv2.cvtColor(np.array(card), cv2.COLOR_RGB2BGR))


def has(name: str) -> bool:
    try:
        return bool(ImageFont.truetype(name, 10))
    except OSError:
        return False


def photo(card: np.ndarray) -> np.ndarray:
    """Tilt the card on a dark table, like a real phone photo."""
    h, w = card.shape[:2]
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[190, 210], [1430, 170], [1460, 960], [170, 985]])
    M = cv2.getPerspectiveTransform(src, dst)
    return cv2.warpPerspective(card, M, (1600, 1200), borderValue=(45, 40, 38))


def main() -> int:
    from .server import ROOT
    r = Reader(ROOT / "templates" / "dz_id_front.json")
    draft, checks = {}, {}
    for side, img in (("front", fake_front(r.template)), ("back", fake_back())):
        fields, check = getattr(r, side)(img)
        fields.pop("name_strip", None)
        fields.pop("flat", None)
        merge(draft, checks, side, fields, check)
    want = {"nin": FAKE["nin"], "card_number": FAKE["card_number"], "birth_date": "1998-03-04",
            "last_name_fr": "BENALI", "first_name_fr": "YACINE", "last_name_ar": "بن علي",
            "birth_wilaya": 17}
    sides = {"licence": r.front(fake_front(r.licence, LICENCE)), "licence_back": r.back(fake_back(fake_mrz("DL", LICENCE["card_number"])))}
    permit, _ = licence.together(sides)
    permit["both_sides"] = [fields.get("document") for fields, _ in sides.values()]
    want_permit = {"both_sides": ["licence", "licence"], "nin": FAKE["nin"], "card_number": "A01234567", "birth_date": "1998-03-04",
                   "issue_date": "2020-05-10", "expiry_date": "2030-05-09", "last_name_fr": "BENALI", "first_name_fr": "YACINE",
                   "last_name_ar": "بن علي", "categories": "A B C1", "sex": "M", "birth_wilaya": 17}
    sys.stdout.reconfigure(encoding="utf-8")
    bad = 0
    for title, read, wanted in (("ID card", draft, want), ("Driving licence", permit, want_permit)):
        print(title)
        for k, v in wanted.items():
            ok = read.get(k) == v
            bad += not ok
            print(f"  {'OK ' if ok else 'BAD'} {k}" + ("" if ok else f": wanted {v}, read {read.get(k)}"))
    print("\nReading works." if not bad else f"\n{bad} value(s) were misread on the fake cards.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
