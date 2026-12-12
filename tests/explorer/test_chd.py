import hashlib
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
from threading import Event, Thread
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen
from zipfile import ZIP_STORED, ZipFile

from gamedb.explorer.chd import ChdCache
from gamedb.explorer.server import ExplorerHandler


_SIGNATURE = "b" * 32
_SOFTWARE_KEY = "c" * 32


def _disc_manifest(path, files):
    with ZipFile(path, "w") as archive:
        for name, body in files.items():
            archive.writestr(name, body)
    return {
        "releaseSignature": _SIGNATURE,
        "title": "Game",
        "system": {"manufacturer": "Sony", "name": "PlayStation", "key": "d" * 32},
        "packages": [{
            "_path": path, "archiveName": path.name, "archiveSize": path.stat().st_size,
            "resolvedPath": str(path), "packageSignature": "a" * 32, "mediaSequence": 1,
            "files": [
                {"memberPath": name, "name": Path(name).name, "size": len(body),
                 "sha1": hashlib.sha1(body, usedforsecurity=False).hexdigest()}
                for name, body in files.items()
            ],
        }],
    }


class ChdTests(unittest.TestCase):
    def test_scoped_http_preparation_coalesces_and_serves_resumable_packages(self):
        started = Event()
        finish = Event()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "source.zip"
            manifest = _disc_manifest(path, {
                "disc/Game.cue": b'FILE "Audio Track.bin" BINARY\nTRACK 01 AUDIO\nINDEX 01 00:00:00\n',
                "disc/Audio Track.bin": b"audio track",
                "disc/Game.sbi": b"subchannel",
            })
            original = path.read_bytes()
            cache = ChdCache(root / "cache", executable=sys.executable)

            def convert(image, output):
                started.set()
                if not finish.wait(5):
                    raise TimeoutError("Test did not release the conversion")
                self.assertEqual(image.read_text().splitlines()[0], 'FILE "track-01" BINARY')
                self.assertEqual((image.parent / "track-01").read_bytes(), b"audio track")
                output.write_bytes(b"prepared CHD")

            class QuietHandler(ExplorerHandler):
                def log_message(self, *_):
                    pass

            def install_manifest(signature, *, software_key):
                if signature == _SIGNATURE and software_key == _SOFTWARE_KEY:
                    return manifest
                return None

            server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
            server.rom_root = root
            server.chd_cache = cache
            server.api_key = "test-key"
            server.repository = SimpleNamespace(install_manifest=install_manifest)
            thread = Thread(target=server.serve_forever)
            thread.start()
            origin = f"http://127.0.0.1:{server.server_port}"
            url = f"/api/v1/releases/{_SIGNATURE}/install-manifest?software_key={_SOFTWARE_KEY}"

            def request(path, **headers):
                return urlopen(Request(origin + path, headers={"Authorization": "Bearer test-key", **headers}), timeout=5)

            try:
                with patch.object(cache, "_convert", side_effect=convert) as conversion:
                    with request(url) as response:
                        source = json.load(response)
                    self.assertTrue(source["chdAvailable"])
                    self.assertFalse(started.is_set())
                    self.assertEqual(source["packages"][0]["packageSignature"], "a" * 32)
                    for _ in range(2):
                        with request(url + "&format=chd") as response:
                            self.assertEqual(response.status, 202)
                            self.assertEqual(json.load(response), {"status": "preparing"})
                    self.assertTrue(started.wait(5))
                    finish.set()
                    deadline = monotonic() + 5
                    while True:
                        with request(url + "&format=chd") as response:
                            prepared = json.load(response)
                            if response.status == 200:
                                break
                        self.assertLess(monotonic(), deadline)
                        sleep(0.01)
                    self.assertEqual(prepared["mediaFormat"], "chd")
                    self.assertEqual(prepared["releaseSignature"], _SIGNATURE)
                    package, = prepared["packages"]
                    self.assertEqual(package["mediaSequence"], 1)
                    self.assertNotEqual(package["packageSignature"], "a" * 32)
                    self.assertNotIn("_path", package)
                    with request(package["downloadUrl"]) as response:
                        body = response.read()
                        self.assertEqual(response.headers["Accept-Ranges"], "bytes")
                    with request(package["downloadUrl"], Range="bytes=10-") as response:
                        self.assertEqual(response.status, 206)
                        self.assertEqual(response.read(), body[10:])
                    with ZipFile(BytesIO(body)) as archive:
                        self.assertEqual(archive.getinfo("disc/Game.chd").compress_type, ZIP_STORED)
                        self.assertEqual(archive.read("disc/Game.chd"), b"prepared CHD")
                        self.assertEqual(archive.read("disc/Game.sbi"), b"subchannel")
                    with request(source["packages"][0]["downloadUrl"]) as response:
                        self.assertEqual(response.read(), original)
                    self.assertEqual(path.read_bytes(), original)
                    conversion.assert_called_once()
            finally:
                finish.set()
                server.shutdown()
                server.server_close()
                thread.join()
                cache.close()

    def test_failed_track_validation_leaves_the_original_package_available(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            manifest = _disc_manifest(root / "source.zip", {
                "disc/Game.cue": b'FILE "Missing Track.bin" BINARY\nTRACK 01 AUDIO\nINDEX 01 00:00:00\n',
            })
            cache = ChdCache(root / "cache", executable=sys.executable)
            try:
                with patch.object(cache, "_convert") as conversion, self.assertLogs("gamedb.explorer.chd"):
                    self.assertTrue(cache.prepare(manifest).pending)
                    deadline = monotonic() + 5
                    while cache.prepare(manifest) is not None:
                        self.assertLess(monotonic(), deadline)
                        sleep(0.01)
                conversion.assert_not_called()
                manifest["system"].update(manufacturer="Sega", name="NAOMI")
                self.assertFalse(cache.supports(manifest))
            finally:
                cache.close()

    def test_new_source_hash_builds_a_new_package_and_evicts_the_old_zip(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "source.zip"
            cache = ChdCache(root / "cache", executable=sys.executable)

            def prepare(manifest):
                deadline = monotonic() + 5
                while True:
                    result = cache.prepare(manifest)
                    self.assertIsNotNone(result)
                    if not result.pending:
                        return result.packages[0]
                    self.assertLess(monotonic(), deadline)
                    sleep(0.01)

            try:
                with patch.object(cache, "_convert", side_effect=lambda image, chd: chd.write_bytes(image.read_bytes())):
                    original = _disc_manifest(path, {"Game.iso": b"disc A"})
                    first = prepare(original)
                    cache.max_bytes = first["archiveSize"]
                    updated = _disc_manifest(path, {"Game.iso": b"disc B"})
                    second = prepare(updated)
                self.assertNotEqual(first["packageSignature"], second["packageSignature"])
                self.assertIsNone(cache.open_package(original, first["packageSignature"]))
                self.assertFalse(first["_path"].exists())
                with ZipFile(second["_path"]) as archive:
                    self.assertEqual(archive.read("Game.chd"), b"disc B")
            finally:
                cache.close()
