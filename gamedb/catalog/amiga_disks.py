"""Match verified Amiga floppies to existing regional Hall of Light releases."""

import csv
import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, replace
from hashlib import sha256

from gamedb.config import PROJECT_ROOT

from .computer_disks import (
    AMIGA_FOLDERS,
    LANGUAGES,
    attach_sets,
    disk_summary,
    note_partial,
    packages,
    tosec_default_language,
    variant,
)
from .computer_titles import name_key

EXCLUDED = re.compile(
    r"\b(?:cd32|cdtv|cd(?:[ -]?rom)?|dvd|rip|unreleased|promo|preview|beta|alpha|demo|"
    r"coverdis[ck]|compilation|non[- ]working|incomplete|broken|virus|missing|quarterback)\b", re.IGNORECASE,
)
MODELS = {"aga": "AGA", "ecs": "ECS", "ocs": "OCS", "ocs-aga": "OCS/AGA", "ecs-aga": "ECS/AGA",
          "ocs, ecs": "OCS/ECS", "ocs, aga": "OCS/AGA"}
PUBLISHERS = {
    "virgininteractive": "virgin", "virginmastertronic": "virgin", "ssi": "strategicsimulations",
    "sierraonline": "sierra", "gremlingraphics": "gremlin", "coredesign": "core", "ea": "electronicarts",
    "origin": "originsystems", "ubisoft": "ubi", "lucasfilm": "lucasarts",
}


def _title(value):
    text = name_key(value.replace("&", " and ")).replace("ł", "l")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def _company(value):
    key = _title(re.sub(r"\s*\([^()]*\)$", "", value))
    key = re.sub(r"(?:software|games|entertainment|inc|ltd|gmbh)+$", "", key) or key
    return PUBLISHERS.get(key, key)


def _models(image):
    return next((MODELS[n] for n in image.notes if n in MODELS), "")


@dataclass(frozen=True)
class Edition:
    release: str
    market: str
    record: str
    year: str
    company: str
    disks: int
    languages: frozenset
    hardware: tuple


class Editions:
    def __init__(self, report, ipf):
        self.by_name = defaultdict(set)
        self.by_id = defaultdict(set)
        self.by_game = defaultdict(list)
        self.titles = {}
        preservation = defaultdict(list)
        for ref in ipf:
            if ref["release"] and not ref["bad"]:
                preservation[ref["release"]].append(ref)
        for game in report["software"]:
            slug, = game["recordIds"]
            page = report["records"][slug]
            for name in game["names"]:
                self.by_name[_title(name)].add(slug)
            self.by_id[page["holId"]].add(slug)
            for release in game["releases"]:
                self.titles[release["key"]] = {_title(t) for t in (release["title"], *release["aliases"])}
                # The roster has regional MAME editions even where HOL
                # describes only a worldwide product or a local reissue.
                for ref in preservation[release["key"]]:
                    self.by_game[slug].append(Edition(
                        release["key"], release["region"], ref["id"], ref["year"],
                        _company(ref["publisher"]), len(ref["disks"]), frozenset(), (ref["chipset"],),
                    ))
            for version in page["versions"]:
                self.by_id[version["id"]].add(slug)
                for row in version["releases"]:
                    for release in game["releases"]:
                        # A worldwide row can describe an edition regionalised by
                        # MAME, but cannot override a more specific HOL release.
                        if release.get("releaseIds"):
                            if row["id"] not in release["releaseIds"]:
                                continue
                        elif (row.get("Country") not in {"Worldwide", "Rest of the World", "Rest of Europe", ""}
                              or (row.get("Country") == "Rest of Europe" and release["region"] != "Europe")):
                            continue
                        count = row.get("Disks", "")
                        langs = frozenset(x.strip() for x in row.get("Languages", "").split(",") if x.strip())
                        self.by_game[slug].append(Edition(
                            release["key"], release["region"], row["id"], row.get("Year") or release["year"],
                            _company(row.get("Publisher") or release["publisher"]), int(count) if count.isdigit() else 0,
                            langs, tuple(version["chipsets"]),
                        ))

    def resolve(self, image, anchor, regional):
        games = self.by_name.get(_title(image.title), set())
        if anchor:
            known = self.by_id.get(anchor["hol"], set())
            if len(known) != 1 or (games and not known & games):
                raise ValueError("conflicting Hall of Light ID")
            games = known
        if not games:
            raise ValueError("title")
        candidates = [e for slug in games for e in self.by_game[slug]]
        if regional:
            candidates = [e for e in candidates if e.release == regional["release"]]
        if image.market:
            candidates = [e for e in candidates if e.market == image.market]
        # A localized title such as Out of This World can differ completely
        # from the name of the other market's release (Another World).
        if not image.market and not regional:
            key = _title(image.title)
            if any(key in self.titles[e.release] for e in candidates):
                candidates = [e for e in candidates if any(
                    key.startswith(t) or t.startswith(key) for t in self.titles[e.release]
                )]
        if not candidates:
            raise ValueError("market")
        labels = {_company(p) for p in image.publisher.split(" - ")} - {""}
        matches = [e for e in candidates if e.company in labels]
        if matches:
            candidates = matches
        elif not (regional or (anchor and (image.market or len({e.release for e in candidates}) == 1))):
            raise ValueError("publisher")
        if image.year:
            candidates = [e for e in candidates if (e.year.isdigit() and abs(int(e.year) - int(image.year)) <= 1)
                          or (not e.year.isdigit() and (anchor or regional))]
        elif not (anchor or regional):
            raise ValueError("unknown year")
        if not candidates:
            raise ValueError("year")
        hardware = _models(image)
        if hardware:
            candidates = [e for e in candidates if set(hardware.split("/")).intersection(e.hardware)]
        elif any("AGA" not in e.hardware for e in candidates):
            candidates = [e for e in candidates if "AGA" not in e.hardware]
        if not candidates:
            raise ValueError("chipset")
        # A specific HOL release supplies disk totals and language evidence
        # that the draft's broad publisher field alone cannot overrule.
        detailed = {e.release for e in candidates if e.record.isdecimal()}
        candidates = [e for e in candidates if e.release not in detailed or e.record.isdecimal()]
        if image.languages or image.language_count:
            langs = set(image.languages)
            candidates = [e for e in candidates if not e.languages or (
                langs <= e.languages and (not image.language_count or len(e.languages) == image.language_count))]
            if not candidates:
                raise ValueError("language")
        candidates = tosec_default_language(image, candidates)
        if len({e.release for e in candidates}) != 1:
            raise ValueError("ambiguous release")
        # A standalone image is never proof of a repack. A named OpenRetro
        # variant can establish a different disk total for a complete crack.
        counts = {e.disks for e in candidates if e.disks}
        if counts and image.total not in counts and not (anchor and variant(image) == "cracked"):
            raise ValueError("disk count")
        return candidates


def _signature(disks):
    return tuple(sorted((d["sha1"], d["size"]) for d in disks))


def _reviewed_sets():
    """Pin mixed-label ADF sets to the exact disk order and regional release reviewed."""
    result = {}
    with (PROJECT_ROOT / "reference/amiga_adf_sets.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            hashes = tuple(row["ordered_sha1"].split())
            if (len(hashes) < 2 or len(set(hashes)) != len(hashes) or hashes in result
                    or not all(re.fullmatch("[a-f0-9]{40}", h) for h in hashes)
                    or len(row["volumes"].split(" / ")) != len(hashes)
                    or not re.fullmatch("[a-f0-9]{32}", row["release"])):
                raise ValueError(f"Invalid reviewed Amiga disks for {row['edition']}")
            result[hashes] = row
    return result


def _ipf_order(disks, ref):
    if ref:
        by_hash = {d["sha1"]: d for d in disks}
        ordered = [by_hash[h] for h, _ in ref["disks"]]
        # Some software lists put the data disk before the program disk.
        if "(Data Disk)" in ordered[0]["member"]:
            ordered.sort(key=lambda d: "(Program Disk)" not in d["member"])
        return ordered
    if len(disks) == 1:
        return disks
    # Libretro proves the first disk's market. For the remaining disks require
    # a single complete No-Intro archive with unambiguous numbered members.
    numbered = {}
    for d in disks:
        label = re.fullmatch(re.escape(d["archive"][:-4]) + r" \(Disk (\d+|[A-Z])\)\.ipf",
                             d["member"], re.IGNORECASE)
        if not label:
            raise ValueError("unknown disk order")
        n = int(label[1]) if label[1].isdigit() else ord(label[1].upper()) - 64
        numbered[n] = d
    if sorted(numbered) != list(range(1, len(disks) + 1)):
        raise ValueError("non-contiguous disks")
    return [numbered[i] for i in sorted(numbered)]


def _rank(item):
    # A known ADF variant avoids an extra IPF reader. A clean preservation
    # image comes before an uncorroborated ADF or a trainer.
    trained = item["variant"] == "modified"
    return ("puae" not in item, trained, not item.get("documentedVariant") and item["format"] != "IPF",
            item["format"] == "IPF", any(f.startswith("a") for f in item["flags"]),
            item["variant"] != "cracked", len(item["flags"]), item["disks"][0]["archive"].casefold(), item["key"])


def _combine(parts, anchor):
    parts = sorted(parts, key=lambda p: p[1])
    first = parts[0][0]
    if [p[1] for p in parts] != list(range(1, first.total + 1)):
        raise ValueError("incomplete")
    for image, _, _ in parts:
        if replace(image, flags=first.flags, notes=first.notes) != first or _models(image) != _models(first):
            raise ValueError("conflicting disks")
    languages = first.languages
    if anchor and anchor["languages"] and not languages:
        languages = tuple(LANGUAGES.get(c.strip(), c.strip()) for c in anchor["languages"].split(","))
    image = replace(first, languages=languages,
                    flags=tuple(dict.fromkeys(f for p, _, _ in parts for f in p.flags)),
                    notes=tuple(dict.fromkeys(n for p, _, _ in parts for n in p.notes)))
    return image, [disk for _, _, disk in parts]


def link_disks(data, report, rows, sources, *, reviews=None):
    """Attach complete sets to release keys without adding any works or markets."""
    if data["platform"] != "amiga" or report["platform"] != "amiga" or sources["roster"] != report["input"]["sha256"]:
        raise ValueError("Mismatched Amiga roster and floppy references")
    releases = {r["key"]: r for g in data["games"] for r in g["releases"]}
    if len(releases) != data["summary"]["releases"]:
        raise ValueError("Non-unique Amiga release keys")
    index = Editions(report, sources["ipf"])
    reviews = _reviewed_sets() if reviews is None else reviews
    ipf = defaultdict(list)
    for ref in sources["ipf"]:
        ipf[tuple(sorted(map(tuple, ref["disks"])))].append(ref)
    regional = {ref["sha1"]: ref for ref in sources["regional"]}
    if len(regional) != len(sources["regional"]):
        raise ValueError("Conflicting Amiga first-disk references")
    variants = defaultdict(list)
    for ref in sources["variants"]:
        variants[tuple(sorted(map(tuple, ref["disks"])))].append(ref)
    links, adfs = defaultdict(dict), defaultdict(list)
    by_hash = {}
    matches, held = [], []
    partial, used = defaultdict(dict), set()
    with (PROJECT_ROOT / "reference/amiga_puae.csv").open(encoding="utf-8", newline="") as stream:
        observations = {row["set_key"]: row for row in csv.DictReader(stream)}

    def attach(image, disks, release, evidence, chipset=""):
        if not release or release not in releases or (image.market and releases[release]["market"] != image.market):
            raise ValueError("market")
        if len({d["sha1"] for d in disks}) != image.total or sum(d["size"] for d in disks) > 32 * 1024**2:
            raise ValueError("conflicting disks")
        fmt = "IPF" if image.fmt == "SPS" else image.fmt
        key = sha256(json.dumps([release, fmt, disks], sort_keys=True).encode()).hexdigest()
        notes = [n for n in image.notes if n not in MODELS and not (image.fmt == "SPS" and n.isdigit())]
        links[release][key] = {
            "key": key, "format": fmt, "collection": AMIGA_FOLDERS[image.fmt][0],
            "variant": variant(image), "version": image.version, "languages": image.languages,
            "languageCount": image.language_count, "notes": notes, "flags": image.flags, "disks": disks,
            "chipset": _models(image) or chipset, "documentedVariant": "openRetro" in evidence,
        }
        if test := observations.get(key):
            links[release][key]["puae"] = {k: test[k] for k in ("puae", "machine", "kickstart", "observed")}
        matches.append(dict(evidence, key=key, release=release, market=releases[release]["market"]))
        used.add(_signature(disks))

    preservation = []
    for image, pos, disks in packages("amiga", rows, held):
        if (EXCLUDED.search(disks[0]["archive"]) or any("data disk" in n for n in image.notes)
                or any(n in {"docs", "save disk", "hd", "fd installed"} for n in image.notes)):
            held.append({"archive": disks[0]["archive"], "format": image.fmt, "reason": "outside floppy scope"})
        elif image.fmt == "ADF":
            part = image, pos, disks[0]
            adfs[image].append(part)
            by_hash[disks[0]["sha1"], disks[0]["size"]] = part
        else:
            preservation.append((image, disks))

    no_intro = {_signature(disks) for image, disks in preservation if image.fmt == "IPF"}
    for image, disks in preservation:
        key = _signature(disks)
        evidence = {"format": image.fmt, "archives": [disks[0]["archive"]]}
        try:
            if key in used or (image.fmt == "SPS" and key in no_intro):
                raise ValueError("duplicate preservation set")
            refs = ipf.get(key, [])
            if any(r["bad"] for r in refs):
                raise ValueError("bad dump")
            if len(refs) > 1 or (refs and not refs[0]["release"]):
                raise ValueError("unresolved preservation reference")
            if refs:
                ref = refs[0]
                evidence["source"] = ref["id"]
                attach(image, _ipf_order(disks, ref), ref["release"], evidence, ref["chipset"])
            else:
                ordered = _ipf_order(disks, None)
                if image.fmt == "SPS" or not (first := regional.get(ordered[0]["sha1"])):
                    raise ValueError("no preservation reference")
                evidence["source"] = first["id"]
                attach(image, ordered, first["release"], evidence)
        except ValueError as exc:
            held.append(dict(evidence, reason=str(exc)))

    def adf(parts, refs):
        evidence = {"format": "ADF", "archives": sorted(d["archive"] for _, _, d in parts)}
        try:
            if len({v["hol"] for v in refs}) > 1:
                raise ValueError("conflicting Hall of Light ID")
            anchor = refs[0] if refs else None
            if anchor:
                evidence["openRetro"] = anchor["id"]
            incomplete = len({n for _, n, _ in parts}) < parts[0][0].total
            if anchor and incomplete:
                # All referenced digests are present. Conflicting numbering
                # cannot establish coverage for the first disk's region.
                raise ValueError("conflicting disks")
            image, disks = (parts[0][0], []) if incomplete else _combine(parts, anchor)
            review = reviews.get(tuple(d["sha1"] for d in disks))
            if review:
                evidence["volumes"] = review["volumes"]
                # Retain exact OpenRetro file lists whose former HOL IDs are
                # absent only if the current release resolves independently.
                if anchor and review["legacy_hol"] == anchor["hol"] and not index.by_id.get(anchor["hol"]):
                    anchor = None
            first = regional.get(disks[0]["sha1"]) if disks else None
            if first:
                evidence["source"] = first["id"]
            editions = index.resolve(image, anchor, first)
            release = editions[0].release
            if review and release != review["release"]:
                raise ValueError("reviewed edition changed")
            evidence.update(records=sorted({e.record for e in editions}), release=release)
            if incomplete:
                note_partial(partial, release, image, (n for _, n, _ in parts))
                raise ValueError("incomplete")
            hardware = {"/".join(e.hardware) for e in editions}
            attach(image, disks, release, evidence, next(iter(hardware)) if len(hardware) == 1 else "")
        except ValueError as exc:
            held.append(dict(evidence, reason=str(exc)))

    # Explicit file lists may combine a marked boot disk and shared data
    # disks. Never infer a pairing solely from complementary disk numbers.
    for key, refs in variants.items():
        if all(d in by_hash for d in key):
            adf([by_hash[d] for d in key], refs)
    by_digest = {h: part for (h, _), part in by_hash.items()}
    for hashes, review in reviews.items():
        if review["legacy_hol"] or not all(h in by_digest for h in hashes):
            continue
        parts = [by_digest[h] for h in hashes]
        if tuple(n for _, n, _ in parts) != tuple(range(1, len(parts) + 1)):
            continue
        key = _signature(d for _, _, d in parts)
        if key not in variants and key not in used:
            adf(parts, [])
    for parts in adfs.values():
        key = _signature(d for _, _, d in parts)
        if key not in variants and key not in used:
            adf(parts, [])
    attach_sets(releases, links, partial, _rank)
    for row in releases.values():
        row["diskChipsets"] = {
            fmt: sorted({model for item in row["diskSets"] if item["format"] == fmt
                         for model in item["chipset"].split("/") if model})
            for fmt in row["diskFormats"]
        }
    return {"summary": disk_summary(data, releases), "matches": matches, "held": held}
