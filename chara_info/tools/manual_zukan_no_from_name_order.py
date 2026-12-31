"""図鑑を「名前順」で並べたスクショから、未所持キャラの図鑑番号を推定する（手動用）。

未所持のマスは「No.xxx」だけが表示され名前は分からないが、名前順に並んでいるので
前後の所持キャラの名前から「どの名前のキャラか」が絞れる。そこに
  - 番号帯のレアリティ（RARITY_BY_NO_RANGE）
  - ゲーム内OCRの属性・タイプ（zukan_no_work/zukan_no_zokusei_type.csv）
  - manual_zukan_no の未確定キャラ（確定済みキャラは除外）
を合わせ、候補が1体になったもの・消去法で決まったものを結果にする。

使い方:
  python manual_zukan_no_from_name_order.py            # 結果CSVだけ出力
  python manual_zukan_no_from_name_order.py --apply    # unique / elimination を manual_zukan_no に「確定」で反映

出力（zukan_no_work/）: _result.csv 全件 / _confirmed.csv 決まったもの / _choices.csv 2択まで絞れたもの
名前の並びは manual_chara.csv の yomi（読み）順。1体も所持していない名前も読みで位置を決める。

status:
  manual       zukan_no_work/zukan_no_name_order_manual.csv で目視指定したもの（zukan_no,character_cd,memo）
  unique       前後の名前・レアリティ・属性・タイプで候補が1体
  elimination  消去法で1体に決まった
  other_name   前後の名前では該当なし。1体も所持していない名前のキャラから消去法で決めた（要確認・反映しない）
  ambiguous    候補が複数 / edge: 図鑑の先頭・末尾で前後の名前が片方しか無い / none: 候補なし（hint は属性・タイプ抜きの候補）

スクショは スクショテスト/名前順/ に、図鑑の先頭から順に並ぶファイル名で置く（0001.png, 0002.png ...）。
ページの抜けがあると前後の名前がずれるので、抜けなく（重複は可）撮ること。
"""
from __future__ import annotations

import argparse
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image
from rapidocr_onnxruntime import RapidOCR

from manual_zukan_no_from_screenshot import (
    CHARA_DIR, FACE_BOX, ICON_LEFT_RATIO, ICON_SITE_PX, ICON_SIZE_RATIO, ICON_TOP_RATIO, LABEL_RE,
    MASTER_CSV, MASTER_FIELDS, WORK_DIR, ZOKUSEI_CSV, allowed_rarities, assign_zukan_no, face_vector,
    is_confirmed, is_unowned, list_icon_files, parse_icon_filename, read_csv, refine_scores, write_csv,
)

SCREENSHOT_DIR = CHARA_DIR / "スクショテスト" / "名前順"
NAME_MASTER_CSV = CHARA_DIR / "chara_master" / "master_name.csv"
VARIANT_COUNT_CSV = CHARA_DIR / "name_variant_count.csv"  # b_master_02 が出力する名前ごとのキャラ数
OCR_ZOKUSEI_CSV = WORK_DIR / "zukan_no_zokusei_type.csv"
RESULT_CSV = WORK_DIR / "zukan_no_name_order_result.csv"
CELLS_CSV = WORK_DIR / "zukan_no_name_order_cells.csv"
CONFIRMED_CSV = WORK_DIR / "zukan_no_name_order_confirmed.csv"  # 決まったもの（unique / elimination / manual）
CHOICES_CSV = WORK_DIR / "zukan_no_name_order_choices.csv"  # 2択まで絞れたもの
MANUAL_CSV = WORK_DIR / "zukan_no_name_order_manual.csv"  # 目視で決めたもの（zukan_no,character_cd,memo）
CHARA_MASTER_CSV = CHARA_DIR / "chara_master" / "manual_chara.csv"  # name_master ごとの読み（yomi）

COLUMNS = 7
ROW_PITCH_RATIO = 1.12  # 行の間隔 / 列の間隔（実測 180 / 160）
REFINE_TOP_K = 10

RESULT_FIELDS = [
    "zukan_no", "status", "character_cd", "character_name", "epithet", "rarity",
    "zokusei", "type", "prev_name", "next_name", "candidates", "hint", "screenshot", "candidate_cds",
]
CONFIRMED_FIELDS = ["zukan_no", "status", "character_cd", "character_name", "epithet", "rarity", "zokusei", "type"]
CHOICE_FIELDS = ["zukan_no", "zokusei", "type", "prev_name", "next_name",
                 "candidate1_cd", "candidate1", "candidate2_cd", "candidate2", "screenshot"]
CELL_FIELDS = ["screenshot", "row", "col", "kind", "zukan_no", "character_cd", "name_master", "ocr_text"]


def ocr_boxes(ocr: RapidOCR, path: Path) -> list[dict]:
    result, _ = ocr(str(path))
    boxes = []
    for box, text, _s in result or []:
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        boxes.append({"text": text.replace(" ", ""), "cx": (min(xs) + max(xs)) / 2,
                      "top": min(ys), "h": max(ys) - min(ys)})
    return boxes


_SMALL = str.maketrans("ァィゥェォッャュョヮㇰㇱㇲㇳㇴㇵㇶㇷㇸㇹㇺㇻㇼㇽㇾㇿ", "アイウエオツヤユヨワクシストヌハヒフヘホムラリルレロ")


def sort_key(yomi: str) -> str:
    """ゲームの名前順に合わせた読みの比較キー: 濁点・半濁点を外し（ヴ→ウ）、小書き文字を大きくし、・や空白を除く"""
    s = "".join(ch for ch in unicodedata.normalize("NFD", yomi) if ch not in "゙゚")
    s = s.translate(_SMALL)
    return "".join(ch for ch in s if ch not in "・ 　")


def grid_cells(image: Image.Image, boxes: list[dict]) -> tuple[list[dict], set[int]]:
    """No. ラベルを基準に 7列 の格子を作り、各マスのラベル位置とアイコンを返す（行優先順）。
    2つ目の戻り値は、画面上端でアイコンが切れている行（前ページの最終行のはず）の番号"""
    labels = [b | {"no": int(m.group(1))} for b in boxes if (m := LABEL_RE.search(b["text"]))]
    if not labels:
        return [], set()
    pitch = image.width / COLUMNS
    gaps = [abs(a["cx"] - b["cx"]) for a in labels for b in labels
            if a is not b and abs(a["top"] - b["top"]) < a["h"] and abs(a["cx"] - b["cx"]) < pitch * 1.5]
    if gaps:
        pitch = float(np.median(gaps))
    anchor = labels[0]
    row_pitch = pitch * ROW_PITCH_RATIO
    size = pitch * ICON_SIZE_RATIO
    col_xs = [anchor["cx"] + k * pitch for k in range(-COLUMNS, COLUMNS)]
    col_xs = [x for x in col_xs if 0 < x < image.width][:COLUMNS]
    row_tops = [anchor["top"] + k * row_pitch for k in range(-6, 7)]
    row_tops = [t for t in row_tops
                if t + anchor["h"] * 0.6 <= image.height and t + pitch * ICON_TOP_RATIO + size * FACE_BOX[1] >= 0]

    cells = []
    for ri, top in enumerate(row_tops):
        for ci, cx in enumerate(col_xs):
            left, itop = cx + pitch * ICON_LEFT_RATIO, top + pitch * ICON_TOP_RATIO
            icon = image.crop(tuple(int(round(v)) for v in (left, itop, left + size, itop + size)))
            icon = icon.resize((ICON_SITE_PX, ICON_SITE_PX), Image.BILINEAR)
            near = [b for b in boxes if abs(b["cx"] - cx) < pitch / 2 and abs(b["top"] - top) < anchor["h"]]
            no = next((lb["no"] for lb in labels
                       if abs(lb["cx"] - cx) < pitch / 2 and abs(lb["top"] - top) < anchor["h"]), None)
            cells.append({"row": ri, "col": ci, "icon": icon, "no": no,
                          "text": " ".join(b["text"] for b in near)})
    cut_row = {lb["no"] for lb in labels if row_tops and lb["top"] < row_tops[0] - anchor["h"]}
    return cells, cut_row


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("images", nargs="*", type=Path, help=f"スクショ（省略時は {SCREENSHOT_DIR.name}/ 内の全画像を名前順）")
    parser.add_argument("--apply", action="store_true", help="決まったものを manual_zukan_no.csv に確定で反映する")
    args = parser.parse_args()

    images = args.images or sorted(p for p in SCREENSHOT_DIR.glob("*") if p.suffix.lower() in {".png", ".jpg", ".jpeg"})
    if not images:
        print(f"スクショがありません: {SCREENSHOT_DIR}")
        return

    master = read_csv(MASTER_CSV)
    zokusei = {r["character_cd"]: (r["zokusei"], r["type"]) for r in read_csv(ZOKUSEI_CSV)}
    name_master = {r["character_cd"]: r["name_master"] for r in read_csv(NAME_MASTER_CSV)}
    ocr_zt = {int(r["番号"]): (r["属性"], r["タイプ"]) for r in read_csv(OCR_ZOKUSEI_CSV)}
    by_cd = {r["character_cd"]: r for r in master}
    confirmed_nos = {int(r["zukan_no"]) for r in master if is_confirmed(r)}
    unknown_cds = [r["character_cd"] for r in master if not is_confirmed(r)]

    # 所持キャラの照合は確定済みキャラだけが相手（所持していれば番号順スクショで確定済みのはず）
    icon_paths = [p for p in list_icon_files() if (cd := parse_icon_filename(p)[0]) in by_cd and is_confirmed(by_cd[cd])]
    icon_cds = [parse_icon_filename(p)[0] for p in icon_paths]
    icon_vecs = np.stack([face_vector(Image.open(p)) for p in icon_paths])

    # 1. スクショを順に読み、マスの並び（所持=キャラ名 / 未所持=番号）を作る
    ocr = RapidOCR()
    seq: list[dict] = []
    cell_rows = []
    prev_last_row: set[int] = set()  # 前ページ最終行の未所持番号（ページ抜けの検出用）
    for path in images:
        page: list[dict] = []
        image = Image.open(path).convert("RGB")
        cells, cut_row = grid_cells(image, ocr_boxes(ocr, path))
        if not cells:
            print(f"  {path.name}: No. ラベルが読めないためスキップ（ページ抜け扱い）")
            seq.append({"kind": "gap", "key": "gap"})
            prev_last_row = set()
            continue
        n_owned = n_unowned = 0
        for c in cells:
            row = {"screenshot": path.name, "row": c["row"], "col": c["col"], "ocr_text": c["text"]}
            if is_unowned(c["icon"]):
                if c["no"] is None:
                    if c["text"]:
                        print(f"  {path.name} 行{c['row'] + 1}列{c['col'] + 1}: 未所持だが番号が読めない（{c['text']}）")
                    continue  # 番号の無い灰色マス＝最終ページの空きマス
                page.append({"kind": "unowned", "no": c["no"], "key": f"no{c['no']}", "screenshot": path.name})
                cell_rows.append(row | {"kind": "unowned", "zukan_no": c["no"]})
                n_unowned += 1
            else:
                fixed = icon_vecs @ face_vector(c["icon"])
                top = np.argsort(-fixed)[:REFINE_TOP_K]
                best = top[int(np.argmax(refine_scores(c["icon"], [icon_paths[i] for i in top])))]
                cd = icon_cds[best]
                page.append({"kind": "owned", "name": name_master.get(cd, ""), "key": cd, "screenshot": path.name})
                cell_rows.append(row | {"kind": "owned", "character_cd": cd, "name_master": name_master.get(cd, "")})
                n_owned += 1
        # 前のページと重なっている部分（前ページ末尾 = このページ先頭）を除いてつなぐ
        #   所持マスは同じ顔の別キャラに照合が割れることがあるので名前で比べる
        def okey(t: dict) -> str:
            return t["name"] if t["kind"] == "owned" else t["key"]
        keys = [okey(t) for t in seq]
        overlap = next((k for k in range(min(len(keys), len(page)), 0, -1)
                        if k % COLUMNS == 0 and keys[-k:] == [okey(t) for t in page[:k]]), 0)  # 重なりは行単位
        gap = not overlap and bool(cut_row) and bool(prev_last_row) and not (cut_row & prev_last_row)
        if gap:
            seq.append({"kind": "gap", "key": "gap"})
        seq.extend(page[overlap:])
        last_row = max(c["row"] for c in cells)
        prev_last_row = {c["no"] for c in cells if c["row"] == last_row and c["no"] is not None}
        print(f"  {path.name}: 所持 {n_owned} / 未所持 {n_unowned}" + (f"（前ページと重複 {overlap}マス）" if overlap else "")
              + (f"（※ 前ページとの間に抜け: 上端の行 {sorted(cut_row)} が前ページ最終行に無い）" if gap else ""))
    write_csv(CELLS_CSV, CELL_FIELDS, cell_rows)

    # 2. 未所持マスごとに候補の名前を決める
    #    同じ名前に挟まれていればその名前。名前の境目では name_variant_count（名前ごとのキャラ数）から
    #    「前の名前があと何体」「次の名前があと何体」入るかを出し、入りきらないマスは1体も所持していない名前
    #    names=None は図鑑の先頭・末尾（またはページ抜け）で名前で絞れないもの
    variant_count = {r["name_master"]: int(r["character_variant_count"]) for r in read_csv(VARIANT_COUNT_CSV)}
    first: dict[str, int] = {}
    last: dict[str, int] = {}
    for i, t in enumerate(seq):
        if t["kind"] == "owned":
            first.setdefault(t["name"], i)
            last[t["name"]] = i
    for name in first:
        between = {t["name"] for t in seq[first[name]:last[name] + 1] if t["kind"] == "owned"} - {name}
        if between:
            print(f"  ※ {name} の間に別の名前 {sorted(between)}（名前順の前提が崩れている / アイコン照合ミス）")
    extra = {n: variant_count.get(n, 0) - (last[n] - first[n] + 1) for n in first}  # 所持の範囲外にある未所持の数
    for n, e in extra.items():
        if e < 0:
            print(f"  ※ {n}: 図鑑上 {last[n] - first[n] + 1}マス > キャラ数 {variant_count.get(n, 0)}（name_master の名寄せとゲームの表示名が違う？）")

    # 未所持マスの連続（run）ごとに: (開始, 長さ, 前の名前, 次の名前)
    runs = []
    i = 0
    while i < len(seq):
        if seq[i]["kind"] != "unowned":
            i += 1
            continue
        j = i
        while j < len(seq) and seq[j]["kind"] == "unowned":
            j += 1
        prev = seq[i - 1]["name"] if i > 0 and seq[i - 1]["kind"] == "owned" else None
        nxt = seq[j]["name"] if j < len(seq) and seq[j]["kind"] == "owned" else None
        runs.append((i, j - i, prev, nxt))
        i = j
    run_before = {nxt: L for _s, L, prev, nxt in runs if nxt and prev != nxt}  # 名前の先頭の前の run の長さ
    run_after = {prev: L for _s, L, prev, nxt in runs if prev and prev != nxt}
    # 撮った範囲の先頭・末尾にかかる名前は、範囲外にも続いている可能性があるので前後の余地を無制限にする
    owned_seq = [t["name"] for t in seq if t["kind"] == "owned"]
    if owned_seq:
        run_before[owned_seq[0]] = run_after[owned_seq[-1]] = 10**6
    for g, t in enumerate(seq):  # ページ抜けの前後も同じ
        if t["kind"] == "gap":
            before = next((u["name"] for u in reversed(seq[:g]) if u["kind"] == "owned"), None)
            after = next((u["name"] for u in seq[g + 1:] if u["kind"] == "owned"), None)
            if before:
                run_after[before] = 10**6
            if after:
                run_before[after] = 10**6

    # 読み（yomi）で前後の名前の間に入る「1体も所持していない名前」を出し、
    # [前の名前 × x] + [間の名前 × キャラ数 …（読み順）] + [次の名前 × y] の並びで各マスの名前を決める
    yomi = {r["name_master"]: sort_key(r["yomi"]) for r in read_csv(CHARA_MASTER_CSV) if r.get("yomi")}
    owned_names = {name_master.get(cd, "") for cd in by_cd if is_confirmed(by_cd[cd])}
    other_names = {name_master.get(cd, "") for cd in unknown_cds} - owned_names

    def yomi_split(prev: str, nxt: str, L: int) -> list[set[str]] | None:
        if prev not in yomi or nxt not in yomi or any(n not in yomi for n in other_names):
            return None
        between = sorted((n for n in other_names if yomi[prev] < yomi[n] < yomi[nxt]), key=lambda n: yomi[n])
        middle = [n for n in between for _ in range(variant_count.get(n, 0))]
        ea, eb = max(extra.get(prev, 0), 0), max(extra.get(nxt, 0), 0)
        ea_min = max(0, ea - run_before.get(prev, 0))
        eb_min = max(0, eb - run_after.get(nxt, 0))
        allowed = [set() for _ in range(L)]
        ok = False
        for x in range(ea_min, ea + 1):
            y = L - len(middle) - x
            if eb_min <= y <= eb:
                ok = True
                for j, n in enumerate([prev] * x + middle + [nxt] * y):
                    allowed[j].add(n)
        if not ok:
            print(f"  ※ {prev}〜{nxt} の未所持 {L}マスが読み順・キャラ数と合わない（間の名前: {between}）")
            return None
        return allowed

    ctx: dict[int, dict] = {}
    for start, L, prev, nxt in runs:
        for j in range(L):
            s = seq[start + j]
            if prev is None or nxt is None:
                names, allow_other = None, True
            elif prev == nxt:
                names, allow_other = {prev}, False
            elif (split := yomi_split(prev, nxt, L)) is not None:
                names, allow_other = split[j], False
            else:
                ea, eb = max(extra.get(prev, 0), 0), max(extra.get(nxt, 0), 0)
                ea_min = max(0, ea - run_before.get(prev, 0))  # 前の名前の残りのうち、必ずこの run に来る数
                eb_min = max(0, eb - run_after.get(nxt, 0))
                names = set()
                if j < ea:
                    names.add(prev)
                if L - 1 - j < eb:
                    names.add(nxt)
                allow_other = j >= ea_min and L - 1 - j >= eb_min
            if s["no"] not in ctx:
                ctx[s["no"]] = {"names": names, "allow_other": allow_other, "prev": prev or "",
                                "next": nxt or "", "screenshot": s["screenshot"]}
            elif names is not None:  # 重複して写っている番号（ページ抜けの前後など）は絞り込む
                c = ctx[s["no"]]
                if c["names"] is None:
                    c.update(names=names, allow_other=allow_other)
                else:
                    c["names"] &= names
                    c["allow_other"] &= allow_other

    # 3. 候補 = 名前 × 番号帯のレアリティ × 属性・タイプ、のあと消去法
    #    1回目: 前後の名前だけ / 2回目: 残りに「1体も所持していない名前」（名前順の位置が分からない）を足す
    nos = sorted(n for n in ctx if n not in confirmed_nos)

    def candidates(no: int, others: bool, use_zt: bool = True) -> list[str]:
        names = ctx[no]["names"]
        if names is not None and others and ctx[no]["allow_other"]:
            names = names | other_names
        return [cd for cd in unknown_cds
                if (names is None or name_master.get(cd) in names)
                and by_cd[cd]["rarity"] in allowed_rarities(no)
                and (not use_zt or no not in ocr_zt or zokusei.get(cd) == ocr_zt[no])]

    def propagate(cand: dict[int, list[str]], assign: dict[int, str], use_inv: bool = True) -> None:
        changed = True
        while changed:
            changed = False
            taken = set(assign.values())
            for no in cand:
                if no in assign:
                    continue
                cand[no] = [cd for cd in cand[no] if cd not in taken]
                if len(cand[no]) == 1:
                    assign[no] = cand[no][0]
                    taken.add(cand[no][0])
                    changed = True
            inv = defaultdict(list)
            for no in cand:
                if no not in assign:
                    for cd in cand[no]:
                        inv[cd].append(no)
            for cd, ns in inv.items():
                # 「この候補を取れるのはこの番号だけ」は名前で絞れている番号のときだけ使う
                # 1体も所持していない名前のキャラはスクショ外の番号の可能性があるので使わない
                if use_inv and len(ns) == 1 and cd not in taken and ctx[ns[0]]["names"] is not None:
                    assign[ns[0]] = cd
                    taken.add(cd)
                    changed = True

    manual = {int(r["zukan_no"]): r["character_cd"] for r in read_csv(MANUAL_CSV)
              if r["zukan_no"].strip() and r["character_cd"].strip() in by_cd}
    cand = {no: ([manual[no]] if no in manual else candidates(no, False)) for no in nos}
    initial = {no: list(c) for no, c in cand.items()}
    assign: dict[int, str] = {}
    propagate(cand, assign)

    rest = [no for no in nos if no not in assign and ctx[no]["names"] is not None]
    cand2 = {no: [cd for cd in candidates(no, True) if cd not in assign.values()] for no in rest}
    assign2: dict[int, str] = dict(assign)
    propagate(cand2, assign2, use_inv=False)  # 位置の分からない名前は「この番号だけ」を使わない
    for no in assign:
        assign2.pop(no)

    # 4. 出力
    def label(cd: str) -> str:
        return f"{by_cd[cd]['character_name']}[{by_cd[cd]['rarity']}]"

    results = []
    for no in nos:
        zt = ocr_zt.get(no, ("", ""))
        row = {"zukan_no": no, "zokusei": zt[0], "type": zt[1], "prev_name": ctx[no]["prev"],
               "next_name": ctx[no]["next"], "screenshot": ctx[no]["screenshot"]}
        cd = assign.get(no) or assign2.get(no)
        if cd:
            r = by_cd[cd]
            status = ("manual" if no in manual else "unique" if len(initial[no]) == 1 else "elimination") \
                if no in assign else "other_name"
            row |= {"status": status, "character_cd": cd, "character_name": r["character_name"],
                    "epithet": r["epithet"], "rarity": r["rarity"]}
        elif cand.get(no) or cand2.get(no):
            cs = cand2.get(no) or cand[no]
            row |= {"status": "ambiguous" if ctx[no]["names"] is not None else "edge",
                    "candidates": " / ".join(label(c) for c in cs), "_cands": cs,
                    "candidate_cds": " ".join(cs)}
        else:
            hint = [c for c in candidates(no, True, use_zt=False) if c not in assign.values()]
            row |= {"status": "none", "hint": " / ".join(f"{label(c)}{''.join(zokusei.get(c, ''))}" for c in hint)}
        results.append(row)
    write_csv(RESULT_CSV, RESULT_FIELDS, results)
    write_csv(CONFIRMED_CSV, CONFIRMED_FIELDS,
              [r for r in results if r["status"] in {"unique", "elimination", "manual"}])
    choices = []
    for r in results:
        cs = r.get("_cands") or []
        if r["status"] == "ambiguous" and len(cs) == 2:
            choices.append(r | {f"candidate{k + 1}_cd": c for k, c in enumerate(cs)}
                           | {f"candidate{k + 1}": label(c) for k, c in enumerate(cs)})
    write_csv(CHOICES_CSV, CHOICE_FIELDS, choices)

    counts = defaultdict(int)
    for r in results:
        counts[r["status"]] += 1
    print(f"未所持の番号 {len(nos)} 件: " + " / ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    print(f"出力: {RESULT_CSV}\n      {CONFIRMED_CSV.name}（決定 {sum(r['status'] in {'unique', 'elimination', 'manual'} for r in results)}件）"
          f" / {CHOICES_CSV.name}（2択 {len(choices)}件）")
    missing = sorted(set(ocr_zt) - confirmed_nos - set(ctx))
    if missing:
        print(f"スクショに無い未確定番号 {len(missing)} 件: {missing[:30]}{' ...' if len(missing) > 30 else ''}")

    if args.apply:
        applied = 0
        for no, cd in sorted(assign.items()):
            status, notes = assign_zukan_no(master, cd, str(no))
            if status == "applied":
                applied += 1
                if notes:
                    print(f"  No.{no}: {notes}")
            else:
                print(f"  No.{no} {by_cd[cd]['character_name']}: {status}")
        write_csv(MASTER_CSV, MASTER_FIELDS, master)
        print(f"manual_zukan_no に反映: {applied} 件 → {MASTER_CSV}")


if __name__ == "__main__":
    main()
