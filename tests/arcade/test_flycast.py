from hashlib import sha1
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zipfile import ZipFile

from gamedb.arcade.flycast import flycast_disc, flycast_manifest
from gamedb.explorer.server import ExplorerHandler


_SIGNATURE = "b" * 32


def _source(root, product, suffix, system="NAOMI"):
    name = f"disc/Game.{suffix}"
    if suffix == "gdi":
        descriptor = b'3\n1 0 4 2352 track01.bin 0\n2 450 0 2352 track02.raw 0\n3 45000 4 2352 "Data Track.bin" 0\n'
    else:
        descriptor = b'REM HIGH-DENSITY AREA\nFILE "Data Track.bin" BINARY\n TRACK 03 MODE1/2352\n INDEX 01 00:00:00\n'
    header = bytearray(2352)
    header[16:48] = b"SEGA SEGAKATANA SEGA ENTERPRISES"
    header[80:90] = product.encode().ljust(10)
    files = {name: descriptor, "disc/Data Track.bin": header}
    path = root / f"{product}.{suffix}.zip"
    with ZipFile(path, "w") as archive:
        for member, body in files.items():
            archive.writestr(member, body)
    return {
        "releaseSignature": _SIGNATURE,
        "title": "Catalogue title",
        "system": {"manufacturer": "Sega", "name": system, "key": "c" * 32},
        "packages": [{
            "_path": path, "archiveName": path.name, "resolvedPath": str(path), "packageSignature": "a" * 32,
            "files": [
                {"memberPath": name, "size": len(body), "sha1": sha1(body, usedforsecurity=False).hexdigest()}
                for name, body in files.items()
            ],
        }],
    }


class FlycastTests(unittest.TestCase):
    def test_disc_header_selects_the_exact_revision_from_gdi_or_cue(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for product, suffix, system, expected in (
                ("GDL-0007A", "gdi", "NAOMI", "cvs2mf"),
                ("GDL-0008", "cue", "NAOMI", "cvs2"),
                ("GDS-0024A", "gdi", "NAOMI 2", "vf4evoa"),
                ("GDS-0024C", "gdi", "NAOMI 2", "vf4evo"),
            ):
                with self.subTest(product=product):
                    disc = flycast_disc(_source(root, product, suffix, system))
                    self.assertIsNotNone(disc)
                    self.assertEqual(disc.shortname, expected)
            self.assertIsNone(flycast_disc(_source(root, "GDS-0023C", "cue")))

    def test_opt_in_manifest_and_bundle_keep_the_catalogue_identity(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = _source(root, "GDL-0007A", "gdi")

            def asset(kind, name, body, members=()):
                path = root / Path(name).name
                path.write_bytes(body)
                return {"kind": kind, "installPath": name, "_path": path, "size": len(body), "requiredMembers": members}

            pic = asset("rom", "roms/cvs2.zip", b"parent ROM archive", [{"size": 0x4000, "crc": "e7bb621d"}])
            disk = asset("disk", "roms/cvs2mf/gdl-0007a.chd", b"original MAME CHD")
            bios = asset("rom", "roms/naomigd.zip", b"NAOMI BIOS archive", [{"size": 0x200000, "crc": "d4895685"}])
            arcade = {
                "schemaVersion": 2, "kind": "arcade", "complete": True, "releaseSignature": "d" * 32,
                "shortname": "cvs2mf", "launchPath": "roms/cvs2mf.zip", "preferredCore": "mame_libretro.so",
                "packages": [{"kind": "launch", "installPath": "roms/cvs2mf.zip"}, pic, disk, bios],
            }
            self.assertIsNone(flycast_manifest(source, {**arcade, "packages": arcade["packages"][1:]}, flycast_disc(source)))

            class QuietHandler(ExplorerHandler):
                def log_message(self, *_):
                    pass

            server = ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
            server.api_key = "test-key"
            server.rom_root = root
            server.repository = SimpleNamespace(
                install_manifest=lambda signature, **_: source if signature == _SIGNATURE else None,
                mame_install_manifest=lambda shortname: arcade if shortname == "cvs2mf" else None,
            )
            worker = Thread(target=server.serve_forever)
            worker.start()
            try:
                origin = f"http://127.0.0.1:{server.server_port}"

                def request(path):
                    return urlopen(Request(origin + path, headers={"Authorization": "Bearer test-key"}), timeout=5)

                with patch("gamedb.explorer.server.prepare_manifest", side_effect=lambda manifest, _: manifest):
                    with request(f"/api/v1/releases/{_SIGNATURE}/install-manifest?emulator=flycast") as response:
                        manifest = json.load(response)
                    self.assertEqual(manifest["releaseSignature"], _SIGNATURE)
                    self.assertEqual(manifest["title"], source["title"])
                    self.assertEqual(manifest["preferredCore"], "flycast_libretro.so")
                    self.assertEqual(manifest["machineSignature"], "d" * 32)
                    self.assertEqual(manifest["systemDirectory"], "system")
                    with request(manifest["bundleUrl"]) as response, ZipFile(BytesIO(response.read())) as bundle:
                        self.assertEqual(json.loads(bundle.read("gamedb-install.json")), manifest)
                        self.assertEqual(bundle.read("roms/cvs2mf/gdl-0007a.chd"), b"original MAME CHD")
                        self.assertEqual(bundle.read("system/dc/naomi.zip"), b"NAOMI BIOS archive")
                with self.assertRaises(HTTPError) as error:
                    request(f"/api/v1/releases/{'e' * 32}/install-manifest?emulator=flycast")
                self.assertEqual(error.exception.code, 404)
                error.exception.close()
            finally:
                server.shutdown()
                server.server_close()
                worker.join()
