"""Photo -> customer fields, plus a list of what a person should double-check."""

import gc
import os
import re
import threading
from pathlib import Path

import cv2
import numpy as np
import onnxruntime
from rapidocr.ch_ppocr_rec import TextRecInput
from rapidocr.inference_engine.onnxruntime.main import OrtInferSession
from rapidocr.utils.process_img import get_rotate_crop_image, resize_image_within_bounds

from idocr import load_template, pipeline
from idocr.align import align_card, find_card_corners, match_to_reference
from idocr.parse import DIGIT_FIXES, parse_field
from idocr.places import communes, wilayas

from . import home, mrz, receipt

OCR_LOCK = threading.Lock()  # one card at a time: the OCR engine is not thread-safe
LOW_CONFIDENCE = 0.85
PRESUMED = "Presumed on the card (XX/XX). Compare it; type a full date only if a website asks for one"
SIGN = "The nearest one. Compare the + or - with the card"
FLAT = .1  # how far the ink of a minus spreads up and down, as a part of the height of the letters. A plus: .11 or more
PRINT_SCALE = 2
FULL, QUICK = 2000, 1280  # longest side of the back when reading it, and when only looking for where the text is

try:
    onnxruntime.disable_telemetry_events()
except Exception:
    pass
_session_options = OrtInferSession._init_sess_opts


def _light_options(cfg):
    """More than 4 threads read no faster, and by default waiting threads keep the processor busy doing nothing."""
    options = _session_options(cfg)
    if (os.cpu_count() or 1) > 8:
        options.intra_op_num_threads = 4
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return options


OrtInferSession._init_sess_opts = staticmethod(_light_options)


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


def printable(img: np.ndarray, H: np.ndarray | None = None) -> bytes:
    """Flat, straight card for the printed copy. H: where the card is on the photo, when already known."""
    w, h = 856 * PRINT_SCALE, 540 * PRINT_SCALE
    if H is not None:
        out = cv2.warpPerspective(img, np.diag([PRINT_SCALE, PRINT_SCALE, 1.0]) @ H, (w, h))
    elif (corners := find_card_corners(img)) is not None:
        target = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
        out = cv2.warpPerspective(img, cv2.getPerspectiveTransform(corners, target), (w, h))
    else:
        out = img
    return cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()


def strip(img: np.ndarray, points: np.ndarray, part: float) -> bytes:
    """The printed name line, straightened, to show beside what was read. part: how much of it is letters."""
    (x0, y0), (x1, y1) = points.min(axis=0), points.max(axis=0)
    left, right = points[points[:, 0] < x0 + (x1 - x0) * .1], points[points[:, 0] > x1 - (x1 - x0) * .1]
    slope = (right[:, 1].mean() - left[:, 1].mean()) / max(x1 - x0, 1)
    tall = max(np.ptp(left[:, 1]), 8)
    w, h = (x1 - x0) * part, tall * 1.5
    top = left[:, 1].mean() - h / 2
    src = np.float32([[x0 - tall * .3, top], [x0 + w, top + slope * w], [x0 - tall * .3, top + h]])
    out_h, out_w = 96, int(np.clip(96 * (w + tall * .3) / h, 96, 3000))
    out = cv2.warpAffine(img, cv2.getAffineTransform(src, np.float32([[0, 0], [out_w, 0], [0, out_h]])),
                         (out_w, out_h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()


def flat_end(crop: np.ndarray) -> bool:
    """Is the last sign on this piece of the card flat, like a minus? A blurry plus is often read as a minus too."""
    grey = cv2.GaussianBlur(crop, (0, 0), 1).mean(axis=2)
    ink = np.clip(np.median(grey) - grey, 0, None)
    ink[ink < ink.max() * .25] = 0
    across, down = (np.flatnonzero((ink > 0).sum(axis=i) >= 2) for i in (0, 1))
    if not len(across) or not len(down):
        return False
    letters, end = np.ptp(down) + 1, across[-1] + 1
    sign = ink[:, max(int(end - .36 * letters), 0):end].sum(axis=1)
    y = np.arange(len(sign))
    middle = np.average(y, weights=sign)
    return np.sqrt(np.average((y - middle) ** 2, weights=sign)) < FLAT * letters


CATEGORY = re.compile("C1E|A1|C1|BE|CE|DE|[ABCDF]")
OFFICE = re.compile(r"^\W*(بلدي[ةه]|دائر[ةه]|ولاي[ةه])\s+")


def licence_text(name: str, raw: str) -> str:
    """What was read on a driving licence, put the way parse_field expects it."""
    if name == "card_number":  # a letter, then digits
        raw = re.sub(r"\W", "", raw).upper()
        return raw[:1] + raw[1:].translate(DIGIT_FIXES)
    if name == "categories" and not re.search(r"\w", CATEGORY.sub("", raw.upper())):
        return " ".join(CATEGORY.findall(raw.upper()))
    if name == "issuing_authority":  # "بلدية الدار البيضاء - الجزائر"
        return OFFICE.sub("", raw).replace("-", " ")
    return raw


class Reader:
    def __init__(self, template_path) -> None:
        self.template = load_template(template_path)
        self.licence = load_template(Path(template_path).with_name("dz_licence_front.json"))

    def warm(self) -> None:
        """Load the reading models now, so the first card of the day isn't the slow one."""
        blank = np.full((60, 300, 3), 255, np.uint8)
        cv2.putText(blank, "123456", (20, 42), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 2)
        with OCR_LOCK:
            engine = pipeline.get_engine()
            for lang in ("latin", "arabic"):
                engine.read_line(blank, lang)
            engine._engine("latin")._load_det_model()

    def rest(self) -> None:
        """Give the memory of the models back. They load again with warm(), or by themselves when needed."""
        pipeline._engine = None
        gc.collect()

    def front(self, img: np.ndarray) -> tuple[dict, dict]:
        """The ID card, or a driving licence (then fields["document"] says so).
        Returns (fields, checks). checks = {field: reason to look at it}."""
        # The steps of idocr.extract_card, keeping H: finding the card again for the printed copy is slow.
        t, pad, f, licence, office, sign = self.template, pipeline.PAD, {}, False, "", True
        with OCR_LOCK:
            H = match_to_reference(img, t.reference)
            if H is None and (other := match_to_reference(img, self.licence.reference)) is not None:
                t, H, licence = self.licence, other, True
            if H is not None:
                card = cv2.warpPerspective(img, H, t.card_size)
            else:
                card, method = align_card(img, t.card_size)
                if method == "none":
                    raise ValueError("Can't find the card. Fill the frame, avoid glare, try again.")
            engine = pipeline.get_engine()
            for name, spec in t.fields.items():
                x, y, w, h = t.pixel_box(name)
                crop = card[max(y - pad, 0):y + h + pad, max(x - pad, 0):x + w + pad]
                raw, sure = engine.read_line(crop, spec.lang)
                if licence:
                    if name == "issuing_authority" and (m := OFFICE.match(raw)):
                        office = m[1][:-1] + "ة "
                    raw = licence_text(name, raw)
                f[name] = parse_field(raw, sure, spec.type, spec.pattern)
                if spec.type == "blood" and (f[name].value or "").endswith("-"):
                    sign = not raw.strip()[-1:].isalnum() and flat_end(crop)
        out, check = {"flat": printable(img, H)}, {}
        if licence:
            out["document"] = "licence"
        for name in (n for n, spec in t.fields.items() if spec.type != "place"):
            r = f[name]
            out[name] = r.value or ""
            if not r.valid:
                check[name] = "Couldn't read this clearly"
            elif r.confidence < LOW_CONFIDENCE:
                check[name] = "Not sure about this one"
            elif r.presumed and name != "birth_date":  # only a birth date can be printed with XX
                check[name] = "Couldn't read this clearly"
        if not sign:
            check["blood_type"] = SIGN
        if f["birth_date"].value:
            out["birth_presumed"] = bool(f["birth_date"].presumed)
        if out.get("birth_presumed"):
            check["birth_date"] = PRESUMED

        for name, prefix in (("birth_place_ar", "birth"), ("issuing_authority", "res")):
            place, raw = f[name].place, f[name].value or f[name].raw
            cid = commune_id(place)
            out[f"{prefix}_commune"] = cid
            out[f"{prefix}_wilaya"] = (communes()[cid]["wilaya"] if cid is not None
                                       else place.wilaya_code if place else None)
            if prefix == "res":
                out["issuing_authority"] = office + raw
                if licence and (not place or place.score < .9):
                    check["issuing_authority"] = "Not sure about this one"
                if place:
                    check["res_commune"] = "Guess: where the card was issued"
            elif cid is None:
                check["birth_commune"] = f"Pick it from the list. The card says: {raw or '?'}"
            elif f[name].confidence < LOW_CONFIDENCE:
                check["birth_commune"] = "Not sure about this one"

        out.update(nin_hints(out, check))
        return out, check

    def back(self, img: np.ndarray) -> tuple[dict, dict]:
        """The code lines of the ID card, or of a driving licence (then fields["document"] says so)."""
        img = resize_image_within_bounds(img, 30, FULL)[0]
        for view, boxes, quick in self._views(img):
            rows = self._read(view, boxes)
            found = mrz.parse([text for text, _ in rows])
            # A quick look counts only when every check digit is right.
            if found and found.get("last_name_fr") and (not quick or len(found["verified"]) == 3):
                break
        else:
            raise ValueError("Can't read the 3 code lines at the bottom of the back. Try again closer.")
        cut = found.pop("name_cut", False)
        if line := found.pop("name_line", None):
            found["name_strip"] = strip(view, rows[line[0]][1], line[1])
        check = {"birth_date": PRESUMED} if found.get("birth_presumed") else {}
        for name in ("last_name_fr", "first_name_fr"):
            if not found[name]:
                check[name] = "Couldn't split the name, please type it"
            elif cut:
                check[name] = "Long name, may be cut short on the card"
        return found, check

    def receipt(self, img: np.ndarray) -> tuple[dict, dict]:
        """A deposit receipt (وصل إيداع). Also gives the photo upright, and where each value is on it."""
        small = max(img.shape[:2])
        if small < 1600:  # sent through a chat app: the letters are too small to be found
            img = cv2.resize(img, None, fx=1600 / small, fy=1600 / small, interpolation=cv2.INTER_CUBIC)
        boxes = self._find(img, FULL)
        for turn in likely_turns(boxes)[:2] if len(boxes) else ():
            view, there = turned(img, boxes, turn)
            crops = [get_rotate_crop_image(view, b) for b in there]
            pieces = [receipt.Piece(*ar, *fr, box) for ar, fr, box in zip(read_lines(crops, "arabic"), read_lines(crops, "latin"), there)]
            h, w = view.shape[:2]
            if found := receipt.parse(pieces, w, h, lambda p: receipt.closer(get_rotate_crop_image(view, np.float32(p.box)), read_lines)):
                fields, check, where = found
                if fields.get("birth_presumed"):
                    check["birth_date"] = PRESUMED
                k = min(1.0, 1600 / max(h, w))
                photo = cv2.resize(view, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else view
                fields["flat"] = cv2.imencode(".jpg", photo, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()
                fields["marks"] = {"ratio": round(w / h, 4), "boxes": where}
                return fields, check
        raise ValueError("This doesn't look like a deposit receipt (وصل إيداع). Lay it flat, show the whole sheet, try again.")

    def _views(self, img: np.ndarray):
        """The photo turned each way it may have been taken, likely ones first: (photo, text boxes, quick look?)."""
        boxes = self._find(img, QUICK)
        turns = likely_turns(boxes)
        if len(boxes):
            for turn in turns[:2]:
                view, there = turned(img, boxes, turn)
                yield view, code_lines(there), True
        for turn in turns:
            view = img if turn is None else cv2.rotate(img, turn)
            yield view, self._find(view, FULL), False

    def _find(self, img: np.ndarray, size: int) -> np.ndarray:
        """Where the text is: one box of 4 corners per piece, looked for on a copy of this size."""
        k = min(1.0, size / max(img.shape[:2]))
        small = cv2.resize(img, None, fx=k, fy=k) if k < 1 else img
        with OCR_LOCK:
            out = pipeline.get_engine()._engine("latin")(small, use_det=True, use_cls=False, use_rec=False)
        return np.empty((0, 4, 2), np.float32) if out.boxes is None else np.float32(out.boxes) / k

    def _read(self, img: np.ndarray, boxes: np.ndarray) -> list[tuple[str, np.ndarray]]:
        """All text lines on the photo with their place, top to bottom; pieces on one row are joined."""
        if not len(boxes):
            return []
        with OCR_LOCK:
            engine = pipeline.get_engine()._engine("latin")
            out = engine._load_rec_model()(TextRecInput(img=[get_rotate_crop_image(img, b) for b in boxes]))
        items = sorted(((b[:, 1].mean(), b[:, 0].min(), np.ptp(b[:, 1]), b, t)
                        for b, t, score in zip(boxes, out.txts, out.scores)
                        if t.strip() and score >= engine.text_score), key=lambda x: x[0])
        rows: list[list] = []
        for it in items:
            if rows and abs(rows[-1][-1][0] - it[0]) < it[2] * 0.4:
                rows[-1].append(it)
            else:
                rows.append([it])
        return [("".join(t for *_, t in sorted(r, key=lambda x: x[1])),
                 np.concatenate([b for *_, b, _ in r])) for r in rows]


def read_lines(crops: list[np.ndarray], lang: str) -> list[tuple[str, float]]:
    with OCR_LOCK:
        out = pipeline.get_engine()._engine(lang)._load_rec_model()(TextRecInput(img=crops))
    return list(zip(out.txts, out.scores))


def likely_turns(boxes: np.ndarray) -> tuple:
    """The 4 ways the photo may have been taken, likely ones first, from the shape of the lines of text on it."""
    upright, sideways = (None, cv2.ROTATE_180), (cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE)
    if len(boxes):
        wide, tall = (np.linalg.norm(boxes[:, 0] - boxes[:, i], axis=1).sum() for i in (1, 3))
        if tall > wide:
            return sideways + upright
    return upright + sideways


def turned(img: np.ndarray, boxes: np.ndarray, turn: int | None) -> tuple[np.ndarray, np.ndarray]:
    """The photo and the boxes on it, turned. Corners stay in the order top left, top right, bottom right, bottom left."""
    if turn is None:
        return img, boxes
    (h, w), (x, y) = img.shape[:2], (boxes[..., 0], boxes[..., 1])
    x, y, first = {cv2.ROTATE_180: (w - x, h - y, 2), cv2.ROTATE_90_CLOCKWISE: (h - y, x, 3),
                   cv2.ROTATE_90_COUNTERCLOCKWISE: (y, w - x, 1)}[turn]
    return cv2.rotate(img, turn), np.roll(np.stack([x, y], axis=-1), -first, axis=1)


def code_lines(boxes: np.ndarray) -> np.ndarray:
    """Only the boxes from the third-last long line down: on an upright card those are the 3 code lines."""
    width = np.linalg.norm(boxes[:, 0] - boxes[:, 1], axis=1)
    middle, tall = boxes[..., 1].mean(axis=1), np.ptp(boxes[..., 1], axis=1)
    long = np.flatnonzero(width >= width.max() * .6)
    first = long[np.argsort(middle[long])][-3:][0]
    return boxes[middle >= middle[first] - tall[first]]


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


def same_presumed(one: str, other: str) -> bool:
    """1971 and 1971-01-01 are the same presumed date: the back may code the unknown day and month as 01."""
    short, long = sorted((one, other), key=len)
    return long == (short + "-01-01")[:len(long)]


def merge(draft: dict, checks: dict, side: str, fields: dict, new_checks: dict) -> None:
    """Add one side to a draft. Where both sides hold a value, compare them."""
    proven = set(fields.pop("verified", []))
    if side == "back":
        for name, value in fields.items():
            old = draft.get(name)
            if name == "birth_date" and old and draft.get("birth_presumed"):
                if not same_presumed(old, value):  # else the front shows the XX: its value and its note stay
                    checks[name] = f"Front says {old}, back says {value}"
            elif not old or (name in checks and name in proven):
                draft[name] = value
                checks.pop(name, None)
            elif old != value:
                checks[name] = f"Front says {old}, back says {value}"
    else:
        for name, value in fields.items():
            old = draft.get(name)
            if name in ("birth_date", "expiry_date", "card_number", "sex") and old:
                if name == "birth_date" and value and fields.get("birth_presumed") and same_presumed(old, value):
                    pass  # the front shows the XX: its value and its note win
                elif value and old != value:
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


# The wilayas made in 2019 and the one each was part of, for sites that still know only 48.
MADE_IN_2019 = {49: 1, 50: 1, 51: 7, 52: 8, 53: 11, 54: 11, 55: 30, 56: 33, 57: 39, 58: 47}


def fill_profile(p: dict) -> dict:
    """What the browser extension needs: names spelled out instead of list numbers."""
    p = {**p, **{k: v for k, v in home.of(p.get("res_commune")).items() if not p.get(k)}}
    out = {k: v for k, v in p.items() if isinstance(v, str) and k not in ("id", "notes", "email_password")}
    if p.get("birth_presumed") or 0 < len(p.get("birth_date") or "") < 10:
        out["birth_presumed"] = True
    if p.get("email") and p.get("email_made"):
        out["email_made"] = True  # the extension says so: nothing sent to it arrives before the account is opened
    for prefix in ("birth", "res"):
        w, c = wilayas().get(p.get(f"{prefix}_wilaya")), p.get(f"{prefix}_commune")
        c = communes()[c] if isinstance(c, int) and 0 <= c < len(communes()) else None
        out[f"{prefix}_wilaya"] = w and {"fr": w["fr"], "ar": w["ar"], "code": f"{w['code']:02d}"}
        if w and w["code"] > 58 and c and c["wilaya"] != w["code"]:
            old = wilayas()[c["wilaya"]]  # for sites that don't have the newest wilayas yet
            out[f"{prefix}_wilaya"]["old"] = {"fr": old["fr"], "ar": old["ar"], "code": f"{old['code']:02d}"}
        if w and (was := MADE_IN_2019.get(c["wilaya"] if w["code"] > 58 and c else w["code"])):
            older = wilayas()[was]
            out[f"{prefix}_wilaya"]["of48"] = {"fr": older["fr"], "ar": older["ar"], "code": f"{was:02d}"}
        # Sites number communes as wilaya + rank: post code 17031 is 1731 on the CNAS site.
        out[f"{prefix}_commune"] = c and {"fr": c["fr"], "ar": c["ar"],
                                          "code": c["post_code"][:2] + c["post_code"][3:]}
    return out
