"""Make an e-mail address and a password for a customer who has none. Offline: nothing is created on the internet.

The address is only a proposal. Whether it is still free is known when the account is opened at Gmail, Outlook...
"""

import re
import secrets
import unicodedata

from . import latin

DOMAINS = ("gmail.com", "outlook.com", "yahoo.com", "hotmail.com")
LONGEST = 30  # Gmail: 6 to 30 letters and digits
SHORTEST_PASSWORD = 8  # Gmail and most sites refuse less


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).lower()
    return re.sub(r"[^a-z0-9]", "", text)


def _names(person: dict) -> tuple[str, str]:
    """First and last name in Latin letters; from the Arabic ones when there are no others."""
    first, last = (person.get(k + "_fr") or latin.to_latin(person.get(k + "_ar") or "") for k in ("first_name", "last_name"))
    if not (_plain(first) or _plain(last)):
        raise ValueError("Write the customer's name first")
    return first, last


def address(person: dict, turn: int = 0, domain: str = DOMAINS[0], taken=()) -> str:
    """ahmedbenali98@gmail.com. Another proposal for every turn: name and birth year first, then with a random number.
    No dots: Gmail ignores them, so the same name with a dot is the same mailbox."""
    if domain not in DOMAINS:
        raise ValueError("Choose one of the e-mail services in the list")
    first, last = map(_plain, _names(person))
    year = (person.get("birth_date") or "")[:4]
    year = year if re.fullmatch(r"\d{4}", year) else ""
    short = year[2:]
    ways = [first + last + short, last + first + short, first[:1] + last + year, first + last + year]
    ways = list(dict.fromkeys(w for w in ways if len(w) >= 6)) if year else []
    used = {t.lower().replace(".", "") for t in taken if t}
    for n in range(turn, turn + 200):
        name = ways[n] if n < len(ways) else first + last + str(secrets.randbelow(900) + 100)
        if len(name) > LONGEST:  # a very long name: the first letter of the first name is enough
            digits = re.search(r"\d*$", name)[0]
            name = (first[:1] + last)[:LONGEST - len(digits)] + digits
        found = f"{name.ljust(6, '0')}@{domain}"
        if found.replace(".", "") not in used:
            return found
    raise ValueError("No free address found, write one by hand")


def both(person: dict, turn: int = 0, domain: str = DOMAINS[0], taken=()) -> dict:
    return {"email": address(person, turn, domain, taken), "email_password": password(person)}


def password(person: dict) -> str:
    """AhmedBEN@47: the first name, three letters of the last name, then a random number. Easy to tell the customer,
    but also easier to guess than a random one: whoever knows the name has only the number left to find."""
    first, last = _names(person)
    words = [w for w in map(_plain, re.split(r"[\s-]+", first)) if w]  # only the first of several first names
    start = f"{words[0].capitalize()}{_plain(last)[:3].upper()}@" if words else f"{_plain(last).capitalize()}@"
    digits = max(2, SHORTEST_PASSWORD - len(start))
    return start + str(10 ** (digits - 1) + secrets.randbelow(9 * 10 ** (digits - 1)))
