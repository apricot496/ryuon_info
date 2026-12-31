"""scraped_chara_link.csv から master_name.csv と name_variant_count.csv を作る共通処理。

実行:
  python chara_info/b_master_02_name.py         # 新規キャラだけ追加（定期実行）
  python chara_info/b_master_02_name.py --all   # 全件作り直し
name_variant_count.csv は毎回集計し直す。

出力:
    chara_master/master_name.csv   character_cd, character_name, name_master, chara_info_url
    name_variant_count.csv         name_master, character_variant_count（master_name.csv から毎回集計）
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from pathlib import Path

CHARA_DIR = Path(__file__).resolve().parent
INPUT_CSV = CHARA_DIR / "scraped_chara_link.csv"
NAME_MASTER_CSV = CHARA_DIR / "chara_master" / "master_name.csv"
VARIANT_COUNT_CSV = CHARA_DIR / "name_variant_count.csv"

FIELDNAMES = ["character_cd", "character_name", "name_master", "chara_info_url"]


def extract_character_cd(chara_info_url: str) -> str:
    return chara_info_url.rstrip("/").rsplit("/", 1)[-1]


def extract_name_master(character_name: str) -> str:
    """末尾の括弧部分をバリアント名として除去する。括弧なしはそのまま。"""
    match = re.match(r"^(.+?)\([^()（）]*\)$", character_name.strip())
    if match:
        return match.group(1).strip()
    return character_name.strip()


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def build_row(scraped_row: dict[str, str]) -> dict[str, str]:
    character_name = scraped_row["character_name"].strip()
    return {
        "character_cd": extract_character_cd(scraped_row["chara_info_url"]),
        "character_name": character_name,
        "name_master": extract_name_master(character_name),
        "chara_info_url": scraped_row["chara_info_url"].strip(),
    }


def run(overwrite: bool) -> None:
    """overwrite=True なら全件作り直し、False なら既存行を残して新規キャラだけ追加する。

    並び順は scraped_chara_link.csv（図鑑の並び順）に合わせる。
    """
    existing = {} if overwrite else {r["character_cd"]: r for r in read_csv(NAME_MASTER_CSV)}

    master_rows = []
    added = []
    seen_cds = set()
    for scraped_row in read_csv(INPUT_CSV):
        character_cd = extract_character_cd(scraped_row["chara_info_url"])
        if character_cd in seen_cds:
            continue
        seen_cds.add(character_cd)

        row = existing.get(character_cd)
        if row is None:
            row = build_row(scraped_row)
            added.append(row)
        master_rows.append(row)

    NAME_MASTER_CSV.parent.mkdir(parents=True, exist_ok=True)
    with NAME_MASTER_CSV.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(master_rows)

    variant_counts = Counter(row["name_master"] for row in master_rows)
    with VARIANT_COUNT_CSV.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=["name_master", "character_variant_count"])
        writer.writeheader()
        for name_master, count in variant_counts.items():
            writer.writerow({"name_master": name_master, "character_variant_count": count})

    print(f"キャラクター行数: {len(master_rows)}（今回追加 {len(added)}件）")
    print(f"name_master数: {len(variant_counts)}")
    if not overwrite:
        for row in added:
            print(f"  追加: {row['character_name']} → {row['name_master']}")
    print(f"出力: {NAME_MASTER_CSV}")
    print(f"出力: {VARIANT_COUNT_CSV}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="master_name.csv と name_variant_count.csv を作ります。")
    parser.add_argument("--all", action="store_true", help="全件作り直す（指定なしは新規キャラのみ追加）")
    run(overwrite=parser.parse_args().all)
