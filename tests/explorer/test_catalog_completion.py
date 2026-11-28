import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from gamedb.catalog.manuals import INDEX_NAME, manual_key
from gamedb.catalog.retail import V2_CATALOG_PLATFORMS, published_platforms_sql, retail_tables
from gamedb.catalog.translations import INDEX_NAME as TRANSLATION_INDEX, INDEX_VERSION
from gamedb.explorer.catalog_completion import _catalog_counts, catalog_completion, write_completion_csv


class CatalogCompletionTests(unittest.TestCase):
    def test_counts_each_title_once_and_requires_available_media(self):
        manual_url = "https://example.com/manual.pdf"
        catalog = {"games": [
            {"releases": [
                {"market": "NA", "status": "matched", "artwork": {"boxart": {"url": "box"}},
                 "archives": [{"signature": "verified-base"}], "manuals": [{"url": manual_url}]},
                {"market": "JP", "status": "matched", "artwork": {"boxart": {"url": "box-jp"}},
                 "manuals": [{"url": manual_url}]},
            ], "soundtrackLinks": [{"key": "present"}, {"key": "also-present"}]},
            {"releases": [{"market": "NA", "status": "missing", "translations": [
                {"archiveNames": ["undub.zip"], "installManifestUrl": "/api/v1/releases/undub/install"},
            ]}]},
            {"releases": [{"market": "NA", "status": "missing", "artwork": {"gameplay": {"url": "screen"}},
                           "archives": [{"signature": "verified-base"}],
                           "manuals": [{"url": "https://example.com/missing.pdf"}],
                           "translations": [{"archiveNames": ["unreviewed.zip"]}]}],
             "soundtrackLinks": [{"key": "absent"}],
             "soundtrackSources": [{"url": "https://example.com/pack.7z", "loadUrl": "/related-media/joshw/pack"}]},
        ]}
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            pdf = root / "manual.pdf"
            pdf.write_bytes(b"%PDF-1.4\n")
            stat = pdf.stat()
            (root / INDEX_NAME).write_text(json.dumps({"version": 1, "manuals": {manual_key(manual_url): {
                "path": pdf.name, "size": stat.st_size, "mtime_ns": stat.st_mtime_ns,
            }}}), encoding="utf-8")
            counts, markets = _catalog_counts(catalog, root, {"present", "also-present"}, ())

        self.assertEqual(markets, ["JP", "NA"])
        self.assertEqual(counts, {"platforms": 1, "titles": 3, "originalMatches": 1, "prepatchedOnly": 1,
                                  "roms": 2, "artwork": 2, "boxArt": 1, "manuals": 1, "soundtracks": 1,
                                  "onDemandSoundtracks": 1, "localTranslations": 0, "availableTargetRoms": 0})

    def test_translations_count_local_patches_and_verified_target_versions_independently(self):
        catalog = {"games": [{"releases": [
            {"market": "JP", "status": "matched", "archives": [
                {"signature": "original"}, {"signature": "same-rom"}, {"signature": "other-revision"},
            ]},
            {"market": "NA", "status": "unmatched", "archives": [{"signature": "unmatched"}]},
            {"market": "MVS", "status": "matched", "arcadeSets": [
                {"installSignature": "complete", "complete": True},
                {"installSignature": "incomplete", "complete": False},
            ]},
        ]}]}
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "patches").mkdir()
            records = []
            for index, (signature, base, local) in enumerate((
                ("original", "a" * 40, True), ("same-rom", "a" * 40, True),
                ("unmatched", "b" * 40, True), ("other-revision", "c" * 40, False),
                ("complete", None, True), ("incomplete", None, False),
            )):
                content = b"PATCH\0\0\0\0\1" + bytes((index,)) + b"EOF"
                digest = sha256(content).hexdigest()
                records.append({"key": digest, "sha256": digest, "size": len(content), "format": "ips",
                                "layout": "headerless", "baseSha1": base, "signatures": [signature]})
                if local:
                    (root / "patches" / f"{digest}.ips").write_bytes(content)
            (root / TRANSLATION_INDEX).write_text(json.dumps({"version": INDEX_VERSION, "translations": records}),
                                                 encoding="utf-8")

            counts, _ = _catalog_counts(catalog, None, set(), (root, root))

        self.assertEqual(counts["localTranslations"], 4)
        self.assertEqual(counts["availableTargetRoms"], 3)

    def test_report_groups_published_platforms_and_weights_totals_by_titles(self):
        matched = {"releases": [{"market": "NA", "status": "matched"}]}
        missing = {"releases": [{"market": "NA", "status": "missing"}]}
        snapshots = {"snes": [matched], "virtualboy": [missing] * 3, "lynx": []}
        published_sql = published_platforms_sql(V2_CATALOG_PLATFORMS)
        self.assertNotIn(retail_tables("psvita")[0], published_sql)
        self.assertIn(retail_tables("dsi")[0], published_sql)
        results = {
            published_sql: Mock(scalar_one=Mock(return_value=list(snapshots))),
            "SELECT to_regclass('vgm.asset')": Mock(scalar_one=Mock(return_value=None)),
            **{f"SELECT payload FROM {retail_tables(slug)[0]} WHERE singleton":
               Mock(scalar_one_or_none=Mock(return_value={"games": games})) for slug, games in snapshots.items()},
        }
        connection = Mock()
        connection.exec_driver_sql.side_effect = results.__getitem__
        with patch("gamedb.explorer.catalog_completion.manual_roots", return_value={}), \
             patch("gamedb.explorer.catalog_completion.translation_roots", return_value={}):
            report = catalog_completion(connection)

        self.assertEqual(report["summary"]["coverage"]["roms"], {"titles": 1, "percent": 25.0})
        self.assertEqual(report["summary"]["translations"], {"localTranslations": 0, "availableTargetRoms": 0})
        self.assertEqual([group["type"] for group in report["types"]], ["Home consoles", "Handhelds"])
        systems = report["types"][1]["platforms"]
        self.assertEqual([system["key"] for system in systems], ["lynx", "virtualboy"])
        self.assertIsNone(systems[0]["coverage"]["roms"]["percent"])

        stream = StringIO()
        write_completion_csv(stream, report)
        rows = list(csv.DictReader(StringIO(stream.getvalue())))
        self.assertEqual([(row["Type"], row["Platform"]) for row in rows], [
            ("Home consoles", "Total"), ("Home consoles", "SNES"), ("Handhelds", "Total"),
            ("Handhelds", "Atari Lynx"), ("Handhelds", "Nintendo Virtual Boy"), ("All types", "Total"),
        ])
        self.assertEqual(rows[-1]["ROM completion (%)"], "25.0")
        self.assertEqual(rows[-1]["Local translations"], "0")
        self.assertEqual(rows[-1]["Available target ROMs"], "0")
        self.assertNotIn("Local patches (%)", rows[-1])
