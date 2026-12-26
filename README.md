# GameDB

GameDB turns a retained RomVault export into a browsable, preference-ranked game
catalog. The code is split into three applications with distinct ownership:

| Package | Owns | Command |
| --- | --- | --- |
| `gamedb.derive` | `ref` and `derived`: source interpretation and stable inventory | `python -m gamedb derive` |
| `gamedb.catalog` | `catalog`: consumer projection, identity, scores and media | `python -m gamedb rebuild` |
| `gamedb.explorer` | Read-only HTTP pages and queries | `python -m gamedb serve` |

The data flow is deliberately one-way:

```text
RomVault + reviewed integrated packages + recovered history + reference
                  │
                  ▼
       Python derivation pass
       ref + derived
       DATs, systems, packages, paths, files,
       titles, raw tags, typed assertions, media
                  │
                  ▼
       SQL consumer projection
       catalog systems, titles, releases, facts,
       software identity, cached ranking and selected media
                  │
                  ▼
             explorer
```

The two executable manifests tell that story in detail:

- [`derive.yml`](derive.yml) declares the Python extraction layers.
- [`pipeline.yml`](pipeline.yml) declares the downstream SQL projection layers.

## Running only what changed

A full derivation is destructive and must be explicit:

```sh
python -m gamedb derive --plan
python -m gamedb derive --rebuild
```

Routine changes select their actual boundary. They do not silently replay
staging, path resolution, or name parsing:

```sh
# A path mapping changed
python -m gamedb derive --layers paths

# Parser/classifier rules changed; stable inventory is reused
python -m gamedb derive --from-layer names

# A user preference changed; refresh scoring and preference-aware media
python -m gamedb rebuild --from-layer scoring
```

After a full derivation, build the complete consumer projection with
`python -m gamedb rebuild`. Use `--plan`, `--layers`, `--from-layer`, or
`--through-layer` to inspect or select its SQL layers.

## Retail add-ons

Famicom Disk System, 32X, and SuperGrafx are available from the **Hardware**
filter in the NES / Famicom, Mega Drive, and PC Engine catalogs. Reviewed
cartridge and add-on versions share a game page and use a hardware selector
above the regional releases. Downloads, patch bases, manuals, and soundtrack
links belong to the selected release. The SuperGrafx filter also includes the
existing SuperGrafx-enhanced Darius HuCards.

The parent `seed-nes`, `seed-megadrive`, and `seed-pcengine` commands publish
the add-on releases as part of their catalog snapshots. The source lists and
reviewed matches are in [FDS](reference/fds_retail.json),
[32X](reference/32x_retail.json), and [SuperGrafx](reference/supergrafx_retail.json).
Use the parent manual sync commands to mirror the scans. Reviewed TOSEC PIX
manuals use the local `isos/TOSEC-PIX` collection under `GAMEDB_ROM_ROOT`.
The NES and Mega Drive translation sync commands include the RHDN `fds` and
`32x` packages when those directories are present.

The same filter covers Sega CD / Mega-CD, PC Engine CD, and Neo Geo CD. Titles
that require both Sega CD and 32X show up under both filters. PC Engine disc
releases identify their required CD format. Neo Geo games use the MVS, AES, and
CD choices available for that title.

The parent seed commands also publish [Sega CD](reference/segacd_retail.json),
[PC Engine CD](reference/pcecd_retail.json), and [Neo Geo CD](reference/neogeocd_retail.json)
releases. Original discs use verified Redump archives and keep multi-disc
pressings together. Explorer reads audio tracks from the verified CUE sheets
and caches FLAC playback copies. Local disc patches sync with the
`sync-segacd-translations`, `sync-pcecd-translations`, and
`sync-neogeocd-translations` commands.

## Early cartridge retail catalogs

The landing page links to Fairchild Channel F, Atari 2600, Atari 5200, Odyssey²,
Intellivision, and ColecoVision. The [retail roster](reference/second_generation_retail.json)
uses period releases, including the original Intellivision 125. Odyssey²
groups reviewed Videopac, Videopac+, and Brazilian releases with their original
counterparts. The catalog records required add-ons such as the Starpath
Supercharger and Intellivision ECS on their releases.

The [Atari 7800 roster](reference/atari7800_retail.json) covers the original
North American and PAL cartridges, including the 32 in 1 pack-in.

```sh
python -m gamedb seed-cartridge atari2600 --report data/logs/atari2600-retail.json --publish
python -m gamedb sync-cartridge-manuals atari2600 --catalog data/logs/atari2600-retail.json
python -m gamedb sync-colecovision-translations --source /path/to/romhacking.net-backup
python -m gamedb sync-cartridge-soundtracks
```

The match reports identify locally verified No-Intro archives and TOSEC copies
corroborated by the MAME cartridge lists. Manual PDFs are mirrored in
`/mnt/synology/photo/Manuals/Second Generation` or the separate `Atari 7800`
directory and use the same flipbook reader as the other retail catalogs.

The soundtrack sync mirrors the reviewed VGMRips packs for Mario Bros. on
Atari 5200, Commando on Atari 7800, and Snafu on Intellivision. Reseed the
catalogs after syncing to publish the soundtrack links.

## Handheld retail catalogs

Explorer’s **Handhelds** section uses the same manufacturer rows as Home
consoles where applicable, with an **Others** row for the remaining handhelds.
Each card has a system wordmark. Accessories such as PocketStation
and the Dreamcast VMU appear in their host console’s generation. The section
covers cartridges, PSP UMDs, DSiWare, dedicated Game & Watch units, and the
downloadable libraries of systems such as P-ECE.
The catalogs show a release’s market when the source records one and offer
archive downloads when the local inventory confirms the original files.

The builders use GameDB’s scoped No-Intro, Redump, and TOSEC inventories,
pinned MAME and Libretro indexes, LaunchBox, and publisher listings. Game
details show the source of the release and its media. Reviewed title groups,
artwork, and retained patched variants are in
[the handheld reference](reference/handheld_retail.json).

```sh
python -m gamedb seed-handheld gba --report data/logs/handheld-retail/gba.json --publish
python -m gamedb sync-handheld-manuals gba --catalog data/logs/handheld-retail/gba.json
python -m gamedb sync-handheld-translations gba --source /mnt/synology/backup2/romhacking.net-20240801
```

Omit `--publish` to generate a report before replacing a catalog snapshot.
Manuals are mirrored in `/mnt/synology/photo/Manuals/Handhelds/<platform>`.
The translation command uses checksum evidence from the RHDN packages and
verifies the patch against the matching local ROM. It stores its index and
patch files under `data/media/translations/handheld/<platform>`. GBA and
Nintendo DS xdelta patches use `xdelta3`.

The catalog uses the indexed VGM library for cartridge and DS music. PSP
game pages also offer matching JoshW archives and load their supported tracks
on demand.

## Arcade catalog

The [Arcade section](http://larry-tower:8000/#arcade) has one link per
manufacturer and technology group. The manufacturer name opens the whole
row. A column heading opens all the groups in that column.
Pinball, mechanical games, fruit machines and slots have separate links below.

Each cell shows a [platform wordmark](gamedb/explorer/assets/system-icon-credits.txt)
and the total number of titles in the group. A small `+2` means the board
menu has two more choices. For example,
[Sega’s scaling and late 2D group](http://larry-tower:8000/catalog/arcade?maker=sega&generation=advanced)
includes Super Scaler, System 32 and System H1. Use **All boards** to narrow
the selection to [Super Scaler](http://larry-tower:8000/catalog/arcade?maker=sega&generation=advanced&hardware=superscaler).

Build the snapshot from the current arcade inventory after
[arcade import and catalog rebuild](#arcade-import-and-installation).
Omit `--publish` to preview the JSON report. Changes to
[board assignments](reference/arcade_boards.csv) only need this command.

```sh
python -m gamedb seed-arcade --report data/logs/arcade-retail.json --publish
```

The five generations roughly follow improvements in graphics and storage.
Early and 8-bit boards give way to 16-bit 2D, sprite scaling and later 2D,
polygon hardware, then the disc and PC era. Board capabilities take priority
over dates and CPU width. For example, CPS-3 stays with late 2D while
[Hard Drivin’](https://github.com/mamedev/mame/blob/mame0285/src/mame/atari/harddriv.cpp)
joins the polygon group.

The seeder checks dedicated systems, BIOS names and the MAME parent driver
in that order. Where those give no match it looks for storage such as CD-ROM,
hard drives or CompactFlash, then uses the main CPU, release year or decade.

Each game lists its regional releases, revisions and clones. Search by
alternate title or set name, then filter the table by region. A search for
[`outrundxj`](http://larry-tower:8000/catalog/arcade?q=outrundxj) opens
Out Run with the Japanese deluxe set first when you select the result.
Unspecified regions stay blank. A shared set has one row with separate
MAME and FBNeo links. Complete sets also offer their own bundle downloads.

MAME supplies the parent, set title and clone status when both sources
describe a set. Matching FBNeo families use the same parent shortname,
board, title and year, with [reviewed exceptions](reference/arcade_fbneo.csv)
for different spellings or dates. Dedicated arcade releases join a family
when the title identifies one game on the same board. The
[family list](reference/arcade_families.csv) covers additional regional
parents, hardware editions and local names. Earlier links still open the
grouped entry.

Cards prefer arcade flyers. The gallery can also show the cabinet, marquee,
control panel, gameplay, title screen, box art and logo. The archive and the
latest [LaunchBox image import](#launchbox-artwork-fallback) supply the initial
selection. [Reviewed LaunchBox matches](reference/arcade_launchbox.csv)
distinguish pinball tables from video games with the same name. The Explorer
checks each download against the imported CRC32 or a
[reviewed checksum](reference/launchbox_retail_image_checksums.json) for that
exact file and previous CRC32.

[Supplemental artwork](reference/arcade_artwork.csv) fills empty gallery slots.
Each row names the MAME set, the original filename and the SHA-1 of the image.
A regional screenshot can stand in for a blank parent screen only when that
set still belongs to the game. The selection excludes MAME placeholders,
boot errors and generic manufacturer logos.

On a new Explorer host, copy the existing `catalog/arcade` directory under the
Libretro thumbnail root, or install the selection from unpacked packs. Use
`snap`, `titles` and `cabinets` from AntoPISA’s [progetto-SNAPS screenshots](https://www.progettosnaps.net/snapshots/)
and [cabinet photos](https://www.progettosnaps.net/cabinets/) through 0.289,
plus `flyers`, `marquees` and `cpanel` from [MAME EXTRAs 0.279](https://archive.org/download/mame_extras-0.279/mame_extras-0.279.tar/).
Only the selected PNG files are needed. The command without a source directory
verifies the installed images. Both commands accept `--root` for a different
thumbnail mount.

```sh
python -m scripts.install_arcade_artwork data/media/cache/arcade-artwork
python -m scripts.install_arcade_artwork
```

Publishing leaves the software identities, installation manifests and dedicated
[Neo Geo catalog](#neo-geo-retail-catalog) unchanged.

## Computer software rosters

The [computer library](#computer-metadata-artwork-and-local-soundtracks)
groups each game with its regional releases and editions. The commands in
this section prepare its regional source drafts, with one row per work
and documented market. They preserve local titles, publishers and source
records. Uncertain matches stay in separate review lists.

The Amiga roster starts with the [saved CSV](reference/hol_stock.csv) from
the [Hall of Light released commercial list](https://amiga.abime.net/games/list/?view=grid&released=yes&licence-id=1).
Each eligible page has one entry in `hallOfLight.games`, keyed by its slug.
The import checks the release flag and the Commercial licence, including mixed
licences, and keeps only OCS, ECS and AGA. It flags clipped titles and holds
explicit CD titles for format review. A shared page can still describe a floppy
edition of a game that also appeared on CD32 or CDTV.

The CSV has no territories. The `software` array groups regional floppy
evidence by Hall of Light game and market. Games without a documented market
stay in the index with status `needsRegion`. The primary evidence comes from
retail and budget records in MAME 0.285 for
[OCS](https://github.com/mamedev/mame/blob/mame0285/hash/amigaocs_flop.xml),
[ECS](https://github.com/mamedev/mame/blob/mame0285/hash/amigaecs_flop.xml)
and [AGA](https://github.com/mamedev/mame/blob/mame0285/hash/amigaaga_flop.xml).
The [reviewed groupings](reference/computer_software_aliases.json) join
localized titles and chipset editions and keep distinct expansions separate.
The importer uses a unique title, year and chipset match or a
[reviewed link](reference/amiga_hol_links.csv). Ambiguous identities stay
in `identityReview`. The report retains the regional source's year and flags
uncertain dates and chipset disagreements in `sourceChecks`.
The optional OpenRetro snapshot supplies legacy Hall of
Light IDs for complete floppy sets matched by size and SHA-1.

When present, the [Libretro Amiga database](https://github.com/libretro/libretro-database)
adds missing markets from explicitly labelled IPF or ADF records with a
matching title and year. These references carry `regionEvidenceOnly`. Disks
already indexed by MAME cannot introduce another market. Optional LaunchBox
metadata adds `boxReview` suggestions for unplaced games when both sides of
a box carry the same region label. These suggestions do not create software
entries. No covers, disk images or download packages are required.

The Atari ST draft uses Atarimania's [commercial](https://www.atarimania.com/machines/atari-st?license=4)
and [commercial compilation only](https://www.atarimania.com/machines/atari-st?license=5)
listings. It retains country flags, groups reissues when the original is
unambiguous and excludes TT or Falcon exclusives, arcade cabinets and magazine editions.

```sh
python -m gamedb prepare-computer amiga --report data/logs/computer-retail/amiga.json \
  --launchbox data/launchbox/Metadata.zip
python -m gamedb prepare-computer atarist --report data/logs/computer-retail/atarist.json
```

Use `--sources` to change the default cache at `data/media/cache/computer-retail`.
It holds the three Amiga XML lists, the optional
`openretro-amiga.json.gz` (the Amiga UUID dictionary from the OpenRetro sync
snapshot) and the paginated ST lists under `atarimania-st/`. The optional
`Commodore - Amiga.rdb` is read from `data/rdb/` by default, or from the
specified `--sources` directory. Omit `--launchbox` to skip the box review.

### Computer metadata, artwork and local soundtracks

The two rosters above supply the page URLs for a resumable cache under
`data/media/cache/computer-retail/details`. Hall of Light uses a desktop
Chromium session with the optional Python `playwright` package installed.
Keep that browser window open during collection. On Linux, prefix the two
Amiga collection commands with `xvfb-run -a` if you have the wrapper and
want a separate display. Closing the window interrupts the current request.
Atarimania uses HTTPS directly. Each collector skips completed files, accepts
`--limit` for sampling and stops on access restrictions or persistent errors.

```sh
for platform in amiga atarist; do
  python -m gamedb.catalog.computer_cache "$platform"
  python -m gamedb.catalog.computer_artwork "$platform"
  python -m gamedb prepare-computer-media "$platform" --vgm-root "/mnt/synology/music/VGM/By Format"
done
python -m scripts.computer_media_review
```

The artwork pass saves original front covers where labelled, otherwise a
representative packaging scan, and up to two screenshots per version or
edition. A version whose only artwork is disk scans gets one of those.
Atarimania groups box and disk scans together. Each file has a
checksum, dimensions and detected format. All eligible gallery URLs remain
in the report. Use `--all-images` to fetch the remaining screen, box and
disk images, or `--follow` to start during page collection. A repeat pass
can select another image from the same gallery after an HTTP 404. Use
`--retry-missing` to check those URLs again.

`prepare-computer-media` works offline with a complete or partial cache.
It preserves the original drafts and writes `amiga-media.json` and
`atarist-media.json` under `data/logs/computer-retail`. The Amiga report
adds documented markets from released commercial OCS, ECS and AGA versions
and keeps broad labels such as Worldwide only when no specific market is
known. It holds mixed hardware pages without a separate qualifying release.

Each media report has one `software` entry per work. Its `releases` array
groups the regional evidence, and `recordIds` links to the original pages,
credits and scans in `records`. A game with no known market can still appear
with an empty array. Amiga hardware checks appear separately in `heldGames`.
With the complete ST page cache, the importer uses separate title and
version fields, reciprocal same-title edition links and
[reviewed local titles](reference/atarist_software_aliases.csv). An ST
link to a different title can also be a sequel or expansion, so it needs
review before it can join two games.

The optional `--vgm-root` links existing game sets in `UnExotica/Game`
and `sndh_lf` to the works. Ambiguous matches go to `soundtrackReview`.
Each linked file keeps its inventory key. SNDH headers provide subtune
counts, default selections and, when available, frame timings. Installing
the system library `libopenmpt` before building the report also enables
sequence detection for MOD, MED, OKT and SFX files. The totals under
`summary.soundtracks.subtunesByFormat` count files scanned, files with
multiple subtunes and total selections, including single tunes and short
cues. Missing counts mean the file could not be inspected.

For ST scores, the importer checks the filename and embedded title, accounts
for trailing articles such as `Prehistoric Tale (A)`, and checks the date and
musician. [Reviewed SNDH names](reference/atarist_sndh_titles.csv) resolve
spelling and subtitle differences and still require an agreeing composer.
The browser uses AtariAudio as a fallback if the primary SNDH decoder
times out during initialization.

The catalog and Explorer images include UADE for self-contained Amiga
formats such as DW, HIP and HIPC. For a local Linux build, run
`sh scripts/build_uade.sh "$PWD/.local/uade"` and export
`GAMEDB_UADE="$PWD/.local/uade/bin/gamedb-uade"` before preparing the
Amiga report and serving the review. The build uses a C compiler, Make,
pkg-config, curl and bzip2. The importer plays through the sequences to
check their lengths and omit silent or failed selections. This step can
take a while. Identical sets under alternate titles appear once in the
player. UADE playback stops at the reported end or four minutes, whichever
comes first. Formats that require external sample banks are outside this
single-file player.

For the [local review](http://127.0.0.1:8766/) with playback, run this
from the project root after generating the HTML.

```sh
python -m scripts.computer_media_review --serve --vgm-root "/mnt/synology/music/VGM/By Format"
```

The server binds to loopback. It serves the page, gallery images, player
assets and matched music from the specified library. The browser handles
SNDH selections directly. For modules with several sequences the server
uses `libopenmpt` or UADE to decode only the selected subtune into a temporary WAV
stream. The library stays read-only. Use **Multiple subtunes** to find
these games. Omit `--vgm-root` from the server command for a silent review.
Regenerate the reports and HTML after collection changes, and restart the
server after changing the music inventory. The review commands leave the
live catalog and game packages unchanged.

### PC-98, Commodore 64 and Atari 8-bit

The PC-98 and C64 imports read the saved `pc98-c64-source-survey.json` in
`data/media/cache/computer-retail`. The December 2026 snapshot lives in
`pc98-c64-survey-20261225` beside it. Its README and scripts describe the
saved HTML, MediaWiki revisions, MAME indexes and Neo Kobe ZIP directory
inventory. The research workbook in `data/logs/computer-retail` preserves
candidate links, including those held back from publication.

* [GSDB](https://gsdb.f5.si/index.php?cat=pc98) supplies Japanese PC-9801
  and PC-9821 game names, publishers, dates and list prices. A game needs
  a genre, year, publisher and positive price. Dates retain their original
  precision. The Neo Kobe folder name can supply a Latin title when the
  evidence agrees. The directory above it can be a publishing label.
  Reviewed Japanese and Latin pairs are in `reference/pc98_software_aliases.csv`.
* [Preservation64](https://preservation64.de/index.php?title=Category:C64_Game)
  supplies retail and budget copies with edition and market evidence.
  `reference/c64_software_aliases.csv` joins reviewed regional names. The
  optional second source is a set of original cartridges and tapes whose
  single ZIP entry matches the installed Libretro RDB by member name,
  size and CRC. A supplementary game also requires a released LaunchBox
  entry with a publisher, year, genre and front cover reference. Conflicting
  LaunchBox years are shown separately in the edition details.
* [Atarimania](https://www.atarimania.com/machines/atari-400-800-xl-xe?license=4)
  supplies commercial games and individual titles sold only on compilations.
  Reciprocal edition links and `reference/atari8_software_aliases.csv`
  group regional and media variants. Previews, compilations, data disks,
  computing lessons and unclear categories go into review. The genre
  menu can include or exclude the other educational titles.

The following commands reuse saved inputs. Use an empty source directory
when taking a fresh snapshot of the listings. The optional SID step reads
the installed PostgreSQL inventory. Run it on a machine configured for that
database, or copy its private compressed index into the cache.

```sh
python -m scripts.computer_evidence --atari8
python -m scripts.computer_evidence --no-intro /mnt/synology/roms/No-Intro
python -m scripts.computer_evidence --sid
reports=data/logs/computer-retail
for platform in pc98 atari8 c64; do
  python -m gamedb prepare-computer "$platform" --report "$reports/$platform.json"
done
python -m gamedb.catalog.computer_cache atari8
python -m gamedb.catalog.computer_library pc98 --fetch
python -m gamedb.catalog.computer_library atari8 --fetch --gallery-gaps
python -m gamedb.catalog.computer_library c64 --fetch
python -m gamedb prepare-computer-media pc98
python -m gamedb prepare-computer-media atari8
python -m gamedb prepare-computer-media c64 --vgm-root "/mnt/synology/music/VGM/By Format"
```

The media pass reads the local `thumbnail-source` mirror of Libretro
thumbnails and the LaunchBox game and artwork reference cached from
`data/launchbox/Metadata.zip`. Use `--launchbox` on a roster command to
refresh that reference. Missing and rejected artwork is reported separately.
Pass `--gallery-gaps` to fill missing Atari scans and screens from the
original game pages. Omit the SID index and `--vgm-root` for a silent C64
catalog. When enabled, title, year and company must identify a single game.
The SID header, file size and modification time must agree with the inventory.
Subtune lengths come from the local `C64Music/DOCUMENTS/Songlengths.md5`
when the number of lengths agrees with the file.

### Sharp X68000 and X1

The Sharp import reads MAME 0.285 software lists from
`data/media/cache/computer-retail/sharp`. Save the original XML files from
[MAME](https://github.com/mamedev/mame/tree/mame0285/hash) using the names
`x68k_flop.xml`, `x1_flop.xml` and `x1_cass.xml`. For X68000, optional
[GSDB](https://gsdb.f5.si/index.php?cat=x68k) year pages in `sharp/gsdb/*.html`
can supply prices and genres when a Japanese title and year match exactly.

The roster uses the game sections, excluding demos, extras and unidentified
compilations. Alternate dumps stay with the same edition. Tape and floppy
editions of a game share a single Japan release. X1 turbo requirements
and boot instructions come from the source record. The
[arcade list](reference/sharp_arcade.csv) supplies the **Arcade ports**
filter and regional names. The [metadata links](reference/sharp_software_aliases.csv)
attach artwork and credits independently of the media match.

```sh
reports=data/logs/computer-retail
for platform in x68000 x1; do
  python -m gamedb prepare-computer "$platform" --report "$reports/$platform.json"
  python -m gamedb.catalog.computer_library "$platform" --fetch
  python -m gamedb prepare-computer-media "$platform"
done
python -m gamedb.catalog.computer_set_builder --platform x68000 --platform x1
python -m gamedb.catalog.computer_publication "$reports" \
  --disk-library /mnt/synology --platform x68000 --platform x1
```

The builder looks for a complete edition in TOSEC first, then in
`/mnt/synology/isos/MESS/ROMs/{x68k_flop,x1_flop,x1_cass}`. Each member
must have a good dump status and match the listed size, format and SHA-1.
Multi-disk sets follow the software list order. The library records modified
dumps and keeps WAV cassette captures separate from floppy formats.

### ZX Spectrum and Amstrad CPC soundtracks

The [reviewed soundtrack list](reference/computer_ay_music.csv) maps each
local file to a game title on its own platform. The Spectrum uses
`ProjectAY/Spectrum/Games`. The CPC uses `ProjectAY/CPC/Games` and
`CPC-ym`. Keep the original file names, including case, so the inventory
keys agree with the installed VGM index. The optional track and composer
columns supply labels and credit corrections.

```sh
for platform in spectrum cpc; do
  python -m gamedb prepare-computer-media "$platform" --vgm-root "/mnt/synology/music/VGM/By Format"
done
python -m gamedb.catalog.computer_publication data/logs/computer-retail \
  --platform spectrum --platform cpc --disk-library /mnt/synology
```

Add `--publish` to the last command to update both catalogs together.
The [Spectrum music filter](http://larry-tower:8000/catalog/spectrum?media=music)
and [CPC music filter](http://larry-tower:8000/catalog/cpc?media=music)
show games with a linked score. ZXTune plays the original files in the
browser, including LHA-compressed YM files. AY song names, durations and
the default song come from the file header. The CPC player groups separate
YM tracks into one playlist. Selecting **AY files** or **YM files** opens
that version first when a game has both.

### Filling computer descriptions and artwork gaps

Run this after preparing the computer media reports. Use repeated `--platform`
options to limit the pass to the systems you have prepared.

```sh
reports=data/logs/computer-retail
python -m gamedb.catalog.computer_enrichment --reports "$reports" \
  --output "$reports/enriched" --launchbox data/launchbox/Metadata.zip --fetch
```

The command adds descriptions and fills missing covers and screenshots
without changing the work or release keys. It reads local Libretro
thumbnails from `thumbnail-source` under the computer cache. The optional
`--fetch` requests missing LaunchBox images and checks the bytes against
the metadata. Omit `--launchbox` to reuse the private computer index.
An exact Hall of Light ID can supply an OpenRetro description for an
Amiga game with no matched LaunchBox overview. The detailed report counts
additional images under `supplementalArtwork` and descriptions by source.
Pass the enriched directory to the publication command to use those reports.

### Publishing the computer catalogs

The [Computers section](http://larry-tower:8000/#computers) links to
[Amiga](http://larry-tower:8000/catalog/amiga),
[Atari ST](http://larry-tower:8000/catalog/atarist),
[Atari 8-bit](http://larry-tower:8000/catalog/atari8),
[PC-98](http://larry-tower:8000/catalog/pc98),
[Sharp X68000](http://larry-tower:8000/catalog/x68000?origin=arcade),
[Sharp X1](http://larry-tower:8000/catalog/x1?origin=arcade) and
[Commodore 64](http://larry-tower:8000/catalog/c64) when their
catalogs are published. [IBM PC · eXo](http://larry-tower:8000/catalog/ibmpc)
appears when the eXo index has a PC shelf. It groups PC editions by work
across DOS, Windows and ScummVM and links to the full eXo record. The
collection and environment filters use the published editions. Rebuilding
eXo refreshes this catalog without copying its packages.
The [MS-DOS](http://larry-tower:8000/catalog/exodos),
[Windows 9x](http://larry-tower:8000/catalog/exowin9x) and
[ScummVM](http://larry-tower:8000/catalog/exoscummvm) links open individual V2
catalogs with the same membership as the corresponding V1 shelves. These
collections overlap. Each includes a link back to its own V1 archive.
Unpublished computers keep their V1 links when that archive is available.

The [computer coverage dashboard](http://larry-tower:8000/reports/computers/)
is a dated snapshot. Explorer serves the reviewed `Computer-Coverage.html`,
`Computer-Coverage.pdf` and `Computer-Coverage.xlsx` files when included under
`gamedb/explorer/assets/reports/` in its image. The hosted HTML uses
origin-relative catalog links. The report files stay out of version control.
Computer catalogs can be browsed before ROM packaging. They use the retail
API and have a separate scope from console generation reports.

Atari ST uses the [genre mapping](gamedb/catalog/atarist_genres.py) when
publishing. The original Atarimania categories remain searchable, appear in
edition details and continue to work in saved genre links. Select
**Exclude education** to leave educational titles out of a search.

Use the Explorer image containing the computer routes. Mount the artwork
read-only at `/data/media/computers`, preserving each platform's
`<platform>/images` directory. Compose uses
`GAMEDB_COMPUTER_ART_HOST_ROOT` or the local collection cache by default.
On the tower, check the active pinned release and its overrides before
recreating Explorer. Keep raw media reports outside the public artwork mount.

With the project's database and VGM index available, run the following
from the project root. Omit `--publish` to validate the input and print
the totals without writing to PostgreSQL.

```sh
python -m gamedb.catalog.computer_publication data/logs/computer-retail --publish
```

The default refreshes Amiga and Atari ST. To refresh a subset in one
transaction, select each catalog explicitly.

```sh
python -m gamedb.catalog.computer_publication data/logs/computer-retail \
  --platform pc98 --platform atari8 --platform c64 --publish
```

Explorer serves
previews and scans from the mounted artwork directory. It uses inventory
keys for playback. The music filter counts games with playable assets.
The Amiga DW and MOD filters also select the matching score first when
a game has multiple soundtracks. Regional records,
editions and artwork appear together on the game page. A publication
does not modify the V1 library, the VGM inventory or ROM packages.

### Computer release library

The seven disk-based V2 computer catalogs can share a library under
`/mnt/synology/roms/GameDB/<platform>`. Each regional release has one ZIP
named with its title, market and stable release key. Multi-image sets include
an ordered UTF-8 M3U. The ZIP comment stores the original source, image names,
sizes and checksums. The library can serve downloads independently of TOSEC.

Run the builder from the host with the current media reports, a readable
package inventory and write access to the library. It prefers complete TOSEC
sets, then verified No-Intro matches. The three TOSEC collections remain
under `/mnt/synology/isos`. No source archive is modified.

```sh
python -m gamedb.catalog.computer_set_builder --root /mnt/synology --download
```

PC-98 also uses the saved Neo Kobe inventory from the source survey. Keep
the original collection under `/mnt/synology/isos/Scene/NEC PC-98`. The
builder fills gaps after TOSEC using approved GSDB associations. It checks
ZIP sizes and CRCs against the survey, selects one image per floppy within
one archive, and orders the disks by number or role. Unconfirmed labels,
gaps and releases with only a hard disk or CD stay available for review
in `pc98-library.json`.

Omit `--download` for local copies only. With it, the two Atari catalogs
can fill gaps from downloads linked on cached Atarimania edition pages.
The builder checks each page against the media report, downloads supported
images and checks disk counts and ordering. For compilations and named
disks, [reviewed orders](reference/atarimania_image_order.csv) apply only
to the listed platform, source record and complete set of image hashes.
Two single-sided ST disks can
correspond to one double-sided image with data on both sides. Unclear sets
stay out of the library. Repeat `--platform` to select systems or use
`--limit` to bound requests per platform. Reruns verify existing ZIPs and
leave them in place. Review `<platform>-library.json` in the reports directory
for source details and remaining gaps. Image integrity checks do not prove
the program boots.

To check the library against the catalogs, run

```sh
python -m gamedb.catalog.computer_publication data/logs/computer-retail \
  --disk-library /mnt/synology --platform atarist --platform atari8 \
  --platform amiga --platform c64 --platform pc98 --platform x68000 --platform x1
```

Add `--publish` to update the selected catalogs once Explorer supports the
library and has the read-only `roms` mount. Keep `--disk-library` on future
refreshes to retain those links. For a single platform, `--disk-review FILE`
writes the verified inventory even on a dry run.

### Amiga floppies

The Amiga catalog links No-Intro IPFs and TOSEC game ADFs and SPS IPFs
to existing OCS, ECS and AGA releases. It keeps CD32, CDTV, CD rips,
demos, known bad dumps and incomplete sets out of the downloads.
The inventory never adds a new game or territory.

Run these commands after preparing the Amiga roster and media report.
The first checks the roster's cached MAME, OpenRetro and Libretro source
digests and writes a private `amiga-disk-sources.json`. The second checks
the package inventory and writes a release-by-release audit.

```sh
reports=data/logs/computer-retail
python -m gamedb.catalog.amiga_disk_sources "$reports"
python -m gamedb.catalog.computer_publication "$reports" --platform amiga \
  --disk-review "$reports/amiga-disk-review.json"
```

Add `--publish` to the second command to replace only the Amiga catalog.
For publication on another host, keep `amiga-disk-sources.json` beside
`amiga-media.json`. Regenerate the references whenever the regional draft
changes. Without the snapshot the publisher reads the draft and source
files locally.

An IPF archive must match a complete MAME edition by size and SHA-1, or
have a documented Libretro first disk and a complete numbered No-Intro
archive. Identical SPS and No-Intro sets appear once. OpenRetro file lists
and [reviewed ADF sets](reference/amiga_adf_sets.csv) identify shared data
disks when only the boot disk carries a crack label. Reviewed sets record
the volume names, ordered disk hashes and expected regional release.
The release must also match independently for retired Hall of Light IDs.
Otherwise the TOSEC edition labels must agree across the whole set. Regional
selection checks the title, publisher, year, chipset, market and language
against the available edition evidence. Unresolved regions stay in the audit.

For both Amiga and Atari ST, the [TOSEC naming convention](https://www.tosecdev.org/tosec-naming-convention)
treats a missing country and language as English or language-neutral. This
can resolve a tie when exactly one release supports English and all other
candidates have known languages that exclude English. Europe and the UK
remain separate markets.

The media selector offers ADF and IPF filters. Documented ADF variants
without trainer or hack flags generally take priority over IPF, followed by
other ADFs. The [PUAE observations](reference/amiga_puae.csv) record the
stage reached with a specific set and Kickstart version.
The authenticated `GET /api/v1/amiga/releases/{release}/disk-sets/{set}/download`
verifies each member before returning a ZIP. Extract it and open the
relative M3U playlist for multi-disk games. AGA playlists include an
`(A1200)` model tag. [PUAE](https://docs.libretro.com/library/puae/)
uses the playlist for disk changes and needs CAPSIMG for IPF.

### Atari ST disks and add-ons

The Atari ST publication reads verified local No-Intro IPF archives and
TOSEC STX and ST disks in Games, Educational and Applications. Only existing
catalog releases qualify. Multi-disk sets stay within one folder, which
also determines where the download service checks the images. To review
the matches without publishing, run

```sh
reports=data/logs/computer-retail
python -m gamedb.catalog.computer_publication "$reports" --platform atarist \
  --disk-review "$reports/atarist-disk-review.json"
```

Add `--publish` to replace only the ST catalog. The private audit lists
accepted release keys, source record IDs and held archives with their reasons.
Publication refreshes these links whenever the package inventory is present.
The [title mappings](reference/atarist_disk_titles.csv) reconcile spellings.
TOSEC matching checks the publisher and distributor first. It also accepts
a developer, licensor or game designer credited on a dated edition. No-Intro supplies an
explicit market. Country, software language,
year, version and disk totals further constrain the choice. A title alone
cannot choose between releases. The [reviewed editions](reference/atarist_disk_editions.csv)
use the ordered image hashes to distinguish otherwise ambiguous sets.
For ST and STX images with no country tag and an explicit or implied English
language, prefer an English-capable European release when several markets
of one game still fit. The audit records this preference in `marketBasis`.
It cannot break a tie between games or override explicit country or
translation tags. The original sales territory may remain unknown.

The [publisher reviews](reference/atarist_disk_credits.csv) bind a particular
archive credit to a regional publisher by ordered image hashes and record.
The explicit version and language must agree with the edition. For example,
TOSEC credits FTL on the English 1.2, German 1.2 and French 1.3 Dungeon
Master disks that correspond to Mirrorsoft releases.

The [date reviews](reference/atarist_disk_dates.csv) bind exact ordered
disk hashes to an Atarimania record, its release year and the archive year.
For example, the English Zork disks carry the copyright dates seen in the
games. The ST catalog dates are later. The publisher, market, language,
version and disk checks still apply to reviewed dates.

The [single-disk repacks](reference/atarist_repacked.csv) link specific
double-sided ST and STX images to editions sold on two single-sided disks.
The table records the image hash, disk geometry and number of nonuniform
sectors on side two. This includes images without a crack flag, such as the
English and French editions of Bobo. Playability requires a separate check.
The [reviewed layouts](reference/atarist_disk_layouts.csv) also cover sets
that consolidate several single-sided disks. Each review applies to one
Atarimania record and the complete ordered sequence of image hashes.
For Zak McKracken both English two-disk sets contain the same 59 room files
as the Atari ST edition in eXoScummVM. The purported single-disk copy
contains only 16. The [original manual](https://www.gamesdatabase.org/Media/SYSTEM/Atari_ST/manual/Formated/Zak_McKracken_and_the_Alien_Mindbenders_-_1988_-_LucasArts_-_Lucasfilm.pdf#page=4)
describes the two-disk layout.

The **Menu disks** filter shows games available on a compilation when no
standalone set is linked in any region. Each download contains the full
image or the ordered pair needed by the selected game. Use the launch
instructions for the menu key, program name and any disk swap. A compilation
cannot serve as the base disk of an add-on.

The [Atari Legend mappings](reference/atarist_menu_disks.csv) and references
to Atari Legend in the date reviews adapt
[Atari Legend's database export](https://www.atarilegend.com/data/database-dumps/)
of 20 December 2026 and are shared under
[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
This table pairs the local image's SHA-1 with the SHA-512 of the corresponding
raw or MSA-encoded image in the export. It covers intact single-disk menus
with an identified game entry. The commercial release's title or alias,
year and company must also match an existing Atarimania edition.

The [ST Compile Index reviews](reference/atarist_indexed_menus.csv) record
separate Hatari tests of local TOSEC images. The original indexes provide
leads. The index column identifies a database row by ID or a text file by
line number. For each match, check the program against the catalog and
record its exact launch steps, the last screen observed, the machine and
TOS version. The importer requires all reviewed disk hashes in order and
checks the regional release, record, title, year, publisher, software
languages and catalog version. Blank edition fields also have to match.
The market identifies the catalog entry. A compilation may have circulated
in other markets. Launch tests do not establish full playthroughs.

The [add-on list](reference/atarist_addons.csv) places data disks, expansions
and hint disks under their parent games. Their own regional releases keep
their keys and publishers. Old game links open the parent page. A required
data disk within a numbered set stays with that set.

Only complete, coherent sets qualify for download. Numbered disks can have
different roles such as Intro, Graphics and Data. The **Unconfirmed sets**
filter shows games with at least one unresolved regional set. Its release
row lists disk numbers without an eligible match, or reports an unconfirmed
pairing when every number occurs but the versions may differ. Other regions
of the same game can still have downloads.

Untested sets generally
prefer unmarked STX, IPF and ST in that order, then cracks and other
modifications. An unmarked image has no guarantee of authenticity.
[Hatari observations](reference/atarist_hatari.csv) describe only the stage
reached with a specific set, 1 MB of RAM and normal floppy timing.
The media selector filters by format and availability. Choose a set in
the release row and expand the disk count to inspect its members.

The authenticated `GET /api/v1/atarist/releases/{release}/disk-sets/{set}/download`
returns a ZIP after checking every image against its published size and
SHA-1. Multi-disk downloads include a relative M3U playlist for
[hatariB](https://docs.libretro.com/library/hatarib/). Extract the ZIP
before opening the playlist or mounting individual disks in standalone
[Hatari](https://www.hatari-emu.org/doc/manual.html). IPF requires CAPS.
An add-on can also request `?base={set}` for its published same-market
base set. The combined playlist starts with the game. Pairing indicates
matching release metadata and does not guarantee in-game compatibility.

## V2 catalog completion

The V2 retail catalog covers hardware through the seventh generation. The
read-only completion report uses the same platform scope, groups Home consoles
and Handhelds by platform, and includes subtotals for each type.

```sh
mkdir -p data/logs
docker compose --profile public exec -T explorer \
  python -m gamedb.explorer catalog-completion --format csv > data/logs/retail-catalog-completion.csv
```

Each title coverage rate uses the platform's published titles across its listed
markets as the denominator. Add-on releases count toward their parent
platform's title coverage. A ROM match can be a verified original or a reviewed
local prepatched archive. The report also counts titles with linked artwork,
linked box art, locally available indexed manuals, indexed soundtrack tracks
or archives, and on-demand soundtrack sources.

The translation counts show indexed entries with a local patch file and the
distinct indexed targets in the verified retail ROM inventory. A target can be
a cartridge revision, a disc set, or a complete arcade set. Several translations
can share a target. Use `--format json` for structured output with the generation
time and platform keys.

## Neo Geo retail catalog

Explorer’s **Neo Geo retail catalog** at `/catalog/neogeo` covers 148 original
MVS games, including 117 with AES releases. Each title has one page with its
cartridge release dates and numbers. The roster adapts the pinned release list
under CC BY-SA 4.0 and uses MAME’s cartridge records for set and revision
names. [Pinned release list](https://en.wikipedia.org/wiki/Special:PermanentLink/1378818686#Games) · [MAME cartridge records](https://github.com/mamedev/mame/blob/mame0285/hash/neogeo.xml)

```sh
python -m gamedb sync-neogeo-soundtracks
python -m gamedb seed-neogeo --report data/logs/neogeo-retail/matches.json --publish
python -m gamedb sync-neogeo-manuals --catalog data/logs/neogeo-retail/matches.json \
  --root "/mnt/synology/photo/Manuals/Neo Geo"
docker compose exec -T explorer nice -n 10 python -m gamedb.explorer warm-manual-cache neogeo
```

Catalog cards prefer verified AES covers. MVS galleries show arcade art,
title screens, and gameplay captures. Each gallery's manual
thumbnail follows the selected release. The MVS release table can link an
AES booklet when an arcade document is unavailable. [MVS Archive](https://www.mvs-archive.net/) · [Neo Geo cover scans](https://www.vgmuseum.com/scans/neogeo.html) · [RQ87’s AES manuals](https://rq87.flyingomelette.com/RQ/NG/MS/aes.html) · [Manual scans](https://archive.org/details/SNKNeoGeoMVSManuals)

The soundtrack sync verifies the reviewed VGM archives by SHA-256 and indexes
their tracks and composer tags in the shared VGM library. The library includes
VGMRips packs mirrored in JoshW’s Hoot archive and the Internet Archive.
[VGMRips Neo Geo](https://vgmrips.net/packs/system/snk/neo-geo) · [JoshW Hoot archive](https://hoot.joshw.info/!MDScene_Arcade_VGM/)

The release pages link your existing FinalBurn Neo and MAME sets and offer
authenticated Arcade bundles with the required BIOS and parent packages.
League Bowling and Thrash Rally support single-cabinet bundles. The manifest
records the undumped link MCU in `omittedOptional` for the reviewed DAT
versions. [MAME Neo Geo driver](https://github.com/mamedev/mame/blob/mame0285/src/mame/neogeo/neogeo.cpp)

**Has translation** filters the catalog to releases with a local patch. Put
the patch files listed in `reference/neogeo_translation_reviews.json` in the
source directory and run `python -m gamedb sync-neogeo-translations --source
data/media/cache/neogeo-retail/translation-sources`. The patches use the
original Japanese cartridges in NeoSD `.neo` format. [Quiz Detective patches](https://pepalacant.itch.io/neogeo-quiz-games-translation-to-spanish-and-english) · [Quiz Marukochan and Quiz KOF patches](https://pepalacant.itch.io/quiz-maruko-chan-and-quiz-kof-neogeo-translations-spa-eng)

Omit `--publish` from the seed command for a read-only coverage report.

## PlayStation retail catalog

The Game-Rave checklist covers US retail games and licensed
compilations. GameDB links those titles to local, SHA-1-verified US Redump
discs and shows their pressings, printed serials, and controller details.
The reviewed matches document title variations and retail boxes whose discs
have separate Redump entries. [Game-Rave checklist](https://game-rave.com/?page_id=105) · [Reviewed matches](reference/playstation_retail.json)

```sh
python -m gamedb seed-playstation --report data/logs/playstation-retail/matches.json --publish
python -m gamedb sync-playstation-manuals --catalog data/logs/playstation-retail/matches.json \
  --root /mnt/synology/photo/Manuals/PlayStation
docker compose exec -T explorer nice -n 10 python -m gamedb.explorer warm-manual-cache playstation
```

Open **PlayStation** in Explorer or go to
`/catalog/playstation`. The catalog uses Libretro and LaunchBox artwork,
scans of original booklets, and soundtrack sets from the configured VGM
library. [Kirkland’s Manual Labor](https://www.videogamemanual.com/ps1/index.html) · [Sony PlayStation Manuals archive](https://archive.org/details/SonyPlaystationManuals)

Omit `--publish` for a read-only audit. Pass `--sources` to reuse saved
reference indexes from a different directory. The default cache is
`data/media/cache/playstation-retail`.

Both Compose configurations mount the manual library read-only.

### Preparing international PlayStation releases

Run the preparation step on the workstation while RomVault scans.
It reads the Redump DAT, `data/rdb/Sony - PlayStation.rdb` and
`data/launchbox/Metadata.zip`. It needs neither a database nor a mounted ROM
share. Use `--rdb`, `--launchbox` or `--output` to override those paths.
The optional DuckStation snapshot adds Japanese names, years and credits by
serial. Cache it once to use the offline command below. Omit
`--duckstation FILE` to prepare a plan without it.

```sh
db=data/media/cache/playstation-retail/duckstation-gamedb.yaml
mkdir -p "$(dirname "$db")"
curl --fail --location --output "$db" \
  https://raw.githubusercontent.com/stenzek/duckstation/c5a0ba997fe9c3f2e58bf057d2f027f81c1bac32/data/resources/gamedb.yaml

python -m gamedb prepare-playstation \
  --dat "$HOME/Games/Roms/DatRoot/Redump/Sony - PlayStation/"*.dat \
  --duckstation "$db"
python -m gamedb seed-playstation --world \
  --report data/logs/playstation-retail/world/preview.json
```

The default plan is `data/logs/playstation-retail/world/plan.json`.
Pass `--world PATH` to reuse it from another checkout. Regenerate it when
the DAT or source metadata changes. Run the second command again after a
fresh RomVault export has been imported, derived and projected. Check
`worldAudit` in the report for unavailable files, mismatches and incomplete
sets. Use `--world --publish` to publish the combined catalog after review.
Omitting `--world` builds the original US-only snapshot.

The DAT provides the roster and expected contents. The first BIN identifies
Libretro metadata. Every CUE and BIN in a complete pressing must match the
verified inventory by name, size and SHA-1 before an archive is linked.
Regional editions keep distinct release keys and share game pages through
unambiguous LaunchBox names and aliases. The US checklist retains its keys
and reviewed pressings. [Regional reviews](reference/playstation_world.json)
include serial corrections, additional summaries and disc exceptions.
For example, [Astronoka](https://www.psxdatacenter.com/games/J/A/SLPM-86088.html)
ships with a separate demo disc.

The preparer checks the DuckStation snapshot by SHA-256. For a regional
release with several serials it uses the earliest known issue year when
the year is missing. Titles, credits and genres require agreement among
nonempty values. Japanese names become search aliases after matching.
[Reviewed images](reference/playstation_world_artwork.json) require the
same serial, regional title and market. They fill empty slots and identify
screens and logos shared with other regions. These additions travel with
the plan and cannot establish ownership.

Explorer's region menu includes Japanese releases with no linked US, Canadian
or PAL edition and those with an explicit English tag. **PAL · no other region
linked** shows games whose current releases are all PAL. Alternate titles may
still hide another region's release. Searching for an exact PlayStation serial
selects that release's cover and details. The **Has translation** filter
uses the local patch index independently of those DAT tags.

Import translations after publishing the PlayStation catalog. The builder uses
`xdelta3`, reads PPF3 patches directly, and uses 7-Zip for archive members that
libarchive cannot read. [Reviewed disc builds](reference/playstation_translation_reviews.json)

```sh
python -m gamedb sync-playstation-translations \
  --source /mnt/synology/backup2/romhacking.net-20240801/translations/psx \
  --workers 3 \
  --report data/logs/playstation-retail/translations.json
```

For the first import, save the author's Final Fantasy VII v1.02b ZIP in
`data/media/translations/playstation/sources` under its original filename.
Later imports reuse the checked patch archive in the library. [Final Fantasy VII patch release](https://www.mediafire.com/file/2xavtjvpfoay4ar/file)

Reviewed Japanese patch archives are linked after the published disc names,
input track hashes and patch archive hashes pass verification. Projects marked
`patchOnly` offer the original archive. Only verified builds offer a
**Download disc set** button that uses the GameDB API key. GameDB checks
the original and patched tracks against pinned SHA-1
values and recalculates XA sector checksums in the reviewed PPF builds.
Reviews with `discFormat` set to `chd` convert the checked patched disc with
`chdman` and verify the resulting CHD. The original CUE layout and unchanged
audio tracks carry through the conversion. Multi-disc ZIPs include `Play.m3u`
with the launch files in disc order. The library lives in
`data/media/translations/playstation` and both Compose configurations mount it
read-only in Explorer. Set `GAMEDB_PLAYSTATION_TRANSLATION_ROOT` when running
Explorer with a library in another directory. [CD-ROM XA sector format](https://www.ecma-international.org/wp-content/uploads/ECMA-168_2nd_edition_december_1994.pdf)

## Mega Drive retail catalog

The Mega Drive catalog uses a pinned licensed game list and reviewed
cartridge compilations. It keeps the titles and dates shown for
Japan, North America, PAL, Brazil, South Korea, and Asia. Release notes on Sega
Channel and Meganet identify games and editions that were available only on
those services. The snapshot attributes the adapted release data to Wikipedia
contributors under CC BY-SA 4.0. [Pinned release list](https://en.wikipedia.org/wiki/Special:PermanentLink/1386009379#Licensed_games)

```sh
python -m gamedb seed-megadrive --report data/logs/megadrive-retail/matches.json --publish
python -m gamedb sync-megadrive-manuals --catalog data/logs/megadrive-retail/matches.json \
  --root "/mnt/synology/photo/Manuals/Mega Drive"
```

Open **Mega Drive retail catalog** in Explorer or go to `/catalog/megadrive`.
The seed matches region and verified No-Intro content, using MAME cartridge
hashes and the reviewed aliases in `reference/megadrive_retail_aliases.csv`.
`reference/megadrive_retail.json` records reviewed compilations, supplemental
retail releases, and exact archive exceptions for original cartridges,
including some independently published releases. The report measures release
and asset coverage by market.
Omit `--publish` to generate a report in a read-only database transaction.

The regional pages show LaunchBox descriptions and artwork, Libretro images
and ROM header codes, MAME cartridge details, Sega Retro scans, Digital Press
manuals, and matched VGM soundtracks. Source indexes are cached under
`data/media/cache/megadrive-retail`. Use `--sources` to choose a cache directory
or `--html` to use a saved copy of the pinned release list. The manual sync
checks source hashes where supplied and publishes local PDFs to the shared
manual viewer. The two Compose configurations mount the library read-only.

Warm cover and page previews after syncing the library. Run the warmer in
Explorer so it uses the same manual mount and cache paths as the reader.

```sh
docker compose exec -T explorer nice -n 10 python -m gamedb.explorer warm-manual-cache megadrive
```

The command reuses existing previews and reports any unreadable manuals. Use
`snes` to warm the SNES library or `--workers` to adjust concurrency.

Import the Genesis translations from the local ROMhacking.net backup after
publishing the catalog.

```sh
python -m gamedb sync-megadrive-translations \
  --source /mnt/synology/backup2/romhacking.net-20240801/translations/genesis \
  --report data/logs/megadrive-retail/translations.json
```

Explorer shows patches under the matching regional release. **Has translation**
filters the catalog, and **Download ROM** builds a translated `.md` from the
verified cartridge using the GameDB API key. The [reviewed packages](reference/megadrive_translation_reviews.json)
record the exact IPS members and base ROMs for packages that needed individual
verification. The audit lists projects that could not be matched. The patch
library lives in `data/media/translations/megadrive` and both Compose
configurations mount it read-only. Set `GAMEDB_MEGADRIVE_TRANSLATION_ROOT` when
running Explorer directly with a library created using `--root`. Some older
patch archives require `7z` to extract their members.

## Master System and Mark III retail catalog

Explorer serves the catalog at `/catalog/mastersystem`. The pinned list
provides Japanese, North American, PAL, and Brazilian releases, including
Sega Cards and retail compilations. SMS Power! supplies additional documented
Brazilian editions and scans. Dates remain blank where the source gives only
the region. The regional picker selects the cover, manual, and ROM
for that edition. Pack-in games link to their compilation. [Pinned release list](https://en.wikipedia.org/wiki/Special:PermanentLink/1383992196) · [SMS Power! release index](https://www.smspower.org/Games/SMS)

```sh
python -m gamedb sync-mastersystem-soundtracks
python -m gamedb seed-mastersystem --report data/logs/mastersystem-retail/matches.json --publish
python -m gamedb sync-mastersystem-manuals --catalog data/logs/mastersystem-retail/matches.json \
  --root "/mnt/synology/photo/Manuals/Master System"
python -m gamedb sync-mastersystem-translations --source /mnt/synology/backup2/romhacking.net-20240801
docker compose exec -T explorer nice -n 10 python -m gamedb.explorer warm-manual-cache mastersystem
```

The seed uses SHA-1-verified No-Intro content and MAME cartridge records.
`reference/mastersystem_retail.json` records reviewed title aliases, regional
reissues, and archive exceptions. Omit `--publish` for a read-only report.
Use `--sources` to reuse the source indexes cached under
`data/media/cache/mastersystem-retail`. [MAME Master System software list](https://github.com/mamedev/mame/blob/mame0285/hash/sms.xml)

Manuals come from Sega Retro and the Internet Archive. The soundtrack player
uses the existing JoshW library and the reviewed, SHA-256-pinned SMS Power!
packs.
[Sega Retro manual scans](https://segaretro.org/Category:Master_System_EU_manual_scans) · [Internet Archive manual collection](https://archive.org/details/sega_master_system_manuals) · [SMS Power! VGM archive](https://www.smspower.org/Music/VGMs)

## PC Engine and TurboGrafx-16 retail catalog

Explorer serves the Japanese and North American HuCards at `/catalog/pcengine`,
including the cards enhanced by SuperGrafx. Japan's two *R-Type* cards and the
combined North American release each have their own date, artwork, manual,
and ROM archives. The release list is adapted under CC BY-SA 4.0. [Pinned release list](https://en.wikipedia.org/wiki/Special:PermanentLink/1386073683#List_of_games)

```sh
python -m gamedb seed-pcengine --report data/logs/pcengine-retail/matches.json --publish
python -m gamedb sync-pcengine-manuals --catalog data/logs/pcengine-retail/matches.json \
  --root "/mnt/synology/photo/Manuals/PC Engine"
python -m gamedb sync-pcengine-translations --source /mnt/synology/backup2/romhacking.net-20240801
docker compose exec -T explorer nice -n 10 python -m gamedb.explorer warm-manual-cache pcengine
```

The seed matches SHA-1-verified No-Intro content and uses MAME cartridge
records for Japanese titles, product codes, and regional variants.
`reference/pcengine_retail.json` records reviewed matches. Omit `--publish`
for a read-only report. Use `--sources` to reuse indexes cached in
`data/media/cache/pcengine-retail`. [MAME PC Engine software list](https://github.com/mamedev/mame/blob/mame0285/hash/pce.xml) · [MAME TurboGrafx-16 software list](https://github.com/mamedev/mame/blob/mame0285/hash/tg16.xml)

The soundtrack player uses the existing local HES library and reads named
songs from its M3U playlists. [PC Engine Manual Project](https://www.pcemanuals.org/) · [Konami manuals](https://www.konami.com/games/pcemini/manual/jp/en/) · [JoshW HES archive](https://hes.joshw.info/)

## Nintendo 64 retail catalog

Explorer serves the original Game Paks at `/catalog/n64`. The catalog covers
Japanese, North American, and PAL releases plus verified Brazilian cartridge
variants. It lists Australia's *HSV Adventure Racing!* under *Beetle Adventure
Racing!* with its own artwork, manual, and archive. The release list is adapted
under CC BY-SA 4.0. [Pinned release list](https://en.wikipedia.org/wiki/Special:PermanentLink/1386089812#Games)

```sh
python -m gamedb seed-n64 --report data/logs/n64-retail/matches.json --publish
python -m gamedb sync-n64-manuals --catalog data/logs/n64-retail/matches.json \
  --root "/mnt/synology/photo/Manuals/Nintendo 64"
python -m gamedb sync-n64-translations --source /mnt/synology/backup2/romhacking.net-20240801 \
  --report data/logs/n64-retail/translations.json
docker compose exec -T explorer nice -n 10 python -m gamedb.explorer warm-manual-cache n64
```

The seed matches verified No-Intro archives and compares their 16-bit
byte-swapped SHA-1 fingerprints with MAME cartridge records. Reviewed matches
are recorded in `reference/n64_retail.json`. Omit `--publish` for a read-only
report. Use `--sources` to reuse saved indexes from `data/media/cache/n64-retail`.
[MAME Nintendo 64 software list](https://github.com/mamedev/mame/blob/mame0285/hash/n64.xml)

Manuals are mirrored to the local library for flipbook browsing. The soundtrack
player uses the existing USF library, including shared sound libraries needed by
miniusf tracks. [Spoonman's manual archive](https://archive.org/details/N64Manuals) · [Emulation64.fr manuals](https://www.emulation64.fr/?page=notices) · [JoshW USF archive](https://usf.joshw.info/)

The translation importer verifies the required cartridge byte order and tests
each build against the local ROM. Explorer serves IPS, BPS, UPS, and supported
xdelta patches and produces big-endian `.z64` images. Install `xdelta3` when
running the importer or Explorer outside Compose.

## Sega Saturn retail catalog

Open `/catalog/saturn` in Explorer for the original Saturn game discs. The
catalog covers Japan, North America, and PAL releases plus reviewed Brazilian,
Korean, and Taiwanese variants. It adapts the release list under CC BY-SA 4.0.
Verified Redump archives are grouped in disc order using their boot headers and
documented pressings. [Pinned release list](https://en.wikipedia.org/wiki/Special:PermanentLink/1382248864#Games) · [MAME Saturn software list](https://github.com/mamedev/mame/blob/mame0285/hash/saturn.xml)

```sh
python -m gamedb import-vgm --root "/mnt/synology/music/VGM/By Format" --joshw-bucket ssf --publish
python -m gamedb seed-saturn --report data/logs/saturn-retail/matches.json --publish
python -m gamedb sync-saturn-manuals --catalog data/logs/saturn-retail/matches.json \
  --root "/mnt/synology/photo/Manuals/Saturn"
python -m gamedb sync-saturn-translations --source /mnt/synology/backup2/romhacking.net-20240801 \
  --report data/logs/saturn-retail/translations.json
docker compose exec -T explorer nice -n 10 python -m gamedb.explorer warm-manual-cache saturn
```

Use `--sources` on the seed command to reuse saved indexes and boot headers
from `data/media/cache/saturn-retail`. Omit `--publish` for a read-only audit.
Soundtracks use SSF and shared sound libraries, streamed tracks, and lossless
FLAC playback copies of APE recordings. Install `ffmpeg` for these copies when
running outside Compose.
[Original manual scans](https://archive.org/details/segasaturnmanuals) · [JoshW Saturn soundtracks](https://ssf.joshw.info/)

`reference/saturn_translation_reviews.json` identifies the exact original
discs and patch archives. The importer verifies source and output checksums
before making translated disc sets available in Explorer. Projects that use
their own patcher include the original patch and the authors’ instructions. Store
the reviewed upstream packages under `data/media/translations/saturn/sources`
and install `xdelta3` and `7z` to build locally.

## PC-FX, Amiga CD32, and 3DO retail catalogs

Explorer serves `/catalog/pcfx`, `/catalog/cd32`, and `/catalog/3do`. The
versioned rosters cover original games and documented compilations. Redump
pressings take precedence, and verified TOSEC-ISO editions fill gaps. Reviewed
multi-disc sets retain their published order. [PC-FX release list](https://en.wikipedia.org/wiki/Special:PermanentLink/1358713489#Games) · [Amiga CD32 release list](https://en.wikipedia.org/wiki/Special:PermanentLink/1386160616#Games) · [3DO release list](https://en.wikipedia.org/wiki/Special:PermanentLink/1381196470#Commercially_released_games)

```sh
python -m gamedb import-vgm --joshw-bucket cdi --publish
python -m gamedb import-vgm --joshw-bucket 3do --publish
python -m gamedb seed-optical pcfx --report data/logs/early-disc-retail/pcfx-matches.json --publish
python -m gamedb seed-optical cd32 --report data/logs/early-disc-retail/cd32-matches.json --publish
python -m gamedb seed-optical 3do --report data/logs/early-disc-retail/3do-matches.json --publish
python -m gamedb sync-optical-manuals 3do --catalog data/logs/early-disc-retail/3do-matches.json \
  --root "/mnt/synology/photo/Manuals/3DO"
```

Omit `--publish` from the seed command for a read-only coverage report. Use
`sync-pcfx-translations` or `sync-3do-translations` with the local RHDN backup
and the reviewed patch archives. Explorer plays AIFF and AIFC tracks through
cached FLAC conversions. [JoshW CD32 soundtracks](https://cdi.joshw.info/amiga/) · [JoshW 3DO soundtracks](https://3do.joshw.info/) · [Digital Press manuals](https://www.digitpress.com/library/manuals/3do/)

## Dreamcast, PlayStation 2, and GameCube retail catalogs

Use `seed-optical` with `dreamcast`, `playstation2`, or `gamecube`. Dreamcast
covers the international disc library. PlayStation 2 and GameCube cover US
releases. The catalogs use pinned retail lists and verified Redump pressings.
Prepatched images and undubs with an identified base title use the install
manifest and appear alongside translation downloads.

```sh
python -m gamedb seed-optical dreamcast --publish --report data/logs/dreamcast-retail.json
python -m gamedb sync-dreamcast-translations --source /mnt/synology/backup2/romhacking.net-20240801
```

The disc recipe records identify the original pressing and the patch archive.
The sync imports verified builds. Explorer reads the launch path from the ZIP.
An entry with `preparedDiscSha256` uses the reviewed ZIP in the translation
library's `discs` folder. This supports output from tools such as Universal
Dreamcast Patcher and Sega Saturn Patcher.

Sixth-generation game pages play music from the VGM library. For a matched
JoshW archive that has yet to be mirrored, **Load soundtrack** fetches the
listed archive into Explorer's media cache and opens the same playlist.
The browser decoder handles PSF2 and miniPSF2 with their shared libraries.
Explorer also uses vgmstream to prepare FLAC playback copies for streams
such as GameCube AFC files. The Linux x86-64 Explorer image includes
`vgmstream-cli`. [vgmstream r2168](https://github.com/vgmstream/vgmstream/releases/tag/r2168)

SG-1000 releases appear under Master System. Its hardware filter selects the
SG-1000 library, and shared titles can switch between the two releases.

## Atari Jaguar retail catalog

Open `/catalog/jaguar` in Explorer for the 50 original retail cartridge games
across North America, PAL territories, and Japan. Catalog matches use the local
No-Intro inventory and four TOSEC cartridges verified against MAME ROM hashes.
[Pinned release list](https://en.wikipedia.org/wiki/Special:PermanentLink/1374827177#Cartridge) · [MAME cartridge software list](https://github.com/mamedev/mame/blob/mame0285/hash/jaguar.xml)

```sh
python -m gamedb import-vgm --root "/mnt/synology/music/VGM/By Format" --joshw-bucket cdi --publish
python -m gamedb seed-jaguar --report data/logs/jaguar-retail/matches.json --publish
python -m gamedb sync-jaguar-manuals --catalog data/logs/jaguar-retail/matches.json \
  --root "/mnt/synology/photo/Manuals/Jaguar"
docker compose exec -T explorer python -m gamedb.explorer warm-manual-cache jaguar
```

Use `--sources` to reuse saved reference indexes from
`data/media/cache/jaguar-retail`. Omit `--publish` for a read-only audit.

[Digital Press booklet scans](https://www.digitpress.com/library/manuals/jaguar/) · [JoshW Jaguar soundtracks](https://cdi.joshw.info/jaguar/)

## NES and Famicom retail catalog

The catalog covers licensed Japanese, North American, and PAL cartridges,
official multicarts, Bandai Datach, and reviewed original-era North American
independent releases. It adapts the release tables under CC BY-SA 4.0. The seed
matches verified No-Intro archives by title and region, with MAME program and
graphics chip hashes for reviewed variants. [Pinned release tables](https://en.wikipedia.org/wiki/Special:PermanentLink/1385181858#Licensed_games) · [MAME cartridge records](https://github.com/mamedev/mame/blob/mame0285/hash/nes.xml)

```sh
python -m gamedb seed-nes --report data/logs/nes-retail/matches.json --publish
python -m gamedb sync-nes-manuals --catalog data/logs/nes-retail/matches.json \
  --root /mnt/synology/photo/Manuals/NES
python -m gamedb sync-nes-translations \
  --source /mnt/synology/backup2/romhacking.net-20240801/translations/nes \
  --report data/logs/nes-retail/translations.json
```

Open **NES / Famicom retail catalog** in Explorer or go to `/catalog/nes`.
The catalog shows regional LaunchBox and Libretro artwork, MAME board and
cartridge codes, and local NSF and NSFE soundtrack sets. The seed uses the
Rx2.0 Calibre metadata to identify region and language and links PDFs by their
source SHA-1. Source indexes are cached in `data/media/cache/nes-retail`.
Omit `--publish` for a read-only audit. [Rx2.0 Manual Restoration Project](https://www.gamingalexandria.com/wp/2025/04/rx2-0-ressurectionxtras-nes-famicom-manual-restoration-project-complete/)

Explorer mounts the manual and translation libraries read-only. Warm previews
in the Explorer service with `python -m gamedb.explorer warm-manual-cache nes`.

The importer attaches patches to the cartridge revision supported by checksum
evidence. **Download ROM** uses the GameDB API key and builds a `.nes` image
when the patch layout is verified. Reviewed IPS builds check their output
against pinned SHA-1 values. The translation report records projects that
could not be matched. [Reviewed patch packages](reference/nes_translation_reviews.json)

## SNES retail catalog

The first GameDB V2 catalog starts with a [pinned SNES retail release list](https://en.wikipedia.org/wiki/Special:PermanentLink/1384177751#Retail_releases).
It groups titles across Japan, North America, and PAL releases and keeps the
market titles, date precision, and documented editions. The JSON snapshot
records the source revision and attributes the adapted release data to
Wikipedia contributors under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).

Generate a match report against an existing GameDB catalog.

```sh
python -m gamedb seed-snes --report data/logs/snes-retail/matches.json
```

`--html` accepts a saved HTML copy of the pinned revision. The matcher uses
No-Intro releases with complete content signatures, verified hashes, and a
resolved package path. Title and market evidence link the base archives.
Conflicting claims remain reviewable. The retail projection excludes flagged
prototypes, demos, unlicensed titles, modified dumps, and later distribution
variants from base matching. Unclassified tags need a reviewed content signature
and archive label before they qualify. Documented Nintendo Power and SuFami Turbo
editions have their own match scopes.

Publish the snapshot to `app.snes_retail_catalog` and open **SNES retail catalog**
in Explorer, or go directly to `/catalog/snes`.

```sh
python -m gamedb seed-snes --publish
# With the catalog-builder image
docker compose run --rm catalog-builder python -m gamedb.catalog seed-snes --sources /data/media/cache/snes-retail --publish
```

The report command uses a read-only database transaction. Run the publish
command again after a catalog refresh to update the matches and Almanac links.
The report shows title coverage and regional release coverage.
Reviewed matches cite evidence from the [MAME cartridge list](https://github.com/mamedev/mame/blob/mame0285/hash/snes.xml),
the [MAME SuFami Turbo list](https://github.com/mamedev/mame/blob/mame0285/hash/snes_strom.xml),
and locally imported LaunchBox and Libretro metadata.
[`reference/snes_retail_aliases.csv`](reference/snes_retail_aliases.csv) records regional spellings and alternate titles.
[`reference/snes_retail.json`](reference/snes_retail.json) records edition groupings,
supplemental retail releases, reviewed content signatures, and notes for
disputed regional releases.

The same command enriches game and release pages. LaunchBox supplies descriptions.
The regional pages show release dates, publisher and developer credits, product
codes, documented boards, box art, title screens, and manual links where evidence
is available. The artwork viewer also includes gameplay screenshots and clear
logos. The report measures the coverage of each field by market.

The selected release shows genre and player count from the archive's preferred
metadata. Controller icons also show peripherals whose headerless CRC32 matches
a verified base ROM. [OpenEmu SNES input data](https://github.com/OpenEmu/SNES9x-Core/blob/6b1495d48bdef85e04cb96f5050601b9c6be3d88/SNESGameCore.mm)

The regional pages also play SPC sets from the published VGM inventory when
Explorer has a `GAMEDB_VGM_ROOT`. The catalog matches sets to verified editions
and uses named regions and revisions when the rip specifies them. Rerun
`seed-snes --publish` after a VGM import to refresh the links and coverage.

Source indexes are cached in `data/media/cache/snes-retail`. Use `--sources` to
reuse a saved directory. Saved SNES Central scan lists and board pages supply
physical cartridge evidence alongside the catalog's Libretro and MAME records.
`--hash-cartridges` verifies local No-Intro ZIP members against their catalog
SHA-1 and caches SHA-256 fingerprints for ares PCB matches. Later runs reuse
the fingerprints. [SNES Central scans](https://snescentral.com/scan_index.php) · [ares database](https://github.com/ares-emulator/ares/blob/v148/mia/Database/Super%20Famicom.bml)

Manual links retain their market and source. Peebs’ archive and the Kirkland
set cover North America and PAL, and Peebs’ Super Famicom list, Gaming Alexandria
and Nintendo supply Japanese scans. [Peebs](https://sites.google.com/view/snesmanuals) · [Super Famicom manuals](https://sites.google.com/view/superfamicommanuals) · [Gaming Alexandria](https://www.gamingalexandria.com/wp/scans/super-famicom/)

Mirror the manuals from a saved SNES match report into the NAS library.

```sh
python -m gamedb sync-snes-manuals --catalog data/logs/snes-retail/matches.json \
  --root /mnt/synology/photo/Manuals/SNES
```

The command keeps PDFs by market, verifies published checksums where available,
and reuses files from earlier runs. Reviewed replacement sources and page
orders for image scans are in
[`reference/snes_retail_manual_files.json`](reference/snes_retail_manual_files.json).
Explorer shows the selected release's manual cover and opens its local PDF in
a book viewer. The reader and cover previews use Poppler, which is installed in
the Explorer image. Both Compose configurations mount the NAS folder
read-only at `/mnt/manuals`. SNES manuals are under `/mnt/manuals/SNES`.

Import translations from a local ROMhacking.net backup after publishing the
SNES catalog.

```sh
python -m gamedb sync-snes-translations \
  --source /mnt/synology/backup2/romhacking.net-20240801
```

The importer checks the source CRC32 and size embedded in each BPS or UPS file
against a verified retail ROM. For a package containing one IPS file, it uses
the unambiguous base checksums recorded in the backup and records any copier
header or interleaving requirement. Explorer lists the downloads under the
matching release in a Translations table with authors, versions, and release
dates. English patches appear first.

Each entry in the release detail API carries the base release signature, the
base ROM SHA-1, the patch SHA-256, and the required input layout.
The [author reference](reference/translation_authors.json) resolves the
backup's contributor IDs through the NeoROMhacking community directory and
includes saved ROMhacking.net project credits for matching versions and dates.

**Download ROM** generates a translated `.sfc` from the exact verified base at
request time. It handles IPS patches with or without a copier header and
headerless BPS and UPS patches. The archive retains the original ROM and
patch files. Explorer reads the originals through `GAMEDB_ROM_ROOT`.
Interleaved patches remain available as patch downloads.

Launcher clients can read `romDownloadUrl` on supported entries and request it
with the existing GameDB API key in the `Authorization: Bearer` header. The
browser uses the same authenticated route.

```text
GET /api/v1/releases/{baseReleaseSignature}/translations/{key}/download
```

The download sends the output filename in `Content-Disposition` and the full
output SHA-256 in `Repr-Digest`, including on `HEAD` and byte-range responses.
The patched cartridge file is the launch file. A disc set includes
`discDownloadSize`, `discDownloadSha256` and `discLaunchPath` in the translation
entry. Extract the ZIP and launch the relative path, which is `Play.m3u` for a
multi-disc set or the single `.cue` for one disc. A reviewed cartridge output
can also include `outputSha1`. The translation's `sha256` verifies the patch
artifact. Patch-only entries omit `romDownloadUrl`.

The command stores patch files and their release links in
`data/media/translations/snes`, which both Compose configurations mount
read-only. Some older ZIPs require `7z` for Deflate64 extraction. Use `--root`
to write to another directory and set
`GAMEDB_SNES_TRANSLATION_ROOT` when running Explorer directly from that library.

## Integrated releases

Reviewed ZIP packages that are intentionally outside RomVault can be imported
without adding rows to `staging.rv_files`. The maintained manifest supplies the
catalog title and system while every ZIP member is CRC-checked and SHA-1 hashed:

```sh
python -m gamedb import-integrated /mnt/synology/roms/Undub
python -m gamedb derive --rebuild
python -m gamedb rebuild
```

Undub lives on the 918 under `/volume2/roms/Undub`. Explorer reads it through
the existing read-only ROM mount. The deriver mounts only the Undub directory
from that share. Keep the logical prefix `Integrated/Undub` in
[`reference/path_mappings.csv`](reference/path_mappings.csv) when moving the
library. The importer accepts `GAMEDB_INTEGRATED_ROOT` to override its default.

The Undub collection is described by
[`reference/integrated_releases.csv`](reference/integrated_releases.csv). All
of its releases use the `undub` modification tag, including packs whose source
filename describes a narrower audio, video, or edit fix.

## eXo staging

The full eXo library lives in `/volume2/roms/eXo` on the 918. The top level
contains `Data`, `Images`, `Manuals` and the nested `eXo` package directory.
For a one-off inventory, give the deriver read-only access to that library.

```sh
docker compose run --rm --no-deps \
  -v /mnt/synology/roms/eXo:/mnt/exo:ro deriver \
  python -m gamedb import-exo /mnt/exo --dry-run
```

Omit `--dry-run` to publish the complete inventory in a single transaction.
An identical revision reuses its snapshot. Source changes create a new
snapshot. The importer reads game ZIP names, media pack directories and
original artwork checksums. The game packages and media stay on the share.

The `staging.exo_document` and `exo_record` tables retain the XML lists,
playlist rules, aliases and runtime indexes. A primary game record belongs to
one platform and one local game ID. `exo_asset` identifies each relative
library path. `exo_location` preserves its loose, packed and URL locations,
including original ZIP member names, positions and available CRCs.

`exo_asset_link` records how a game owns a manual, extra, launch file or
image. Multiple games can display the same artwork. The importer follows
explicit XML paths, per-game folders, media pack membership, eXoGUI's
per-platform primary-title and title-plus-ID lookup, and LaunchBox's local
image and thumbnail IDs. `exo_image_evidence` retains matching rows from the
bundled LaunchBox image databases. A shared public database ID cannot extend
an existing local artwork association to another game. Conflicting copies,
ambiguous associations and missing source references are recorded in
`exo_issue`. Coverage counts are stored in `exo_snapshot.counts`.

## Browsing eXo

The catalog builder and Explorer read `/mnt/synology/roms/eXo` through the
existing read-only ROM mount. Both Compose files set `GAMEDB_EXO_ROOT` to
that path. Existing snapshots use relative file paths, so moving the library
doesn't require reimporting it. Preserve file modification times to nanosecond
precision when copying. Explorer checks them along with each loose file's size.

After staging a new snapshot, publish its editions and attachments on `larry-tower`.

```sh
docker compose run --rm --no-deps catalog-builder python -m gamedb.catalog rebuild --layers exo
```

The MS-DOS, Windows 9x and ScummVM collections appear under **eXo** in the Explorer and in
**Computers** in the TV launcher. An edition can appear under its original hardware and in multiple
collections. ScummVM editions retain their game directory, original platform hint, engine/game ID
and bundled runtime version. An unmapped platform stays discoverable through its collection.
The MS-DOS list includes eXoDOS PC booters and identified DOS editions from eXoScummVM.

The IBM PC list groups verified DOS, Windows and ScummVM editions of a game under one title.
The builder checks names and documented aliases against credits, dates and source identifiers.
Reviewed matches use evidence such as identical game data from the selected edition inside a
bundle. Each edition keeps its own source credits, score and attachments. Earlier eXo detail
links open the grouped game.

A source entry keeps its original LaunchBox fields and regional alternate titles. System snapshots
carry genre, developer, publisher, series and player count through `softwareFacts`. For a row with a
`sourceDetailKey`, `GET /api/v1/exo/{sourceDetailKey}` returns the entries, edition choices and assets.
The entries include full descriptions, dates, ratings, play modes and all remaining source fields.
The public Explorer uses `/api/exo/{sourceDetailKey}` and opens an eXo entry at
`/software/exo/{sourceDetailKey}`. Earlier `/?exo={sourceDetailKey}` bookmarks redirect there.

Manuals, maps, books, music, videos, artwork and collection guides have public
`/related-media/{assetKey}` links. Files stay on the share, including items inside companion ZIPs.
Shared supplements verified by SHA-256 can appear once with multiple credited owners. The TV
launcher shows title details and offers browser links and QR codes for these items.

The default scoring profile adds 75 points for eXo and another 75 for an edition identified as
**IBM / PC Compatibles**. The hardware evidence determines the PC bonus, including for games
packaged with ScummVM. Edit the two weights in `app.user_preference` and rebuild the `scoring` layer
to refresh the rankings. Other applicable
preferences, including gameplay hack penalties, still contribute to each edition's score.
The catalog caches the winner per user, platform or collection, and hack-filter setting.

When eXo wins, `preferredEditionKey` identifies the selected source edition and the catalog uses
its artwork and metadata. An exact score tie favors the existing DAT release. For a matched
installable release, `preferredReleaseSignature`, `installSourceCollection`, `installReleaseTitle`
and `installScore` identify what the launcher can install. Entries available only through eXo
support browsing and media.

## Video game soundtracks

GameDB inventories the music share in place, retaining each source collection,
track, archive and supported companion file. Extracted sets and same-named
archive copies within a collection share a soundtrack entry. ZIPs can supply a
track list when there is no extracted copy. The importer also lists individual
members of UnExoticA LHA and JoshW 7-Zip packages. It preserves Amiga module
names such as `MOD.Title` and keeps sample banks in the same album. The original
packages are available as downloads. SPC ID666 labels, NSF, SID and GBS credits
and subsong counts, and PSF track names and credits appear when available.
NES subsong titles come from NSFe or NSF2 metadata and bundled NSF playlists.

Run a read-only match against the configured catalog before publishing.

```sh
python -m gamedb import-vgm \
  --root "/mnt/synology/music/VGM/By Format" --report /tmp/gamedb-vgm.jsonl
```

The report records source paths, accepted evidence and candidates for ambiguous
matches. SNES matching starts with the full archive or directory name. The
bracketed SNESMusic code and embedded SPC track labels are kept for provenance
and display. PlayStation sets also use consistent PSF game tags when they
preserve the full title and edition in the filename. Both platforms can use
same-platform LaunchBox aliases already associated with the catalog. The
[reviewed title file](reference/vgm_titles.csv) records verified spelling,
regional titles and edition conflicts.

For C64, the SID title must agree with the filename. Composer-folder links
also require the SID year and publisher to agree with a release in GameDB.
The HVSC game folder can corroborate a unique title when the release credits
are missing. Conflicts and remaining mixed collections stay in the inventory
for review. A catalog identity change may require another import to refresh
the matches.

UnExoticA's accompanying game notes provide titles, alternate titles, and
edition evidence for Amiga, CD32 and CDTV. Atari ST matching uses long SNDH
filenames in composer and game folders. The import report retains uncertain
matches for review. Install system libarchive when running the importer or
Explorer directly. Both Compose images include it.

Refresh the cartridge and handheld sets from the HCS64 index with
`python -m gamedb.vgm.fetch_joshw --root "/mnt/synology/music/VGM/By Format"`.
Add `--download` to save the packages under `JoshW/` in that library. Use
`--bucket` to refresh a single index subdomain, such as `spc`. Packages with
the same size and index revision are reused. Downloads prefer a `[fixed]`
archive when both copies share a version. The VGM importer reads the full
package names and platform tags, then lists tracks and shared libraries from
the 7-Zip archives. Place individual JoshW Amiga or CD32 archives under
`JoshW/cdi/amiga/` with their source filenames. The importer can link regional
names when the catalog supports the same soundtrack version, and disc titles
when a rip's notes confirm the name and platform. Ambiguous titles stay in
the matching report.

Use `--bucket psf` to select the PlayStation archive.
Add `--link-existing` to reuse files from `The PlayStation Music Collection PSF`
whose name, size, and revision match the index. It creates hard links under
`JoshW/psf`. The PlayStation catalog and Almanac prefer the JoshW copy when it
covers the same release. The importer reads PSF and XA tracks from the
archives and keeps PSF libraries needed for playback. Game pages also offer
the original archives for sets in other formats. [JoshW PlayStation archive](https://psf.joshw.info/)

Add `--publish` to atomically replace the VGM inventory. In Compose the catalog
builder sees the share at `/mnt/vgm`.

```sh
docker compose run --rm --no-deps --entrypoint python catalog-builder \
  -m gamedb.vgm --root /mnt/vgm --publish
```

Pass `--joshw-bucket psf` to `import-vgm` to refresh just the PlayStation
source. Run `seed-playstation --publish` to update its retail soundtrack links.

Set `GAMEDB_VGM_ROOT=/mnt/vgm` for the Compose Explorer, or set it to the NAS
path when running Explorer directly. Matched games then show their music on the
**Soundtracks** tab in the Almanac. The player handles browser audio and
emulates SPC, SID, PSF, NSF, GBS, GSF, 2SF, NCSF, USF, HES, SNDH, VGM and common
Amiga tracker formats in the browser. ZXTune's bundled vgmstream decoder plays
GENH and PlayStation XA streams. The Soundtracks tab shows a playlist with a
shared player and a source selector for games with several sets. The tab
shows the soundtrack for the preferred release when it has a matching version
and prefers the fixed copy when JoshW publishes a correction. The player can
move between subtunes in GBS, NSF, SID and SNDH. SNDH subtunes appear when
the decoder opens the file. Tracks can load shared libraries from the same
soundtrack. Download links provide the original tracks and archives.
Downloads follow the Explorer's existing public related-media access model.

## Inspecting names

The parser can be exercised without changing the database:

```sh
python -m gamedb parse-name No-Intro 'Example (USA) (En,Fr).zip' --classify
```

See [the database model](docs/database.md), [archive-name rules](docs/archive_names.md),
[current status](docs/status.md), and [SQL index](sql/README.md).

## Explorer

The Explorer opens on **All platforms** in Tiles view. A title opens its
**Almanac** page. Tabs give access to the overview, artwork, releases, related
media and soundtracks. Each tab can be shared using its URL. Back to catalog
returns to the current search, filters and page. Native permalinks verify the
software identity key and use the numeric ID as a lookup hint.

Switch to **Table** to compare archives, scores and regions. Rows still expand
for a quick release comparison. The browser remembers the layout. Both views
search alternate release titles and keep the current filters and page when
you switch.
Platform icons identify systems in the sidebar and the table's Platform column.
The bundled artwork uses the mappings in `reference/system_icons.csv`.
Unmapped systems retain a neutral icon and their names. Artwork attribution is
available through the sidebar’s **Platform icon credits** link.
Click a cover or an image in the artwork gallery to enlarge the original in a
modal. Close it with Escape, the close button, or a click on the backdrop. Focus
returns to the image button and the current search stays in place.
Previous/next buttons and the left/right arrow keys cycle through the current
game's available artwork, wrapping at either end. A counter shows the position
when a game has multiple images.

The Explorer requests artwork near the visible results. Table previews fit
within 128 × 128 pixels and tile and gallery previews within 320 × 320. The
first request generates a WebP from the catalog's selected Libretro or LaunchBox
image. Subsequent requests reuse the file in `data/media/previews`, which both
Compose configurations mount at `/data/media/previews`. For a host process,
`GAMEDB_PREVIEW_CACHE` can override the cache directory. The cache survives
Explorer restarts and regenerates previews when source files change. Browsers
can reuse previews for an hour and revalidate them by ETag. The original
`/media/` URLs continue to serve full-resolution artwork to zoom and launchers.
Choosing a system narrows the current search; **All platforms** widens it again
without clearing the search text. Results remain paginated, and release details
and corrections stay attached to each result's actual system. The explorer's
`GET /api/titles?q=...&page=1&page_size=100` endpoint searches all platforms;
`GET /api/systems/{id}/titles` keeps the same payload scoped to a system.

Use the sidebar category selector to narrow the system tree to consoles,
handhelds, computers, arcade, or other devices. It combines with the tree's text
filter and leaves the current game search scope unchanged. Categories are explicit
values in `reference/canonical_systems.csv` and appear as `category` in the systems
API. See [system classification policies](docs/system_mapping.md) for hybrids and
the rebuild commands needed to publish category changes.

Searchable metadata filters sit beside the game search: genre, developer,
publisher, franchise, players, enhancement hardware, rumble, analog, origin, and
tags. Description is excluded. Select multiple values within a field to match any
of them; different fields must all match. Filters use the selected metadata shown
in game details, combine with title/alternate-title search, and persist through
paging and platform changes. Active chips remove individual values; **Clear
filters** resets metadata filters while keeping the title search.

Filter choices and software counts follow the current platform, title search,
and other fields; a field ignores its own selection so additional choices stay
available. Large lists show the first 100 matching values and support searching.
The title endpoints accept a `filters` query parameter containing a JSON object
such as `{"genre":["Action","Adventure"],"developer":["Nintendo"]}`.
`GET /api/metadata-options?key=genre` accepts the same `q` and `filters`, optional
`system_id`, and a `search` term for finding values.

**Hide ROM hacks** starts enabled in the Explorer and remembers your choice in
this browser. It hides releases tagged `hacked`, `modified` or `trained`.
Translations and undubs stay eligible even with one of those tags. Fixes and
copy-protection cracks alone also stay eligible. When the preferred release is
hidden, the catalog uses the highest-ranked eligible release. Games whose
releases are all hidden drop out of the results.

API clients can request this view with `hide_rom_hacks=1` on the system list,
title searches, metadata options, release details, and both versioned catalog
endpoints. Omitting the parameter returns the full catalog. Title and release
rows expose the boolean `isRomHack` alongside the source `dumpModifications`.
Release details include the alternatives and identify the selected release for
the requested view. Each versioned view has its own ETag. Both preferred
release signatures can be used with the install API.

The Explorer caches the system list, title pages, searches and metadata dropdowns
as they are opened. Requests share a result when the user, system, page, search
and filters match. Each request checks a small database revision that tracks
published scores, metadata, release facts, arcade plans and selected artwork.
The first request after a change loads fresh results. Concurrent requests for the
same result share the work. The cache holds up to 512 entries or 64 MiB, evicts
the least recently used entries and starts empty when the Explorer restarts.

The scoring build stores the preferred release and tie count for each user's
games in PostgreSQL. Even the first visit to a system uses those stored choices.
The metadata build publishes the listing revision. To upgrade an existing catalog
in place, run the following command once before starting the updated Explorer.

```sh
docker compose run --rm --no-deps --build --entrypoint psql catalog-builder \
  -X -v ON_ERROR_STOP=1 --single-transaction \
  -f sql/layers/metadata/095_listing_generation.sql \
  -f sql/layers/scoring/025_cache_preferred_releases.sql \
  -f sql/layers/scoring/027_rom_hack_filter.sql
```

There are two Compose entry points with deliberately different database
ownership:

- `compose.yaml` is the self-contained `larry-tower` deployment and owns
  PostgreSQL.
- `compose.dev.yaml` runs local code against the `PG*` connection in `.env` and
  never starts PostgreSQL.

Explorer and the catalog builder read `TOSEC`, `TOSEC-ISO` and `TOSEC-PIX`
under `/mnt/synology/isos`. On larry-tower, Compose mounts each collection
read-only from the 415's `/volume1/isos` share over NFSv3.
`GAMEDB_TOSEC_NFS_ADDR` defaults to `192.168.0.170`. In development, Compose
uses the workstation's existing `/mnt/synology/isos` mount. Rebuild the
package paths after moving an existing installation to these mount paths.

### Manual and translation libraries

Explorer uses two read-only mounts for all platforms.

| Library | Host default | Compose setting | Explorer path |
| --- | --- | --- | --- |
| Manuals | `/mnt/synology/photo/Manuals` | `GAMEDB_MANUAL_HOST_ROOT` | `/mnt/manuals` |
| Translations | `./data/media/translations` | `GAMEDB_TRANSLATION_HOST_ROOT` | `/app/data/media/translations` |

Both settings point to the parent directory. Manuals retain their existing
NAS names, including `Mega Drive`, `Handhelds/gba` and `Second Generation/atari2600`.
Translations use platform IDs, with handhelds under `handheld/<platform>`
and disc add-ons under `megadrive/segacd`, `pcengine/pcecd` and `neogeo/neogeocd`.
The catalog builder has write access to the translation library for sync jobs.

When upgrading an older checkout, move each `data/media/<name>-translations`
directory intact to `data/media/translations/<name>` before recreating Explorer.
Include hidden indexes, patches, disc sets and source files. For example,
`handheld-translations/gb` becomes `translations/handheld/gb`. Check for any
separate release overrides on the host. A different absolute PDF path changes
the preview cache key. Existing previews can be reindexed, or regenerated
with `warm-manual-cache`.

For direct host runs, `GAMEDB_MANUAL_ROOT` and `GAMEDB_TRANSLATION_ROOT`
override the host defaults. Platform overrides such as `GAMEDB_SNES_MANUAL_ROOT`
take precedence. A sync command's explicit `--root` selects its output directory.

### Running Compose

For workstation development, add this to the local `.env` alongside the tower
connection and use ordinary Compose commands:

```env
COMPOSE_FILE=compose.dev.yaml
PGHOST=larry-tower
PGPORT=9876
GAMEDB_EXPLORER_PORT=8082
```

```sh
# Rebuild and run the local explorer against the tower database.
docker compose up --build -d

# Run one-shot tools against that same database.
docker compose run --build --rm deriver --from-layer names
docker compose run --build --rm catalog-builder rebuild --from-layer scoring
```

On a running tower, check which Compose files created Explorer before
recreating it. A pinned release can use its own source and overrides while
keeping the data and `.env` under `/srv/docker/gamedb`.

```sh
docker inspect -f '{{index .Config.Labels "com.docker.compose.project.config_files"}}' gamedb-explorer
```

For a pinned release, use its deployment instructions and overrides. The
media migration release includes `explorer.sh status`, `explorer.sh apply`
and `explorer.sh rollback`. The rollback configuration maps the previous
image's paths to the reorganized translation library.

For a fresh deployment with `COMPOSE_FILE` unset, copy `.env.example` to
`.env`, retain any credentials that initialized the database and run

```sh
docker compose up --build -d explorer
```

PostgreSQL data is retained at `./data/pgdata`. Application containers connect
to `db:5432`; `PGHOST` and `PGPORT` remain useful for commands run directly on
the host. Set `GAMEDB_EXPLORER_PORT=8080` to change the explorer's host port and
`GAMEDB_POSTGRES_PORT` to change the optional host database port.
The Libretro checkout is expected at `./data/libretro-thumbnails`; the catalog
builder caches its Git path index in `./data/media/cache` and the explorer
serves only selected image files from that read-only checkout.

The deployment stack also exposes the independent tool targets:

```sh
docker compose --profile tools run --build --rm deriver \
  python -m gamedb.derive --plan
docker compose --profile tools run --build --rm catalog-builder \
  python -m gamedb.catalog rebuild --from-layer scoring
docker compose up --build explorer
```

The `tools` profile does not run derivation or catalog work automatically. It
only makes those one-shot services available when explicitly requested.

On `larry-tower`, deploy from `/srv/docker/gamedb` so the existing
`./data/pgdata` bind mount is reused. The Compose file accepts the tower's old
`POSTGRES_DB`, `POSTGRES_USER`, and `POSTGRES_PASSWORD` names as fallbacks, so
its current `.env` can be retained. To keep the existing Cloudflare tunnel and
remove the obsolete Django/ETL containers after the source tree is replaced:

```sh
docker compose --profile public up --build -d --remove-orphans
```

The explorer retains `web` as a network alias for compatibility with the
existing managed tunnel origin.

## Verification

```sh
python -m unittest discover -s tests -v
```

## Recovered identity sources

Historical GameDB databases and review artifacts can be snapshotted into
history-owned `staging.history_*` tables without affecting `staging.rv_files`:

```sh
python -m gamedb import-history \
  --python-gamedb /path/to/recovered/GameDB \
  --legacy-archive /path/to/20160605-GameDB_Backup.7z \
  --patch-workbook /path/to/patches.xlsx
```

`OLD_GAMEDB` supplies the read-only SQLAlchemy URL for the legacy relational
database. The import preserves source IDs, hashes, Parent/Clone relationships,
source trust ratings, external mappings, reviewed match scores, workbook rows,
and artifact checksums.
The `software` catalog layer interprets unambiguous historical SHA-1 matches as
recovered software identity and extends them through unambiguous Parent/Clone
groups. A unique source-backed identity cascades to the remaining releases in
its effective title; collisions stop the cascade and become review candidates.
Maybe-Intro `[n]` translations may also join an existing software identity when
their playable member filename retains one unambiguous original title and that
title has exactly one source-backed anchor. This is a conservative typed rule
rather than a fuzzy title match. Remaining releases are grouped by exact title.
Importing history alone never changes the consumer catalog. Rebuild with
`python -m gamedb rebuild --from-layer software`.

## LaunchBox metadata

Download and retain a source snapshot, then import it into staging:

```sh
mkdir -p data/launchbox
curl -fL --retry 2 https://gamesdb.launchbox-app.com/Metadata.zip \
  -o data/launchbox/Metadata.zip
python -m gamedb import-launchbox import data/launchbox/Metadata.zip
python -m gamedb import-launchbox report --output data/launchbox/report-001
```

The ZIP SHA-256 identifies the snapshot; importing identical bytes again is a
no-op. Game, alternate-name and platform records retain their source fields and
XML in `staging.launchbox_record`. Image references can be imported separately
with the commands below; emulator rows remain only in the retained ZIP.

The report uses explicit `reference/launchbox_platforms.csv` mappings and exact
normalized names, including source aliases and catalog member titles. It keeps
numbers, accents and edition qualifiers; there is no fuzzy matching. A candidate
is `unique` only when both the catalog software and LaunchBox game have a single
counterpart within that canonical system. Ambiguous candidates get a second pass
using existing release dates and publisher/developer facts. A literal primary
title needs a matching year or company; an alias needs both. Known conflicting
companies/years and tied evidence leave the candidate unresolved. Multiple
catalog entries may receive `resolved_shared` enrichment links to the same game
without merging their identities; other resolutions use `resolved_source`.
These are evidence-backed candidates, not manually verified identity links.

Each new output directory contains `summary.json` (coverage and missing-field
counts), `matches.csv` (all software, statuses, titles, candidate/selected IDs, corroborating facts and resolution rules), and
`matched_games.jsonl` (source fields and aliases for selected candidates). Reports
record the source and mapping checksums. Use `--revision ZIP_SHA256` to select an
older import and `--platform-map PATH` to test another map. Numeric software IDs
are build-local, so regenerate the report after rebuilding the catalog.

Import and report commands leave the catalog unchanged. To publish selected
matches alongside the RDB metadata:

```sh
python -m gamedb rebuild --layers metadata
```

The metadata layer recalculates matches against the current catalog and publishes
both providers atomically. It retains source claims, prefers LaunchBox (score 100) over RDB
(score 50) per metadata field, and gives LaunchBox claims zero matched content hashes. Evidence
includes the LaunchBox game ID, source row, matcher version, mapping checksum,
match method and corroborating facts. LaunchBox claims are never used to
corroborate their own future matches. Unresolved candidates stay excluded, and
software identities are not merged. Missing optional sources are supported.

Genres are multi-valued tags. The metadata rebuild splits LaunchBox semicolon
lists and RDB spaced-slash lists, then applies the explicit aliases in
[`reference/genre_aliases.csv`](reference/genre_aliases.csv). For example,
`Action; Role-Playing` becomes two tags, and `Role-playing (RPG)` shares the
canonical name `Role-Playing`. Distinct subgenres remain separate. Equivalent
claims use the same name across providers while retaining separate provenance;
the original strings remain in evidence `match_details.original_genres` and raw
staging records. Edit the alias file and rerun the metadata layer to revise the
vocabulary; no source reimport is needed.

The importer and reporter are included in the deriver image; mount the ZIP/report
directory when running them in a container. The metadata builder is included in
the catalog-builder and explorer images.

### LaunchBox artwork fallback

After metadata has been published, import the image references from the same ZIP
and fill missing artwork slots:

```sh
python -m gamedb import-launchbox images data/launchbox/Metadata.zip
python -m gamedb import-launchbox media
```

The image import is atomic and idempotent. `staging.launchbox_image` retains all
image references; only Box - Front, Screenshot - Gameplay, Screenshot - Game
Title and Clear Logo are selected. After Libretro selection, the media rebuild
fills empty `boxart`, `snap`, `title` and `logo` slots, preferring images from
the preferred release's region. It follows published LaunchBox metadata links
first. For games without one, a reviewed release signature can identify the
LaunchBox artwork record by platform, database ID and title. The API reports
these image associations as `launchbox_reviewed`. The reviewed links live in
[launchbox_artwork.csv](reference/launchbox_artwork.csv).

Images are fetched on demand from `https://images.launchbox-app.com/`, verified
against the source CRC32 when available, and cached under
`GAMEDB_LAUNCHBOX_IMAGE_CACHE` (default `/data/media/launchbox`). Both Compose
explorers mount a persistent writable `data/media/launchbox` directory. A failed
download leaves no cache entry and can be retried. Only selected image filenames
can be fetched through the server; there is no arbitrary remote-URL proxy.

Launcher snapshots retain the existing media shape: `media.<kind>.path` is used
under `/media/`, including `launchbox/<kind>/<filename>` paths. A `provider` field
identifies the source. Artwork changes contribute to the catalog revision/ETag;
clients should revalidate cached snapshots. The explorer image must be rebuilt
when introducing the LaunchBox route; no launcher-specific image downloader is
needed.

## Libretro database staging

Keep a pinned upstream checkout beside the thumbnail checkout:

```sh
git clone --depth 1 https://github.com/libretro/libretro-database.git \
  data/libretro-database
python -m gamedb import-rdb data/libretro-database
```

The import records the Git revision, compiled RDB checksums and every raw typed
entry in `staging.libretro_rdb_*`. Common identity fields are additionally
normalized for matching, but no metadata is promoted to releases or software
at import time. Running the same revision again is a no-op; use `--replace`
only to repair that exact snapshot.

After import, build the relational software projection with:

```sh
python -m gamedb rebuild --layers metadata
```

Only exact SHA-1s resolving to one current software identity are accepted.
`catalog.software_fact` retains every competing value with support counts and a
rank; `catalog.software_fact_evidence` traces it back to the RDB row and matched
content. Region, serial, date and ratings remain release-level staging claims
rather than being flattened onto software.

The explorer treats recovered and generated groupings as accepted catalog
facts and exposes **Correct…** when an exception is found. Working decisions
are stored durably in `app.software_correction`, keyed by canonical
system and the complete release-content signature, then applied by rebuilding
the software and scoring layers. An assignment follows a signed target release
to its current software; a separation creates a manual software identity.
Mutation is gated by `GAMEDB_ENABLE_CORRECTIONS`; the workstation
`compose.dev.yaml` enables it, while the public deployment remains read-only by
default.

### Consumer catalog snapshots

Appliance clients can cache the preferred-release projection without replaying
the explorer's paginated queries:

```text
GET /api/v1/catalog
GET /api/v1/systems/{systemKey}/software
```

Versioned API requests require `Authorization: Bearer <GAMEDB_API_KEY>`. Keep
the key in the deployment environment rather than source or launcher config.

The catalog manifest provides the current scoring generation and stable system
keys. A system snapshot returns every preferred software row for that system,
including the preferred release content signature, selected artwork, and a
`softwareFacts` array of ranked metadata candidates with source support. Both
routes provide an ETag and honor `If-None-Match` with `304 Not Modified`.
For launcher metadata, read `items[].softwareFacts` on the system snapshot.
LaunchBox contributes `description`, `developer`, `publisher`, `genre` and
`player_count` through the same structure as RDB facts:

```json
{"key": "genre", "preferredValues": ["Platform"],
 "values": [{"value": "Platform", "rank": 1, "sourceScore": 100,
  "selected": true, "sourceProvider": "launchbox", "matchedContentCount": 0}]}
```

This abbreviated example omits provenance fields. `values` are ordered by rank
(best first); LaunchBox claims rank ahead of RDB. Read each field's
`preferredValues` array for display: one selected value for ordinary fields,
or all genre tags from the preferred available provider. RDB supplies a field
when LaunchBox has no nonblank matched claim for it. Each entry in `values`
includes `sourceScore` (LaunchBox 100, RDB 50) and `selected`; these scores are
source preferences, not confidence percentages. Within RDB, content support,
row support and then alphabetical order break ties. All source claims remain
available for provenance, including agreements and disagreements. The explorer
shows preferred values once, with evidence from any agreeing provider. Values are strings,
including player counts, and missing fields are absent (or `softwareFacts` is
empty). Identical values may appear from both providers; `candidateCount` counts
source claims, not distinct texts. Keep provenance if presenting alternatives.
`matches` includes the match method, LaunchBox `databaseId` and corroboration
`basis` when available. `sourceRevision` identifies the source snapshot.

The scoring generation, catalog listing revision and artwork signature contribute
to `catalogRevision`. The server caches up to 128 complete snapshot responses or
128 MiB in memory. A launcher with a current ETag can reuse its own copy even
after the server has evicted the snapshot or restarted. Revalidate with
`If-None-Match` when opening a system.

Numeric database IDs remain present for compatibility but are rebuild-local;
clients should persist the system key and release content signature instead.

Matched archives in retail game details expose `installManifestUrl` when the
published software key, signature and packages resolve against the current
inventory. Use the selected archive's `signature` and the existing bearer
token. The schema version 1 manifest carries each package's `downloadUrl`,
its file hashes and its media sequence for multi-disc releases.

For supported CD and Dreamcast releases, the manifest advertises `chdAvailable`.
Request the same manifest with `format=chd` to prepare a CHD per disc. The server
returns HTTP 202 while preparing the release. Once ready, the manifest lists
verified CHD packages with resumable download URLs. The source manifest is
available when preparation fails or the source layout is unsupported.

The Explorer image includes `chdman`. It reads source ZIPs from the ROM mount
and uses a separate disk-backed cache for scratch files and finished packages.
Compose binds `./data/media/chd` to that cache. Set `GAMEDB_CHD_CACHE` for a host
process. The cache keeps up to 32 GiB of finished packages and evicts the least
recently used builds.

After reviewing working corrections, promote them into the version-controlled
reference CSV and its `ref` materialization:

```sh
python -m gamedb promote-corrections
```

Promoted rows remain in `app` as audit history but no longer participate as
working decisions. Reviewed reference corrections take precedence on rebuild.

Maintained corrections live in `reference/software_overrides.csv`. An `assign`
row selects one release by system, source collection, archive name, and record
index and places it in a system-scoped manual `target_key`; an `exclude` row
prevents automatic identity inheritance for that release. Every selector must
resolve to exactly one current release or the software transaction stops.

Connection settings live in the ignored `.env`; exported shell values take
precedence.

## Arcade import and installation

MAME uses versioned machine definitions alongside RomVault storage inventory.
Import matching full `-listxml` output and an arcade-only classification DAT:

```sh
python -m gamedb import-arcade data/arcade/mame-0.285/XML/mame_724_0.285.xml \
  --arcade-dat 'data/arcade/mame-0.285/DATs/MAME 0.285 (arcade).dat' \
  --rom-dat-path 'DatRoot/Arcade/MAME/ROMs/MAME 0.285 ROMs (split).xml' \
  --chd-dat-path 'DatRoot/Arcade/MAME/CHDs/MAME 0.285 CHDs (merged).xml'
python -m gamedb derive --from-layer reference
python -m gamedb rebuild
```

The importer retains metadata and input SHA-256s in `staging.arcade_*`; replaying
identical inputs is a no-op. One active version per emulator is currently supported;
conflicting snapshots are rejected rather than mixing dependencies. Subsequent interpretation changes need only
`derive --layers arcade` and a catalog rebuild. Inputs under `data/arcade/` are
ignored by Git. Runtime containers need the retained database metadata, not the
original XML files. The deriver and explorer include the arcade module.

Arcade appears under `Various / Arcade`. MAME's explicit parent/clone families
form software identities; BIOS/device definitions remain support inventory.
Console/computer machines are excluded using the classification DAT. FBNeo uses
its arcade-only DAT and the same canonical Arcade system. FinalBurn Alpha is not imported.
Shared chips and split ZIP contents are excluded from automatic game identity
and Libretro metadata matching.

The authenticated `GET /api/v1/releases/{signature}/install-manifest` endpoint
returns schema version 2 for arcade. Its signature identifies the versioned
machine definition (`signatureKind=machine_definition`), not a complete ZIP
content signature. The software snapshot's `preferredReleaseSignature` and the
release listing's `installSignature` provide this value. Ordinary release
manifests remain schema version 1.

A complete arcade manifest includes a `bundleUrl`:
`GET /api/v1/releases/{signature}/install-bundle`. Extract the ZIP64 bundle into
an installation directory and launch `launchPath` with `preferredCore`.
`compatibleEmulators` records core filenames, DAT versions, input SHA-256s, and
`dat_validated` evidence. This validates requirements, not actual emulation.
The bundle contains `gamedb-install.json`, `roms/<machine>.zip`, any required
parent/BIOS/device ZIPs, and only the selected disks at
`roms/<machine>/<disk>.chd`. CHDs stay outside the ROM ZIPs. Fully inherited and
disk-only variants receive an empty launch ZIP while their content remains in
the dependency ZIPs. Bundles stream without recompressing CHDs or making a
multi-GB temporary copy; generated bundle downloads do not support resumption.

For a Sega NAOMI or NAOMI 2 catalogue release, request the install manifest
with `emulator=flycast`. GameDB reads the GD-ROM product code in the GDI or
CUE tracks and selects the exact MAME disk revision using the
[Flycast 2.7 ROM definitions](https://github.com/flyinghead/flycast/blob/5aa091fde632fb332c8d8c34e280d62dc951954c/core/hw/naomi/naomi_roms.cpp).
It checks the matching game ROM and BIOS requirements, then serves the
existing MAME ZIPs and CHD with a package-local Flycast BIOS. The manifest
identifies the original catalogue release and supplies its Flycast bundle URL.

For MAME 0.285, the [Sony ZN](https://github.com/mamedev/mame/blob/mame0285/src/mame/sony/zn.cpp)
and [Taito G-Net](https://github.com/mamedev/mame/blob/mame0285/src/mame/sony/taitogn.cpp)
drivers emulate the ZN microcontroller. GameDB records its undumped 8 KiB
`78081g503.ic655` firmware in `omittedOptional`. The DAT requirement stays in
the machine signature. A missing BIOS, a changed ROM or another undumped
required chip still blocks the bundle. This exception is specific to these
two drivers and the reviewed MAME version.

Completeness is separate from MAME's reported emulation status. Missing ROMs,
undumped required chips, samples, missing host files or changed ZIP member
size/CRC produce an incomplete manifest and block bundle downloads with HTTP
409. This first MAME implementation has no samples inventory importer, so
sample-dependent machines explicitly remain incomplete. Disk requirements use
RomVault's `alt_sha1_hex` content hash; `sha1_hex` remains the physical file hash.
Manifest checks validate file presence, CHD size and ZIP member size/CRC against
the inventory; they do not rehash large CHDs on every request or prove emulator
execution. Keep the target core compatible with the manifest's emulator definitions.

Import FBNeo after its ROM inventory has been exported to `rv_files`:

```sh
python -m gamedb import-arcade '/path/to/FinalBurn Neo v1.0.0.02 (ClrMame Pro XML).dat' \
  --emulator FBNeo \
  --rom-dat-path 'DatRoot/Arcade/FinalBurn Neo/roms/arcade/FinalBurn Neo v1.0.0.02 (ClrMame Pro XML).dat'
python -m gamedb derive --from-layer reference
python -m gamedb rebuild
```

FBNeo DAT CRC/size declarations resolve against version-scoped inventory. Cross-emulator
family links require equality of the complete game-ROM SHA-1/size sets, excluding
BIOS contents, and an unambiguous MAME family. Partial shared content never links
families. A single unchanged bundle is marked compatible with both only if it
satisfies both dependency graphs, hashes and member names with the same launch name.
Arcade ranks complete packages first, then non-preliminary emulation, then user
preference scores. The default FBNeo preference is +200; readiness does not distort
the visible score with huge negative penalties. MAME remains the fallback.

Both MAME and FBNeo thumbnail directories are searched. Neo Geo is retained as
`hardware=SNK Neo Geo`, independently of the canonical Arcade system and selected
core. AES/MVS mode selection is not inferred from shared ROM hashes; the launcher
currently retains the user's core BIOS settings. FBNeo Killer Instinct HDD sets
remain incomplete until their external HDD requirements are imported explicitly.

FBNeo sample DATs can be imported with `--samples-dat` and
`--samples-dat-path` alongside the ROM import. Samples resolve through `rv_files`
using the sample DAT CRC/size and retained inventory SHA-1. Bundles include
`system/fbneo/samples/<set>.zip`; `systemDirectory` tells the launcher to use that
private directory through a per-game RetroArch append config. To update an
existing catalog without rebuilding identities, add `--refresh-samples`, then
run `python -m gamedb.catalog rebuild --layers scoring`. MAME samples still
require a separate importer; FinalBurn Alpha inventory is not treated as FBNeo.
