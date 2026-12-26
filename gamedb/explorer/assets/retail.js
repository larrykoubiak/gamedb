"use strict";

const params = new URLSearchParams(location.search);
const platform = location.pathname.split("/").at(-1);
const arcade = platform === "arcade";
const exoCatalog = ["ibmpc", "exodos", "exowin9x", "exoscummvm"].includes(platform);
const computerRoster = {
  bbc: {label: "BBC Micro", logo: "bbc-micro", archive: "09fc406daa5a9ae07010aa796237edb3"},
  electron: {label: "Acorn Electron", logo: "acorn-electron", archive: "168ba33d2e0a09cf903cab37dcec035e"},
  archimedes: {label: "Acorn Archimedes", logo: "acorn-archimedes", archive: "35fd8af29925bfc3da3da81d619053e3"},
  apple2: {label: "Apple II", logo: "apple-ii", archive: "86e2dee9879b9908d455b4e8f49cb3d4"},
  mac: {label: "Macintosh", logo: "macintosh", archive: "b34bf69cc56936a6aa2de5ab69403fcc"},
  apple2gs: {label: "Apple IIGS", logo: "apple-iigs", archive: "56f64012171fcc7e8e190b59808326a6"},
  pet: {label: "Commodore PET", logo: "commodore-pet", archive: "04c6bf93cea1764c94522ae6750e2a7c"},
  vic20: {label: "Commodore VIC-20", logo: "vic-20", archive: "9625b5a0430046ec23c698be1ff53366"},
  plus4: {label: "Commodore C16 / Plus/4", logo: "commodore-264", archive: "515b70faf542c94df13ca64bfa6e64c4"},
  fm7: {label: "Fujitsu FM-7", logo: "fujitsu-fm-7", archive: "927a60fc7a018b25fd244a3d7e81692c"},
  fmtowns: {label: "Fujitsu FM Towns", logo: "fm-towns", archive: "5250687a252fcc828f83caec1a3ac5f4"},
  pc8001: {label: "NEC PC-8001", logo: "nec-pc-8001", archive: "64bd90339c673022a7c2346a4a6cdbd5"},
  pc6001: {label: "NEC PC-6001", logo: "nec-pc-6001", archive: "ce36e2a0f420fef0bbe7de5dcef1fa17"},
  pc88: {label: "NEC PC-88", logo: "nec-pc-88", archive: "3094bdb680108713e2f6c84faa071c66"},
  zx81: {label: "Sinclair ZX80 / ZX81", logo: "sinclair-zx80", archive: "275103e6778e9835abb80028288521ab"},
  spectrum: {label: "ZX Spectrum", logo: "zx-spectrum", archive: "ca4f0438223c7a5c56f5e8261edbe93f"},
  ql: {label: "Sinclair QL", logo: "sinclair-ql", archive: "026090a59e6baabef47d3075228c6429"},
  trs80: {label: "TRS-80 Model I", logo: "trs-80-model-i", archive: "035363715786083a3d2aeee841df4f4e"},
  coco: {label: "TRS-80 Color Computer", logo: "trs-80-color-computer", archive: "23d6f00fd939af7b1aab67dea0d6ce1e"},
  cpc: {label: "Amstrad CPC", logo: "amstrad-cpc", archive: "4a4529b40a247f01ad69cb686189f87a"},
  msx: {label: "MSX", logo: "msx", archive: "7c094c04b72077b307ad97e50caf3782"},
  oric: {label: "Oric-1 / Atmos", logo: "oric", archive: "18e3730a0aab7c7258c5e31ef3a18d81"},
  to7: {label: "Thomson TO7", logo: "thomson-to7", archive: "e7d598ff2bbc42e40048cf3ce6eed515"},
  mo5: {label: "Thomson MO5", logo: "thomson-mo5", archive: "8df70b3c7354a5cc61115253b0fc2455"},
  pcjr: {label: "IBM PCjr", logo: "ibm-pc", archive: "5d2fc5911d4aee3b54a349f1841b8916"},
  ti99: {label: "TI-99/4A", logo: "ti-99-4a", archive: "fef42516eef44a4d4c5e32619b1b3da2"},
}[platform];
const computerLogo = computerRoster?.logo || (exoCatalog ? "ibm-pc" : {
  x1: "sharp-x1", x68000: "sharp-x68000",
  amiga: "amiga", atarist: "atari-st", atari8: "atari-8-bit", c64: "commodore-64", pc98: "nec-pc-98",
}[platform]);
const computerFormats = platform === "c64" || platform === "atari8";
const editionCatalog = Boolean(computerLogo) || arcade;
const includesTapes = Boolean(computerRoster) || computerFormats || platform === "x1";
const cartridgeIcons = {
  astrocade: "monochrome-bally-astrocade-725396c9.png", arcadia: "monochrome-emerson-arcadia-2001-66429201.png",
  vc4000: "monochrome-interton-vc-4000-02a0d329.png", studio2: "monochrome-rca-studio-ii-d6131116.png",
  creativision: "monochrome-vtech-creativision-c7a96d5e.png", vectrex: "pixel-gce-vectrex-0fbb0983.png",
  advision: "monochrome-entex-adventure-vision-84743a1e.png", pv1000: "monochrome-casio-pv-1000-093af8d0.png",
  scv: "monochrome-epoch-super-cassette-vision-d8a161c3.png", myvision: "monochrome-nichibutsu-my-vision-755d7d47.png",
  superacan: "monochrome-funtech-super-acan-cbb59803.png", loopy: "monochrome-casio-loopy-4f8b3b59.png",
  virtualboy: "pixel-nintendo-virtual-boy-bf364885.png", pico: "monochrome-sega-pico-605066e8.png",
  copera: "monochrome-yamaha-copera-e1e43d6a.png", picno: "monochrome-konami-picno-7cb04bb6.png",
  vsmile: "monochrome-vtech-v-smile-a5e50e65.png",
  gx4000: "monochrome-amstrad-gx4000-675eae7c.png",
};
const handheldLabels = {
  analoguepocket: "Analogue Pocket",
  pece: "Aquaplus P-ECE",
  lynx: "Atari Lynx",
  designmaster: "Bandai Design Master",
  wonderswan: "Bandai WonderSwan",
  wonderswancolor: "Bandai WonderSwan Color",
  pocketchallengev2: "Benesse Pocket Challenge V2",
  pocketchallengew: "Benesse Pocket Challenge W",
  gamate: "Bit Corporation Gamate",
  cybiko: "Cybiko",
  cybikoxtreme: "Cybiko Xtreme",
  gamepock: "Epoch Game Pocket Computer",
  gp2x: "GamePark GP2X",
  gp32: "GamePark GP32",
  gamemaster: "Hartung Game Master",
  leapster: "LeapFrog Leapster",
  gamewatch: "Nintendo Game & Watch",
  gb: "Nintendo Game Boy",
  gbc: "Nintendo Game Boy Color",
  gba: "Nintendo Game Boy Advance",
  nds: "Nintendo DS",
  dsi: "Nintendo DSi",
  "3ds": "Nintendo 3DS",
  pokemini: "Pokémon Mini",
  ngage: "Nokia N-Gage",
  pandora: "OpenPandora Pandora",
  playdate: "Panic Playdate",
  gamegear: "Sega Game Gear",
  vmu: "Sega Visual Memory Unit",
  ngp: "SNK Neo Geo Pocket",
  ngpc: "SNK Neo Geo Pocket Color",
  psp: "PlayStation Portable",
  psvita: "PlayStation Vita",
  pocketstation: "Sony PocketStation",
  gamecom: "Tiger Game.com",
  gameking: "TimeTop GameKing",
  gameking3: "TimeTop GameKing 3",
  supervision: "Watara Supervision",
  megaduck: "Mega Duck / Cougar Boy",
};
const handheld = Object.hasOwn(handheldLabels, platform);
const catalogLabel = computerRoster?.label || {
  ...handheldLabels,
  arcade: "Arcade",
  x1: "Sharp X1", x68000: "Sharp X68000",
  amiga: "Amiga", atarist: "Atari ST", atari8: "Atari 8-bit", c64: "Commodore 64", pc98: "NEC PC-98", ibmpc: "IBM PC · eXo",
  exodos: "eXo MS-DOS", exowin9x: "eXo Windows 9x", exoscummvm: "eXo ScummVM",
  psp: "PlayStation Portable (US)",
  snes: "SNES", megadrive: "Mega Drive", nes: "NES / Famicom", playstation: "PlayStation", neogeo: "Neo Geo",
  mastersystem: "Master System", pcengine: "PC Engine / TurboGrafx-16", n64: "Nintendo 64", saturn: "Sega Saturn",
  jaguar: "Atari Jaguar", pcfx: "PC-FX", cd32: "Amiga CD32", cdtv: "Commodore CDTV", "3do": "3DO",
  playdia: "Bandai Playdia", pippin: "Apple Bandai Pippin", cdi: "Philips CD-i",
  dreamcast: "Sega Dreamcast", playstation2: "PlayStation 2 (US)", gamecube: "GameCube (US)",
  channelf: "Fairchild Channel F", atari2600: "Atari 2600", atari5200: "Atari 5200", atari7800: "Atari 7800", xegs: "Atari XEGS",
  odyssey2: "Magnavox Odyssey² / Philips Videopac", intellivision: "Intellivision", colecovision: "ColecoVision",
  astrocade: "Bally Astrocade", arcadia: "Emerson Arcadia 2001", vc4000: "Interton VC 4000",
  studio2: "RCA Studio II / Toshiba Visicom", creativision: "VTech CreatiVision", vectrex: "GCE Vectrex",
  advision: "Entex Adventure Vision", pv1000: "Casio PV-1000", scv: "Epoch Super Cassette Vision",
  myvision: "Nichibutsu My Vision", superacan: "Funtech Super A’Can", loopy: "Casio Loopy",
  virtualboy: "Nintendo Virtual Boy", pico: "Sega Pico", copera: "Yamaha Copera", picno: "Konami Picno",
  vsmile: "VTech V.Smile", nuon: "VM Labs NUON", gx4000: "Amstrad GX4000", marty: "Fujitsu FM Towns Marty",
}[platform];
const catalogApi = `/api/${platform}-retail`;
const romExtension = {
  snes: ".sfc", megadrive: ".md", nes: ".nes", mastersystem: ".sms", pcengine: ".pce", n64: ".z64", colecovision: ".col", virtualboy: ".vb",
  gb: ".gb", gbc: ".gbc", gba: ".gba", nds: ".nds", lynx: ".lnx", pokemini: ".min",
  gamegear: ".gg", ngpc: ".ngc", wonderswan: ".ws", wonderswancolor: ".wsc",
}[platform];
const playStation = platform === "playstation";
const saturn = platform === "saturn";
const jaguar = platform === "jaguar";
const classicCartridge = Boolean(cartridgeIcons[platform])
  || ["channelf", "atari2600", "atari5200", "atari7800", "xegs", "odyssey2", "intellivision", "colecovision"].includes(platform);
const earlyDisc = ["pcfx", "cd32", "cdtv", "3do", "playdia", "pippin", "cdi", "nuon", "marty"].includes(platform);
const sixthGeneration = ["dreamcast", "playstation2", "gamecube"].includes(platform);
const optical = playStation || saturn || earlyDisc || sixthGeneration;
const neoGeo = platform === "neogeo";
const masterSystem = platform === "mastersystem";
const pcEngine = platform === "pcengine";
const nintendo64 = platform === "n64";
const useCoverFallback = playStation || neoGeo || masterSystem || pcEngine || jaguar || earlyDisc || classicCartridge || sixthGeneration || handheld;
const marketNames = {
  JP: "Japan", NA: playStation || ["gamecube", "playstation2", "pippin"].includes(platform) ? "United States" : "North America",
  PAL: "PAL region", BR: "Brazil", LA: "Latin America", WORLD: "Worldwide", UNK: "Market unconfirmed",
  CA: "Canada", KR: "South Korea", AS: saturn || platform === "superacan" ? "Taiwan" : "Asia",
  MVS: "MVS arcade", AES: "AES home",
};
const channelNames = {
  "nintendo-power": "Nintendo Power", "sufami-turbo": "SuFami Turbo",
  download: "Download", dsiware: "DSiWare", eshop: "Nintendo eShop", "host-game": "Included with a host game",
};
const hardwareNames = {
  snes: "SNES / Super Famicom", n64: "Nintendo 64",
  satellaview: "Satellaview", "sufami-turbo": "SuFami Turbo", n64dd: "Nintendo 64DD",
  nes: "NES / Famicom", megadrive: "Mega Drive / Genesis", pcengine: "PC Engine / TurboGrafx-16",
  mastersystem: "Master System / Mark III", sg1000: "SG-1000",
  fds: "Famicom Disk System", "32x": "32X", supergrafx: "SuperGrafx",
  segacd: "Sega CD / Mega-CD", "32x-cd": "Sega CD + 32X", pcecd: "PC Engine CD", neogeocd: "Neo Geo CD",
  mvs: "MVS arcade", aes: "AES home",
  odyssey2: "Odyssey² / Videopac", "videopac-plus": "Videopac+ / Jopac",
  studio2: "RCA Studio II", visicom: "Toshiba Visicom",
};
const hardwareLabels = {fds: "FDS", segacd: "Sega CD", neogeocd: "CD", mvs: "MVS", aes: "AES", n64dd: "64DD", visicom: "Visicom"};
const cdAddons = new Set(["segacd", "32x-cd", "pcecd", "neogeocd"]);
const addonDownloads = {
  fds: "Download disk", "32x": "Download cartridge", supergrafx: "Download HuCard", sg1000: "Download cartridge",
  satellaview: "Download broadcast", "sufami-turbo": "Download cartridge", n64dd: "Download disk",
};
const matchNames = {ambiguous: "Needs review", unmatched: handheld ? "No verified local archive"
  : optical ? "No verified discs" : "No base ROM match"};
const artworkNames = {
  boxart: "Box art", cartridge: "Cartridge", flyer: "Arcade flyer", marquee: "Mini marquee",
  title: "Title screen", snap: "Gameplay", logo: "Clear logo",
};
const inputDevices = {
  mouse: {name: "SNES Mouse", icon: "mouse"},
  "super-scope": {name: "Super Scope", icon: "lightgun"},
  justifier: {name: "Konami Justifier", icon: "lightgun"},
  multitap: {name: "Multitap", icon: "multitap"},
  "j-cart": {name: "J-Cart controller ports", icon: "multitap"},
};
const inlineItems = 2;
const maxGamesPerPage = 10;
const number = new Intl.NumberFormat();
const translationDate = new Intl.DateTimeFormat("en-GB", {
  day: "numeric", month: "short", year: "numeric", timeZone: "UTC",
});
const view = document.querySelector("#snes-browse");
const browseControls = document.querySelector(".snes-browse-controls");
const search = document.querySelector("#snes-search");
const hardwareSelect = document.querySelector("#snes-hardware");
const makerSelect = document.querySelector("#arcade-maker");
const generationSelect = document.querySelector("#arcade-generation");
const visibleArcadeBoards = new Set();
const regionSelect = document.querySelector("#retail-region");
const originSelect = document.querySelector("#computer-origin");
const mediaSelect = document.querySelector("#computer-media");
const genreSelect = document.querySelector("#snes-genre");
const translationFilter = document.querySelector("#snes-translated");
const resultCount = document.querySelector("#snes-results");
const list = document.querySelector("#snes-games");
const pagers = document.querySelectorAll(".snes-pagination");
const pageLinks = document.querySelector(".snes-page-numbers");
const status = document.querySelector("#snes-status");
const romDialog = document.querySelector("#snes-rom-dialog");
const romForm = document.querySelector("#snes-rom-form");
const romKey = document.querySelector("#snes-rom-key");
const romStatus = document.querySelector("#snes-rom-status");
const romSubmit = document.querySelector("#snes-rom-submit");
let games;
let pageSize;
let pageAnchor;
let page = Math.max(1, Number.parseInt(params.get("page"), 10) || 1);
let romDownload;
let romRequest;
let rememberedRomKey = "";

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function matchesGenre(game, genre) {
  if (["atari8", "atarist"].includes(platform) && (genre === "All education" || genre === "Exclude education")) {
    return game.genres.some(g => g === "Education" || g.startsWith("Education - ")) === (genre === "All education");
  }
  return !genre || game.genres.includes(genre) || game.sourceGenres?.includes(genre);
}

function searchKey(value) {
  // Keep Japanese voicing marks and fold half-width kana.
  if (["pc98", "x1", "x68000", "pc6001", "pc8001", "pc88", "msx", "fm7", "fmtowns"].includes(platform)) return value.normalize("NFKC").toLowerCase().trim();
  const key = value.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().trim();
  return playStation ? key.replace(/\b(s[cl](?:[uep]s|pm))[-_\s]*(\d{3})\.?(\d{2})\b/g, "$1-$2$3") : key;
}

function newTabLink(name, url) {
  const link = element("a", name);
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  return link;
}

function artworkImage(source, alt) {
  const image = element("img");
  image.alt = alt;
  image.loading = "lazy";
  image.decoding = "async";
  image.src = source;
  return image;
}

function loadArtworkImage(assets, alt, onFailure) {
  const sources = [...new Set(assets.flatMap(asset => [asset?.preview, asset?.url, asset?.fallbackUrl]).filter(Boolean))];
  const image = artworkImage(sources.shift(), alt);
  image.addEventListener("error", () => {
    if (sources.length) image.src = sources.shift();
    else onFailure(image);
  });
  return image;
}

function marketFlag(market) {
  if (!["JP", "NA", "PAL", "BR"].includes(market)) {
    const code = element("span", market, "snes-market-code");
    code.setAttribute("aria-hidden", "true");
    return code;
  }
  const icon = element("img");
  icon.alt = "";
  icon.src = `/snes-flags/${market.toLowerCase()}.png`;
  return icon;
}

function releaseHardware(release) {
  return release.hardware || (neoGeo ? release.market.toLowerCase() : platform);
}

function supportsHardware(release, hardware) {
  return !hardware || releaseHardware(release) === hardware
    || release.compatibleHardware?.includes(hardware) || release.requiredHardware?.includes(hardware);
}

function discRelease(release) {
  return optical || cdAddons.has(release.hardware) || (handheld && release.channel === "optical-disc");
}

function browseParameters({query, hardware, maker, generation, region, genre, translated, media, origin}, pageNumber) {
  const result = new URLSearchParams();
  if (query?.trim()) result.set("q", query.trim());
  if (maker) result.set("maker", maker);
  if (generation) result.set("generation", generation);
  if (hardware) result.set("hardware", hardware);
  if (region) result.set("region", region);
  if (genre) result.set("genre", genre);
  if (media) result.set("media", media);
  if (origin) result.set("origin", origin);
  if (translated) result.set("translated", "1");
  if (pageNumber > 1) result.set("page", String(pageNumber));
  return result;
}

function arcadeFilters({makers, generations, boards, wordmarks, otherMachines = []}) {
  const groups = new Map(boards.map(board => [board.id, board]));
  // Keep old board bookmarks usable when a family moves to a different generation.
  const legacy = {early: "8bit", "32bit": "advanced"};
  const requested = params.get("hardware")?.replace(/-(early|32bit)$/, (_, era) => "-" + legacy[era]);
  for (const [select, name, labels] of [[makerSelect, "maker", makers], [generationSelect, "generation", generations]]) {
    const available = new Set(boards.map(board => board[name]));
    for (const key of available) select.add(new Option(labels[key], key));
    let value = params.get(name);
    if (name === "generation" && value) value = groups.get(requested)?.generation || legacy[value] || value;
    select.value = available.has(value) ? value : "";
    select.hidden = false;
  }
  function showBoards(selected) {
    hardwareSelect.replaceChildren(new Option("All boards", ""));
    visibleArcadeBoards.clear();
    const maker = makerSelect.value;
    for (const option of generationSelect.options) {
      option.disabled = Boolean(maker && option.value)
        && !boards.some(board => board.maker === maker && board.generation === option.value);
      if (option.disabled && option.selected) generationSelect.value = "";
    }
    const era = generationSelect.value;
    let parent = hardwareSelect;
    for (const board of boards) {
      if (maker && maker !== board.maker) continue;
      if (era && era !== board.generation) continue;
      // A column includes the visible rows. Other machines have separate links.
      if (!maker && era && era !== "unknown" && otherMachines.includes(board.maker)) continue;
      visibleArcadeBoards.add(board.id);
      if (!maker && parent.label !== makers[board.maker]) {
        parent = element("optgroup");
        parent.label = makers[board.maker];
        hardwareSelect.append(parent);
      }
      const generic = board.id === board.maker + "-" + board.generation;
      const label = generic && era && maker ? "Other boards" : board.label;
      parent.append(new Option(label, board.id));
    }
    hardwareSelect.value = selected || "";
    if (hardwareSelect.selectedIndex < 0) hardwareSelect.value = "";
    hardwareSelect.hidden = !hardwareSelect.value && hardwareSelect.options.length <= 2;
  }
  function showWordmark() {
    const onlyBoard = visibleArcadeBoards.size === 1 ? visibleArcadeBoards.values().next().value : "";
    const board = groups.get(hardwareSelect.value || onlyBoard);
    const maker = board?.maker || makerSelect.value;
    const label = [makers[maker], board?.label || generations[generationSelect.value]].filter(Boolean).join(" · ");
    const key = board?.id || maker + ":" + generationSelect.value;
    const mark = wordmarks[key] || wordmarks[maker] || {logos: ["arcade"]};
    const heading = document.querySelector("#snes-title");
    heading.setAttribute("aria-label", label || "Arcade");
    const plate = element("span", "", "snes-platform-logo arcade-art");
    plate.dataset.board = mark.board || board?.id || maker;
    for (const logo of mark.logos) {
      const img = element("img");
      img.alt = "";
      img.src = `/system-icons/arcade-logo-${logo}.png`;
      plate.append(img);
    }
    if (mark.caption) {
      plate.append(element("strong", mark.caption));
    }
    heading.replaceChildren(plate);
    document.title = [label, "Arcade catalog", "GameDB"].filter(Boolean).join(" | ");
  }
  showBoards(requested);
  showWordmark();
  hardwareSelect.addEventListener("change", showWordmark);
  for (const select of [makerSelect, generationSelect]) {
    select.addEventListener("change", () => {
      showBoards("");
      showWordmark();
      pageAnchor = 0;
      renderBrowse();
    });
  }
  for (const game of games) {
    const board = groups.get(game.board);
    game.searchText += " " + searchKey([game.family, ...(game.setNames || []), game.manufacturer,
      makers[board.maker], board.label].join(" "));
  }
  search.placeholder = "Search title or set";
  search.setAttribute("aria-label", "Search by title, set, manufacturer or board");
  hardwareSelect.setAttribute("aria-label", "Arcade board");
}

function sizeBrowsePage() {
  const columns = Number(getComputedStyle(list).getPropertyValue("--catalog-columns"));
  const size = Math.floor(maxGamesPerPage / columns) * columns;
  if (size === pageSize) return;
  pageSize = size;
  renderBrowse();
}

function visiblePageNumbers(total) {
  if (total <= 7) return Array.from({length: total}, (_, index) => index + 1);
  if (page < 5) return [1, 2, 3, 4, 5, null, total];
  if (page > total - 4) return [1, null, total - 4, total - 3, total - 2, total - 1, total];
  return [1, null, page - 1, page, page + 1, null, total];
}

function renderPageLinks(total, filters) {
  pageLinks.replaceChildren(...visiblePageNumbers(total).map(target => {
    if (target === null) {
      const gap = element("span", "…", "snes-page-gap");
      gap.setAttribute("aria-hidden", "true");
      return gap;
    }
    const label = number.format(target);
    const link = element("a", label);
    const query = browseParameters(filters, target);
    link.href = query.size ? `?${query}` : location.pathname;
    link.dataset.page = target;
    link.setAttribute("aria-label", `Page ${label}`);
    if (target === page) link.setAttribute("aria-current", "page");
    return link;
  }));
}

function hasAesCover(release) {
  return release.market === "AES" && (release.boxart || release.artwork?.boxart);
}

function preferredCover(releases, title) {
  if (neoGeo) return releases.find(hasAesCover) || releases.find(release => release.market === "MVS" && release.cover)
    || releases.find(release => release.boxart || release.cover);
  return releases.find(release => release.boxart && release.titles.includes(title))
    || releases.find(release => release.boxart)
    || releases.find(release => release.hardware === "satellaview" && release.status === "matched" && release.cover)
    || releases.find(release => (useCoverFallback || release.hardware) && release.cover);
}

function renderBrowse() {
  const filters = {
    query: search.value, hardware: hardwareSelect.value, genre: genreSelect.value, translated: translationFilter.checked,
    region: regionSelect.value, media: mediaSelect.value, origin: originSelect.value,
    maker: makerSelect.value, generation: generationSelect.value,
  };
  genreSelect.title = filters.genre;
  const term = searchKey(filters.query);
  const matches = [];
  for (const game of games) {
    if (!game.searchText.includes(term) || !matchesGenre(game, filters.genre)) continue;
    if (arcade) {
      if (!visibleArcadeBoards.has(game.board)) continue;
      if (filters.hardware && game.board !== filters.hardware) continue;
      matches.push({game, releases: game.releases});
      continue;
    }
    if (computerLogo) {
      if (filters.origin === "arcade" && !game.arcadePort) continue;
      if (exoCatalog && filters.hardware.startsWith("exo-")) {
        if (!game.collections.includes(filters.hardware.slice(4))) continue;
      } else if (filters.hardware && !game.hardware.includes(filters.hardware)) continue;
      const regional = game.releases.filter(r => (!filters.region || r.market === filters.region) &&
        (!computerFormats || !filters.hardware || r.hardware.includes(filters.hardware)));
      const extras = (game.addonReleases || []).filter(r => !filters.region || r.market === filters.region);
      if (filters.region && !extras.length && !regional.length) continue;
      if (filters.translated && !regional.some(r => r.hasTranslations)) continue;
      const hasKind = kind => regional.some(r => r.translationKinds?.includes(kind));
      const hasDisk = fmt => regional.some(r => r.diskFormats?.some(format =>
        (!fmt || fmt === format) && (!filters.hardware || platform !== "amiga" ||
          r.diskChipsets?.[format]?.includes(filters.hardware))));
      const available = {music: game.musicFormats.length, multi: game.multipleSubtunes,
        addons: extras.length,
        english: hasKind("Translation"), ai: hasKind("AI translation"), incomplete: hasKind("Incomplete"),
        disks: hasDisk(),
        menu: regional.some(r => r.diskMenu),
        partial: regional.some(r => r.diskStatus === "partial"),
        nodisks: !hasDisk(),
        artwork: game.cover, missing: !game.cover,
        scans: game.cover && game.cover.kind !== "screen"};
      if (!filters.media || (available[filters.media] ??
          (game.musicFormats.includes(filters.media) || hasDisk(filters.media.toUpperCase())))) {
        matches.push({game, releases: game.releases});
      }
      continue;
    }
    if (filters.region === "JP-unlinked" && game.releases.some(r => ["NA", "CA", "PAL"].includes(r.market))) continue;
    if (filters.region === "PAL-unlinked" && game.releases.some(r => r.market !== "PAL")) continue;
    const market = filters.region.split("-")[0];
    const releases = game.releases.filter(release => supportsHardware(release, filters.hardware)
      && (!market || release.market === market)
      && (filters.region !== "JP-en" || release.englishTagged)
      && (!filters.translated || release.hasTranslations));
    if (releases.length) matches.push({game, releases});
  }
  const pageCount = Math.max(1, Math.ceil(matches.length / pageSize));
  pageAnchor ??= (Math.min(page, pageCount) - 1) * pageSize;
  page = Math.min(Math.floor(pageAnchor / pageSize) + 1, pageCount);
  const start = (page - 1) * pageSize;
  const visible = matches.slice(start, start + pageSize);
  const query = browseParameters(filters, page);
  history.replaceState(null, "", location.pathname + (query.size ? `?${query}` : ""));
  const fragment = document.createDocumentFragment();
  for (const {game, releases} of visible) {
    const item = element("li");
    const link = element("a", "", "snes-game");
    const detailQuery = new URLSearchParams(query);
    detailQuery.set("game", game.key);
    const searchedRelease = playStation && term && releases.find(release =>
      [...release.titles, ...(release.productCodes || [])].some(name => searchKey(name) === term));
    const coverRelease = searchedRelease || preferredCover(releases, game.title);
    const detailRelease = !editionCatalog && (coverRelease || ((filters.translated || filters.hardware || filters.region) ? releases[0] : null));
    if (detailRelease) {
      detailQuery.set("market", detailRelease.market);
      if (filters.hardware || filters.translated || game.releases.some(
        release => release !== detailRelease && release.market === detailRelease.market
      )) detailQuery.set("release", detailRelease.key);
    }
    const cover = game.cover || coverRelease?.boxart || coverRelease?.cover
      || (filters.translated && !filters.hardware && preferredCover(game.releases, game.title)?.boxart);
    const stage = element("span", "", "snes-game-cover");
    const placeholderIcon = arcade ? "pixel-mame-fc601a6e.png" : computerLogo ? `computer-logo-${computerLogo}.png`
      : platform === "cdtv" ? "retail-logo-cdtv.png" : cartridgeIcons[platform];
    if (placeholderIcon) {
      stage.style.setProperty("--cover-placeholder", `url("/system-icons/${placeholderIcon}")`);
    }
    if (platform === "nuon") stage.dataset.hardware = "nuon";
    if (detailRelease?.hardware === "satellaview") stage.dataset.hardware = "satellaview";
    if (cover) {
      const alternatives = arcade ? [game.coverAlternative] : handheld || platform === "virtualboy"
        ? [coverRelease?.coverAlternative, ...releases.flatMap(release =>
          [release.boxart, release.cover, release.coverAlternative])]
        : [];
      stage.append(loadArtworkImage([cover, ...alternatives], "", image => image.remove()));
    }
    link.href = `?${detailQuery}`;
    const label = element("span", "", "snes-game-label");
    const title = filters.region && !computerLogo ? (detailRelease || releases[0]).titles[0] : game.title;
    label.append(element("strong", title));
    const alias = term && !searchKey(title).includes(term)
      && game.aliases.find(alias => searchKey(alias.title).includes(term));
    const english = computerLogo && releases.flatMap(r => r.translationTitles || [])
      .find(name => searchKey(name) !== searchKey(title) && (filters.translated || searchKey(name).includes(term) && term));
    const addon = term && game.addonReleases?.find(r => searchKey(r.titles.join(" ")).includes(term));
    if (title !== game.title) label.append(element("span", game.title, "snes-aliases"));
    else if (alias) label.append(element("span", alias.title, "snes-aliases"));
    else if (english) label.append(element("span", english, "snes-aliases"));
    else if (addon) label.append(element("span", addon.titles[0], "snes-aliases"));
    if (arcade) {
      const info = element("span", "", "snes-markets snes-aliases");
      info.append([game.year, game.manufacturer].filter(Boolean).join(" · "));
      const unit = game.releaseCount === game.setNames?.length ? "sets" : "releases";
      const source = game.releaseCount > 1 ? `${game.releaseCount} ${unit}` : game.family;
      info.append(element("span", [game.hardware[0], source].filter(Boolean).join(" · "), "snes-aliases"));
      label.append(info);
    } else if (computerLogo) {
      const info = element("span", "", "snes-markets snes-aliases");
      info.append([game.year, game.publisher || game.genres[0]].filter(Boolean).join(" · "));
      if (exoCatalog) {
        info.append(element("span", game.hardware.join(" / ") +
          (game.editionCount > 1 ? " · " + game.editionCount + " editions" : ""), "snes-aliases"));
      }
      if (game.arcadePort) info.append(element("span", "Arcade conversion", "snes-aliases"));
      const kinds = releases.flatMap(r => r.translationKinds || []);
      if (kinds.length) {
        const label = kinds.includes("Translation") ? "English translation"
          : kinds.includes("Incomplete") && kinds.includes("AI translation") ? "English · AI and incomplete versions"
          : kinds.includes("Incomplete") ? "English · Incomplete" : "English · AI translation";
        info.append(element("span", label, "snes-aliases"));
      }
      if (game.musicFormats.length) {
        const format = game.musicFormats.includes(filters.media) ? filters.media.toUpperCase()
          : game.musicFormats.map(fmt => fmt.toUpperCase()).join(" / ");
        stage.append(element("span", `♪ ${format}`, "computer-music-badge"));
      }
      label.append(info);
    } else {
      const markets = [...new Set(releases.map(release => release.market))];
      const addons = [...new Set(releases.flatMap(release =>
        [release.hardware, ...(release.compatibleHardware || [])].filter(Boolean)))];
      const flags = element("span", "", "snes-markets");
      flags.setAttribute("role", "img");
      flags.title = [...markets.map(market => marketNames[market]), ...addons.map(key => hardwareNames[key])].join(", ");
      flags.setAttribute("aria-label", flags.title);
      flags.append(...markets.map(marketFlag));
      for (const key of addons) flags.append(element("span", hardwareLabels[key] || hardwareNames[key], "snes-market-code"));
      label.append(flags);
    }
    link.append(stage, label);
    item.append(link);
    fragment.append(item);
  }
  list.replaceChildren(fragment);
  const noun = editionCatalog ? "titles" : "games";
  const emptyText = filters.maker || filters.generation || filters.hardware || filters.region || filters.genre || filters.translated || filters.media
    ? `No ${noun} match these filters.` : `No ${noun} match your search.`;
  resultCount.textContent = matches.length
    ? `${number.format(start + 1)}–${number.format(start + visible.length)} of ${number.format(matches.length)} ${noun}`
    : emptyText;
  resultCount.classList.toggle("sr-only", !editionCatalog && matches.length > 0);
  for (const pager of pagers) {
    const [previous, next] = pager.querySelectorAll("button");
    pager.hidden = pageCount === 1;
    previous.disabled = page <= 1;
    next.disabled = page >= pageCount;
  }
  renderPageLinks(pageCount, filters);
}

function factList(pairs, {inline = false} = {}) {
  const list = element("dl", "", inline ? "snes-profile-facts" : "snes-facts");
  for (const [label, value] of pairs) {
    if (!value) continue;
    const term = element("dt", label);
    const definition = element("dd");
    definition.append(value);
    if (inline) {
      const pair = element("div");
      pair.append(term, definition);
      list.append(pair);
    } else {
      list.append(term, definition);
    }
  }
  return list;
}

function inputIcon(icon, title) {
  const image = element("img");
  image.src = `/snes-inputs/${icon}.png`;
  image.alt = "";
  if (title) image.title = title;
  return image;
}

function renderInputs({players = 0, peripherals = []}) {
  const devices = peripherals.map(device => inputDevices[device]).filter(Boolean);
  if (!players && !devices.length) return null;
  const inputs = element("span", "", "snes-input-icons");
  const count = players === 1 ? "1 player" : players ? `Up to ${players} players` : "";
  const supported = devices.length ? `Supports ${devices.map(device => device.name).join(", ")}` : "";
  inputs.title = [count, supported].filter(Boolean).join(" · ");
  inputs.setAttribute("role", "img");
  inputs.setAttribute("aria-label", inputs.title);
  if (players === 1 && devices.length === 1 && devices[0].icon !== "multitap") {
    inputs.append(inputIcon(devices[0].icon, devices[0].name));
    return inputs;
  }
  const icons = players > 8 ? 1 : players;
  for (let index = 0; index < icons; index++) inputs.append(inputIcon("pad"));
  if (players > 8) inputs.append(element("span", `×${players}`));
  if (devices.length) {
    const accessories = element("span", "", "snes-peripheral-icons");
    accessories.append(...devices.map(device => inputIcon(device.icon, device.name)));
    inputs.append(accessories);
  }
  return inputs;
}

function uniqueValues(records, field) {
  return [...new Set(records.flatMap(record => record[field] || []))].sort();
}

function cartridgeDetails(release) {
  const records = [
    ...(release.archives || []).flatMap(archive => archive.cartridge || []),
    ...(release.cartridgeScans || []),
  ];
  return {
    serials: uniqueValues(records, "serials"),
    headerCodes: uniqueValues(records, "headerCodes"),
    boards: uniqueValues(records, "boards"),
    chips: uniqueValues(records, "romChip"),
  };
}

function renderDescription(text) {
  const container = element("div", "", "snes-description");
  const summary = element("p", text);
  summary.id = "snes-description-text";
  const toggle = element("button", "Read more", "snes-text-button");
  toggle.type = "button";
  toggle.hidden = true;
  toggle.setAttribute("aria-controls", summary.id);
  toggle.setAttribute("aria-expanded", "false");
  toggle.addEventListener("click", () => {
    const expanded = container.classList.toggle("is-expanded");
    toggle.setAttribute("aria-expanded", String(expanded));
    toggle.textContent = expanded ? "Show less" : "Read more";
  });
  container.append(summary, toggle);
  new ResizeObserver(() => {
    const style = getComputedStyle(summary);
    const lines = Number(style.getPropertyValue("--description-lines"));
    const collapsedHeight = Math.ceil(lines * parseFloat(style.lineHeight));
    toggle.hidden = summary.scrollHeight <= collapsedHeight;
  }).observe(summary);
  return container;
}

function renderArt(release) {
  const title = release.titles.join(" / ");
  const hasCover = Boolean(release.artwork?.boxart || release.artwork?.cartridge
    || release.artwork?.flyer || release.artwork?.marquee);
  const kinds = hasCover ? Object.keys(artworkNames) : ["logo", "title", "snap"];
  const items = kinds.filter(kind => release.artwork?.[kind]).map(kind => {
    const asset = release.artwork[kind];
    const label = asset.label ?? artworkNames[kind];
    return {kind, label, asset, source: asset.url, fallbackSource: asset.fallbackUrl, caption: `${title} — ${label}`,
      pixelArt: kind === "title" || kind === "snap"};
  });
  return renderGallery(items, hasCover);
}

function renderGallery(items, skipLogo = false) {
  const art = element("div", "", "snes-art");
  const limit = arcade ? 4 : computerLogo ? 3 : Infinity;
  for (const [index, {kind, label, asset, caption}] of items.entries()) {
    if (kind === "logo" && skipLogo) continue;
    if (index >= limit) break;
    const image = loadArtworkImage([asset], caption, () => {
      if (arcade && art.isConnected) {
        const remaining = items.filter(item => item.asset !== asset);
        if (remaining.length) art.replaceWith(renderGallery(remaining));
        else art.parentElement.hidden = true;
        return;
      }
      zoom.textContent = `View ${label.toLowerCase()}`;
    });
    image.loading = "eager";
    const zoom = artworkButton(image, items, () => index);
    if (index === limit - 1 && items.length > limit) {
      const more = items.length - limit;
      zoom.append(element("span", `+${more} ${more === 1 ? "image" : "images"}`, "computer-more-images"));
    }
    const figure = element("figure");
    figure.dataset.kind = kind;
    figure.append(zoom, element("figcaption", label));
    art.append(figure);
  }
  return art;
}

function renderManualCover(manual) {
  const figure = element("figure", "", "snes-manual-cover");
  const button = element("button", "", "artwork-zoom");
  button.type = "button";
  button.setAttribute("aria-label", `Read manual for ${manual.name}`);
  button.setAttribute("aria-haspopup", "dialog");
  button.addEventListener("click", () => openManual(manual));
  if (manual.preview) {
    const image = artworkImage(manual.preview, "");
    image.loading = "eager";
    image.addEventListener("error", () => {
      button.textContent = "Read manual";
    }, {once: true});
    button.append(image);
  } else {
    button.textContent = "Read manual";
  }
  figure.append(button, element("figcaption", "Manual"));
  return figure;
}

function releaseList(entries) {
  const list = element("ul", "", "snes-release-list");
  list.setAttribute("role", "list");
  for (const entry of entries) {
    const item = element("li");
    item.append(entry);
    list.append(item);
  }
  return list;
}

function releaseDisclosure(label, content) {
  const details = element("details", "", "snes-release-disclosure");
  details.append(element("summary", label), content);
  return details;
}

function releaseListCell(entries) {
  const cell = element("td");
  if (!entries.length) {
    cell.append(element("span", "—", "snes-release-empty"));
  } else {
    cell.append(releaseList(entries.slice(0, inlineItems)));
    const rest = entries.slice(inlineItems);
    if (rest.length) cell.append(releaseDisclosure(`+${rest.length} more`, releaseList(rest)));
  }
  return cell;
}

function manualCell(manuals) {
  return releaseListCell(manuals.map(manual => {
    const entry = element("span");
    if (manual.localUrl) {
      const link = newTabLink(manual.name, manual.localUrl);
      link.setAttribute("aria-haspopup", "dialog");
      link.addEventListener("click", event => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        openManual(manual);
      });
      entry.append(link);
    } else if (platform !== "snes") {
      entry.append(newTabLink(manual.name, manual.url));
    } else {
      entry.append(element("span", manual.name));
    }
    const info = platform !== "snes"
      ? [...manual.regions, manual.language, manual.format, manual.source].filter(Boolean).join(" · ")
      : manual.localUrl ? [manual.format, manual.language].filter(Boolean).join(" · ") : "Unavailable locally";
    if (info) entry.append(element("small", info));
    return entry;
  }));
}

function releaseTableManuals(game, release) {
  if (!neoGeo || release.market !== "MVS" || release.manuals?.length) return release.manuals || [];
  const aes = game.releases.find(other => other.market === "AES");
  return (aes?.manuals || []).map(manual => ({...manual, name: manual.name.replace(/ — Game manual$/, " — AES manual")}));
}

function openRomDownload(download) {
  romDownload = download;
  const discs = Boolean(download.discDownloadSize);
  const label = download.diskLabel || (download.manifestUrl ? "Download arcade bundle"
    : download.archiveName ? download.archiveLabel
    : discs ? "Download disc set" : "Download ROM");
  document.querySelector("#snes-rom-title").textContent = (download.diskLabel || download.manifestUrl || download.archiveName) ? label
    : discs ? "Download translated disc set" : "Download translated ROM";
  romSubmit.textContent = label;
  romKey.value = rememberedRomKey;
  romStatus.hidden = true;
  romDialog.showModal();
  if (rememberedRomKey) romForm.requestSubmit();
}

function submitDownload(url, key) {
  const form = element("form");
  form.method = "post";
  form.action = url;
  form.hidden = true;
  const input = element("input");
  input.type = "hidden";
  input.name = "key";
  input.value = key;
  form.append(input);
  document.body.append(form);
  form.submit();
  form.remove();
}

romForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (romRequest || !romDownload) return;
  const key = romKey.value.trim();
  const download = romDownload;
  const discs = Boolean(download.discDownloadSize);
  const arcade = Boolean(download.manifestUrl);
  const originalArchive = Boolean(download.archiveName);
  const request = new AbortController();
  romRequest = request;
  romSubmit.disabled = true;
  romStatus.textContent = arcade ? "Checking arcade ROMs…" : (discs || originalArchive || download.diskLabel)
    ? "Preparing archive download…" : "Building translated ROM…";
  romStatus.hidden = false;
  try {
    const response = await fetch(download.manifestUrl || download.installManifestUrl || download.romDownloadUrl, {
      method: discs ? "HEAD" : "GET",
      headers: {Authorization: `Bearer ${key}`},
      mode: "same-origin", redirect: "error", signal: request.signal,
    });
    if (response.status === 401) {
      rememberedRomKey = "";
      romKey.value = "";
      romKey.focus();
      throw new Error("Check your GameDB API key.");
    }
    if (!response.ok) {
      const error = await response.json().catch(() => null);
      throw new Error(error?.error || "The download could not be prepared.");
    }
    if (arcade) {
      const manifest = await response.json();
      if (request.signal.aborted) return;
      if (!manifest.complete || !manifest.bundleUrl) throw new Error("Required arcade files are unavailable.");
      submitDownload(manifest.bundleUrl, key);
    } else if (originalArchive) {
      const manifest = await response.json();
      if (request.signal.aborted) return;
      const file = manifest.packages?.find(item => item.archiveName === download.archiveName);
      if (!file?.downloadUrl) throw new Error("This archive is unavailable.");
      submitDownload(file.downloadUrl, key);
    } else if (discs) {
      submitDownload(download.romDownloadUrl, key);
    } else {
      const file = await response.blob();
      if (request.signal.aborted) return;
      const encoded = response.headers.get("Content-Disposition")?.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
      const extension = download.extension ? `.${download.extension}` : romExtension;
      const name = encoded ? decodeURIComponent(encoded) : download.filename.replace(/\.[^.]+$/, extension);
      const url = URL.createObjectURL(file);
      const link = element("a");
      link.href = url;
      link.download = name;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    }
    rememberedRomKey = key;
    romDialog.close();
  } catch (error) {
    if (!request.signal.aborted) romStatus.textContent = error.message;
  } finally {
    if (romRequest === request) {
      romRequest = null;
      romSubmit.disabled = false;
    }
  }
});

document.querySelector("#snes-rom-cancel").addEventListener("click", () => romDialog.close());
romDialog.addEventListener("close", () => {
  romRequest?.abort();
  romRequest = null;
  romSubmit.disabled = false;
  romKey.value = "";
});

function translationRow(translation, columns) {
  const inputLayouts = {
    headered: "Requires a copier header",
    interleaved: "Requires an interleaved ROM",
    "interleaved-headered": "Requires an interleaved ROM with a copier header",
    "ines-payload-only": "Targets the ROM data without the iNES header",
    "ines-file-only": "Targets an iNES image",
    "ines-unconfirmed": "Check the patch’s iNES header instructions",
    z64: "Big-endian .z64 input",
    v64: "Byte-swapped .v64 input",
    n64: "Little-endian .n64 input",
    ndd: "64DD disk image input",
    neosd: "Requires a NeoSD .neo image",
  };
  const row = element("tr");
  row.setAttribute("role", "row");
  const language = element("th", translation.language);
  language.scope = "row";
  language.setAttribute("role", "rowheader");
  const authors = element("td", translation.authors?.join(", ") || "—");
  const version = element("td", translation.version || "—");
  const released = element("td");
  const date = new Date(translation.releasedAt * 1000);
  if (translation.releasedAt && Number.isFinite(date.getTime())) {
    const time = element("time", translationDate.format(date));
    time.dateTime = date.toISOString().slice(0, 10);
    released.append(time);
  } else {
    released.textContent = "—";
  }
  const patch = element("td");
  const downloads = element("div", "", "snes-patch-downloads");
  if (translation.url) {
    const link = element("a", translation.filename);
    link.href = translation.url;
    link.download = translation.filename;
    downloads.append(link);
  }
  if (translation.installManifestUrl) {
    const names = translation.archiveNames;
    names.forEach((archiveName, index) => {
      const archiveLabel = names.length > 1 ? `Download disc ${index + 1}` : "Download patched disc";
      const download = element("button", archiveLabel, "snes-text-button");
      download.type = "button";
      download.setAttribute("aria-haspopup", "dialog");
      download.setAttribute("aria-label", `Download ${archiveName}`);
      download.addEventListener("click", () => openRomDownload({
        archiveName, archiveLabel, installManifestUrl: translation.installManifestUrl,
      }));
      downloads.append(download);
    });
  }
  if (translation.romDownloadUrl) {
    const label = translation.discDownloadSize ? "Download disc set" : translation.layout === "ndd" ? "Download disk" : "Download ROM";
    const download = element("button", label, "snes-text-button");
    download.type = "button";
    download.setAttribute("aria-haspopup", "dialog");
    download.setAttribute("aria-label", `${label} using ${translation.filename}`);
    download.addEventListener("click", () => openRomDownload(translation));
    downloads.append(download);
  }
  patch.append(downloads);
  const status = translation.status === "Fully Playable" ? "" : translation.status;
  const padding = translation.padToSize
    ? `Pad the base ROM to ${(translation.padToSize / 1024).toLocaleString()} KiB with zero bytes`
    : "";
  const info = [status, translation.baseEdition, inputLayouts[translation.layout], padding]
    .filter(Boolean).join(" · ");
  if (info) patch.append(element("small", info));
  if (translation.discDownloadSize) {
    const count = translation.baseDiscs.length;
    const size = translation.discDownloadSize / (1024 ** 2);
    patch.append(element("small", `${count} ${count === 1 ? "disc" : "discs"} · ${number.format(Math.round(size))} MiB ZIP`));
  }
  if (translation.sourceUrl && (translation.discDownloadSize || !translation.romDownloadUrl)) {
    const label = translation.discDownloadSize ? "Project notes" : "Patch instructions";
    patch.append(newTabLink(label, translation.sourceUrl));
  }
  if (translation.baseArchive) patch.append(element("small", translation.baseArchive));
  const cells = [authors, version, released, patch];
  labelReleaseCells(cells, columns);
  row.append(language, ...cells);
  return row;
}

function showTranslations(section, translations) {
  section.hidden = !translations.length;
  section.replaceChildren();
  if (section.hidden) return;

  const columns = ["Language", "Authors", "Version", "Released", "Patch"];
  const table = releaseTable("Translations", columns);
  table.classList.add("snes-translation-table");
  const rows = translations.map(translation => translationRow(translation, columns));
  table.tBodies[0].append(...rows.slice(0, inlineItems));
  section.append(table);
  const remaining = rows.slice(inlineItems);
  if (!remaining.length) return;

  const additional = table.createTBody();
  additional.id = "snes-more-translations";
  additional.setAttribute("role", "rowgroup");
  additional.append(...remaining);
  additional.hidden = true;
  const moreLabel = `Show ${remaining.length} more`;
  const button = element("button", moreLabel, "snes-text-button");
  button.type = "button";
  button.setAttribute("aria-controls", additional.id);
  button.setAttribute("aria-expanded", "false");
  button.addEventListener("click", () => {
    additional.hidden = !additional.hidden;
    button.textContent = additional.hidden ? moreLabel : "Show fewer";
    button.setAttribute("aria-expanded", String(!additional.hidden));
  });
  section.append(button);
}

function romCell(release) {
  if (release.includedIn) {
    const link = element("a", release.includedIn.title);
    const query = new URLSearchParams({game: release.includedIn.key, market: release.market});
    if (release.includedIn.release) query.set("release", release.includedIn.release);
    if (release.hardware) query.set("hardware", release.hardware);
    link.href = `${location.pathname}?${query}`;
    return releaseListCell([link]);
  }
  if (release.channel === "built-in" && !handheld) return element("td", "Included in the console BIOS");
  if (neoGeo && !discRelease(release)) {
    const sets = release.arcadeSets || [];
    if (!sets.length) {
      return element("td", release.setNames.length ? "No matching arcade set" : "See the MVS release for arcade sets");
    }
    return releaseListCell(sets.map(set => {
      const entry = element("div");
      const emulator = set.emulator === "FBNeo" ? "FinalBurn Neo" : set.emulator;
      const label = `${set.setName}.zip · ${emulator} ${set.version}`;
      const link = element("a", label);
      link.href = `/software/${set.softwareId}-${set.softwareKey}#releases`;
      entry.append(link);
      if (set.complete) {
        const button = element("button", "Download bundle", "snes-text-button");
        button.type = "button";
        button.setAttribute("aria-haspopup", "dialog");
        button.setAttribute("aria-label", `Download bundle for ${label}`);
        const manifestUrl = `/api/v1/releases/${set.installSignature}/install-manifest`;
        button.addEventListener("click", () => openRomDownload({manifestUrl}));
        const action = element("small");
        action.append(button);
        entry.append(action);
        if (set.singleCabinet) entry.append(element("small", "Single-cabinet play"));
      } else {
        const reason = set.issues?.includes("undumped") ? "Undumped chip listed in the DAT" : "Required files missing";
        entry.append(element("small", reason));
      }
      return entry;
    }));
  }
  const matched = release.status === "matched";
  const archives = matched ? release.archives : release.candidates;
  const entries = (archives || []).map(archive => {
    function archiveLink(name) {
      if (!matched) return element("span", name);
      const link = element("a", name);
      link.href = `/software/${archive.softwareId}-${archive.softwareKey}#releases`;
      const downloadLabel = addonDownloads[release.hardware]
        || (jaguar ? "Download cartridge" : classicCartridge ? "Download ROM"
          : (saturn || earlyDisc || sixthGeneration || cdAddons.has(release.hardware)) ? "Download disc" : "");
      if (downloadLabel && archive.installManifestUrl) {
        const download = element("button", downloadLabel, "snes-text-button");
        download.type = "button";
        download.setAttribute("aria-haspopup", "dialog");
        download.setAttribute("aria-label", `Download ${name}`);
        download.addEventListener("click", () => openRomDownload({
          installManifestUrl: archive.installManifestUrl, archiveName: name, archiveLabel: downloadLabel,
        }));
        const entry = element("div");
        const action = element("small");
        action.append(download);
        entry.append(link, action);
        return entry;
      }
      return link;
    }
    if (archive.discs?.length > 1) {
      const revisions = archive.revisions.map(value => `Rev ${value}`);
      const label = [archive.pressing, `${archive.discs.length} discs`, ...revisions, ...archive.versions]
        .filter(Boolean).join(" · ");
      return releaseDisclosure(label, releaseList(archive.discs.map(disc => archiveLink(disc.name))));
    }
    return archiveLink(archive.archiveNames.join(" · "));
  });
  const cell = releaseListCell(entries);
  if (!matched) {
    if (!entries.length) cell.replaceChildren();
    const message = release.status === "unmatched" && discRelease(release) ? "No verified discs" : matchNames[release.status];
    const status = element("p", release.dumpSource ? "Local ROM unavailable" : message, "snes-release-status");
    if (release.dumpSource) status.append(" · ", newTabLink(release.dumpSource.name, release.dumpSource.url));
    cell.prepend(status);
  }
  if (release.reviewNote?.text && (!matched || release.reviewNote.showWhenMatched)) {
    const note = element("small", release.reviewNote.text);
    if (release.reviewNote.source?.url) {
      note.append(" ", newTabLink(release.reviewNote.source.name, release.reviewNote.source.url));
    }
    cell.append(note);
    const related = release.reviewNote.related;
    if (related?.url) {
      const link = element("a", related.name);
      link.href = related.url;
      const row = element("p", "", "snes-release-status");
      row.append(link);
      cell.append(row);
    }
  }
  return cell;
}

function releaseTable(caption, columns) {
  const table = element("table", "", "snes-release-table");
  // Keep the table structure available when CSS wraps each release on small screens.
  table.setAttribute("role", "table");
  table.append(element("caption", caption));
  const head = table.createTHead();
  head.setAttribute("role", "rowgroup");
  const header = head.insertRow();
  header.setAttribute("role", "row");
  setReleaseColumns(header, columns);
  table.createTBody().setAttribute("role", "rowgroup");
  return table;
}

function setReleaseColumns(header, columns) {
  header.replaceChildren(...columns.map(label => {
    const cell = element("th", label);
    cell.scope = "col";
    cell.setAttribute("role", "columnheader");
    return cell;
  }));
}

function labelReleaseCells(cells, columns) {
  for (const [index, cell] of cells.entries()) {
    cell.setAttribute("role", "cell");
    const label = element("span", columns[index + 1], "snes-mobile-label");
    label.setAttribute("aria-hidden", "true");
    cell.prepend(label);
  }
}

function releaseColumns(release) {
  return handheld ? ["Market", "Released", "Manuals", "Verified archives", "Product code"]
    : discRelease(release) ? ["Market", "Released", "Manuals", "Verified discs", "Serials"]
    : neoGeo ? ["Release", "Released", "Manuals and instructions", "Arcade sets", "Cartridge no."]
    : jaguar ? ["Market", "Released", "Manuals", "ROM archives"]
    : ["Market", "Released", "Manuals", "ROM archives", "Product code", ...(pcEngine || classicCartridge ? [] : ["PCB"])];
}

function renderReleaseTable(game, picker, hardwarePicker, targets, onSelection) {
  const table = releaseTable("Releases", releaseColumns(game.releases[0]));
  table.id = "snes-releases";
  const body = table.tBodies[0];
  const rows = game.releases.map(release => {
    const columns = releaseColumns(release);
    const row = element("tr");
    row.setAttribute("role", "row");
    const market = element("th", marketNames[release.market]);
    market.scope = "row";
    market.setAttribute("role", "rowheader");
    const title = release.titles.join(" / ");
    if (title !== game.title) market.append(element("small", title));
    const credits = factList([
      ["Publisher", release.publisher !== game.publisher ? release.publisher : ""],
      ["Developer", release.developer !== game.developer ? release.developer : ""],
    ]);
    if (credits.childElementCount) market.append(releaseDisclosure("Credits", credits));
    const date = element("td", release.date || "—");
    const medium = release.medium || channelNames[release.channel];
    if (medium) date.append(element("small", medium));
    const dateSource = playStation ? release.date && release.dateSource
      : (masterSystem || nintendo64 || classicCartridge || handheld) && (release.dateSource || release.source);
    if (dateSource?.url) {
      const citation = element("small");
      citation.append(newTabLink(dateSource.name, dateSource.url));
      date.append(citation);
    }
    const {serials, headerCodes, boards, chips} = cartridgeDetails(release);
    const productCodes = releaseListCell((release.productCodes || serials).map(code => element("code", code)));
    if (headerCodes.length) {
      productCodes.querySelector(".snes-release-empty")?.remove();
      productCodes.append(releaseDisclosure("ROM header", releaseList(headerCodes.map(code => element("code", code)))));
    }
    const pcb = releaseListCell(boards.map(code => element("code", code)));
    if (chips.length) {
      pcb.append(releaseDisclosure(chips.length === 1 ? "ROM chip" : "ROM chips",
        releaseList(chips.map(chip => element("code", chip)))));
    }
    const cells = [date, manualCell(releaseTableManuals(game, release)), romCell(release)];
    if (!jaguar) cells.push(productCodes);
    if (!discRelease(release) && !neoGeo && !pcEngine && !jaguar && !classicCartridge && !handheld) cells.push(pcb);
    labelReleaseCells(cells, columns);
    row.append(market, ...cells);
    const flag = element("button", "", "snes-region-button");
    flag.type = "button";
    const name = title === game.title ? marketNames[release.market] : `${marketNames[release.market]} · ${title}`;
    flag.title = name;
    flag.setAttribute("aria-label", name);
    flag.setAttribute("aria-controls", `${targets} ${table.id}`);
    flag.append(marketFlag(release.market));
    if (game.releases.some(other => other !== release && other.market === release.market
      && releaseHardware(other) === releaseHardware(release))) {
      flag.append(element("span", title));
    }
    picker.append(flag);
    return {row, flag, release, columns};
  });
  const hardwareButtons = new Map();
  const hardware = new Set(game.releases.map(releaseHardware));
  hardwarePicker.hidden = hardware.size < 2;
  let current;
  function select(entry) {
    if (!entry || current === entry) return;
    if (!current || discRelease(current.release) !== discRelease(entry.release)) {
      setReleaseColumns(table.tHead.rows[0], entry.columns);
    }
    current = entry;
    body.replaceChildren(entry.row);
    const currentHardware = releaseHardware(entry.release);
    let visible = 0;
    for (const candidate of rows) {
      candidate.flag.hidden = releaseHardware(candidate.release) !== currentHardware;
      if (!candidate.flag.hidden) visible += 1;
      candidate.flag.setAttribute("aria-pressed", String(candidate === entry));
    }
    picker.hidden = visible < 2;
    for (const [key, button] of hardwareButtons) {
      button.setAttribute("aria-pressed", String(key === currentHardware));
    }
    onSelection(entry.release);
  }
  if (!hardwarePicker.hidden) {
    for (const key of hardware) {
      const name = hardwareNames[key];
      const button = element("button", hardwareLabels[key] || name, "snes-region-button");
      button.type = "button";
      button.title = name;
      button.setAttribute("aria-label", name);
      button.setAttribute("aria-controls", `${picker.id} ${targets} ${table.id}`);
      button.addEventListener("click", () => {
        if (current && releaseHardware(current.release) === key) return;
        const options = rows.filter(({release}) => releaseHardware(release) === key);
        select(options.find(({release}) => release.market === current?.release.market && release.status === "matched")
          || options.find(({release}) => release.status === "matched") || options[0]);
      });
      hardwareButtons.set(key, button);
      hardwarePicker.append(button);
    }
  }
  for (const entry of rows) {
    entry.flag.addEventListener("click", () => select(entry));
  }
  const defaultMarket = neoGeo && game.releases.some(hasAesCover) ? "AES" : null;
  const selectedMarket = params.get("market") || defaultMarket;
  const selectedStatus = params.get("match") || "matched";
  const selectedRelease = params.get("release");
  const requested = rows.filter(({release}) => supportsHardware(release, params.get("hardware")));
  const options = requested.length ? requested : rows;
  const selected = rows.find(({release}) => release.key === selectedRelease)
    || options.find(({release}) => release.status === selectedStatus &&
      (!selectedMarket || release.market === selectedMarket))
    || options.find(({release}) => release.market === selectedMarket)
    || options.find(({release}) => release.status === "matched")
    || options[0];
  if (selected) select(selected);
  return table;
}

function renderSoundtrackSources(container, sources) {
  const group = element("div");
  const status = element("p", "", "summary");
  status.setAttribute("role", "status");
  status.hidden = true;
  const entries = sources.map(source => {
    if (!source.loadUrl) return newTabLink(source.title, source.url);
    const label = sources.length === 1 ? "Load soundtrack" : `Load ${source.title.replace(/ — JoshW archive$/, "")}`;
    const button = element("button", label, "secondary-button");
    button.type = "button";
    button.addEventListener("click", async () => {
      const buttons = [...group.querySelectorAll("button")];
      buttons.forEach(item => { item.disabled = true; });
      status.hidden = false;
      status.textContent = "Preparing soundtrack…";
      try {
        let response = await fetch(source.loadUrl, {method: "POST"});
        while (response.status === 202) {
          await new Promise(resolve => setTimeout(resolve, 1400));
          if (!button.isConnected) return;
          response = await fetch(source.loadUrl);
        }
        if (!button.isConnected) return;
        const album = await response.json().catch(() => ({}));
        if (!response.ok || !album.assets?.length) {
          status.textContent = album.message || "The soundtrack could not be loaded.";
          return;
        }
        container.replaceChildren();
        renderSoundtracks(container, [album], {compact: true});
      } catch {
        status.textContent = "The soundtrack could not be loaded.";
      } finally {
        buttons.forEach(item => { item.disabled = false; });
      }
    });
    const entry = element("span");
    entry.append(button, " ", newTabLink("JoshW archive", source.url));
    return entry;
  });
  group.append(releaseList(entries), status);
  container.append(group);
}

function diskSetCell(release) {
  const cell = element("td");
  const sets = release.diskSets;
  if (!sets?.length) {
    let status = "No set linked";
    if (release.diskStatus === "partial") {
      const coverage = release.diskCoverage;
      status = "Set unconfirmed";
      if (coverage) {
        const {format, total, unmatched} = coverage;
        const numbers = new Intl.ListFormat("en").format(unmatched.map(String));
        status = unmatched.length
          ? `${format} · ${unmatched.length === 1 ? "Disk" : "Disks"} ${numbers} of ${total} unmatched`
          : `${format} · ${total} disks found, pairing unconfirmed`;
      }
    }
    cell.append(element("span", status, "disk-unavailable"));
    return cell;
  }
  const controls = element("div", "", "disk-controls");
  const select = element("select");
  select.setAttribute("aria-label", `Media set for ${release.titles[0]} · ${release.market}`);
  const details = element("details", "", "disk-contents");
  const launch = element("small");
  const together = element("button", "", "snes-text-button disk-with-base");
  together.type = "button";
  together.setAttribute("aria-haspopup", "dialog");
  const download = element("button", "Download", "snes-text-button");
  download.type = "button";
  download.setAttribute("aria-haspopup", "dialog");
  const labels = sets.map(set => {
    if (set.menu) return `${set.format} · Menu disk · ${set.menu.name}`;
    const language = set.languages.join(" / ") || (set.languageCount ? `${set.languageCount} languages` : "");
    const names = {cr: "Cracked", t: "Trainer", a: "Alternate", m: "Modified", h: "Hack", f: "Fix", tr: "Translation"};
    const flags = set.flags.map(flag => flag.replace(/^([a-z]+)(\d*)/, (all, code, n) =>
      names[code] ? [names[code], n].filter(Boolean).join(" ") : all));
    const formats = [...new Set(set.disks.map(d => d.format || set.format))].join(" + ");
    return [formats, set.collection, set.chipset, set.version, language, ...flags, ...set.notes].filter(Boolean).join(" · ");
  });
  sets.forEach((set, i) => {
    const label = labels.indexOf(labels[i]) === labels.lastIndexOf(labels[i]) ? labels[i]
      : `${set.format} · ${set.disks[0].archive.slice(0, -4)}`;
    select.add(new Option(label, set.key));
  });
  const wanted = params.get("media")?.toUpperCase();
  const chipset = params.get("hardware");
  const choices = release.diskFormats.includes(wanted)
    ? sets.filter(s => s.disks.some(d => (d.format || s.format) === wanted)) : sets;
  select.value = choices.find(s => chipset && s.chipset?.split("/").includes(chipset))?.key || choices[0].key;
  const current = () => sets[select.selectedIndex];
  function update() {
    const set = current();
    select.title = select.selectedOptions[0].text;
    together.hidden = !set.base;
    if (set.base) together.textContent = `Download with game (${set.base.format}) + M3U`;
    const count = set.disks.length;
    const medium = {WAV: "tape", TAP: "tape", T64: "tape", CAS: "tape", CRT: "cartridge", CAR: "cartridge",
      UEF: "tape", CDT: "tape", TZX: "tape", T77: "tape", T88: "tape", K7: "tape", P6: "tape",
      CMT: "tape", RPK: "cartridge", JRC: "cartridge", CPR: "cartridge", P: "program", O: "program",
      BAS: "program", CMD: "program", Z80: "snapshot", ROM: "image", BIN: "image", PRG: "program", XEX: "program"}[set.format] || "disk";
    const contents = count > 1 ? `${count} ${medium}s + M3U` : `1 ${medium}`;
    const hint = set.format === "IPF" ? " · Requires CAPS" : "";
    const label = sets.length > 1 && set.key === release.preferredDiskSet ? " · Preferred" : "";
    const files = element("ul");
    set.disks.forEach((disk, i) => {
      const source = set.imageLabels?.[i];
      files.append(element("li", source ? `${disk.member} · ${source}` : disk.member));
    });
    const test = set.hatari;
    launch.hidden = !test?.program;
    launch.textContent = test?.program ? `Run ${test.program} from disk 1` : "";
    details.replaceChildren(element("summary", contents + hint + label), files);
    if (set.menu) {
      const {title, source, requirements, index} = set.menu;
      launch.hidden = false;
      launch.textContent = set.menu.launch || [`Choose ${title} from the menu`, set.version, requirements].filter(Boolean).join(" · ");
      if (source) {
        const credit = element("small", "Menu listing adapted from ");
        credit.append(newTabLink("Atari Legend", `https://www.atarilegend.com/menusets/${source}`), " · ",
          newTabLink("CC BY-NC-SA 4.0", "https://creativecommons.org/licenses/by-nc-sa/4.0/"));
        details.append(credit);
      } else if (index) {
        details.append(element("small", `${index} · ${set.menu.name} · ${title}`));
      }
    }
    if (test) {
      details.append(element("small",
        `${test.observed} · Hatari ${test.hatari} · ${test.machine} · TOS ${test.tos} · 1 MB`));
    }
    if (set.puae) {
      const {observed, puae, machine, kickstart} = set.puae;
      details.append(element("small", `${observed} · PUAE ${puae} · ${machine} · Kickstart ${kickstart}`));
    }
    download.setAttribute("aria-label", `Download ${release.titles[0]} · ${release.market} ${set.format} · ${contents}`);
  }
  select.addEventListener("change", update);
  function requestSet(withBase) {
    const set = current();
    const query = withBase ? `?base=${set.base.set}` : "";
    const formats = [...new Set(set.disks.map(d => d.format || set.format))].join(" + ");
    openRomDownload({
      diskLabel: withBase ? "Download game and add-on" : `Download ${formats} ${set.disks.length === 1 ? "file" : "set"}`,
      romDownloadUrl: `/api/v1/${platform}/releases/${release.key}/disk-sets/${set.key}/download${query}`,
      extension: "zip", filename: release.titles[0] + ".zip",
    });
  }
  download.addEventListener("click", () => requestSet(false));
  together.addEventListener("click", () => requestSet(true));
  update();
  controls.append(sets.length > 1 ? select : element("span", select.title), download);
  cell.append(controls, details, launch, together);
  return cell;
}

function computerTranslations(release) {
  const columns = ["Language", "Title", "Version", "Media", "Download"];
  const table = releaseTable("Translations", columns);
  table.classList.add("snes-translation-table");
  for (const item of release.translations) {
    const row = table.tBodies[0].insertRow();
    row.setAttribute("role", "row");
    const language = element("th", item.language);
    language.scope = "row";
    language.setAttribute("role", "rowheader");
    const label = item.kind === "AI translation" ? "AI · untested" : item.kind;
    if (item.kind !== "Translation") language.append(element("small", label));
    row.append(language);
    const title = row.insertCell();
    title.append(item.title, element("small", item.credits));
    if (item.notes) title.append(element("small", item.notes));
    row.insertCell().textContent = item.version || "—";
    const media = row.insertCell();
    media.append(item.media);
    if (item.playlist.length) media.append(element("small", "M3U included"));
    if (item.readme) media.append(element("small", "Readme included"));
    const button = element("button", "Download ZIP", "snes-text-button");
    button.type = "button";
    button.setAttribute("aria-haspopup", "dialog");
    button.setAttribute("aria-label", `Download ${item.title} · ${item.language} · ${label}`);
    button.addEventListener("click", () => openRomDownload({
      diskLabel: item.kind === "Translation" ? "Download English ZIP" : `Download English ZIP · ${label}`,
      romDownloadUrl: `/api/v1/${platform}/releases/${release.key}/translations/${item.key}/download`,
      filename: item.filename, extension: "zip",
    }));
    row.insertCell().append(button, element("small", "Pretranslated · no patch needed"));
    labelReleaseCells(Array.from(row.cells).slice(1), columns);
  }
  return table;
}

function arcadeReleases(game) {
  const columns = ["Region", "Title and version", "Set", "Archive"];
  const table = releaseTable(`Regional releases and clones (${game.releases.length})`, columns);
  table.classList.add("arcade-releases");
  const query = searchKey(params.get("q") || "");
  const baseTitle = title => searchKey(title.split(" (")[0]).replace(/[^\p{L}\p{N}]/gu, "");
  const markets = new Set();
  for (const release of game.releases) {
    const row = table.tBodies[0].insertRow();
    row.setAttribute("role", "row");
    row.dataset.market = release.market;
    markets.add(release.market);
    const market = element("th", release.market || "—");
    market.scope = "row";
    market.setAttribute("role", "rowheader");
    if (release.year) market.append(element("small", release.year));
    row.append(market);
    const title = element("td", release.titles[0]);
    for (const alias of release.titles.slice(1)) {
      if (baseTitle(alias) !== baseTitle(release.titles[0])) title.append(element("small", alias));
    }
    const set = element("td");
    if (release.setName) {
      set.append(element("code", release.setName), element("small", release.parent ? "Parent" : "Clone"));
    } else {
      set.textContent = "—";
    }
    const archives = element("td");
    for (const source of release.sources) {
      const label = source.label.replace(":", " ");
      const entry = element("div");
      const link = newTabLink(label, source.url + "#releases");
      link.title = source.title || release.titles[0];
      entry.append(link);
      if (source.installSignature) {
        const button = element("button", "Download bundle", "snes-text-button");
        button.type = "button";
        button.setAttribute("aria-haspopup", "dialog");
        button.setAttribute("aria-label", `Download ${release.setName} for ${label}`);
        const manifestUrl = `/api/v1/releases/${source.installSignature}/install-manifest`;
        button.addEventListener("click", () => openRomDownload({manifestUrl}));
        entry.append(button);
      }
      archives.append(entry);
    }
    const cells = [title, set, archives];
    labelReleaseCells(cells, columns);
    row.append(...cells);
    // Keep an exact set search in view even in a family with dozens of clones.
    if (query && query === release.setName) {
      row.classList.add("arcade-set-match");
      table.tBodies[0].prepend(row);
    }
  }
  if (markets.size > 1) {
    const filter = element("select");
    filter.setAttribute("aria-label", "Filter releases by region");
    filter.add(new Option("All regions", ""));
    for (const market of [...markets].sort()) {
      if (market) filter.add(new Option(market, market));
    }
    if (markets.has("")) filter.add(new Option("Unspecified", "unknown"));
    filter.addEventListener("change", () => {
      for (const row of table.tBodies[0].rows) {
        row.hidden = Boolean(filter.value && filter.value !== (row.dataset.market || "unknown"));
      }
    });
    table.caption.append(filter);
  }
  return table;
}

function editionDetails(game, soundtracks, gallery, soundtrack, player, profile) {
  const items = game.gallery.map(asset => ({
    asset, source: asset.url, label: asset.label, caption: `${game.title} — ${asset.label}`,
    kind: asset.kind === "screen" ? "snap" : arcade ? asset.kind : "boxart",
    pixelArt: asset.kind === "screen" || (arcade && ["snap", "title"].includes(asset.kind)),
  }));
  gallery.hidden = !items.length;
  if (items.length) gallery.append(renderGallery(items));
  const media = params.get("media");
  const preferred = track => media === "multi" ? track.subsongs > 1 : track.format === media;
  // The CPC archive indexes each YM file separately, including numbered parts of one score.
  const ym = soundtracks.filter(album => album.collection === "CPC-ym");
  if (ym.length > 1) {
    soundtracks = soundtracks.filter(album => album.collection !== "CPC-ym");
    soundtracks.push({...ym[0], assets: ym.flatMap(album => album.assets)});
  }
  const albums = soundtracks.filter(album => album.assets.length).map(album => {
    const formats = Object.keys(album.formats).join(" / ").toUpperCase();
    const artist = album.assets[0].artist;
    const label = [formats, artist, album.title === game.title && artist ? "" : album.title].filter(Boolean).join(" · ");
    return {...album, setLabel: label, assets: album.assets.map(track => ({...track, preferred: preferred(track)}))};
  });
  if (albums.length) {
    const priority = album => Number(album.assets.some(preferred));
    albums.sort((a, b) => priority(b) - priority(a));
    soundtrack.hidden = false;
    renderSoundtracks(player, albums, {compact: true});
  }
  const summary = factList([
    ["Year", game.year], ["Genre", game.genres.join(" · ")],
    ["Manufacturer", arcade ? game.manufacturer : ""],
    ["Origin", game.arcadePort ? "Arcade conversion" : ""],
    [exoCatalog ? "Environment" : computerFormats ? "Medium" : "Hardware", game.hardware.join(" / ")],
    ["Music", game.musicFormats?.map(fmt => fmt.toUpperCase()).join(", ")],
  ], {inline: true});
  if (summary.childElementCount) profile.append(summary);
  const releases = element("section", "", "computer-releases");
  if (arcade && game.releases.length) releases.append(arcadeReleases(game));
  for (const [heading, rows] of [["Regional releases", arcade ? [] : game.releases], ["Add-ons", game.addonReleases]]) {
    if (!rows?.length) continue;
    const columns = ["Market", "Title", "Year", platform === "c64" ? "Companies" : "Publisher"];
    const disks = rows.some(r => r.diskStatus);
    if (disks) columns.push(includesTapes ? "Media files" : "Disk images");
    const table = releaseTable(heading, columns);
    if (disks) table.classList.add("computer-disks");
    for (const release of rows) {
      const row = table.tBodies[0].insertRow();
      row.setAttribute("role", "row");
      const market = element("th", release.market);
      market.setAttribute("role", "rowheader");
      market.scope = "row";
      row.append(market);
      for (const value of [release.titles.join(" / "), release.year, release.publisher]) {
        row.insertCell().textContent = value || "—";
      }
      if (disks) row.append(diskSetCell(release));
      labelReleaseCells(Array.from(row.cells).slice(1), columns);
    }
    releases.append(table);
    for (const release of rows) {
      if (release.translations?.length) releases.append(computerTranslations(release));
    }
  }
  for (const description of game.addonDescriptions || []) {
    const panel = element("details");
    panel.append(element("summary", description.title), element("p", description.text),
      newTabLink(description.source, description.url));
    releases.append(panel);
  }
  releases.append(element("h2", "Edition details"));
  for (const [index, edition] of game.editions.entries()) {
    const panel = element("details");
    panel.open = index === 0;
    const fields = Object.entries(edition.fields).map(([field, values]) => {
      if (platform === "x68000" && field === "GSDB" && /^[0-9]+$/.test(values[0])) {
        return [field, newTabLink("Japanese release record", "https://gsdb.f5.si/index.php?id=" + values[0])];
      }
      return [field, values.join(" · ")];
    });
    if (arcade) {
      if (edition.title !== game.title) fields.unshift(["Title", edition.title]);
      fields.push(["Releases", newTabLink("View all releases in the V1 archive", edition.url)]);
      panel.append(element("summary", edition.label), factList(fields));
      releases.append(panel);
      continue;
    }
    // eXo points to a local /software/exo/ page. Other catalogs supply external URLs.
    const host = new URL(edition.url, document.baseURI).hostname;
    const source = exoCatalog ? "eXo" : host === "gacn.jp" ? "Game Preservation Society" : computerRoster ? {
      "en.wikipedia.org": "Sinclair QL games",
      "gamesdb.launchbox-app.com": "LaunchBox",
      "github.com": "MAME",
      "www.mariomuseum.com": "Mario Museum",
      "pc6001.wixsite.com": "PC-6001 Game Library",
      "www5f.biglobe.ne.jp": "80mkII愛友会",
      "www.gamepres.org": "I/O advertisement",
      "scottmetoyer.com": "Sierra timeline",
    }[host] : {
      amiga: "Hall of Light", pc98: "GSDB", x1: "MAME", x68000: "MAME",
      c64: edition.url.startsWith("https://gamesdb.launchbox-app.com/") ? "LaunchBox" : "Preservation64",
    }[platform] || "Atarimania";
    fields.push(["Source", newTabLink(`${edition.title} · ${source}`, edition.url)]);
    panel.append(element("summary", edition.label), factList(fields));
    releases.append(panel);
  }
  return releases;
}

function renderDetail(game, soundtracks) {
  if (!game) {
    status.textContent = "This retail catalog entry could not be found.";
    return;
  }
  const browseParams = browseParameters({
    query: params.get("q"), hardware: params.get("hardware"), region: params.get("region"), genre: params.get("genre"),
    maker: params.get("maker"), generation: params.get("generation"),
    translated: params.get("translated") === "1", media: params.get("media"), origin: params.get("origin"),
  }, page);
  const back = document.querySelector("#snes-back");
  back.href = location.pathname + (browseParams.size ? `?${browseParams}` : "");
  back.hidden = false;

  const masthead = element("header", "", "snes-game-heading");
  const title = document.querySelector("#snes-title");
  const pageHeading = title.parentElement;
  const switches = element("div", "", "snes-release-picker");
  switches.hidden = editionCatalog || game.releases.length < 2;
  const hardwarePicker = element("div", "", "snes-release-buttons");
  hardwarePicker.setAttribute("role", "group");
  hardwarePicker.setAttribute("aria-label", "Release hardware");
  const picker = element("div", "", "snes-release-buttons");
  picker.id = "snes-release-markets";
  picker.setAttribute("role", "group");
  picker.setAttribute("aria-label", neoGeo ? "Cartridge releases" : "Regional releases");
  switches.append(hardwarePicker, picker);
  masthead.append(switches);

  const media = element("div", "", "snes-media");
  const gallery = element("div", "", "snes-gallery");
  gallery.id = "snes-gallery";
  const soundtrack = element("section", "", "snes-soundtrack");
  soundtrack.id = "snes-soundtrack";
  soundtrack.hidden = true;
  const soundtrackTitle = element("h2", "Soundtrack");
  soundtrackTitle.id = "snes-soundtrack-title";
  soundtrack.setAttribute("aria-labelledby", soundtrackTitle.id);
  const player = element("div", "", "snes-soundtrack-content");
  soundtrack.append(soundtrackTitle, player);
  media.append(gallery, soundtrack);
  const profile = element("section", "", "snes-profile");
  const translations = element("section", "", "snes-translations");
  translations.id = "snes-translations";
  const description = game.description ? renderDescription(game.description.text) : null;
  if (computerLogo && description) {
    const source = newTabLink(game.description.source, game.description.url);
    source.className = "computer-description-source";
    description.append(source);
    profile.append(description);
  }
  let currentAlbums = [];
  function showRelease(release) {
    showTranslations(translations, release.translations || []);
    const metadata = release.metadata || {};
    const facts = factList([
      ["Developer", release.developer || game.developer], ["Publisher", release.publisher || game.publisher],
      ["Genre", metadata.genres?.join(" · ") || release.genre], ["Players", release.players],
      ["Controls", discRelease(release) || classicCartridge ? release.accessories : renderInputs(metadata)],
      ["Required hardware", release.requiredAccessories?.join(" · ")],
      ["Memory card", release.memoryCard], ["ESRB", release.rating],
    ], {inline: true});
    const editionDescription = release.description ? renderDescription(release.description.text) : description;
    profile.replaceChildren(...[editionDescription, facts.childElementCount ? facts : null].filter(Boolean));
    const art = renderArt(release);
    const manual = release.manuals?.find(candidate => candidate.localUrl);
    if (manual) art.append(renderManualCover(manual));
    gallery.replaceChildren(art);
    gallery.hidden = !art.childElementCount;
    const albums = soundtracks.filter(album => album.releases.includes(release.key)).sort((first, second) =>
      Number(second.titleMatches.includes(release.key)) - Number(first.titleMatches.includes(release.key)));
    const sources = (game.soundtrackSources || []).filter(source => source.releases.includes(release.key));
    const current = [...albums.map(album => album.key), ...sources.map(source => source.url)];
    if (current.length === currentAlbums.length && current.every(key => currentAlbums.includes(key))) return;
    currentAlbums = current;
    pauseAudio(player);
    player.replaceChildren();
    soundtrack.hidden = !current.length;
    if (albums.length) renderSoundtracks(player, albums, {compact: true});
    if (sources.length && !albums.length) renderSoundtrackSources(player, sources);
    const bucket = {playstation2: "psf2", psp: "psp"}[platform];
    if (bucket && albums.length) {
      const pending = sources.filter(source => !albums.some(album => album.sourceUrl === source.url
        || (album.collection === "JoshW" && album.sourceName === `${bucket}${decodeURIComponent(new URL(source.url).pathname)}`)));
      if (pending.length) {
        const downloads = element("div");
        renderSoundtrackSources(downloads, pending);
        player.append(downloads);
      }
    }
  }

  const releases = editionCatalog
    ? editionDetails(game, soundtracks, gallery, soundtrack, player, profile)
    : renderReleaseTable(game, picker, hardwarePicker, `${gallery.id} ${soundtrack.id} ${translations.id}`, showRelease);
  if (editionCatalog) translations.hidden = true;
  const detail = document.querySelector("#snes-detail");
  detail.append(masthead, media, profile, releases, translations);
  title.textContent = game.title;
  title.classList.add("snes-game-title");
  masthead.prepend(title);
  pageHeading.hidden = true;
  detail.hidden = false;
  document.title = `${game.title} | ${catalogLabel} ${arcade ? "catalog" : "retail catalog"}`;
}

async function start() {
  document.title = `${catalogLabel} ${arcade ? "catalog" : "retail catalog"} | GameDB`;
  const key = params.get("game");
  const heading = document.querySelector("#snes-title");
  if (arcade) {
    document.body.classList.add("arcade-catalog");
    const brand = document.querySelector(".snes-brand");
    brand.href = "/#arcade";
    brand.setAttribute("aria-label", "GameDB arcade catalogs");
  } else if (computerLogo) {
    document.body.classList.add("computer-catalog");
    document.querySelector(".snes-brand").href = "/#computers";
    const archive = document.querySelector(".snes-archive");
    const systems = {
      amiga: "0ec24f3a4d72d432c66c1cd786d81a77", atarist: "7536daa3cd279e9ad0ac6e874b025d1d",
      x1: "1ecf9aa9a0bc4a66659c4967ff962578", x68000: "9a6eeb505517f4947ddcce28098962f6",
      atari8: "aecc294027daabf755d3d8c3465b3cca", c64: "32d19d029dc7c916bdb964285364caaf",
      exodos: "397dfc6c575423f52f701e9c7d4b190c", exowin9x: "1af52c10328e787e1ce584c7d085af09",
      exoscummvm: "cebd3e9ce2ff2cccd6d413f745a1c698",
      pc98: "48bc0d9055ce3a635f34c59f65294e5f", ibmpc: "644bc48c4e455d7379b4f5f44e02e18a",
    };
    archive.href = "/archive?system=" + (computerRoster?.archive || systems[platform]);
    archive.textContent = platform === "ibmpc" ? "IBM PC V1" : `${platform === "pc98" ? "PC-9801" : platform === "zx81" ? "ZX80" : catalogLabel} V1`;
    const variants = {
      zx81: [["ZX81", "bee2eb0c5850191b6267d359787661d9"]],
      msx: [["MSX2", "7793d4773a67bce9566282adba759799"], ["MSX2+", "acf939e8a63af7f47472e85033cc3447"],
        ["MSX turbo R", "8b100de2104482893b061d142df2825e"]],
    };
    for (const [label, system] of variants[platform]?.slice().reverse() || []) {
      const other = element("a", label + " V1");
      other.href = "/archive?system=" + system;
      archive.after(other);
    }
    if (exoCatalog && platform !== "ibmpc") {
      const pc = element("a", "IBM PC · eXo");
      pc.href = "/catalog/ibmpc";
      archive.before(pc);
    }
    if (platform === "pc98") {
      const second = element("a", "PC-9821 V1");
      second.href = "/archive?system=e0592bfa9a1697f14011fc7af33bf5ab";
      archive.after(second);
    }
  }
  heading.textContent = catalogLabel;
  if (!key && !arcade) {
    const plate = element("span", "", "snes-platform-logo");
    plate.dataset.platform = platform;
    const logo = element("img");
    logo.alt = catalogLabel;
    logo.addEventListener("error", () => { heading.textContent = catalogLabel; }, {once: true});
    const filename = platform === "odyssey2" ? "odyssey2-wordmark" : platform;
    logo.src = computerLogo ? `/system-icons/computer-logo-${computerLogo}.png?v=2` : `/system-icons/retail-logo-${filename}.png?v=2`;
    if (["copera", "myvision", "picno"].includes(platform)) {
      const crop = element("span", "", "system-logo-crop");
      crop.dataset.platform = platform;
      crop.append(logo);
      plate.append(crop);
    } else {
      plate.append(logo);
    }
    if (platform === "zx81") {
      const partner = element("img");
      logo.alt = "ZX80";
      partner.alt = "ZX81";
      partner.src = "/system-icons/computer-logo-sinclair-zx81.png";
      plate.append(partner);
    }
    heading.replaceChildren(plate);
  }
  document.querySelector("#snes-back").textContent = `← ${catalogLabel} catalog`;
  try {
    const query = new URLSearchParams(key ? {game: key} : {view: "browse"});
    const response = await fetch(`${catalogApi}?${query}`);
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || `Could not load the ${catalogLabel} retail catalog.`);
    const source = document.querySelector("#snes-source-link");
    source.href = payload.source.url;
    if (arcade) document.querySelector(".snes-archive").href = source.href;
    source.textContent = payload.source.name;
    const license = document.querySelector("#snes-source-license");
    license.hidden = !payload.source.license;
    if (payload.source.license) license.href = payload.source.license;
    const addonCredits = document.querySelector("#snes-addon-sources");
    const credited = new Set([payload.source.name]);
    if (platform === "x1") {
      addonCredits.append(" · ", newTabLink("MAME tapes", "https://github.com/mamedev/mame/blob/mame0285/hash/x1_cass.xml"));
    }
    if (platform === "x68000") addonCredits.append(" · ", newTabLink("GSDB", "https://gsdb.f5.si/index.php?cat=x68k"));
    if (computerRoster && !credited.has("MAME")) {
      addonCredits.append(" · ", newTabLink("MAME", "https://github.com/mamedev/mame/tree/mame0285/hash"));
    }
    if (computerLogo && !exoCatalog && !computerRoster) addonCredits.append(" · ", newTabLink("LaunchBox", "https://gamesdb.launchbox-app.com/"));
    for (const item of payload.releaseSources || []) {
      if (credited.has(item.name)) continue;
      addonCredits.append(" · ", newTabLink(item.name, item.url));
      credited.add(item.name);
    }
    for (const [hardware, credit] of Object.entries(payload.addonSources || {})) {
      addonCredits.append(" · ", newTabLink(`${hardwareNames[hardware]} release list`, credit.url));
      if (credit.license) addonCredits.append(" ", newTabLink("CC BY-SA 4.0", credit.license));
    }
    document.querySelector("#snes-source").hidden = false;
    if (key) {
      renderDetail(payload.game, payload.soundtracks || []);
      return;
    }
    games = payload.games.map(game => ({
      ...game, genres: game.genres || [], searchText: searchKey([game.title, ...game.aliases.map(alias => alias.title),
        ...(computerLogo ? [game.title.replace(/^(.+?)(?:, | \()(The|An|A)\)?$/i, "$2 $1")] : []),
        ...(game.sourceGenres || []), ...(game.credits || []), ...(game.addonReleases || []).flatMap(r => r.titles), ...game.releases.flatMap(release => [...release.titles, ...(release.archiveTitles || []),
          ...(computerLogo ? [release.publisher, ...(release.translationTitles || []).flatMap(
            name => [name, name.replaceAll(".", "")])] : []),
          ...(release.productCodes || [])])].join(" ")),
    }));
    search.value = params.get("q") || "";
    if (arcade) arcadeFilters(payload.summary);
    if (computerLogo) {
      search.placeholder = platform === "atarist" ? "Search titles, credits or subgenres" : "Search titles or credits";
      for (const market of Object.keys(payload.summary.markets).sort()) regionSelect.add(new Option(market, market));
      regionSelect.hidden = regionSelect.options.length < 3;
      originSelect.hidden = !games.some(game => game.arcadePort);
      if (platform === "cpc") {
        for (const format of ["ay", "ym"]) {
          if (games.some(game => game.musicFormats.includes(format))) {
            mediaSelect.add(new Option(`${format.toUpperCase()} files`, format));
          }
        }
      }
      if (platform === "amiga") {
        for (const chipset of ["OCS", "ECS", "AGA"]) hardwareSelect.add(new Option(chipset, chipset));
        hardwareSelect.hidden = false;
        mediaSelect.add(new Option("MOD files", "mod"));
        if (games.some(game => game.musicFormats.includes("dw"))) mediaSelect.add(new Option("DW files", "dw"));
      } else if (platform === "x1" || platform === "zx81" || platform === "msx") {
        hardwareSelect.options[0].text = "All models";
        for (const model of [...new Set(games.flatMap(g => g.hardware))].sort()) {
          hardwareSelect.add(new Option(model, model));
        }
        hardwareSelect.hidden = hardwareSelect.options.length < 3;
      } else if (computerFormats || exoCatalog) {
        hardwareSelect.options[0].text = computerFormats ? "All formats" : "All editions";
        hardwareSelect.setAttribute("aria-label", computerFormats ? "Release format" : "Collection or environment");
        if (exoCatalog) {
          const collections = element("optgroup");
          collections.label = "eXo collections";
          for (const name of [...new Set(games.flatMap(g => g.collections))].sort()) {
            collections.append(new Option(name, "exo-" + name));
          }
          hardwareSelect.append(collections);
          const environments = element("optgroup");
          environments.label = "Environments";
          hardwareSelect.append(environments);
          mediaSelect.querySelector('option[value="scans"]').text = "With box art";
        }
        for (const medium of [...new Set(games.flatMap(g => g.hardware))].sort()) {
          (hardwareSelect.querySelector("optgroup:last-child") || hardwareSelect).append(new Option(medium, medium));
        }
        hardwareSelect.hidden = exoCatalog && hardwareSelect.options.length <= 3;
      }
      if (payload.summary.addons) mediaSelect.add(new Option("With add-ons", "addons"));
      if (payload.summary.translations) {
        const group = element("optgroup");
        group.label = "English translations";
        group.append(new Option("Main collection", "english"), new Option("AI translations", "ai"),
          new Option("Incomplete translations", "incomplete"));
        mediaSelect.append(group);
      }
      if (payload.summary.diskImages) {
        const group = element("optgroup");
        group.label = includesTapes ? "Media files" : "Disk images";
        const types = new Set(games.flatMap(g => g.releases.flatMap(r => r.diskFormats || [])));
        const formats = Object.fromEntries([...types].sort().map(fmt => [fmt.toLowerCase(), fmt + " images"]));
        if (platform === "atarist" || platform === "pc8001") formats.menu = "Menu disks";
        if (games.some(g => g.releases.some(r => r.diskStatus === "partial"))) formats.partial = "Unconfirmed sets";
        for (const [value, label] of Object.entries({disks: includesTapes ? "With media files" : "With disks",
          ...formats, nodisks: "No complete set"})) {
          group.append(new Option(label, value));
        }
        mediaSelect.append(group);
      }
      if (!payload.summary.gamesWithMusic) mediaSelect.querySelector('option[value="music"]').remove();
      if (!payload.summary.gamesWithMultipleSubtunes) mediaSelect.querySelector('option[value="multi"]').remove();
      mediaSelect.hidden = false;
      for (const [select, name] of [[hardwareSelect, "hardware"], [regionSelect, "region"],
        [mediaSelect, "media"], [originSelect, "origin"]]) {
        select.value = select === originSelect && select.hidden ? "" : params.get(name) || "";
        if (select.selectedIndex < 0) select.value = "";
      }
    }
    if (optical) search.placeholder = "Search by title or serial";
    if (neoGeo) search.placeholder = "Search by title, cartridge number, or set";
    if (pcEngine || classicCartridge || handheld) search.placeholder = "Search by title or product code";
    const addons = Object.keys(payload.addonSources || {});
    if (addons.length) {
      const hardware = [...(neoGeo ? ["mvs", "aes"] : [platform]), ...addons];
      for (const key of hardware) hardwareSelect.add(new Option(hardwareNames[key], key));
      hardwareSelect.value = hardware.includes(params.get("hardware")) ? params.get("hardware") : "";
      hardwareSelect.hidden = false;
    }
    if (playStation && games.some(game => game.releases.some(r => r.market !== "NA"))) {
      const markets = new Set(games.flatMap(game => game.releases.map(r => r.market)));
      for (const market of ["JP", "NA", "PAL", "AS", "KR", "CA"]) {
        if (markets.has(market)) regionSelect.add(new Option(marketNames[market], market));
      }
      if (markets.has("JP")) {
        regionSelect.add(new Option("Japan · no US/PAL link", "JP-unlinked"));
        regionSelect.add(new Option("Japan · English tag", "JP-en"));
      }
      if (markets.has("PAL")) regionSelect.add(new Option("PAL · no other region linked", "PAL-unlinked"));
      regionSelect.value = params.get("region") || "";
      if (regionSelect.selectedIndex < 0) regionSelect.value = "";
      regionSelect.hidden = false;
    }
    const genres = [...new Set(games.flatMap(game => game.genres))].sort((a, b) => a.localeCompare(b));
    if (platform === "atari8") genres.unshift("Exclude education", "All education");
    if (platform === "atarist") {
      genres.unshift("Exclude education");
      // Keep old, more specific bookmarks exact without filling the whole menu with subgenres.
      const saved = params.get("genre");
      if (saved && !genres.includes(saved) && games.some(game => game.sourceGenres?.includes(saved))) {
        genres.push(saved);
      }
    }
    for (const genre of genres) genreSelect.add(new Option(genre, genre));
    genreSelect.disabled = !genres.length;
    genreSelect.value = genres.includes(params.get("genre")) ? params.get("genre") : "";
    const hasTranslations = games.some(game => game.releases.some(release => release.hasTranslations));
    translationFilter.closest("label").hidden = !hasTranslations;
    translationFilter.checked = hasTranslations && params.get("translated") === "1";
    function updateFilters() {
      pageAnchor = 0;
      renderBrowse();
    }
    search.addEventListener("input", updateFilters);
    hardwareSelect.addEventListener("change", updateFilters);
    regionSelect.addEventListener("change", updateFilters);
    mediaSelect.addEventListener("change", updateFilters);
    originSelect.addEventListener("change", updateFilters);
    genreSelect.addEventListener("change", updateFilters);
    translationFilter.addEventListener("change", updateFilters);
    for (const pager of pagers) {
      pager.addEventListener("click", event => {
        const control = event.target.closest("[data-page-step], [data-page]");
        if (!control || control.disabled || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        const target = control.dataset.page ? Number(control.dataset.page) : page + Number(control.dataset.pageStep);
        event.preventDefault();
        if (target === page) return;
        pageAnchor = (target - 1) * pageSize;
        renderBrowse();
        if (!browseControls.contains(pager)) resultCount.focus({preventScroll: true});
        window.scrollTo(0, 0);
      });
    }
    browseControls.hidden = false;
    view.hidden = false;
    sizeBrowsePage();
    new ResizeObserver(sizeBrowsePage).observe(list);
    status.hidden = true;
  } catch (error) {
    status.textContent = error.message;
  } finally {
    heading.hidden = false;
  }
}

start();
