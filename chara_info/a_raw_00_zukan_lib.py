"""龍が如く ONLINE キャラクター図鑑のスクレイピング共通処理。

tools/notebooks/scraping_zukan.ipynb の処理をまとめたもの。
a_raw_01_zukan_new.py（新規・全件取得）と a_raw_03_refetch_updated.py（更新キャラの取り直し）から使う。

出力:
    scraped_chara_link.csv   キャラ一覧（図鑑の並び順。rarity 列は b_master_01_rarity.py が埋める）
    icon_imgs/               アイコン画像
    raw_chara_html/          キャラ詳細ページの table 部分
    raw_chara_json/          raw_chara_html を JSON に変換したもの
"""

from __future__ import annotations

import csv
import json
import re
import time
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

CHARA_DIR = Path(__file__).resolve().parent
CSV_PATH = CHARA_DIR / "scraped_chara_link.csv"
ICON_DIR = CHARA_DIR / "icon_imgs"
RAW_HTML_DIR = CHARA_DIR / "raw_chara_html"
RAW_JSON_DIR = CHARA_DIR / "raw_chara_json"

BASE_URL = "https://ryu.sega-online.jp/special/character/"
SEARCH_URL = urljoin(BASE_URL, "search/")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept-Language": "ja-JP,ja;q=0.9,en;q=0.8",
}
SLEEP_SEC = 0.3

CSV_FIELDNAMES = [
    "character_name",
    "epithet",
    "display_name",
    "chara_info_url",
    "image_url",
    "image_filename",
    "rarity",
]


def create_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(HEADERS)
    return session


def safe_filename(text: str) -> str:
    """Windowsで使えない文字を全角または記号へ置換する。"""
    text = text.replace("\xa0", "")
    replacements = {
        "/": "／", "\\": "￥", "<": "＜", ">": "＞",
        "?": "？", "*": "＊", '"': "”", ":": "：", "|": "｜",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    text = re.sub(r"[\x00-\x1f]", "", text)
    return text.strip(" .")


def get_character_cd(chara_info_url: str) -> str:
    path = urlparse(chara_info_url).path.rstrip("/")
    return Path(path).name or "unknown"


# ---------------------------------------------------------------- 一覧ページ


def parse_list_item(li) -> dict[str, str] | None:
    a = li.select_one("a")
    img = li.select_one("img.characterIcon")
    strong = li.select_one("strong")
    if not a or not img or not strong:
        return None

    character_name = strong.get_text("", strip=True).replace("\xa0", "").strip()

    epithet = ""
    previous = strong.previous_sibling
    if isinstance(previous, str):
        epithet = previous.strip().replace("\xa0", "").strip()

    chara_info_url = urljoin(BASE_URL, a["href"])
    image_url = urljoin(BASE_URL, img["src"])
    display_name = f"[{epithet}]_{character_name}" if epithet else character_name
    image_filename = safe_filename(f"{Path(image_url).stem}_{display_name}.png")

    return {
        "character_name": character_name,
        "epithet": epithet,
        "display_name": display_name,
        "chara_info_url": chara_info_url,
        "image_url": image_url,
        "image_filename": image_filename,
        "rarity": "",
    }


def iter_list_records(session: requests.Session) -> Iterator[dict[str, str]]:
    """図鑑一覧を先頭ページから順に1件ずつ返す（図鑑の並び順＝新しいキャラが先頭）。"""
    page = 1
    while True:
        response = session.post(SEARCH_URL, data={"page": page}, timeout=30)
        response.raise_for_status()
        response.encoding = "utf-8"
        soup = BeautifulSoup(response.text, "html.parser")

        items = soup.select("ul.character li")
        if not items:
            print(f"{page}ページ目にキャラクターがありません")
            return

        print(f"{page}ページ目: {len(items)}件")
        for li in items:
            record = parse_list_item(li)
            if record:
                yield record

        if not soup.select_one("ul.pager li.pager__next a"):
            return
        page += 1
        time.sleep(SLEEP_SEC)


# ---------------------------------------------------------------- アイコン・詳細ページ


def download_icon(session: requests.Session, record: dict[str, str], overwrite: bool = False) -> bool:
    ICON_DIR.mkdir(parents=True, exist_ok=True)
    path = ICON_DIR / record["image_filename"]
    if path.exists() and not overwrite:
        return False
    response = session.get(record["image_url"], timeout=30)
    response.raise_for_status()
    path.write_bytes(response.content)
    time.sleep(SLEEP_SEC)
    return True


def raw_html_path(record: dict[str, str]) -> Path:
    character_cd = get_character_cd(record["chara_info_url"])
    display_name = record.get("display_name") or record.get("character_name", "")
    return RAW_HTML_DIR / safe_filename(f"raw_{character_cd}_{display_name}.html")


def download_raw_html(session: requests.Session, record: dict[str, str], overwrite: bool = False) -> Path | None:
    """キャラ詳細ページの table 部分を raw_chara_html/ に保存する。保存しなかった場合は None。"""
    RAW_HTML_DIR.mkdir(parents=True, exist_ok=True)
    output_path = raw_html_path(record)
    if output_path.exists() and not overwrite:
        return None

    response = session.get(record["chara_info_url"], timeout=30)
    response.raise_for_status()
    response.encoding = "utf-8"
    time.sleep(SLEEP_SEC)

    tables = BeautifulSoup(response.text, "html.parser").find_all("table")
    if not tables:
        print(f"tableなし: {record['display_name']}")
        return None

    character_cd = get_character_cd(record["chara_info_url"])
    table_html = "\n\n".join(str(table) for table in tables)
    output_path.write_text(
        "<!doctype html>\n"
        '<html lang="ja">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        f"<title>{safe_filename(record['display_name'])}</title>\n"
        "</head>\n"
        "<body>\n"
        f'<div class="raw-chara" data-character-id="{character_cd}">\n'
        f"{table_html}\n"
        "</div>\n"
        "</body>\n"
        "</html>\n",
        encoding="utf-8",
    )
    return output_path


def archive_raw(character_cd: str, stamp: str) -> list[tuple[Path, Path]]:
    """上書き前に、そのキャラの raw_chara_html / raw_chara_json を各フォルダの old/ に移す。

    old/ では元のファイル名の末尾に _<stamp>（例: _20261229）を付け、過去の版も残す。(移動元, 移動先) を返す。
    """
    moved = []
    for folder, ext in ((RAW_HTML_DIR, ".html"), (RAW_JSON_DIR, ".json")):
        old_dir = folder / "old"
        for path in folder.glob(f"raw_{character_cd}_*{ext}"):
            old_dir.mkdir(parents=True, exist_ok=True)
            dest = old_dir / f"{path.stem}_{stamp}{ext}"
            k = 2
            while dest.exists():
                dest = old_dir / f"{path.stem}_{stamp}_{k}{ext}"
                k += 1
            path.rename(dest)
            moved.append((path, dest))
    return moved


# ---------------------------------------------------------------- raw html → json


def parse_status(table) -> dict:
    status = {}
    for row in table.find_all("tr")[1:]:
        cells = row.find_all(["th", "td"])
        if len(cells) < 2:
            continue
        name = cells[0].get_text("", strip=True)
        value_text = cells[1].get_text("", strip=True)
        if not name:
            continue
        number = value_text.replace(",", "")
        status[name] = int(number) if number.isdigit() else value_text
    return status


def extract_int(text: str, patterns: list[str]) -> int | None:
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return int(match.group(1))
    return None


def extract_name(text: str) -> str:
    name = re.split(r"\s*Lv\.?.*?$", text, maxsplit=1)[0]
    name = re.split(r"\s*[（(]消費ゲージ", name, maxsplit=1)[0]
    name = re.split(r"\s*[（(]クールタイム", name, maxsplit=1)[0]
    return name.strip()


def parse_skill_table(table) -> dict:
    """テーブル2の1列目をキーとして、項目種別ごとにJSONを作成する。"""
    skills = {}
    for row in table.find_all("tr"):
        first = row.find("th")
        second = row.find("td")
        if not first or not second:
            continue

        key = first.get_text("", strip=True)
        if not key or key in {"スキル名", "スキル"}:
            continue

        name_tag = second.find("h5")
        effect_tag = second.find("p")
        full_name = name_tag.get_text("", strip=True) if name_tag else ""
        effect = effect_tag.get_text("", strip=True) if effect_tag else second.get_text("", strip=True)

        lv = extract_int(full_name, [r"Lv\.?(\d+)", r"レベル[:：]?\s*(\d+)"])
        cooldown = extract_int(full_name, [r"クールタイム[:：]\s*(\d+)"])
        consumption = extract_int(full_name, [r"消費ゲージ[:：]\s*(\d+)"])

        item = {"name": extract_name(full_name)}

        if "ヒートアクション" in key:
            if consumption is not None:
                item["消費ゲージ"] = consumption
            if cooldown is not None:
                item["クールタイム"] = cooldown
        elif "バトルスキル" in key:
            if cooldown is not None:
                item["クールタイム"] = cooldown
        elif "アビリティ" in key:
            if lv is not None:
                item["Lv"] = lv
        elif key.endswith("奥義"):
            # 奥義を2つ持つキャラは「奥義」の行が2つある（使えるのはどちらか一方）。2つ目は「奥義(2)」にする
            if key in skills:
                key = f"{key}(2)"
            if key.startswith("奥義"):  # 通常の奥義は効果文を持たない（奥義マスタで扱う）。絶技奥義は従来どおり効果文も残す
                skills[key] = item
                continue

        item["effect"] = effect
        skills[key] = item
    return skills


def parse_traits(table) -> list[str]:
    traits = []
    for td in table.find_all("td"):
        trait = td.get_text("", strip=True)
        if trait and trait not in {"ー", "-"}:
            traits.append(trait)
    return traits


def parse_filename(raw_path: Path) -> tuple[str, str, str]:
    match = re.match(r"^raw_([^_]+)_\[([^]]*)\]_(.+?)$", raw_path.stem)
    if match:
        return match.group(1), match.group(2), match.group(3)
    match = re.match(r"^raw_([^_]+)_(.+?)$", raw_path.stem)
    if match:
        return match.group(1), "", match.group(2)
    return "", "", ""


def parse_raw_html(raw_path: Path, character_rows: dict[str, dict[str, str]]) -> dict:
    soup = BeautifulSoup(raw_path.read_text(encoding="utf-8"), "html.parser")
    tables = soup.find_all("table")

    raw_container = soup.select_one(".raw-chara")
    character_cd = raw_container.get("data-character-id", "") if raw_container else ""
    filename_cd, sub_name_from_filename, name_from_filename = parse_filename(raw_path)
    if not character_cd:
        character_cd = filename_cd

    row = character_rows.get(character_cd, {})
    result = {
        "character_cd": character_cd,
        "character_name": row.get("character_name", name_from_filename),
        "sub_name": row.get("epithet") or sub_name_from_filename,
        "ステータス": parse_status(tables[0]) if tables else {},
    }
    if len(tables) > 1:
        result.update(parse_skill_table(tables[1]))
    # 特性は見出しが「特性」の表から読む（極みバトルスキルのゲージ条件の表が間に入ると、順番がずれるため）
    trait_table = next((t for t in tables if (th := t.find("th")) and th.get_text(strip=True) == "特性"), None)
    if trait_table is not None:
        result["特性"] = parse_traits(trait_table)
    return result


def convert_raw_html_to_json(raw_paths: list[Path], records: list[dict[str, str]]) -> tuple[int, int]:
    """raw_chara_html を raw_chara_json に変換する。(保存件数, 失敗件数) を返す。"""
    RAW_JSON_DIR.mkdir(parents=True, exist_ok=True)
    character_rows = {get_character_cd(r["chara_info_url"]): r for r in records}
    saved = failed = 0
    for raw_path in raw_paths:
        try:
            data = parse_raw_html(raw_path, character_rows)
            (RAW_JSON_DIR / f"{raw_path.stem}.json").write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            saved += 1
        except Exception as exc:  # 1件の失敗で全体を止めない
            print(f"JSON変換失敗: {raw_path.name} ({exc})")
            failed += 1
    return saved, failed


# ---------------------------------------------------------------- CSV


def read_records() -> list[dict[str, str]]:
    if not CSV_PATH.exists():
        return []
    with CSV_PATH.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_records(records: list[dict[str, str]]) -> None:
    with CSV_PATH.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        for record in records:
            writer.writerow({k: record.get(k, "") for k in CSV_FIELDNAMES})


def fetch_details(session: requests.Session, records: list[dict[str, str]], overwrite: bool = False) -> list[Path]:
    """各キャラのアイコンと詳細ページを取得し、保存した raw html のパスを返す。"""
    raw_paths = []
    failed = 0
    for index, record in enumerate(records, start=1):
        label = f"[{index}/{len(records)}] {record['display_name']}"
        try:
            icon_saved = download_icon(session, record, overwrite)
            raw_path = download_raw_html(session, record, overwrite)
        except requests.RequestException as exc:
            print(f"{label} 取得失敗 ({exc})")
            failed += 1
            continue
        if raw_path:
            raw_paths.append(raw_path)
        if icon_saved or raw_path:
            print(f"{label} 保存 (icon={'o' if icon_saved else '-'}, html={'o' if raw_path else '-'})")
    if failed:
        print(f"取得失敗: {failed}件")
    return raw_paths
