import hashlib
import io
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

from app import VERSION, github, server, update
from app.server import App
from test_connect import app, desk  # noqa: F401  the desk door on a free port

SETUP = b"MZ" + bytes(range(256)) * 4000
PLACE = "https://github.com/A7medAmine/bitaqa-desk/releases/download/v99.0.0/BitaqaDesk-Setup-99.0.0.exe"


class Answer(io.BytesIO):
    def __init__(self, data, status=200):
        super().__init__(data)
        self.status = status


def release(version="99.0.0", data=SETUP, **asset):
    name = f"BitaqaDesk-Setup-{version}.exe"
    return {"tag_name": f"v{version}", "body": "What is new", "assets": [
        {"name": "BitaqaFill-Extension-1.8.zip", "size": 1, "digest": "sha256:" + "0" * 64, "browser_download_url": PLACE},
        {"name": name, "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest(), "browser_download_url": PLACE, **asset}]}


@pytest.fixture
def web(monkeypatch):
    """GitHub, pretended. What is asked is kept in web.asked, what it says is chosen by the test."""
    class Web:
        asked, page, file = [], release(), staticmethod(lambda start: Answer(SETUP[start:], 206 if start else 200))

    def ask(url, start=0):
        Web.asked.append((url, start))
        said = Web.page if url == github.LATEST else Web.file(start)
        if isinstance(said, Exception):
            raise said
        return said if isinstance(said, Answer) else Answer(json.dumps(said).encode())
    Web.asked = []
    monkeypatch.setattr(github, "ask", ask)
    monkeypatch.setattr(github, "WAIT", 0)
    return Web


def error(code):
    return urllib.error.HTTPError(github.LATEST, code, "", {}, None)


def test_versions_are_compared_as_numbers():
    assert github.number("v1.10.0") > github.number("1.9.3") > github.number("1.9.2") > github.number("next") == ()
    assert github.number(VERSION)


def test_only_github_is_ever_asked():
    for good in (github.LATEST, PLACE, "https://release-assets.githubusercontent.com/x?y=z"):
        assert github.trusted(good)
    for bad in ("http://github.com/x", "https://github.com.evil.dz/x", "https://evilgithubusercontent.com/", "https://github.com:8443/", "file:///c:/x", "https://a@evil.dz/github.com"):
        assert not github.trusted(bad)
        with pytest.raises(github.Problem):
            github.ask(bad)
        with pytest.raises(github.Problem):
            github.OnlyGitHub().redirect_request(urllib.request.Request(PLACE), None, 302, "", {}, bad)


def test_a_newer_release_is_found_and_downloaded(web, tmp_path):
    assert github.main(["get", str(tmp_path)]) == github.DONE
    new = json.loads((tmp_path / "latest.json").read_text())
    assert (new["version"], new["notes"], new["size"]) == ("99.0.0", "What is new", len(SETUP))
    assert (tmp_path / new["name"]).read_bytes() == SETUP
    github.main(["get", str(tmp_path)])
    assert [u for u, _ in web.asked].count(PLACE) == 1  # not again


@pytest.mark.parametrize("page", [
    {"tag_name": "v99.0.0", "body": None, "assets": []}, release(digest=None), release(digest="md5:1"),
    release(browser_download_url="https://evil.dz/BitaqaDesk-Setup-99.0.0.exe"), {**release(), "tag_name": "nightly"}, error(404)])
def test_a_release_without_a_proven_installer_is_no_update(web, tmp_path, page):
    web.page = page
    assert github.main(["get", str(tmp_path)]) == github.DONE
    assert json.loads((tmp_path / "latest.json").read_text()) == {} and [p.name for p in tmp_path.iterdir()] == ["latest.json"]


def test_a_broken_connection_carries_on_where_it_stopped(web, tmp_path):
    web.file = lambda start: Answer(SETUP[start:start + 300_000], 206 if start else 200)
    assert github.main(["get", str(tmp_path)]) == github.DONE
    assert [s for u, s in web.asked if u == PLACE] == [0, 300_000, 600_000, 900_000]
    assert (tmp_path / "BitaqaDesk-Setup-99.0.0.exe").read_bytes() == SETUP


def test_a_server_that_starts_over_is_understood(web, tmp_path):
    (tmp_path / "BitaqaDesk-Setup-99.0.0.exe.part").write_bytes(b"half of something")
    (tmp_path / "BitaqaDesk-Setup-98.0.0.exe").write_bytes(b"old")
    web.file = lambda start: Answer(SETUP, 200)
    assert github.main(["get", str(tmp_path)]) == github.DONE
    assert (tmp_path / "BitaqaDesk-Setup-99.0.0.exe").read_bytes() == SETUP
    assert not (tmp_path / "BitaqaDesk-Setup-98.0.0.exe").exists()


def test_what_goes_wrong_is_told_apart_and_nothing_bad_is_kept(web, tmp_path):
    web.file = lambda start: Answer(b"x" * (len(SETUP) - start))
    assert github.main(["get", str(tmp_path)]) == github.DAMAGED
    assert [p.name for p in tmp_path.iterdir()] == ["latest.json"]
    web.file = lambda start: OSError("no internet")
    assert github.main(["get", str(tmp_path)]) == github.OFFLINE
    for page, code in ((error(403), github.BUSY), (error(500), github.OFFLINE), (OSError(), github.OFFLINE), ([], github.OFFLINE)):
        web.page = page
        assert github.main(["check", str(tmp_path)]) == code
    assert json.loads((tmp_path / "latest.json").read_text())["version"] == "99.0.0"  # what was known stays known
    assert github.main(["nonsense"]) == github.FAILED


def wait(u):
    for _ in range(200):
        if not u.busy:
            return u.state()
        time.sleep(.01)
    raise AssertionError("still busy")


@pytest.fixture
def ready(web, tmp_path, monkeypatch):
    """An installed Bitaqa Desk with the new version downloaded. ready.did: what happened."""
    u = update.Updater(tmp_path / "update")
    u.did = []
    u.close = lambda: u.did.append("closed")
    monkeypatch.setattr(u, "helper", lambda what: github.main([what, str(u.folder)]))
    monkeypatch.setattr(update, "launch", lambda setup: u.did.append(setup.name))
    u.start("get")
    wait(u)
    return u


def test_the_program_with_the_customers_only_reads_the_folder(ready):
    s = ready.state()
    assert s["installed"] and s["new"] == {"version": "99.0.0", "size": len(SETUP), "notes": "What is new", "ready": True} and s["share"] == 1
    ready.install()
    assert ready.did == ["BitaqaDesk-Setup-99.0.0.exe"]  # and only then, a moment later
    time.sleep(1)
    assert ready.did[1:] == ["closed"]


def test_a_file_changed_after_the_download_is_not_started(ready):
    (ready.folder / "BitaqaDesk-Setup-99.0.0.exe").write_bytes(SETUP[:-1] + b"!")
    with pytest.raises(ValueError):
        ready.install()
    assert ready.did == [] and ready.state()["new"]["ready"] is False


def test_an_installer_that_windows_refuses_leaves_everything_open(ready, monkeypatch):
    def refuse(setup):
        raise PermissionError
    monkeypatch.setattr(update, "launch", refuse)
    with pytest.raises(ValueError):
        ready.install()
    time.sleep(1)
    assert ready.did == []


def test_after_the_update_nothing_is_left_of_it(ready, monkeypatch):
    monkeypatch.setattr(update, "VERSION", "99.0.0")
    u = update.Updater(ready.folder)
    assert u.version is None and u.state()["new"] is None and [p.name for p in u.folder.iterdir()] == ["latest.json"]


def test_a_failure_is_said_in_words(web, tmp_path, monkeypatch):
    u = update.Updater(tmp_path / "none")
    monkeypatch.setattr(u, "helper", lambda what: github.BUSY)
    u.start("check")
    assert wait(u)["error"] == update.WHY[github.BUSY] and u.version is None
    monkeypatch.setattr(u, "helper", lambda what: 1 / 0)
    u.start("check")
    assert wait(u)["error"] == update.FAILED
    with pytest.raises(ValueError):
        u.install()


def test_it_looks_once_a_day_and_not_when_told_not_to(tmp_path, monkeypatch):
    u, asked, turns = update.Updater(tmp_path), [], iter([True, False, True, True])
    monkeypatch.setattr(u, "start", asked.append)

    def sleep(seconds):
        if seconds == 60 * 60:
            u.checked = time.time() - (update.DAY + 5 if len(naps) == 1 else 60 if len(naps) == 2 else 0)
        naps.append(seconds)
        if len(naps) > 4:
            raise StopIteration
    naps = []
    monkeypatch.setattr(update.time, "sleep", sleep)
    with pytest.raises(StopIteration):
        u.watch(lambda: next(turns))
    assert asked == ["check"]


def test_the_page_can_update_but_not_over_scans_that_are_not_saved(app, desk, web, monkeypatch):  # noqa: F811
    app.vault.setup("long-password")
    me = {"Cookie": f"desk={app.sign_in()}", "Origin": f"http://127.0.0.1:{server.DESK}"}
    did = []
    monkeypatch.setattr(app.update, "helper", lambda what: github.main([what, str(app.update.folder)]))
    monkeypatch.setattr(update, "launch", lambda setup: did.append(setup.name))
    assert desk("update")[0] == 403 and desk("update", {"do": "install"}, Origin=me["Origin"])[0] == 403
    assert desk("pair", **me)[1]["update"] is None
    assert desk("update", {"do": "get"}, **me)[0] == 200
    wait(app.update)
    assert desk("pair", **me)[1]["update"] == "99.0.0" and desk("update", **me)[1]["new"]["ready"]
    assert "git pull" in desk("update", {"do": "install"}, **me)[1]["error"]  # this copy is not an installed one
    app.update.close = lambda: did.append("closed")
    app.drafts["a"] = {"id": "a"}
    assert desk("update", {"do": "install"}, **me)[0] == 422 and not did
    app.drafts.clear()
    assert desk("update", {"do": "install"}, **me)[0] == 200 and did == ["BitaqaDesk-Setup-99.0.0.exe"]
    assert desk("update", {"do": "auto", "on": False}, **me)[0] == 200 and desk("update", **me)[1]["auto"] is False
    assert App(app.data).config["check_updates"] is False


def test_watching_a_download_does_not_keep_the_customers_open(app, desk):  # noqa: F811
    app.vault.setup("long-password")
    me = {"Cookie": f"desk={app.sign_in()}"}
    app.last_use = before = time.time() - 60
    assert desk("update", **me)[0] == 200 and app.last_use == before


def test_the_extension_hears_that_its_folder_was_updated(app, desk):  # noqa: F811
    app.vault.setup("long-password")
    there = json.loads((server.EXTENSION / "manifest.json").read_text(encoding="utf-8"))
    assert desk("ext/status", X_Bitaqa_Key=app.config["ext_key"])[1]["extension"] == there["version"]
    assert all((server.EXTENSION / path).is_file() for path in there["icons"].values())


def test_the_updater_starts_alone_and_the_customers_program_stays_offline(tmp_path):
    """The real processes: the helper starts without anything of the desk, and netguard still refuses GitHub."""
    r = subprocess.run([sys.executable, "-c", "import sys, app.github; print([m for m in sys.modules if m in ('app.server', 'app.vault', 'sqlite3')])"],
                       capture_output=True, text=True, cwd=server.ROOT)
    assert r.stdout.strip() == "[]", r.stderr
    code = ("from app import netguard, github; netguard.enable()\n"
            "import socket\ntry: socket.create_connection(('140.82.121.4', 443), 3)\nexcept PermissionError as e: print('refused')")
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=server.ROOT).stdout.strip() == "refused"
