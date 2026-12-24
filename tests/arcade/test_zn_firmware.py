import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from gamedb.arcade.bundle import prepare_manifest, write_bundle
from gamedb.arcade.compatibility import annotate_sources
from gamedb.arcade.resolver import Resolver, install_signature, review_zn_firmware
from tests.arcade.test_arcade import definition, file

SOURCE = "MAME:0.285"
MCU = {
    "name": "78081g503.ic655",
    "size": "8192",
    "region": "upd78081",
    "status": "nodump",
    "offset": "0",
    "optional": "no",
}


class ZnFirmwareTests(unittest.TestCase):
    def test_bundle_includes_real_bios_and_reports_the_omission(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            game = definition(sourcefile="sony/zn.cpp", romof="coh1000c")
            bios = definition(isbios="yes")
            machines = {"sfex": game, "coh1000c": bios}
            files = []
            for idx, name in enumerate(machines, 1):
                path = root / (name + ".zip")
                data = name.encode()
                with zipfile.ZipFile(path, "w") as archive:
                    archive.writestr("data.bin", data)
                    crc = f"{archive.getinfo('data.bin').CRC:08x}"
                digest = hashlib.sha1(data).hexdigest()
                files.append(
                    dict(
                        file(name, digest),
                        size=len(data),
                        path=str(path),
                        crc=crc,
                        package_id=idx,
                    )
                )
                game["rom"].append(
                    {
                        "name": "data.bin",
                        "size": str(len(data)),
                        "sha1": digest,
                        "crc": crc,
                    }
                )
            game["rom"].append(MCU)
            bios["rom"] = game["rom"][1:]
            old = Resolver(machines, files).resolve("sfex")
            plan = Resolver(machines, files, source_key=SOURCE).resolve("sfex")
            self.assertTrue(plan["complete"])
            self.assertEqual(plan["missing"], [])
            self.assertEqual(plan["requirements"], old["requirements"])
            self.assertEqual(plan["assets"], old["assets"])
            signature = install_signature(SOURCE, "sfex", old["requirements"])
            annotate_sources(
                [
                    {
                        "key": SOURCE,
                        "version": "0.285",
                        "emulator": "MAME",
                        "digest": "digest",
                        "definitions": machines,
                        "files": files,
                        "plans": {"sfex": plan},
                    }
                ]
            )
            self.assertEqual(plan["compatibleEmulators"][0]["name"], "MAME")
            source = {"sourceKey": SOURCE, "releaseSignature": signature, "plan": plan}
            manifest = prepare_manifest(source, root)
            self.assertEqual(
                manifest["bundleUrl"], f"/api/v1/releases/{signature}/install-bundle"
            )
            self.assertEqual(
                [x["name"] for x in manifest["omittedOptional"]], [MCU["name"]]
            )
            output = io.BytesIO()
            write_bundle(output, manifest)
            with zipfile.ZipFile(output) as archive:
                report = json.loads(archive.read("gamedb-install.json"))
                self.assertEqual(report["omittedOptional"], manifest["omittedOptional"])
                self.assertEqual(
                    archive.read("roms/coh1000c.zip"),
                    (root / "coh1000c.zip").read_bytes(),
                )
            # A pre-refresh plan can still be served without mutating its stored issues.
            self.assertTrue(prepare_manifest({**source, "plan": old}, root)["complete"])
            self.assertEqual(len(old["missing"]), 1)
            with zipfile.ZipFile(root / "coh1000c.zip", "w") as archive:
                archive.writestr("data.bin", b"changed!")
            for state in ("changed", "absent"):
                with self.subTest(state=state):
                    if state == "absent":
                        (root / "coh1000c.zip").unlink()
                    rejected = prepare_manifest(source, root)
                    self.assertFalse(rejected["complete"])
                    self.assertEqual(
                        rejected["missing"][0]["reason"], "missing_or_changed_file"
                    )
                    self.assertIsNone(rejected["bundleUrl"])
                    self.assertFalse(rejected["compatibleEmulators"])

    def test_only_the_reviewed_mcu_can_be_omitted(self):
        game = definition(sourcefile="sony/taitogn.cpp")
        game["rom"] = [MCU]
        old = Resolver({"game": game}, []).resolve("game")
        self.assertTrue(review_zn_firmware(SOURCE, old)["complete"])
        for key in (None, "MAME:0.286", "FBNeo:1.0.0.02"):
            with self.subTest(source=key):
                self.assertFalse(review_zn_firmware(key, old)["complete"])
        unrelated = {**old, "sourceDriver": "sony/other.cpp"}
        self.assertFalse(review_zn_firmware(SOURCE, unrelated)["complete"])
        for change in (
            {"owner": "device"},
            {"kind": "disk"},
            {"name": "at89c4051"},
            {"region": "audiocpu"},
            {"size": "4096"},
            {"status": "good"},
            {"reason": "missing_inventory"},
            {"reason": "missing_hash"},
            {"sha1": "a" * 40},
            {"crc": "12345678"},
        ):
            with self.subTest(change=change):
                modified = {**old, "missing": [{**old["missing"][0], **change}]}
                self.assertFalse(review_zn_firmware(SOURCE, modified)["complete"])

    def test_unrelated_bootleg_audio_chip_still_blocks_installation(self):
        game = definition(sourcefile="sony/zn.cpp")
        game["rom"] = [
            MCU,
            {
                "name": "at89c4051",
                "status": "nodump",
                "size": "4096",
                "region": "audiocpu",
            },
        ]
        plan = Resolver({"beastrzrb": game}, [], source_key=SOURCE).resolve("beastrzrb")
        self.assertFalse(plan["complete"])
        manifest = prepare_manifest(
            {"sourceKey": SOURCE, "releaseSignature": "c" * 32, "plan": plan},
            Path("/roms"),
        )
        self.assertEqual([x["name"] for x in manifest["missing"]], ["at89c4051"])
        self.assertEqual(
            [x["name"] for x in manifest["omittedOptional"]], [MCU["name"]]
        )
        self.assertIsNone(manifest["bundleUrl"])
        with self.assertRaises(ValueError):
            write_bundle(io.BytesIO(), manifest)
