"""Read tracker sequences with the optional system libopenmpt library."""

import ctypes as c
import wave
from contextlib import contextmanager
from ctypes.util import find_library
from functools import cache
from math import isfinite


@cache
def openmpt():
    name = find_library("openmpt")
    if not name:
        return None
    ptr = c.c_void_p
    try:
        lib = c.CDLL(name)
        for method, result, args in (
            ("create_from_memory2", ptr, [ptr, c.c_size_t] + [ptr] * 7),
            ("destroy", None, [ptr]),
            ("get_num_subsongs", c.c_int32, [ptr]),
            ("select_subsong", c.c_int, [ptr, c.c_int32]),
            ("get_duration_seconds", c.c_double, [ptr]),
            ("ctl_set_text", c.c_int, [ptr, c.c_char_p, c.c_char_p]),
            ("read_interleaved_stereo", c.c_size_t, [ptr, c.c_int32, c.c_size_t, c.POINTER(c.c_int16)]),
        ):
            fn = getattr(lib, "openmpt_module_" + method)
            fn.argtypes = args
            fn.restype = result
    except (OSError, AttributeError):
        return None
    return lib


@contextmanager
def _module(data):
    lib = openmpt()
    if not lib:
        raise ValueError("libopenmpt unavailable")
    mod = lib.openmpt_module_create_from_memory2(
        data, len(data), lib.openmpt_log_func_silent, None, lib.openmpt_error_func_ignore, None, None, None, None,
    )
    if not mod:
        raise ValueError("Unsupported module")
    try:
        yield lib, mod
    finally:
        lib.openmpt_module_destroy(mod)


def module_subsongs(data):
    """Report one-based selections. Durations are in milliseconds, including short cues."""
    with _module(data) as (lib, mod):
        count = lib.openmpt_module_get_num_subsongs(mod)
        if not 1 <= count <= 1024:
            raise ValueError("Unexpected module sequence count")
        tags = {"subsongs": count, "defaultSubsong": 1}
        if count > 1:
            durations = []
            for index in range(count):
                if not lib.openmpt_module_select_subsong(mod, index):
                    raise ValueError("Unavailable module sequence")
                seconds = lib.openmpt_module_get_duration_seconds(mod)
                durations.append(round(seconds * 1000) if isfinite(seconds) and seconds > 0 else None)
            tags["subsongDurationsMs"] = durations
        return tags


def write_subsong(data, number, stream):
    """Decode just one sequence from a local module to a temporary browser stream."""
    rate = 44100
    with _module(data) as (lib, mod):
        if not 1 <= number <= lib.openmpt_module_get_num_subsongs(mod):
            raise ValueError("Unknown module sequence")
        if not lib.openmpt_module_select_subsong(mod, number - 1):
            raise ValueError("Unavailable module sequence")
        lib.openmpt_module_ctl_set_text(mod, b"play.at_end", b"stop")
        seconds = lib.openmpt_module_get_duration_seconds(mod)
        if not isfinite(seconds) or not 0 < seconds <= 3600:
            raise ValueError("Unbounded module sequence")
        frames = 16384
        buffer = (c.c_int16 * (frames * 2))()
        # Guard against non-terminating modules even when a duration was reported.
        limit = int((seconds + 2) * rate)
        with wave.open(stream, "wb") as wav:
            wav.setparams((2, 2, rate, 0, "NONE", "not compressed"))
            while count := lib.openmpt_module_read_interleaved_stereo(mod, rate, frames, buffer):
                limit -= count
                if limit < 0:
                    raise ValueError("Module exceeded its reported duration")
                wav.writeframesraw(memoryview(buffer).cast("B")[:count * 4])
            if not wav.getnframes():
                raise ValueError("Empty module sequence")
    stream.seek(0)
