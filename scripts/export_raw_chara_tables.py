from __future__ import annotations

import argparse
import csv
import re
import time
from pathlib import Path
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_INPUT = PROJECT_ROOT / "chara_info" / "scraped_chara_link.csv"
DEFAULT_OUTPUT = PROJECT_ROOT / "chara_info" / "raw_chara_html"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept-Language": "ja-JP,ja;q=0.9,en;q=0.8",
}


def safe_filename(text: str) -> str:
    """Replace characters that cannot be used in Windows filenames."""
    text = text.replace("\xa0", "")
    replacements = {
        "/": "／",
        "\\": "￥",
        "<": "＜",
        ">": "＞",
        "?": "？",
        "*": "＊",
        '"': "”",
        ":": "：",
        "|": "｜",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    text = re.sub(r"[\x00-\x1f]", "", text)
    return text.strip(" .")


def get_character_hash(url: str) -> str:
    path = urlparse(url).path.rstrip("/")
    return Path(path).name or "unknown"


def raw_filename(row: dict[str, str]) -> str:
    character_hash = get_character_hash(row["chara_info_url"])
    display_name = row["display_name"].strip()

    if not display_name:
        display_name = row["character_name"].strip()

    return safe_filename(f"raw_{character_hash}_{display_name}.html")


def fetch_tables(session: requests.Session, chara_info_url: str) -> list[str]:
    response = session.get(chara_info_url, timeout=30)
    response.raise_for_status()
    response.encoding = "utf-8"

    soup = BeautifulSoup(response.text, "html.parser")
    return [str(table) for table in soup.find_all("table")]


def build_raw_html(character_hash: str, display_name: str, tables: list[str]) -> str:
    table_html = "\n\n".join(tables)
    return (
        "<!doctype html>\n"
        '<html lang="ja">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        f"<title>{character_hash} {display_name}</title>\n"
        "</head>\n"
        '<body>\n'
        f'<div class="raw-chara" data-character-id="{character_hash}">\n'
        f"{table_html}\n"
        "</div>\n"
        "</body>\n"
        "</html>\n"
    )


def read_rows(input_csv: Path) -> list[dict[str, str]]:
    with input_csv.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="キャラクター詳細ページのtable要素をraw HTMLとして保存します。"
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--limit", type=int, default=0, help="先頭から処理する件数（0は全件）")
    parser.add_argument("--delay", type=float, default=0.3, help="リクエスト間隔（秒）")
    parser.add_argument("--overwrite", action="store_true", help="既存ファイルを上書き")
    args = parser.parse_args()

    rows = read_rows(args.input)
    if args.limit > 0:
        rows = rows[: args.limit]

    args.output.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    session.headers.update(HEADERS)

    saved = 0
    skipped = 0
    failed = 0

    for index, row in enumerate(rows, start=1):
        chara_info_url = (row.get("chara_info_url") or "").strip()
        display_name = (row.get("display_name") or "").strip()

        if not chara_info_url:
            print(f"[{index}/{len(rows)}] URLなしをスキップ")
            skipped += 1
            continue

        output_path = args.output / raw_filename(row)
        if output_path.exists() and not args.overwrite:
            print(f"[{index}/{len(rows)}] 既存: {output_path.name}")
            skipped += 1
            continue

        try:
            tables = fetch_tables(session, chara_info_url)
            if not tables:
                print(f"[{index}/{len(rows)}] tableなし: {display_name}")
                skipped += 1
                continue

            character_hash = get_character_hash(chara_info_url)
            raw_html = build_raw_html(character_hash, display_name, tables)
            output_path.write_text(raw_html, encoding="utf-8")

            print(f"[{index}/{len(rows)}] 保存: {output_path.name} ({len(tables)} tables)")
            saved += 1
        except requests.RequestException as exc:
            print(f"[{index}/{len(rows)}] 取得失敗: {chara_info_url} ({exc})")
            failed += 1

        if args.delay:
            time.sleep(args.delay)

    print(f"完了: 保存={saved}, スキップ={skipped}, 失敗={failed}")


if __name__ == "__main__":
    main()
