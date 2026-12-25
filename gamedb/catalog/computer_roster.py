"""Build game-first computer rosters from release records, independently of local files."""

import re
from collections import defaultdict
from xml.etree import ElementTree

from bs4 import BeautifulSoup

from .computer_disks import MARKETS
from .computer_platforms import MAME_LIST, QL_LIST, ROSTER
from .computer_releases import Roster, clean, dated, keys, name_key, unique, values

# MAME also documents tools, BASIC cartridges, OS disks and demos. On lists without
# category headings these are reviewed game IDs, never a list of installed ZIPs.
GAMES = {
    "ibmpcjr_cart": "xfire demonatk fracfevr msurg mineshft mouser pitfall2 riveraid scubavnt",
    "ibmpcjr_flop": "kingqst tdown",
    "pc6001_cart": "canyoncl crowman turpin tutankhm",
    "pc6001_cass": "doordoor earthbnd eggy headon pyramid spcenemy trickboy txevious",
    "pc6001mk2_cass": "bokosuka cannonbl chackpop dsbubble doordoor flappy nutsmilk pascom pbmario thunder",
    "pc8001_flop": ("2001spc 3by4 4dimensi alienfal alien2 ay2 backgamn combat cosmicin cosmotra dualaln "
                    "dungeon fanfun galaxiangk galaxbat gekisenm genmatai golgo13m hammerbr hashires jankyu "
                    "newrally ninjayas nipponre poppingp puckman scramble spcflaper spydaisn spinball surabaya "
                    "theracer undermon zaxus"),
    "pc8001mk2_flop": "ulyssesmk2",
    "zx80_cass": "breakout dbrkout spaceinv1 spaceinv3 supinvsn",
    "msxr_flop": "fray illcity ranma seeddrag",
    "ql_flop": "simulatr",
    "to7_cass": (
        "3dfight 5emeaxe 7magici veracruz aigleor aattack android arkanoid armada assdesas asterix astrcoup "
        "avenger awari backgamm bigben balltrap balrober baronrou beachead bidul blocus bluewar brainpwr brigadef "
        "capdakar catapult chaomega chatmort chenill2 chifflet coliseum crystann cyberlab diamant dieuxsta "
        "dribble echecs extramis fbi f14 f15eagle formule1 fox fox1 froggy galactic galaxper gameover "
        "gravitro greenber hacker ilespoun indiana indianat inspgadg judoka jumpsurv jumpman karate labysurv "
        "lasvegas lorann maddog malthaar mandrago scrabble minediam mine2049 minotaur minota3d missrafa "
        "monopoly mysparis noixcoco nuittemp numero10 oceania octogonu lependu pilot pingo planetmo poker polepos "
        "poseidon pouvoir princese pulsar2 quest regates risk rockfort rodeo rotorwar runway runway2 saphir "
        "sapiens scalextr scrontch smurfy solenoir solitair sorcery sortileg speedway spix stratac stennis "
        "quauhtli thompuzz toutankh toutank tyrann vampirac vampire volsolo warblok wildboy wormy yeti yiear2 "
        "zaptrak zorro sydney"
    ),
}
REGIONS = {"UK": "United Kingdom", "USA": "United States", "US": "United States", "England": "United Kingdom",
           **{v: v for v in MARKETS.values()}}
MSX = {"msx1": "MSX", "msx2": "MSX2", "msx2p": "MSX2+", "msxr": "MSX turbo R"}
BOX = "https://gamesdb.launchbox-app.com/games/dbid/"
NON_RETAIL = re.compile(r"\b(?:public domain|unlicensed|shareware|freeware|homebrew|prototype|unreleased|"
                        r"bootleg|demo|coverdisk|covermount|type-in|covertape)\b|\(pd\)", re.IGNORECASE)
PERIODICAL = re.compile(r"\b(?:magazine|hebdogiciel|sinclair user|your sinclair|popular computing weekly|"
                         r"acorn computing|computing with the amstrad|a&b computing|practical computing|"
                         r"spectrum computing|c&vg)\b", re.IGNORECASE)
UNKNOWN = {"<unknown>", "unknown publisher", "various", "self-published", "n/a", "public domain"}
TRAILER = re.compile(r" \((?:alt(?: \d+)?|v\d[\d.]*|\d{4}-\d\d-\d\d|set \d+|rev [\w.]+|cracked)\)$", re.IGNORECASE)


def _publisher(value):
    publisher = clean(value)
    if publisher.casefold() in UNKNOWN or NON_RETAIL.search(publisher) or PERIODICAL.search(publisher):
        return ""
    return publisher


def _model(platform, source):
    if platform == "msx":
        return MSX.get(source.partition("_")[0], source.removeprefix("Microsoft "))
    if platform == "zx81":
        return "ZX80" if source.startswith("zx80_") else "ZX81"
    return ROSTER[platform].label


def _part(rom, label):
    return {"member": rom.get("name", ""), "size": int(rom.get("size", "0"), 0),
            "sha1": rom.get("sha1", ""), "crc": rom.get("crc", ""), "status": rom.get("status", "good"),
            "label": label}


def _reference(node, record):
    if record.startswith("ibmpcjr_cart/"):
        # Local JRCs reviewed against the raw chip hashes in this list. The
        # Imagic cartridges have a 128-byte header and mirrored second bank.
        jrc = {
            "xfire": (8704, "8e7c0f247529f6d5dfce60d6e2c9acefda6af7bf"),
            "demonatk": (41088, "05d60c2fd94c88f4e7b3c66a3f3b400b923e68e2"),
            "msurg": (41088, "8c748c7538178510fab3b8cdf20ffa84dd30edcd"),
            "mineshft": (8704, "85bf3439b2f584dcfbc19d6ca34e75351aabb20e"),
            "mouser": (8704, "cd762c0aec2429954c4ca59c7c3100a60297fa71"),
            "riveraid": (16896, "39f0071760bb7a7864d9cebec99da55518c21639"),
            "scubavnt": (8704, "fbb1e369dbb0fccdd32117b48bb0d906aef441ae"),
        }
        if node.get("name") in jrc:
            size, digest = jrc[node.get("name")]
            return {"record": record, "disks": [{"member": node.get("name") + ".jrc", "size": size,
                    "sha1": digest, "crc": "", "status": "good"}]}
    if record.startswith("ti99_cart/"):
        from .ti99 import reference
        return reference(node, record)
    if node.find(".//diskarea") is not None or node.find(".//requirement") is not None:
        return None
    disks = []
    for part in node.findall("part"):
        label = part.find("feature[@name='part_id']")
        roms = part.findall("dataarea/rom")
        if len(roms) != 1 or roms[0].get("loadflag"):
            return None  # Split ROM chips and partial loads are not separate disks.
        disks.append(_part(roms[0], label.get("value") if label is not None else ""))
    if not disks or (len(disks) == 1 and re.search(r"\((?:side [ab]|disk \d+ of [2-9])\)",
                                                    disks[0]["member"], re.IGNORECASE)):
        return None
    result = {"record": record, "disks": disks}
    if "cracked" in record or any("[cr" in d["member"].lower() for d in disks):
        result["variant"] = "Cracked edition"
    return result


def _read_list(path):
    source = path.stem
    text = path.read_text(encoding="utf-8")
    lines = {m[1]: i for i, line in enumerate(text.splitlines(), 1)
             if (m := re.search(r'<software name="(\w+)"', line))}
    root = ElementTree.fromstring(text)
    if root.get("name") != source:
        raise ValueError(f"Unexpected software list {source}")
    section = source.startswith("mo5_") or source in {"to7_cart", "to7_qd"}
    start = text.partition("<!-- Games -->")
    if section and not start[1]:
        raise ValueError(f"Missing game section in {source}")
    if source == "zx81_cass":
        text = text.partition("<!-- Type-ins -->")[0].partition("<!-- Homebrews -->")[0]
        if "</softwarelist>" not in text:
            root = ElementTree.fromstring(text + "</softwarelist>")
    for node in root.findall("software"):
        short = node.get("name")
        record = f"{source}/{short}"
        title = node.findtext("description", "").strip()
        publisher = _publisher(node.findtext("publisher"))
        year = node.findtext("year", "")
        if PERIODICAL.search(node.findtext("publisher", "")) or NON_RETAIL.search(title) or any(NON_RETAIL.search(r.get("name", "")) for r in node.iter("rom")):
            continue
        place = ""
        if match := re.search(r" \(([^,)]+)(?:,[^)]*)?\)$", title):
            place = REGIONS.get(match[1], "")
            if place:
                title = title[:match.start()]
        title = TRAILER.sub("", title)
        selected = (section and lines[short] > start[0].count("\n") + 1) or short in GAMES.get(source, "").split()
        yield {"title": title, "year": year if year.isdigit() else "", "publisher": publisher, "market": place,
               "selected": selected and not node.get("cloneof"), "record": record, "source": source,
               "url": f"{MAME_LIST}{source}.xml#L{lines[short]}", "ref": _reference(node, record)}


def _ql_games(path):
    page = BeautifulSoup(path.read_bytes(), "html.parser")
    table = page.select_one("#Games").find_next("table")
    for item in table.select("sup"):
        item.decompose()
    for tr in table.select("tr")[1:]:
        title, year, publisher = (td.get_text(" ", strip=True) for td in tr.select("td"))
        title = title.partition(" (")[0]
        if year.isdigit() and _publisher(publisher) and title not in {"Games Cartridge", "QL Classic Adventures"}:
            yield title, year, publisher


def _edition(record, title, year, publisher, url, model, *, box=None):
    row = box or {}
    fields = values(Year=year, Publisher=publisher, Developer=row.get("Developer"),
                    Genre=row.get("Genres", "").split(";"), Players=row.get("MaxPlayers"))
    return {"record": record, "title": title, "year": year, "publisher": publisher, "url": url,
            "fields": fields, "models": [model], "hardware": [model], "artwork": [], "mediaReferences": []}


def _company(label):
    return re.sub(r"(software|inc|ltd|games|corp|corporation|soft)+$", "", name_key(label))


def _identify(row, candidates):
    # Unique full name (or catalog alias) and a corroborating credit or release year.
    years, credits = set(), set()
    publisher = _company(row["publisher"])
    for key, entry in candidates.items():
        if row["year"] and row["year"] == entry["year"]:
            years.add(key)
        if publisher and publisher in {_company(c) for field in ("Developer", "Publisher")
                                       for c in entry["fields"].get(field, [])}:
            credits.add(key)
    matches = years & credits or years | credits
    return next(iter(matches)) if len(matches) == 1 else None


def build_roster(platform, directory, boxes):
    config = ROSTER[platform]
    result = Roster(platform)
    editions, aliases, by_title = {}, {}, defaultdict(dict)
    works = defaultdict(list)

    def put(entry, names=()):
        key = entry["record"]
        if key in editions:
            raise ValueError(f"Duplicate catalog ID {key}")
        editions[key] = entry
        aliases[key] = unique([entry["title"], *names])
        for title in keys(aliases[key]):
            by_title[title, entry["models"][0]][key] = entry
        works[name_key(entry["title"]), entry["year"], _company(entry["publisher"])].append(key)

    for ident, box in boxes.rows.items():
        year = dated(box)[:4]
        publisher, title = _publisher(box["Publisher"]), clean(box["Name"])
        # Released also includes recent community projects and modern Mac titles.
        if (not year.isdigit() or not 1975 <= int(year) <= 2001 or not publisher or not name_key(title)
                or NON_RETAIL.search(title) or "Utilities" in box.get("Genres", "")):
            result.hold("lb-" + ident, title, "Outside classic scope or missing release credits")
            continue
        model = _model(platform, box["Platform"])
        put(_edition("lb-" + ident, title, year, publisher, BOX + ident, model, box=box), box["Aliases"])
    if platform == "ql":
        for title, year, publisher in _ql_games(directory / "ql.html"):
            put(_edition("ql-" + name_key(title), title, year, publisher, QL_LIST, config.label))
    if platform == "pc8001":
        put(_edition("mariomuseum-13198", "Mario Bros. Special", "1984", "Hudson",
                     "https://www.mariomuseum.com/archives/13198", config.label))
    paths = sorted(p for p in directory.glob("*.xml") if p.stem.startswith(tuple(config.lists.split())))
    if platform in {"apple2", "apple2gs"}:
        # Legacy MESS distributions use the combined Apple lists.
        legacy = directory / "mame0190" / (platform + ".xml")
        if legacy.is_file():
            paths.append(legacy)
    if not paths:
        raise ValueError(f"No reference lists for {platform}")
    refs = defaultdict(list)
    for path in paths:
        for row in _read_list(path):
            model = _model(platform, row["source"])
            candidates = by_title.get((name_key(row["title"]), model), {})
            key = _identify(row, candidates)
            if not key and row["selected"] and row["year"] and row["publisher"] and int(row["year"]) <= 2001:
                key = row["record"]
                put(_edition(key, row["title"], row["year"], row["publisher"], row["url"], model))
            if key and row["ref"]:
                refs[key].append((row["market"], row["ref"]))

    for records in works.values():
        entries, ids, names = [], [], []
        for record in sorted(records):
            entry = editions[record]
            names.extend(aliases[record])
            if record.startswith("lb-"):
                ids.append(record[3:])
            markets = sorted({place for place, _ in refs[record] if place})
            if record == "mariomuseum-13198":
                markets = ["Japan"]
            # Never infer a country from the machine's manufacturer or a local filename.
            for place in markets or ["Unspecified"]:
                page = {**entry, "markets": [place], "record": record + ("@" + place if len(markets) > 1 else "")}
                page["mediaReferences"] = [ref for market, ref in refs[record]
                                           if market == place or (not market and len(markets) <= 1)]
                # Both HFS volume names (BDC 1/2), the launcher title and
                # 1987 Silicon Beach copyright identify this misdated TOSEC pair.
                if platform == "mac" and entry["title"] == "Beyond Dark Castle" and entry["year"] == "1987":
                    hashes = ("d5856e6504cf652b8601e9e60f45703ce7458fa1", "587392d1937b9d776d30be48bd272217265c737b")
                    page["mediaReferences"].append({"record": "mac/bdc", "disks": [
                        {"member": f"BDC {i}.img", "label": f"BDC {i}", "size": 819200,
                         "sha1": digest, "crc": "", "status": "good"} for i, digest in enumerate(hashes, 1)]})
                if markets:
                    page["fields"] = dict(page["fields"], Country=[place])
                entries.append(page)
        box = ids[0] if ids else None
        game = result.add(min(records), entries[0]["title"], names, entries, box=box)
        if box and (text := boxes.rows[box].get("Overview", "").strip()):
            game["description"] = {"text": "\n\n".join(" ".join(s.split()) for s in text.splitlines() if s.strip()),
                                   "source": "LaunchBox", "id": box}
    return result.report()
