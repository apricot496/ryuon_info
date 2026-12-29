"""各マスタをキャラ単位でまとめた大テーブル（図鑑番号順）を作る。

入力（chara_master/）:
  master_zukan_no.csv       図鑑番号・確定状況・キャラ名・二つ名・レアリティ
  master_zokusei_type.csv   属性・タイプ
  master_name.csv           name_master・キャラページURL
  master_chara.csv          name_master ごとの読み・性別
  master_first_release.csv  初登場日・初登場記事
出力: chara_master/master_chara_table.csv
"""
from __future__ import annotations

import csv
from pathlib import Path

MASTER_DIR = Path(__file__).resolve().parent / "chara_master"
OUTPUT_CSV = MASTER_DIR / "master_chara_table.csv"
NEWS_URL = "https://ryu.sega-online.jp/news/{n}/"

FIELDS = [
    "zukan_no", "zukan_no_status", "character_cd", "character_name", "epithet", "rarity", "zokusei", "type",
    "name_master", "yomi", "sex", "first_date", "chara_info_url", "news_url", "news_title",
]


def read(name: str) -> list[dict[str, str]]:
    with (MASTER_DIR / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main() -> None:
    zokusei = {r["character_cd"]: r for r in read("master_zokusei_type.csv")}
    names = {r["character_cd"]: r for r in read("master_name.csv")}
    chara = {r["name_master"]: r for r in read("master_chara.csv")}
    release = {r["character_cd"]: r for r in read("master_first_release.csv")}

    rows = []
    for r in read("master_zukan_no.csv"):
        cd = r["character_cd"]
        nm = names.get(cd, {}).get("name_master", "")
        rel = release.get(cd, {})
        rows.append({
            "zukan_no": r["zukan_no"],
            "zukan_no_status": r.get("zukan_no_status", ""),
            "character_cd": cd,
            "character_name": r["character_name"],
            "epithet": r["epithet"],
            "rarity": r["rarity"],
            "zokusei": zokusei.get(cd, {}).get("zokusei", ""),
            "type": zokusei.get(cd, {}).get("type", ""),
            "name_master": nm,
            "yomi": chara.get(nm, {}).get("yomi", ""),
            "sex": chara.get(nm, {}).get("sex", ""),
            "first_date": rel.get("first_date", ""),
            "chara_info_url": names.get(cd, {}).get("chara_info_url", ""),
            "news_url": NEWS_URL.format(n=rel["news_no"]) if rel.get("news_no") else "",
            "news_title": rel.get("news_title", ""),
        })
    rows.sort(key=lambda x: (not x["zukan_no"].isdigit(), int(x["zukan_no"]) if x["zukan_no"].isdigit() else 0))

    with OUTPUT_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)

    missing = {k: sum(1 for x in rows if not x[k]) for k in FIELDS if k not in {"news_url", "news_title"}}
    print(f"出力: {OUTPUT_CSV}（{len(rows)} 行）")
    print("空欄: " + ", ".join(f"{k} {v}" for k, v in missing.items() if v) or "空欄なし")


if __name__ == "__main__":
    main()
