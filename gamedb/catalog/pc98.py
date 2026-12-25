"""Price-backed Japanese PC-9801 and PC-9821 game records."""

import csv
import re
from collections import defaultdict

from gamedb.config import PROJECT_ROOT

from .computer_releases import Roster, clean, keys, name_key, unique, values

ALIASES = PROJECT_ROOT / "reference/pc98_software_aliases.csv"
GENRE = {
    "アドベンチャー": "Adventure", "ADV": "Adventure", "シミュレーション": "Simulation",
    "RPG": "Role-playing", "3DRPG": "3D role-playing", "パズル": "Puzzle", "麻雀": "Mahjong",
    "テーブル": "Tabletop", "アクション": "Action", "アクションRPG": "Action RPG",
    "フライトシミュレーション": "Flight simulation", "クイズ": "Quiz", "囲碁": "Go", "将棋": "Shogi",
    "シミュレーションRPG": "Tactical RPG", "育成": "Life simulation", "野球シミュレーション": "Baseball",
    "ゴルフ": "Golf", "シューティング": "Shooter", "BOR": "Board game", "レース": "Racing", "KAKU": "Fighting",
    "3Dシューティング": "3D shooter", "競馬シミュレーション": "Horse racing", "3DACT": "3D action",
    "花札": "Hanafuda", "パチンコ": "Pachinko", "ピンボール": "Pinball", "ブロック崩し": "Brick breaker",
    "チェス": "Chess", "詰碁": "Go problems", "パチスロ": "Slots", "テニス": "Tennis", "野球": "Baseball",
    "サッカーSLG": "Football", "アクションパズル": "Action puzzle", "釣り": "Fishing", "スポーツ": "Sports",
    "3DARPG": "3D action RPG", "ビンゴ": "Bingo", "ボクシング": "Boxing", "サッカー": "Football",
    "ドッジボール": "Dodgeball", "3DKAKU": "3D fighting", "競輪SLG": "Cycling",
    "パチンコシミュレーション": "Pachinko", "相撲": "Sumo",
}
EXTRA = re.compile(r"体験版|ヒントディスク|プラスキット|^LOGIN DISK|デモ版|マップ集|追加シナリオ|新データ版", re.IGNORECASE)
VERSION = re.compile(
    r"(?:\s+(?:初回版|キャンペーン版|16色版|256色版|リニューアル|HD専用版|TAKERU版)|\s*NOTE(?:専用版|版)?)$",
    re.IGNORECASE,
)
# Reviewed GSDB links for releases whose names or publishing labels changed.
REISSUES = {
    "26413": "26383", "27217": "25386", "27011": "27010", "27013": "27010",
    "26920": "26588", "27117": "26588", "27463": "26588", "27592": "26588", "27677": "26588",
    "27199": "26152", "27272": "26878",
    "26741": "24644", "27060": "24602", "27061": "25225", "27062": "24667",
    "25336": "25284", "25133": "25109", "25170": "25109", "26996": "26983",
    "26423": "25362", "27188": "26579", "25072": "24388", "26040": "25418",
    "26514": "24881", "26661": "25709", "26760": "26255", "26141": "25383",
    "27348": "27160", "26816": "26785", "25663": "25124", "25664": "25124",
    "25375": "25076", "26700": "26209", "26259": "25590", "27196": "26637",
}
DISPLAY = {
    "26902": "DOOM", "27269": "DOOM II", "26344": "Collector D Bangaihen",
    "26588": "The Legend of Heroes III: Shiroki Majo", "27522": "The Legend of Heroes IV: Akai Shizuku",
    "25109": "Zan: Kagerou no Toki", "25124": "Harukanaru Augusta",
    "26579": "F-117A Nighthawk: Stealth Fighter 2.0",
}

# Paid standalone games filed under Other, Unclassified or a book imprint.
# Check the original title before accepting an exception to the category filter.
REVIEWED_GAMES = {
    "25191": ("ベロンチョ身体検査 ～女子高校編～", "Belloncho Body Inspection", "Adventure"),
    "25638": ("クムドールの剣 マスター ザ ブラインドタッチ", "The Sword of Kumdor", "Typing RPG"),
    "25820": ("メックウォーリアー", "MechWarrior", "Simulation"),
    "25956": ("LOGIN DISK＆BOOKシリーズ オホーツクに消ゆ98 パソコンゲームソフト北海道連鎖殺人事件 PC9800版",
              "Hokkaido Rensa Satsujin - Okhotsk ni Kiyu 98", "Adventure"),
    "26131": ("レーザースカッド ～宇宙海兵隊～", "Laser Squad", "Strategy"),
}


def listing_date(raw):
    # GSDB uses dashes for unknown month/day. Preserve the actual precision.
    m = re.fullmatch(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", raw.rstrip("-"))
    return m[0] if m else ""


def _mame_indexes(source):
    index = defaultdict(set)
    for k, item in source.items():
        if item["parent"] != k:
            continue
        for title in keys(item["jp"]):
            index[title].add(k)
    return index


def _credits(record):
    match = re.fullmatch(r"(.*?)\s*\(([^()]*)\)", record["pub"])
    return list(match.groups()) if match else [record["pub"]]


def _japanese_matches(rows, index, mame):
    labels = keys(r["pub"] for r in rows)
    years = {r["date"][:4] for r in rows}
    return [mame[k] for k in sorted(index.get(name_key(rows[0]["title"]), ()))
            if mame[k]["date"][:4] in years and (keys(_credits(mame[k])) & labels
                or any(r["date"].replace("-", "") == mame[k]["date"] and len(mame[k]["date"]) == 8
                       for r in rows))]


def _pc_name(name):
    if name.isupper() and len(name) > 5:
        return " ".join(word if len(word) < 3 or re.fullmatch("X?I+[VX]?|VI+|IV|VII|III|RPG|PC-98", word)
                        else word.capitalize() for word in name.split())
    return name


def _reviewed_paths(source, aliases):
    """Names checked individually against the Japanese title, day and company."""
    selected = {}
    with aliases.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            ident = row["record"]
            if ident not in source["gsdb"]:
                continue
            listing = source["gsdb"][ident]
            paths = [p for p in listing["suggestions"] if source["neoKobe"][p]["name"] == row["neo_kobe_title"]]
            if listing["title"] != row["title"] or len(paths) != 1 or ident in selected:
                raise ValueError(f"Check GSDB alias {ident}")
            selected[ident] = paths[0]
    return selected


def pc98_roster(source, boxes, aliases=ALIASES):
    result = Roster("pc98")
    groups = defaultdict(list)
    mame, folders = source["mame"], source["neoKobe"]
    reviewed = _reviewed_paths(source, aliases)
    index = _mame_indexes(mame)
    for k, r in source["gsdb"].items():
        if not k.isdecimal() or k != r["id"]:
            raise ValueError(f"Invalid GSDB number {k}")
        exception = REVIEWED_GAMES.get(k)
        if exception and r["title"] != exception[0]:
            raise ValueError(f"Check reviewed GSDB game {k}")
        if not exception and (r["genre"] not in GENRE or r["kind"] != "Game genre" or EXTRA.search(r["title"])):
            result.hold(k, r["title"], "Review category or non-standalone edition")
        elif not (r["price"] and r["price"] > 0 and listing_date(r["date"]) and clean(r["pub"])):
            result.hold(k, r["title"], "Missing price, year or publisher")
        else:
            parent = source["gsdb"].get(REISSUES.get(k), r)
            groups[name_key(VERSION.sub("", parent["title"])), name_key(parent["pub"])].append(r)

    for rows in groups.values():
        rows.sort(key=lambda r: (r["id"] in REISSUES or bool(VERSION.search(r["title"])), r["date"], r["id"]))
        first = rows[0]
        anchor = first["id"]
        primary = [r for r in rows if r["title"] == first["title"]]
        matches = _japanese_matches(primary, index, mame)
        local = unique(path for r in rows for path in [*r["folders"], reviewed.get(r["id"])]
                       if path and folders[path]["status"] in {"Price + day", "Price + label", "Check date lead"})
        preferred = unique(path for r in primary for path in [*r["folders"], reviewed.get(r["id"])] if path in local)
        folder = folders[preferred[0]] if len(preferred) == 1 else None
        native = first["title"]
        labels = [r["pub"] for r in rows]
        labels.extend(label for m in matches for label in _credits(m))
        display = REVIEWED_GAMES[anchor][1] if anchor in REVIEWED_GAMES else DISPLAY.get(anchor)
        names = unique([native, display, *(r["latin"] for r in primary), *(m["title"] for m in matches),
                        folder["name"] if folder else ""])
        box = boxes.match(names, {r["date"][:4] for r in primary}, labels)
        if anchor == "26344":  # Side story with the same Latin index title as Collector D.
            box = None
        hint = boxes.rows[box] if box else {}
        # A local set can suggest a Latin name, never a publisher or on-sale date.
        title = display or (folder["name"] if folder else hint.get("Name") or
                                        next((m["title"] for m in matches), "") or _pc_name(first["latin"]) or native)
        names.extend([hint.get("Name", ""), *(r[k] for r in rows for k in ("kana", "title", "latin"))])
        names.extend(folders[path]["name"] for path in local)
        publisher = next((p[1] for m in matches if len(p := _credits(m)) == 2), first["pub"])
        editions = []
        for r in rows:
            date = listing_date(r["date"])
            price = f'¥{r["price"]:,}'
            issuer = publisher if r["pub"] == first["pub"] else r["pub"]
            genre = REVIEWED_GAMES[r["id"]][2] if r["id"] in REVIEWED_GAMES else GENRE[r["genre"]]
            fields = values(Title=r["title"], Reading=r["kana"], Latin_title=r["latin"], Country="Japan",
                            Release_date=date, List_price=price, Publisher=unique([issuer, r["pub"]]),
                            Developer=hint.get("Developer"), Genre=genre, Code=r.get("serial"))
            editions.append({"record": r["id"], "title": r["title"], "year": date[:4],
                             "url": "https://gsdb.f5.si/index.php?id=" + r["id"],
                             "label": " · ".join(["Japan", date, price, r["title"]]),
                             "publisher": issuer, "markets": ["Japan"], "fields": fields, "artwork": []})
        result.add(anchor, title, names, editions, box=box, local=local if folder else None)
    return result.report()
