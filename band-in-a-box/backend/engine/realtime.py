"""Ask macOS to treat the calling thread like an audio thread, so notes leave on
time while Logic keeps the processor busy. Does nothing on other systems."""
from __future__ import annotations

import ctypes
import gc
import sys

_TIME_CONSTRAINT_POLICY = 2


class _Policy(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint32) for n in ("period", "computation", "constraint", "preemptible")]


class _Timebase(ctypes.Structure):
    _fields_ = [("numer", ctypes.c_uint32), ("denom", ctypes.c_uint32)]


def go_realtime() -> bool:
    """Up to 3 ms of work in every 10 ms, done within 6. Returns whether it took."""
    gc.collect()
    gc.freeze()                  # what is loaded by now never needs scanning again
    if sys.platform != "darwin":
        return False
    try:
        lib = ctypes.CDLL(None)
        tb = _Timebase()
        lib.mach_timebase_info(ctypes.byref(tb))
        ticks = lambda ms: int(ms * 1e6 * tb.denom / tb.numer)
        policy = _Policy(ticks(10), ticks(3), ticks(6), 1)
        lib.mach_thread_self.restype = ctypes.c_uint32
        return lib.thread_policy_set(lib.mach_thread_self(), _TIME_CONSTRAINT_POLICY, ctypes.byref(policy), 4) == 0
    except (AttributeError, OSError):
        return False
