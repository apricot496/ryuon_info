"""raw_chara_html からレアリティを判定し scraped_chara_link.csv の rarity 列を埋める共通処理。

実行:
  python chara_info/b_master_01_rarity.py         # 空欄・不明のキャラだけ判定（定期実行）
  python chara_info/b_master_01_rarity.py --all   # 全件を再判定
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from pathlib import Path

from bs4 import BeautifulSoup


CHARA_DIR = Path(__file__).resolve().parent
CSV_PATH = CHARA_DIR / "scraped_chara_link.csv"
RAW_HTML_DIR = CHARA_DIR / "raw_chara_html"
VALID_RARITIES = {"N", "R", "SR", "SSR", "KSR", "UR", "LR"}


def character_cd_from_url(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1]


def detect_rarity(raw_html_path: Path) -> tuple[str, str]:
    """レアリティと判定根拠を返す。"""
    soup = BeautifulSoup(raw_html_path.read_text(encoding="utf-8"), "html.parser")
    tables = soup.find_all("table")

    if not tables:
        return "不明", "tableなし"

    status_table = tables[0]
    status_header = " ".join(
        th.get_text("", strip=True)
        for th in status_table.find_all("tr")[:1]
        for th in th.find_all("th")
    )

    level_match = re.search(r"Lv\.?(\d+)", status_header)
    level = int(level_match.group(1)) if level_match else None

    if level == 70:
        return "N", f"Lv.{level}"
    if level == 80:
        return "R", f"Lv.{level}"
    if level == 90:
        return "SR", f"Lv.{level}"

    if level is not None and level != 100:
        return "不明", f"Lv.{level}"

    if len(tables) < 2:
        return "不明", "Lv.100以上だがスキルテーブルなし"

    skill_table = tables[1]
    first_columns = {
        row.find("th").get_text("", strip=True)
        for row in skill_table.find_all("tr")
        if row.find("th")
    }

    has_ability_3 = "アビリティ(3)" in first_columns
    has_ability_4 = "アビリティ(4)" in first_columns
    has_heat_action_2 = "ヒートアクション(2)" in first_columns

    if has_ability_4:
        return "LR", "Lv.100 + アビリティ4あり"
    if has_ability_3 and has_heat_action_2:
        return "UR", "Lv.100 + アビリティ3あり + ヒートアクション(2)あり"
    if has_ability_3:
        return "KSR", "Lv.100 + アビリティ3あり + ヒートアクション(2)なし"

    return "SSR", "Lv.100 + アビリティ3なし"


def run(overwrite: bool) -> None:
    """overwrite=True なら全件を再判定、False なら空欄・不明の行だけ判定する。"""
    with CSV_PATH.open("r", newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    fieldnames = list(rows[0].keys()) if rows else []
    if "rarity" not in fieldnames:
        fieldnames.append("rarity")

    rarity_counts: Counter[str] = Counter()
    unknown_rows: list[dict[str, str]] = []
    checked_count = 0
    skipped_count = 0

    for row in rows:
        existing_rarity = (row.get("rarity") or "").strip()

        # 差分モードでは有効なレアリティは再判定しない。空欄・null・不明だけを判定対象にする。
        if not overwrite and existing_rarity in VALID_RARITIES:
            rarity_counts[existing_rarity] += 1
            skipped_count += 1
            continue

        checked_count += 1
        character_cd = character_cd_from_url(row["chara_info_url"])
        raw_html_path = next(RAW_HTML_DIR.glob(f"raw_{character_cd}_*.html"), None)

        if raw_html_path is None:
            rarity = "不明"
            reason = "raw HTMLなし"
        else:
            rarity, reason = detect_rarity(raw_html_path)

        row["rarity"] = rarity
        rarity_counts[rarity] += 1

        if rarity == "不明":
            unknown_rows.append({
                "character_cd": character_cd,
                "character_name": row["character_name"],
                "reason": reason,
            })

    with CSV_PATH.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"判定済みをスキップ: {skipped_count}件")
    print(f"今回判定: {checked_count}件")
    print("レアリティ件数:")
    for rarity in ("N", "R", "SR", "SSR", "KSR", "UR", "LR", "不明"):
        print(f"  {rarity}: {rarity_counts[rarity]}")

    if unknown_rows:
        print(f"判定不能: {len(unknown_rows)}件")
        for row in unknown_rows[:20]:
            print(row)

    print(f"更新: {CSV_PATH}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="raw_chara_html からレアリティを判定します。")
    parser.add_argument("--all", action="store_true", help="全件を再判定する（指定なしは空欄・不明のみ）")
    run(overwrite=parser.parse_args().all)
