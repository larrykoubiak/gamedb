from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from gamedb.catalog.cli import main
from gamedb.catalog.manuals import manual_roots
from gamedb.catalog.retail import RETAIL_PLATFORMS
from gamedb.catalog.translations import TRANSLATION_PLATFORMS, translation_roots
from gamedb.config import PROJECT_ROOT, ProjectEnvironment


@patch.dict(os.environ, {}, clear=True)
class MediaRootTests(unittest.TestCase):
    def test_existing_nas_names_and_grouped_platforms(self):
        os.environ["GAMEDB_MANUAL_ROOT"] = "/books"
        roots = manual_roots()
        self.assertEqual(set(roots), set(RETAIL_PLATFORMS))
        for platform, relative in {
            "snes": "SNES", "pcengine": "PC Engine", "megadrive": "Mega Drive",
            "cdtv": "Commodore CDTV", "dreamcast": "Sega Dreamcast", "gamecube": "GameCube",
            "playstation2": "PlayStation 2", "atari2600": "Second Generation/atari2600",
            "virtualboy": "Second Generation/virtualboy", "gba": "Handhelds/gba",
        }.items():
            self.assertEqual(roots[platform], Path("/books") / relative)

    def test_translation_defaults_and_disc_addons(self):
        base = PROJECT_ROOT / "data/media/translations"
        roots = translation_roots()
        self.assertEqual(set(roots), set(TRANSLATION_PLATFORMS))
        self.assertEqual(roots["snes"], base / "snes")
        self.assertEqual(roots["gba"], base / "handheld/gba")
        self.assertEqual(roots["virtualboy"], base / "virtualboy")
        self.assertEqual(roots["segacd"], base / "megadrive/segacd")
        self.assertEqual(roots["pcecd"], base / "pcengine/pcecd")
        self.assertEqual(roots["neogeocd"], base / "neogeo/neogeocd")

    def test_roots_follow_environment_and_specific_overrides_win(self):
        with TemporaryDirectory() as directory:
            config = Path(directory) / ".env"
            config.write_text("GAMEDB_MANUAL_ROOT=/books\nGAMEDB_TRANSLATION_ROOT=/patches\n"
                              "GAMEDB_HANDHELD_MANUAL_ROOT=/portable\nGAMEDB_SNES_MANUAL_ROOT=/custom\n"
                              "GAMEDB_MEGADRIVE_TRANSLATION_ROOT=/sega\n")
            ProjectEnvironment(config).load()
        self.assertEqual(manual_roots()["gba"], Path("/portable/gba"))
        self.assertEqual(manual_roots()["nes"], Path("/books/NES"))
        self.assertEqual(manual_roots()["snes"], Path("/custom"))
        self.assertEqual(translation_roots()["segacd"], Path("/sega/segacd"))
        self.assertEqual(translation_roots()["gbc"], Path("/patches/handheld/gbc"))
        os.environ["GAMEDB_SEGACD_TRANSLATION_ROOT"] = "/cd"
        self.assertEqual(translation_roots()["segacd"], Path("/cd"))

    def test_sync_and_explorer_share_defaults_and_cli_can_override(self):
        with patch.object(ProjectEnvironment, "load"), redirect_stdout(StringIO()), \
                patch("gamedb.catalog.translations.sync_translations", return_value={}) as sync:
            os.environ["GAMEDB_TRANSLATION_ROOT"] = "/patches"
            main(["sync-handheld-translations", "gba", "--source", "/input"])
            self.assertEqual(sync.call_args.args[1], translation_roots()["gba"])
            main(["sync-segacd-translations", "--source", "/input", "--root", "/custom"])
            self.assertEqual(sync.call_args.args[1], Path("/custom"))
