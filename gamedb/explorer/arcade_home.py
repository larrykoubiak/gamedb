"""Render the published arcade groups without loading the game list on the home page."""

from pathlib import Path
from urllib.parse import urlencode

from gamedb.catalog.arcade import GENERATIONS, OTHER_MACHINES, technology_groups

LOGOS = {p.stem.removeprefix("arcade-logo-")
         for p in Path(__file__).with_name("assets").joinpath("system-icons").glob("arcade-logo-*.png")}

# Show a single recognizable platform on a shared card. Otherwise use the
# first board in the reviewed order from arcade_boards.csv.
FEATURED = {"atarivector", "atarijaguar", "cps2", "m92", "mcr", "namcos1", "namco22",
            "model2", "taitof3", "atomiswave"}
CAPTIONS = {
    "atari-modern": "MediaGX", "capcom-modern": "Medalusion", "cave-modern": "CAVE PC",
    "irem-modern": "M119", "midway-modern": "Quicksilver",
    "cinematronics": "Vector", "nmk": "16", "kaneko": "Super Nova",
    "psikyo": "SH-2", "seibu": "SPI",
}


def _url(**filters):
    return "/catalog/arcade?" + urlencode(filters)


def _board_mark(board):
    key = board["id"]
    if key == "sonyzn":
        return {"logos": ["zn1", "zn2"]}
    if f"wheel-{key}" in LOGOS:
        return {"logos": [f"wheel-{key}"]}
    if key in LOGOS:
        return {"logos": [key], "caption": CAPTIONS.get(key)}
    # CPU or storage is the best available identifier for unnamed hardware.
    label = board["label"]
    if key == f"{board['maker']}-{board['generation']}":
        label = board.get("example") or label
    caption = CAPTIONS.get(key, label)
    # A CPU name can recur in several rows. Pair it with its maker.
    logos = [board["maker"]] if caption in {"Z80", "68000", "M68EC020", "Hard drive"} and board["maker"] in LOGOS else []
    return {"logos": logos, "caption": caption}


def arcade_wordmarks(summary):
    """The matrix and the catalog header use the same representative board."""
    marks = {maker: {"logos": [maker]} for maker in summary["makers"] if maker in LOGOS}
    for board in summary["boards"]:
        marks[board["id"]] = _board_mark(board)
    for (maker, era), boards in technology_groups(summary["boards"]).items():
        board = next((b for b in boards if b["id"] in FEATURED), boards[0])
        key = board["id"]
        marks[f"{maker}:{era}"] = {**marks[key], "board": key, "label": board["label"]}
    return marks


def _group_card(page, boards, maker_name, era_name, mark):
    maker, era = boards[0]["maker"], boards[0]["generation"]
    count = sum(b["games"] for b in boards)
    title = f"{maker_name} · {era_name} · {count:,} {'title' if count == 1 else 'titles'}"
    names = [b["label"] if b["id"] != f"{maker}-{era}" else "Other boards" for b in boards]
    description = ", ".join(names) if len(names) > 1 else mark.get("caption") or mark["label"]
    card = page.new_tag("a", href=_url(maker=maker, generation=era), title=f"{title}\n{description}",
                        attrs={"class": "catalog-card arcade-group", "data-era": era,
                               "data-generation": era_name, "aria-label": f"{title} · {description}"})
    plate = page.new_tag("span", attrs={"class": "catalog-card-art arcade-art", "data-board": mark["board"]})
    for logo in mark["logos"]:
        plate.append(page.new_tag("img", src=f"/system-icons/arcade-logo-{logo}.png",
                                  alt=mark["label"], loading="lazy"))
    if mark.get("caption"):
        plate.append(page.new_tag("strong", string=mark["caption"]))
    card.append(plate)
    if len(boards) > 1:
        plate.append(page.new_tag("sup", string=f"+{len(boards) - 1}"))
    card.append(page.new_tag("small", string=f"{count:,}"))
    return card


def arcade_home(page, summary):
    section = page.select_one(".arcade-section")
    if section is None:
        return
    if not summary or not summary["boards"]:
        section.decompose()
        if jump := page.select_one('.home-jump[href="#arcade"]'):
            jump.decompose()
        return
    section.select_one(".catalog-count").string = f"{summary['games']:,} titles"
    groups = technology_groups(summary["boards"])
    marks = arcade_wordmarks(summary)
    machines = section.select_one(".arcade-machines")
    makers = {maker: summary["makers"][maker] for maker, _ in groups}
    eras = {era: label for era, label in GENERATIONS.items() if any((m, era) in groups for m in makers)}
    for era, label in eras.items():
        section.colgroup.append(page.new_tag("col"))
        cell = page.new_tag("th", scope="col", role="columnheader", attrs={"data-era": era})
        cell.append(page.new_tag("a", href=_url(generation=era), string=label))
        section.thead.tr.append(cell)
    if not makers:
        section.table.decompose()
    for maker, name in makers.items():
        row = page.new_tag("tr", role="row")
        heading = page.new_tag("th", scope="row", role="rowheader")
        heading.append(page.new_tag("a", href=_url(maker=maker), string=name))
        row.append(heading)
        for era, label in eras.items():
            cell = page.new_tag("td", role="cell", attrs={"data-era": era})
            if boards := groups.get((maker, era)):
                cell.append(_group_card(page, boards, name, label, marks[f"{maker}:{era}"]))
            row.append(cell)
        section.tbody.append(row)
    for maker in OTHER_MACHINES:
        count = sum(b["games"] for b in summary["boards"] if b["maker"] == maker)
        if count:
            machines.append(page.new_tag("a", href=_url(maker=maker), string=f"{summary['makers'][maker]} · {count:,}"))
    if any(b["generation"] == "unknown" for b in summary["boards"]):
        machines.append(page.new_tag("a", href=_url(generation="unknown"), string="Unclassified"))
