import logging

import pytest

from app.desktop import NoDetails
from app.server import App

NONCE = "n" * 40


@pytest.fixture
def app(tmp_path):
    return App(tmp_path / "a")


def test_extension_gets_the_key_only_after_a_yes_and_only_once(app):
    code = app.pair(NONCE)["code"]
    assert app.pair(NONCE) == {"code": code}
    app.pairing["answer"] = True
    assert app.pair(NONCE) == {"key": app.config["ext_key"]}
    assert "key" not in app.pair(NONCE)  # asking again starts over


def test_a_yes_is_not_given_to_another_asker(app):
    app.pair(NONCE)
    app.pairing["answer"] = True
    assert "key" not in app.pair("x" * 40)


def test_a_no_is_final(app):
    app.pair(NONCE)
    app.pairing["answer"] = False
    with pytest.raises(ValueError):
        app.pair(NONCE)


def test_backup_moves_to_a_new_pc(app, tmp_path):
    app.vault.setup("long-password")
    app.vault.save({"last_name_fr": "BENALI"})
    new = App(tmp_path / "b")
    new.restore(app.vault.backup())
    assert new.vault.is_setup and new.vault.unlock("long-password")
    assert [p["last_name_fr"] for p in new.vault.people.values()] == ["BENALI"]


def test_restore_never_replaces_customers_and_refuses_other_files(app, tmp_path):
    new = App(tmp_path / "b")
    for junk in (b"hello", b"", b"SQLite format 3\0" + b"\0" * 200):
        with pytest.raises(ValueError):
            new.restore(junk)
    assert not new.vault.is_setup and not (new.data / "restore.tmp").exists()
    app.vault.setup("long-password")
    with pytest.raises(ValueError):
        app.restore(app.vault.backup())


def test_error_log_never_holds_the_text():
    try:
        raise RuntimeError("BENALI 109980172000420015")
    except RuntimeError as e:
        rec = logging.LogRecord("x", logging.ERROR, "f", 1, "secret BENALI", None, (type(e), e, e.__traceback__))
    line = NoDetails().format(rec)
    assert "RuntimeError at test_connect.py" in line and "BENALI" not in line


def test_every_file_the_pages_ask_for_is_there():
    import re
    from app.server import STATIC, WEB
    for name in STATIC:
        assert (WEB / "fonts" / name if name.endswith("woff2") else WEB / name).is_file()
    text = "".join((WEB / f).read_text(encoding="utf-8") for f in ("desk.html", "desk.css", "desk.js", "phone.html"))
    assert set(re.findall(r"(?:/static/|TOKEN/)([\w.]+)", text)) <= set(STATIC)
