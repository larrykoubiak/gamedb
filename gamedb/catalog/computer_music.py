"""Link existing SNDH and UnExoticA inventory keys to computer works, without copying audio."""

import csv
import re
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from struct import iter_unpack

from gamedb.config import PROJECT_ROOT
from gamedb.exo.works import credit
from gamedb.vgm import uade
from gamedb.vgm.archives import UnreadableMember, open_vgm_location, packed_locations
from gamedb.vgm.inventory import AMIGA, ST, scan
from gamedb.vgm.matching import reviewed_titles, spelling_key
from gamedb.vgm.modules import module_subsongs, openmpt

from .computer_releases import title_first
from .hall_of_light import _title

COLLECTIONS = {
    "amiga": (AMIGA, "UnExotica", Path("UnExotica/Game")),
    "atarist": (ST, "sndh_lf", Path("sndh_lf")),
}
CHIPSET_SUFFIX = re.compile(r"\s+[\[(](?:AGA|ECS|OCS)[\])]$", re.IGNORECASE)
SNDH_TAG = re.compile(rb"(TITL|COMM|YEAR)([^\x00]{1,180})\x00")
TRACK_FIELDS = ("key", "name", "format", "source_path", "size_bytes", "mtime_ns",
                "member_no", "member_name", "archive_format", "archive_size_bytes",
                "subsongs", "defaultSubsong", "subsongDurationsMs", "subsongNumbers", "replay")
MODULE_FORMATS = {"mod", "med", "okt", "sfx"}
MUSICIAN_ALIASES = {
    # https://www.mobygames.com/person/37688/jochen-hippel/
    "madmax": "hippeljochen",
    # https://www.mobygames.com/person/133582/matthew-simmonds/
    "4mat": "simmondsmatthew",
    # Recurring spellings in the SNDH headers and Atarimania credits.
    "kenlegace": "lagaceken",
    "orallcornelius": "cornelliusorall",
    "barrymurray": "murrybarry",
    "stevewheterill": "wetherillsteve",
}


def _sndh_tags(path, track=None):
    with path.open("rb") as stream:
        header = stream.read(4096).partition(b"HDNS")[0]
    if b"SNDH" not in header[:32]:
        return {}
    if track is not None:
        # SNDH indices are one-based. Ignore lookalike tags inside credits.
        tags, _, frames = header.partition(b"FRMS")
        tags = SNDH_TAG.sub(b"", tags)
        total = re.search(rb"##(\d{2})", tags)
        first = re.search(rb"!#(\d{2})", tags)
        count = int(total[1]) if total else 1
        start = int(first[1]) if first else 1
        if count:
            track.update(subsongs=count, defaultSubsong=start if 1 <= start <= count else 1)
            rate = re.search(rb"(?:T[ABCD]|!V)(\d+)\x00", tags)
            if rate and int(rate[1]) and len(frames) >= 4 * count and frames[4 * count:] in (b"", b"\x00"):
                track["subsongDurationsMs"] = [
                    round(n * 1000 / int(rate[1])) if n else None
                    for n, in iter_unpack(">I", frames[:4 * count])
                ]
    fields = {b"TITL": "title", b"COMM": "composer", b"YEAR": "year"}
    return {fields[key]: value.decode("latin-1").strip() for key, value in SNDH_TAG.findall(header)}


def music_inventory(root, platform):
    albums = scan(root, subdirectory=COLLECTIONS[platform][2])
    if platform == "atarist":
        for album in albums:
            if album.match_basis == "sndh_long_filename":
                track = next((a for a in album.assets if a["format"] == "sndh"), None)
                if track:
                    album.source_evidence.update(_sndh_tags(root / track["source_path"], track))
    return albums


def _probe_modules(root, tracks):
    has_uade = uade.executable().is_file()
    by_archive = defaultdict(list)
    for track in tracks:
        if (track["format"] in MODULE_FORMATS and openmpt() and track.get("archive_format") == "lha"
                or has_uade and uade.eligible(track)):
            by_archive[track["source_path"]].append(track)
    for members in by_archive.values():
        try:
            for track, stream in packed_locations(root, members):
                try:
                    if track["format"] in MODULE_FORMATS:
                        track.update(module_subsongs(stream.read()))
                    else:
                        track.update(uade.module_subsongs(stream.read(), track["format"]))
                except ValueError:
                    # Preserve the inventory reference without inventing a count.
                    continue
        except UnreadableMember:
            # A damaged member must not mark the rest of the set playable.
            continue


def _music_name(value):
    # Keep plus editions distinct and use the project's Roman numeral normalization.
    name = title_first(CHIPSET_SUFFIX.sub("", value))
    name = re.sub(r"^(.+) \((le|la|les|der|das|die|el|los|il|lo|gli|las|un|une|l[’'])\)$",
                  r"\2 \1", name, flags=re.IGNORECASE)
    return _title(spelling_key(name.replace("+", " plus ")))


def _st_variants(name):
    # Only use these secondary names with a matching musician. Keep numerals,
    # edition markers and plus signs, which can distinguish sequels.
    name = title_first(name)
    name = re.sub(r"(?i)^(?:the|a|an) +", "", name)
    name = re.sub(r"(?i)(?: - | +)(?:intro|main|loader|title(?: music)?|in game|levels|digi)$", "", name)
    yield _music_name(name)
    if " - " in name:
        head, _, tail = name.partition(" - ")
        yield _music_name(head)
        if len(head) <= 5 and head.isupper():
            yield _music_name(tail)


def _artist(value):
    key = _title(value.split(" (")[0])
    return MUSICIAN_ALIASES.get(key, key)


def _artist_names(value):
    family, _, given = value.partition(", ")
    names = {_artist(value)}
    if given:
        names.add(_artist(f"{given} {family}"))
    if "ü" in value.casefold():
        names.add(_artist(value.casefold().replace("ü", "ue")))
    return names


def _publisher(value):
    return credit(value.partition(" [")[0].partition(" (")[0])


def _amiga_variants(name):
    for alias in re.split(" AKA | / ", name):
        label = re.sub(r" \((Box|Disk|Manual|Title Screen)\)$", "", alias, flags=re.IGNORECASE)
        yield _music_name(label)
        yield _music_name(re.split(": | - ", label, maxsplit=1)[0])


def mark_duplicate_sets(root, games):
    """Preserve both inventory links, but show identical regional albums only once."""
    for game in games:
        groups = defaultdict(list)
        for album in game.get("soundtrackLinks", ()):
            tracks = [t for t in album["tracks"] if t.get("subsongs")]
            if tracks:
                signature = tuple(sorted((t["format"], t["size_bytes"]) for t in tracks))
                groups[signature].append((album, tracks))
        for group in groups.values():
            if len(group) < 2:
                continue
            seen = {}
            for album, tracks in group:
                digests = []
                for track in tracks:
                    with open_vgm_location(root, track) as stream:
                        digests.append(sha256(stream.read()).digest())
                identity = tuple(sorted(digests))
                if identity in seen:
                    album["duplicateOf"] = seen[identity]
                else:
                    seen[identity] = album["key"]


def _amiga_match(album, names, candidates, qualified, publishers, musicians, years, shortened):
    # UnExoticA game notes sometimes use an unqualified title shared by
    # unrelated games, e.g. Defcom and Psygnosis both released an Arena.
    publisher = _publisher(album.source_evidence.get("publisher", ""))
    artist = _artist(" ".join(reversed(Path(album.source_name).parts[-2].split("_"))))
    year = album.source_evidence.get("year", "")
    pool = candidates | set().union(*(qualified.get(_music_name(name), set()) for name in names))
    if not pool:
        # Some notes join all aliases in a single comma-separated field.
        # A partial name needs both the musician and a release detail.
        variants = [album.title, *(part.strip() for n in album.aliases for part in n.split(","))]
        partial = set().union(*(shortened.get(_music_name(n), set()) for n in variants))
        matches = {w for w in partial if artist and artist in musicians[w]
                   and ((publisher and publisher in publishers[w]) or (year.isdecimal() and int(year) in years[w]))}
        return matches, "alternate_title_and_composer"
    credited = {work for work in pool if artist and artist in musicians[work]}
    published = {work for work in pool if publisher and publisher in publishers[work]}
    if credited and published and credited.isdisjoint(published):
        return set(), "Publisher and composer disagree"
    if credited:
        return credited & published or credited, "title_and_composer"
    if published:
        return published, "title_and_publisher"
    # A port can postdate the original. Hold much larger gaps for review.
    if (year.isdecimal() and candidates and all(years[k] for k in candidates)
            and all(abs(y - int(year)) > 2 for k in candidates for y in years[k])):
        return set(), "Year differs"
    return candidates, album.match_basis


def _st_match(album, names, candidates, shortened, musicians, years):
    folder = Path(album.source_name).parts[1]
    composer = _artist(folder)
    year = album.source_evidence.get("year", "")
    tag = album.source_evidence.get("title", "")
    # Ninja Remix is itself the commercial title.
    if ("/SID/" in album.source_name or re.search(r"\b(?:cover|sid)\b", tag, re.IGNORECASE)
            or re.search(r"\bremix\b", tag, re.IGNORECASE) and not candidates):
        return set(), "Alternate arrangement"
    if composer == "unknowncomposer":
        composer = ""
    # A missing subtitle is acceptable only with a corroborating composer.
    pool = candidates or set().union(*(shortened.get(n, set()) for name in names for n in _st_variants(name)))
    artists = {composer, *(_artist(s) for s in album.source_evidence.get("composer", "").split(" & "))}
    artists -= {"", "unknown", "unknowncomposer"}
    credited = {work for work in pool if artists & musicians[work]}
    if not candidates and not credited:
        return set(), "No corroborated title"
    possible = credited or candidates
    if re.fullmatch(r"\d{4}", year) and all(years[work] for work in possible):
        # A credited game score may predate the ST release. Keep a tighter
        # window for matches without an independent musician credit.
        window = 2 if candidates and credited else 1
        possible = {work for work in possible if any(abs(y - int(year)) <= window for y in years[work])}
        if not possible:
            return set(), "Year differs"
        # Accept abbreviated first names only with a full title, agreeing
        # year and identical surname, e.g. Denman_Chris and Denman, Christopher.
        family, _, given = folder.partition("_")
        if not credited and len(family) >= 4 and len(given) >= 3:
            prefix = _artist(family + given[:3])
            credited = {work for work in possible if any(name.startswith(prefix) for name in musicians[work])}
            if credited:
                return credited, "title_year_and_abbreviated_credit"
    elif not credited and len(possible) == 1:
        return set(), "No year or composer confirmation"
    if artists and not credited and any(musicians[work] for work in possible):
        return set(), "Composer differs"
    return possible, "title_and_composer" if credited else "title_and_year"


def link_music(platform, games, albums, pages, *, root=None):
    system, collection, _ = COLLECTIONS[platform]
    reviews = reviewed_titles()
    if platform == "atarist":
        with (PROJECT_ROOT / "reference/atarist_sndh_titles.csv").open(encoding="utf-8", newline="") as stream:
            st_titles = {row["sndh"]: row["title"] for row in csv.DictReader(stream)}
    titles = defaultdict(set)
    shortened, musicians, years = defaultdict(set), defaultdict(set), defaultdict(set)
    qualified, publishers = defaultdict(set), defaultdict(set)
    for work_key, game in games.items():
        for name in game["names"]:
            if key := _music_name(name):
                titles[key].add(work_key)
            if platform == "atarist":
                for variant in _st_variants(name):
                    if variant:
                        shortened[variant].add(work_key)
        if platform == "atarist":
            for record in game["recordIds"]:
                facts = pages.get(record, {}).get("fields", {})
                for artist in facts.get("Musician(s)", ()):
                    musicians[work_key].update(_artist_names(artist))
                years[work_key].update(int(s) for s in facts.get("Year", ()) if s.isdecimal())
        else:
            for record in game["recordIds"]:
                page = pages.get(record, {})
                if page.get("year", "").isdecimal():
                    years[work_key].add(int(page["year"]))
                for version in page.get("versions", ()):
                    musicians[work_key].update(_artist(s) for s in version["credits"].get("Audio", ()))
                    for release in version["releases"]:
                        publishers[work_key].add(_publisher(release.get("Publisher", "")))
                        if release.get("Year", "").isdecimal():
                            years[work_key].add(int(release["Year"]))
            for name in game["names"]:
                for variant in _amiga_variants(name):
                    if len(variant) >= 4:
                        shortened[variant].add(work_key)
                match = re.fullmatch(r"(.+) \(([^()]+)\)", name)
                if match and _publisher(match[2]) in publishers[work_key]:
                    qualified[_music_name(match[1])].add(work_key)

    stats, formats, unresolved, linked = Counter(), Counter(), [], set()
    titles_by_format = defaultdict(set)
    sequences = defaultdict(Counter)
    for album in albums:
        if (album.collection != collection or album.system != system or album.review_only or album.issues
                or album.match_basis not in {"sndh_long_filename", "unexotica_game_notes"}):
            continue
        tracks = [a for a in album.assets if a["kind"] == "track"
                  and (platform == "amiga" or a["format"] == "sndh")]
        if platform == "amiga":
            # StarTrekker .nt companions store instruments for the identically
            # named module in the same archive, and cannot play independently.
            paths = {a.get("member_name") for a in tracks}
            tracks = [a for a in tracks if not (
                a["format"] == "mod" and (path := a.get("member_name"))
                and path.lower().endswith(".nt") and path[:-3] in paths
            )]
        if not tracks:
            stats["withoutIndexedTracks"] += 1
            continue
        stats["eligibleSets"] += 1
        names = [album.title, *album.aliases]
        review = reviews.get((collection, album.source_name))
        if review and (not review["catalog_title"] or _music_name(review["catalog_title"]) in titles):
            names = [review["catalog_title"]]
        else:
            review = None
        candidates = set().union(*(titles.get(_music_name(name), set()) for name in names))
        matching, basis = candidates, "reviewed" if review else album.match_basis
        if platform == "atarist" and not review:
            # Reviewed spelling and subtitle variants still need a corroborating credit.
            alternate = st_titles.get(album.source_name.removeprefix("sndh_lf/"))
            if alternate and (hits := titles.get(_music_name(alternate))):
                names = [alternate]
                candidates = hits
            # SNDH filenames often truncate titles. Prefer an intact filename,
            # then try the embedded title with the same credit and year checks.
            if not candidates and (tag := album.source_evidence.get("title")):
                names.append(tag)
                candidates = titles.get(_music_name(tag), set())
            matching, basis = _st_match(album, names, candidates, shortened, musicians, years)
            if alternate and matching and basis != "title_and_composer":
                matching, basis = set(), "Reviewed spelling without corroborating composer"
        if platform == "amiga" and not review:
            # Game notes can mention a second game sharing music. Prefer the
            # actual title before considering these weaker aliases.
            if exact := titles.get(_music_name(album.title)):
                candidates = exact
                names = [album.title]
            matching, basis = _amiga_match(
                album, names, candidates, qualified, publishers, musicians, years, shortened,
            )
        if len(matching) != 1:
            if matching or candidates:
                reason = "Ambiguous title" if matching else basis
                unresolved.append({"key": album.key, "title": album.title, "reason": reason,
                                   "sourceName": album.source_name, "sourceEvidence": album.source_evidence,
                                   "candidates": sorted(matching or candidates)})
                stats["review"] += 1
            else:
                stats["unmatched"] += 1
            continue
        work_key, = matching
        item = games[work_key]
        if platform == "amiga" and root is not None:
            _probe_modules(root, tracks)
        for track in tracks:
            if count := track.get("subsongs"):
                sequences[track["format"]].update(files=1, multiple=int(count > 1), subtunes=count)
        selected = next((name for name in names if work_key in titles.get(_music_name(name), ())), album.title)
        kinds = Counter(a["format"] for a in tracks)
        item.setdefault("soundtrackLinks", []).append({
            "key": album.key, "title": album.title, "collection": collection,
            "basis": basis, "matchedTitle": selected,
            "sourceName": album.source_name, "sourceEvidence": album.source_evidence,
            "releases": [row["key"] for row in item["releases"]], "formats": dict(sorted(kinds.items())),
            "files": sorted({a["source_path"] for a in tracks if a.get("source_path")}),
            "tracks": [{k: asset[k] for k in TRACK_FIELDS if k in asset} for asset in tracks],
        })
        stats["sets"] += 1
        stats["tracks"] += len(tracks)
        linked.add(work_key)
        formats.update(kinds)
        for fmt in kinds:
            titles_by_format[fmt].add(work_key)
    if platform == "amiga" and root is not None:
        mark_duplicate_sets(root, games.values())
    return {**stats, "titles": len(linked), "formats": dict(sorted(formats.items())),
            "subtunesByFormat": {fmt: dict(counts) for fmt, counts in sorted(sequences.items())},
            "titlesByFormat": {fmt: len(keys) for fmt, keys in sorted(titles_by_format.items())}}, unresolved
