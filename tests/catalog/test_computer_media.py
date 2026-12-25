import gzip
import json
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread

import pytest
from PIL import UnidentifiedImageError

from gamedb.catalog import atarimania, computer_media
from gamedb.catalog.computer_artwork import (
    image_path,
    inspect_image,
    local_image,
    pending,
    primary_images,
    store_image,
)
from gamedb.catalog.computer_cache import page_path, page_targets
from gamedb.catalog.computer_media import assemble, prepare_media
from gamedb.catalog.computer_metadata import image_url, parse_page
from gamedb.catalog.computer_music import _sndh_tags, link_music
from gamedb.catalog.computer_publication import catalog
from gamedb.catalog.computers import _key, refine_st_roster
from gamedb.catalog.hall_of_light import SITE
from gamedb.config import PROJECT_ROOT
from gamedb.vgm import modules
from gamedb.vgm.inventory import AMIGA, AMIGA_CD32, ST, Soundtrack
from scripts import computer_media_review

HOL_URL = f"{SITE}/games/view/the-clue"
ST_URL = f"{atarimania.SITE}/games/atari-st-games-example-77"
ST_BOX = f"{atarimania.SITE}/st/boxes/hi_res/game_d7.jpg?v=12"
ST_SCREEN = f"{atarimania.SITE}/st/screens/game.gif?v=11"


def _field(key, value):
    return f"<div><div><label>{key}</label></div><div>{value}</div></div>"


def _version(number, model, country, licence="Commercial", unreleased="No"):
    fields = {"Name": "Clou!, Der", "Year": "1994", "Country": country, "Type": "Full Price",
              "Licence": licence, "Publisher": "neo", "Languages": "German"}
    data = "".join(f"<label>{key}</label><div>{value}</div>" for key, value in fields.items())
    return f"""
        <div class="version_list" id="version_list_{number}">
          <div class="version_header_hardware"><h3><span>{model}</span></h3></div>
          <div class="content_version_info">
            {_field("Unreleased", unreleased)}{_field("Players", "Max 1, Sim 1")}
          </div>
          <div class="content_credits">{_field('Audio', '<a>Composer</a>')}</div>
          <div class="release_list_item" id="release_list_{number}1">{data}</div>
        </div>"""


def _hol(*versions):
    return f"""
    <link rel="canonical" href="{HOL_URL}">
    <div id="game_title"><h1>Clue!, The / Clou!, Der</h1></div>
    <div id="content_general_info">{_field("HOL ID", "123")}{_field("Year", "1994")}</div>
    <div id="content_genre">{_field('Category', '<a>Adventure</a>')}</div>
    <div id="content_versions">{''.join(versions)}</div>
    <div id="dbs_screens"><a href="/screen/1-100/11_screen0.png?v=10"></a></div>
    <div id="screenshot_list">
      <a href="/screen/1-100/11_screen0.png?v=10"></a>
      <a href="/screen/1-100/12_screen1.png?v=30"></a>
      <a href="/screen/1-100/11_screen1.png?v=20"></a>
      <a data-footer="Room $CD" href="/screen/1-100/11_screen2.png?v=21"></a>
    </div>
    <div id="scan_box_list">
      <a data-footer="German release (front)" href="/box/1-100/11_box0.jpg?v=23"></a>
      <a data-footer="German release (back)" href="/box/1-100/11_box1.jpg?v=24"></a>
      <a data-footer="CD32" href="/box/1-100/11_box2.jpg?v=25"></a>
      <a href="https://outside.test/box/1-100/11_box3.jpg?v=26"></a>
    </div>
    <div id="scan_disk_list"><a href="/disk/1-100/11_disk0.jpg?v=27"></a></div>
    <div id="conversions"><a href="/screen/1-100/11_screen9.png"></a></div>
    """.encode()


def _st_html():
    gallery = {"items": [
        {"thumb": "1", "main": ST_SCREEN, "alt": "Example — screenshot 1"},
        {"thumb": "2", "main": "preview", "full": ST_BOX, "alt": "Example — Disk 1"},
        {"thumb": "3", "main": ST_BOX.replace("d7", "i"), "alt": "Example — Instructions page 1"},
        {"thumb": "4", "main": "https://example.test/st/screens/other.gif", "alt": "Another"},
    ]}
    payload = json.dumps(gallery, separators=(",", ":"), ensure_ascii=False)
    scripts = "".join(f"<script>self.__next_f.push({json.dumps([1, chunk], separators=(',', ':'))})</script>"
                      for chunk in (payload[:38], payload[38:]))
    return f"""
        <link rel="canonical" href="{ST_URL}">
        <main><h1>Example</h1><dl class="spec-grid">
        <dt>Genre</dt><dd><a>Adventure</a></dd>
        <dt>Country</dt><dd><img alt="USA"></dd>
        <dt>Musician(s)</dt><dd><a>Berry, Simon</a></dd>
        <dt>Controls</dt><dd><a>Mouse</a> / <a>Joystick</a></dd>
        <dt>Developer</dt><dd><a>[unknown]</a></dd>
        <dt>Dump</dt><dd>Download</dd>
        <dt>License</dt><dd>Commercial</dd>
        </dl></main>{scripts}
    """.encode()


def _roster():
    work = _key("amiga", "hall-of-light", "the-clue")
    return {
        "platform": "amiga",
        "hallOfLight": {"games": [
            {"slug": "the-clue", "url": HOL_URL, "formatReview": False, "titleDisplay": "CLUE!, THE",
             "titles": ["Clue!, The"], "workKey": work},
            {"slug": "other", "url": "ignored", "formatReview": True},
        ]},
        "software": [{"key": "de", "workKey": work, "region": "Germany", "title": "Der Clou!",
                      "year": "1994", "publisher": "", "aliases": [], "hallOfLightSlug": "the-clue",
                      "editions": [{"source": "mame"}]}],
    }


def _cache(tmp_path, *versions):
    page = page_path(tmp_path, "amiga", "the-clue")
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_bytes(gzip.compress(_hol(*versions)))


def test_hol_details_keep_only_separate_released_commercial_floppy_versions():
    data = _hol(_version(11, "ECS / OCS", "Germany"), _version(12, "CD32", "France"),
                _version(13, "CDTV", "France"), _version(14, "AGA / AmigaCD", "France"),
                _version(15, "OCS", "Italy", "PD/Freeware"), _version(16, "AGA", "Poland", unreleased="Yes"))
    game = parse_page("amiga", HOL_URL, data)
    version, = game["versions"]
    assert version["chipsets"] == ["OCS", "ECS"]
    assert version["credits"]["Audio"] == ["Composer"]
    assert game["genre"]["Category"] == ["Adventure"]
    assert [i["kind"] for i in game["artwork"]] == ["screen", "screen", "screen", "box", "box", "disk"]
    assert [(i["kind"], i["ordinal"]) for i in primary_images(game["artwork"])] == [
        ("screen", 1), ("screen", 2), ("box", 1),
    ]
    blank_heading = data.replace(b"Clue!, The / Clou!, Der", b"")
    assert parse_page("amiga", HOL_URL, blank_heading)["title"] == "Clou!, Der"
    disk = game["artwork"][-1]
    assert list(primary_images([disk])) == [disk]


def test_hol_regions_join_existing_and_split_explicit_countries_only(tmp_path):
    roster = _roster()
    assert dict(page_targets(roster)) == {"the-clue": HOL_URL}
    assert assemble(roster, tmp_path)["pending"] == ["the-clue"]
    _cache(tmp_path, _version(11, "ECS / OCS", "Austria, Germany"), _version(13, "AGA", "Germany"),
           _version(14, "AGA", "Worldwide"), _version(12, "CD32", "Spain"))
    doc = assemble(roster, tmp_path)
    assert doc["summary"]["additionalRegions"] == 1
    assert doc["summary"]["artwork"]["selected"] == 3
    game, = doc["software"]
    by_region = {r["region"]: r for r in game["releases"]}
    assert set(by_region) == {"Austria", "Germany"}
    assert by_region["Germany"]["key"] == "de"
    assert by_region["Germany"]["publisher"] == "neo"
    assert by_region["Germany"]["versionIds"] == ["11", "13"]
    assert by_region["Austria"]["key"] == _key("amiga", "hall-of-light", "the-clue", "Austria")
    assert doc == assemble(roster, tmp_path)
    assert roster["software"][0]["aliases"] == []


def test_computer_publication_groups_editions_and_omits_private_inventory(tmp_path):
    _cache(tmp_path, _version(11, "ECS / OCS", "Austria, Germany"), _version(12, "AGA", "Germany"))
    report = assemble(_roster(), tmp_path)
    with pytest.raises(ValueError, match="Finish collecting"):
        catalog(report)
    report["summary"]["artwork"]["pending"] = 0
    track = {"key": "a" * 64, "format": "mod", "name": "mod.title", "source_path": "private/file.lha",
             "subsongs": 2, "defaultSubsong": 1, "subsongDurationsMs": [2000, 1000]}
    report["software"][0]["soundtrackLinks"] = [{
        "key": "b" * 64, "title": "The Clue", "collection": "UnExotica", "formats": {"mod": 1},
        "sourceEvidence": {"composer": "Example"}, "basis": "private", "tracks": [track],
    }]
    report["heldGames"] = [{"key": "held"}]
    data = catalog(report)
    assert "private" not in json.dumps(data)
    game, = data["games"]
    assert sorted(game["hardware"]) == ["AGA", "ECS", "OCS"]
    assert game["multipleSubtunes"] and len(game["editions"]) == 2
    assert {r["market"] for r in game["releases"]} == {"Austria", "Germany"}
    asset, = game["soundtrackLinks"][0]["assets"]
    assert asset["subsongUrls"] == [f"/related-media/vgm/{track['key']}?subsong={n}" for n in (1, 2)]
    report["software"][0]["releases"] = []
    report["summary"]["regionalReleases"] = 0
    assert catalog(report)["games"][0]["releases"] == []


def test_hol_worldwide_is_only_a_broad_market_when_no_specific_one_exists(tmp_path):
    roster = _roster()
    roster["software"].clear()
    _cache(tmp_path, _version(11, "OCS", "Worldwide"))
    entry, = assemble(roster, tmp_path)["software"][0]["releases"]
    assert entry["region"] == "Worldwide" and entry["broadMarket"]
    _cache(tmp_path, _version(11, "OCS", ""))
    assert not assemble(roster, tmp_path)["software"][0]["releases"]


def test_atarimania_fields_and_embedded_galleries():
    data = parse_page("atarist", ST_URL, _st_html())
    assert data["fields"]["Country"] == ["USA"]
    assert data["fields"]["Controls"] == ["Mouse", "Joystick"]
    assert "Dump" not in data["fields"] and "Developer" not in data["fields"]
    assert [i["url"] for i in data["artwork"]] == [ST_SCREEN, ST_BOX]
    assert [i["kind"] for i in data["artwork"]] == ["screen", "package"]
    single = parse_page("atarist", ST_URL, _st_html().replace(b"Disk 1", b"Disk"))
    assert single["artwork"] == data["artwork"]
    cartridge = parse_page("atarist", ST_URL, _st_html().replace(b"Disk 1", b"Cartridge 1"))
    assert cartridge["artwork"][1]["caption"] == "Cartridge 1"
    with pytest.raises(ValueError, match="canonical"):
        parse_page("atarist", ST_URL + "-wrong", _st_html())
    with pytest.raises(ValueError, match="license"):
        parse_page("atarist", ST_URL, _st_html().replace(b"Commercial", b"Freeware"))


def test_st_edition_links_exclude_compilations_and_recommendations():
    sections = b"""
      <section><h2>OTHER VERSIONS WITH THE SAME TITLE (1)</h2>
        <a href="/games/atari-st-games-example-78">Example</a></section>
      <section><h2>OTHER VERSIONS WITH A DIFFERENT TITLE</h2>
        <a href="/games/atari-st-games-example-79">Exemple</a></section>
      <section><h2>COMPILATION</h2><a href="/games/atari-st-games-pack-80">Pack</a></section>
    """
    page = parse_page("atarist", ST_URL, _st_html().replace(b"</main>", sections + b"</main>"))
    assert page["otherVersions"] == ["78"]
    assert page["otherTitles"] == ["79"]


def _edition(record, title, region):
    return {"record": record, "title": title, "publisher": "Publisher", "genre": "Adventure", "year": "1991",
            "distribution": "Commercial", "source": "listing", "regions": [region], "qualifiers": [],
            "alternateTitles": [], "cloneOf": None}


def test_st_detail_grouping_keeps_versions_and_distinct_homonyms():
    rows = {r: _edition(r, title, "Europe") for r, title in (
        ("1", "Amberstar 1.01"), ("2", "Amberstar 1.74"), ("3", "Amberstar 2"), ("4", "Amberstar"),
    )}
    pages = {
        "1": {"title": "Amberstar", "fields": {"Version": ["1.01"]}, "otherVersions": ["2"], "otherTitles": ["3"]},
        "2": {"title": "Amberstar", "fields": {"Version": ["1.74"]}, "otherVersions": ["1"]},
        "3": {"title": "Amberstar 2", "fields": {}, "otherTitles": ["1"]},
        "4": {"title": "Amberstar", "fields": {}, "otherVersions": ["1"]},
    }
    works = atarimania.detailed_st_works(rows, pages)
    assert not atarimania.join_local_titles(works, pages)
    assert len(works) == 3
    pair = works["atarimania-st", "1"]
    assert [(e["title"], e["version"]) for e in pair] == [("Amberstar", "1.01"), ("Amberstar", "1.74")]
    assert works["atarimania-st", "3"][0]["title"] == "Amberstar 2"
    assert works["atarimania-st", "4"][0]["record"] == "4"


def test_st_regional_aliases_need_reciprocal_evidence_and_keep_every_release():
    original = _edition("8856", "Captain Blood", "Spain")
    local = _edition("19388", "Arche du Captain Blood (L')", "France")
    draft = {"sources": [], "excluded": [], "software": [{"editions": [original]}, {"editions": [local]}]}
    pages = {"8856": {"title": original["title"], "fields": {}, "otherTitles": ["19388"]}}
    assert refine_st_roster(draft, pages) is draft
    pages["19388"] = {"title": local["title"], "fields": {}}
    with pytest.raises(ValueError, match="Missing Atarimania regional link"):
        refine_st_roster(draft, pages)
    pages["19388"]["otherTitles"] = ["8856"]
    report = refine_st_roster(draft, pages)
    games, releases = computer_media._base(report)
    game, = games.values()
    assert game["title"] == "Captain Blood" and game["names"] == {original["title"], local["title"]}
    assert len(releases) == 2 and {r["region"] for r in game["releases"]} == {"France", "Spain"}
    assert {r["workKey"] for r in game["releases"]} == {game["key"]}


def test_page_and_artwork_safety_and_cache_integrity(tmp_path):
    roster = _roster()
    roster["hallOfLight"]["games"][0]["url"] = "https://example.test/games/view/the-clue"
    with pytest.raises(ValueError, match="Unexpected"):
        list(page_targets(roster))
    for url in ("//example.test/st/screens/other.gif", "/st/screens/game.sndh",
                "https://www.atarimania.com/st/screens/..%2fother.png", "/api/game.jpg"):
        assert image_url("atarist", url) is None
    with pytest.raises(UnidentifiedImageError):
        inspect_image(b"<html>Access denied</html>")
    png = PROJECT_ROOT / "gamedb/explorer/assets/system-icons"
    source = (png / "pixel-atari-st-6605b03c.png").read_bytes()
    path = image_path(tmp_path, "atarist", ST_SCREEN)
    store_image(path, source)
    assert local_image(tmp_path, "atarist", ST_SCREEN)["bytes"] == len(source)
    assert local_image(tmp_path, "atarist", ST_SCREEN.replace("v=11", "v=12"))["bytes"] == len(source)
    path.write_bytes(b"truncated")
    assert local_image(tmp_path, "atarist", ST_SCREEN) is None
    with pytest.raises(ValueError, match="separate"):
        prepare_media("amiga", roster=tmp_path / "r.json", report=tmp_path / "r.json")


def test_missing_screens_are_reported_and_replaced_from_the_same_gallery(tmp_path):
    roster = _roster()
    _cache(tmp_path, _version(11, "OCS", "Germany"))
    url = f"{SITE}/screen/1-100/11_screen0.png?v=10"
    marker = image_path(tmp_path, "amiga", url).with_suffix(".missing")
    marker.parent.mkdir(parents=True)
    marker.write_text(url)
    report = assemble(roster, tmp_path)
    assert report["summary"]["artwork"]["unavailable"] == 1
    items = report["records"]["the-clue"]["artwork"]
    assert items[0]["problem"] == "HTTP 404"
    assert [i["url"] for i in items if i.get("selected")] == [u for _, u in pending(roster, tmp_path)]
    assert items[2]["selected"]
    assert next(pending(roster, tmp_path, retry_missing=True)) == (HOL_URL, url)


def test_st_held_pages_keep_their_artwork_without_creating_software(tmp_path):
    roster = {"platform": "atarist", "software": [], "identityReview": [{"record": "77", "url": ST_URL}]}
    path = page_path(tmp_path, "atarist", "77")
    path.parent.mkdir(parents=True)
    path.write_bytes(gzip.compress(_st_html()))
    report = assemble(roster, tmp_path)
    assert report["software"] == []
    assert report["review"][0]["reason"] == "identityReview"
    assert report["records"]["77"]["artwork"][0]["url"] == ST_SCREEN


def _soundtrack(key, title, *, system=ST, artist="Berry_Simon", year="1987"):
    st = system == ST
    collection = "sndh_lf" if st else "UnExotica"
    return Soundtrack(key, collection, f"{collection}/{artist}/Example", title, system,
                      match_basis="sndh_long_filename" if st else "unexotica_game_notes",
                      source_evidence={"year": year}, assets=[{"key": "asset", "kind": "track",
                      "format": "sndh" if st else "mod", "name": "Example"}])


def test_music_uses_work_keys_and_checks_credits_sndh_tags_and_ambiguous_names(tmp_path):
    tagfile = tmp_path / "tags"
    tagfile.write_bytes(b"SNDHTITLExample\x00COMMSimon Berry\x00YEAR1987\x00HDNS")
    assert _sndh_tags(tagfile) == {"composer": "Simon Berry", "title": "Example", "year": "1987"}
    games = {"a": {"names": ["Example II - Return"], "recordIds": ["1"], "releases": [{"key": "fr"}, {"key": "de"}]},
             "b": {"names": ["Same"], "recordIds": [], "releases": []},
             "c": {"names": ["Same"], "recordIds": [], "releases": []}}
    pages = {"1": {"fields": {"Musician(s)": ["Berry, Simon"], "Year": ["1987"]}}}
    albums = [_soundtrack("first", "Example 2"),
              _soundtrack("wrong", "Example 2 Return", artist="Other_Name"),
              _soundtrack("late", "Example 2 Return", year="2020"), _soundtrack("ambiguous", "Same")]
    stats, review = link_music("atarist", games, albums, pages)
    assert stats["sets"] == 1 and stats["tracks"] == 1 and len(review) == 3
    link, = games["a"]["soundtrackLinks"]
    assert link["key"] == "first" and link["releases"] == ["fr", "de"]
    assert {item["reason"] for item in review} == {"Composer differs", "Year differs", "Ambiguous title"}


def test_sndh_header_subtunes_and_timer_preserve_one_file(tmp_path):
    tagfile = tmp_path / "tags"
    tagfile.write_bytes(b"SNDHTITLExample ##77\0COMMName\0##03\0!#02\0TC50\0FRMS"
                        b"\0\0\0\x64\0\0\0\x32\0\0\0\0HDNS")
    track = {}
    assert _sndh_tags(tagfile, track)["title"] == "Example ##77"
    assert track == {"subsongs": 3, "defaultSubsong": 2, "subsongDurationsMs": [2000, 1000, None]}
    tagfile.write_bytes(b"SNDH##03\0!#09\0TC50\0FRMS\0\0\0\x64HDNS")
    damaged = {}
    _sndh_tags(tagfile, damaged)
    assert damaged == {"subsongs": 3, "defaultSubsong": 1}
    tagfile.write_bytes(b"SNDHTITLExample\0HDNS##33")
    single = {}
    _sndh_tags(tagfile, single)
    assert single == {"subsongs": 1, "defaultSubsong": 1}


def test_amiga_subtunes_and_instrument_companions_are_not_extra_tracks():
    games = {"a": {"names": ["Example"], "recordIds": [], "releases": []}}
    album = _soundtrack("first", "Example", system=AMIGA)
    track, = album.assets
    track.update(member_name="Game/mod.title", subsongs=11, defaultSubsong=1)
    album.assets.append({**track, "key": "extra", "member_name": "Game/mod.title.nt"})
    stats, _ = link_music("amiga", games, [album], {})
    assert stats["tracks"] == 1
    assert stats["subtunesByFormat"] == {"mod": {"files": 1, "multiple": 1, "subtunes": 11}}
    assert games["a"]["soundtrackLinks"][0]["tracks"][0]["subsongs"] == 11


def test_amiga_keeps_game_modules_separate_from_cd_and_review_sets():
    games = {"game": {"names": ["Example"], "recordIds": ["other"], "releases": []}}
    albums = [_soundtrack("original", "Example", system=AMIGA),
              _soundtrack("cd", "Example", system=AMIGA_CD32),
              _soundtrack("pending", "Example", system=AMIGA)]
    albums[-1].review_only = True
    stats, _ = link_music("amiga", games, albums, {})
    assert stats["formats"] == {"mod": 1}
    assert [link["key"] for link in games["game"]["soundtrackLinks"]] == ["original"]


def test_amiga_music_resolves_same_name_using_hol_publisher_and_composer():
    games = {"a": {"names": ["Arena", "Arena (Psygnosis)"], "recordIds": ["1"], "releases": []},
             "b": {"names": ["Arena (Defcom)"], "recordIds": ["2"], "releases": []}}
    pages = {"1": {"year": "1986", "versions": [{"credits": {}, "releases": [{"Publisher": "Psygnosis"}]}]},
             "2": {"year": "1992", "versions": [{"credits": {"Audio": ["Daniel Pudenz"]},
                                                 "releases": [{"Publisher": "Defcom"}]}]}}
    album = _soundtrack("arena", "Arena", system=AMIGA, artist="Pudenz_Daniel", year="1992")
    album.source_evidence["publisher"] = "Defcom"
    stats, review = link_music("amiga", games, [album], pages)
    assert stats["sets"] == 1 and not review
    assert "soundtrackLinks" not in games["a"]
    assert games["b"]["soundtrackLinks"][0]["basis"] == "title_and_composer"


def test_st_music_requires_corroboration_and_handles_abbreviations_with_agreeing_year():
    games = {"a": {"names": ["Game"], "recordIds": ["1"], "releases": []}}
    pages = {"1": {"fields": {"Musician(s)": ["Denman, Christopher"], "Year": ["1991"]}}}
    album = _soundtrack("album", "Game", artist="Denman_Chris", year="1991")
    stats, review = link_music("atarist", games, [album], {})
    assert stats["titles"] == 0 and review[0]["reason"] == "No year or composer confirmation"
    stats, review = link_music("atarist", games, [album], pages)
    assert stats["titles"] == 1 and not review
    assert games["a"]["soundtrackLinks"][0]["basis"] == "title_year_and_abbreviated_credit"


def test_review_player_only_indexes_matched_tracks_in_their_source_collections(tmp_path):
    sndh = {"key": "a" * 64, "format": "sndh", "source_path": "sndh_lf/Game.sndh",
            "member_no": 0, "size_bytes": 100}
    mod = {"key": "b" * 64, "format": "mod", "source_path": "UnExotica/Game/Example.lha",
           "member_no": 1, "archive_format": "lha", "size_bytes": 50, "subsongs": 11}
    wrong = {**sndh, "key": "c" * 64, "source_path": "sndh_lf/../Game.sndh"}
    for platform, tracks in (("amiga", [mod, sndh]), ("atarist", [sndh, wrong, mod])):
        doc = {"software": [{"soundtrackLinks": [{"tracks": tracks}]}],
               "heldGames": [{"soundtrackLinks": [{"tracks": [{**sndh, "key": "d" * 64}]}]}]}
        (tmp_path / f"{platform}-media.json").write_text(json.dumps(doc))
    assert computer_media_review.playback_index(tmp_path) == {sndh["key"]: sndh, mod["key"]: mod}


def test_local_review_serves_only_html_and_cached_artwork(tmp_path, monkeypatch):
    directory = tmp_path / "logs/computer-retail"
    directory.mkdir(parents=True)
    monkeypatch.setattr(computer_media_review, "DIRECTORY", directory)
    (directory / "computer-media.html").write_text("<title>Computer library</title>")
    (directory / "amiga-media.json").write_text("{}")
    picture = image_path(tmp_path / "media/cache/computer-retail/details", "atarist", ST_SCREEN)
    picture.parent.mkdir(parents=True)
    picture.write_bytes(b"fixture")
    with ThreadingHTTPServer(("127.0.0.1", 0), computer_media_review.ReviewHandler) as server:
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        worker.start()
        try:
            def get(path, **headers):
                client = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                try:
                    client.request("GET", path, headers=headers)
                    reply = client.getresponse()
                    return reply.status, reply.read()
                finally:
                    client.close()

            assert get("/") == (200, b"<title>Computer library</title>")
            assert get("/" + picture.relative_to(tmp_path).as_posix()) == (200, b"fixture")
            assert get("/amiga-media.json")[0] == 404
            assert get("/media/../../logs/computer-retail/amiga-media.json")[0] == 404
            assert get("/", Host="unrelated.invalid")[0] == 403
            source = tmp_path / "sndh_lf/Example.sndh"
            source.parent.mkdir()
            source.write_bytes(b"fixture")
            server.vgm_root = tmp_path
            server.player_files = {}
            key = "a" * 64
            track = {"key": key, "format": "sndh", "member_no": 0, "source_path": "sndh_lf/Example.sndh",
                     "size_bytes": 7, "mtime_ns": source.stat().st_mtime_ns, "subsongs": 2}
            server.tracks = {key: track}
            endpoint = f"/tracks/{key}"
            assert get(endpoint) == (200, b"fixture")
            assert get(endpoint, **{"Sec-Fetch-Site": "cross-site"})[0] == 404
            assert get(endpoint + "/1.wav")[0] == 404
            track["format"] = "mod"
            assert get(endpoint + "/0.wav")[0] == 404
            assert get(endpoint + "/3.wav")[0] == 404

            def decode(body, number, stream):
                assert body == b"fixture" and number == 2
                stream.write(b"selected")

            monkeypatch.setattr(modules, "write_subsong", decode)
            assert get(endpoint + "/2.wav", Range="bytes=1-3") == (206, b"ele")
            source.write_bytes(b"changed content")
            assert get(endpoint)[0] == 404
            assert get(endpoint + "/2.wav")[0] == 404
        finally:
            server.shutdown()
            worker.join()


def test_st_articles_tags_and_songs_with_similar_names():
    games = {"tale": {"names": ["Prehistoric Tale (A)"], "recordIds": ["1"], "releases": []},
             "different": {"names": ["A Prehistoric Tale II"], "recordIds": ["1"], "releases": []}}
    pages = {"1": {"fields": {"Year": ["1991"], "Musician(s)": ["Hippel, Jochen"]}}}
    score = _soundtrack("madmax", "A Prehistoric Tale", artist="Mad_Max", year="1991")
    score.source_name = "sndh_lf/Mad_Max/Games/A_Prehistoric_Tale"
    score.source_evidence.update(title=score.title, composer="Mad Max")
    score.assets[0].update(subsongs=15)
    variant = _soundtrack("sid", "A Prehistoric Tale", artist="Mad_Max", year="1991")
    variant.source_name = "sndh_lf/Mad_Max/Games/SID/A_Prehistoric_Tale"
    shortened = _soundtrack("tag", "A Prehistoric Tal", artist="Mad_Max", year="1991")
    shortened.source_evidence["title"] = "A Prehistoric Tale"
    stats, review = link_music("atarist", games, [score, variant, shortened], pages)
    assert stats["titles"] == 1
    assert [a["key"] for a in games["tale"]["soundtrackLinks"]] == ["madmax", "tag"]
    assert review[0]["reason"] == "Alternate arrangement"
    assert stats["subtunesByFormat"]["sndh"]["subtunes"] == 15


def test_publish_verified_amiga_music_and_preserve_player_slots(tmp_path):
    from gamedb.vgm import uade

    _cache(tmp_path, _version(11, "ECS / OCS", "Germany"))
    report = assemble(_roster(), tmp_path)
    report["summary"]["artwork"]["pending"] = 0
    track = {"key": "e" * 64, "format": "dw", "name": "dw.Example", "size_bytes": 100, "archive_format": "lha"}
    album = {"key": "f" * 64, "title": "Example", "collection": "UnExotica", "sourceEvidence": {},
             "sourceName": "UnExotica/Game/Whittaker_David/Example", "tracks": [track]}
    report["software"][0]["soundtrackLinks"] = [album]
    assert catalog(report)["summary"]["gamesWithMusic"] == 0
    track.update(uade.selections(3, [3000, None, 1000]))
    album["tracks"].append(dict(track, name="dw.sfx", key="b" * 64))
    published = catalog(report)
    work, = published["games"]
    assert published["summary"]["gamesWithMusic"] == 1
    assert work["musicFormats"] == ["dw"] and work["multipleSubtunes"]
    play, = work["soundtrackLinks"][0]["assets"]
    assert play["artist"] == "David Whittaker"
    assert play["defaultSubsong"] == 2 and play["subsongDurationsMs"] == [3000, 1000]
    assert play["subsongUrls"] == [play["url"] + "?subsong=1", play["url"] + "?subsong=3"]
    assert "replay" not in play
    assert "Whittaker_David" not in json.dumps(published)
    with pytest.raises(ValueError):
        uade.selections(1, [None, None])


def test_amiga_player_only_accepts_bounded_archive_members(monkeypatch, tmp_path):
    from gamedb.vgm import uade

    def unexpected(*args, **kwargs):
        pytest.fail("A rejected track must not start a player")

    monkeypatch.setattr(uade.subprocess, "Popen", unexpected)
    with (tmp_path / "output").open("w+b") as output:
        for fmt, number in (("dw", 0), ("dw", 1025), ("mdat", 1), ("../dw", 1)):
            with pytest.raises(ValueError):
                uade.write_subsong(b"fixture", fmt, number, output)
    track = {"name": "dw.title", "format": "dw", "size_bytes": 123, "archive_format": "lha"}
    assert uade.eligible(track)
    assert not uade.eligible(dict(track, archive_format="7z"))
    assert not uade.eligible(dict(track, size_bytes=0))


def test_amiga_alternate_titles_require_credit_and_release_evidence():
    games = {"a": {"names": ["Wonderboy In Monsterland", "Super Wonderboy in Monsterland (Box)"],
                   "recordIds": ["1"], "releases": []}}
    pages = {"1": {"year": "1989", "versions": [{"credits": {"Audio": ["David Whittaker"]},
                                                "releases": [{"Publisher": "Activision"}]}]}}
    albums = [_soundtrack(key, "Super Wonder Boy in Monster Land", system=AMIGA, artist=artist, year=year)
              for key, artist, year in (("hit", "Whittaker_David", "1989"), ("wrong", "Other_Name", "1989"),
                                        ("late", "Whittaker_David", "2005"))]
    stats, _ = link_music("amiga", games, albums, pages)
    assert stats["sets"] == 1
    assert games["a"]["soundtrackLinks"][0]["key"] == "hit"


def test_identical_amiga_sets_keep_private_links_and_distinct_same_size_files(tmp_path, monkeypatch):
    from io import BytesIO

    from gamedb.catalog import computer_music

    def album(key, content):
        return {"key": key, "tracks": [{"format": "dw", "size_bytes": len(content), "subsongs": 1,
                                        "fixture": content}]}

    albums = [album("first", b"fixture1"), album("second", b"fixture1"), album("third", b"fixture2")]
    monkeypatch.setattr(computer_music, "open_vgm_location", lambda root, track: BytesIO(track["fixture"]))
    computer_music.mark_duplicate_sets(tmp_path, [{"soundtrackLinks": albums}])
    assert [a.get("duplicateOf") for a in albums] == [None, "first", None]
