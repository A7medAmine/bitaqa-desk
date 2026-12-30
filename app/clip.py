"""Copy a password without leaving it behind: Windows is asked not to keep it in the clipboard history and not to
send it to the person's other devices, and it is removed after a minute if nothing else was copied meanwhile."""

import ctypes
import sys
import threading
import time

KEEP = 60
TEXT, MOVEABLE = 13, 2


def copy(text: str, seconds: float = KEEP) -> bool:
    if sys.platform != "win32":
        return False
    user, kernel = _apis()
    private = [(user.RegisterClipboardFormatW(n), b"\0\0\0\0") for n in
               ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory", "CanUploadToCloudClipboard")]
    if not _open(user):
        return False
    try:
        user.EmptyClipboard()
        done = all(_put(user, kernel, kind, data) for kind, data in private) and _put(user, kernel, TEXT, text.encode("utf-16-le") + b"\0\0")
        if not done:
            user.EmptyClipboard()
            return False
    finally:
        user.CloseClipboard()
    timer = threading.Timer(seconds, _forget, (user.GetClipboardSequenceNumber(),))
    timer.daemon = True
    timer.start()
    return True


def _open(user) -> bool:
    for _ in range(20):  # another program may be looking at it just now
        if user.OpenClipboard(None):
            return True
        time.sleep(.02)
    return False


def _put(user, kernel, kind: int, data: bytes) -> bool:
    handle = kernel.GlobalAlloc(MOVEABLE, len(data))
    place = handle and kernel.GlobalLock(handle)
    if not place:
        return False
    ctypes.memmove(place, data, len(data))
    kernel.GlobalUnlock(handle)
    return bool(user.SetClipboardData(kind, handle))


def _forget(number: int) -> None:
    user, _ = _apis()
    if user.GetClipboardSequenceNumber() == number and _open(user):
        user.EmptyClipboard()
        user.CloseClipboard()


def _apis():
    user, kernel = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    kernel.GlobalAlloc.argtypes, kernel.GlobalAlloc.restype = (ctypes.c_uint, ctypes.c_size_t), ctypes.c_void_p
    kernel.GlobalLock.argtypes, kernel.GlobalLock.restype = (ctypes.c_void_p,), ctypes.c_void_p
    kernel.GlobalUnlock.argtypes = (ctypes.c_void_p,)
    user.OpenClipboard.argtypes = (ctypes.c_void_p,)
    user.SetClipboardData.argtypes, user.SetClipboardData.restype = (ctypes.c_uint, ctypes.c_void_p), ctypes.c_void_p
    user.RegisterClipboardFormatW.argtypes = (ctypes.c_wchar_p,)
    return user, kernel
