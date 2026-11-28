"""Create browser-playable FLAC copies of supported soundtrack formats."""

import os
from pathlib import Path
from shutil import copyfileobj
import subprocess
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import BoundedSemaphore, Lock

from gamedb.vgm.archives import open_vgm_location
from gamedb.vgm.stream_formats import STREAM_RECIPES, vgmstream_formats
from gamedb.vgm.stream_layout import relative_stream_path, stage_stream_companions, stage_stream_recipe


_conversions = BoundedSemaphore(2)
_locks = [Lock() for _ in range(32)]
INPUT_FORMATS = {"ape": "ape", "mpg": "mpeg", "tak": "tak", **dict.fromkeys(("aif", "aiff", "aifc"), "aiff")}


def flac_formats():
    return set(INPUT_FORMATS) | (vgmstream_formats() - STREAM_RECIPES)


def _transcode(source, output, input_format):
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y", "-threads", "1", "-protocol_whitelist", "file",
        "-f", input_format, "-i", str(source), "-map", "0:a:0", "-map_metadata", "-1",
        "-c:a", "flac", "-compression_level", "2", "-threads", "1", "-f", "flac", str(output),
    ], check=True, capture_output=True, timeout=90)


def _decode_stream(root, location, source, wave):
    original = source
    if options := location.get("streamOptions"):
        source = original.with_suffix(".txtp")
        source.write_text(original.name + options + "\n", encoding="ascii")
    try:
        subprocess.run(["vgmstream-cli", "-i", "-o", str(wave), str(source)],
                       check=True, capture_output=True, timeout=90)
    except subprocess.CalledProcessError:
        if original.suffix.lower().lstrip(".") in STREAM_RECIPES or not stage_stream_companions(root, location, original):
            raise
        subprocess.run(["vgmstream-cli", "-i", "-o", str(wave), str(source)],
                       check=True, capture_output=True, timeout=90)


def browser_flac(cache, root, key, location):
    format_name = location["format"]
    if location["kind"] != "track" or format_name not in flac_formats():
        raise ValueError("Unsupported soundtrack format for FLAC playback")
    directory = cache / "soundtrack-flac" / key[:2]
    target = directory / f"{key}-{location['mtime_ns']}.flac"
    with _locks[int(key[:2], 16) % len(_locks)]:
        if target.is_file():
            return target
        directory.mkdir(parents=True, exist_ok=True)
        with _conversions, TemporaryDirectory(dir=directory) as work, NamedTemporaryFile(dir=directory) as output:
            name = (f"track.{format_name}" if location.get("streamOptions") else
                    relative_stream_path(location.get("member_name") or location["name"]).name)
            original = Path(work) / "source" / name
            if extension := location.get("streamExtension"):
                original = original.with_suffix("." + extension)
            original.parent.mkdir()
            if original.suffix.lower().lstrip(".") in STREAM_RECIPES:
                stage_stream_recipe(root, location, original)
            else:
                with open_vgm_location(root, location) as source, original.open("wb") as destination:
                    copyfileobj(source, destination, 1024 * 1024)
            if header := location.get("streamHeader"):
                original.with_name(original.name + ".txth").write_text(header, encoding="ascii")
            if format_name in INPUT_FORMATS:
                _transcode(original, output.name, INPUT_FORMATS[format_name])
            else:
                wave = Path(work) / "decoded.wav"
                _decode_stream(root, location, original, wave)
                _transcode(wave, output.name, "wav")
            if not os.path.getsize(output.name):
                raise ValueError("Soundtrack conversion produced no audio")
            try:
                os.link(output.name, target)
            except FileExistsError:
                pass
    return target
