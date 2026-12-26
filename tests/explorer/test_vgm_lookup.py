import os
from unittest.mock import Mock

import pytest

from gamedb.catalog.retail import COMPUTER_CATALOGS, RETAIL_PLATFORMS, retail_tables
from gamedb.database import create_database_engine
from gamedb.explorer.related_media import scope_retail_soundtracks
from gamedb.explorer.repository import CatalogRepository, _table_presence_sql
from gamedb.explorer.server import VGM_ASSET

KEY = "a" * 64


def test_catalog_track_urls_preserve_playback_options_and_legacy_links():
    url = f"/related-media/vgm/{KEY}"
    scoped = f"/related-media/vgm/amiga/{KEY}"
    track = {"url": url, "subsongUrls": [url + "?subsong=2", url + "?subsong=5"]}
    converted = {"url": url, "playbackUrl": url + "?audio=flac"}
    other = {"url": "/disc/audio", "playbackUrl": None}
    for _ in range(2):
        scope_retail_soundtracks([{"assets": [track, converted, other]}], "amiga")
    assert track["url"] == converted["url"] == scoped
    assert track["subsongUrls"] == [scoped + "?subsong=2", scoped + "?subsong=5"]
    assert converted["playbackUrl"] == scoped + "?audio=flac"
    assert other == {"url": "/disc/audio", "playbackUrl": None}
    assert VGM_ASSET.fullmatch(scoped).groups() == ("amiga", KEY)
    assert VGM_ASSET.fullmatch(url).groups() == (None, KEY)
    assert not VGM_ASSET.fullmatch(f"/related-media/vgm/unknown/{KEY}")


@pytest.mark.parametrize("platform", ["atarist", "amiga", "snes"])
def test_retail_track_checks_only_the_publishing_catalog(platform):
    client = Mock()
    client.query.side_effect = [[True], {"name": "Example"}]
    assert CatalogRepository("test", client).vgm_asset(KEY, platform=platform) == {"name": "Example"}
    discovery, lookup = [call.args[0] for call in client.query.call_args_list]
    table = retail_tables(platform)[2]
    assert discovery.count("_retail_soundtrack") == lookup.count("_retail_soundtrack") == 1
    assert table in discovery and table in lookup
    assert "soundtrack.target_key IS NOT NULL" not in lookup
    assert "retail.soundtrack_key = soundtrack.key" in lookup


@pytest.mark.parametrize("presence", [None, [False]])
def test_missing_vgm_index_or_unpublished_catalog_cannot_serve_a_track(presence):
    client = Mock()
    client.query.return_value = presence
    assert CatalogRepository("test", client).vgm_asset(KEY, platform="atarist") is None
    client.query.assert_called_once()


def test_legacy_track_checks_all_published_tables_without_variadic_arguments():
    platforms = (*RETAIL_PLATFORMS, *COMPUTER_CATALOGS)
    client = Mock()
    client.query.side_effect = [[p in {"atarist", "snes"} for p in platforms], None]
    assert CatalogRepository("test", client).vgm_asset(KEY) is None
    discovery, lookup = [call.args[0] for call in client.query.call_args_list]
    assert discovery.count("_retail_soundtrack") == len(platforms)
    assert "jsonb_build_array(" not in discovery
    assert "soundtrack.target_key IS NOT NULL" in lookup
    assert lookup.count("_retail_soundtrack") == 2
    assert "app.atarist_retail_soundtrack" in lookup and "app.snes_retail_soundtrack" in lookup


@pytest.mark.skipif(os.environ.get("GAMEDB_TEST_POSTGRES") != "1", reason="requires PostgreSQL")
def test_postgres_preserves_more_than_a_hundred_catalog_flags_in_order():
    engine = create_database_engine()
    try:
        repository = CatalogRepository("test", listing_engine=engine)
        tables = ["pg_catalog.pg_class", "pg_catalog.missing_gamedb_table"] * 75
        assert repository._read_listing("SELECT " + _table_presence_sql(tables)) == [True, False] * 75
    finally:
        engine.dispose()
