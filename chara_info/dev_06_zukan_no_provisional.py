"""新規キャラに仮の図鑑番号を振る（chara_master/master_zukan_no.csv）。

ゲーム内図鑑番号は基本的にリリース順なので、新規キャラ（dev_05 が追加した zukan_no・zukan_no_status が
空欄の行）に「既知の最大番号 + 1」から順に番号を振り、zukan_no_status = 仮 にする。

- 既知の最大番号: master の番号、未所持と判定済みの番号（zukan_no_work/zukan_no_unowned.csv）、
  ゲーム内OCRで確認した番号（zukan_no_work/zukan_no_zokusei_type.csv）の最大値
- 同時に2体以上リリースされた場合の順番はサイトから分からないため、あくまで仮番号。
  ゲーム内で確認できたら manual_zukan_no_from_screenshot.py（スクショ照合）で確定にする
  （仮番号は上書きされ、zukan_no_status = 確定 になる）
- 確定・仮・未判明（未所持で番号不明）の行は変更しない

実行: python chara_info/dev_06_zukan_no_provisional.py [--dry-run]
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

CHARA_DIR = Path(__file__).resolve().parent
MASTER_CSV = CHARA_DIR / "chara_master" / "master_zukan_no.csv"
WORK_DIR = CHARA_DIR / "zukan_no_work"
KNOWN_NO_CSVS = [  # (パス, 番号の列名)
    (WORK_DIR / "zukan_no_unowned.csv", "zukan_no"),
    (WORK_DIR / "zukan_no_zokusei_type.csv", "番号"),
]

FIELDNAMES = ["character_cd", "character_name", "epithet", "rarity", "zukan_no", "zukan_no_status"]
PROVISIONAL = "仮"


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def known_max_no(master: list[dict[str, str]]) -> int:
    nos = [int(r["zukan_no"]) for r in master if r["zukan_no"].strip().isdigit()]
    for path, column in KNOWN_NO_CSVS:
        nos += [int(r[column]) for r in read_csv(path) if r.get(column, "").strip().isdigit()]
    return max(nos, default=0)


def main() -> None:
    parser = argparse.ArgumentParser(description="新規キャラに仮の図鑑番号を振ります。")
    parser.add_argument("--dry-run", action="store_true", help="表示だけで保存しない")
    args = parser.parse_args()

    master = read_csv(MASTER_CSV)
    new_rows = [r for r in master if not r["zukan_no"].strip() and not r.get("zukan_no_status", "").strip()]
    if not new_rows:
        print("仮番号を振る新規キャラはありません")
        return

    # master はサイト一覧の並び（新しいキャラが先頭）なので、末尾側から（古い順に）振る
    next_no = known_max_no(master) + 1
    for row in reversed(new_rows):
        row["zukan_no"] = str(next_no)
        row["zukan_no_status"] = PROVISIONAL
        print(f"仮 No.{next_no}: [{row['epithet']}] {row['character_name']} ({row['rarity']})")
        next_no += 1
    if len(new_rows) > 1:
        print(f"※ {len(new_rows)}体あるため同時リリースの可能性あり。番号の順番はゲーム内で確認してください")

    if args.dry_run:
        print("dry-run のため保存していません")
        return
    with MASTER_CSV.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(master)
    print(f"出力: {MASTER_CSV}")


if __name__ == "__main__":
    main()
