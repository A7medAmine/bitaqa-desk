"""What the phone app may see and correct: the card it just photographed, as long as that scan is open.

Never the list of customers, never another scan, and nothing that is only known from before: the phone number, the
e-mail address and its password, the parents and the notes stay on the PC.

Every correction goes straight into the open scan, so the PC's own form shows it too.
"""

import re
import time
from datetime import date

from idocr.places import communes, wilayas

from . import licence

# (field, label, kind, where it is printed on the card), as in web/desk.js.
CARD = (("last_name_fr", "Nom", "latin", "names"), ("last_name_ar", "اللقب", "arabic", "last_name_ar"),
        ("first_name_fr", "Prénom", "latin", "names"), ("first_name_ar", "الاسم", "arabic", "first_name_ar"),
        ("nin", "NIN", "digits", "nin"), ("card_number", "Card number", "code", "card_number"),
        ("birth_date", "Born on", "date", "birth_date"), ("birth_presumed", "Presumed / مفترض", "yes", "birth_date"),
        ("sex", "Sex", "sex", "sex"), ("blood_type", "Blood type", "latin", "blood_type"),
        ("birth_wilaya", "Birth wilaya", "wilaya", "birth_place_ar"), ("birth_commune", "Birth commune", "commune", "birth_place_ar"),
        ("issue_date", "Issued on", "date", "issue_date"), ("expiry_date", "Expires on", "date", "expiry_date"),
        ("issuing_authority", "Issued by", "arabic", "issuing_authority"), ("birth_act", "Birth act no.", "digits", "nin"))
LICENCE = (("licence_number", "Licence number", "code", ""), ("licence_categories", "Categories", "latin", ""),
           ("licence_issue_date", "Issued on", "date", ""), ("licence_expiry_date", "Expires on", "date", ""),
           ("licence_authority", "Issued by", "arabic", ""))
HOME = (("res_wilaya", "Wilaya", "wilaya", ""), ("res_commune", "Commune", "commune", ""),
        ("address_fr", "Adresse", "latin", ""), ("address", "العنوان", "arabic", ""))
KINDS = {k: (label, kind) for k, label, kind, _ in (*CARD, *LICENCE, *HOME)}
CARD_SHAPE = round(856 / 540, 4)


def find(app, job: str) -> dict:
    """The open scan with this name. The phone chose the name itself, or got it as the answer to its photo."""
    if not app.vault.unlocked:
        raise PermissionError("The desk app is locked.")
    d = app.drafts.get(app.joined.get(job, job))
    if not d:
        raise ValueError("This scan is no longer open on the PC")
    return d


def view(app, job: str) -> dict:
    with app.guard:
        d = find(app, job)
        app.last_use = time.time()
        fields, checks, pictures = d["fields"], d["checks"], d["pictures"]
        spots = _spots(app, d)

        def line(k: str, label: str, kind: str, *_) -> dict:
            v = fields.get(k)
            code = v if kind in ("wilaya", "commune") else None
            return {"key": k, "label": label, "kind": kind, "text": written(k, v), "code": code,
                    "check": checks.get(k), "spot": spots.get(k)}
        groups = [("From the card", CARD)]
        if any(fields.get(k) for k in licence.OWN) or {"licence", "licence_back"} & set(d["sides"]):
            groups.append(("Driving licence", LICENCE))
        groups.append(("Home", HOME))
        return {"job": d["id"], "sides": d["sides"], "saved_before": bool(d["known"]), "to_check": len(checks),
                "elsewhere": len([k for k in checks if k not in KINDS]),
                "photos": [p for p in pictures if p != "names"],
                "groups": [{"title": t, "lines": [line(*x) for x in lines
                                                  if x[0] != "birth_presumed" or fields.get("birth_presumed")]} for t, lines in groups]}


def photo(app, job: str, side: str) -> bytes:
    """The flat photo of the card, made from what this phone sent."""
    with app.guard:
        kept = app.photos.get(find(app, job)["id"], {})
        if side == "at" or side == "kept" or side not in kept:
            raise ValueError("That photo is no longer kept")
        return kept[side]


def correct(app, job: str, changes: dict, right: list) -> dict:
    """changes: {field: what a person typed or chose}. right: fields a person compared and found right."""
    with app.guard:
        d = find(app, job)
        if not isinstance(changes, dict) or not isinstance(right, list):
            raise ValueError("Bad request")
        if odd := [k for k in (*changes, *right) if k not in KINDS]:
            raise ValueError(f"{odd[0]} can only be changed on the PC")
        new = {}
        for k, v in changes.items():
            new |= _meant(k, v, {**d["fields"], **new})
        app.last_use = time.time()
        fields, checks = d["fields"], d["checks"]
        if "nin" in new and new["nin"] != fields.get("nin"):
            d.setdefault("nin_read", fields.get("nin"))
        sure = d.setdefault("right", {})
        for k in right:
            sure[k] = fields.get(k), checks.get(k)
        for k in {*new, *right}:  # a person said so: no longer something the app made up by itself
            for made in ("guess", "made", "lent"):
                d.get(made, {}).pop(k, None)
            checks.pop(k, None)
        app.unguess(d)
        fields.update(new)
        d.setdefault("typed", {}).update(new)
        app.guess(d)
        return view(app, job)


def keep(d: dict) -> None:
    """Another photo of the same card was read: what a person typed stays, and is compared with it."""
    fields, checks = d["fields"], d["checks"]
    for k, v in d.get("typed", {}).items():
        now, note = fields.get(k), checks.get(k) or ""
        if k == "birth_presumed":  # it follows the date
            fields[k] = v
        elif now in (None, "") or now == v:
            fields[k] = v
            if not note.startswith(("Front says", licence.SAYS)):
                checks.pop(k, None)
        else:
            fields[k] = v
            checks[k] = f"The photo says {written(k, now)}"
    for k, (v, note) in d.get("right", {}).items():
        if note and fields.get(k) == v and checks.get(k) == note:
            del checks[k]


def save(app, job: str) -> None:
    with app.guard:
        d = find(app, job)
        nin = d["fields"].get("nin")
        if nin:
            _nin(nin)
        app.last_use = time.time()
        app.save_draft(d["id"], d["fields"])


def places() -> dict:
    return {"wilayas": [[w["code"], w["fr"], w["ar"]] for w in wilayas().values()],
            "communes": [[c["wilaya"], c["fr"], c["ar"]] for c in communes()]}


def written(key: str, v) -> str:
    """The value the way a person reads it."""
    kind = KINDS[key][1]
    if kind == "yes":
        return "Yes" if v else "No"
    if v in (None, ""):
        return ""
    if kind == "date":
        return "/".join(reversed([*v.split("-"), "XX", "XX"][:3])) if re.fullmatch(r"\d{4}(-\d\d){0,2}", v) else v
    if kind == "sex":
        return {"M": "M / ذكر", "F": "F / أنثى"}.get(v, v)
    if kind == "wilaya":
        return f"{v:02d} {wilayas()[v]['fr']} {wilayas()[v]['ar']}" if v in wilayas() else ""
    if kind == "commune":
        return f"{communes()[v]['fr']} {communes()[v]['ar']}" if 0 <= v < len(communes()) else ""
    return str(v)


def _spots(app, d: dict) -> dict:
    """Where each line is on which photo, as fractions: the phone shows that piece beside what was read."""
    if marks := d.get("marks"):  # a receipt has no fixed layout
        boxes = marks["boxes"] | ({"birth_presumed": marks["boxes"]["birth_date"]} if "birth_date" in marks["boxes"] else {})
        return {k: {"photo": "receipt", "box": list(b), "shape": marks["ratio"]} for k, b in boxes.items()}
    out, pictures = {}, d["pictures"]
    front = {k: f.box for k, f in app.reader.template.fields.items()} if "front" in pictures else {}
    other = {licence.FIELDS.get(k, k): f.box for k, f in app.reader.licence.fields.items()} if "licence" in pictures else {}
    for k, _, _, box in (*CARD, *LICENCE):
        if box == "names" and "names" in pictures:
            out[k] = {"photo": "names", "box": [0, 0, 1, 1], "shape": 0}  # a photo of its own, as wide as it is
        elif box in front:
            out[k] = {"photo": "front", "box": list(front[box]), "shape": CARD_SHAPE}
        elif at := other.get(k) or other.get(box):
            out[k] = {"photo": "licence", "box": list(at), "shape": CARD_SHAPE}
    return out


def _meant(key: str, v, now: dict) -> dict:
    """What was typed -> the fields it changes. Says what is wrong with it when it can't be that."""
    label, kind = KINDS[key]
    if kind == "yes":
        return {key: v is True}
    if kind in ("wilaya", "commune"):
        if v is not None and (type(v) is not int or v not in (wilayas() if kind == "wilaya" else range(len(communes())))):
            raise ValueError("Pick it from the list")
        who = key.rsplit("_", 1)[0]
        w, c = f"{who}_wilaya", now.get(f"{who}_commune")
        if kind == "wilaya":  # its communes are other ones. Wilayas 59-69 are newer than the commune list
            stays = c is None or v is not None and (v > 58 or communes()[c]["wilaya"] == v)
            return {key: v} if stays else {key: v, f"{who}_commune": None}
        there = communes()[v]["wilaya"] if v is not None else None
        same = v is None or now.get(w) and (now[w] > 58 or now[w] == there)
        return {key: v} if same else {key: v, w: there}
    if not isinstance(v, str):
        raise ValueError("Bad request")
    text = " ".join(v.split())[:200]
    if kind == "sex":
        if text not in ("", "M", "F"):
            raise ValueError("Pick M or F")
    elif kind in ("digits", "code"):
        text = re.sub(r"\s", "", text)
        if key == "nin" and text:
            _nin(text)
    elif key == "blood_type" and text:
        text = text.upper().replace(" ", "").replace("0", "O")
        if not re.fullmatch("(A|B|AB|O)[+-]", text):
            raise ValueError("There are 8 blood types: A+ A- B+ B- AB+ AB- O+ O-")
    elif kind == "date" and text:
        text = _date(text, key == "birth_date")
        if key == "birth_date":
            return {key: text, "birth_presumed": len(text) < 10 or bool(now.get("birth_presumed")) and text[5:] == "01-01"}
    return {key: text}


def _nin(text: str) -> None:
    if not re.fullmatch("[0-9]{18}", text):
        raise ValueError(f"The NIN has 18 digits, this one has {len(re.sub('[^0-9]', '', text))}")


def _date(text: str, presumed: bool) -> str:
    """04031998, 4/3/1998, 04.03.1998 -> 1998-03-04. XX/XX/1971 or 1971 -> 1971, for a birth date only."""
    if presumed and re.fullmatch("[0-9]{4}", text):
        return text
    if m := re.fullmatch(r"x{1,2}[/.\- ]?([0-9]{1,2}|x{1,2})[/.\- ]?([0-9]{4})", text, re.I):
        if not presumed:
            raise ValueError("Write the whole date, like 04/03/2030")
        if "x" in m[1].lower():
            return m[2]
        if not 1 <= int(m[1]) <= 12:
            raise ValueError("There is no such date")
        return f"{m[2]}-{int(m[1]):02d}"
    m = re.fullmatch(r"([0-9]{1,2})[/.\- ]([0-9]{1,2})[/.\- ]([0-9]{4})", text) or re.fullmatch("([0-9]{2})([0-9]{2})([0-9]{4})", text)
    if not m:
        raise ValueError("Write the date like 04/03/1998")
    try:
        return date(int(m[3]), int(m[2]), int(m[1])).isoformat()
    except ValueError:
        raise ValueError("There is no such date") from None
