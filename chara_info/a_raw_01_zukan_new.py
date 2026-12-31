"""図鑑からキャラを取得する。

差分取得（定期実行）:
  図鑑一覧は新しいキャラが先頭に並ぶため、先頭から読み進め、
  scraped_chara_link.csv に既にいるキャラが出てきた時点で取得を止める。
  新規キャラは CSV の先頭に追加し、アイコン・raw html・json を作成する。
全件取得（--all）:
  1. 図鑑一覧を全ページ取得して scraped_chara_link.csv を作り直す（既存の rarity は引き継ぐ）
  2. アイコン・詳細ページ（raw_chara_html）を取得する。既存ファイルは --overwrite 指定時のみ取り直す
  3. raw_chara_html を全件 raw_chara_json に変換する

実行:
  python chara_info/a_raw_01_zukan_new.py [--dry-run]
  python chara_info/a_raw_01_zukan_new.py --all [--overwrite]
"""

from __future__ import annotations

import argparse
import sys

import a_raw_00_zukan_lib as zs


def fetch_all(overwrite: bool) -> None:
    session = zs.create_session()
    old_rarity = {zs.get_character_cd(r["chara_info_url"]): r.get("rarity", "") for r in zs.read_records()}
    records = list(zs.iter_list_records(session))
    for record in records:
        record["rarity"] = old_rarity.get(zs.get_character_cd(record["chara_info_url"]), "")
    zs.write_records(records)
    print(f"一覧: {len(records)}件を {zs.CSV_PATH} に保存")
    zs.fetch_details(session, records, overwrite=overwrite)
    raw_paths = sorted(zs.RAW_HTML_DIR.glob("raw_*.html"))
    saved, failed = zs.convert_raw_html_to_json(raw_paths, records)
    print(f"JSON変換: 保存={saved}, 失敗={failed}")


def main() -> None:
    parser = argparse.ArgumentParser(description="図鑑からキャラを取得します（指定なしは新規キャラのみ）。")
    parser.add_argument("--dry-run", action="store_true", help="新規キャラの一覧表示のみ（保存しない）")
    parser.add_argument("--all", action="store_true", help="図鑑を全件取得する")
    parser.add_argument("--overwrite", action="store_true", help="--all のとき既存のアイコン・raw html も取り直す")
    args = parser.parse_args()
    if args.all:
        fetch_all(args.overwrite)
        return

    existing = zs.read_records()
    if not existing:
        print(f"{zs.CSV_PATH} がありません。先に --all で全件取得してください。")
        return
    known_cds = {zs.get_character_cd(r["chara_info_url"]) for r in existing}

    session = zs.create_session()
    new_records = []
    reached_known = False
    for record in zs.iter_list_records(session):
        if zs.get_character_cd(record["chara_info_url"]) in known_cds:
            print(f"既存キャラに到達したため停止: {record['display_name']}")
            reached_known = True
            break
        new_records.append(record)
    if not reached_known:
        # 一覧が読めない・既存キャラが1体も見つからない＝サイトの仕様変更の可能性（GitHub Actions を失敗させる）
        sys.exit(f"異常: 図鑑一覧から既存キャラが見つかりません（読めた件数 {len(new_records)}）。サイトの構造変更を確認してください")

    print(f"新規キャラ: {len(new_records)}件")
    for record in new_records:
        print(f"  {record['display_name']}")
    if not new_records or args.dry_run:
        return

    all_records = new_records + existing
    zs.write_records(all_records)
    print(f"{zs.CSV_PATH} の先頭に追加")

    raw_paths = zs.fetch_details(session, new_records)
    saved, failed = zs.convert_raw_html_to_json(raw_paths, all_records)
    print(f"JSON変換: 保存={saved}, 失敗={failed}")


if __name__ == "__main__":
    main()
