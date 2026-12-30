"""The address to write for customers of a commune, in Arabic and in French, when they have no other.

Add a line for another commune: its post code in idocr/data/Commune_Of_Algeria.json, then the two texts.
"""

from functools import cache

from idocr.places import communes

TEXTS = {"26039": ("مغراوة العزيزية ولاية المدية", "Maghraoua EL Azizia W.MEDEA")}


@cache
def known() -> dict[int, dict]:
    """{row of the commune in the list: {"address": Arabic, "address_fr": French}}"""
    return {i: dict(zip(("address", "address_fr"), TEXTS[c["post_code"]])) for i, c in enumerate(communes()) if c["post_code"] in TEXTS}


def of(commune: int | None) -> dict:
    return known().get(commune, {})
