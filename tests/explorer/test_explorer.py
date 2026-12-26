import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from bs4 import BeautifulSoup

from gamedb.catalog.retail import RETAIL_GENERATIONS, RETAIL_PLATFORMS, V2_CATALOG_PLATFORMS
from gamedb.explorer.server import (
    ASSET_DIRECTORY,
    RETAIL_API,
    RETAIL_PAGE,
    _corrections_enabled,
    _database_error,
    _load_project_environment,
    _library_home,
    _resolve_explorer_port,
    _resolve_media_path,
    _resolve_rom_path,
    _byte_range,
    _api_authorized,
    _api_key,
    _request_client,
)
from gamedb.explorer.repository import (
    QUERY_DIRECTORY,
    CatalogRepository,
    SqlTemplate,
    quote_sql_text,
    select_soundtracks,
)


class ExplorerTests(unittest.TestCase):
    def test_home_requires_local_retail_games_or_an_available_archive_fallback(self):
        template = b"""
            <a class="catalog-card" href="/catalog/gba">GBA</a>
            <a class="catalog-card" href="/catalog/3ds">3DS</a>
            <a class="catalog-card" href="/catalog/psvita" data-archive="/archive?system=vita">Vita</a>
            <a class="catalog-card" href="/catalog/lynx" data-archive="/archive?system=lynx">Lynx</a>
            <a class="catalog-card" href="/catalog/gamate" data-archive="/archive?system=gamate">Gamate</a>
        """
        repository = Mock()
        repository.published_retail_platforms.return_value = ["gba", "3ds", "psvita"]
        repository.locally_backed_retail_platforms.return_value = ["gba", "3ds"]
        repository.systems.return_value = [
            {"key": "lynx", "gameCount": 10}, {"key": "vita", "gameCount": 6},
        ]
        html = _library_home(template, repository)
        repository.published_retail_platforms.assert_called_once_with(catalog_only=True)
        for slug in ("gba", "lynx"):
            self.assertIn(f'href="/catalog/{slug}"'.encode(), html)
        for slug in ("3ds", "psvita", "gamate"):
            self.assertNotIn(f'href="/catalog/{slug}"'.encode(), html)

    def test_computer_matrix_keeps_available_libraries_and_family_variants(self):
        template = (ASSET_DIRECTORY / "index.html").read_bytes()
        repository = Mock()
        repository.published_retail_platforms.return_value = []
        repository.locally_backed_retail_platforms.return_value = []
        repository.systems.return_value = [
            {"key": "0ec24f3a4d72d432c66c1cd786d81a77", "gameCount": 3},
            {"key": "7c094c04b72077b307ad97e50caf3782", "gameCount": 0},
            {"key": "7793d4773a67bce9566282adba759799", "gameCount": 7},
        ]
        page = BeautifulSoup(_library_home(template, repository), "html.parser")
        self.assertEqual([img["alt"] for img in page.select(".computer-section a img")], ["Amiga"])
        self.assertEqual([link.get_text(strip=True) for link in page.select(".catalog-family a")], ["MSX2"])
        self.assertEqual([img["alt"] for img in page.select(".catalog-family summary img")], ["MSX"])
        self.assertIsNotNone(page.select_one('a[href="#computers"]'))
        repository.systems.assert_called_once()

        repository.systems.return_value = []
        empty_page = BeautifulSoup(_library_home(template, repository), "html.parser")
        self.assertIsNone(empty_page.select_one(".computer-section"))
        self.assertIsNone(empty_page.select_one('a[href="#computers"]'))

    def test_computer_cards_link_to_published_catalogues_without_rom_packages(self):
        repository = Mock()
        machines = ["amiga", "atarist", "atari8", "pc98", "c64", "x1", "x68000", "ibmpc",
                    "exodos", "exowin9x", "exoscummvm"]
        repository.published_retail_platforms.return_value = machines
        repository.locally_backed_retail_platforms.return_value = []
        repository.systems.return_value = []
        page = BeautifulSoup(_library_home((ASSET_DIRECTORY / "index.html").read_bytes(), repository), "html.parser")
        for platform in machines:
            href = f"/catalog/{platform}"
            self.assertIsNotNone(page.select_one(f'.computer-section a[href="{href}"]'))
            self.assertIsNotNone(RETAIL_PAGE.fullmatch(href))
            self.assertIsNotNone(RETAIL_API.fullmatch(f"/api/{platform}-retail"))
        repository.locally_backed_retail_platforms.assert_called_once_with(set())

    def test_arcade_matrix_combines_boards_per_maker_and_generation_when_published(self):
        template = (ASSET_DIRECTORY / "index.html").read_bytes()
        repository = Mock()
        repository.published_retail_platforms.return_value = []
        repository.locally_backed_retail_platforms.return_value = []
        repository.systems.return_value = []
        page = BeautifulSoup(_library_home(template, repository), "html.parser")
        self.assertIsNone(page.select_one('.arcade-section, a[href="#arcade"]'))
        repository.arcade_summary.assert_not_called()

        repository.published_retail_platforms.return_value = ["arcade"]
        repository.arcade_summary.return_value = {
            "games": 12, "makers": {"sega": "Sega", "pinball": "Pinball"},
            "boards": [
                {"id": "superscaler", "label": "Super Scaler", "maker": "sega", "generation": "advanced", "games": 3},
                {"id": "segasystem32", "label": "System 32", "maker": "sega", "generation": "advanced", "games": 2},
                {"id": "naomi2", "label": "NAOMI 2", "maker": "sega", "generation": "modern", "games": 4},
                {"id": "pinball-8bit", "label": "8-bit", "maker": "pinball", "generation": "8bit", "games": 3},
            ],
        }
        page = BeautifulSoup(_library_home(template, repository), "html.parser")
        repository.locally_backed_retail_platforms.assert_called_with(set())
        self.assertIsNotNone(RETAIL_PAGE.fullmatch("/catalog/arcade"))
        self.assertIsNotNone(RETAIL_API.fullmatch("/api/arcade-retail"))
        self.assertIsNotNone(page.select_one('a[href="#arcade"]'))
        self.assertEqual(page.select_one(".arcade-section .catalog-count").text, "12 titles")
        self.assertEqual(page.select_one(".arcade-machines a")["href"], "/catalog/arcade?maker=pinball")
        self.assertEqual(page.select_one(".arcade-matrix tbody th a")["href"], "/catalog/arcade?maker=sega")
        self.assertEqual(page.select_one(".arcade-matrix thead a")["href"], "/catalog/arcade?generation=advanced")
        scaler, naomi = page.select(".arcade-matrix .catalog-card")
        self.assertEqual(scaler["href"], "/catalog/arcade?maker=sega&generation=advanced")
        self.assertEqual(scaler.small.text, "5")
        self.assertEqual(scaler.strong.text, "Super Scaler")
        self.assertEqual(scaler.sup.text, "+1")
        self.assertIn("Super Scaler, System 32", scaler["title"])
        self.assertEqual(naomi["href"], "/catalog/arcade?maker=sega&generation=modern")
        self.assertEqual(page.select_one(".arcade-matrix tbody th a").text, "Sega")
        self.assertIsNone(page.select_one(".arcade-matrix th img"))
        logo = naomi.select_one(".catalog-card-art img")
        self.assertEqual(logo["src"], "/system-icons/arcade-logo-naomi2.png")
        self.assertEqual(logo["alt"], "NAOMI 2")
        self.assertTrue((ASSET_DIRECTORY / logo["src"].lstrip("/")).is_file())

    def test_pc98_family_keeps_both_archives_before_publication(self):
        repository = Mock()
        repository.published_retail_platforms.return_value = []
        repository.locally_backed_retail_platforms.return_value = []
        repository.systems.return_value = [
            {"key": "48bc0d9055ce3a635f34c59f65294e5f", "gameCount": 1},
            {"key": "e0592bfa9a1697f14011fc7af33bf5ab", "gameCount": 1},
        ]
        page = BeautifulSoup(_library_home((ASSET_DIRECTORY / "index.html").read_bytes(), repository), "html.parser")
        self.assertEqual([link.text for link in page.select('details[data-catalog="pc98"] a')], ["PC-9801", "PC-9821"])

    def test_catalog_matrix_and_routes_follow_the_generation_scope(self):
        page = BeautifulSoup((ASSET_DIRECTORY / "index.html").read_bytes(), "html.parser")
        cards = {card["href"].rsplit("/", 1)[-1]: int(card["data-era"][:-2])
                 for card in page.select('.catalog-card[href^="/catalog/"]')}
        self.assertEqual(RETAIL_GENERATIONS.keys(), RETAIL_PLATFORMS.keys())
        self.assertEqual(cards, {slug: RETAIL_GENERATIONS[slug] for slug in V2_CATALOG_PLATFORMS})
        for slug in ("3ds", "psvita", "analoguepocket", "playdate"):
            self.assertNotIn(slug, cards)
            self.assertIsNone(RETAIL_PAGE.fullmatch(f"/catalog/{slug}"))
            self.assertIsNone(RETAIL_API.fullmatch(f"/api/{slug}-retail"))
        for slug in ("nds", "dsi", "psp"):
            self.assertEqual(cards[slug], 7)
            self.assertIsNotNone(RETAIL_PAGE.fullmatch(f"/catalog/{slug}"))
            self.assertIsNotNone(RETAIL_API.fullmatch(f"/api/{slug}-retail"))

    def test_sql_templates_do_not_reinterpret_tokens_in_bound_literals(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "query.sql"
            path.write_text("SELECT __VALUE__ LIMIT __LIMIT__")
            self.assertEqual(
                SqlTemplate(path).render(value="'__LIMIT__ __UNKNOWN__'", limit=10),
                "SELECT '__LIMIT__ __UNKNOWN__' LIMIT 10",
            )
            with self.assertRaisesRegex(ValueError, "__LIMIT__"):
                SqlTemplate(path).render(value="'text'")

    def test_versioned_api_requires_an_exact_bearer_key(self):
        key = "a" * 43

        self.assertTrue(_api_authorized(f"Bearer {key}", key))
        self.assertTrue(_api_authorized(f"bearer {key}", key))
        self.assertFalse(_api_authorized(None, key))
        self.assertFalse(_api_authorized(f"Bearer {key}x", key))
        self.assertFalse(_api_authorized(f"Basic {key}", key))

    def test_api_key_configuration_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(SystemExit, "at least 32"):
                _api_key()
        with patch.dict(os.environ, {"GAMEDB_API_KEY": "b" * 43}, clear=True):
            self.assertEqual(_api_key(), "b" * 43)

    def test_access_log_accepts_only_a_valid_forwarded_ip(self):
        self.assertEqual(_request_client("203.0.113.8", "172.20.0.1"), "203.0.113.8")
        self.assertEqual(_request_client("bad\nlog", "172.20.0.1"), "172.20.0.1")

    def test_sql_text_escapes_quotes(self):
        self.assertEqual(quote_sql_text("Bob's"), "'Bob''s'")

    def test_title_query_uses_bounded_numeric_paging_and_filter(self):
        query = CatalogRepository("default").titles_sql(
            269, 100, 200, "Final Fantasy III"
        )
        self.assertIn("software.system_id = 269", query)
        self.assertIn("LIMIT 100 OFFSET 200", query)
        self.assertIn("lower('Final Fantasy III')", query)
        self.assertIn("catalog.software_release", query)
        self.assertIn("catalog.software_media", query)
        self.assertIn("'media', items.media", query)

    def test_global_title_search_keeps_paging_aliases_and_platform_context(self):
        query = CatalogRepository("default").titles_sql(None, 50, 100, "Bob's Game")
        self.assertIn("NULL IS NULL OR software.system_id = NULL", query)
        self.assertIn("LIMIT 50 OFFSET 100", query)
        self.assertIn("lower('Bob''s Game')", query)
        self.assertIn("lower(member_title.display_title)", query)
        self.assertIn("'systemId', items.system_id", query)
        self.assertIn("'systemName', items.system_name", query)
        self.assertIn("user_account.username = 'default'", query)

    def test_soundtracks_use_the_preferred_release_and_fixed_archive(self):
        def rip(version, fix="", assets=None):
            return {
                "title": f"Ocarina of Time (v{version}){fix}", "collection": "JoshW",
                "sourceName": f"usf/o/Ocarina of Time (v{version}){fix} (1998)[N64]",
                "assets": assets if assets is not None else [{"name": "Title Theme.miniusf"}],
            }

        original = rip("1.0")
        fixed = rip("1.0", " [fixed]")
        later = rip("1.2")
        later_fixed = rip("1.2", " [fixed]")
        response = {
            "platform": ["Nintendo", "Nintendo 64"], "releaseVersions": [["revision", "2"]],
            "albums": [fixed, later_fixed, original, later],
        }
        client = Mock()
        client.query.side_effect = [True, response]
        repository = CatalogRepository("default", client)
        soundtracks = repository.vgm_soundtracks(42, hide_rom_hacks=True)
        self.assertEqual(soundtracks, [{key: later_fixed[key] for key in ("title", "collection", "assets")}])
        self.assertIn("FROM app.user_preferred_release_without_hacks", client.query.call_args.args[0])
        self.assertIn("account.username = 'default'", client.query.call_args.args[0])

        platform = tuple(response["platform"])
        fallback = select_soundtracks(platform, [("revision", "1")], response["albums"])
        self.assertEqual([album["title"] for album in fallback], [fixed["title"], later_fixed["title"]])
        unavailable = rip("1.2", " [fixed]", assets=[])
        fallback = select_soundtracks(platform, [("revision", "2")], [fixed, unavailable, later])
        self.assertEqual([album["title"] for album in fallback], [later["title"]])

    def test_media_paths_stay_below_the_thumbnail_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            expected = root / "Nintendo%" / "Named_Boxarts" / "A Game.png"

            self.assertEqual(
                _resolve_media_path(
                    root, "Nintendo%25/Named_Boxarts/A%20Game.png"
                ),
                expected,
            )
            with self.assertRaisesRegex(ValueError, "Invalid media path"):
                _resolve_media_path(root, "../outside.png")

    def test_explorer_renders_catalog_artwork(self):
        script = (ASSET_DIRECTORY / "app.js").read_text(encoding="utf-8")

        for kind in ("boxart", "title", "snap", "logo"):
            self.assertIn(f'["{kind}", ', script)
        self.assertIn("/media/", script)

    def test_static_assets_are_packaged_with_the_module(self):
        for name in ("index.html", "home.css", "home.js", "archive.html", "styles.css", "app.js"):
            self.assertTrue((ASSET_DIRECTORY / name).is_file())

    def test_explorer_exposes_correction_without_review_queue(self):
        archive = (ASSET_DIRECTORY / "archive.html").read_text(encoding="utf-8")
        script = (ASSET_DIRECTORY / "app.js").read_text(encoding="utf-8")

        self.assertNotIn('value="confirm"', archive)
        self.assertIn('/app.js?v=', archive)
        self.assertIn('button.textContent = "Correct…"', script)
        self.assertNotIn("identityNeedsReview", script)
        self.assertIn("JSON.parse(body)", script)

    def test_explorer_sql_is_kept_in_reviewable_query_files(self):
        for name in (
            "systems.sql", "titles.sql", "title_releases.sql",
            "software_facts.sql",
            "system_software_facts.sql",
            "install_manifest.sql",
            "catalog_revision.sql",
            "correction_targets.sql", "create_correction.sql",
            "disable_correction.sql",
        ):
            self.assertTrue((QUERY_DIRECTORY / name).is_file())

    def test_repository_rejects_non_numeric_query_bindings(self):
        repository = CatalogRepository("default")
        with self.assertRaisesRegex(ValueError, "system_id must be an integer"):
            repository.titles_sql("269", 100, 0)  # type: ignore[arg-type]

    def test_system_query_targets_preferred_release_view(self):
        query = CatalogRepository("default").systems_sql()
        self.assertIn("app.user_preferred_release", query)
        self.assertIn("user_account.username = 'default'", query)
        self.assertIn("'key', systems.system_key", query)
        self.assertIn("'category', systems.category", query)

    def test_catalog_snapshot_uses_scoring_generation_and_stable_system_key(self):
        repository = CatalogRepository("default")

        revision = repository.catalog_revision_sql()
        titles = repository.titles_sql(269, 100, 0)

        self.assertIn("app.user_score_generation", revision)
        self.assertIn("catalog.listing_generation", revision)
        self.assertIn("catalog.media_generation", revision)
        self.assertNotIn("catalog.software_fact", revision)
        self.assertIn("'default'", revision)
        self.assertIn("preferredReleaseSignature", titles)
        self.assertIn("catalog.release_content_signature", titles)

    def test_release_details_include_scores_packages_and_hashes(self):
        query = CatalogRepository("default").software_releases_sql(267707)
        self.assertIn("score.software_id = 267707", query)
        self.assertIn("catalog.package_content_signature", query)
        self.assertIn("catalog.package_file", query)
        self.assertNotIn("derived.file", query)
        self.assertIn("'sha1', file.sha1_hex", query)
        self.assertIn("score.rank_within_software", query)
        self.assertIn("release_content_signature", query)

    def test_software_facts_include_conflicts_support_and_provenance(self):
        query = CatalogRepository("default").software_facts_sql(267707)

        self.assertIn("fact.software_id = 267707", query)
        self.assertIn("catalog.software_fact_evidence", query)
        self.assertIn("'candidateCount', value_count", query)
        self.assertIn("'matchedContentCount', matched_content_count", query)
        self.assertIn("'sourceDatabases', source_databases", query)

        script = (ASSET_DIRECTORY / "app.js").read_text(encoding="utf-8")
        self.assertIn("renderSoftwareFacts", script)
        self.assertIn("fact.preferredValues", script)
        self.assertIn("preferredValues.has(source.value)", script)
        self.assertIn("/facts`", script)

    def test_launcher_snapshot_receives_software_facts(self):
        query = CatalogRepository("default").system_software_facts_sql(269)

        self.assertIn("software.system_id = 269", query)
        self.assertIn("jsonb_object_agg(software_id::text", query)
        self.assertIn("'sourceDatabases', source_databases", query)

        class SnapshotRepository(CatalogRepository):
            def systems(self, revision=None, hide_rom_hacks=False):
                return [{
                    "id": 269,
                    "key": "a" * 32,
                    "manufacturer": "Nintendo",
                    "name": "SNES",
                    "gameCount": 1,
                }]

            def system_software_facts(self, system_id):
                return {"42": [{"key": "genre", "values": []}]}

        client = Mock()
        client.query.return_value = {"items": [{"softwareId": 42, "title": "Example"}]}
        payload = SnapshotRepository("default", client).system_software("a" * 32, "rev")
        self.assertEqual(
            payload["items"][0]["softwareFacts"],
            [{"key": "genre", "values": []}],
        )

    def test_install_manifest_includes_legacy_and_published_retail_paths(self):
        query = CatalogRepository("default").install_manifest_sql("a" * 32, ("snes",))
        self.assertIn("app.user_preferred_release", query)
        self.assertIn("app.user_rom_hack_fallback", query)
        self.assertIn("app.snes_retail_catalog", query)
        self.assertNotIn("app.nes_retail_catalog", query)
        self.assertIn("catalog.package_file", query)
        self.assertIn("'resolvedPath', package.resolved_path", query)
        self.assertIn("'packageSignature'", query)

    def test_rom_paths_stay_below_configured_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            package = root / "game.zip"
            package.write_bytes(b"zip")
            self.assertEqual(_resolve_rom_path(root, str(package)), package)
            with self.assertRaisesRegex(ValueError, "outside"):
                _resolve_rom_path(root, "/tmp/outside.zip")

    def test_single_byte_ranges_include_open_and_suffix_forms(self):
        self.assertEqual(_byte_range(None, 100), None)
        self.assertEqual(_byte_range("bytes=10-19", 100), (10, 19))
        self.assertEqual(_byte_range("bytes=90-", 100), (90, 99))
        self.assertEqual(_byte_range("bytes=-12", 100), (88, 99))
        with self.assertRaises(ValueError):
            _byte_range("bytes=100-", 100)

    def test_correction_target_search_is_system_scoped(self):
        query = CatalogRepository("default").correction_targets_sql(
            269, 5883, "Final Fantasy"
        )

        self.assertIn("software.system_id = 269", query)
        self.assertIn("software.id <> 5883", query)
        self.assertIn("lower('Final Fantasy')", query)

    def test_correction_requires_content_signatures(self):
        repository = CatalogRepository("default")

        with self.assertRaisesRegex(ValueError, "32-character"):
            repository.create_correction_sql(
                269, "not-a-signature", "separate", None, "test"
            )

    def test_project_env_supplies_missing_postgres_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text(
                "# local settings\nPGHOST=db.example\nPGPORT='9876'\n"
                "GAMEDB_EXPLORER_PORT=8765\nIGNORED=value\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {"PGHOST": "explicit.example"}, clear=True):
                loaded = _load_project_environment(path)
                self.assertEqual(loaded, ("PGPORT", "GAMEDB_EXPLORER_PORT"))
                self.assertEqual(os.environ["PGHOST"], "explicit.example")
                self.assertEqual(os.environ["PGPORT"], "9876")
                self.assertEqual(os.environ["GAMEDB_EXPLORER_PORT"], "8765")
                self.assertNotIn("IGNORED", os.environ)

    def test_explorer_port_uses_environment_unless_cli_overrides_it(self):
        with patch.dict(os.environ, {"GAMEDB_EXPLORER_PORT": "8765"}, clear=True):
            self.assertEqual(_resolve_explorer_port(None), 8765)
            self.assertEqual(_resolve_explorer_port(9000), 9000)

    def test_explorer_port_rejects_invalid_environment_value(self):
        with patch.dict(os.environ, {"GAMEDB_EXPLORER_PORT": "not-a-port"}, clear=True):
            with self.assertRaisesRegex(SystemExit, "must be an integer"):
                _resolve_explorer_port(None)

    def test_corrections_require_explicit_local_enablement(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(_corrections_enabled())
        with patch.dict(os.environ, {"GAMEDB_ENABLE_CORRECTIONS": "1"}, clear=True):
            self.assertTrue(_corrections_enabled())

    def test_database_connection_error_is_actionable(self):
        message = _database_error(
            'psql: error: connection to server on socket "/tmp/.s.PGSQL.5432" failed'
        )
        self.assertIn("project .env", message)


if __name__ == "__main__":
    unittest.main()
