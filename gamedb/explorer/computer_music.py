"""Serve individual sequences of indexed Amiga modules to the browser."""

from http import HTTPStatus
from tempfile import TemporaryFile
from threading import BoundedSemaphore

from gamedb.explorer.related_media import _serve_file
from gamedb.vgm import uade
from gamedb.vgm.archives import open_vgm_location
from gamedb.vgm.modules import write_subsong

_DECODERS = BoundedSemaphore(2)


def serve_module_subsong(handler, asset, number):
    root = handler.server.vgm_root
    if (not root or not asset or (asset["format"] not in {"mod", "med", "sfx", "okt"} and not uade.eligible(asset))
            or asset.get("archive_format") != "lha" or not asset["source_path"].startswith("UnExotica/Game/")
            or not 1 <= number <= asset.get("subsongs", 1024) or not 0 < asset["size_bytes"] <= 32 * 1024 * 1024):
        return handler.send_error(HTTPStatus.NOT_FOUND)
    with TemporaryFile() as output:
        try:
            with _DECODERS, open_vgm_location(root, asset) as source:
                if asset["format"] in uade.FORMATS:
                    uade.write_subsong(source.read(), asset["format"], number, output)
                else:
                    write_subsong(source.read(), number, output)
        except (OSError, ValueError):
            return handler.send_error(HTTPStatus.NOT_FOUND, "Subtune unavailable")
        size = output.seek(0, 2)
        output.seek(0)
        return _serve_file(handler, f"{asset['key']}-{number}", root, {
            "path": f"subtune-{number}.wav", "revision": asset["mtime_ns"],
            "locations": [{"size_bytes": size, "member_no": 0}],
        }, open_media=lambda *_: output, content_type="audio/wav", cache_control="private, no-store")
