from gamedb.catalog.apple_sources import (
    Page,
    TitleIndex,
    apple_platforms,
    asimov_images,
    image_names,
    pages,
)
from gamedb.catalog.computer_local import local_matches
from gamedb.catalog.computer_releases import Roster


def test_page_evidence_is_platform_specific_and_does_not_override_ambiguity():
    html = '''<article><header><h2><a href="https://www.macintoshrepository.org/23963-the-black-cauldron">
        The Black Cauldron (for Apple II)</a></h2></header><span class="date">1986</span></article>'''
    page, = pages(html)
    assert page.year == "1986" and apple_platforms(page, set()) == ("apple2gs",)
    game = {"title": "The Black Cauldron", "key": "1", "releases": []}
    index = TitleIndex({"platform": "apple2gs", "games": [game]})
    assert index.repository(page) == game
    assert not index.repository(Page(2, "Black Cauldron Demo", "", ""))
    ambiguous = TitleIndex({"platform": "apple2gs", "games": [game, dict(game, key="2")]})
    assert not ambiguous.repository(page)


def test_asimov_game_index_excludes_other_folders_and_supplements():
    root = "1234  2016-01-30  14:02  ftp.apple.asimov.net/pub/apple_II/images/"
    paths = ["gs/games/Quest_2_Disk_1.2mg.gz", "games/Quest_2_work_disk.dsk", "utilities/Quest_2.dsk",
             "games/../Quest_2.dsk", "games/collections/Quest_2.dsk"]
    row, = asimov_images(root + path for path in paths)
    assert row[:3] == ("apple2gs", paths[0], 1234)
    assert "Quest 2" in image_names(row[-1])


def test_apple_match_requires_both_sides_and_credit_but_allows_a_different_year():
    roster = Roster("apple2")
    rec = {"record": "game", "year": "1984", "publisher": "Minnesota Educational Computing Corporation (MECC)",
           "models": ["Apple II"], "title": "Practice", "markets": ["Unspecified"], "fields": {},
           "mediaReferences": [{"disks": [{}, {}]}]}
    game = roster.add("work", "Practice", [], [rec])
    report = roster.report()

    def row(side="", publisher="MECC"):
        name = f"Practice (1985)({publisher}){side}"
        path = f"/mnt/synology/isos/TOSEC/Apple/II/Educational/{name}.zip"
        return path, 1, name + ".woz", name, 2048

    a, b = row("(Disk 1 of 1 Side A)"), row("(Disk 1 of 1 Side B)")
    assert not local_matches(report, [row(), a])
    assert not local_matches(report, [a, row("(Disk 1 of 1 Side B)", "Other")])
    result = local_matches(report, [b, a])
    _, source = result[game["releases"][0]["key"]]
    assert source["dateReview"] == {"archive": "1985", "catalog": "1984"}
    assert [m["member"] for m in source["members"]] == [a[2], b[2]]
