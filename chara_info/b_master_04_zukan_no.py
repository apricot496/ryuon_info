"""図鑑番号マスタ chara_master/master_zukan_no.csv を更新する（新規キャラの追加＋仮番号）。

1. 新規キャラの追加
   scraped_chara_link.csv の新規キャラを zukan_no 空欄で追加する。入力済みの zukan_no は変更しない
   （全件作り直しは手入力が消えるため用意していない）。並び順は scraped_chara_link.csv
   （図鑑サイトの並び順＝新しいキャラが先頭）。図鑑サイトから消えたキャラも番号を失わないよう末尾に残す。
2. 仮番号
   ゲーム内図鑑番号は基本的にリリース順なので、追加したキャラ（zukan_no・zukan_no_status が空欄）に
   「既知の最大番号 + 1」から古い順に番号を振り、zukan_no_status = 仮 にする。
   - 既知の最大番号: master の番号、未所持と判定済みの番号（zukan_no_work/zukan_no_unowned.csv）、
     ゲーム内OCRで確認した番号（zukan_no_work/zukan_no_zokusei_type.csv）の最大値
   - 同時に2体以上リリースされた場合の順番はサイトから分からないため、あくまで仮番号。
     ゲーム内で確認できたら tools/manual_zukan_no_from_screenshot.py（スクショ照合）で確定にする
   - 確定・仮・未判明（未所持で番号不明）の行は変更しない

zukan_no_status: 確定 = スクショ・ゲーム内で確認済み / 仮 = リリース順で推定 / 未判明 = 未所持で番号不明

実行: python chara_info/b_master_04_zukan_no.py [--dry-run]
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

CHARA_DIR = Path(__file__).resolve().parent
INPUT_CSV = CHARA_DIR / "scraped_chara_link.csv"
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


def character_cd_from_url(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1]


def add_new_characters(existing_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """scraped_chara_link.csv の並びで master を作り直す（新規キャラは番号空欄で追加）"""
    existing = {row["character_cd"]: row for row in existing_rows}
    rows, added, seen = [], [], set()
    for scraped in read_csv(INPUT_CSV):
        character_cd = character_cd_from_url(scraped["chara_info_url"])
        if character_cd in seen:
            continue
        seen.add(character_cd)
        old = existing.get(character_cd)
        row = {
            "character_cd": character_cd,
            "character_name": scraped["character_name"],
            "epithet": scraped.get("epithet", ""),
            "rarity": scraped.get("rarity", ""),
            "zukan_no": (old or {}).get("zukan_no", ""),
            "zukan_no_status": (old or {}).get("zukan_no_status", ""),
        }
        if old is None:
            added.append(row)
        rows.append(row)
    orphans = [row for cd, row in existing.items() if cd not in seen]
    rows.extend(orphans)
    print(f"行数: {len(rows)}（今回追加 {len(added)}件 / 図鑑サイトに無い行 {len(orphans)}件）")
    return rows


def known_max_no(master: list[dict[str, str]]) -> int:
    nos = [int(r["zukan_no"]) for r in master if r["zukan_no"].strip().isdigit()]
    for path, column in KNOWN_NO_CSVS:
        nos += [int(r[column]) for r in read_csv(path) if r.get(column, "").strip().isdigit()]
    return max(nos, default=0)


def assign_provisional(master: list[dict[str, str]]) -> None:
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


def main() -> None:
    parser = argparse.ArgumentParser(description="図鑑番号マスタに新規キャラを追加し、仮番号を振ります。")
    parser.add_argument("--dry-run", action="store_true", help="表示だけで保存しない")
    args = parser.parse_args()

    master = add_new_characters(read_csv(MASTER_CSV))
    assign_provisional(master)
    filled = sum(1 for row in master if row["zukan_no"].strip())
    print(f"図鑑番号 入力済み {filled}件 / 未入力 {len(master) - filled}件")
    if args.dry_run:
        print("dry-run のため保存していません")
        return
    MASTER_CSV.parent.mkdir(parents=True, exist_ok=True)
    with MASTER_CSV.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(master)
    print(f"出力: {MASTER_CSV}")


if __name__ == "__main__":
    main()
