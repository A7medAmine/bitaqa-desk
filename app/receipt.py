"""Read a deposit receipt (وصل إيداع طلب وثيقة بيومترية), given while a biometric document is being made.

It is a sheet of paper, folded and torn, so nothing is at a fixed place: each value is found by the label
printed before it. Arabic values stand to the left of their label, French ones to the right.
The NIN is not on it, and nothing on it has a check digit.
"""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

import numpy as np

from idocr.parse import clean_blood, clean_date, clean_name, clean_sex, is_presumed
from idocr.places import communes, fold, match_place, wilayas

from . import latin

# What is printed -> the field. The ones starting with "-" are only there to know where another value ends.
LABELS = {
    "last_name_ar": ("اللقب",), "first_name_ar": ("الاسم",), "sex": ("الجنس",),
    "birth_date": ("تاريخ الميلاد", "تاريخ الازدياد"), "birth_place": ("مكان الميلاد", "مكان الازدياد"),
    "address": ("العنوان",), "home": ("بلدية الاقامة",), "blood_type": ("فصيلة الدم", "الزمرة الدموية"),
    "-wilaya": ("الولاية",), "-daira": ("الدائرة",), "-commune": ("البلدية",), "-file": ("رقم الملف",),
    "-deposit": ("تاريخ ايداع الطلب",), "-time": ("الساعة",), "-document": ("الوثيقة المطلوبة",),
    "-kind": ("نوع الطلب",), "-stamp": ("مبلغ القسيمة",), "-title": ("وصل ايداع طلب وثيقة بيومترية",),
    "-sign": ("ختم و توقيع العون",), "-first": ("لاول مرة",), "-renew": ("تجديد الوثيقة",)}
PERSON = [f for f in LABELS if f[0] != "-"]
FRENCH = re.compile(r"^\W*(pr[ée]nom|nom)\b\s*[:;.,]*\s*(.*)$", re.I)
DATE = re.compile(r"[0-9XxOoIl×]{2,4}\s?[/.\-]\s?[0-9XxOoIl×]{1,2}\s?[/.\-]\s?[0-9XxOoIl×]{2,4}")
BLOOD = re.compile(r"(?<![A-Za-z])(AB|A|B|O|0)\s?[+-]|^\W*A?8\s?[+-]\W*$")
EDGES = " :;.,،-|_"
SURE = .85


@dataclass
class Piece:
    """One printed piece: as read by the Arabic and by the Latin model, and its 4 corners, top left first."""
    ar: str
    ar_score: float
    fr: str
    fr_score: float
    box: np.ndarray

    def __post_init__(self) -> None:
        self.box = np.asarray(self.box, float)
        self.left, self.right = (self.box[0] + self.box[3]) / 2, (self.box[1] + self.box[2]) / 2
        self.tall = np.linalg.norm(self.box[0] - self.box[3])
        self.marks = labels(self.ar)


def _letters(text: str) -> tuple[str, list[int]]:
    """Only the letters, written one way, and where each one was."""
    kept = [(c, i) for i, ch in enumerate(text) if (c := fold(ch)) and c.isalpha()]
    return "".join(c for c, _ in kept), [i for _, i in kept]


_KEYS = [(field, _letters(name)[0]) for field, names in LABELS.items() for name in names]


def labels(text: str) -> list[tuple[str, int, int]]:
    """The labels in one piece of text, in reading order: (field, start, end). OCR may drop spaces and letters."""
    line, at = _letters(text)
    hits = []
    for field, key in _KEYS:
        for start in range(len(line)):
            if start and at[start] == at[start - 1] + 1:
                continue  # inside a word
            for n in range(len(key) - 2, len(key) + 2):
                part = line[start:start + n]
                if len(part) == n and (r := SequenceMatcher(None, part, key).ratio()) >= .8:
                    hits.append((r * len(key), field, start, start + n))
        # The right edge is often cut off or under a thumb: "...الاقامة" is still "بلدية الاقامة".
        for cut in range(1, len(key) - 4):
            tail = key[cut:]
            if line.startswith(tail) and sum(k.endswith(tail) for _, k in _KEYS) == 1:
                hits.append((len(tail) * .9, field, 0, len(tail)))
                break
    chosen: list[tuple[str, int, int]] = []
    for _, field, a, b in sorted(hits, reverse=True):
        if all(b <= x or a >= y for _, x, y in chosen):
            chosen.append((field, a, b))
    return [(f, at[a], at[b - 1] + 1) for f, a, b in sorted(chosen, key=lambda c: c[1])]


def _beside(piece: Piece, pieces: list[Piece], arabic: bool) -> Piece | None:
    """The next piece on the same line: to the left for Arabic, to the right for French. The paper may be tilted."""
    end, way = (piece.left, -1) if arabic else (piece.right, 1)
    along = piece.right - piece.left
    slope = along[1] / along[0] if abs(along[0]) > piece.tall else 0
    best = None
    for other in pieces:
        near = other.right if arabic else other.left
        gap = (near[0] - end[0]) * way
        if other is piece or gap < -piece.tall or gap > piece.tall * 14:
            continue
        if abs(near[1] - end[1] - slope * (near[0] - end[0])) > .6 * max(piece.tall, other.tall):
            continue
        if best is None or gap < best[0]:
            best = gap, other
    return best and best[1]


def closer(crop: np.ndarray, read) -> tuple[str, str]:
    """Arabic and numbers printed on one line, "حي 5 جويلية": each model only sees its own half.

    Splits the line at its gaps, reads the numbers alone and the Arabic between them. read(crops, language) gives
    [(text, score)]. Returns (the line from right to left, the piece after the widest gap as the Latin model reads it).
    """
    gray = crop.mean(axis=2) if crop.ndim == 3 else crop.astype(float)
    tall, paper = gray.shape[0], np.percentile(gray, 80, axis=0)
    ink = (gray < paper - max(25.0, .35 * (paper.mean() - gray.min()))).sum(axis=0) >= 2
    inked = np.flatnonzero(ink)
    if not len(inked):
        return "", ""
    gaps = np.flatnonzero(np.diff(inked) > .17 * tall)
    starts, ends = inked[np.r_[0, gaps + 1]], inked[np.r_[gaps, len(inked) - 1]] + 1
    cut = lambda a, b: crop[:, max(a - 4, 0):b + 4]
    last = ""
    if len(gaps):
        widest = int(np.argmax(starts[1:] - ends[:-1]))
        last = read([cut(starts[0], ends[widest])], "latin")[0][0]
    alone = read([cut(a, b) for a, b in zip(starts, ends)], "latin")
    number = [bool(re.fullmatch(r"\d{1,5}", t.strip(EDGES))) and s > .5 for t, s in alone]
    runs: list[tuple[bool, int, int, str]] = []  # from right to left
    for i in range(len(starts))[::-1]:
        if not number[i] and runs and not runs[-1][0]:
            runs[-1] = False, starts[i], runs[-1][2], ""
        else:
            runs.append((number[i], starts[i], ends[i], alone[i][0].strip(EDGES) if number[i] else ""))
    words = iter(read([cut(a, b) for n, a, b, _ in runs if not n], "arabic") if any(not r[0] for r in runs) else [])
    return " ".join(t if n else next(words)[0].strip(EDGES) for n, _, _, t in runs).strip(), last


def _place(text: str, wilaya: int | None) -> tuple[int | None, int | None, bool]:
    """(commune row, wilaya, sure?). The wilaya of the office helps when several communes have this name."""
    place = match_place(text) if text else None
    if not place:
        return None, None, False
    same = [i for i, c in enumerate(communes()) if c["key"] == fold(place.commune_ar)]
    if place.post_code:
        same = [i for i in same if communes()[i]["post_code"] == place.post_code and communes()[i]["fr"] == place.commune_fr]
    if len(same) > 1:
        same = [i for i in same if communes()[i]["wilaya"] == wilaya]
        return (same[0], wilaya, False) if len(same) == 1 else (None, place.wilaya_code, False)
    return (same[0], communes()[same[0]]["wilaya"], place.score > .9) if same else (None, place.wilaya_code, False)


def parse(pieces: list[Piece], width: int, height: int, look=None) -> tuple[dict, dict, dict] | None:
    """(fields, checks, where each one is on the photo), or None when this is not such a receipt.
    look(piece) reads one piece again with closer()."""
    title = next((p for p in pieces if any(f == "-title" for f, *_ in p.marks)), None)
    if not title and len({f for p in pieces for f, *_ in p.marks if f[0] != "-"}) < 4:
        return None
    if title:  # the sheet above the tear-off part has the same labels: look below the title first
        pieces = sorted(pieces, key=lambda p: (p.box[:, 1].mean() < title.box[:, 1].mean() - title.tall, p.box[:, 1].mean()))
    raw: dict[str, tuple[str, float, list[Piece]]] = {}
    unsure = set()

    for p in pieces:
        dates = DATE.findall(p.fr)[::-1]  # the Latin model reads left to right, the labels go right to left
        for n, (field, _, end) in enumerate(p.marks):
            stop = p.marks[n + 1][1] if n + 1 < len(p.marks) else len(p.ar)
            text, score, used = p.ar[end:stop].strip(EDGES), p.ar_score, [p]
            last = n + 1 == len(p.marks)
            other = _beside(p, pieces, True) if last else None
            if other and (other.marks or FRENCH.match(other.fr)):
                other = None
            if field in ("birth_date", "-deposit"):
                text = dates.pop(0) if dates else ""
                score = p.fr_score
                if not text and other and (found := DATE.search(other.fr)):
                    text, score, used = found[0], other.fr_score, [p, other]
            elif field == "blood_type":
                for source in (p, other) if other else (p,):
                    if m := BLOOD.search(source.fr) or BLOOD.search(source.ar):
                        text, score, used = clean_blood(m[0]), max(source.fr_score, source.ar_score), [p, source]
                        break
                else:
                    m = BLOOD.search(look(p)[1]) if look and last else None
                    text = clean_blood(m[0]) if m else ""
            elif len(_letters(text)[0]) < 2 and other:
                text, score, used = other.ar.strip(EDGES), other.ar_score, [p, other]
            if field == "address" and field not in raw and (numbers := re.sub(r"\D", "", used[-1].fr)):
                again = look(used[-1])[0] if look else ""
                if mark := next((m for m in labels(again) if m[0] == "address"), None):
                    again = again[mark[2]:].strip(EDGES)
                # The numbers stand left to right on the paper, the words right to left.
                if "".join(re.findall(r"\d+", again)[::-1]) == numbers:
                    text = again
                else:
                    unsure.add("address")
            if text and field not in raw:
                raw[field] = text, score, used
        if m := FRENCH.match(p.fr):
            field, text, score, used = "last_name_fr" if m[1].lower() == "nom" else "first_name_fr", m[2], p.fr_score, [p]
            if not re.search("[A-Za-z]", text) and (other := _beside(p, pieces, False)) and not other.marks:
                text, score, used = other.fr, other.fr_score, [p, other]
            if re.search("[A-Za-z]{2}", text) and field not in raw:
                raw[field] = text, score, used

    office = next((w["code"] for w in wilayas().values() if w["key"] == fold(raw["-wilaya"][0])), None) if "-wilaya" in raw else None
    if office is None and "-commune" in raw:
        office = _place(raw["-commune"][0], None)[1]
    out, check, where = {}, {}, {}

    def keep(name: str, value, source: str, sure: bool = True) -> None:
        out[name] = value
        points = np.concatenate([p.box for p in raw[source][2]])
        (x0, y0), (x1, y1) = points.min(axis=0), points.max(axis=0)
        where[name] = [round(float(v), 4) for v in (max(x0 / width, 0), max(y0 / height, 0), min((x1 - x0) / width, 1), min((y1 - y0) / height, 1))]
        if not sure or raw[source][1] < SURE:
            check[name] = "Not sure about this one"

    for name in ("last_name_ar", "first_name_ar", "last_name_fr", "first_name_fr"):
        if name in raw and (value := clean_name(raw[name][0])):
            keep(name, value, name)
    if "birth_date" in raw and (value := clean_date(raw["birth_date"][0])):
        keep("birth_date", value, "birth_date")
        out["birth_presumed"] = is_presumed(value)
    if "sex" in raw and (value := clean_sex(raw["sex"][0])):
        keep("sex", value, "sex")
    if "blood_type" in raw:
        keep("blood_type", raw["blood_type"][0], "blood_type")
    if "address" in raw:
        keep("address", raw["address"][0], "address")
        if "address" in unsure:
            check["address"] = "The numbers in it were not read. Compare with the photo"
    for source, prefix in (("birth_place", "birth"), ("home", "res")):
        if source not in raw:
            continue
        cid, code, sure = _place(raw[source][0], office)
        keep(f"{prefix}_commune", cid, source, sure)
        keep(f"{prefix}_wilaya", code, source)
        if cid is None:
            check[f"{prefix}_commune"] = f"Pick it from the list. The receipt says: {raw[source][0]}"
    for name in ("last_name_ar", "first_name_ar", "last_name_fr", "first_name_fr", "birth_date"):
        if not out.get(name):
            check[name] = "Couldn't read this on the receipt"
    for name in ("last_name", "first_name"):  # nothing proves a name here, but the two spellings must agree
        arabic, french = out.get(name + "_ar"), out.get(name + "_fr")
        if arabic and french and SequenceMatcher(None, latin.to_latin(arabic), french).ratio() < .5:
            check[name + "_ar"] = check[name + "_fr"] = "The Arabic and French names don't look alike. Compare both"
    return out, check, where
