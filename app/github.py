"""The only part of Bitaqa Desk that uses the internet: is there a newer version on GitHub, and download it.

It is a program of its own, `BitaqaDesk.exe --github check|get <folder>`, started by update.py. The program that holds
the customers stays cut off from the internet (netguard.py). This one never opens them, and it says nothing about this
PC: GitHub sees the same request as from anyone who looks at the Releases page.
"""

import hashlib
import http.client
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

REPO = "A7medAmine/bitaqa-desk"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
DONE, FAILED, OFFLINE, BUSY, DAMAGED, FULL = 0, 1, 3, 4, 5, 6  # how the program ends, see update.WHY
TRIES, WAIT = 6, 3  # give up after so many times in a row without a single byte, with seconds between them


class Problem(Exception):
    def __init__(self, code: int) -> None:
        self.code = code


def number(version: str) -> tuple[int, ...]:
    """1.10.0 is newer than 1.9.0. Anything that is not a plain version is older than everything."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version)
    return tuple(map(int, m.groups())) if m else ()


def trusted(url: str) -> bool:
    u = urlsplit(url)
    return u.scheme == "https" and u.port in (None, 443) and \
        (u.hostname in ("github.com", "api.github.com") or (u.hostname or "").endswith(".githubusercontent.com"))


class OnlyGitHub(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not trusted(newurl):
            raise Problem(DAMAGED)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def ask(url: str, start: int = 0):
    """Opens an address of GitHub, from byte [start] on."""
    import certifi
    if not trusted(url):
        raise Problem(DAMAGED)
    tls = ssl.create_default_context()  # what Windows trusts, for an antivirus that looks inside
    tls.load_verify_locations(certifi.where())  # and the usual list: a new Windows only fetches its own when a browser asks
    web = urllib.request.build_opener(urllib.request.HTTPSHandler(context=tls), OnlyGitHub)
    headers = {"User-Agent": "BitaqaDesk", **({"Range": f"bytes={start}-"} if start else {})}
    return web.open(urllib.request.Request(url, headers=headers), timeout=30)


def check(folder: Path) -> dict:
    """Writes latest.json: the newest release, or nothing when there is none that can be installed."""
    new = {}
    try:
        with ask(LATEST) as r:
            j = json.load(r)
        version = ".".join(map(str, number(j["tag_name"])))
        name = f"BitaqaDesk-Setup-{version}.exe"
        for a in j["assets"] if version else ():
            digest = (a.get("digest") or "").removeprefix("sha256:")
            if a["name"] == name and re.fullmatch("[0-9a-f]{64}", digest) and trusted(a["browser_download_url"]):
                new = {"version": version, "name": name, "size": int(a["size"]), "sha256": digest,
                       "url": a["browser_download_url"], "notes": (j.get("body") or "").strip()[:4000]}
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):  # GitHub answers 60 times an hour for one address, and an address may be shared
            raise Problem(BUSY) from None
        if e.code != 404:
            raise Problem(OFFLINE) from None
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        raise Problem(OFFLINE) from None
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "latest.tmp").write_text(json.dumps(new), encoding="utf-8")
    os.replace(folder / "latest.tmp", folder / "latest.json")
    return new


def same(path: Path, new: dict) -> bool:
    if not path.is_file() or path.stat().st_size != new["size"]:
        return False
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == new["sha256"]


def get(folder: Path) -> None:
    """Downloads the installer. A broken connection carries on where it stopped, also after a restart."""
    if not (new := check(folder)):
        return
    done, part = folder / new["name"], folder / (new["name"] + ".part")
    for old in folder.glob("BitaqaDesk-Setup-*"):
        if old not in (done, part):
            old.unlink(missing_ok=True)
    if same(done, new):
        return
    misses, have = 0, part.stat().st_size if part.exists() else 0
    while have < new["size"]:
        try:
            with ask(new["url"], have) as r, part.open("ab") as f:
                if have and r.status != 206:  # from the beginning again
                    f.truncate(0)
                while piece := r.read(1 << 18):
                    try:
                        f.write(piece)
                    except OSError:
                        raise Problem(FULL) from None
        except (OSError, http.client.HTTPException):
            pass
        before, have = have, part.stat().st_size if part.exists() else 0
        misses = 0 if have > before else misses + 1
        if misses >= TRIES:
            raise Problem(OFFLINE)
        if have < new["size"]:
            time.sleep(WAIT)
    if not same(part, new):
        part.unlink()
        raise Problem(DAMAGED)
    os.replace(part, done)


def main(args: list[str]) -> int:
    try:
        {"check": check, "get": get}[args[0]](Path(args[1]))
        return DONE
    except Problem as e:
        return e.code
    except Exception:
        return FAILED


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
