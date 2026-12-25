"""Inventory, filename checks and release summaries for computer floppies."""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import text

from gamedb.derive.parser import parse_archive_name
from gamedb.derive.parser.classifier import classify_tags

from .computer_platforms import ROSTER

# Paths relative to GAMEDB_ROM_ROOT. Only standalone disks with matching
# commercial releases qualify. Compilation menus require separate evidence.
ST_FOLDERS = {
    "IPF": ("No-Intro", "roms/No-Intro/Atari - ST"),
    "STX": ("TOSEC", "isos/TOSEC/Atari/ST/Games/[STX]"),
    "ST": ("TOSEC", "isos/TOSEC/Atari/ST/Games/[ST]"),
}
ST_EXTRA_FOLDERS = {
    category: {fmt: ("TOSEC", f"isos/TOSEC/Atari/ST/{category}/[{fmt}]") for fmt in ("ST", "STX")}
    for category in ("Educational", "Applications")
}
ST_MENU_FOLDER = "isos/TOSEC/Atari/ST/Compilations/Games/[ST]"
AMIGA_FOLDERS = {
    "IPF": ("No-Intro", "roms/No-Intro/Commodore - Amiga"),
    "ADF": ("TOSEC", "isos/TOSEC/Commodore/Amiga/Games/[ADF]"),
    "SPS": ("TOSEC", "isos/TOSEC/Commodore/Amiga/Games/SPS"),
}
FOLDERS = {"atarist": ST_FOLDERS, "amiga": AMIGA_FOLDERS}
MAX_DISKS = {**dict.fromkeys(ROSTER, 20),
             "atarist": 16, "amiga": 20, "pc98": 22, "x1": 20, "x68000": 20, "atari8": 20, "c64": 20}
MARKETS = {"JP": "Japan", "EU": "Europe", "GB": "United Kingdom", "US": "United States", "ES": "Spain",
           "DE": "Germany", "FR": "France", "IT": "Italy", "NL": "Netherlands",
           "AU": "Australia", "FI": "Finland", "SE": "Sweden", "PL": "Poland", "DK": "Denmark",
           "CZ": "Czechia", "TR": "Turkey", "AT": "Austria", "NO": "Norway"}
LANGUAGES = {"en": "English", "fr": "French", "de": "German", "es": "Spanish",
             "it": "Italian", "nl": "Dutch", "pl": "Polish", "sv": "Swedish", "da": "Danish",
             "cs": "Czech", "tr": "Turkish", "no": "Norwegian", "fi": "Finnish", "pt": "Portuguese"}
BAD = re.compile(r"missing|never released|no commercial release|pre-release|unregistered|uncertain|"
                 r"needs cartouche|99%|^demo\b|^FW$|^needs .*disk|^coverdis[ck]\b|^Falcon$", re.IGNORECASE)
MODIFIED = re.compile(r"no title screen|infinite lives|censored|protection removed|different (?:intro|crack)", re.IGNORECASE)
PART = re.compile(r"Dis[ck] (\d+) of (\d+)", re.IGNORECASE)
ROLE = re.compile(
    r"Boot|Bootable|Intro|Game|Datas?|Book|Graphics|Mission|Fr docs|(?:Game|Utility|Data|Tools|Boot) disk|"
    r"Level|Scenery Disk \d+|Disks? [A-Z0-9](?:(?: - | and )[A-Z0-9])?", re.IGNORECASE,
)


def inventory(connection, platform):
    # A left join keeps incomplete packages visible to the completeness check.
    directories = [folder for _, folder in FOLDERS[platform].values()]
    if platform == "atarist":
        directories.append(ST_MENU_FOLDER)
        directories.extend(folder for sources in ST_EXTRA_FOLDERS.values() for _, folder in sources.values())
    return connection.execute(text("""
        SELECT p.id, p.source_collection, p.resolved_path, p.staged_file_count,
               f.member_path, f.sha1_hex, f.sha1_verified, f.size
        FROM catalog.package p LEFT JOIN catalog.package_file f ON f.package_id = p.id
        WHERE p.source_collection IN ('TOSEC', 'No-Intro')
          AND p.resolved_path LIKE ANY(:folders)
        ORDER BY p.resolved_path, f.member_path
    """), {"folders": ["/mnt/synology/" + path + "/%" for path in directories]}).mappings()


@dataclass(frozen=True)
class Image:
    title: str
    fmt: str
    market: str
    languages: tuple
    language_count: int
    publisher: str
    year: str
    version: str
    flags: tuple
    notes: tuple
    total: int


def parse_image(platform, fmt, name, count):
    source = "TOSEC" if platform not in FOLDERS else FOLDERS[platform][fmt][0]
    parsed = parse_archive_name(source, name)
    if parsed.issues or len(parsed.records) != 1:
        raise ValueError("multi-title or malformed")
    classified = classify_tags(source, name, parsed.tags)
    if set(classified.issues) - {"unclassified_tags"}:
        raise ValueError("unparsed")
    flags, notes, languages = [], [], ()
    title = parsed.title_candidate
    publisher = year = market = version = ""
    language_count = 0
    position, total = 1, count
    numbered = False
    for raw, tag in zip(parsed.tags, classified.tags, strict=True):
        kind, value, details = tag["category"], raw["value"], tag.get("details", {})
        if kind in {"copyright_status", "demo", "release_status", "license"}:
            raise ValueError("non-retail")
        if kind == "release_date":
            year = value[:4] if value[:4].isdigit() else ""
        elif kind == "version":
            version = value
        elif kind == "publisher":
            publisher = value
        elif kind == "region":
            codes = details["codes"]
            if len(codes) != 1 or codes[0] not in MARKETS or market:
                raise ValueError("unknown market")
            market = MARKETS[codes[0]]
        elif kind == "language":
            languages = tuple(LANGUAGES.get(c.lower(), c) for c in details.get("codes", ()))
            language_count = details.get("count", 0)
        elif kind in {"dump_modification", "dump_status"}:
            if details.get("code") in {"bad", "virus", "overdump", "underdump"}:
                raise ValueError("bad dump")
            flags.append(value)
        elif part := PART.fullmatch(value):
            if numbered or fmt == "IPF":
                raise ValueError("ambiguous disk numbering")
            position, total = map(int, part.groups())
            numbered = True
        elif numbered and (ROLE.fullmatch(value) or fmt == "ADF" and kind in {"media", "media_label", "unknown"}):
            # Per-disk role, e.g. (Disk 1 of 4)(Boot), (Disk 2 of 4)(Disk A).
            continue
        elif kind == "media" or re.search(r"^Dis[ck] \w+ of ", value, re.IGNORECASE):
            raise ValueError("unknown disk total")
        elif fmt == "IPF" and value.lower().startswith("data disk -"):
            # A separately sold expansion must match its own catalogue title.
            title += " (" + value + ")"
        elif BAD.search(value) or re.match(r"Data Disk -|^Intro Disk", value, re.IGNORECASE):
            raise ValueError("ineligible or incomplete")
        else:
            notes.append(value.casefold())
    if not 1 <= position <= total <= MAX_DISKS[platform]:
        raise ValueError("invalid disk numbering")
    return Image(title, fmt, market, languages, language_count, publisher,
                 year, version, tuple(flags), tuple(notes), total), position


def tosec_default_language(image, candidates):
    """Use TOSEC's untagged English/neutral convention only to resolve a language split."""
    if (image.fmt not in {"ST", "STX", "ADF"} or image.market or image.languages or image.language_count
            or any(re.match(r"^tr\d*( |$)", f) for f in image.flags)
            or len({e.release for e in candidates}) < 2):
        return candidates
    english = [e for e in candidates if "English" in e.languages]
    # A competing release with unknown language or with English support
    # could contain exactly the same program, even in a different country.
    possible = {e.release for e in candidates if not e.languages or "English" in e.languages}
    return english if english and len(possible) == 1 else candidates


def verified_archives(rows, sources, held):
    archives = defaultdict(list)
    folders = {("/mnt/synology/" + folder, source): fmt for fmt, (source, folder) in sources.items()}
    for row in rows:
        path = Path(row["resolved_path"])
        if fmt := folders.get((str(path.parent), row["source_collection"])):
            archives[fmt, path.name, row["id"]].append(row)
    for (fmt, name, _), files in archives.items():
        try:
            if (not name.endswith(".zip") or name.startswith("[MIA]") or len(files) != files[0]["staged_file_count"]
                    or (fmt not in {"IPF", "SPS"} and len(files) != 1)):
                raise ValueError("missing or incomplete archive")
            suffix = ".ipf" if fmt == "SPS" else "." + fmt.lower()
            members = []
            for row in files:
                member = row["member_path"] or ""
                if fmt == "SPS" and member.lower().endswith((".xml", ".png", ".jpg", ".pdf", ".info", ".ipx")):
                    continue
                if (not row["sha1_verified"] or not re.fullmatch(r"[a-fA-F0-9]{40}", row["sha1_hex"] or "")
                        or not member.lower().endswith(suffix) or "/" in member or "\\" in member
                        or not 0 < (row["size"] or 0) <= 8 * 1024**2):
                    raise ValueError("unverified member")
                members.append({"archive": name, "member": member, "sha1": row["sha1_hex"].lower(), "size": row["size"]})
        except ValueError as exc:
            held.append({"format": fmt, "archive": name, "reason": str(exc)})
            continue
        yield fmt, name, members


def packages(platform, rows, held, *, sources=None):
    for fmt, name, members in verified_archives(rows, FOLDERS[platform] if sources is None else sources, held):
        try:
            image, position = parse_image(platform, fmt, name, len(members))
        except ValueError as exc:
            held.append({"format": fmt, "archive": name, "reason": str(exc)})
            continue
        yield image, position, members


def variant(image):
    if any(re.match(r"^(?:m|t|h|p|tr|f)\d*( |$)", f) for f in image.flags) or any(
        MODIFIED.search(n) for n in image.notes
    ):
        return "modified"
    if any(f.startswith("cr") for f in image.flags):
        return "cracked"
    return "unmarked"


def note_partial(partial, release, image, positions):
    # These are sightings, never permission to combine different editions.
    partial[release].setdefault((image.fmt, image.total), set()).update(positions)


def attach_sets(releases, links, partial, rank):
    for release, row in releases.items():
        row.pop("diskSets", None)
        row.pop("preferredDiskSet", None)
        row.pop("diskCoverage", None)
        row.pop("diskMenu", None)
        sets = sorted(links[release].values(), key=rank)
        row["diskStatus"] = "available" if sets else "partial" if release in partial else "missing"
        row["diskFormats"] = list(dict.fromkeys(s["format"] for s in sets))
        if sets:
            row["diskSets"] = sets
            row["preferredDiskSet"] = sets[0]["key"]
            if any(s.get("menu") for s in sets):
                row["diskMenu"] = True
        elif release in partial and len(partial[release]) == 1:
            # Only give disk numbers when there is a single format and disk count.
            ((fmt, total), seen), = partial[release].items()
            row["diskCoverage"] = {"format": fmt, "total": total,
                                   "unmatched": sorted(set(range(1, total + 1)) - seen)}


def disk_summary(data, releases):
    statuses = Counter(r["diskStatus"] for r in releases.values())
    stats = {"sets": sum(len(r.get("diskSets", ())) for r in releases.values()),
             "games": sum(any(r.get("diskSets") for r in g["releases"]) for g in data["games"]),
             "addonReleases": sum(bool(r.get("diskSets")) for r in releases.values() if "addonKey" in r),
             "releases": dict(statuses),
             "preferredFormats": dict(Counter(r["diskSets"][0]["format"] for r in releases.values() if r.get("diskSets"))),
             "preferredVariants": dict(Counter(r["diskSets"][0]["variant"] for r in releases.values() if r.get("diskSets")))}
    data["summary"]["diskImages"] = stats
    return stats
