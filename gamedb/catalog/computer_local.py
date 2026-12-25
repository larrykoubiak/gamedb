"""Conservative matches and verified copying from local computer media archives."""

import csv
import re
from collections import defaultdict
from dataclasses import replace
from functools import cache
from hashlib import sha1
from pathlib import Path
from zipfile import ZipFile

from sqlalchemy import text

from gamedb.config import PROJECT_ROOT

from . import c64
from .computer_disks import MAX_DISKS, parse_image, variant
from .computer_platforms import ROSTER
from .computer_sets import FORMATS, image_limit, write_set
from .computer_titles import name_key, title_first

BASE = Path("/mnt/synology")
PATHS = {
    **{p: config.folders for p, config in ROSTER.items()},
    "apple2": ("Apple/II/Games", "Apple/II/Educational"),
    "apple2gs": ("Apple/IIGS/Games", "Apple/IIGS/Educational"),
    "x1": ("Sharp/X1/Games", "Sharp/X1 Turbo/Games"), "x68000": ("Sharp/X68000/Games",),
    "atari8": ("Atari/8bit/Games", "Atari/8bit/Educational"),
    "c64": ("Commodore/C64/Games", "Commodore/C64/Educational"),
    "pc98": ("NEC/PC-9801/Games", "NEC/PC-9821/Games"),
}
MEDIA = {"CAS": "Tape", "TAP": "Tape", "T64": "Tape", "CRT": "Cartridge", "BIN": "Cartridge", "CAR": "Cartridge"}
SIDES = re.compile(r"\(Side ([AB])\)", re.IGNORECASE)
DISK_SIDE = re.compile(r"\(Disk (\d+) of (\d+) Side ([AB])\)", re.IGNORECASE)
APPLE = {"apple2", "apple2gs"}
APPLE_CREDITS = {
    "minnesotaeducationalcomputingcorporationmecc": "mecc", "developmentallearningmaterials": "dlm",
    "theavalonhillgamecompany": "avalonhill", "scholasticwizware": "scholastic", "eduwareservices": "eduware",
    "originsystems": "origin", "sierraonline": "sierra", "onlinesystems": "sierra", "dataeastusa": "dataeast",
    "applecomputer": "apple", "addisonwesleypublishing": "addisonwesley", "strategicstudiesgroup": "ssg",
    "artworxsoftwarecompany": "artworx", "millikenpublishingcompany": "millikenpublishing",
}
C64_CREDITS = {
    "strategicsimulations": "ssi", "strategicstudiesgroup": "ssg", "gremlingraphics": "gremlin",
    "crlgroup": "crl", "hewsonconsultants": "hewson", "elitesystems": "elite",
    "segaenterprises": "sega", "electronicarts": "ea", "personalsoftwareservices": "pss",
    "capcomusa": "capcom", "konamiindustry": "konami", "theavalonhillgame": "avalonhill",
    "ariolasoftuk": "ariolasoft", "infogrameseurope": "infogrames", "commodorebusinessmachines": "commodore",
    "markttechnikverlag": "markttechnik", "tynesoftcomputer": "tynesoft", "interplayproductions": "interplay",
    "titusfrance": "titus", "nexusproductions": "nexus", "thesalescurve": "salescurve",
    "mindscapeinternational": "mindscape", "starsoftdevelopmentlabs": "starsoft", "domarkgroup": "domark",
    "ubisoftentertainment": "ubisoft", "theenglish": "english",
}


def local_rows(connection, platform, *, originals=False):
    if originals:
        if platform != "c64":
            raise ValueError("Original tape and cartridge references are for C64")
        paths = ["/mnt/synology/roms/No-Intro/Commodore - Commodore 64%"]
    else:
        paths = [f"/mnt/synology/isos/TOSEC/{folder}/%" for folder in PATHS[platform]]
    return connection.execute(text("""
        SELECT p.resolved_path, p.staged_file_count, f.member_path, f.sha1_hex, f.size, f.crc_hex
        FROM catalog.package p JOIN catalog.package_file f ON p.id = f.package_id
        WHERE p.source_collection = :source AND p.resolved_path LIKE ANY(:paths)
          AND f.sha1_verified AND p.staged_file_count = 1
        ORDER BY p.resolved_path
    """), {"source": "No-Intro" if originals else "TOSEC", "paths": paths})


def company(label):
    return re.sub(r"(software|inc|ltd|games|corp|corporation)+$", "", name_key(label))


@cache
def _credit_aliases():
    """Keep abbreviations and transliterations specific to the machine on which they were reviewed."""
    aliases = {}
    with (PROJECT_ROOT / "reference/computer_credit_aliases.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["platform"], name_key(row["alias"])
            if key[0] not in PATHS or not key[1] or not name_key(row["credit"]) or key in aliases:
                raise ValueError(f"Invalid computer credit alias {key}")
            aliases[key] = row["credit"]
    return aliases


def _label(value, extended, platform=None):
    if platform == "c64":
        # Preservation64 often adds a parent company or a trading name in brackets.
        value = value.partition(" (")[0]
        value = re.sub(r"(?:\s+(?:ab|bv|sa|co|company|gmbh|llc|plc|pty|ltd|limited|inc)\.?)+$", "",
                       value, flags=re.IGNORECASE)
        base = company(value)
        return C64_CREDITS.get(base, base)
    if platform:
        value = _credit_aliases().get((platform, name_key(value)), value)
    base = company(value)
    if platform in APPLE and base in APPLE_CREDITS:
        return APPLE_CREDITS[base]
    if not extended:
        return base
    base = re.sub(r"(?:\s*\((?:us|uk|jp|eu|nl)\))$", "", value, flags=re.IGNORECASE)
    base = re.sub(r"^nihon(?=falcom)|(?<=....)(soft|international|entertainment|ent|japan)$", "", company(base))
    return {"strategicsimulations": "ssi", "electronicarts": "ea", "articcomputing": "artic",
            "superiorsoft": "superior", "segaenterprises": "sega", "konamicorporation": "konami",
            "usgoldltd": "usgold", "oceanofamerica": "ocean"}.get(base, base)


def _title_key(value, platform):
    value = re.sub(r"^the\s+", "", title_first(value), flags=re.IGNORECASE)
    return name_key(value)


def _index(report):
    index = defaultdict(list)
    platform = report["platform"]
    for game in report["software"]:
        aliases = set()
        if len(game["releases"]) == 1 or platform == "c64":
            aliases = {_title_key(t, platform) for t in game["names"]}
        if platform == "c64" and len(game["releases"]) > 1:
            # A title belonging to a particular regional edition must stay there.
            for release in game["releases"]:
                aliases.discard(_title_key(release["title"], platform))
                for key in release["recordIds"]:
                    aliases.discard(_title_key(report["records"][key]["title"], platform))
        for release in game["releases"]:
            for key in release["recordIds"]:
                rec = report["records"][key]
                fields = rec["fields"]
                titles = {rec["title"], release["title"], *fields.get("Latin title", [])}
                credits = {rec["publisher"], *fields.get("Publisher", []), *fields.get("Developer", [])}
                companies = {_label(part, bool(rec.get("models")), platform) for c in credits
                             for part in (c64.credit_names(c) if platform == "c64" else c.split(" / "))} - {""}
                for t in (aliases | {_title_key(n, platform) for n in titles}) - {""}:
                    index[t].append((release, rec, companies))
    return index


def _match(index, image, model=None, *, platform=None):
    possible = {}
    other_years = {}
    for release, rec, credits in index.get(_title_key(image.title, platform), ()):
        extended = bool(rec.get("models"))
        publishers = {_label(p, extended, platform) for p in image.publisher.split(" - ")} - {""}
        if not publishers.intersection(credits) or (image.market and release["region"] not in (image.market, "Unspecified")):
            continue
        if model and model not in rec.get("models", ()):
            continue
        year = rec.get("year", "")
        date_differs = image.year and year and image.year != year
        # A known date on just one side cannot establish an unmarked market.
        if not image.market and not (image.year and year) and not (extended and year and not image.year):
            continue
        formats = rec.get("hardware")
        if formats and not rec.get("models") and image.fmt not in ("XEX", "PRG") and MEDIA.get(image.fmt, "Disk") not in formats:
            continue
        fields = rec["fields"]
        languages = fields.get("Software", ())
        if platform == "c64":
            languages = c64.game_languages(fields) or languages
            if fields.get("Language") and not languages and (image.languages or image.language_count):
                continue
            if image.language_count and languages and image.language_count != len(languages):
                continue
            video = set(image.notes) & {"pal", "ntsc"}
            if video and fields.get("Video") and not video.intersection(
                    re.findall(r"\b(?:pal|ntsc)\b", " ".join(fields["Video"]).casefold())):
                continue
        if image.languages and languages and not set(image.languages).issubset(languages):
            continue
        counts = rec["fields"].get("Disks", [])
        if counts and str(image.total) not in counts:
            continue
        candidates = other_years if date_differs else possible
        candidates[release["key"]] = (release, rec["record"], languages)
    # The catalog dates the particular edition. TOSEC may use the game's
    # original year. Prefer an exact date without guessing between namesakes.
    possible = possible or other_years
    if len(possible) == 1:
        key, (_, record, _) = next(iter(possible.items()))
        return key, record, ""
    if (platform == "c64" and len(possible) > 1 and not image.market and not image.language_count
            and image.languages in ((), ("English",)) and len({r["workKey"] for r, _, _ in possible.values()}) == 1):
        # Only break a tie between regions of one game, after checking the edition.
        for region in ("Europe", "United Kingdom"):
            choices = [(k, record) for k, (r, record, languages) in possible.items()
                       if r["region"] == region and "English" in languages]
            if choices:
                if len(choices) == 1:
                    return *choices[0], f"English {region} default"
                break


def _parse_local(platform, fmt, filename):
    """Keep both sides together, in disk order, before checking physical disk counts."""
    combined = platform in APPLE or (platform == "c64" and fmt in ("D64", "G64"))
    numbered = DISK_SIDE.search(filename) if combined else None
    side = SIDES.search(filename)
    if numbered:
        if side or len(DISK_SIDE.findall(filename)) != 1:
            raise ValueError("ambiguous disk side")
        filename = DISK_SIDE.sub(r"(Disk \1 of \2)", filename)
        letter = numbered[3]
    elif side:
        if "(disk " in filename.casefold() or len(SIDES.findall(filename)) != 1:
            raise ValueError("ambiguous disk side")
        filename = SIDES.sub("", filename)
        letter = side[1]
    else:
        image, position = parse_image(platform, fmt, filename, 1)
        return image, position, False
    image, position = parse_image(platform, fmt, filename, 1)
    if image.total * 2 > MAX_DISKS[platform]:
        raise ValueError("too many disk sides")
    position = (position - 1) * 2 + (1 if letter.upper() == "A" else 2)
    return replace(image, total=image.total * 2), position, True


def _playback_notes(platform, image):
    """Keep useful requirements when the archive filename changes in the library."""
    notes = []
    for tag in image.notes:
        if platform in {"vic20", "spectrum", "zx81", "apple2"} and re.fullmatch(r"\d+k(?:-\d+k)?", tag):
            notes.append(tag.upper())
        elif platform == "vic20" and tag in {"pal", "ntsc", "ntsc-pal", "joystick", "paddles"}:
            notes.append(tag.upper() if tag.startswith(("pal", "ntsc")) else tag.capitalize())
        elif platform == "vic20" and tag in {"for sd-cart", "type-in"}:
            notes.append("For SD-cart" if tag == "for sd-cart" else "Magazine type-in")
        elif platform == "cpc" and tag == "cpm version":
            notes.append("CP/M version")
        elif platform == "pc98" and tag == "req install":
            notes.append("Requires installation")
        elif platform == "spectrum" and tag == "+3":
            notes.append("ZX Spectrum +3")
        elif platform == "apple2" and tag in {"ii+", "iie"}:
            notes.append("Apple II+" if tag == "ii+" else "Apple IIe")
    return notes


def local_matches(report, rows):
    """Match complete sets within one folder and edition, including two-sided images."""
    platform = report["platform"]
    index = _index(report)
    grouped = defaultdict(dict)
    conflicts = set()
    for path, count, member, digest, size, *_ in rows:
        filename = Path(path).name
        fmt = Path(member).suffix[1:].upper()
        if (count != 1 or fmt not in FORMATS[platform] or not filename.endswith(".zip")
                or filename.startswith("[MIA]") or not 0 < size <= image_limit(fmt, platform) or not digest
                or "/" in member or "\\" in member):
            continue
        # The full parser below handles the tags. Avoid parsing unrelated archives.
        title = re.split(r" \(| [vV]\d", filename, maxsplit=1)[0]
        if _title_key(title, platform) not in index:
            continue
        try:
            image, position, sides = _parse_local(platform, fmt, filename)
        except ValueError:
            continue
        if any(f.startswith("tr") for f in image.flags) or any(
                re.search(r"\b(?:disk|disc|side|missing|demo|preview|part)\b", s) for s in image.notes):
            continue
        if platform in ROSTER and any(s == "remake" or re.search(r"\breq\.", s) for s in image.notes):
            continue
        if platform in APPLE and any(s.startswith("req ") for s in image.notes):
            continue
        group = (Path(path).parent, image, sides)
        if position in grouped[group]:
            conflicts.add(group)
        grouped[group][position] = {"path": str(Path(path).relative_to(BASE)), "member": member,
                                    "sha1": digest, "size": size}
    chosen = {}
    for group, parts in grouped.items():
        folder, image, sides = group
        if (group in conflicts or sorted(parts) != list(range(1, image.total + 1))
                or len({d["sha1"] for d in parts.values()}) != image.total):
            continue
        model = None
        if platform in {"msx", "zx81"}:
            model = folder.relative_to(BASE / "isos/TOSEC").parts[1].replace("TurboR", "MSX turbo R")
        match = _match(index, replace(image, total=image.total // 2) if sides else image, model, platform=platform)
        if not match:
            continue
        key, record, basis = match
        rec = report["records"][record]
        # A lone image can be just the first side of a documented multi-side set.
        if (platform in ROSTER and (refs := rec.get("mediaReferences"))
                and all(len(ref["disks"]) > len(parts) for ref in refs)):
            continue
        year = rec.get("year")
        distance = 0
        if image.year and year and image.year != year:
            if not (image.year.isdigit() and year.isdigit()):
                continue
            distance = abs(int(image.year) - int(year))
        rank = (distance, image.fmt in ("XEX", "PRG"), bool(basis), variant(image) == "modified", bool(image.flags),
                FORMATS[platform].index(image.fmt), parts[1]["path"])
        item = {"collection": "TOSEC", "format": image.fmt, "version": image.version,
                "flags": image.flags, "languages": image.languages, "variant": variant(image),
                "languageCount": image.language_count}
        if notes := _playback_notes(platform, image):
            item["notes"] = notes
        if key not in chosen or rank < chosen[key][0]:
            source = {"record": record, "members": [parts[k] for k in sorted(parts)]}
            if basis:
                source["marketBasis"] = basis
            if distance:
                source["dateReview"] = {"catalog": year, "archive": image.year}
            if platform == "c64" and image.fmt == "D64" and sides:
                order = c64.SIDE_ORDER.get(tuple(m["sha1"] for m in source["members"]))
                if order:
                    source["members"] = [parts[k] for k in order]
                    source["orderBasis"] = "D64 directory review"
            chosen[key] = rank, item, source
    return {key: (item, source) for key, (_, item, source) in chosen.items()}


def c64_originals(report, rows, originals):
    """Match the exact CRC, size and original archive used to build the catalog."""
    refs = {(r["kind"], r["crc"]): r for r in originals}
    files = {}
    for path, count, member, digest, size, crc in rows:
        fmt = Path(member).suffix[1:].lower()
        ref = refs.get((fmt, crc))
        if (count == 1 and ref and fmt in ("tap", "crt") and digest and ref["size"] == size
                and Path(path).stem == ref["file"] and "/" not in member and "\\" not in member):
            files[f"{fmt}-{crc}"] = ({"format": fmt.upper(), "collection": "No-Intro"},
                                     {"record": f"{fmt}-{crc}", "members": [
                                         {"path": str(Path(path).relative_to(BASE)), "member": member,
                                          "sha1": digest, "size": size}]})
    return {r["key"]: next(files[k] for k in r["recordIds"] if k in files)
            for g in report["software"] for r in g["releases"] if any(k in files for k in r["recordIds"])}


def unique_additions(matches, entries):
    """Do not assign the same disk set to two markets, including across rebuilds."""
    owners = defaultdict(set)
    for key, entry in entries.items():
        owners[frozenset(d["sha1"] for d in entry["set"]["disks"])].add(key)
    pending = {}
    for key, (_, source) in matches.items():
        if key not in entries:
            pending[key] = frozenset(d["sha1"] for d in source["members"])
            owners[pending[key]].add(key)
    return {key: matches[key] for key, hashes in pending.items() if len(owners[hashes]) == 1}


def copy_match(root, folder, platform, release, match):
    info, source = match
    images = []
    multi = platform in {*ROSTER, "x1", "x68000", "pc98"} and info["collection"] == "MESS"
    for disk in source["members"]:
        path = root / disk["path"]
        if path.resolve(strict=True) != path or not path.is_relative_to(root) or not path.name.endswith(".zip"):
            raise ValueError("Invalid local disk path")
        limit = image_limit(Path(disk["member"]).suffix[1:].upper(), platform)
        with ZipFile(path) as z:
            member = z.getinfo(disk["member"])
            if (not multi and len(z.infolist()) != 1) or not 0 < member.file_size == disk["size"] <= limit:
                raise ValueError("Changed source archive")
            image = z.read(member)
        if platform == "ti99" and info["format"] == "RPK" and "offset" in disk:
            image = image[disk["offset"]:disk["offset"] + disk["length"]]
        if sha1(image).hexdigest() != disk["sha1"]:
            raise ValueError("Changed source image")
        images.append(image)
    if platform == "ti99" and info["format"] == "RPK":
        from .ti99 import cartridge
        images = [cartridge(source["board"], images)]
    return write_set(folder, platform, release, info, images, source)
