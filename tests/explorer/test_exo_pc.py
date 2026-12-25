from unittest.mock import Mock

import pytest

from gamedb.explorer import exo_pc
from gamedb.explorer.repository import CatalogRepository


def test_computer_shelf_uses_physical_system_and_revision():
    repository = CatalogRepository("test")
    repository._read_listing = Mock(side_effect=[True, {"revision": ["v1", "assets"], "scopes": {"ibmpc": 180}}, []])
    assert repository.retail_browse("ibmpc") is None
    sql = repository._read_listing.call_args.args[0]
    assert "b.scope_id=180" in sql and "d.system_id=w.system_id" in sql
    assert "description" not in sql
    with pytest.raises(ValueError):
        repository.retail_catalog("ibmpc", game_key="x")


def test_exo_one_pc_title_with_two_sources_and_no_invented_regional_release():
    row = {"work": "a" * 64, "title": "Example", "names": ["Example", "Alias"],
           "media": {"boxart": {"path": "exo/" + "b" * 64 + "/" + "c" * 64}},
           "editions": [{"source": source, "environment": "MS-DOS", "runner": runner, "year": "1994",
                         "label": "Edition", "genre": ["Adventure"], "developer": ["Studio"],
                         "publisher": ["Publisher"], "players": ["1"], "isMod": False, "description": "Notes"}
                        for source, runner in [("MS-DOS", "DOSBox"), ("ScummVM", "ScummVM")]]}
    browse = exo_pc.catalog([row], single=False, browse=True)
    assert browse["summary"]["editions"] == 2 and browse["summary"]["games"] == 1
    game, = browse["games"]
    assert game["genres"] == ["Adventure"] and game["hardware"] == ["MS-DOS"]
    assert game["releases"] == [] and game["collections"] == ["MS-DOS", "ScummVM"]
    assert game["key"] == "a" * 32 and "editions" not in game
    detail = exo_pc.catalog([row], single=True, browse=False)["game"]
    assert len(detail["editions"]) == 2 and detail["gallery"][0] == game["cover"]
    assert detail["description"]["url"] == "/software/exo/" + row["work"]
    with pytest.raises(ValueError, match="Ambiguous"):
        exo_pc.catalog([row, dict(row, work="a" * 32 + "b" * 32)], single=False, browse=True)


@pytest.mark.parametrize("slug,condition", [
    ("exowin9x", "e.source_list='Windows 9x'"),
    ("exodos", "e.source_list='MS-DOS' OR d.environment='MS-DOS'"),
    ("exoscummvm", "e.source_list IN ('ScummVM','ScummVM SVN')"),
])
def test_exo_collection_uses_the_published_shelf_and_its_own_archive(slug, condition):
    repository = CatalogRepository("test")
    key = exo_pc.ARCHIVES[slug]
    snapshot = {"revision": ["v1", "assets"], "scopes": {"ibmpc": 180, key: 900}}
    repository._read_listing = Mock(side_effect=[True, snapshot, [], True, snapshot, []])
    assert repository.retail_browse(slug) is None
    browse = repository._read_listing.call_args.args[0]
    assert "b.scope_id=900" in browse and condition in browse
    assert "d.system_id=w.system_id" not in browse and "description" not in browse
    assert repository._exo_pc_catalog(slug, game_key="b" * 32) is None
    detail = repository._read_listing.call_args.args[0]
    assert condition in detail and "description" in detail and "b" * 32 in detail
    row = {"work": "a" * 64, "title": "Game", "names": [], "media": {},
           "editions": [{"source": "Test", "environment": "DOS", "year": "", "publisher": [],
                         "developer": [], "genre": []}]}
    data = exo_pc.catalog([row], single=False, browse=True, platform=slug)
    assert data["source"]["url"] == "/archive?system=" + key
