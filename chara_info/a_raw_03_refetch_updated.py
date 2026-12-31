"""アップデート（性能調整・特性追加・絶技開眼・不具合修正など）が入ったキャラの詳細ページを取り直す。

対象キャラ:
  --auto  refetch_queue.csv の status=pending（a_raw_02_news.py がニュースから追加。定期実行で使う）
  引数    キャラページの URL かキャラコード（手動）

上書きする前に、対象キャラの raw_chara_html / raw_chara_json を各フォルダの old/ に移す
（ファイル名の末尾に _YYYYMMDD を付けて残す）。そのあと詳細ページを取得し JSON に変換する。
取り直したページが前と同じなら old/ から戻す（変更が無いキャラは old/ に残さない）。
アイコンは取り直さない。

--auto の再試行: ニュースの公開とキャラページの更新がずれることがあるため、変化が無かったキャラは
翌日以降も取り直す（1日1回、MAX_ATTEMPTS 回まで）。変化があれば changed、回数を超えたら unchanged にする。

実行:
  python chara_info/a_raw_03_refetch_updated.py --auto                # 定期実行
  python chara_info/a_raw_03_refetch_updated.py https://ryu.sega-online.jp/special/character/c0378283/
  python chara_info/a_raw_03_refetch_updated.py c0378283 cf44d671    # キャラコードでも可
  python chara_info/a_raw_03_refetch_updated.py --file targets.txt    # 1行1件（URL かキャラコード、# 以降は無視）
  python chara_info/a_raw_03_refetch_updated.py <URL> --dry-run       # 対象の確認のみ
実行後は git で変更をコミット・push する（Actions の定期実行とぶつからないよう、先に git pull）。
"""
from __future__ import annotations

import argparse
import csv
from datetime import date
from pathlib import Path

import requests

import a_raw_00_zukan_lib as zs

QUEUE_CSV = zs.CHARA_DIR / "refetch_queue.csv"
MAX_ATTEMPTS = 3


def read_queue() -> tuple[list[str], list[dict[str, str]]]:
    if not QUEUE_CSV.exists():
        return [], []
    with QUEUE_CSV.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader.fieldnames or []), list(reader)


def write_queue(fields: list[str], rows: list[dict[str, str]]) -> None:
    with QUEUE_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def same_content(a: Path, b: Path) -> bool:
    return a.read_bytes().replace(b"\r\n", b"\n") == b.read_bytes().replace(b"\r\n", b"\n")


def refetch(session, cd: str, record: dict[str, str], stamp: str) -> tuple[str, Path | None]:
    """(結果, 新しい raw html)。結果: changed / unchanged / failed"""
    moved = zs.archive_raw(cd, stamp)
    try:
        path = zs.download_raw_html(session, record, overwrite=True)
    except requests.RequestException as exc:
        print(f"  {record['display_name']} 取得失敗 ({exc})。old/ から戻します")
        path = None
    old_html = next((dest for src, dest in moved if dest.suffix == ".html"), None)
    if path is None or (old_html and same_content(path, old_html)):
        if path is not None and path not in [src for src, _ in moved]:
            path.unlink()  # 表示名が変わって別名で保存された場合
        for src, dest in moved:
            if src.exists():
                src.unlink()
            dest.rename(src)
        return ("failed" if path is None else "unchanged"), None
    print(f"  {record['display_name']} 更新あり（old/ に {len(moved)} ファイル退避）")
    return "changed", path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("targets", nargs="*", help="キャラページの URL かキャラコード（例: c0378283）")
    parser.add_argument("--file", type=Path, help="URL かキャラコードを1行ずつ書いたファイル")
    parser.add_argument("--dry-run", action="store_true", help="対象の表示のみ（移動・取得しない）")
    parser.add_argument("--auto", action="store_true", help="refetch_queue.csv の pending を取り直す")
    args = parser.parse_args()

    items = list(args.targets)
    fields, queue = read_queue()
    if args.auto:
        today = date.today().isoformat()
        items += [q["character_cd"] for q in queue if q["status"] == "pending" and q.get("last_try") != today]
        if not items:
            print("取り直し候補はありません")
            return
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
            print(f"※ {cd}: scraped_chara_link.csv にありません（新規キャラなら a_raw_01_zukan_new.py で取得）")
    print(f"取り直し対象: {len(targets)}件")
    for cd, r in targets:
        print(f"  {cd} {r['display_name']}")
    if not targets or args.dry_run:
        return

    stamp = date.today().strftime("%Y%m%d")
    session = zs.create_session()
    results: dict[str, str] = {}
    raw_paths = []
    for i, (cd, record) in enumerate(targets, start=1):
        result, path = refetch(session, cd, record, stamp)
        results[cd] = result
        if path:
            raw_paths.append(path)
        print(f"[{i}/{len(targets)}] {record['display_name']}: {result}")

    saved, failed = zs.convert_raw_html_to_json(raw_paths, records)
    print(f"更新あり {len(raw_paths)} 件 / JSON変換: 保存={saved}, 失敗={failed}")

    if args.auto:
        today = date.today().isoformat()
        for q in queue:
            r = results.get(q["character_cd"])
            if q["status"] != "pending" or r is None:
                continue
            q["last_try"] = today
            if r == "changed":
                q["status"] = "changed"
            elif r == "unchanged":
                q["attempts"] = str(int(q.get("attempts") or 0) + 1)
                if int(q["attempts"]) >= MAX_ATTEMPTS:
                    q["status"] = "unchanged"
        write_queue(fields, queue)


if __name__ == "__main__":
    main()
