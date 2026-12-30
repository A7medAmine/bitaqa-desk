"""A driving licence (رخصة السياقة) next to the ID card: same size, same code lines, another document.

Its number, dates and issuer have their own fields, so a website never gets them as the ID card's.
The person is the same: what is not known yet is taken from the licence, and what it says differently is pointed out.
"""

from .vault import fold_name

# What it is called on the photo -> the customer's field.
FIELDS = {"card_number": "licence_number", "issue_date": "licence_issue_date", "expiry_date": "licence_expiry_date",
          "issuing_authority": "licence_authority", "categories": "licence_categories"}
OWN = tuple(FIELDS.values())
SAYS = "The licence says "
UNCLEAR = ("Couldn't read this clearly", "Not sure about this one")
NOT_COMPARED = ("birth_act", "birth_presumed", "res_wilaya", "res_commune")  # guesses, or part of another field


def together(sides: dict) -> tuple[dict, dict]:
    """(fields, checks) of the licence alone. The code lines on the back prove or correct the front."""
    from . import reader
    fields, checks = {}, {}
    if "licence" in sides:
        reader.merge(fields, checks, "front", *map(dict, sides["licence"]))
    if "licence_back" in sides:
        found, notes = map(dict, sides["licence_back"])
        printed, coded = (fold_name(f"{f.get('last_name_fr') or ''} {f.get('first_name_fr') or ''}").replace(" ", "") for f in (fields, found))
        # The code lines have no hyphens, and cut a long name short: the front is the better spelling.
        if coded and (printed == coded or len(coded) > 24 and printed.startswith(coded)):
            for name in ("last_name_fr", "first_name_fr"):
                found.pop(name, None), notes.pop(name, None)
                if checks.get(name) in UNCLEAR:
                    del checks[name]
        reader.merge(fields, checks, "back", dict(found), notes)
        for name, value in found.items():
            if value and fields.get(name) == value and checks.get(name) in UNCLEAR:
                del checks[name]  # read the same on both sides
    return fields, checks


def same_person(one: dict, other: dict) -> bool:
    """Nothing says these are two people."""
    from . import reader
    if one.get("nin") and other.get("nin"):
        return one["nin"] == other["nin"]
    born, too = one.get("birth_date"), other.get("birth_date")
    return not (born and too) or reader.same_presumed(born, too)


def belongs(draft: dict, fields: dict, job: str | None) -> bool:
    """Is the licence just read of the person on this open draft?"""
    now = draft["fields"]
    if "receipt" in draft["sides"] or not same_person(now, fields):
        return False
    return (draft["id"] == job or bool(fields.get("nin")) and now.get("nin") == fields["nin"]
            or bool(fields.get("card_number")) and now.get("licence_number") == fields["card_number"])


def withdraw(draft: dict) -> None:
    """Take back what the licence lent, so it never competes with the ID card."""
    fields, checks = draft["fields"], draft["checks"]
    for k, v in draft.pop("lent", {}).items():
        if fields.get(k) == v:
            del fields[k]
            checks.pop(k, None)
    for k in [k for k, note in checks.items() if note.startswith(SAYS)]:
        del checks[k]


def lend(draft: dict) -> None:
    if not draft.get("licence"):
        return
    from . import reader, typed
    fields, checks, lent = draft["fields"], draft["checks"], {}
    read, notes = together(draft["licence"])
    if read.get("card_number") and fields.get("licence_number") not in (None, "", read["card_number"]):
        for k in OWN:  # a new licence: nothing of the old one stays
            fields.pop(k, None)
            checks.pop(k, None)
    for name in read | notes:
        k, value, note = FIELDS.get(name, name), read.get(name), notes.get(name)
        now = fields.get(k)
        if value in (None, ""):
            if note and now in (None, "") and k not in checks:
                checks[k] = note
        elif k in OWN or now in (None, ""):
            fields[k] = lent[k] = value
            checks.pop(k, None)
            if note:
                checks[k] = note
        elif now == value:
            if checks.get(k) in UNCLEAR:
                del checks[k]
        elif not (k in NOT_COMPARED or "_name_" in k and fold_name(now) == fold_name(value)
                  or k == "birth_date" and reader.same_presumed(now, value)):
            checks[k] = SAYS + typed.shown({k: value}, k)
    draft["lent"] = lent


def remember(fields: dict, known: dict) -> None:
    """The licence saved before, unless another one was just read."""
    if fields.get("licence_number") in (None, "", known.get("licence_number")):
        for k in OWN:
            if known.get(k) and not fields.get(k):
                fields[k] = known[k]
