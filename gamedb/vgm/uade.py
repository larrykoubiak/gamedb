"""Probe and replay verified, self-contained files from the local Amiga library."""

import os
import re
import signal
import subprocess
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory

# Multi-file formats such as TFMX need a separate sample bank. Do not send
# them through a single-file player or let it look up files on the server.
FORMATS = frozenset({
    "abk", "ac1d", "amc", "bd", "bds", "bp", "chan", "cm", "cus", "cust", "dh", "di",
    "dln", "dm2", "dsc", "dsr", "dw", "dz", "fc13", "fw", "gmc", "hip", "hipc", "ims",
    "jcb", "jd", "jo", "jt", "lme", "mc", "md", "mmdc", "mok", "mon", "mug", "mug2",
    "mw", "np2", "np3", "ntp", "p41a", "p4x", "p60", "pha", "pp21", "pru2", "prun", "ps",
    "puma", "pvp", "rh", "rho", "rk", "sa", "sb", "scn", "scr", "sct", "sid2", "sm",
    "snk", "tf", "tp3", "tw", "wb",
})
RATE = 44100
MAX_SECONDS = 240


def executable():
    return Path(os.environ.get("GAMEDB_UADE", "/opt/uade/bin/gamedb-uade")).resolve()


def eligible(track):
    return (track["format"] in FORMATS and not re.search(r"sfx|sound[ _-]?effects", track["name"], re.IGNORECASE)
            and track.get("archive_format") == "lha" and 0 < track["size_bytes"] <= 32 * 1024 * 1024)


def _run(data, fmt, number, output=subprocess.PIPE):
    if fmt not in FORMATS or not 0 < len(data) <= 32 * 1024 * 1024 or not -1024 <= number <= 1024:
        raise ValueError("Invalid Amiga module or selection")
    binary = executable()
    with TemporaryDirectory() as home:
        env = {"HOME": home, "LD_LIBRARY_PATH": str(binary.parent.parent / "lib")}
        # Never pass the original filename, library path or server environment
        # to the emulator. Kill the core too if it stops responding.
        with subprocess.Popen(
            [binary, fmt + ".song", str(len(data)), str(number)], stdin=subprocess.PIPE, stdout=output,
            stderr=subprocess.DEVNULL, env=env, cwd=home, start_new_session=True,
        ) as process:
            try:
                result, _ = process.communicate(data, timeout=20)
            except subprocess.TimeoutExpired as exc:
                os.killpg(process.pid, signal.SIGKILL)
                raise ValueError("Amiga player timed out") from exc
            if process.returncode:
                raise ValueError("Unsupported or silent sequence")
            return result


def selections(default, durations):
    """Keep the original player indices when a module contains empty slots."""
    numbers = [i for i, duration in enumerate(durations, 1) if duration]
    if not numbers:
        raise ValueError("No playable sequences")
    result = {"subsongs": len(numbers), "defaultSubsong": numbers.index(default) + 1 if default in numbers else 1,
              "subsongDurationsMs": [durations[n - 1] for n in numbers], "replay": "uade"}
    if len(numbers) != len(durations):
        result["subsongNumbers"] = numbers
    return result


def module_subsongs(data, fmt):
    count, default = map(int, _run(data, fmt, 0).split())
    if not 1 <= default <= count <= 1024:
        raise ValueError("Unexpected Amiga sequence count")
    durations = []
    for n in range(1, count + 1):
        try:
            frames = int(_run(data, fmt, -n))
            durations.append(round(frames * 1000 / RATE))
        except ValueError:
            durations.append(None)
    return selections(default, durations)


def write_subsong(data, fmt, number, stream):
    """Write PCM directly to the response spool and fill the WAV header after decoding."""
    if not 1 <= number <= 1024:
        raise ValueError("Invalid Amiga sequence")
    stream.seek(44)
    _run(data, fmt, number, stream)
    size = stream.seek(0, 2) - 44
    if not 0 < size <= RATE * 4 * MAX_SECONDS or size % 4:
        raise ValueError("Invalid Amiga audio length")
    stream.seek(0)
    stream.write(pack("<4sI4s4sIHHIIHH4sI", b"RIFF", size + 36, b"WAVE", b"fmt ", 16,
                      1, 2, RATE, RATE * 4, 4, 16, b"data", size))
    stream.seek(0)
