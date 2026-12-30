"""SDOS system services.

    import sdos
    sdos.uptime()          seconds since SDOS started
    sdos.memory()          {'total', 'used', 'free', 'largest_free'} in bytes
    sdos.processes()       [{'pid', 'parent', 'path', 'args'}, ...]
    sdos.network()         {'driver', 'address', 'netmask', 'gateway', 'dns'} or None
    sdos.clear()           clear the console
    sdos.color(0x1F)       set the console color (background * 16 + text), returns the old one
    sdos.get_key(timeout)  the next key, or None; waits up to timeout seconds (None: forever)

Programs are started with subprocess, for example
    subprocess.run(["user", "list"])
"""
import time as _time
from _sdos import clear, color, get_key as _get_key, memory, network, processes, uptime_ms

__all__ = ["clear", "color", "get_key", "memory", "network", "processes", "uptime", "uptime_ms",
           "KEY_UP", "KEY_DOWN", "KEY_LEFT", "KEY_RIGHT"]
KEY_UP, KEY_DOWN, KEY_LEFT, KEY_RIGHT = "up", "down", "left", "right"
_NAMES = {1: KEY_UP, 2: KEY_DOWN, 3: KEY_LEFT, 4: KEY_RIGHT}


def uptime():
    return uptime_ms() / 1000


def get_key(timeout=0):
    end = None if timeout is None else _time.monotonic() + timeout
    while True:
        key = _get_key()
        if key:
            return _NAMES.get(key) or chr(key)
        if end is not None and _time.monotonic() >= end:
            return None
        _time.sleep(0.01)
