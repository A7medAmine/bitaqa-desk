"""What a person typed on a website for a customer, kept for next time.

Only information that is NOT on the card is accepted here; the card stays the source for the rest.
An empty box is filled in. A value that differs from the saved one is never replaced silently:
it is handed back so the person can decide.
"""

import re
import unicodedata
from difflib import SequenceMatcher

from .reader import communes, wilayas

PARENTS = ("father_first", "mother_last", "mother_first")
KEEP = {f"{p}_{lang}" for p in PARENTS for lang in ("fr", "ar")} | {
    "phone", "email", "address", "address_fr", "birth_act", "res_wilaya", "res_commune", "family_status", "profession"}
FAMILY = {"C": r"عزب|عزباء|عازب|celib|single", "M": r"متزوج|marie|married", "D": r"مطلق|divorc", "V": r"ارمل|veu[fv]|widow"}


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c)).replace("ى", "ي").replace("ة", "ه")
    return " ".join(re.sub(r"[^a-z\u0621-\u064a]+", " ", text).split())


def _nearest(text: str, rows: list[tuple]) -> object | None:
    """rows: (id, fr, ar). The one clearly closest name, or None."""
    want = _fold(text).replace(" ", "")
    if len(want) < 2:
        return None
    ranked = sorted(((max(SequenceMatcher(None, want, _fold(n).replace(" ", "")).ratio() for n in names), i)
                     for i, *names in rows), reverse=True)
    if not ranked or ranked[0][0] < .8 or len(ranked) > 1 and ranked[0][0] - ranked[1][0] < .04:
        return None
    return ranked[0][1]


def wilaya(text: str) -> int | None:
    return _nearest(text, [(w["code"], w["fr"], w["ar"]) for w in wilayas().values()])


def commune(text: str, code: int | None) -> int | None:
    # Wilayas 59-69 are newer than the commune list, whose communes sit under the old wilaya.
    return _nearest(text, [(i, c["fr"], c["ar"]) for i, c in enumerate(communes())
                           if not code or code > 58 or c["wilaya"] == code])


def clean(key: str, raw: str) -> tuple[str, str] | None:
    """(field, tidy value), or None when it can't be that kind of information."""
    text = " ".join(unicodedata.normalize("NFKC", raw).split())[:200]
    if key == "phone":
        n = re.sub(r"\D", "", text)
        n = re.sub(r"^(00)?213(?=\d{8,9}$)", "0", n)
        n = "0" + n if re.fullmatch(r"[5-7]\d{8}", n) else n
        return (key, n) if re.fullmatch(r"0\d{8,9}", n) else None
    if key == "email":
        return (key, text) if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s.]{2,}", text) else None
    if key == "birth_act":
        return (key, text) if re.fullmatch(r"\d{1,6}", text) else None
    if key == "family_status":
        found = [c for c, words in FAMILY.items() if text == c or re.search(words, _fold(text))]
        return (key, found[0]) if len(found) == 1 else None
    if key == "profession":
        return (key, text) if len(_fold(text)) >= 3 and not re.search("اختر|اختيار|choisi", _fold(text)) else None
    if key in ("address", "address_fr"):  # filed by the letters really used
        return ("address" if re.search("[\u0621-\u064a]", text) else "address_fr", text) if len(text) >= 3 else None
    if key[:-3] in PARENTS:
        name = re.sub(r"[^\w\s'-]|\d|_", "", text).strip().upper()
        if len(name) < 2:
            return None
        # Filed by the letters really used, whatever the site's label suggested.
        return f"{key[:-3]}_{'ar' if re.search('[\u0621-\u064a]', name) else 'fr'}", name
    return None


def shown(person: dict, key: str) -> str:
    v = person.get(key)
    if v in (None, ""):
        return ""
    if key == "family_status":
        return {"C": "Célibataire", "M": "Marié(e)", "D": "Divorcé(e)", "V": "Veuf(ve)"}.get(v, "")
    if key in ("res_wilaya", "birth_wilaya"):
        return wilayas()[v]["fr"] if v in wilayas() else ""
    if key in ("res_commune", "birth_commune"):
        return communes()[v]["fr"] if isinstance(v, int) and 0 <= v < len(communes()) else ""
    return str(v)


def apply(person: dict, values: dict, force: bool = False) -> tuple[dict, dict]:
    """Returns (changes to save, {field: {new, old}} still to be decided by a person)."""
    new: dict = {}
    values, unsure = dict(values), set()
    for lang in ("fr", "ar"):  # "surname and name of the mother" in one box
        words = str(values.pop(f"mother_full_{lang}", "") or "").split()
        if len(words) >= 2:
            cut = 2 if len(words) > 2 and re.fullmatch("بن|بو|ايت|آيت|اولاد|أولاد|سي|BEN|BOU|AIT|OULED|SI", words[0].upper()) else 1
            parts = {f"mother_last_{lang}": " ".join(words[:cut]), f"mother_first_{lang}": " ".join(words[cut:])}
            values |= parts
            if len(words) > 2:
                unsure |= set(parts)  # where the surname ends is a guess
    for key, raw in values.items():
        if key in KEEP and isinstance(raw, str) and (hit := clean(key, raw)):
            new[hit[0]] = hit[1]
    home = wilaya(str(values["res_wilaya"])) if values.get("res_wilaya") else None
    if home:
        new["res_wilaya"] = home
    if values.get("res_commune"):
        c = commune(str(values["res_commune"]), home or person.get("res_wilaya"))
        if c is None and not home:
            c = commune(str(values["res_commune"]), None)  # the saved wilaya may be the wrong one
        if c is not None:
            new["res_commune"] = c
            if not home:
                now = person.get("res_wilaya")
                new["res_wilaya"] = now if now and now > 58 else communes()[c]["wilaya"]
    new = {k: v for k, v in new.items() if person.get(k) != v}
    ask = {k: v for k, v in new.items() if person.get(k) not in (None, "") or k in unsure} if not force else {}
    if "res_wilaya" in ask and "res_commune" in new:
        ask["res_commune"] = new["res_commune"]  # a home address is decided as one
    save = {k: v for k, v in new.items() if k not in ask}
    if "res_wilaya" in save and "res_commune" not in save and person.get("res_commune") is not None \
            and save["res_wilaya"] <= 58 and communes()[person["res_commune"]]["wilaya"] != save["res_wilaya"]:
        save["res_commune"] = None  # it belonged to the old wilaya
    merged = {**person, **ask}
    return save, {k: {"new": shown(merged, k), "old": shown(person, k)} for k in ask}
