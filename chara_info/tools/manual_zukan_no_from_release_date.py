"""初登場日（master_first_release.csv）から未所持キャラの図鑑番号を推定する（手動用）。

図鑑番号はおおむねリリース順なので、未確定の番号 No.n には
「n より小さい確定番号の初登場日 〜 n より大きい確定番号の初登場日」の間に初登場したキャラが入る。
これに
  - 番号帯のレアリティ（RARITY_BY_NO_RANGE）
  - ゲーム内OCRの属性・タイプ（zukan_no_work/zukan_no_zokusei_type.csv）
  - 名前順スクショの結果（zukan_no_name_order_result.csv: 決定済みは確定扱い、2択などは候補を絞る）
を合わせ、候補が1体になったもの・消去法で決まったものを結果にする。

初登場日の信頼度（first_release_master の match_type）:
  new / fixed  「NEW!」付きの新キャラ紹介・初期キャラ: 前後の確定番号の日付の間に厳密に入る
  full / epithet  名前が載った最初の記事（復刻などで後ろにずれることがある）: 前後に DATE_SLACK_DAYS の余裕
  空欄          日付なし: 日付では絞らない

使い方:
  python manual_zukan_no_from_release_date.py           # 結果CSVだけ出力
  python manual_zukan_no_from_release_date.py --apply   # 決まったものを manual_zukan_no に「確定」で反映

status: unique 候補1体 / elimination 消去法 / date_order 同じ候補を取り合う番号を初登場日の順で割当
        name_order 名前順スクショで決定済み / ambiguous 候補複数 / none 候補なし
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date, timedelta

from manual_zukan_no_from_screenshot import (
    CHARA_DIR, MASTER_CSV, MASTER_FIELDS, WORK_DIR, ZOKUSEI_CSV, allowed_rarities, assign_zukan_no,
    is_confirmed, read_csv, write_csv,
)

RELEASE_CSV = CHARA_DIR / "chara_master" / "master_first_release.csv"
OCR_ZOKUSEI_CSV = WORK_DIR / "zukan_no_zokusei_type.csv"
NAME_ORDER_CSV = WORK_DIR / "zukan_no_name_order_result.csv"
RESULT_CSV = WORK_DIR / "zukan_no_release_date_result.csv"
CONFIRMED_CSV = WORK_DIR / "zukan_no_release_date_confirmed.csv"
CHOICES_CSV = WORK_DIR / "zukan_no_release_date_choices.csv"

RELIABLE = {"new", "fixed"}
NEIGHBORS = 3  # 前後それぞれ、日付の信頼できる確定番号をこの数だけ見て中央値を境界にする（外れ値対策）
DATE_SLACK_DAYS = 60

RESULT_FIELDS = ["zukan_no", "status", "character_cd", "character_name", "epithet", "rarity", "first_date",
                 "date_lo", "date_hi", "zokusei", "type", "candidates", "candidate_cds"]
CHOICE_FIELDS = ["zukan_no", "zokusei", "type", "date_lo", "date_hi",
                 "candidate1_cd", "candidate1", "candidate2_cd", "candidate2"]


def shift(d: str, days: int) -> str:
    return (date.fromisoformat(d) + timedelta(days=days)).isoformat()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="決まったものを manual_zukan_no.csv に確定で反映する")
    parser.add_argument("--ignore-name-order", action="store_true", help="名前順スクショの結果を使わない（精度確認用）")
    args = parser.parse_args()

    master = read_csv(MASTER_CSV)
    by_cd = {r["character_cd"]: r for r in master}
    release = {r["character_cd"]: r for r in read_csv(RELEASE_CSV)}
    zokusei = {r["character_cd"]: (r["zokusei"], r["type"]) for r in read_csv(ZOKUSEI_CSV)}
    ocr_zt = {int(r["番号"]): (r["属性"], r["タイプ"]) for r in read_csv(OCR_ZOKUSEI_CSV)}

    # 確定扱い: master の確定 + 名前順スクショで決まったもの
    known: dict[int, str] = {int(r["zukan_no"]): r["character_cd"] for r in master if is_confirmed(r)}
    from_name_order: dict[int, str] = {}
    name_order_cands: dict[int, list[str]] = {}
    for r in ([] if args.ignore_name_order else read_csv(NAME_ORDER_CSV)):
        no = int(r["zukan_no"])
        if no in known:
            continue
        if r["status"] in {"unique", "elimination", "manual"} and r["character_cd"] in by_cd:
            from_name_order[no] = r["character_cd"]
        elif r["status"] == "ambiguous" and r.get("candidate_cds"):
            name_order_cands[no] = r["candidate_cds"].split()
    known_all = known | from_name_order
    taken_cds = set(known_all.values())

    # 番号ごとの日付の範囲（前後の確定番号のうち、日付の信頼できるものの中央値）
    reliable = sorted((no, release[cd]["first_date"]) for no, cd in known_all.items()
                      if cd in release and release[cd]["match_type"] in RELIABLE and release[cd]["first_date"])

    def date_range(no: int) -> tuple[str, str]:
        below = [d for n, d in reliable if n < no][-NEIGHBORS:]
        above = [d for n, d in reliable if n > no][:NEIGHBORS]
        lo = sorted(below)[len(below) // 2] if below else "0000-00-00"
        hi = sorted(above)[len(above) // 2] if above else "9999-99-99"
        return lo, hi

    unknown_nos = sorted(n for n in ocr_zt if n not in known_all)
    unknown_cds = [r["character_cd"] for r in master if not is_confirmed(r) and r["character_cd"] not in taken_cds]
    ranges = {no: date_range(no) for no in unknown_nos}

    def fits_date(cd: str, no: int) -> bool:
        rel = release.get(cd, {})
        d, mtype = rel.get("first_date", ""), rel.get("match_type", "")
        if not d:
            return True
        lo, hi = ranges[no]
        if mtype not in RELIABLE:
            lo = shift(lo, -DATE_SLACK_DAYS) if lo[0] != "0" else lo
            hi = shift(hi, DATE_SLACK_DAYS) if hi[0] != "9" else hi
        return lo <= d <= hi

    cand = {}
    for no in unknown_nos:
        pool = name_order_cands.get(no, unknown_cds)
        cand[no] = [cd for cd in pool
                    if cd in by_cd and cd not in taken_cds
                    and by_cd[cd]["rarity"] in allowed_rarities(no)
                    and zokusei.get(cd) == ocr_zt[no]
                    and fits_date(cd, no)]
    initial = {no: list(c) for no, c in cand.items()}

    # 消去法
    assign: dict[int, str] = {}
    changed = True
    while changed:
        changed = False
        taken = set(assign.values())
        for no in unknown_nos:
            if no in assign:
                continue
            cand[no] = [cd for cd in cand[no] if cd not in taken]
            if len(cand[no]) == 1:
                assign[no] = cand[no][0]
                taken.add(cand[no][0])
                changed = True
        inv = defaultdict(list)
        for no in unknown_nos:
            if no not in assign:
                for cd in cand[no]:
                    inv[cd].append(no)
        for cd, ns in inv.items():
            if len(ns) == 1 and cd not in taken:
                assign[ns[0]] = cd
                taken.add(cd)
                changed = True

    # 同じ候補を取り合う番号のまとまり（番号の数 = 候補の数）は、リリース順で
    # 小さい番号に初登場日の早いキャラを割り当てる（日付が全部違うときだけ）
    date_order: set[int] = set()
    #   まとまり = 候補を共有する番号をつないだもの（候補の集合が番号ごとに少し違ってもよい）
    rest = [no for no in unknown_nos if no not in assign and len(cand[no]) >= 2]
    groups: list[tuple[set[int], set[str]]] = []
    for no in rest:
        ns, cds = {no}, set(cand[no])
        for g in [g for g in groups if g[1] & cds]:
            groups.remove(g)
            ns |= g[0]
            cds |= g[1]
        groups.append((ns, cds))
    for ns, cds in groups:
        dates = [release.get(cd, {}).get("first_date", "") for cd in cds]
        if len(ns) != len(cds) or not all(dates) or len(set(dates)) != len(dates):
            continue
        pairs = list(zip(sorted(ns), sorted(cds, key=lambda c: release[c]["first_date"])))
        if all(cd in cand[no] for no, cd in pairs):
            for no, cd in pairs:
                assign[no] = cd
                date_order.add(no)

    def label(cd: str) -> str:
        r = by_cd[cd]
        return f"{r['character_name']}[{r['rarity']}]({release.get(cd, {}).get('first_date', '')})"

    results = []
    for no in unknown_nos:
        lo, hi = ranges[no]
        row = {"zukan_no": no, "zokusei": ocr_zt[no][0], "type": ocr_zt[no][1],
               "date_lo": lo if lo[0] != "0" else "", "date_hi": hi if hi[0] != "9" else ""}
        if no in assign:
            cd = assign[no]
            r = by_cd[cd]
            status = "date_order" if no in date_order else "unique" if len(initial[no]) == 1 else "elimination"
            row |= {"status": status, "character_cd": cd,
                    "character_name": r["character_name"], "epithet": r["epithet"], "rarity": r["rarity"],
                    "first_date": release.get(cd, {}).get("first_date", "")}
        elif cand[no]:
            row |= {"status": "ambiguous", "candidates": " / ".join(label(c) for c in cand[no]),
                    "candidate_cds": " ".join(cand[no])}
        else:
            row |= {"status": "none"}
        results.append(row)
    for no, cd in from_name_order.items():
        r = by_cd[cd]
        results.append({"zukan_no": no, "status": "name_order", "character_cd": cd, "character_name": r["character_name"],
                        "epithet": r["epithet"], "rarity": r["rarity"],
                        "first_date": release.get(cd, {}).get("first_date", ""),
                        "zokusei": ocr_zt.get(no, ("", ""))[0], "type": ocr_zt.get(no, ("", ""))[1]})
    results.sort(key=lambda r: int(r["zukan_no"]))
    write_csv(RESULT_CSV, RESULT_FIELDS, results)
    decided = [r for r in results if r["status"] in {"unique", "elimination", "name_order", "date_order"}]
    write_csv(CONFIRMED_CSV, RESULT_FIELDS, decided)
    choices = []
    for r in results:
        cs = r.get("candidate_cds", "").split()
        if r["status"] == "ambiguous" and len(cs) == 2:
            choices.append(r | {f"candidate{k + 1}_cd": c for k, c in enumerate(cs)}
                           | {f"candidate{k + 1}": label(c) for k, c in enumerate(cs)})
    write_csv(CHOICES_CSV, CHOICE_FIELDS, choices)

    counts = defaultdict(int)
    for r in results:
        counts[r["status"]] += 1
    print(f"未確定の番号 {len(results)} 件: " + " / ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    print(f"出力: {RESULT_CSV}\n      {CONFIRMED_CSV.name}（決定 {len(decided)}件） / {CHOICES_CSV.name}（2択 {len(choices)}件）")

    if args.apply:
        applied = 0
        for r in decided:
            status, notes = assign_zukan_no(master, r["character_cd"], str(r["zukan_no"]))
            if status == "applied":
                applied += 1
                if notes:
                    print(f"  No.{r['zukan_no']}: {notes}")
            else:
                print(f"  No.{r['zukan_no']} {r['character_name']}: {status}")
        write_csv(MASTER_CSV, MASTER_FIELDS, master)
        print(f"manual_zukan_no に反映: {applied} 件 → {MASTER_CSV}")


if __name__ == "__main__":
    main()
