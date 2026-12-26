"""Standalone catalog-projection command line."""

import argparse
import json
from importlib import import_module
from pathlib import Path

from gamedb.config import ProjectEnvironment

from .computers import COMPUTER_PLATFORMS, prepare_computer
from .retail import (
    CLASSIC_CARTRIDGE_PLATFORMS,
    HANDHELD_CATALOG_PLATFORMS,
    HANDHELD_PLATFORMS,
    OPTICAL_RETAIL_PLATFORMS,
    SIXTH_GENERATION_PLATFORMS,
)
from .workflow import RebuildWorkflow, WorkflowConfig

DEFAULT_PIPELINE = Path(__file__).resolve().parents[2] / "pipeline.yml"


def _name_list(value: str) -> tuple[str, ...]:
    names = tuple(dict.fromkeys(name.strip() for name in value.split(",")))
    if not names or any(not name for name in names):
        raise argparse.ArgumentTypeError("layers must be a comma-separated list of names")
    return names


def _seed_command(commands, name, target, description, *, html=False, sources=True, platforms=None, aliases=()):
    command = commands.add_parser(f"seed-{name}", help=description, aliases=aliases)
    if platforms is not None:
        command.add_argument("platform", choices=platforms)
    if html:
        command.add_argument("--html", type=Path, help="Use a saved copy of the pinned Wikipedia HTML")
    command.add_argument("--report", type=Path, help="Write the full match report as JSON")
    command.add_argument("--publish", action="store_true", help="Publish the catalog to Explorer")
    if sources:
        command.add_argument("--sources", type=Path, help="Directory of saved reference indexes")
    command.set_defaults(command_handler=_run_seed, seed_target=target, seed_parser=command)
    return command


def _run_seed(args):
    module, name = args.seed_target
    seed = getattr(import_module(f".{module}", __package__), name)
    options = {"report": args.report, "publish_catalog": args.publish}
    for option in ("platform", "sources", "hash_cartridges", "world"):
        if hasattr(args, option):
            options[option] = getattr(args, option)
    if hasattr(args, "html"):
        options["html_path"] = args.html
    try:
        result = seed(**options)
    except (OSError, ValueError) as error:
        args.seed_parser.error(str(error))
    print(json.dumps(result, indent=2))
    return 0


def _prepare_computer(args):
    try:
        summary = prepare_computer(args.platform, args.report, sources=args.sources, launchbox=args.launchbox)
    except (OSError, ValueError) as error:
        args.command_parser.error(str(error))
    print(json.dumps(summary, indent=2))
    return 0


def _computer_media(args):
    from .computer_media import CACHE, prepare_media

    try:
        summary = prepare_media(args.platform, roster=args.roster, cache=args.cache or CACHE,
                                report=args.report, vgm_root=args.vgm_root)
    except (OSError, ValueError) as error:
        args.command_parser.error(str(error))
    print(json.dumps(summary, indent=2))
    return 0


def _manual_command(commands, name, description, workers, *, source=None, platforms=None, root_required=True, aliases=()):
    command = commands.add_parser(f"sync-{name}-manuals", help=description, aliases=aliases)
    if platforms is not None:
        command.add_argument("platform", choices=platforms)
    command.add_argument("--catalog", required=True, type=Path, help=f"JSON report from seed-{name}")
    command.add_argument("--root", required=root_required, type=Path, help="Local directory for the manual library")
    command.add_argument("--workers", type=int, default=workers, help="Concurrent manual downloads (default: %(default)s)")
    command.set_defaults(command_handler=_run_manuals, manual_source=source or name, manual_parser=command)
    return command


def _run_manuals(args):
    from .manuals import manual_roots, sync_manuals

    root = args.root or manual_roots()[args.platform]
    try:
        if hasattr(args, "item_cache"):
            result = sync_manuals(args.catalog, root, args.item_cache, workers=args.workers)
        else:
            cache = import_module(f".{args.manual_source}", __package__).SOURCE_DIRECTORY
            if args.manual_source == "early_disc":
                cache /= args.platform
            result = sync_manuals(args.catalog, root, cache / "manual-items", workers=args.workers, source_references=None)
    except (OSError, ValueError) as error:
        args.manual_parser.error(str(error))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return int(bool(result["failures"]))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="gamedb-catalog")
    commands = parser.add_subparsers(dest="command", required=True)
    rebuild = commands.add_parser("rebuild")
    rebuild.add_argument("--pipeline", type=Path, default=DEFAULT_PIPELINE)
    rebuild.add_argument("--plan", action="store_true")
    selection = rebuild.add_mutually_exclusive_group()
    selection.add_argument("--layers", type=_name_list)
    selection.add_argument("--from-layer")
    rebuild.add_argument("--through-layer")
    snes = _seed_command(commands, "snes", ("snes", "seed_snes"),
                         "Match the pinned SNES retail list against the catalog", html=True)
    snes.add_argument("--hash-cartridges", action="store_true", help="Read local No-Intro ZIPs to cache SHA-256 for PCB matching")
    for platform, description in (
        ("megadrive", "Build the Mega Drive retail catalog"),
        ("mastersystem", "Build the Master System and Mark III retail catalog"),
        ("pcengine", "Build the PC Engine / TurboGrafx-16 HuCard catalog"),
        ("n64", "Build the Nintendo 64 Game Pak catalog"),
        ("saturn", "Build the Sega Saturn retail disc catalog"),
        ("jaguar", "Build the Atari Jaguar retail cartridge catalog"),
    ):
        _seed_command(commands, platform, (platform, f"seed_{platform}"), description, html=True)
    _seed_command(commands, "optical", ("early_disc", "seed"), "Build an optical retail catalog",
                  platforms=OPTICAL_RETAIL_PLATFORMS)
    _seed_command(commands, "cartridge", ("second_generation", "seed_cartridge"), "Build an early cartridge retail catalog",
                  platforms=CLASSIC_CARTRIDGE_PLATFORMS, aliases=("seed-second-generation",))
    _seed_command(commands, "handheld", ("handhelds", "seed_handheld"), "Build a handheld retail catalog",
                  platforms=HANDHELD_PLATFORMS)
    _seed_command(commands, "arcade", ("arcade", "seed_arcade"), "Group arcade games by board and generation", sources=False)
    computer = commands.add_parser("prepare-computer", help="Prepare a regional computer software roster")
    computer.add_argument("platform", choices=COMPUTER_PLATFORMS)
    computer.add_argument("--report", type=Path, required=True, help="Write the regional roster as JSON")
    computer.add_argument("--sources", type=Path, help="Directory of saved catalog sources")
    computer.add_argument("--launchbox", type=Path, help="Metadata.zip for computer titles and artwork")
    computer.set_defaults(command_handler=_prepare_computer, command_parser=computer)
    media = commands.add_parser("prepare-computer-media", help="Join cached game pages, artwork and local music")
    media.add_argument("platform", choices=COMPUTER_PLATFORMS)
    media.add_argument("--roster", type=Path, help="Regional roster from prepare-computer")
    media.add_argument("--report", type=Path, help="Write an enriched draft as JSON")
    media.add_argument("--cache", type=Path, help="Saved computer game pages and images")
    media.add_argument("--vgm-root", type=Path, help="Local VGM By Format directory for soundtrack matching")
    media.set_defaults(command_handler=_computer_media, command_parser=media)
    handheld_art = commands.add_parser("sync-handheld-artwork", help="Fill artwork gaps in published handheld catalogs")
    handheld_art.add_argument("--platform", action="append", choices=HANDHELD_CATALOG_PLATFORMS,
                              help="Limit the update to the selected platform. Repeat for multiple platforms")
    handheld_art.add_argument("--publish", action="store_true", help="Update the catalog in Explorer")
    handheld_art.add_argument("--report", type=Path, help="Write candidate catalogs into this directory")
    _seed_command(commands, "nes", ("nes", "seed_nes"), "Build the NES and Famicom retail catalog", html=True)
    from .playstation_dat import DEFAULT_PLAN

    ps_dat = commands.add_parser("prepare-playstation", help="Prepare international releases without a RomVault export")
    ps_dat.add_argument("--dat", type=Path, required=True, help="Redump Sony - PlayStation XML DAT")
    ps_dat.add_argument("--rdb", type=Path, default=DEFAULT_PIPELINE.parent / "data/rdb/Sony - PlayStation.rdb")
    ps_dat.add_argument("--launchbox", type=Path, default=DEFAULT_PIPELINE.parent / "data/launchbox/Metadata.zip")
    ps_dat.add_argument("--duckstation", type=Path, help="Pinned DuckStation gamedb.yaml for serial-based metadata")
    ps_dat.add_argument("--output", type=Path, default=DEFAULT_PLAN, help="Write the portable release plan")
    ps_seed = _seed_command(commands, "playstation", ("playstation", "seed_playstation"), "Build the PlayStation retail catalog")
    ps_seed.add_argument("--world", nargs="?", type=Path, const=DEFAULT_PLAN,
                         help="Add international releases from a prepare-playstation plan")
    _seed_command(commands, "neogeo", ("neogeo", "seed_neogeo"), "Build the Neo Geo MVS and AES retail catalog", sources=False)
    manuals = _manual_command(commands, "snes", "Download the manuals linked by a SNES match report", 8)
    manuals.add_argument("--item-cache", type=Path,
                         default=DEFAULT_PIPELINE.parent / "data/media/cache/snes-retail/manual-items",
                         help="Cache for Internet Archive scan metadata")
    for platform, description, workers in (
        ("megadrive", "Download the linked Mega Drive manuals", 4),
        ("mastersystem", "Download the linked Master System manuals", 4),
        ("pcengine", "Download the linked HuCard manuals", 6),
        ("n64", "Download the linked Nintendo 64 manuals", 8),
        ("saturn", "Download the linked Saturn manuals", 8),
        ("jaguar", "Download the linked Jaguar manuals", 8),
    ):
        _manual_command(commands, platform, description, workers)
    _manual_command(commands, "cartridge", "Mirror the manuals linked by an early cartridge catalog", 4,
                    source="second_generation", platforms=CLASSIC_CARTRIDGE_PLATFORMS, root_required=False,
                    aliases=("sync-second-generation-manuals",))
    _manual_command(commands, "optical", "Download manuals linked by an optical retail catalog", 8,
                    source="early_disc", platforms=OPTICAL_RETAIL_PLATFORMS)
    _manual_command(commands, "handheld", "Mirror manuals linked by a handheld catalog", 4,
                    source="handhelds", platforms=HANDHELD_PLATFORMS, root_required=False)
    for platform, description, workers in (
        ("nes", "Download the linked NES and Famicom manuals", 6),
        ("playstation", "Download the linked US PlayStation manuals", 4),
        ("neogeo", "Download the linked Neo Geo manuals", 6),
    ):
        _manual_command(commands, platform, description, workers)
    ng_music = commands.add_parser("sync-neogeo-soundtracks", help="Mirror and index verified Neo Geo VGM packs")
    ng_music.add_argument("--root", type=Path, help="VGM library root")
    ng_music.add_argument("--workers", type=int, default=4, help="Concurrent soundtrack downloads")
    sms_music = commands.add_parser("sync-mastersystem-soundtracks", help="Mirror and index reviewed SMS Power VGM packs")
    sms_music.add_argument("--root", type=Path, help="VGM library root")
    sms_music.add_argument("--workers", type=int, default=4, help="Concurrent soundtrack downloads")
    cartridge_music = commands.add_parser("sync-cartridge-soundtracks", aliases=["sync-second-generation-soundtracks"],
                                         help="Mirror and index reviewed early-console VGM packs")
    cartridge_music.add_argument("--root", type=Path, help="VGM library root")
    translations = commands.add_parser("sync-snes-translations", help="Match RHDN patches to verified SNES retail ROMs")
    translations.add_argument("--source", required=True, type=Path, help="Local RHDN backup directory")
    translations.add_argument("--root", type=Path, help="Local patch library (default: data/media/translations/snes)")
    md_translations = commands.add_parser("sync-megadrive-translations", help="Match RHDN patches to verified Mega Drive cartridges")
    md_translations.add_argument("--source", required=True, type=Path, help="RHDN backup root or translations/genesis directory")
    md_translations.add_argument("--root", type=Path, help="Local patch library (default: data/media/translations/megadrive)")
    md_translations.add_argument("--report", type=Path, help="Write an audit of packages that could not be matched")
    nes_translations = commands.add_parser("sync-nes-translations", help="Match RHDN patches to verified NES cartridges")
    nes_translations.add_argument("--source", required=True, type=Path, help="RHDN backup root or translations/nes directory")
    nes_translations.add_argument("--root", type=Path, help="Local patch library (default: data/media/translations/nes)")
    nes_translations.add_argument("--report", type=Path, help="Write an audit of packages that could not be matched")
    ps_translations = commands.add_parser("sync-playstation-translations", help="Build reviewed PlayStation translations")
    ps_translations.add_argument("--source", required=True, type=Path, help="RHDN backup root or translations/psx directory")
    ps_translations.add_argument("--root", type=Path, help="Local patch and disc library (default: data/media/translations/playstation)")
    ps_translations.add_argument("--report", type=Path, help="Write the list of verified builds and failures")
    ps_translations.add_argument("--workers", type=int, default=1, help="Number of disc sets to build concurrently")
    translation_commands = {"snes": translations, "megadrive": md_translations, "nes": nes_translations,
                            "playstation": ps_translations}
    from .translations import HANDHELD_PATCH_SOURCES

    handheld_patches = commands.add_parser("sync-handheld-translations", help="Verify and index handheld translation patches")
    handheld_patches.add_argument("platform", choices=HANDHELD_PATCH_SOURCES)
    handheld_patches.add_argument("--source", type=Path, required=True, help="Local RHDN backup directory")
    handheld_patches.add_argument("--root", type=Path, help="Local patch library for this platform")
    handheld_patches.add_argument("--report", type=Path, help="Write an audit of packages that could not be matched")
    for platform, label in (("mastersystem", "Master System ROMs"), ("pcengine", "HuCards"),
                            ("n64", "Nintendo 64 Game Paks"), ("saturn", "Saturn discs"),
                            ("pcfx", "PC-FX discs"), ("3do", "3DO discs"),
                            ("segacd", "Sega CD discs"), ("pcecd", "PC Engine CD discs"),
                            ("neogeocd", "Neo Geo CD discs"), ("colecovision", "ColecoVision cartridges"),
                            *SIXTH_GENERATION_PLATFORMS.items()):
        command = commands.add_parser(f"sync-{platform}-translations", help=f"Match patches to verified {label}")
        command.add_argument("--source", type=Path, required=True, help="Local RHDN backup directory")
        command.add_argument("--root", type=Path, help="Override the platform directory in the translation library")
        command.add_argument("--report", type=Path, help="Write an audit of packages that could not be matched")
        translation_commands[platform] = command
    ng_translations = commands.add_parser("sync-neogeo-translations", help="Index reviewed NeoSD patches for Neo Geo cartridges")
    ng_translations.add_argument("--source", type=Path, required=True, help="Directory of the original patch downloads")
    ng_translations.add_argument("--root", type=Path, help="Local patch library (default: data/media/translations/neogeo)")
    ng_translations.add_argument("--report", type=Path, help="Write the set and patch counts")
    promote = commands.add_parser("promote-corrections")
    promote.add_argument(
        "--reference",
        type=Path,
        default=DEFAULT_PIPELINE.parent / "reference/software_corrections.csv",
    )
    args = parser.parse_args(argv)
    if args.command and args.command.endswith(("-translations", "-manuals")):
        ProjectEnvironment().load()

    if hasattr(args, "command_handler"):
        return args.command_handler(args)

    if args.command == "prepare-playstation":
        from .playstation_dat import prepare
        try:
            result = prepare(args.dat, args.output, rdb=args.rdb, launchbox=args.launchbox, duckstation=args.duckstation)
        except (OSError, ValueError) as error:
            ps_dat.error(str(error))
        print(json.dumps(result, indent=2))
        return 0

    if args.command in {"sync-neogeo-soundtracks", "sync-mastersystem-soundtracks"}:
        if args.command == "sync-mastersystem-soundtracks":
            from .mastersystem_music import sync_soundtracks

            command = sms_music
        else:
            from .neogeo_music import sync_soundtracks

            command = ng_music

        try:
            result = sync_soundtracks(args.root, workers=args.workers)
        except (OSError, ValueError) as error:
            command.error(str(error))
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return int(bool(result["failures"]))

    if args.command in {"sync-cartridge-soundtracks", "sync-second-generation-soundtracks"}:
        from .second_generation_music import sync_soundtracks

        try:
            result = sync_soundtracks(args.root)
        except (OSError, ValueError) as error:
            cartridge_music.error(str(error))
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    if args.command == "sync-handheld-artwork":
        from .handheld_artwork import PLATFORMS, refresh_handheld_artwork

        try:
            platforms = tuple(dict.fromkeys(args.platform)) if args.platform else PLATFORMS
            result = refresh_handheld_artwork(platforms, publish=args.publish, report=args.report)
        except (OSError, ValueError) as error:
            handheld_art.error(str(error))
        print(json.dumps(result, indent=2))
        return 0

    if args.command == "sync-handheld-translations":
        from .translations import sync_translations, translation_roots

        try:
            result = sync_translations(args.source, args.root or translation_roots()[args.platform],
                                       platform=args.platform, report=args.report)
        except (OSError, ValueError) as error:
            handheld_patches.error(str(error))
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    if args.command in {f"sync-{name}-translations" for name in translation_commands}:
        from .translations import sync_translations, translation_roots

        platform = args.command.split("-")[1]
        command = translation_commands[platform]
        try:
            result = sync_translations(args.source, args.root or translation_roots()[platform],
                                       platform=platform, report=getattr(args, "report", None),
                                       workers=getattr(args, "workers", 1))
        except (OSError, ValueError) as error:
            command.error(str(error))
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return int(bool(result.get("failures")))

    if args.command == "sync-neogeo-translations":
        from .neogeo_translations import sync_neogeo_translations
        from .translations import translation_roots

        try:
            result = sync_neogeo_translations(args.source, args.root or translation_roots()["neogeo"], report=args.report)
        except (OSError, ValueError) as error:
            ng_translations.error(str(error))
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0

    if args.command == "promote-corrections":
        from gamedb.database import create_database_engine

        from .corrections import SoftwareCorrectionPromoter

        count = SoftwareCorrectionPromoter(
            create_database_engine(), args.reference.resolve()
        ).execute()
        print(f"Promoted {count} software correction(s).")
        return 0

    try:
        config = WorkflowConfig.load(args.pipeline).select(
            layers=args.layers or (),
            from_layer=args.from_layer,
            through_layer=args.through_layer,
        )
    except (FileNotFoundError, ValueError) as error:
        parser.error(str(error))
    workflow = RebuildWorkflow(config)
    print(workflow.describe()) if args.plan else workflow.execute()
    return 0
