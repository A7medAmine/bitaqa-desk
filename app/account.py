"""Make an e-mail address and a password for a customer who has none. Offline: nothing is created on the internet.

The address is only a proposal. Whether it is still free is known when the account is opened at Gmail, Outlook...
Websites with a sign-up get a password made the same way, another one for each website, kept with what it was opened with.
"""

import re
import secrets
import time
import unicodedata

from . import latin

DOMAINS = ("gmail.com", "outlook.com", "yahoo.com", "hotmail.com")
LONGEST = 30  # Gmail: 6 to 30 letters and digits
SHORTEST_PASSWORD = 8  # Gmail and most sites refuse less
LONGEST_PASSWORD = 200
# Where a mailbox is opened and used. Only there is its own password the right one, and only these ever get it.
_LIVE = ("signup.live.com", "login.live.com", "account.live.com")
MAILBOX_SITES = {"gmail.com": ("accounts.google.com",), "outlook.com": _LIVE, "hotmail.com": _LIVE, "yahoo.com": ("login.yahoo.com",)}
OPENED_WITH = ("username", "email", "phone")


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


def password(person: dict, shortest: int = 0, longest: int = 0) -> str:
    """AhmedBEN@47: the first name, three letters of the last name, then a random number. Easy to tell the customer,
    but also easier to guess than a random one: whoever knows the name has only the number left to find.
    shortest, longest: what the website asks for, 0 when it doesn't say."""
    shortest = max(SHORTEST_PASSWORD, min(shortest, 40))
    if longest and longest < shortest:
        raise ValueError(f"This website takes only {longest} characters. Type a password yourself")
    first, last = _names(person)
    words = [w for w in map(_plain, re.split(r"[\s-]+", first)) if w]  # only the first of several first names
    name, end = (words[0].capitalize(), f"{_plain(last)[:3].upper()}@") if words else (_plain(last).capitalize(), "@")
    start = (name[:longest - len(end) - 2] if longest else name) + end
    digits = max(2, shortest - len(start))
    return start + str(10 ** (digits - 1) + secrets.randbelow(9 * 10 ** (digits - 1)))


def _another(person: dict, shortest: int, longest: int) -> str:
    """One that is not already the password of the mailbox or of another website."""
    taken = {person.get("email_password"), *(a["password"] for a in person.get("accounts") or [])}
    for _ in range(500):
        made = password(person, shortest, longest)
        if made not in taken:
            break
    return made


def on_site(person: dict, site: str, asked: dict) -> tuple[dict, dict]:
    """The customer's password on this website: (what to save with the customer, the answer for the extension).
    asked: password (typed there by a person, it wins), or make (a sign-up form: make one if there is none yet), and
    what the account is opened with. Without these two it is a sign-in form: only a password saved before is given."""
    site = site.lower().removeprefix("www.")
    if not re.fullmatch(r"[a-z0-9_-]+(\.[a-z0-9_-]+)+", site) or len(site) > 253:
        raise ValueError("That is not a website")
    typed, make = asked.get("password") or "", bool(asked.get("make"))
    if not isinstance(typed, str) or len(typed) > LONGEST_PASSWORD:
        raise ValueError("That password is too long to keep")
    mailbox = site in MAILBOX_SITES.get((person.get("email") or "").rpartition("@")[2].lower(), ())
    accounts = person.get("accounts") or []
    old = next((a for a in accounts if a["site"] == site), None)
    now = person.get("email_password") if mailbox else old and old["password"]
    secret = typed or now or (_another(person, int(asked.get("shortest") or 0), int(asked.get("longest") or 0)) if make else None)
    if not secret:
        return {}, {"password": None}
    if mailbox:
        return {"email_password": secret} if secret != now else {}, {"password": secret, "new": not now}
    new = {**(old or {"id": secrets.token_hex(4), "site": site, "at": time.time()}), "password": secret}
    if typed or make:
        new |= {k: str(asked[k]).strip()[:200] for k in OPENED_WITH if asked.get(k)}
    save = {} if new == old else {"accounts": [*(a for a in accounts if a is not old), new]}
    return save, {"password": secret, "new": not old, **{k: new[k] for k in OPENED_WITH if new.get(k)}}
