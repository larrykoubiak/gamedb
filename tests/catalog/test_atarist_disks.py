from hashlib import sha1
from zipfile import ZipFile

import pytest

from gamedb.catalog.atarist_disks import FOLDERS, link_disks
from gamedb.catalog.computer_disks import ST_MENU_FOLDER
from gamedb.catalog.computer_publication import catalog
from gamedb.explorer.computer_disks import package


def _report():
    return {"platform": "atarist", "software": [], "records": {},
            "summary": {"markets": {}, "software": 0, "regionalReleases": 0,
                        "pendingPages": 0, "artwork": {"pending": 0}}}


def _game(report, title, records):
    game = {"key": title, "title": title, "names": [title], "recordIds": [], "releases": []}
    report["software"].append(game)
    report["summary"]["software"] += 1
    for key, market, publisher, attributes in records:
        game["recordIds"].append(key)
        game["releases"].append({"key": key, "title": title, "region": market, "publisher": publisher,
                                 "year": "1991", "aliases": [], "recordIds": [key]})
        fields = {"Country": [market], "Publisher": [publisher], "Year": ["1991"], **attributes}
        report["records"][key] = {"title": title, "fields": fields, "artwork": [],
                                  "url": "https://www.atarimania.com/games/" + key}
        report["summary"]["regionalReleases"] += 1


def _archive(fmt, name, *members):
    source, folder = FOLDERS[fmt]
    members = members or (name + "." + fmt.lower(),)
    return [{"id": name, "source_collection": source, "resolved_path": f"/mnt/synology/{folder}/{name}.zip",
             "staged_file_count": len(members), "member_path": member, "sha1_verified": True,
             "sha1_hex": sha1(member.encode()).hexdigest(), "size": len(member.encode())} for member in members]


def _install(root, rows):
    for row in rows:
        path = root / row["resolved_path"].removeprefix("/mnt/synology/")
        path.parent.mkdir(parents=True, exist_ok=True)
        with ZipFile(path, "a") as archive:
            archive.writestr(row["member_path"], row["member_path"].encode())


def test_publisher_language_and_market_must_resolve_one_regional_release():
    raw = _report()
    _game(raw, "Example (The)", [
        ("1", "Europe", "Studio Software", {"Software": ["English"], "Distributor": ["Distrib"]}),
        ("2", "Germany", "Studio Software", {"Software": ["German"]}),
        ("3", "United States", "Publisher", {}),
    ])
    rows = (_archive("ST", "Example, The (1990)(Studio)(de)")
            + _archive("STX", "Example, The (1990)(Studio)")
            + _archive("STX", "Example, The (1991)(Publisher)")
            + _archive("STX", "Example, The (1991)(Distrib)")
            + _archive("ST", "Example, The (1991)(Publisher)(DE)")
            + _archive("IPF", "The Example (Europe)")
            + _archive("IPF", "The Example (France)")
            + _archive("ST", "Example, The (1991)(Other)")
            + _archive("ST", "Different (1991)(Studio)"))
    data = catalog(raw)
    audit = link_disks(data, raw, rows)
    eu, de, us = data["games"][0]["releases"]
    assert eu["diskFormats"] == ["STX", "IPF"]
    assert de["diskFormats"] == ["ST"]
    assert us["diskFormats"] == ["STX"]
    assert {h["reason"] for h in audit["held"]} == {"publisher", "market", "title"}
    assert len(audit["matches"]) == 5
    assert {m["release"] for m in audit["matches"] if m["archives"] == ["Example, The (1990)(Studio).zip"]} == {"1"}
    assert data["summary"]["games"] == 1 and data["summary"]["releases"] == 3
    link_disks(data, raw, [])
    assert not any(r.get("diskSets") or r.get("preferredDiskSet") for r in (eu, de, us))


@pytest.mark.parametrize("languages", [[], ["English"], ["English", "French"]])
def test_untagged_tosec_prefers_english_europe_when_market_is_ambiguous(languages):
    raw = _report()
    _game(raw, "Example", [
        ("1", "Europe", "Studio", {"Software": ["English"]}),
        ("2", "France", "Studio", {"Software": languages}),
    ])
    audit = link_disks(catalog(raw), raw, _archive("ST", "Example (1991)(Studio)") +
                       _archive("STX", "Example (1991)(Studio)(en)") +
                       _archive("ST", "Example (1991)(Studio)(FR)"))
    # An explicit English tag can itself uniquely identify the English-only edition.
    basis = "English Europe default" if languages == ["English"] else None
    assert [(m["release"], m.get("marketBasis")) for m in audit["matches"]] == [
        ("1", "English Europe default"), ("1", basis), ("2", None)]


def test_english_preference_cannot_resolve_homonyms_or_choose_other_markets():
    raw = _report()
    _game(raw, "Example", [
        ("1", "United States", "Studio", {"Software": ["English"]}),
        ("2", "United Kingdom", "Studio", {"Software": ["English"]}),
    ])
    rows = _archive("ST", "Example (1991)(Studio)")
    assert not link_disks(catalog(raw), raw, rows)["matches"]
    _game(raw, "Example", [("3", "Europe", "Studio", {"Software": ["English"]})])
    raw["software"][-1]["key"] = "Example (Other)"
    assert not link_disks(catalog(raw), raw, rows)["matches"]


def test_reviewed_layout_needs_ordered_disks_and_exact_single_sided_edition():
    raw = _report()
    _game(raw, "Example", [(n, market, "Studio", {"Software": ["English"], "Number of Disks": ["3 / Single Sided"]})
                           for n, market in (("1", "Europe"), ("2", "United States"))])
    data = catalog(raw)
    rows = [_archive("STX", f"Example (1991)(Studio)(Disk {n} of 2)")[0] for n in (1, 2)]
    hashes = tuple(row["sha1_hex"] for row in rows)
    proof = {hashes: {"record": "1"}}
    audit = link_disks(data, raw, reversed(rows), layouts=proof)
    assert [(m["release"], m["repack"]) for m in audit["matches"]] == [("1", proof[hashes])]
    assert not link_disks(data, raw, rows, layouts={hashes[::-1]: {"record": "1"}})["matches"]
    assert not link_disks(data, raw, rows, layouts={hashes: {"record": "2"}})["matches"]
    assert not link_disks(data, raw, rows[:1], layouts=proof)["matches"]
    raw["records"]["1"]["fields"]["Number of Disks"] = ["3 / Double Sided"]
    assert not link_disks(data, raw, rows, layouts=proof)["matches"]


def test_known_incomplete_zak_image_cannot_pass_as_one_disk():
    raw = _report()
    _game(raw, "Example", [("1", "Europe", "Studio", {"Number of Disks": ["3 / Single Sided"]})])
    rows = _archive("ST", "Example (1991)(Studio)[one disk]")
    rows[0]["sha1_hex"] = "5f9375a0c5ca7151086f401236413eb94488ab7f"
    audit = link_disks(catalog(raw), raw, rows)
    assert not audit["matches"] and audit["held"][0]["reason"] == "known incomplete image"


def test_reviewed_copyright_year_keeps_the_edition_and_archive_constraints(tmp_path, monkeypatch):
    raw = _report()
    _game(raw, "Example", [("1", "Europe", "Studio", {"Software": ["English"], "Game design": ["Designer"]})])
    data = catalog(raw)
    rows = _archive("ST", "Example (1983)(Designer)")
    assert link_disks(data, raw, rows)["held"][0]["reason"] == "year"
    evidence = tmp_path / "dates.csv"
    evidence.write_text("ordered_sha1,record,archive_year,catalog_year,evidence\n"
                        f'{rows[0]["sha1_hex"]},1,1983,1991,Original copyright date on screen\n')
    monkeypatch.setattr("gamedb.catalog.atarist_disks.DATES", evidence)
    audit = link_disks(data, raw, rows)
    assert audit["matches"][0]["dateReview"]["archive_year"] == "1983"
    assert not link_disks(data, raw, [dict(rows[0], sha1_hex="a"*40)])["matches"]
    for tag in ("(1982)(Designer)", "(1983)(Other)", "(1983)(Designer)(US)", "(1983)(Designer)(fr)"):
        changed = dict(_archive("ST", "Example " + tag)[0], sha1_hex=rows[0]["sha1_hex"])
        assert not link_disks(data, raw, [changed])["matches"]
    raw["records"]["1"]["fields"]["Year"] = ["1992"]
    assert not link_disks(data, raw, rows)["matches"]


def test_menu_requires_reviewed_archive_and_edition_and_yields_to_standalone(tmp_path, monkeypatch):
    raw = _report()
    _game(raw, "Example", [("1", "Europe", "Studio", {"Software": ["English"]}),
                           ("2", "United States", "Studio", {"Software": ["English"]})])
    rows = _archive("ST", "Menu Disk 12 (1991)(Group)")
    row = rows[0]
    row["resolved_path"] = row["resolved_path"].replace(FOLDERS["ST"][1], ST_MENU_FOLDER)
    evidence = tmp_path / "menus.csv"
    evidence.write_text("sha1,release,record,catalog_title,market,year,company,title,menu,menu_set,menu_disk,"
                        "content,commercial_release,source_sha512,requirements,version\n"
                        f'{row["sha1_hex"]},1,1,Example,Europe,1991,Studio,Example,Group 12,5,6,7,8,{"a"*128},1 MB,\n')
    monkeypatch.setattr("gamedb.catalog.atarist_disks.MENUS", evidence)
    data = catalog(raw)
    eu, us = data["games"][0]["releases"]
    audit = link_disks(data, raw, iter(rows))
    assert eu["diskMenu"] and not us.get("diskSets") and audit["summary"]["games"] == 1
    item = dict(eu["diskSets"][0], title="Example", market="Europe")
    assert item["menu"]["name"] == "Group 12" and item["variant"] == "compilation"
    _install(tmp_path, rows)
    metadata, stream = package(tmp_path, item)
    assert metadata["archiveName"].endswith("(Menu disk).zip")
    with ZipFile(stream) as archive:
        assert archive.namelist() == [row["member_path"]]
    with pytest.raises(ValueError, match="menu disk"):
        package(tmp_path, item, platform="amiga")
    with pytest.raises(ValueError, match="image changed"):
        package(tmp_path, dict(item, disks=[dict(item["disks"][0], sha1="0"*40)]))
    link_disks(data, raw, rows + _archive("ST", "Example (1991)(Studio)(US)"))
    assert "diskMenu" not in eu and "diskSets" not in eu and us["diskFormats"] == ["ST"]
    for changed in ({"sha1_hex": "0"*40}, {"sha1_verified": False}, {"source_collection": "No-Intro"}):
        assert not link_disks(data, raw, [dict(row, **changed)])["matches"]
    raw["records"]["1"]["fields"]["Publisher"] = ["Other"]
    assert not link_disks(data, raw, rows)["matches"]


@pytest.mark.parametrize("fmt", ["ST", "STX"])
def test_reviewed_double_sided_image_does_not_need_a_crack_tag(fmt):
    raw = _report()
    _game(raw, "Bobo", [
        ("1", "Europe", "Infogrames", {"Number of Disks": ["2 / Single Sided"], "Software": ["English"]}),
        ("2", "France", "Infogrames", {"Number of Disks": ["2 / Single Sided"], "Software": ["French"]}),
    ])
    rows = (_archive(fmt, "Bobo (1991)(Infogrames)") + _archive(fmt, "Bobo (1991)(Infogrames)(FR)")
            + _archive(fmt, "Bobo (1991)(Infogrames)(FR)[a]"))
    proof = {row["sha1_hex"]: {"sides": "2", "sectors_per_track": "9", "used_side_two": "606"}
             for row in rows[:2]}
    audit = link_disks(catalog(raw), raw, rows, repacks=proof)
    assert [(m["market"], m["archives"]) for m in audit["matches"]] == [
        ("Europe", ["Bobo (1991)(Infogrames).zip"]), ("France", ["Bobo (1991)(Infogrames)(FR).zip"]),
    ]
    assert len(audit["held"]) == 1 and audit["held"][0]["reason"] == "disk count"


def test_separate_formats_groups_versions_and_alternates_and_reject_bad_media():
    raw = _report()
    _game(raw, "Example", [("1", "Europe", "Studio", {"Number of Disks": ["2 / Double Sided"]})])
    rows = []
    for fmt, n, suffix in [("STX", 1, ""), ("ST", 2, ""), ("ST", 1, "[cr A]"), ("ST", 2, "[cr B]"),
                           ("STX", 2, "[a]"), ("STX", 2, "[b2]"), ("ST", 1, "[cr B][t +1]")]:
        rows += _archive(fmt, f"Example (1991)(Studio)(Disk {n} of 2){suffix}")
    rows += _archive("ST", "Example v1.2 (1991)(Studio)(Disk 1 of 2)")
    rows += _archive("ST", "Example (1991)(Studio)(PD)")
    rows += _archive("ST", "Example (1991)(Studio)")
    rows += _archive("IPF", "[MIA] Example (Europe)")
    rows += [dict(_archive("IPF", "Example (Europe)")[0], sha1_verified=False)]
    data = catalog(raw)
    audit = link_disks(data, raw, rows)
    release = data["games"][0]["releases"][0]
    assert release["diskStatus"] == "partial" and "diskSets" not in release
    assert {m["reason"] for m in audit["held"]} >= {
        "incomplete", "non-retail", "bad dump", "disk count", "missing or incomplete archive", "unverified member",
    }


@pytest.mark.parametrize(("first", "second"), [
    ("", "Data"), ("Boot", "Graphics"), ("Game", "Datas"), ("Intro", "Boot"), ("Disk A", "Disk B and C"),
])
def test_numbered_roles_do_not_split_an_st_set_or_join_different_cracks(first, second):
    raw = _report()
    _game(raw, "Example", [("1", "Europe", "Studio", {"Number of Disks": ["2"]})])
    data = catalog(raw)
    release = data["games"][0]["releases"][0]
    name = "Example (1991)(Studio)"
    disk1 = _archive("ST", name + "(Disk 1 of 2)" + (f"({first})" if first else "") + "[cr A]")
    disk2 = name + f"(Disk 2 of 2)({second})"
    link_disks(data, raw, disk1)
    assert release["diskCoverage"] == {"format": "ST", "total": 2, "unmatched": [2]}
    link_disks(data, raw, disk1 + _archive("ST", disk2 + "[cr B]"))
    assert release["diskCoverage"]["unmatched"] == [] and "diskSets" not in release
    link_disks(data, raw, _archive("ST", disk2 + "[cr A]") + disk1)
    assert "diskCoverage" not in release and release["diskStatus"] == "available"
    assert "Disk 1 of 2" in release["diskSets"][0]["disks"][0]["archive"]


def test_choose_complete_stx_before_ipf_st_and_modified_sets_and_make_playlist(tmp_path):
    raw = _report()
    _game(raw, "Example", [("1", "Europe", "Studio", {"Number of Disks": ["2"]})])
    rows = _archive("IPF", "Example (Europe)", "Example (Europe) (Data Disk).ipf", "Example (Europe) (Boot Disk).ipf")
    for n, label in [(2, "Data disk"), (1, "Game disk")]:
        name = f"Example (1991)(Studio)(Disk {n} of 2)({label})"
        for fmt, flag in [("STX", ""), ("ST", ""), ("ST", "[cr A]"), ("ST", "[cr A][t]")]:
            rows += _archive(fmt, name + flag)
    data = catalog(raw)
    link_disks(data, raw, rows)
    release = data["games"][0]["releases"][0]
    sets = release["diskSets"]
    assert [s["format"] for s in sets] == ["STX", "IPF", "ST", "ST", "ST"]
    assert [s["variant"] for s in sets[3:]] == ["cracked", "modified"]
    assert release["preferredDiskSet"] == sets[0]["key"]
    assert "Boot Disk" in sets[1]["disks"][0]["member"]
    _install(tmp_path, rows)
    for item in sets:
        _, stream = package(tmp_path, dict(item, title="Example", market="Europe"))
        with ZipFile(stream) as archive:
            first, second, playlist = archive.namelist()
            assert playlist.endswith(".m3u")
            assert archive.read(playlist).decode().splitlines() == [first, second]
            assert "Data" in second


def test_addon_has_its_own_release_and_combined_download_starts_with_exact_parent(tmp_path):
    raw = _report()
    _game(raw, "Bloodwych", [("8750", "Europe", "Image Works", {})])
    _game(raw, "Bloodwych Data Disks - Volume I", [("21007", "Europe", "Image Works", {})])
    data = catalog(raw)
    game, = data["games"]
    assert game["formerKeys"] == ["Bloodwych Data Disks - Volume I"]
    rows = _archive("ST", "Bloodwych (1991)(Image Works)") + _archive("IPF", "Bloodwych (Europe) (Data Disk - Volume 1)")
    link_disks(data, raw, rows)
    original, = game["releases"]
    extra, = game["addonReleases"]
    assert original["key"] == "8750" and extra["key"] == "21007"
    base = dict(original["diskSets"][0], title="Bloodwych", market="Europe")
    addon = dict(extra["diskSets"][0], title="Volume I", market="Europe")
    assert addon["base"]["set"] == base["key"]
    _install(tmp_path, rows)
    _, single = package(tmp_path, addon)
    with ZipFile(single) as archive:
        assert len(archive.namelist()) == 1
    _, combined = package(tmp_path, addon, base)
    with ZipFile(combined) as archive:
        first, second, playlist = archive.namelist()
        assert first.endswith(".st") and second.endswith(".ipf")
        assert archive.read(playlist).decode().splitlines() == [first, second]
    with pytest.raises(ValueError):
        package(tmp_path, addon, dict(base, key="other"))
    with pytest.raises(ValueError):
        package(tmp_path, addon, dict(base, market="France"))
    addon["disks"][0]["sha1"] = "0" * 40
    with pytest.raises(ValueError, match="changed"):
        package(tmp_path, addon, base)
    addon["disks"][0]["archive"] = "../other.zip"
    with pytest.raises(ValueError, match="name"):
        package(tmp_path, addon)


def test_review_only_applies_to_identical_ordered_hashes_and_cannot_override_publisher():
    raw = _report()
    _game(raw, "Game", [("1", "Europe", "Studio", {}), ("2", "France", "Studio", {}),
                        ("3", "Germany", "Other", {})])
    rows = _archive("ST", "Game (1991)(Studio)")
    data = catalog(raw)
    hashes = (rows[0]["sha1_hex"],)
    assert not link_disks(data, raw, rows, reviews={hashes: "3"})["matches"]
    assert not link_disks(data, raw, rows, reviews={("a" * 40,): "1"})["matches"]
    audit = link_disks(data, raw, rows, reviews={hashes: "1"})
    assert [link["release"] for link in audit["matches"]] == ["1"]


def test_no_intro_same_market_homonyms_need_specific_evidence():
    raw = _report()
    _game(raw, "Example", [("1", "Europe", "Studio Software", {})])
    _game(raw, "Example", [("2", "Europe", "Other", {})])
    raw["software"][-1]["key"] = "Example (Other)"
    data = catalog(raw)
    audit = link_disks(data, raw, _archive("IPF", "Example (Europe)") +
                       _archive("IPF", "Example (Europe) (Studio)") +
                       _archive("IPF", "Example (Europe) (Coverdisk - Issue 1)"))
    assert [link["release"] for link in audit["matches"]] == ["1"]
    assert {item["reason"] for item in audit["held"]} == {"ambiguous release", "ineligible or incomplete"}


def test_incomplete_ipf_archive_or_missing_numbered_member_is_held():
    raw = _report()
    _game(raw, "Example", [("1", "Europe", "Studio", {})])
    data = catalog(raw)
    rows = _archive("IPF", "Example (Europe)", "Example (Disk A).ipf", "Example (Disk C).ipf")
    rows += [dict(_archive("IPF", "Example (Europe) (v2.0)")[0], staged_file_count=2)]
    audit = link_disks(data, raw, rows)
    assert not audit["matches"]
    assert {item["reason"] for item in audit["held"]} == {"non-contiguous IPF disks", "missing or incomplete archive"}


def test_studio_credit_and_verified_double_sided_repack_require_specific_edition():
    raw = _report()
    _game(raw, "Example", [("1", "Europe", "Label", {"Number of Disks": ["2 / Single Sided"],
                                                     "Developer": ["Studio"]})])
    data = catalog(raw)
    rows = _archive("ST", "Example (1991)(Studio)[cr Team]")
    assert not link_disks(data, raw, rows, repacks={})["matches"]
    proof = {rows[0]["sha1_hex"]: {"sides": "2", "sectors_per_track": "9", "used_side_two": "606"}}
    assert link_disks(data, raw, rows, repacks=proof)["matches"][0]["release"] == "1"
    assert data["games"][0]["releases"][0]["diskSets"][0]["notes"] == ("single-disk repack",)
    raw["records"]["1"]["fields"]["Number of Disks"] = ["2 / Double Sided"]
    assert not link_disks(data, raw, rows, repacks=proof)["matches"]


@pytest.mark.parametrize("category,fmt", [("Applications", "ST"), ("Educational", "STX")])
def test_extra_st_categories_keep_the_original_folder_and_require_a_verified_match(tmp_path, category, fmt):
    raw = _report()
    _game(raw, "Example", [("1", "Europe", "Studio", {})])
    rows = (_archive(fmt, "Example (1991)(Studio)") + _archive(fmt, "Another (1991)(Studio)")
            + _archive(fmt, "Example (1991)(Other)"))
    for row in rows:
        row["resolved_path"] = row["resolved_path"].replace("/Games/", f"/{category}/")
    _install(tmp_path, rows)
    data = catalog(raw)
    audit = link_disks(data, raw, rows)
    assert {m["reason"] for m in audit["held"]} == {"publisher", "title"}
    item, = data["games"][0]["releases"][0]["diskSets"]
    assert item["stCategory"] == category and item["format"] == fmt
    item.update(title="Example", market="Europe")
    with package(tmp_path, item)[1] as stream, ZipFile(stream) as archive:
        assert archive.read(rows[0]["member_path"]) == rows[0]["member_path"].encode()
    with pytest.raises(ValueError, match="category"):
        package(tmp_path, dict(item, stCategory="../Games"))
    with pytest.raises(ValueError, match="category"):
        package(tmp_path, item, platform="amiga")
    rows[0]["sha1_verified"] = False
    assert not link_disks(data, raw, rows)["matches"]


def test_st_disks_from_different_categories_cannot_complete_each_other():
    raw = _report()
    _game(raw, "Example", [("1", "Europe", "Studio", {"Number of Disks": ["2 / Double Sided"]})])
    rows = [_archive("ST", f"Example (1991)(Studio)(Disk {n} of 2)")[0] for n in (1, 2)]
    rows[1]["resolved_path"] = rows[1]["resolved_path"].replace("/Games/", "/Educational/")
    assert not link_disks(catalog(raw), raw, rows)["matches"]


@pytest.mark.parametrize("record,market,language,tag,version,digest", [
    ("27419", "Europe", "English", "en", "1.2", "4e83bed22172361f45852fb1b906b6ca7ab5c5c9"),
    ("27420", "Germany", "German", "de", "1.2", "a350a4677440a74aee505b5a15ca62c62ee8d395"),
    ("21941", "France", "French", "fr", "1.3", "e374a1838a657d1d0f5dcbe17b8b67e8c874f966"),
])
def test_reviewed_ftl_credit_still_requires_exact_edition(record, market, language, tag, version, digest):
    raw = _report()
    _game(raw, "Dungeon Master", [
        ("21942", "United States", "FTL", {"Year": ["1988"], "Software": ["English"]}),
        (record, market, "Mirrorsoft", {"Year": ["1988"], "Software": [language], "Version": [version]}),
    ])
    row, = _archive("STX", f"Dungeon Master v{version} (1987)(FTL)({tag})")
    data = catalog(raw)
    assert not any(m["market"] == market for m in link_disks(data, raw, [row])["matches"])
    row["sha1_hex"] = digest
    match, = link_disks(data, raw, [row])["matches"]
    assert match["records"] == [record] and match["market"] == market
    for changed in ({"Publisher": ["Other"]}, {"Version": ["1.0"]}, {"Software": ["Italian"]}):
        fields = raw["records"][record]["fields"]
        raw["records"][record]["fields"] = {**fields, **changed}
        assert not link_disks(data, raw, [row])["matches"]
        raw["records"][record]["fields"] = fields


def test_indexed_menu_needs_the_record_and_every_verified_image_in_order(tmp_path, monkeypatch):
    raw = _report()
    _game(raw, "Example", [("1", "France", "Studio", {"Software": ["French"], "Version": ["V1.2"]}),
                           ("2", "Europe", "Studio", {"Software": ["English"]})])
    rows = [_archive("ST", f"Menu 90{part} (1991)(Group)")[0] for part in "AB"]
    for row in rows:
        row["resolved_path"] = row["resolved_path"].replace(FOLDERS["ST"][1], ST_MENU_FOLDER)
    evidence = tmp_path / "index.csv"
    header = ("ordered_sha1,release,record,catalog_title,market,year,company,software,catalog_version,title,"
              "menu,index,launch,hatari,machine,tos,observed\n")
    hashes = " ".join(row["sha1_hex"] for row in rows)
    review = (f"{hashes},1,1,Example,France,1991,Studio,French,1.2,Example,Group 90,menus.txt:15,"
              "Press F2.,2.6.1,ST,1.02,Title screen\n")
    evidence.write_text(header + review)
    monkeypatch.setattr("gamedb.catalog.atarist_disks.INDEXED_MENUS", evidence)
    data = catalog(raw)
    fr, eu = data["games"][0]["releases"]
    assert not link_disks(data, raw, rows[:1])["matches"]
    assert not link_disks(data, raw, [rows[0], dict(rows[1], sha1_verified=False)])["matches"]
    assert not link_disks(data, raw, [rows[0], dict(rows[1], sha1_hex="a"*40)])["matches"]
    link_disks(data, raw, reversed(rows))
    item, = fr["diskSets"]
    assert not eu.get("diskSets")
    assert [d["sha1"] for d in item["disks"]] == hashes.split()
    assert item["menu"] == {"name": "Group 90", "title": "Example", "index": "ST Compile Index",
                            "launch": "Press F2."}
    assert item["hatari"]["observed"] == "Title screen"
    _install(tmp_path, rows)
    _, stream = package(tmp_path, dict(item, title="Example", market="France"))
    with ZipFile(stream) as archive:
        *names, playlist = archive.namelist()
        assert names == [row["member_path"] for row in rows]
        assert archive.read(playlist).decode().splitlines() == names
    for field in ("Publisher", "Year", "Software", "Version"):
        fields = raw["records"]["1"]["fields"]
        saved = fields[field]
        fields[field] = ["Changed"]
        assert not link_disks(data, raw, rows)["matches"]
        fields[field] = saved
    link_disks(data, raw, rows + _archive("ST", "Example (1991)(Studio)(en)"))
    assert not fr.get("diskMenu") and eu["diskFormats"] == ["ST"]
    evidence.write_text(header + review.replace(hashes, " ".join([hashes.split()[0]] * 2)))
    with pytest.raises(ValueError, match="indexed ST menu"):
        link_disks(data, raw, rows)


def test_indexed_compilation_can_launch_two_different_games_from_one_disk(tmp_path, monkeypatch):
    raw = _report()
    rows = _archive("ST", "Automation Menu Disk 001 (1991)(Automation)")
    row, = rows
    row["resolved_path"] = row["resolved_path"].replace(FOLDERS["ST"][1], ST_MENU_FOLDER)
    evidence = tmp_path / "index.csv"
    contents = ("ordered_sha1,release,record,catalog_title,market,year,company,software,catalog_version,title,"
                "menu,index,launch,hatari,machine,tos,observed\n")
    for number, name in enumerate(("First", "Second"), 1):
        _game(raw, name, [(str(number), "Europe", "Studio", {"Software": ["English"]})])
        contents += (f'{row["sha1_hex"]},{number},{number},{name},Europe,1991,Studio,English,,{name},'
                     f'Automation 1,list.txt:1,Press {number}.,2.6.1,ST,1.02,Title screen\n')
    evidence.write_text(contents)
    monkeypatch.setattr("gamedb.catalog.atarist_disks.INDEXED_MENUS", evidence)
    data = catalog(raw)
    audit = link_disks(data, raw, rows)
    assert len(audit["matches"]) == 2
    first, second = [g["releases"][0]["diskSets"][0] for g in data["games"]]
    assert first["disks"] == second["disks"] and first["key"] != second["key"]
    assert first["menu"]["launch"] == "Press 1." and second["menu"]["launch"] == "Press 2."
