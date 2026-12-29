"""アップデート（性能調整など）が入ったキャラの詳細ページを取り直す（ローカルで手動実行）。

アップデートのお知らせは書き方が統一されていないため、対象キャラは人がキャラページの URL で指定する。

上書きする前に、対象キャラの raw_chara_html / raw_chara_json を各フォルダの old/ に移す
（ファイル名の末尾に _YYYYMMDD を付けて残す）。そのあと詳細ページを取得し JSON に変換する。
アイコンは取り直さない。

実行:
  python chara_info/dev_01_refetch_updated.py https://ryu.sega-online.jp/special/character/c0378283/
  python chara_info/dev_01_refetch_updated.py c0378283 cf44d671    # キャラコードでも可
  python chara_info/dev_01_refetch_updated.py --file targets.txt    # 1行1件（URL かキャラコード、# 以降は無視）
  python chara_info/dev_01_refetch_updated.py <URL> --dry-run       # 対象の確認のみ
実行後は git で変更をコミット・push する（Actions の定期実行とぶつからないよう、先に git pull）。
"""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import requests

import dev_01_zukan_scraper as zs


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("targets", nargs="*", help="キャラページの URL かキャラコード（例: c0378283）")
    parser.add_argument("--file", type=Path, help="URL かキャラコードを1行ずつ書いたファイル")
    parser.add_argument("--dry-run", action="store_true", help="対象の表示のみ（移動・取得しない）")
    args = parser.parse_args()

    items = list(args.targets)
    if args.file:
        for line in args.file.read_text(encoding="utf-8").splitlines():
            line = line.split("#")[0].strip()
            if line:
                items.append(line)
    if not items:
        parser.error("キャラページの URL かキャラコードを指定してください")
    # URL（.../special/character/<cd>/）ならキャラコードを取り出す
    cds = [zs.get_character_cd(x) if "/" in x else x for x in items]

    records = zs.read_records()
    by_cd = {zs.get_character_cd(r["chara_info_url"]): r for r in records}
    targets = []
    for cd in dict.fromkeys(cds):
        if cd in by_cd:
            targets.append((cd, by_cd[cd]))
        else:
            print(f"※ {cd}: scraped_chara_link.csv にありません（新規キャラなら dev_01_scrape_zukan_diff.py で取得）")
    print(f"取り直し対象: {len(targets)}件")
    for cd, r in targets:
        print(f"  {cd} {r['display_name']}")
    if not targets or args.dry_run:
        return

    stamp = date.today().strftime("%Y%m%d")
    session = zs.create_session()
    raw_paths = []
    for i, (cd, record) in enumerate(targets, start=1):
        moved = zs.archive_raw(cd, stamp)
        try:
            path = zs.download_raw_html(session, record, overwrite=True)
        except requests.RequestException as exc:
            print(f"[{i}/{len(targets)}] {record['display_name']} 取得失敗 ({exc})。old/ から戻します")
            for src, dest in moved:
                dest.rename(src)
            continue
        if path:
            raw_paths.append(path)
        print(f"[{i}/{len(targets)}] {record['display_name']} 取得（old/ に {len(moved)} ファイル退避）")

    saved, failed = zs.convert_raw_html_to_json(raw_paths, records)
    print(f"JSON変換: 保存={saved}, 失敗={failed}")


if __name__ == "__main__":
    main()
