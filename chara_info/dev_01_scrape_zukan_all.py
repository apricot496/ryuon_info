"""図鑑を全件取得する。

1. 図鑑一覧を全ページ取得して scraped_chara_link.csv を作り直す（既存の rarity は引き継ぐ）
2. アイコン・詳細ページ（raw_chara_html）を取得する。既存ファイルは --overwrite 指定時のみ取り直す
3. raw_chara_html を全件 raw_chara_json に変換する

実行: python chara_info/dev_01_scrape_zukan_all.py [--overwrite]
"""

from __future__ import annotations

import argparse

import dev_01_zukan_scraper as zs


def main() -> None:
    parser = argparse.ArgumentParser(description="図鑑を全件取得します。")
    parser.add_argument("--overwrite", action="store_true", help="既存のアイコン・raw html も取り直す")
    args = parser.parse_args()

    session = zs.create_session()
    old_rarity = {
        zs.get_character_cd(r["chara_info_url"]): r.get("rarity", "") for r in zs.read_records()
    }

    records = list(zs.iter_list_records(session))
    for record in records:
        record["rarity"] = old_rarity.get(zs.get_character_cd(record["chara_info_url"]), "")
    zs.write_records(records)
    print(f"一覧: {len(records)}件を {zs.CSV_PATH} に保存")

    zs.fetch_details(session, records, overwrite=args.overwrite)

    raw_paths = sorted(zs.RAW_HTML_DIR.glob("raw_*.html"))
    saved, failed = zs.convert_raw_html_to_json(raw_paths, records)
    print(f"JSON変換: 保存={saved}, 失敗={failed}")


if __name__ == "__main__":
    main()
