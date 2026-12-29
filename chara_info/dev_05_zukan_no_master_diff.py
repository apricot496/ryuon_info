"""ゲーム内キャラクター図鑑番号を手入力するための chara_master/master_zukan_no.csv を更新する。

図鑑番号はプレイヤーがキャラを取得しないと分からないため、zukan_no 列は手入力する。
このスクリプトは scraped_chara_link.csv の新規キャラを zukan_no 空欄で追加するだけで（仮番号は dev_06 で振る）、
入力済みの zukan_no は変更しない（全件作り直しは手入力が消えるため用意していない）。

並び順は scraped_chara_link.csv（図鑑サイトの並び順＝新しいキャラが先頭）に合わせる。

実行: python chara_info/dev_05_zukan_no_master_diff.py
"""

from __future__ import annotations

import csv
from pathlib import Path

CHARA_DIR = Path(__file__).resolve().parent
INPUT_CSV = CHARA_DIR / "scraped_chara_link.csv"
OUTPUT_CSV = CHARA_DIR / "chara_master" / "master_zukan_no.csv"

# zukan_no_status: 確定 / 仮（dev_06 がリリース順で推定）/ 未判明。新規キャラは空欄で追加し、dev_06 が仮番号を振る
FIELDNAMES = ["character_cd", "character_name", "epithet", "rarity", "zukan_no", "zukan_no_status"]


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def character_cd_from_url(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1]


def main() -> None:
    existing = {row["character_cd"]: row for row in read_csv(OUTPUT_CSV)}

    rows = []
    added = []
    seen = set()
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

    # 図鑑サイトから消えたキャラも入力済みの番号を失わないよう末尾に残す
    orphans = [row for cd, row in existing.items() if cd not in seen]
    rows.extend(orphans)

    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_CSV.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    filled = sum(1 for row in rows if row["zukan_no"].strip())
    print(f"行数: {len(rows)}（今回追加 {len(added)}件 / 図鑑サイトに無い行 {len(orphans)}件）")
    print(f"図鑑番号 入力済み {filled}件 / 未入力 {len(rows) - filled}件")
    print(f"出力: {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
