"""Photo -> customer fields, plus a list of what a person should double-check."""

import threading

import cv2
import numpy as np

from idocr import extract_card, load_template
from idocr.align import find_card_corners, match_to_reference
from idocr.places import communes, wilayas

from . import mrz

OCR_LOCK = threading.Lock()  # one card at a time: the OCR engine is not thread-safe
LOW_CONFIDENCE = 0.85
PRINT_SCALE = 2


def decode(data: bytes) -> np.ndarray:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("That file is not a photo I can read")
    big = max(img.shape[:2])
    if big > 3000:
        img = cv2.resize(img, None, fx=3000 / big, fy=3000 / big, interpolation=cv2.INTER_AREA)
    return img


def commune_id(place) -> int | None:
    """Row number of a matched commune in the official list."""
    if not place or not place.commune_fr:
        return None
    return next((i for i, c in enumerate(communes())
                 if c["ar"] == place.commune_ar and c["fr"] == place.commune_fr
                 and c["post_code"] == place.post_code), None)


def printable(img: np.ndarray, template=None) -> bytes:
    """Flat, straight card for the printed copy."""
    w, h = 856 * PRINT_SCALE, 540 * PRINT_SCALE
    H = match_to_reference(img, template.reference) if template else None
    if H is not None:
        out = cv2.warpPerspective(img, np.diag([PRINT_SCALE, PRINT_SCALE, 1.0]) @ H, (w, h))
    elif (corners := find_card_corners(img)) is not None:
        target = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
        out = cv2.warpPerspective(img, cv2.getPerspectiveTransform(corners, target), (w, h))
    else:
        out = img
    return cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()


class Reader:
    def __init__(self, template_path) -> None:
        self.template = load_template(template_path)

    def front(self, img: np.ndarray) -> tuple[dict, dict]:
        """Returns (fields, checks). checks = {field: reason to look at it}."""
        with OCR_LOCK:
            card = extract_card(img, self.template)
        if card.align_method == "none":
            raise ValueError("Can't find the card. Fill the frame, avoid glare, try again.")
        f, out, check = card.fields, {}, {}
        for name in ("card_number", "nin", "last_name_ar", "first_name_ar", "birth_date",
                     "sex", "issue_date", "expiry_date", "blood_type"):
            r = f[name]
            out[name] = r.value or ""
            if not r.valid:
                check[name] = "Couldn't read this clearly"
            elif r.confidence < LOW_CONFIDENCE:
                check[name] = "Not sure about this one"
        if f["birth_date"].presumed:
            out["birth_presumed"] = True
            check["birth_date"] = "Presumed date on the card: enter the full date the site expects"

        for name, prefix in (("birth_place_ar", "birth"), ("issuing_authority", "res")):
            place, raw = f[name].place, f[name].value or f[name].raw
            cid = commune_id(place)
            out[f"{prefix}_commune"] = cid
            out[f"{prefix}_wilaya"] = (communes()[cid]["wilaya"] if cid is not None
                                       else place.wilaya_code if place else None)
            if prefix == "res":
                out["issuing_authority"] = raw
                if place:
                    check["res_commune"] = "Guess: where the card was issued"
            elif cid is None:
                check["birth_commune"] = f"Pick it from the list. The card says: {raw or '?'}"
            elif f[name].confidence < LOW_CONFIDENCE:
                check["birth_commune"] = "Not sure about this one"

        out.update(nin_hints(out, check))
        return out, check

    def back(self, img: np.ndarray) -> tuple[dict, dict]:
        for turn in (None, cv2.ROTATE_180, cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE):
            view = img if turn is None else cv2.rotate(img, turn)
            found = mrz.parse(self._lines(view))
            if found and found.get("last_name_fr"):
                break
        else:
            raise ValueError("Can't read the 3 code lines at the bottom of the back. Try again closer.")
        cut = found.pop("name_cut", False)
        check = {}
        for name in ("last_name_fr", "first_name_fr"):
            if not found[name]:
                check[name] = "Couldn't split the name, please type it"
            elif cut:
                check[name] = "Long name, may be cut short on the card"
        return found, check

    def _lines(self, img: np.ndarray) -> list[str]:
        """All text lines on the photo, top to bottom; pieces on one row are joined."""
        from idocr.pipeline import get_engine
        with OCR_LOCK:
            out = get_engine()._engine("latin")(img, use_det=True, use_cls=False, use_rec=True)
        if out.txts is None or out.boxes is None:
            return []
        items = sorted(((b[:, 1].mean(), b[:, 0].min(), np.ptp(b[:, 1]), t)
                        for b, t in zip(out.boxes, out.txts)), key=lambda x: x[0])
        rows: list[list] = []
        for it in items:
            if rows and abs(rows[-1][-1][0] - it[0]) < it[2] * 0.4:
                rows[-1].append(it)
            else:
                rows.append([it])
        return ["".join(t for *_, t in sorted(r, key=lambda x: x[1])) for r in rows]


def nin_hints(f: dict, check: dict) -> dict:
    """The NIN holds the birth-register year (digits 3-5) and act number (digits 10-14)."""
    nin, out = f.get("nin") or "", {}
    if len(nin) != 18 or "nin" in check:
        return out
    year = (f.get("birth_date") or "")[:4]
    if year and nin[2:5] != year[1:]:
        check["nin"] = "Year inside the NIN doesn't match the birth date. Compare with the card"
        return out
    if nin[9:14] != "00000":
        out["birth_act"] = nin[9:14]
        check["birth_act"] = "Taken from the NIN. Compare with a birth certificate if you have one"
    return out


def merge(draft: dict, checks: dict, side: str, fields: dict, new_checks: dict) -> None:
    """Add one side to a draft. Where both sides hold a value, compare them."""
    proven = set(fields.pop("verified", []))
    if side == "back":
        for name, value in fields.items():
            old = draft.get(name)
            if not old or (name in checks and name in proven):
                draft[name] = value
                checks.pop(name, None)
            elif old != value and not (name == "birth_date" and draft.get("birth_presumed")):
                checks[name] = f"Front says {old}, back says {value}"
    else:
        for name, value in fields.items():
            old = draft.get(name)
            if name in ("birth_date", "expiry_date", "card_number", "sex") and old:
                if value and old != value:
                    new_checks[name] = f"Front says {value}, back says {old}"
                elif value == old:
                    new_checks.pop(name, None)
                else:
                    new_checks.pop(name, None)  # the back already gave it
                    continue
            draft[name] = value
    checks.update(new_checks)
    if not checks.get("nin") and "birth_act" not in draft:
        draft.update(nin_hints(draft, checks))


def fill_profile(p: dict) -> dict:
    """What the browser extension needs: names spelled out instead of list numbers."""
    out = {k: v for k, v in p.items() if isinstance(v, str) and k not in ("id", "notes")}
    for prefix in ("birth", "res"):
        w, c = wilayas().get(p.get(f"{prefix}_wilaya")), p.get(f"{prefix}_commune")
        c = communes()[c] if isinstance(c, int) and 0 <= c < len(communes()) else None
        out[f"{prefix}_wilaya"] = w and {"fr": w["fr"], "ar": w["ar"], "code": f"{w['code']:02d}"}
        if w and w["code"] > 58 and c and c["wilaya"] != w["code"]:
            old = wilayas()[c["wilaya"]]  # for sites that don't have the newest wilayas yet
            out[f"{prefix}_wilaya"]["old"] = {"fr": old["fr"], "ar": old["ar"], "code": f"{old['code']:02d}"}
        # Sites number communes as wilaya + rank: post code 17031 is 1731 on the CNAS site.
        out[f"{prefix}_commune"] = c and {"fr": c["fr"], "ar": c["ar"],
                                          "code": c["post_code"][:2] + c["post_code"][3:]}
    return out
