"""Read the 3 code lines (MRZ) on the back of the ID card or the driving licence: the source of the French names.

ICAO 9303 "TD1" layout, 3 lines of 30 characters:
    IDDZA<number 9><check><optional 15>          DLDZA... on a driving licence
    <birth yymmdd><check><sex><expiry yymmdd><check><nationality 3><optional 11><check>
    SURNAME<<GIVEN<NAMES<<<<<<
Check digits prove the number and dates. Names have none, so a person must look at them.
A presumed birth date has "<" for what is not known: 71<<<<.
"""

import re
from datetime import date

TO_DIGIT = str.maketrans("OQDILZSBG", "000112586")
TO_ALPHA = str.maketrans("015826", "OISBZG")


def check_digit(text: str) -> int:
    def val(c: str) -> int:
        return 0 if c == "<" else int(c) if c.isdigit() else ord(c) - 55
    return sum(val(c) * (7, 3, 1)[i % 3] for i, c in enumerate(text)) % 10


def clean(line: str) -> str:
    line = line.upper().replace(" ", "")
    line = re.sub("[«《≪]", "<<", line)
    return re.sub(r"[^A-Z0-9<]", "", re.sub("[‹〈＜]", "<", line))


def _date(yymmdd: str, future: bool) -> str | None:
    y, m, d = int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:])
    this = date.today().year
    year = 2000 + y if future or 2000 + y <= this else 1900 + y
    try:
        return date(year, m, d).isoformat()
    except ValueError:
        return None


def _birth(text: str, check: str) -> str | None:
    """The birth date if its check digit is right: "1998-03-04", or "1971-05" / "1971" when presumed."""
    for known in (6, 4, 2):
        digits, rest = text[:known].translate(TO_DIGIT), text[known:]
        if not (digits.isdigit() and re.fullmatch("[<KLCX]*", rest)):  # OCR often reads "<" as K, L or C
            continue
        if check_digit(digits.ljust(6, "<")) != int(check):
            continue
        if digits[2:] == "0000":
            digits, known = digits[:2], 2
        full = _date(digits + "0101"[known - 2:], False)
        return full and full[:{6: 10, 4: 7, 2: 4}[known]]
    return None


def parse(lines: list[str]) -> dict | None:
    """Find the MRZ among OCR'd lines. Returns None when it isn't there."""
    lines = [clean(x) for x in lines]
    out: dict = {"verified": []}
    second = None
    for i, line in enumerate(lines):
        # Line 2 is the anchor: its shape is unlike anything else on the card.
        m = re.match(r"([0-9A-Z<]{6})([0-9A-Z])([MF<])([0-9A-Z]{6})([0-9A-Z])([A-Z0-9]{3})", line)
        if not m:
            continue
        birth, c1, sex, expiry, c2, nat = m.groups()
        c1, expiry, c2 = (x.translate(TO_DIGIT) for x in (c1, expiry, c2))
        if not (c1 + expiry + c2).isdigit():
            continue
        born, expiry_ok = _birth(birth, c1), check_digit(expiry) == int(c2)
        if not (born or expiry_ok):
            continue
        second = i
        if born:
            out["birth_date"] = born
            out["verified"].append("birth_date")
            if len(born) < 10:
                out["birth_presumed"] = True
        if expiry_ok and (v := _date(expiry, True)):
            out["expiry_date"] = v
            out["verified"].append("expiry_date")
        if sex in "MF":
            out["sex"] = sex
        break
    if second is None:
        return None

    if second and re.match("[^I1]?D[L1I]", lines[second - 1]):
        out["document"] = "licence"  # even when the rest of that line can't be read
    for line in lines:
        if m := re.search(r"([I1]D|D[L1I])[D0O][Z2]A([0-9A-Z<]{9})([0-9A-Z])", line):
            kind, number, c = m.group(1), m.group(2), m.group(3).translate(TO_DIGIT)
            digits = number.translate(TO_DIGIT)
            if kind[0] == "D":  # a licence number starts with a letter
                out["document"], digits = "licence", number[0].translate(TO_ALPHA) + digits[1:]
            for candidate in (number, digits):
                if c.isdigit() and check_digit(candidate) == int(c):
                    out["card_number"] = candidate.rstrip("<")
                    out["verified"].append("card_number")
                    break
            break

    for i, line in enumerate(lines[second + 1:], second + 1):
        if "<" not in line or len(re.sub("[^A-Z]", "", line.translate(TO_ALPHA))) < 4:
            continue
        line = line.translate(TO_ALPHA)
        surname, _, given = line.partition("<<")
        out["name_line"] = i, min(1.0, (len(line.rstrip("<KLC")) + 1) / len(line))
        # OCR often reads the filler "<<<<" as K, L or C at the very end.
        given = re.sub(r"<{2,}.*$", "", given)
        out["last_name_fr"] = surname.replace("<", " ").strip()
        out["first_name_fr"] = given.replace("<", " ").strip()
        out["name_cut"] = len(line) >= 30 and not line.endswith("<")
        break
    return out
