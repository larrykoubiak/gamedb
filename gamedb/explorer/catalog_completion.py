"""Measure title coverage across published V2 retail catalogs."""

from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from functools import cache

from gamedb.catalog.disc_catalog import DISC_ADDON_PARENTS
from gamedb.catalog.manuals import manual_key
from gamedb.catalog.retail import (
    HANDHELD_CATALOG_PLATFORMS, V2_CATALOG_PLATFORMS, published_platforms_sql, retail_tables,
)
from gamedb.catalog.translations import translation_roots

from .manuals import manual_location, manual_roots
from .related_media import translation_inventory_counts


METRICS = {
    "roms": "ROM completion",
    "artwork": "Linked artwork",
    "boxArt": "Linked box art",
    "manuals": "Local manuals",
    "soundtracks": "Indexed soundtracks",
    "onDemandSoundtracks": "On-demand soundtrack sources",
}
TRANSLATION_FIELDS = {"localTranslations": "Local translations", "availableTargetRoms": "Available target ROMs"}


def _catalog_counts(catalog, manual_root, soundtracks, patch_roots):
    @cache
    def has_manual(url):
        return manual_location(manual_root, manual_key(url)) is not None

    counts = Counter(platforms=1, titles=len(catalog["games"]))
    markets = set()
    verified_signatures = set()
    for game in catalog["games"]:
        releases = game["releases"]
        markets.update(release["market"] for release in releases)
        matched = [release for release in releases if release["status"] == "matched"]
        original = bool(matched)
        for release in matched:
            verified_signatures.update(archive["signature"] for archive in release.get("archives", ()))
            verified_signatures.update(arcade["installSignature"] for arcade in release.get("arcadeSets", ())
                                       if arcade.get("complete") and arcade.get("installSignature"))
        prepatched_only = not original and any(
            variant.get("archiveNames") and variant.get("installManifestUrl")
            for release in releases for variant in release.get("translations", ())
        )
        counts["originalMatches"] += original
        counts["prepatchedOnly"] += prepatched_only
        counts["roms"] += original or prepatched_only
        counts["artwork"] += any(release.get("artwork") for release in releases)
        counts["boxArt"] += any(release.get("artwork", {}).get("boxart") for release in releases)
        counts["manuals"] += any(has_manual(manual["url"]) for release in releases
                                 for manual in release.get("manuals", ()) if manual.get("url"))
        counts["soundtracks"] += any(link["key"] in soundtracks for link in game.get("soundtrackLinks", ()))
        counts["onDemandSoundtracks"] += any(source.get("loadUrl") for source in game.get("soundtrackSources", ()))
    counts["localTranslations"], counts["availableTargetRoms"] = translation_inventory_counts(
        patch_roots, verified_signatures,
    )
    return counts, sorted(markets)


def _indexed_soundtracks(connection):
    if connection.exec_driver_sql("SELECT to_regclass('vgm.asset')").scalar_one() is None:
        return set()
    return set(connection.exec_driver_sql("""
        SELECT DISTINCT soundtrack_key FROM vgm.asset WHERE detail->>'kind' IN ('track', 'archive')
    """).scalars())


def _summary(counts):
    titles = counts["titles"]
    return {
        "platformCount": counts["platforms"],
        "titles": titles,
        "originalMatches": counts["originalMatches"],
        "prepatchedOnly": counts["prepatchedOnly"],
        "translations": {key: counts[key] for key in TRANSLATION_FIELDS},
        "coverage": {metric: {
            "titles": counts[metric],
            "percent": round(100 * counts[metric] / titles, 2) if titles else None,
        } for metric in METRICS},
    }


def catalog_completion(connection):
    """Use a read-only catalog snapshot and the Explorer's configured media roots."""
    published = connection.exec_driver_sql(published_platforms_sql(V2_CATALOG_PLATFORMS)).scalar_one()
    manuals = manual_roots()
    soundtracks = _indexed_soundtracks(connection)
    patches = defaultdict(list)
    for platform, root in translation_roots().items():
        patches[DISC_ADDON_PARENTS.get(platform, platform)].append(root)

    published = sorted(published, key=lambda key: V2_CATALOG_PLATFORMS[key].casefold())
    totals = Counter()
    types = []
    for category, handheld in (("Home consoles", False), ("Handhelds", True)):
        systems = Counter()
        platforms = []
        for slug in published:
            if (slug in HANDHELD_CATALOG_PLATFORMS) != handheld:
                continue
            table, _, _ = retail_tables(slug)
            catalog = connection.exec_driver_sql(f"SELECT payload FROM {table} WHERE singleton").scalar_one_or_none()
            if catalog is None:
                continue
            counts, markets = _catalog_counts(catalog, manuals.get(slug), soundtracks, patches[slug])
            platforms.append({"key": slug, "platform": V2_CATALOG_PLATFORMS[slug], "markets": markets, **_summary(counts)})
            systems.update(counts)
        totals.update(systems)
        if platforms:
            types.append({"type": category, "summary": _summary(systems), "platforms": platforms})
    return {
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "summary": _summary(totals),
        "types": types,
    }


def write_completion_csv(stream, report):
    labels = ["Type", "Platform", "Markets", "Published titles", "Original matches", "Prepatched only",
              "Titles with ROMs", "ROM completion (%)"]
    for metric, label in METRICS.items():
        if metric != "roms":
            labels.extend((f"Titles with {label.lower()}", f"{label} (%)"))
    labels.extend(TRANSLATION_FIELDS.values())
    writer = csv.writer(stream)
    writer.writerow(labels)

    def row(category, platform, markets, summary):
        values = [category, platform, ", ".join(markets), summary["titles"],
                  summary["originalMatches"], summary["prepatchedOnly"]]
        for metric in METRICS:
            coverage = summary["coverage"][metric]
            values.extend((coverage["titles"], coverage["percent"]))
        values.extend(summary["translations"][key] for key in TRANSLATION_FIELDS)
        writer.writerow(values)

    for group in report["types"]:
        row(group["type"], "Total", (), group["summary"])
        for platform in group["platforms"]:
            row(group["type"], platform["platform"], platform["markets"], platform)
    row("All types", "Total", (), report["summary"])
