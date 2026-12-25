# Computer catalogs

The computer shelf keeps a catalog of games even when the archive has no usable copy.
A software record groups editions of a work. Each known market gets a release key
and at most one installed original ZIP. The first pass labels a release **Unspecified** when
the source gives no market. A file's language or the origin of the computer cannot
establish the country of sale.

## Source selection

The registrations in `gamedb/catalog/computer_platforms.py` cover 26 computer
catalogs. The IBM PCjr is a separate choice in the IBM PC menu. ZX80 and ZX81
share a catalog, as do the MSX generations. The existing Amiga, Atari ST, Atari
8-bit, Commodore 64, Sharp X1, X68000 and PC-98 importers retain their own sources.
The IBM PC eXo catalogs read from the installed collections and stay outside
the ZIP builder.

* [LaunchBox](https://gamesdb.launchbox-app.com/) supplies released games,
  titles, aliases, descriptions, credits and images for 20 of the new catalogs.
  This first pass takes dated, named releases with publisher credits from
  1975 through 2001. It excludes identifiable demos, magazine listings and
  community releases. The Released tag by itself cannot verify a retail sale.
  The Mac selection uses the classic Mac OS period. FM Towns uses the shared
  FM Towns Marty game list and only links documented floppy sets.
* [MAME software lists](https://github.com/mamedev/mame/tree/mame0285/hash)
  supply the game sections or reviewed game IDs for the Thomson systems,
  NEC PC-6001 and PC-8001, IBM PCjr and selected family members. The
  [QL games table](https://en.wikipedia.org/wiki/List_of_Sinclair_QL_software#Games)
  and MAME supply the Sinclair QL records. A [cassette record](https://www.mariomuseum.com/archives/13198)
  identifies the PC-8001 release of Mario Bros. Special.
* The pinned lists also supply ordered media hashes for the other systems.
  The combined Apple lists from MAME 0.190 corroborate older MESS packages.
  `reference/computer_roster_artwork.csv` records separately reviewed image
  sources for machines with limited LaunchBox coverage. The media builder
  also checks the installed Libretro thumbnails.

## Refreshing a catalog

Run from the checkout with the catalog dependencies, the normal database
configuration, a local LaunchBox Metadata.zip and the original libraries mounted.
The source command retrieves reference lists and optionally the reviewed art.
Add `--offline` to validate the existing cache. The older PC-98 importer also
requires its existing GSDB and Neo Kobe survey.

```sh
python -m gamedb.catalog.computer_sources --art
platform=bbc
reports=data/logs/computer-retail
python -m gamedb.catalog prepare-computer "$platform" --report "$reports/$platform.json"
python -m gamedb.catalog.computer_library "$platform" --fetch
python -m gamedb.catalog prepare-computer-media "$platform" --roster "$reports/$platform.json" --report "$reports/$platform-media.json"
python -m gamedb.catalog.computer_set_builder --platform "$platform"
python -m gamedb.catalog.computer_publication "$reports" --platform "$platform" --disk-library /mnt/synology
```

The last command checks the publication without changing the live database.
The set builder writes only missing releases under `/mnt/synology/roms/GameDB`
and never replaces existing archives. It scans the TOSEC and No-Intro inventory
and local MESS members. It reads marked sets in full and checks their SHA-1
digests. A TOSEC filename fallback needs the full name or a recorded alias,
a credited publisher or developer, compatible market evidence and a
single complete edition. The matcher gives an exact release year priority.
When the title and credit identify a single release, a reissue can have a
different year. The archive records both years in `dateReview`. The lookup
also recognizes a leading “The” and the platform-specific credit spellings
in `reference/computer_credit_aliases.csv`. An unknown date can qualify when
the credit and work are unambiguous. Mixed sides, unverified partial sets and conflicting
assignments stay out. TI-99/4A chips are assembled into one RPK cartridge.
A multi-image ZIP includes an ordered M3U. Hash checks establish file identity
and completeness, without testing the game in an emulator.

Before publishing, check the per-platform JSON reports, stage the referenced
artwork from the details cache and compare coverage with the current catalog.
The production server reads only the installed sets. It never needs a MESS
mount. Use the same platform selection for the release check and publication.

## NEC package evidence

The [Game Preservation Society catalog](https://www.gamepres.org/catalog/)
documents physical software packages. The December 22, 2026
[GACN snapshot](https://github.com/gamepres/gacn) contains 6,564 game
packages across all systems. Its CC0 metadata includes Japanese titles,
readings, product codes, prices, manufacturers, media and target machines.
Image rights are separate. This import uses only the metadata.

`reference/nec_gamepres.csv` records work associations and review decisions.
Look up a package at `https://gacn.jp/<gacn>`. For PC-6001 and PC-8001,
each new game needs a named publisher and a positive price for at least one
edition. Keep reissues under the same anchor and one Japanese release.
Check the hold column for periodicals, utilities, supplements and packages
without sufficient evidence. When a game already exists, use its work key as
the anchor. This preserves current release IDs and the market of existing
media. PC-88 and PC-98 keep their LaunchBox and GSDB rosters respectively.
Only corroborating package records were added to those two systems.

The [PC-6001 Game Library](https://pc6001.wixsite.com/game), the
[80mkII愛友会 commercial index](https://www5f.biglobe.ne.jp/~apaslothy/product/index.html)
and period advertisements provide further evidence in
`reference/nec_commercial.csv`. Each row links to its source. Use the same
anchor for alternate spellings and editions. Prices and publisher credits
are required to introduce a new work. A local file or a folder name alone
cannot introduce a game.

The review covers the PC-6001 and PC-8001 families including the mkII
and mkIISR. A PC-6601-only disk needs separate compatibility evidence.
For example, the Neo Kobe Golf Island disk targets the PC-6601SR.
The PC-6001mkII cassette remains unfilled.

The set builder looks under `/mnt/synology/isos/Scene/NEC PC-6001` and
`/mnt/synology/isos/Scene/NEC PC-8001`. Each association in
`reference/pc6001_neo_kobe.csv` or `reference/pc8001_neo_kobe.csv`
names one source record, title and market. Check the original archive
SHA-256 and ordered image SHA-1 values when reviewing a new revision.
A folder can contain only a manual or a pointer to a compilation.
For a shared disk, inspect the menu, record the exact volume and supply
the launch instructions. Each game keeps its own release key. The
builder rejects duplicate assignments without distinct menu selections.

## Apple file checks

Apple II and IIGS matching includes the Games and Educational folders in
TOSEC. The matcher checks title aliases, company credits, region, disk sides
and known media counts. A different year lowers the rank of a candidate and
is recorded in `dateReview`. It cannot break a tie between two conflicting works.

`gamedb.catalog.apple_sources` extracts title leads from saved
[Macintosh Repository](https://www.macintoshrepository.org/games/) pages
and the [2016 Asimov file index](https://archive.org/details/asimov_apple_archive_2016_07).
Check the architecture on each game page because Apple II and IIGS
categories overlap. These leads stay separate from installed release sets.

## NEC PC-88 matching

After matching the local software lists, the builder looks for Neo Kobe
archives in `/mnt/synology/isos/Scene/NEC PC-88`. Keep the game folders and
the individual `.7z` files inside them. The original distribution ZIP is
unnecessary.

Each row of `reference/pc88_neo_kobe.csv` ties a LaunchBox record and title
to one archive and lists the images in playback order. The builder checks
the archive SHA-256, the complete list of primary images and each image's
SHA-1. It skips alternate dumps in `alts/`. Only games with one unspecified
market qualify. Existing releases and sets already used elsewhere stay
untouched. Check the per-release issues in `pc88-library.json` if a
reviewed archive changes or disappears.

## NEC PC-98 matching

The automatic match checks the paid GSDB entry, Japanese release and local
survey. For remaining gaps, `reference/pc98_neo_kobe.csv` records reviewed
title and publisher matches, including Japanese readings, subtitles and
disks with individual names. Each row specifies one GSDB record, the original
Japanese title, the exact ZIP under `/mnt/synology/isos/Scene/NEC PC-98`,
the archive SHA-256 and the ordered member names and SHA-1 values.
The builder checks the survey's file sizes and CRCs as well as the hashes.
An archive change requires another review. Leave incomplete series, add-ons
without a base game and CD key disks out of the floppy list.

Each disk retains its image format when a set mixes formats. The PC-98
limit of 22 images accommodates the full Strike Commander set. A release
with several disks includes an M3U in the reviewed order. Check the launch
notes for hardware or configuration requirements.

Local packaging scans are recorded in `reference/computer_roster_artwork.csv`.
PC-98 records use a `pc98:` prefix on the numeric GSDB ID. The artwork cache
reads the named image directly from the matching extras ZIP and checks its
SHA-256. A manual PDF in that folder is counted as a lead separately from
the installed disks and artwork. For a reviewed PDF scan, rebuilding the
cache uses Poppler's `pdfimages` to extract a single embedded JPEG from
page one. Manual scans retain their own label. LaunchBox images use the
PC-98 game record and a verified checksum.

[Tokugawa Corp](http://fullmotionvideo.free.fr/screen/a.html) lists screenshots
by publisher with Japanese and romanized titles. The first link normally points
to the title screen and the second to a scene from the game. The cache accepts
HTTP only for the reviewed PC-98 screenshot paths on that host. It checks each
digest before storing the image. [Refuge](https://refuge.tokyo/pc9801/pc9801.html)
also identifies the publisher and year. Its game pages distinguish title screens
and gameplay from other illustrations. Keep a full wraparound scan as
`box-scan` and a front cover as `box`. Both count toward box coverage.

### PC-98 translations

The English packages contain disk images with the translations already applied.
The [translation reference](../reference/pc98_translations.csv) records the source
ZIP, SHA-256, title, credits, version and GSDB records. Each record must identify
one Japanese release. Several episodes can share one archive. A changed filename,
checksum or edition requires a new review. The catalog retains its price, date
and publisher requirements for the individually reviewed games listed in
`pc98.REVIEWED_GAMES`.

The source directory is `isos/Scene/nec-pc-9801-translations` under the mount.
Install and verify the reviewed packages before publishing the disk library.

```sh
python -m gamedb.catalog.pc98_translations /mnt/synology --install
python -m gamedb.catalog.computer_publication data/logs/computer-retail \
  --platform pc98 --disk-library /mnt/synology
```

Omitting `--install` verifies the installed ZIPs. Add `--publish` to the second
command to update Explorer. The library stores one copy of each ZIP under
`roms/GameDB/pc98/translations`. Japanese disk coverage and the preferred set
stay independent of the English downloads. A game can have a translation while
its original disks are missing.

Use **Has translation** or open `/catalog/pc98?translated=1`. The media menu
filters the main collection, AI translations and incomplete builds. Alternate
versions appear alongside the main one. Downloads use the authenticated
`/api/v1/pc98/releases/{release}/translations/{key}/download` endpoint.
It preserves the readme, original filenames and any companion files. Only a
numbered or lettered set of swap floppies gets an M3U. A boot floppy with a hard
disk, a CD image and a collection of separate episodes keep their own layout.
Archive checks establish integrity. They cannot establish translation quality
or emulator compatibility.

## Commodore 64 matching

The C64 matcher checks the title or a documented alias against individual
publisher and developer credits. A name specific to a regional edition stays
with that edition. Language tags refer to the software, so a German manual
alone cannot qualify an English game for a German-language match.

An exact year wins among otherwise compatible releases. A different year
can identify the same game on a reissue. The ZIP source records both dates
in `dateReview` when they differ. If several English releases of one work
fit an unmarked copy, the matcher prefers Europe and then the United Kingdom.
It records this choice in `marketBasis`. An explicit country takes precedence.
The builder leaves existing ZIPs in place and skips duplicate sets across markets.

For a numbered, double-sided D64 or G64 set, each disk needs both sides in
the same folder and edition. The M3U follows disk and side order. The
reviewed loader order in `c64.SIDE_ORDER` applies only when every image
digest matches in the expected source order.
