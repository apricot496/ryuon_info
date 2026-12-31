"""【手動用】図鑑番号の照合結果を目視確認し、間違っているものだけ NG を付ける streamlit アプリ。

先に manual_zukan_no_from_screenshot.py を実行して zukan_no_match_result.csv と zukan_crops/ を作っておく。
- NG: zukan_no_work/zukan_no_ng.csv に (zukan_no, character_cd) で保存。照合スクリプトを再実行すると
  その番号の候補から外れ、次点のキャラが選ばれる
- OK: 低信頼・競合のものだけに出るチェック。zukan_no_work/zukan_no_ok.csv に保存。反映対象になる
- 「manual_zukan_no に反映」ボタン: NG 以外の反映予定（would_apply）＋ OK を付けたものを
  zukan_no が空欄の行にだけ書き込む（入力済みの番号・他キャラが使用中の番号は変更しない）

実行: streamlit run chara_info/tools/manual_zukan_no_check_app.py
"""

from __future__ import annotations

import csv
from pathlib import Path

import streamlit as st

from manual_zukan_no_from_screenshot import MASTER_FIELDS, assign_zukan_no

CHARA_DIR = Path(__file__).resolve().parent.parent  # chara_info/
WORK_DIR = CHARA_DIR / "zukan_no_work"  # 照合の作業用CSV（master ではないもの）
ICON_DIR = CHARA_DIR / "icon_imgs"
CROP_DIR = CHARA_DIR / "zukan_crops"
RESULT_CSV = WORK_DIR / "zukan_no_match_result.csv"
MASTER_CSV = CHARA_DIR / "chara_master" / "manual_zukan_no.csv"
NG_CSV = WORK_DIR / "zukan_no_ng.csv"
OK_CSV = WORK_DIR / "zukan_no_ok.csv"
KEY_FIELDS = ["zukan_no", "character_cd"]
NEEDS_OK = {"low_confidence", "conflict"}  # OK を付けない限り反映しない status

COLUMNS = 7  # ゲーム内図鑑と同じ7列


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def save_keys(path: Path, keys: set[tuple[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(KEY_FIELDS)
        writer.writerows(sorted(keys, key=lambda x: (int(x[0]), x[1])))


def apply_to_master(rows: list[dict[str, str]]) -> tuple[int, list[str]]:
    """反映可能な行を master に確定番号として書き込む（確定済みは変えない、仮番号は上書き）。
    戻り値: (反映件数, メッセージ)"""
    ng, ok = st.session_state.ng, st.session_state.ok
    targets = [r for r in rows
               if (r["zukan_no"], r["character_cd"]) not in ng
               and (r["status"] == "would_apply" or (r["status"] in NEEDS_OK and (r["zukan_no"], r["character_cd"]) in ok))]

    reasons = {"not_in_master": "master に無い", "master_differs": "別の確定番号が入力済み",
               "no_used_by_other": "番号が別キャラで確定済み"}
    master = read_csv(MASTER_CSV)
    count, messages = 0, []
    for r in targets:
        status, note = assign_zukan_no(master, r["character_cd"], r["zukan_no"])
        if status == "applied":
            count += 1
            if note:
                messages.append(f"No.{r['zukan_no']} {r['character_name']}: {note}")
        elif status in reasons:
            messages.append(f"No.{r['zukan_no']} {r['character_name']}: {reasons[status]}")
    if count:
        with MASTER_CSV.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=MASTER_FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(master)
    return count, messages


def site_icon(character_cd: str) -> Path | None:
    return next(ICON_DIR.glob(f"icon_{character_cd}_*.png"), None)


def on_toggle(kind: str, key: tuple[str, str]) -> None:
    keys = st.session_state[kind]
    if st.session_state[f"{kind}_{key[0]}_{key[1]}"]:
        keys.add(key)
    else:
        keys.discard(key)
    save_keys(NG_CSV if kind == "ng" else OK_CSV, keys)


st.set_page_config(page_title="図鑑番号チェック", layout="wide")
st.title("図鑑番号チェック")
st.caption("左: ゲーム内スクショ / 右: 照合されたキャラ。間違っているものだけ NG、"
           "低信頼で合っているものは OK にチェック（即保存）。確認が済んだら下の反映ボタン")

for kind, path in (("ng", NG_CSV), ("ok", OK_CSV)):
    if kind not in st.session_state:
        st.session_state[kind] = {(r["zukan_no"], r["character_cd"]) for r in read_csv(path)}

# スクショの重なりで同じ番号が複数あるときは1件だけ表示する
rows: dict[str, dict[str, str]] = {}
for r in read_csv(RESULT_CSV):
    if r["zukan_no"] not in rows or r["status"] != "duplicate":
        rows.setdefault(r["zukan_no"], r)
rows_list = sorted(rows.values(), key=lambda r: int(r["zukan_no"]))

if not rows_list:
    st.warning(f"照合結果がありません。先に manual_zukan_no_from_screenshot.py を実行してください: {RESULT_CSV}")
    st.stop()

nos = [int(r["zukan_no"]) for r in rows_list]

# 空欄チェック: 未所持で空欄にする番号と、スクショに写っていない番号
unowned_nos = [int(r["zukan_no"]) for r in rows_list if r["status"] == "unowned"]
not_in_screenshot = [n for n in range(1, max(nos) + 1) if n not in set(nos)]
k1, k2 = st.columns(2)
k1.info("未所持（空欄のまま）: " + (", ".join(f"No.{n}" for n in unowned_nos) or "なし"))
if not_in_screenshot:
    k2.error("スクショに無い番号: " + ", ".join(f"No.{n}" for n in not_in_screenshot))
else:
    k2.success(f"No.1〜{max(nos)} の抜けなし")
f1, f2, f3 = st.columns([2, 1.2, 1.2])
with f1:
    no_range = st.slider("図鑑番号", min(nos), max(nos), (min(nos), max(nos)))
with f2:
    view = st.radio("表示", ["すべて", "NGのみ", "要確認（低信頼・競合など）"], horizontal=False)
with f3:
    sort_by_score = st.checkbox("スコアの低い順")
    hide_set = st.checkbox("反映済みを隠す", value=True)
    hide_unowned = st.checkbox("未所持を隠す", value=True)
    st.metric("NG / OK", f"{len(st.session_state.ng)} / {len(st.session_state.ok)}")

shown = [r for r in rows_list if no_range[0] <= int(r["zukan_no"]) <= no_range[1]]
if hide_set:
    shown = [r for r in shown if r["status"] not in {"already_set", "applied"}]
if hide_unowned:
    shown = [r for r in shown if r["status"] != "unowned"]
if view == "NGのみ":
    shown = [r for r in shown if (r["zukan_no"], r["character_cd"]) in st.session_state.ng]
elif view.startswith("要確認"):
    shown = [r for r in shown if r["status"] not in {"would_apply", "applied", "already_set"}]
if sort_by_score:
    shown.sort(key=lambda r: float(r["score"] or 0))

st.write(f"{len(shown)}件")

for start in range(0, len(shown), COLUMNS):
    cols = st.columns(COLUMNS)
    for col, r in zip(cols, shown[start:start + COLUMNS]):
        key = (r["zukan_no"], r["character_cd"])
        is_ng = key in st.session_state.ng
        with col:
            with st.container(border=True):
                if r["status"] == "unowned":
                    st.markdown(f"**No.{r['zukan_no']}**　:gray[未所持]")
                    crop = CROP_DIR / r.get("crop_file", "")
                    if crop.exists():
                        st.image(str(crop), width=80)
                    st.caption("空欄のまま（反映しない）")
                    continue
                st.markdown(f"**No.{r['zukan_no']}**" + ("　:red[**NG**]" if is_ng else ""))
                a, b = st.columns(2)
                crop = CROP_DIR / r.get("crop_file", "")
                if r.get("crop_file") and crop.exists():
                    a.image(str(crop), width="stretch")
                icon = site_icon(r["character_cd"])
                if icon:
                    b.image(str(icon), width="stretch")
                st.caption(f"[{r['epithet']}]  \n{r['character_name']}  \n"
                           f"score {r['score']} / 差 {r['margin']}  \n{r['status']}")
                c1, c2 = st.columns(2)
                c1.checkbox("NG", value=is_ng, key=f"ng_{key[0]}_{key[1]}", on_change=on_toggle, args=("ng", key))
                if r["status"] in NEEDS_OK:
                    c2.checkbox("OK", value=key in st.session_state.ok, key=f"ok_{key[0]}_{key[1]}",
                                on_change=on_toggle, args=("ok", key))

st.divider()
st.caption("反映後の判定結果（already_set 表示）は manual_zukan_no_from_screenshot.py の再実行で更新される")
if st.button("manual_zukan_no に反映", type="primary"):
    count, skipped = apply_to_master(rows_list)  # skipped: 反映できなかった理由・仮番号の付け替えメモ
    st.success(f"{count}件を {MASTER_CSV.name} に反映しました")
    for msg in skipped:
        st.warning(msg)
