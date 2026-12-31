"""Updates, as seen from the program that holds the customers. It has no internet: github.py looks and downloads, in a
process of its own, and this only reads what that left in the folder.
"""

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import VERSION, github

INSTALLED = getattr(sys, "frozen", False)
DAY = 24 * 60 * 60
WHY = {github.OFFLINE: "GitHub can't be reached. Check the internet, then try again.",
       github.BUSY: "GitHub asks to wait. Try again in an hour.",
       github.DAMAGED: "The download was damaged. Try again.",
       github.FULL: "The download could not be saved. Is the disk full?"}
FAILED = "The update did not work. Try again later."


class Updater:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.busy = ""        # check or get, while github.py works
        self.error = ""
        self.checked = 0.0
        self.latest: dict = {}
        self.close = None     # ends this program. Only the installed one has it, see desktop.py
        self.guard = threading.Lock()
        self.read()

    def read(self) -> None:
        try:
            path = self.folder / "latest.json"
            self.latest, self.checked = json.loads(path.read_text(encoding="utf-8")), path.stat().st_mtime
        except (OSError, ValueError):
            self.latest = {}
        if self.latest and github.number(self.latest["version"]) <= github.number(VERSION):
            self.latest = {}
            for old in self.folder.glob("BitaqaDesk-Setup-*"):  # the one this version was installed with
                try:
                    old.unlink()
                except OSError:
                    pass  # Setup is just closing it

    @property
    def version(self) -> str | None:
        """The newer version there is, if any."""
        return self.latest.get("version")

    def state(self) -> dict:
        new, share = None, 0.0
        if n := self.latest:
            size = lambda name: p.stat().st_size if (p := self.folder / name).exists() else 0
            ready = size(n["name"]) == n["size"]
            share = 1.0 if ready else size(n["name"] + ".part") / n["size"]
            new = {"version": n["version"], "size": n["size"], "notes": n["notes"], "ready": ready and not self.busy}
        return {"version": VERSION, "installed": bool(self.close), "busy": self.busy, "error": self.error,
                "checked": self.checked, "new": new, "share": share}

    def start(self, what: str) -> None:
        """Returns at once; state() tells how it goes."""
        with self.guard:
            if self.busy:
                return
            self.busy, self.error = what, ""
        threading.Thread(target=self.run, args=(what,), daemon=True).start()

    def run(self, what: str) -> None:
        try:
            code = self.helper(what)
            self.error = "" if code == github.DONE else WHY.get(code, FAILED)
            self.read()
        except Exception:
            self.error = FAILED
        finally:
            self.busy = ""

    def helper(self, what: str) -> int:
        me = [sys.executable, "--github"] if INSTALLED else [sys.executable, "-m", "app.github"]
        return subprocess.call([*me, what, str(self.folder)], cwd=None if INSTALLED else Path(__file__).parent.parent,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW)

    def watch(self, wanted, first: float = 20) -> None:
        """Once a day, as long as [wanted]() says so."""
        time.sleep(first)
        while True:
            if wanted() and not self.busy and time.time() - self.checked > DAY:
                self.start("check")
            time.sleep(60 * 60)

    def install(self) -> None:
        """Starts Setup and closes this program. Setup waits for that, replaces it and opens it again."""
        with self.guard:
            if not self.close:
                raise ValueError("This copy runs from its source folder. Update it with git pull.")
            if self.busy or not self.latest:
                raise ValueError("There is nothing to install yet")
            setup = self.folder / self.latest["name"]
            if not github.same(setup, self.latest):
                setup.unlink(missing_ok=True)
                raise ValueError(WHY[github.DAMAGED])
            try:
                launch(setup)
            except OSError:
                raise ValueError("Windows did not let the installer start. Look at the antivirus, or install it by hand from GitHub.") from None
        threading.Timer(.7, self.close).start()  # the page hears "ok" first


def launch(setup: Path) -> None:
    # What PyInstaller sets for its own child programs must not reach Setup, and then the new Bitaqa Desk.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI_", "_MEI"))}
    kernel = ctypes.windll.kernel32
    kernel.SetDllDirectoryW(None)
    try:
        subprocess.Popen([str(setup), "/SILENT", "/NORESTART", "/UPDATE=1"], cwd=setup.parent, env=env, close_fds=True,
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    finally:
        kernel.SetDllDirectoryW(getattr(sys, "_MEIPASS", None))
