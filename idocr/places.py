"""Algerian place names: snap OCR'd communes and wilayas to the official list.

Birth places and issuing authorities are real places, so a near miss such as
"ين وسارة" can be corrected to the only commune it can be ("عين وسارة"). Data: 69
wilayas and 1541 communes from github.com/kossa/algerian-cities (MIT licence,
see idocr/data/LICENSE).

The commune list still uses the 58-wilaya split: communes of the 11 newest
wilayas (59-69) point to the wilaya they belonged to before. The wilaya name
printed on the card is matched against all 69.
"""

import json
import re
import unicodedata
from difflib import SequenceMatcher
from functools import cache
from pathlib import Path

from pydantic import BaseModel

DATA = Path(__file__).parent / "data"
# Below this similarity the text is left as read: it is probably not an
# Algerian place (e.g. born abroad) or too garbled to guess. A commune alone
# needs a closer match, because one letter off can be a different real place
# ("باريس" Paris vs "اريس" Arris); a printed wilaya that also matches confirms it.
MIN_SCORE = 0.8
MIN_SCORE_ALONE = 0.9
# Two different names closer to each other than this: can't choose.
MARGIN = 0.03
# Head start for the communes of the printed wilaya. Not a rule: cards older than 2019 print the old wilaya.
IN_WILAYA = 0.05
# Letters used interchangeably in print, by OCR and in the official list: hamza forms of alef, ى/ي, ة/ه,
# the two ways to write "g", and the Persian and Urdu twins of ي ك ه.
FOLD = str.maketrans("أإآٱىةڨڤیکھہە", "اااايهققيكههه")
# Stretches, short vowels and invisible direction marks: the official list has some ("الولجـة", "عيْن التُرْكْ").
NOISE = re.compile("[\u0640\u064b-\u0652\u200e\u200f]")
# The dots are what OCR loses first ("عبن بسام" for "عين بسام"). Here letters with the same shape are one letter;
# ن and ي have the shape of ب too, except at the end of a word.
SHAPES = str.maketrans("تثجخذزشضظغقئؤ", "ببححدرسصطعفيو")
TOOTH = re.compile(r"[ني](?=\w)")


class Place(BaseModel):
    text: str               # official Arabic spelling, laid out like the input
    commune_ar: str
    commune_fr: str | None  # None when the commune name exists in several wilayas
    post_code: str | None
    wilaya_code: int | None
    wilaya_ar: str | None
    wilaya_fr: str | None
    score: float            # similarity of the OCR text to the official name(s), 0..1


def tidy(text: str) -> str:
    # NFKC: some official names are written with display forms (ﺳﻮق) in place of letters (سوق).
    return re.sub(r"\s+", " ", NOISE.sub("", unicodedata.normalize("NFKC", text))).strip()


def fold(text: str) -> str:
    return tidy(text).translate(FOLD)


def undotted(folded: str) -> str:
    return TOOTH.sub("ب", folded.translate(SHAPES))


def _keys(name: str) -> dict:
    key = fold(name)
    return {"key": key, "shape": undotted(key)}


@cache
def communes() -> list[dict]:
    rows = json.loads((DATA / "Commune_Of_Algeria.json").read_text(encoding="utf-8"))
    return [{"ar": tidy(r["ar_name"]), "fr": r["name"], "post_code": str(r["post_code"]).zfill(5),
             "wilaya": int(r["wilaya_id"]), **_keys(r["ar_name"])} for r in rows]


@cache
def wilayas() -> dict[int, dict]:
    rows = json.loads((DATA / "Wilaya_Of_Algeria.json").read_text(encoding="utf-8"))
    return {int(r["code"]): {"ar": tidy(r["ar_name"]), "fr": r["name"], "code": int(r["code"]),
                             **_keys(r["ar_name"])} for r in rows}


def closest(text: str, rows: list[dict], wilaya: int | None = None) -> tuple[float, list[dict]]:
    """The rows whose name is most similar to text (several when they share it), and that similarity.

    Similarity is the average with and without dots, so a wrong dot costs half a wrong letter.
    No rows when nothing is near, or when different names are about as close.
    """
    if wilaya is None and (same := [r for r in rows if r["key"] == text]):
        return 1.0, same
    as_read, shape = SequenceMatcher(None, "", text), SequenceMatcher(None, "", undotted(text))
    ranked = []
    for r in rows:
        longest_match = 2 * min(len(r["key"]), len(text)) / (len(r["key"]) + len(text))
        if longest_match < MIN_SCORE - MARGIN - IN_WILAYA:
            continue
        as_read.set_seq1(r["key"])
        shape.set_seq1(r["shape"])
        score = (as_read.ratio() + shape.ratio()) / 2
        ranked.append((score + IN_WILAYA * (wilaya is not None and r["wilaya"] == wilaya), score, r))
    if not ranked:
        return 0.0, []
    top, score, first = max(ranked, key=lambda x: x[0])
    margin = 0 if score == 1 else MARGIN
    if any(rank >= top - margin and r["key"] != first["key"] for rank, _, r in ranked):
        return 0.0, []
    return score, [r for rank, _, r in ranked if rank == top]


@cache
def closest_commune(text: str, wilaya: int | None = None) -> tuple[float, list[dict]]:
    return closest(text, communes(), wilaya)


@cache
def closest_wilaya(text: str) -> tuple[float, list[dict]]:
    return closest(text, list(wilayas().values()))


def match_place(text: str) -> Place | None:
    """Match "commune" or "commune wilaya" text to the official names.

    Every split of the words into a commune part and an optional wilaya part
    is tried, and the reading where both parts match best wins. Returns None
    when nothing is close enough.
    """
    words = fold(text).split()
    best, best_score = None, 0.0
    # Commune only first, so it wins ties against a commune + wilaya reading.
    for i in range(len(words), 0, -1):
        if best_score == 1:
            break
        commune_text, wilaya_text = " ".join(words[:i]), " ".join(words[i:])
        wilaya, w_score = None, 1.0
        if wilaya_text:
            w_score, w_rows = closest_wilaya(wilaya_text)
            if w_score < MIN_SCORE:
                continue
            wilaya = w_rows[0]
        # Same name in several wilayas (e.g. عين البيضاء): the printed wilaya decides.
        score, candidates = closest_commune(commune_text, wilaya and wilaya["code"])
        if not candidates:
            continue
        # The list doesn't know which communes the wilayas 59-69 have.
        confirmed = wilaya and (wilaya["code"] > 58 or candidates[0]["wilaya"] == wilaya["code"])
        if score < (MIN_SCORE if confirmed else MIN_SCORE_ALONE):
            continue
        score = min(score, w_score)
        if score <= best_score:
            continue
        commune = candidates[0] if len(candidates) == 1 else None
        if wilaya is None and commune:
            wilaya = wilayas()[commune["wilaya"]]
        best, best_score = (candidates[0]["ar"], commune, wilaya, wilaya_text), score

    if best is None:
        return None
    commune_ar, commune, wilaya, wilaya_text = best
    return Place(
        text=f"{commune_ar} {wilaya['ar']}" if wilaya_text else commune_ar,
        commune_ar=commune_ar,
        commune_fr=commune and commune["fr"],
        post_code=commune and commune["post_code"],
        wilaya_code=wilaya and wilaya["code"],
        wilaya_ar=wilaya and wilaya["ar"],
        wilaya_fr=wilaya and wilaya["fr"],
        score=round(best_score, 3),
    )
