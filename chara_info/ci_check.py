"""定期実行（GitHub Actions）のあとの「要確認」一覧を Markdown で出力する。

- master_chara に読み・性別が無い name_master（新しい名前）
- 図鑑番号が「仮」のキャラ（同じ日に複数体なら順番をゲーム内で確認）
- 初登場日が見つからないキャラ
- 属性・タイプが空欄・不明のキャラ
- 特性が読めていないキャラ（raw_chara_json の特性が空、または特性らしくない文字を含む）
- 取り直し候補（refetch_queue.csv）のうち、まだ変化が確認できていないもの
- 奥義マスタの「要確認」と、ニュース等と違う項目（ougi_update_candidates.csv）

実行: python chara_info/ci_check.py >> "$GITHUB_STEP_SUMMARY"
"""
from __future__ import annotations

import csv
import json
import re
from collections import defaultdict
from pathlib import Path

CHARA_DIR = Path(__file__).resolve().parent
MASTER_DIR = CHARA_DIR / "chara_master"


def read_path(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def read(name: str) -> list[dict[str, str]]:
    with (MASTER_DIR / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main() -> None:
    zukan = read("manual_zukan_no.csv")
    names = read("master_name.csv")
    chara = {r["name_master"]: r for r in read("manual_chara.csv")}
    release = {r["character_cd"]: r for r in read("master_first_release.csv")}
    zokusei = {r["character_cd"]: r for r in read("master_zokusei_type.csv")}

    sections: list[tuple[str, list[str]]] = []

    missing_names = sorted({r["name_master"] for r in names
                            if not chara.get(r["name_master"], {}).get("yomi") or not chara.get(r["name_master"], {}).get("sex")})
    sections.append(("manual_chara.csv に読み・性別を追加", missing_names))

    provisional = [r for r in zukan if r.get("zukan_no_status") == "仮"]
    by_date = defaultdict(list)
    for r in provisional:
        by_date[release.get(r["character_cd"], {}).get("first_date", "")].append(r)
    lines = []
    for r in sorted(provisional, key=lambda r: int(r["zukan_no"] or 0)):
        d = release.get(r["character_cd"], {}).get("first_date", "")
        same = "（同日リリースあり: 順番をゲーム内で確認）" if len(by_date[d]) > 1 else ""
        lines.append(f"No.{r['zukan_no']} [{r['epithet']}] {r['character_name']} {r['rarity']} {d}{same}")
    sections.append(("図鑑番号が仮（ゲーム内で確認して確定）", lines))

    sections.append(("初登場日が見つからない", [f"[{r['epithet']}] {r['character_name']}" for r in zukan
                                         if not release.get(r["character_cd"], {}).get("first_date")]))
    sections.append(("属性・タイプが空欄・不明", [f"{r['character_name']} ({r.get('zokusei', '')}/{r.get('type', '')})"
                                          for cd, r in zokusei.items()
                                          if r.get("zokusei", "") in {"", "不明"} or r.get("type", "") in {"", "不明"}]))

    bad_traits = []
    for p in sorted((CHARA_DIR / "raw_chara_json").glob("raw_*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        traits = d.get("特性") or []
        if not traits or any(re.search(r"[%％【】※]", t) for t in traits):
            bad_traits.append(f"{d.get('character_name', p.stem)}: {traits}")
    sections.append(("特性が読めていない（raw_chara_json）", bad_traits))

    queue = read_path(CHARA_DIR / "refetch_queue.csv")
    sections.append(("キャラページの取り直し待ち（ニュースで更新を検出、ページはまだ同じ）",
                     [f"{q['character_name']}（news/{q['news_no']} {q['news_title']}、試行 {q.get('attempts') or 0} 回）"
                      for q in queue if q["status"] == "pending"]))
    ougi = read_path(CHARA_DIR / "master_ougi" / "master_ougi.csv")
    sections.append(("奥義マスタの要確認", [f"{r['ougi']} Lv.{r['level']}: {r['note']}" for r in ougi if "要確認" in r.get("note", "")]))
    cands = read_path(CHARA_DIR / "master_ougi" / "ougi_update_candidates.csv")
    sections.append(("奥義マスタとニュース等の違い（自動では反映しない）",
                     [f"{r['ougi']} Lv.{r['level']} {r['column']}: master「{r['master']}」/ 作り直し「{r['rebuilt']}」（{r['source']}）" for r in cands]))

    print("## 要確認")
    total = 0
    for title, items in sections:
        total += len(items)
        print(f"\n### {title}（{len(items)}件）")
        for item in items:
            print(f"- {item}")
    if not total:
        print("\nなし")


if __name__ == "__main__":
    main()
