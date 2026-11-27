"""Discover the formats handled by the installed vgmstream decoder."""

from functools import cache
import json
import re
from shutil import which
import subprocess


STREAM_RECIPES = frozenset({"txtp", "txth"})


@cache
def vgmstream_formats():
    decoder = which("vgmstream-cli")
    if decoder is None:
        return frozenset()
    try:
        # The CLI's information mode can return 1 after writing valid JSON.
        info = subprocess.run([decoder, "-V"], capture_output=True, timeout=5)
        extensions = json.loads(info.stdout)["extensions"]
        return frozenset(name.lower() for group in ("vgm", "common") for name in extensions[group]
                         if isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_+-]*", name))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return frozenset()
