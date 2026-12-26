import json
import unittest
from hashlib import md5, sha1
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from gamedb.catalog.disc_translations import _reviewed_bases
from gamedb.catalog.playstation import normalize_playstation_genres
from gamedb.catalog.playstation_dat import disc_sets, load_plan, prepare, read_dat
from gamedb.catalog.playstation_supplement import (
    ARTWORK,
    DUCKSTATION,
    _read_serials,
    apply_supplements,
    reviewed_artwork,
    serial_metadata,
)
from gamedb.catalog.playstation_world import (
    merge_games,
    regional_games,
    verified_discs,
    verified_sets,
)
from gamedb.catalog.retail_media import _launchbox_art


def dat_game(root, name, category="Games"):
    game = ET.SubElement(root, "game", name=name)
    ET.SubElement(game, "category").text = category
    for suffix in (".cue", " (Track 01).bin", " (Track 02).bin"):
        member = (name + suffix).encode()
        ET.SubElement(game, "rom", name=member.decode(), size=str(len(member)), sha1=sha1(member).hexdigest(),
                      md5=md5(member).hexdigest())
    return game


class PlaystationWorldTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dat = self.root / "psx.dat"
        self.tree = ET.fromstring("<datafile><header><name>Sony - PlayStation</name></header></datafile>")

    def discs(self, *names, reviews=None):
        for name in names:
            dat_game(self.tree, name)
        ET.ElementTree(self.tree).write(self.dat)
        return read_dat(self.dat, reviews)[0]

    def test_published_genres_share_aliases_across_regional_sources(self):
        catalog = {"games": [{"genres": ["Educational"], "releases": [
            {"source": {"name": "Game-Rave"}, "genre": "Role Playing Game, Platformer"},
            {"source": {"name": "Redump"}, "genre": "Role-playing (RPG); Board /Shogi"},
        ]}, {"releases": [{"source": {"name": "Redump"}}]}]}

        normalize_playstation_genres(catalog)

        game, unclassified = catalog["games"]
        self.assertEqual(game["genres"], ["Board Game", "Education", "Platform", "Role-Playing", "Shogi"])
        self.assertEqual([release["genre"] for release in game["releases"]],
                         ["Platform; Role-Playing", "Board Game; Role-Playing; Shogi"])
        self.assertNotIn("genres", unclassified)
        before = json.dumps(catalog)
        normalize_playstation_genres(catalog)
        self.assertEqual(json.dumps(catalog), before)

    def test_parse_scope_and_preserve_shared_regions(self):
        dat_game(self.tree, "Demo (Japan)", "Demos")
        discs = self.discs("Game (USA)", "Game (USA, Canada)", "Game (Japan, Asia) (En,Ja)",
                           "Game (Europe) (Alt)", "Game (Russia) (Unl)", "Game (Finland)")
        self.assertEqual(len(discs), 2)
        jp, pal = discs.values()
        self.assertEqual((jp["regions"], jp["market"], jp["languages"]), (["JP", "AS"], "JP", ["en", "ja"]))
        self.assertEqual((pal["regions"], pal["market"]), (["FI"], "PAL"))

    def test_numbered_discs_require_all_slots_and_keep_revisions_separate(self):
        discs = self.discs("Game (Japan) (Disc 2) (Claire)", "Game (Japan) (Disc 1) (Leon)",
                           "Game (Japan) (Disc 1) (Rev 1)", "Game (Japan, Asia) (Disc 2) (Rev 1)")
        names = list(discs)
        self.assertEqual(disc_sets(discs.values()), [[names[1], names[0]]])
        self.assertEqual(disc_sets([discs[names[1]]]), [])
        self.assertEqual(disc_sets([discs[names[2]], discs[names[3]]]), [])

    def test_bonus_disc_is_not_required_and_unrelated_singleton_is_held(self):
        dat_game(self.tree, "A (Japan) (Disc 2) (Special Disc)", "Bonus Discs")
        discs = self.discs("A (Japan) (Disc 1)", "B (Japan) (Disc 1)")
        first, other = discs.values()
        self.assertEqual(disc_sets([first]), [[first["name"]]])
        self.assertEqual(disc_sets([other]), [])

    def test_review_exception_requires_pinned_track(self):
        name = "Game (Japan) (Disc 1)"
        reviews = {"standalone": {name + ".zip": {"trackSha1": "0" * 40}}}
        discs = self.discs(name, reviews=reviews)
        self.assertFalse(disc_sets(discs.values()))
        reviews["standalone"][name + ".zip"]["trackSha1"] = discs[name + ".zip"]["track"]["sha1"]
        self.assertEqual(disc_sets(self.discs(reviews=reviews).values()), [[name + ".zip"]])

    def test_missing_cue_or_wrong_system_fails(self):
        game = dat_game(self.tree, "Game (Japan)")
        game.remove(game.find("rom"))
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.discs()
        self.tree.find("header/name").text = "Sony - PlayStation 2"
        with self.assertRaisesRegex(ValueError, "Expected"):
            self.discs()

    def test_incomplete_dat_and_overwriting_sources_are_rejected(self):
        game = dat_game(self.tree, "Game (Japan)")
        del game.findall("rom")[1].attrib["md5"]
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            self.discs()
        original = self.dat.read_bytes()
        with self.assertRaisesRegex(ValueError, "separate output"):
            prepare(self.dat, self.dat, rdb=self.root / "psx.rdb", launchbox=self.root / "Metadata.zip")
        self.assertEqual(self.dat.read_bytes(), original)

    def test_require_verified_cue_and_every_bin_and_unique_archive(self):
        discs = self.discs("Game (Japan)")
        name, = discs
        archive = {"signature": "abc", "regions": ["JP"], "archiveNames": [name], "discs": [{"name": name}]}
        files = [dict(rom.attrib, archive=name, signature="abc", verified=True) for rom in self.tree.iter("rom")]
        plan = {"discs": discs}
        matched, issues = verified_discs(plan, [archive], reversed(files))
        self.assertEqual(list(matched), [name])
        self.assertFalse(issues)
        for rows in (files[1:], files[:-1], files + files[:1], [*files[:2], dict(files[2], sha1="e" * 40)],
                     [dict(files[0], verified=False), *files[1:]], [*files[:2], dict(files[2], size=55)]):
            self.assertFalse(verified_discs(plan, [archive], rows)[0])
        self.assertFalse(verified_discs(plan, [dict(archive, regions=["US"])], files)[0])
        self.assertFalse(verified_discs(plan, [archive, archive], files)[0])

    def test_split_donors_form_only_a_complete_ordered_set(self):
        plan = {"title": "Game", "sets": [["One.zip", "Two.zip"]]}
        entries = {name: ({"signature": name, "archiveNames": [name]}, {"name": name})
                   for name in ["Two.zip", "One.zip"]}
        self.assertFalse(list(verified_sets(plan, {"One.zip": entries["One.zip"]})))
        bundle, = verified_sets(plan, entries)
        self.assertEqual([x["name"] for x in bundle["components"]], plan["sets"][0])
        self.assertEqual([x["number"] for x in bundle["discs"]], [1, 2])
        entries["Two.zip"][0]["archiveNames"].append("Unexpected.zip")
        self.assertFalse(list(verified_sets(plan, entries)))

    def test_offline_plan_and_renamed_release_preserve_us_key_and_do_not_claim_ownership(self):
        discs = self.discs("Kage (Japan) (En,Ja)", "Shadow (Europe)")
        track = discs["Kage (Japan) (En,Ja).zip"]["track"]
        row = {"size": track["size"], "sha1": bytes.fromhex(track["sha1"]), "md5": bytes.fromhex(track["md5"]),
               "serial": b"SLPS-12345-0", "genre": "Puzzle", "description": "STORY:"}
        launchbox = self.root / "Metadata.zip"
        with ZipFile(launchbox, "w") as z:
            z.writestr("Metadata.xml", """<LaunchBox>
                <Game><Name>Shadow</Name><Platform>Sony Playstation</Platform><DatabaseID>12</DatabaseID>
                  <Overview>A puzzle.</Overview></Game>
                <GameAlternateName><AlternateName>Kage</AlternateName><DatabaseID>12</DatabaseID></GameAlternateName>
                <Game><Name>Kage</Name><Platform>Other</Platform><DatabaseID>22</DatabaseID></Game>
                </LaunchBox>""")
        out = self.root / "plan.json"
        with patch("gamedb.rdb.reader.RdbReader.records", return_value=[row]):
            prepare(self.dat, out, rdb=self.dat, launchbox=launchbox)
        plan = load_plan(out)
        games, _, index = regional_games(plan, {})
        us = {"key": "original", "title": "Shadow", "releases": [{"edition": "Shadow", "titles": ["Shadow"]}],
              "aliases": []}
        catalog = {"games": [us]}
        self.assertEqual(merge_games(catalog, games, index, plan["titleIds"]), 1)
        self.assertEqual(len(catalog["games"]), 1)
        self.assertEqual(catalog["games"][0]["key"], "original")
        _, jp, pal = us["releases"]
        self.assertEqual((jp["market"], pal["market"]), ("JP", "PAL"))
        self.assertNotEqual(jp["key"], pal["key"])
        self.assertEqual(jp["status"], "unmatched")
        self.assertNotIn("archives", jp)
        self.assertTrue(jp["englishTagged"])
        self.assertEqual(jp["productCodes"], ["SLPS-12345"])
        self.assertEqual(jp["description"]["text"], "A puzzle.")
        plan["releases"].clear()
        out.write_text(json.dumps(plan))
        with self.assertRaisesRegex(ValueError, "Invalid PlayStation plan"):
            load_plan(out)

    def test_patch_base_must_match_reviewed_region_and_archive(self):
        connection = Mock()
        connection.execute.return_value.mappings.return_value = []
        record = {"market": "JP", "status": "matched", "archives": [
            {"signature": "a", "regions": ["JP", "AS"], "archiveNames": ["A.zip"]}]}
        connection.exec_driver_sql.return_value.scalar_one_or_none.return_value = {
            "games": [{"title": "Game", "releases": [record]}]}
        review = {"discs": [{"archiveName": "A.zip"}]}
        self.assertFalse(_reviewed_bases(connection, "playstation", {"1": review})[0])
        review["market"] = "JP"
        self.assertEqual(_reviewed_bases(connection, "playstation", {"1": review})[0][("A.zip",)], {"a": "Game"})
        record["archives"][0]["regions"] = ["US"]
        self.assertFalse(_reviewed_bases(connection, "playstation", {"1": review})[0])

    def test_serial_supplements_agree_on_title_and_credits_across_discs(self):
        data = {
            "SLPS-00001": {"localizedName": "影 (DISC 1)", "metadata": {
                "releaseDate": "1997-08-08", "genre": "Puzzle", "publisher": "A", "developer": "Studio"}},
            "SLPS-00002": {"localizedName": "影 （ＤＩＳＣ ２）", "metadata": {
                "releaseDate": "1997-08-08", "genre": "Puzzle", "developer": "Unknown"}},
            "SLPS-00003": {"metadata": {"releaseDate": "2000-01-15", "publisher": "Budget"}},
            "SLPS-00004": {"localizedName": "別", "metadata": {"genre": "** DEMO **", "publisher": "Other"}},
        }
        self.assertEqual(serial_metadata("JP", list(reversed(data)), data), {
            "localizedTitle": "影", "genre": "Puzzle", "date": "1997", "developer": "Studio",
        })
        self.assertEqual(serial_metadata("JP", ["SLPS-99999"], data), {})
        self.assertNotIn("localizedTitle", serial_metadata("PAL", data, data))
        data["SLPS-00002"]["localizedName"] = "別"
        self.assertNotIn("localizedTitle", serial_metadata("JP", data, data))

    def test_reject_unpinned_serial_database(self):
        self.dat.write_text("SLPS-00001: {}")
        with self.assertRaisesRegex(ValueError, "Unexpected DuckStation"):
            _read_serials(self.dat)

    def test_reviewed_assets_require_the_same_release_and_identify_shared_screens(self):
        reviews = json.loads(ARTWORK.read_text(encoding="utf-8"))
        for serial, review in reviews["releases"].items():
            item = {**review, "metadata": {"serials": [serial]}}
            images = reviewed_artwork(item, reviews)
            self.assertTrue(images)
            self.assertFalse(reviewed_artwork(dict(item, market="NA"), reviews))
            self.assertFalse(reviewed_artwork(dict(item, title="Other"), reviews))
            self.assertFalse(reviewed_artwork(dict(item, metadata={"serials": []}), reviews))
            for kind, asset in images.items():
                self.assertTrue(asset["url"].startswith("https://"))
                self.assertTrue(asset["source"]["url"].startswith("https://"))
                if item["market"] not in asset["regions"]:
                    self.assertNotEqual(kind, "boxart")
                    self.assertEqual(asset["basis"], "shared-image")
                    self.assertTrue(asset["label"])

    def test_pal_cover_uses_release_territory_before_filename(self):
        release = {"titles": ["Game"], "market": "PAL"}
        images = {1: [(SimpleNamespace(region=region, image_type="Box - Front", file_name=name, crc32=1), "Game")
                      for name, region in [("a.png", "Germany"), ("b.png", "Europe"), ("c.png", "France")]]}

        def covers(regions):
            return [asset["filename"] for _, _, asset in _launchbox_art(
                release, [1], images, country_markets={"DE": "PAL", "FR": "PAL", "EU": "PAL"},
                boxart_regions=regions)]

        self.assertEqual(covers({"FR"}), ["c.png"])
        self.assertEqual(covers({"AU", "EU"}), ["b.png"])
        self.assertEqual(covers({"ES"}), [])
        self.assertEqual(covers(None), ["a.png", "b.png", "c.png"])

    def test_fallbacks_preserve_existing_artwork_identity_and_credit_sources(self):
        item = {"title": "Kage", "market": "JP", "sets": [], "discs": [], "metadata": {
            "serials": ["SLPS-00001"], "developer": "Existing", "releaseyear": 1996,
            "supplement": {"date": "1999", "publisher": "New", "developer": "Other", "localizedTitle": "影"},
            "artwork": {"boxart": {"url": "alternate"}, "title": {"url": "new"}, "snap": {"url": "blocked"}},
        }}
        plan = {"titleIds": {}, "sources": [{"name": "Redump"}, {"name": "Libretro"}, {"name": "LB"}, DUCKSTATION],
                "releases": [item]}
        games, _, index = regional_games(plan, {})
        game, = games
        release, = game["releases"]
        release["artwork"] = {"boxart": {"url": "existing"}}
        game["publisher"] = "Previous"
        game["creditSources"]["publisher"] = {"name": "LB"}
        apply_supplements(games, plan, {"blocked"})
        self.assertEqual(release["artwork"], {"boxart": {"url": "existing"}, "title": {"url": "new"}})
        self.assertEqual((release["date"], release["developer"], release["publisher"]), ("1996", "Existing", "New"))
        self.assertEqual(release["creditSources"]["publisher"], DUCKSTATION)
        self.assertEqual((game["publisher"], game["creditSources"]["publisher"]["name"]), ("Previous", "LB"))
        self.assertEqual(release["titles"], ["Kage", "影"])
        self.assertEqual(release["status"], "unmatched")
        self.assertNotIn("archives", release)
        us = {"key": "original", "title": "Kage", "releases": [{"edition": "Kage", "titles": ["Kage"]}], "aliases": []}
        self.assertEqual(merge_games({"games": [us]}, games, index, {}), 1)
        self.assertEqual(us["aliases"], [{"title": "影", "regions": ["JP"]}])
