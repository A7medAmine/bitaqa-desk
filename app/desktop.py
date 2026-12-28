"""What Setup.exe installs: the same server without a black window, with an icon next to the clock."""

import ctypes
import logging
import os
import sys
import time
import traceback
import webbrowser

if sys.stdout is None:  # a program without a console has nowhere to print
    sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")


class NoDetails(logging.Formatter):
    """Errors are written to disk, so only where they happened, never the text (it could hold a name)."""

    def format(self, record: logging.LogRecord) -> str:
        where = ""
        if record.exc_info and record.exc_info[0]:
            frames = traceback.extract_tb(record.exc_info[2])
            where = record.exc_info[0].__name__ + " at " + " < ".join(
                f"{os.path.basename(f.filename)}:{f.lineno}" for f in reversed(frames[-6:]))
        return f"{time.strftime('%Y-%m-%d %H:%M:%S')} {record.name} {where or record.levelname}"


def main() -> int:
    if "--selftest" in sys.argv:  # BitaqaDesk.exe --selftest result.txt
        from . import selftest
        with open(sys.argv[sys.argv.index("--selftest") + 1], "w", encoding="utf-8") as out:
            sys.stdout = out
            return selftest.main()

    from . import netguard, server
    netguard.enable()
    kernel = ctypes.windll.kernel32
    kernel.CreateMutexW(None, False, "BitaqaDeskRunning")  # Setup looks for this before updating
    url = f"http://127.0.0.1:{server.DESK}"
    server.DATA.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(server.DATA / "errors.log", encoding="utf-8", delay=True)
    handler.setLevel(logging.ERROR)
    handler.setFormatter(NoDetails())
    logging.getLogger().addHandler(handler)
    try:
        app = server.App(server.DATA)
        server.start(app)
    except OSError:
        webbrowser.open(url)  # already running
        return 0
    if "--quiet" not in sys.argv:
        webbrowser.open(url)

    import pystray
    from PIL import Image
    icon = pystray.Icon("Bitaqa Desk", Image.open(server.ROOT / "web" / "icon.ico"), "Bitaqa Desk", pystray.Menu(
        pystray.MenuItem("Open Bitaqa Desk", lambda: webbrowser.open(url), default=True),
        pystray.MenuItem("Lock", lambda: app.lock()),
        pystray.MenuItem("Close Bitaqa Desk", lambda: icon.stop())))
    icon.run()
    app.lock()
    return 0


def run() -> None:
    try:
        code = main()
    except Exception as e:
        logging.getLogger().exception("Could not start")
        ctypes.windll.user32.MessageBoxW(None, f"Bitaqa Desk could not start.\n\n{type(e).__name__}: {e}", "Bitaqa Desk", 0x10)
        code = 1
    os._exit(code or 0)  # don't wait for phones that are still connected
