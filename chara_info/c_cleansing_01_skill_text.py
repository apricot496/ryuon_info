"""スキル効果テキストの「原文」と「箇条化」をキャラごとの JSON に作る。

入力: raw_chara_json/raw_<cd>_<名前>.json
出力: cleansed_chara_json/cleansed_<cd>_<名前>.json（1キャラ1ファイル。スキル枠ごとに原文と箇条）

更新の扱い:
  - JSON に元の raw の内容ハッシュ（source_hash）を持つ。raw が変わったキャラだけ作り直す
  - raw が更新された（ハッシュが違う）ときは、前の cleansed を cleansed_chara_json/old/ に
    ファイル名の末尾に _<YYYYMMDD> を付けて移してから作る（raw_chara_json/old/ と同じ規則）
  - raw が無くなったキャラの cleansed も old/ に移す
  - 毎回全キャラを作り直し、中身が前と同じファイルは書き換えない（変わったキャラのファイルだけ更新）
  - raw は同じでもクレンジングの規則（このスクリプト・rules）やマスタの行
    （chara_master/master_chara_table.csv: 図鑑番号・属性・タイプ・レアリティ・初登場日・URL 等）で
    中身が変わったときは、old に移さず上書きする

箇条化のルール:
  - 「（〇〇レベル最大時）」は level_note 列へ移す
  - 「※〜」の補足は note 列へ移す（括弧内の※は本文に残す）
  - 括弧の外の「/」で分割（「極3/3外伝」のような数字/数字は分割しない）
  - 括弧の外の「し」で、直前が効果の述語のときに分割（「攻撃し与ダメージ60%分回復」）
  - 括弧の外の「と」で、直前が効果の述語（上昇・減少・付与など）か閉じ括弧のときに分割
    ただし「攻撃と防御タイプ」「通常攻撃とBS」「泥酔と麻痺を無効」のような並列は分割しない
  - 対象（敵3体へ・自身の など）を target 列へ。由来は target_source（明記/引継/既定/戦闘外）
    「と」でつながる項目で対象が省略されていれば直前の対象を引き継ぐ（「/」の後は引き継がない）。
    対象が書かれていなければ自身。
  - group_no: 同じスキル内で対象が同じ項目のまとまり（例: 敵3体へ固定ダメージ＋封印）。表示でまとめる用
  - depends_on: 前の項目の結果に依存する効果（総回復量分の固定ダメージ→回復、与ダメージ分の回復→攻撃）の依存先 item_no
  - 獲得Pt・奥義ptはドンパチの戦闘外効果（battle_scope=戦闘外）
  - 二択（70%で｢A｣または30%で｢B｣）は 1 項目にし、枝ごとの箇条を or_branches に持つ

正規化: 各項目の "normalized" に c_cleansing_02_normalize.to_json の結果を入れる（奥義・ゲージ上昇の枠は除く）
  HA の各項目の "tap_values" にタップ判定の倍率（Excellent 1.2倍）が掛かる数値を入れる（c_cleansing_03_tap_scale）
  表記ゆれ対応表 normalize_terms.csv（kind=言い換え/条件の言い換え/モード/条件/対象/効果、原文の言い回しの数字は n）も毎回作る
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
from datetime import date
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from c_cleansing_02_normalize import SKIP_GROUPS as NORMALIZE_SKIP, TERM_FIELDS, term_rows, to_json as normalize  # noqa: E402
from c_cleansing_03_tap_scale import HTML_DIR, add_tap_values, load_manual, write_checks  # noqa: E402

BASE = Path(__file__).resolve().parent
RAW_DIR = BASE / "raw_chara_json"
OUT_DIR = BASE / "cleansed_chara_json"
OLD_DIR = OUT_DIR / "old"
DICT_EFFECT = BASE / "rules" / "dict_effect_seed.csv"
MASTER_CSV = BASE / "chara_master" / "master_chara_table.csv"
TERMS_CSV = BASE / "normalize_terms.csv"  # 表記ゆれ対応表（原文の言い回し → 正規化後）。毎回作り直す
# マスタから JSON の "master" に入れる列（character_cd / character_name は JSON の先頭に既にある）
MASTER_COLS = ["zukan_no", "zukan_no_status", "epithet", "rarity", "zokusei", "type", "name_master", "yomi",
               "sex", "first_date", "chara_info_url", "news_url", "news_title"]

SKIP_KEYS = {"character_cd", "character_name", "sub_name", "ステータス", "特性"}
VARIANT_PREFIX = ("絶技", "極み")

ITEM_KEYS = ["item_no", "group_no", "depends_on", "item_text", "target", "target_source",
             "battle_scope", "item_text_filled"]

OPEN, CLOSE = "(（【「｢", ")）】」｣"
LEVEL_RE = re.compile(r"[（(]([^（）()]*レベル最大時)[）)]")
NOTE_RE = re.compile(r"※[^※]*?(?:可能|有効|無効|不可|まで|のみ|含む)(?=[^（(]|$)|※[^※（(]*$")
# 直前がこれで終わる「と」は効果の区切り
PREDICATES = (
    "上昇", "減少", "回復", "解除", "カット", "加速", "増加", "低減", "無効", "無効化", "獲得", "増幅",
    "進行", "付与", "後退", "減速", "追撃", "強化", "加算", "不可", "有効", "攻撃", "特殊進行", "延長",
    "短縮", "消費", "発動", "ダメージ", "変化", "連打", "低下",
)
TYPES_RE = re.compile(r"^(攻撃|防御|回復|補助)(タイプ|・|と)")
SKILL_WORD_RE = re.compile(r"^(バトルスキル|BS|ヒートアクション|HACT)")


def load_status_names() -> list[str]:
    with DICT_EFFECT.open(encoding="utf-8-sig", newline="") as f:
        names = [r["effect_name"] for r in csv.DictReader(f)]
    return sorted(names, key=len, reverse=True)


STATUS_NAMES = load_status_names()


def split_slot(key: str) -> tuple[str, str, str]:
    """'絶技アビリティ(2)' -> ('アビリティ', '絶技', '2')"""
    variant = "通常"
    body = key
    for p in VARIANT_PREFIX:
        if body.startswith(p):
            variant, body = p, body[len(p):]
    m = re.fullmatch(r"(.+?)\((\d+)\)", body)
    return (m.group(1), variant, m.group(2)) if m else (body, variant, "")


def depth_map(s: str) -> list[int]:
    """各文字の括弧の深さ（開き・閉じ括弧自身は内側扱い）"""
    out, d = [], 0
    for ch in s:
        if ch in OPEN:
            d += 1
        out.append(d)
        if ch in CLOSE:
            d = max(0, d - 1)
    return out


def split_points(s: str) -> list[int]:
    dm = depth_map(s)
    pts = []
    for i, ch in enumerate(s):
        if dm[i] or i == 0 or i == len(s) - 1:
            continue
        if ch == "、" and s[i + 1:].startswith(("さらに", "ドンパチ")) and s[:i].endswith(PREDICATES):
            pts.append(i)  # 「〜回避不可攻撃、さらに自身の残HP50%以下のとき〜」
        elif ch == "/":
            if not (s[i - 1].isdigit() and s[i + 1].isdigit()):
                pts.append(i)
        elif ch == "し" and s[:i].endswith(PREDICATES) and not s[i + 1:].startswith(("て", "た")) and (
                s[i + 1] != "、" or s[i + 2:].startswith(("敵", "味方", "自身", "全味方"))):
            pts.append(i)  # 「攻撃し与ダメージ〜」「回復し状態異常回復」
        elif ch == "と":
            before, after = s[:i], s[i + 1:]
            if after.startswith(("き", "なる", "して", "同時")):
                continue
            if before.endswith(tuple(CLOSE)):
                pts.append(i)
                continue
            status_end = next((n for n in STATUS_NAMES if before.endswith(n)), None)
            if status_end:
                nx = next((n for n in STATUS_NAMES if after.startswith(n)), None)
                if nx and not re.match(r"[(（と]|$", after[len(nx):]):
                    continue  # 「泥酔と麻痺を無効」。「封印と打撲(5.0秒間で〜)」「魅了と回復不可」は別々の効果なので分ける
                pts.append(i)
                continue
            if before.endswith(PREDICATES):
                if before.endswith("通常攻撃"):
                    continue
                # 「攻撃と防御タイプの味方」はタイプの並列。「500%攻撃と防御タイプの味方に」は区切り
                if before.endswith("攻撃") and TYPES_RE.match(after) and (
                    len(before) == 2 or before[-3] in "のにへと・、/"
                ):
                    continue
                if before.endswith("攻撃") and SKILL_WORD_RE.match(after) and not re.search(r"(?:%|連打|無視|貫通|不可|回)攻撃$", before):
                    continue
                pts.append(i)
    return pts


# 対象: 条件（〜時に／〜とき／〜たび）の後ろで、最初に出てくる「〇〇敵／味方／自身…」＋助詞
# 強い条件（〜時に／〜とき／〜たび…）: これより前の「味方の戦闘不能時に」等は対象にしない
STRONG_COND_RE = re.compile(r"(?:部隊時[に、]?|時(?=全味方|味方|敵|自身)|の時(?![間にはの、])|時に|時、|時は(?:さらに)?|(?:以上|以下|未満)で|直後に|解除後に|体につき|とき、?|場合、?|たび|(?<!秒)度に|(?<!秒)毎に)")
# 弱い区切り（n%の確率で／n秒毎に／n分間、）: 対象の前にも後ろにも来るので、後ろから順に対象を探す
WEAK_COND_RE = re.compile(r"(?:確率で|秒毎に|秒度に|分間、)")
TARGET_RES = [
    re.compile(r"^([^を]*?(?:全味方|敵|味方|自身|自分|自陣|ボス|襲撃部隊|迎撃部隊)"
               r"(?:単体|全体|全員|ランダム|\d+体|リーダー|(?:攻撃|防御|回復|補助)タイプ|.属性|(?:男性|女性)(?:キャラ)?|優先で\d+体)?□*)(へ|に|の|は|が)"),
    re.compile(r"^([^を]*?全味方)()(?=スキル|バトルスキル|ヒートアクション|HACT)"),  # 「全味方スキルクールタイム〜加速」
    re.compile(r"^([^を]*?敵(?:単体|全体|\d+体)?)(を)(?=\d)"),  # 「男性の敵を40%で10秒間の麻痺」
    re.compile(r"^((?:敵|味方))()(?=ヒートゲージ)"),  # 「敵ヒートゲージ300減少」
    re.compile(r"^(敵をランダム)(に|で)"),
    re.compile(r"^(敵ランダム)()(?=\d)"),  # 「敵ランダム3回攻撃力220%攻撃」
    re.compile(r"^([^を]*?(?:敵|味方)(?:単体|全体|\d+体))()"),  # 「味方3体マイナス効果解除」
]
# ドンパチの戦闘外効果（獲得Pt・奥義pt）: 対象を持たず、どの部隊に置いても有効
# 連撃数の加算は戦闘上の効果（ドンパチ・タイマンの襲撃部隊のみ有効）なのでここに含めない
OUT_OF_BATTLE_RE = re.compile(r"獲得Pt|奥義[pP]t|ボス襲撃時")
# 部隊・連合単位の効果は前の対象を引き継がない
NO_INHERIT_RE = re.compile(r"自連合|襲撃部隊の|迎撃部隊の|連撃数を")


def flat_text(item: str) -> str:
    """括弧内を□に置き換え、「特性を持つ」「自身を除く」「〇〇の敵を優先で」の「を」を隠す（位置は元の文字列と同じ）"""
    dm = depth_map(item)
    flat = "".join("□" if d else ch for ch, d in zip(item, dm))
    return flat.replace("特性を持つ", "特性□持つ").replace("を除く", "□除く").replace("を優先で", "□優先で")


def skip_paren(flat: str, i: int) -> int:
    while i < len(flat) and flat[i] == "□":  # 条件直後の「(防いでも発動)」は飛ばす
        i += 1
    return i


def cond_starts(item: str) -> list[int]:
    """対象を探し始める位置の候補（後ろから順）。最後の強い条件の後ろ＋その後の弱い区切りの後ろ"""
    flat = flat_text(item)
    strong = [m.end() for m in STRONG_COND_RE.finditer(flat)]
    base = strong[-1] if strong else 0
    weak = [m.end() for m in WEAK_COND_RE.finditer(flat) if m.end() > base]
    return [skip_paren(flat, i) for i in sorted(set([base] + weak), reverse=True)]


def cond_end(item: str) -> int:
    """条件部分の終わり（引き継いだ対象を補う位置）"""
    return cond_starts(item)[0]


def find_target(item: str) -> tuple[str, str] | None:
    """(対象, 助詞)。条件部分の「味方の戦闘不能時に」等は対象にしない"""
    flat_all = flat_text(item)
    for start in cond_starts(item):
        flat = flat_all[start:]
        for rx in TARGET_RES:
            m = rx.match(flat)
            if m:
                return item[start:start + m.end(1)], m.group(2)
    return None


def fill_targets(items: list[tuple[str, str]]) -> list[dict[str, str]]:
    """各項目の対象を決める。target_source:
      明記   本文に対象がある
      引継   「と」でつながる直前の項目の対象を引き継ぐ（「/」の後は引き継がない）。条件部分の後ろに補う
      既定   対象が書かれていない → 自身
      戦闘外 ドンパチの戦闘外効果（獲得Pt・奥義pt）。対象なし
    """
    out, prev, prev_per, prev_dur = [], None, None, ""
    for sep, it in items:
        if sep == "/":
            prev, prev_per = None, None
        row = {"item_text": it, "item_text_filled": it, "battle_scope": "戦闘内"}
        own = find_target(it)
        if own and own[0][:1] in "にへで、":  # 「〜場合に自身」→「自身」
            own = (own[0].lstrip("にへで、"), own[1])
        if own and KEEP_RE.search(it) and own[0] in it.split("はプラス効果解除")[0][-12:]:
            own = None  # 「無敵はプラス効果解除不可」の「無敵」は対象ではない → 前の項目の対象を引き継ぐ
        if SELF_HEAL_RE.search(it) and not own:
            row.update(target="自身", target_source="既定")  # 与ダメージ分の回復は攻撃した本人
        elif OUT_OF_BATTLE_RE.search(it):
            row.update(target="", target_source="戦闘外", battle_scope="戦闘外")
        elif own:
            prev = own
            row.update(target=own[0], target_source="明記")
        elif prev and not NO_INHERIT_RE.search(it):
            i = cond_end(it)
            particle = "に" if prev[1] in ("の", "") and it[i:i + 1].isdigit() else prev[1] or "に"  # 「味方全体の7.0秒間の〜」を避ける
            if it in STATUS_NAMES and prev_dur:  # 「6.0秒間の魅了と回復不可」の回復不可も 6.0 秒
                particle += prev_dur
            row.update(target=prev[0], target_source="引継", item_text_filled=f"{it[:i]}{prev[0]}{particle}{it[i:]}")
        else:
            row.update(target="自身", target_source="既定")
        dm = re.search(r"([\d.]+秒間の)[^\d(（]+$", it)
        prev_dur = dm.group(1) if dm else ""
        # 「敵生存人数×5%回避率を上昇と×2%BSCTを加速」: 後ろの「×2%」は前の「〜人数」を引き継ぐ
        pm = PER_RE.search(it)
        if pm:
            prev_per = pm.group(1)
        elif prev_per and BARE_PER_RE.search(row["item_text_filled"]):
            row["item_text_filled"] = BARE_PER_RE.sub(prev_per + "×", row["item_text_filled"], count=1)
        out.append(row)
    return out


KEEP_RE = re.compile(r"(?:^|時に|で|、)[^はの、にで]{1,12}はプラス効果解除")
PER_RE = re.compile(r"((?:[^\d×、をにへ]{0,12}の)?[^\d×、をにへの]{1,8}人数)×")
BARE_PER_RE = re.compile(r"(?<![数回\d])×(?=[\d.]+%)")


SELF_HEAL_RE = re.compile(r"与ダメージの?\d+%分?(HP)?回復")
# 前の項目の結果に依存する効果: (この項目に含まれる語, 依存先の項目に含まれる語)
DEPENDS = [
    (re.compile(r"総回復量"), re.compile(r"回復(?!不可)")),
    (SELF_HEAL_RE, re.compile(r"攻撃|追撃|ダメージ")),
]


def add_group_and_depends(rows: list[dict[str, str]]) -> None:
    """group_no: 同じスキル内で対象が同じ項目は（離れていても）同じグループ。番号は対象の初出順
    depends_on: 「総回復量N%分の固定ダメージ」「与ダメージのN%分HP回復」が依存する前の項目の番号"""
    groups: dict[str, int] = {}
    for n, r in enumerate(rows):
        key = r["target"] or f"__none{n}"  # 対象なし（戦闘外）は1行ずつ
        r["group_no"] = str(groups.setdefault(key, len(groups) + 1))
        r["depends_on"] = ""
        for this_re, src_re in DEPENDS:
            if this_re.search(r["item_text"]):
                src = next((m for m in range(n - 1, -1, -1) if src_re.search(rows[m]["item_text"])), None)
                if src is not None:
                    r["depends_on"] = str(src + 1)
                break


def to_items(text: str) -> tuple[list[dict[str, str]], str, str]:
    levels = LEVEL_RE.findall(text)
    body = LEVEL_RE.sub("", text)
    # 括弧の外の※だけ取り出す
    dm = depth_map(body)
    notes, kept, pos = [], [], 0
    for m in NOTE_RE.finditer(body):
        if dm[m.start()]:
            continue
        kept.append(body[pos:m.start()] + "/")  # ※の後ろに区切りなしで続く文があるため区切りを入れる
        notes.append(m.group(0).strip())
        pos = m.end()
    kept.append(body[pos:])
    body = "".join(kept).replace("　", " ").strip()
    # 公式の区切り忘れ: 「〜回復通常攻撃の連撃数を〜」「〜上昇バトル開始時に〜」
    body = re.sub(r"(?<=回復|付与|上昇)(?=通常攻撃の連撃数を|バトル開始時に)", "/", body)
    items, prev, sep = [], 0, ""
    for p in split_points(body) + [len(body)]:
        seg = body[prev:p].strip(" /、")
        seg = seg[1:] if seg[:1] in ("と", "し") and prev else seg
        if seg:
            items.append((sep, seg))
        sep = body[p] if p < len(body) else ""
        prev = p + 1
    rows = fill_targets(items)
    add_group_and_depends(rows)
    for row in rows:
        # 二択: 70%で｢A｣または30%で｢B｣(どちらかの効果が発動) → 枝ごとに箇条化して or_branches に持つ
        om = OR_RE.search(row["item_text"])
        if om:
            row["or_branches"] = [
                {"prob": prob, "items": to_items(om.group(part))[0]}
                for prob, part in ((om.group("p1"), "a"), (om.group("p2"), "b"))
            ]
    return rows, "／".join(levels), "／".join(notes)


OR_RE = re.compile(r"(?P<p1>[\d.]+)%で｢(?P<a>[^｣]+)｣または(?P<p2>[\d.]+)%で｢(?P<b>[^｣]+)｣")


def lf_bytes(path: Path) -> bytes:
    """改行を LF にそろえた中身（Windows の CRLF と Actions の LF で同じハッシュにする）"""
    return path.read_bytes().replace(b"\r\n", b"\n")


def file_hash(path: Path) -> str:
    return hashlib.sha256(lf_bytes(path)).hexdigest()[:16]


def cleanse(d: dict) -> list[dict]:
    skills = []
    for key, v in d.items():
        if key in SKIP_KEYS or not isinstance(v, dict):
            continue
        group, variant, no = split_slot(key)
        text = (v.get("effect") or "").strip()
        items, level_note, note = to_items(text) if text else ([], "", "")
        rows = [{"item_no": n, **{k: it.get(k, "") for k in ITEM_KEYS[1:]},
                 **({"or_branches": [{"prob": b["prob"], "items": [{k: x.get(k, "") for k in ITEM_KEYS[1:]} for x in b["items"]]}
                                     for b in it["or_branches"]]} if "or_branches" in it else {})}
                for n, it in enumerate(items, 1)]
        if group not in NORMALIZE_SKIP:
            for r in rows:
                r["normalized"] = normalize(r)
        skills.append({
            "slot": key, "slot_group": group, "variant": variant, "slot_no": no,
            "skill_name": v.get("name", ""), "cool_time": v.get("クールタイム", ""),
            "heat_gauge": v.get("消費ゲージ", ""), "level": v.get("Lv", ""),
            "text_raw": text, "level_note": level_note, "note": note,
            "items": rows,
        })
    return skills


def archive(path: Path, stamp: str) -> Path:
    """cleansed を old/ に移す（末尾に _<stamp>、同日に複数あれば _2, _3 …）"""
    OLD_DIR.mkdir(parents=True, exist_ok=True)
    dest = OLD_DIR / f"{path.stem}_{stamp}{path.suffix}"
    k = 2
    while dest.exists():
        dest = OLD_DIR / f"{path.stem}_{stamp}_{k}{path.suffix}"
        k += 1
    path.rename(dest)
    return dest


def load_master() -> dict[str, dict]:
    with MASTER_CSV.open(encoding="utf-8-sig", newline="") as f:
        return {r["character_cd"]: {k: r.get(k, "") for k in MASTER_COLS} for r in csv.DictReader(f)}


def main() -> None:
    OUT_DIR.mkdir(exist_ok=True)
    stamp = date.today().strftime("%Y%m%d")
    master = load_master()
    existing = {}
    for p in OUT_DIR.glob("cleansed_*.json"):
        existing.setdefault(p.stem.split("_")[1], []).append(p)
    counts = {"新規": 0, "raw更新(old退避)": 0, "規則・マスタ変更で上書き": 0, "変更なし": 0, "raw削除でold退避": 0}
    seen = set()
    manual, manual_used, tap_checks, tap_lost = load_manual(), set(), [], 0
    for path in sorted(RAW_DIR.glob("raw_*.json")):
        d = json.loads(path.read_text(encoding="utf-8"))
        cd = d["character_cd"]
        seen.add(cd)
        src_hash = file_hash(path)
        out = OUT_DIR / f"cleansed_{path.stem[len('raw_'):]}.json"
        skills = cleanse(d)
        checks, lost = add_tap_values(cd, d.get("character_name", ""), skills, HTML_DIR / f"{path.stem}.html", manual, manual_used)
        tap_checks += checks
        tap_lost += lost
        doc = {
            "character_cd": cd, "character_name": d.get("character_name", ""), "sub_name": d.get("sub_name", ""),
            "master": master.get(cd, {k: "" for k in MASTER_COLS}),
            "source_file": f"raw_chara_json/{path.name}", "source_hash": src_hash,
            "skills": skills,
        }
        text = json.dumps(doc, ensure_ascii=False, indent=1) + "\n"
        prev_files = existing.get(cd, [])
        prev_text = prev_files[0].read_text(encoding="utf-8") if prev_files else None
        if prev_files == [out] and prev_text == text:
            counts["変更なし"] += 1
            continue
        if prev_text is not None and json.loads(prev_text).get("source_hash") != src_hash:
            for p in prev_files:
                archive(p, stamp)
            counts["raw更新(old退避)"] += 1
        elif prev_files:
            for p in prev_files:
                if p != out:
                    p.unlink()  # 名前だけ変わった同一 raw の古いファイル
            counts["規則・マスタ変更で上書き"] += 1
        else:
            counts["新規"] += 1
        out.write_text(text, encoding="utf-8")
    for cd, files in existing.items():
        if cd not in seen:
            for p in files:
                archive(p, stamp)
            counts["raw削除でold退避"] += 1
    print(" / ".join(f"{k} {v}" for k, v in counts.items()))
    labels = [it["normalized"] for p in OUT_DIR.glob("cleansed_*.json") for s in json.loads(p.read_text(encoding="utf-8"))["skills"]
              for it in s["items"] if it.get("normalized")]
    print(f"正規化: {len(labels)}項目 / 未対応 {sum(n['unresolved'] for n in labels)} / 一部が原文のまま {sum('leftover' in n for n in labels)}"
          "（どちらも原文を label に残す）")
    with TERMS_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=TERM_FIELDS)
        w.writeheader()
        w.writerows(term_rows())
    print(f"表記ゆれ対応表: {TERMS_CSV.name}")
    write_checks(tap_checks)
    print(f"タップ倍率: 太字の付け漏れを補完 {len(tap_checks)} / 項目に割り当てられない数値 {tap_lost}"
          f" / 該当なしの手動指定 {sorted(set(manual) - manual_used)}")


if __name__ == "__main__":
    main()
