"""Sharp retail computer works, Japanese titles and ordered MAME media references."""

import csv
import re
from collections import defaultdict
from hashlib import sha256
from xml.etree import ElementTree

from bs4 import BeautifulSoup

from gamedb.config import PROJECT_ROOT

from .computer_releases import Roster, clean, dated, name_key, unique, values
from .pc98 import GENRE

LISTS = {"x68000": ("x68k_flop",), "x1": ("x1_flop", "x1_cass")}
ALIASES = PROJECT_ROOT / "reference/sharp_software_aliases.csv"
ARCADE = PROJECT_ROOT / "reference/sharp_arcade.csv"
# The X68000 list puts OS, tools, cover disks and doujin software after games.
# On X1, machine demos begin a separate run of tools and unidentified packs.
END = {"x68k_flop": "<!-- OS -->", "x1_flop": '<software name="x1demo"'}
EXCLUDE = {
    "x68k_flop": {
        "abart1", "abart2", "abart3", "abart4", "cgdai1", "cgdai2", "bgfxd1", "bgfxd2",
        "bgfxd3", "bgfxd4", "bgfxd5", "bgfxd6", "bgelmntt", "bretsce1", "bretsce2", "bretsce3",
        "bretscen", "gingpow", "joshidol", "namcovgm", "pacman", "populopl", "telenetm",
    },
    "x1_flop": {"dalk", "eggyd", "mrproy88", "namcovgm", "sirius1", "vip", "yaksadem"},
    "x1_cass": {"unk_tape", "bat1"},
}
# These X1 editions use different English suffixes, but share the same
# Japanese title, publisher and date. Keep the two Sangokushi II disk sets intact.
SAME_WORK = {
    "x1_flop/fantsian": "x1_cass/fantsian", "x1_flop/hfox": "x1_cass/hfox",
    "x1_flop/galaxian": "x1_cass/galaxian", "x1_flop/sangoku2a": "x1_flop/sangoku2",
}
ALT = re.compile(r" \((?:alt(?: \d+)?|cracked|set \d+|rev [\w.]+)\)$", re.IGNORECASE)


def _records(path, source):
    content = path.read_text(encoding="utf-8")
    if marker := END.get(source):
        if marker not in content:
            raise ValueError(f"Check game section boundary in {source}")
        content = content.split(marker, 1)[0] + "</softwarelist>"
    doc = ElementTree.fromstring(content)
    if doc.get("name") != source:
        raise ValueError("Wrong Sharp software list")
    lines = {m[1]: i for i, line in enumerate(content.splitlines(), 1)
             if (m := re.search(r'<software name="(\w+)"', line))}
    for node in doc.findall("software"):
        short = node.get("name")
        if not re.fullmatch(r"\w+", short) or short not in lines:
            raise ValueError(f"Invalid record in {source}")
        info = {i.get("name"): i.get("value") for i in node.findall("info")}
        disks = []
        for part in node.findall("part"):
            rom, = part.findall("dataarea/rom")
            role = part.find("feature[@name='part_id']")
            disks.append({"member": rom.get("name"), "size": int(rom.get("size"), 0),
                          "sha1": rom.get("sha1"), "crc": rom.get("crc"), "status": rom.get("status", "good"),
                          "label": role.get("value") if role is not None else ""})
        yield {"id": f"{source}/{short}", "parent": f"{source}/{node.get('cloneof', short)}",
               "title": node.findtext("description"), "publisher": clean(node.findtext("publisher")),
               "year": node.findtext("year"), "info": info, "disks": disks,
               "skip": short in EXCLUDE[source], "source": source,
               "url": f"https://github.com/mamedev/mame/blob/mame0285/hash/{source}.xml#L{lines[short]}"}


def _japanese(directory):
    index = defaultdict(dict)
    for path in sorted(directory.glob("*.html")):
        for row in BeautifulSoup(path.read_bytes(), "html.parser").select('tr[class^="col_bar"]'):
            date, _, _, system, genre, price, _ = [td.get_text(strip=True) for td in row.find_all("td")]
            link = row.select_one("li.c21 a")
            if system != "X68000/X68030" or not link:
                raise ValueError("Unexpected GSDB record")
            number = link["href"].split("=")[-1]
            index[name_key(link.get_text(strip=True)), date[:4]][number] = (genre, price)
    return index


def _reviewed(path, rows):
    result = {}
    with path.open(encoding="utf-8", newline="") as stream:
        for item in csv.DictReader(stream):
            key = item["record"]
            if key not in rows:
                continue
            if key in result or item["title"] != rows[key]["title"]:
                raise ValueError(f"Check Sharp record {key} in {path.name}")
            result[key] = item
    return result


def _hardware(row):
    if row["source"] == "x68k_flop":
        return "X68000"
    usage = row["info"].get("usage", "").lower().replace(" ", "")
    if "turboz" in usage:
        return "X1 turbo Z"
    return "X1 turbo" if "x1turbo" in usage else "X1"


def _edition(row, variants, box, conversion, japanese):
    info, ident = row["info"], row["id"]
    native = info.get("alt_title", "")
    year = row["year"] if row["year"].isdecimal() else dated(box)[:4]
    medium = "Cassette" if row["source"] == "x1_cass" else "Floppy"
    hardware = _hardware(row)
    pub = ("" if row["publisher"] == "<unknown>" else row["publisher"]) or box.get("Publisher", "")
    company = re.search(r"\(([^()]*)\)$", pub)
    display = (company[1] if company else pub) or box.get("Publisher", "")
    matches = japanese.get((name_key(native), year), {})
    genre, price = next(iter(matches.values())) if len(matches) == 1 else ("", "")
    genres = [conversion["genre"]] if conversion else box.get("Genres", "").split(";")
    genres = genres if any(genres) else [GENRE.get(genre)]
    genres = ["Role-Playing" if g == "Role-playing" else g for g in genres]
    release = info.get("release", "")
    if re.fullmatch(r"\d{4}(?:\d\d|xx){2}", release):
        release = "-".join(x for x in (release[:4], release[4:6], release[6:]) if x != "xx")
    fields = values(Japanese_title=native, Release_date=release or year, Hardware=hardware,
                    Publisher=pub, Developer=[info.get("developer"), box.get("Developer")],
                    Genre=genres, Players=box.get("MaxPlayers"),
                    Origin="Arcade conversion" if conversion else "", Medium=medium, Images=str(len(row["disks"])),
                    Usage=info.get("usage"), List_price="¥" + price if price else "",
                    GSDB=next(iter(matches)) if len(matches) == 1 else "")
    return {"record": ident, "title": row["title"], "year": year, "publisher": display, "markets": ["Japan"],
            "label": " · ".join(filter(None, (hardware, medium, year, display))), "url": row["url"],
            "hardware": [hardware], "fields": fields, "artwork": [],
            "mediaReferences": [{"record": r["id"], "disks": r["disks"],
                                 "variant": "Modified dump" if "(cracked)" in r["title"] else ""} for r in variants]}


def sharp_roster(platform, directory, boxes, arcade=ARCADE, aliases=ALIASES):
    result = Roster(platform)
    sources = {n: directory / f"{n}.xml" for n in LISTS[platform]}
    rows = {r["id"]: r for name, path in sources.items() for r in _records(path, name)}
    conversions = _reviewed(arcade, rows)
    links = _reviewed(aliases, rows)
    japanese = _japanese(directory / "gsdb") if platform == "x68000" else {}
    groups, alternates = defaultdict(list), defaultdict(list)
    for ident, row in rows.items():
        parent = rows[row["parent"]]
        if parent["skip"]:
            result.hold(ident, row["title"], "Demo, extra, utility or unconfirmed game")
        elif parent is not row:
            if ALT.sub("", row["title"]) == parent["title"]:
                alternates[parent["id"]].append(row)
            else:
                result.hold(ident, row["title"], "Additional or non-equivalent media")
        else:
            anchor = SAME_WORK.get(ident, ident)
            base = rows.get(anchor, row)
            if (row["info"].get("alt_title"), row["publisher"]) != (base["info"].get("alt_title"), base["publisher"]):
                raise ValueError(f"Check Sharp edition {ident}")
            groups[name_key(base["title"])].append(row)
    for group in groups.values():
        group.sort(key=lambda r: r["id"] in SAME_WORK)
        first = group[0]
        names = unique(t for r in group for t in (r["title"], r["info"].get("alt_title")))
        conversion = next((conversions[r["id"]] for r in group if r["id"] in conversions), None)
        if conversion:
            names = unique([*names, *conversion["aliases"].split("|")])
        years = {r["year"][:4] for r in group if r["year"][:4].isdecimal()}
        box_id = boxes.match(names, years, [r["publisher"] for r in group])
        # Reviewed links handle transliterations and conflicting source dates.
        # They supply credits and artwork only, never media identity.
        link = links.get(first["id"])
        if link and (linked := boxes.rows.get(link["box"])):
            if linked["Name"].strip() != link["box_title"] or box_id not in (None, link["box"]):
                raise ValueError(f"Check Sharp metadata for {first['title']}")
            box_id = link["box"]
        box = boxes.rows.get(box_id, {})
        if not box and not any(r["publisher"] for r in group):
            result.hold(first["id"], first["title"], "Unidentified publisher and no matching game record")
            continue
        editions = [_edition(r, [r, *alternates[r["id"]]], box, conversion, japanese) for r in group]
        game = result.add(first["id"], first["title"], [*names, box.get("Name"), *box.get("Aliases", ())],
                          editions, box=box_id)
        if description := box.get("Overview", "").strip():
            game["description"] = {"source": "LaunchBox", "id": box_id, "text": description}
    report = result.report()
    report["input"] = {p.name: sha256(p.read_bytes()).hexdigest() for p in [*sources.values(), arcade, aliases]}
    return report
