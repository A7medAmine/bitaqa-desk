"""Stop this program from ever talking to the internet.

Python calls an audit hook before each connection. This one refuses every address
that is not on this PC or the local network. A hook cannot be removed once added,
so it stays on until the program closes. Updates come through another process, see github.py.
"""

import ipaddress
import sys


def is_local(host: str) -> bool:
    if host in ("", "localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        return False  # a name, so it would need an internet lookup
    return ip.is_loopback or ip.is_private or ip.is_link_local


def _hook(event: str, args: tuple) -> None:
    if event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
        address = args[1] if len(args) > 1 else None
        if isinstance(address, tuple) and address and not is_local(str(address[0])):
            raise PermissionError(f"Blocked: Bitaqa Desk never uses the internet ({address[0]})")


def enable() -> None:
    sys.addaudithook(_hook)
