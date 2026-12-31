"""【手動用】ゲーム内図鑑のスクショから図鑑番号を読み取り chara_master/manual_zukan_no.csv に反映する。

定期実行のパイプライン（a_raw_01〜b_master_04）とは別に、プレイヤーが撮ったスクショがあるときだけ手で実行する。

1. 図鑑画面（ソート: 番号順）のスクショを zukan_screenshots/ に置く（ファイル名は自由）
2. 「No.x」ラベルを OCR で読み、その真上のアイコンを切り出す
3. 図鑑番号の範囲で決まるレア度（RARITY_BY_NO_RANGE）と、属性マーク（b_master_03 の判定）が同じキャラに絞り、icon_imgs/ のアイコンと顔部分（バッジ類を避けた中央下部）を画像比較して最も近いキャラを選ぶ
4. 信頼度が十分なものだけ zukan_no が空欄の行に入れる（入力済みの番号は変更しない）

出力:
- zukan_no_work/zukan_no_master_check.csv … master と同じ列＋判定列。反映後の master の姿をここで確認する
- zukan_no_work/zukan_no_match_result.csv … 検出アイコンごとの全判定結果（低信頼・競合の確認用）
- zukan_crops/                           … スクショから切り出したアイコン（確認アプリ用）

目視確認は manual_zukan_no_check_app.py（streamlit）で行い、NG を付けた組み合わせ
（zukan_no_work/zukan_no_ng.csv）はその番号の候補から外れて次点が選ばれ、低信頼でも OK を付けたもの（zukan_no_ok.csv）は反映対象になる。
アプリの「反映」ボタンは、この判定結果のうち反映可能なものを master に書き込む（--apply と同じ）。
未所持（灰色の「？」）のマスは status=unowned として何もしない。

チェック済みの除外（既定）:
- master に図鑑番号が入っている番号、未所持と判定済みの番号（zukan_no_work/zukan_no_unowned.csv）は照合しない
- ファイル名（0757_0777.png 形式）の範囲がすべてチェック済みのスクショは OCR も行わない
- 全件やり直すとき（新キャラを入手して未所持が減ったときなど）は --all を付ける
- chara_master/manual_zukan_no.csv      … --apply を付けたときだけ更新

実行:
  python chara_info/tools/manual_zukan_no_from_screenshot.py                    # zukan_screenshots/ 内の全画像。チェック用CSVのみ
  python chara_info/tools/manual_zukan_no_from_screenshot.py a.png b.png
  python chara_info/tools/manual_zukan_no_from_screenshot.py --apply            # 確認後、master に反映
  python chara_info/tools/manual_zukan_no_from_screenshot.py --all              # チェック済みも含めて全件照合
"""

from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from rapidocr_onnxruntime import RapidOCR

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # chara_info/ の b_master_03 を読む
from b_master_03_zokusei_type import judge_attribute, judge_type  # noqa: E402

CHARA_DIR = Path(__file__).resolve().parent.parent  # chara_info/
WORK_DIR = CHARA_DIR / "zukan_no_work"  # 照合の作業用CSV（master ではないもの）
ICON_DIR = CHARA_DIR / "icon_imgs"
SCREENSHOT_DIR = CHARA_DIR / "zukan_screenshots"
MASTER_CSV = CHARA_DIR / "chara_master" / "manual_zukan_no.csv"
RESULT_CSV = WORK_DIR / "zukan_no_match_result.csv"
CHECK_CSV = WORK_DIR / "zukan_no_master_check.csv"
ZOKUSEI_CSV = CHARA_DIR / "chara_master" / "master_zokusei_type.csv"
NG_CSV = WORK_DIR / "zukan_no_ng.csv"
OK_CSV = WORK_DIR / "zukan_no_ok.csv"  # 低信頼だが目視で OK にしたもの
UNOWNED_CSV = WORK_DIR / "zukan_no_unowned.csv"  # 未所持と判定済みの番号
CROP_DIR = CHARA_DIR / "zukan_crops"

MASTER_FIELDS = ["character_cd", "character_name", "epithet", "rarity", "zukan_no", "zukan_no_status"]

# zukan_no_status: 確定 = スクショ・ゲーム内で確認済み / 仮 = b_master_04 がリリース順で推定 / 未判明 = 未所持で番号不明
CONFIRMED, PROVISIONAL, UNKNOWN = "確定", "仮", "未判明"


def is_confirmed(row: dict[str, str]) -> bool:
    # zukan_no_status 列が無い古い行で番号があるものは確定扱い
    return bool(row["zukan_no"].strip()) and (row.get("zukan_no_status") or CONFIRMED) == CONFIRMED


def assign_zukan_no(master: list[dict[str, str]], cd: str, no: str) -> tuple[str, str]:
    """照合結果 (cd, no) を master に確定番号として書き込む（master を直接変更）。

    確定済みの番号は変えない。仮番号は上書きし、同じ番号を仮で持つ別キャラからは番号を外す
    （外されたキャラは b_master_04 で振り直す）。戻り値: (status, メモ)
    """
    row = next((r for r in master if r["character_cd"] == cd), None)
    if row is None:
        return "not_in_master", ""
    cur = row["zukan_no"].strip()
    if is_confirmed(row):
        return ("already_set" if cur == no else "master_differs"), ""
    holder = next((r for r in master if r is not row and r["zukan_no"].strip() == no), None)
    notes = []
    if holder is not None:
        if is_confirmed(holder):
            return "no_used_by_other", ""
        holder["zukan_no"], holder["zukan_no_status"] = "", ""
        notes.append(f"仮番号 No.{no} を {holder['character_name']} から外した（b_master_04 で振り直し）")
    if cur and cur != no:
        notes.append(f"仮番号 No.{cur} → 確定 No.{no}")
    row["zukan_no"], row["zukan_no_status"] = no, CONFIRMED
    return "applied", " / ".join(notes)
RESULT_FIELDS = [
    "screenshot", "zukan_no", "zokusei", "character_cd", "character_name", "epithet",
    "score", "margin", "second_cd", "second_name", "status", "method", "crop_file",
]
NG_FIELDS = ["zukan_no", "character_cd"]
CHECK_FIELDS = MASTER_FIELDS + ["match_status", "score", "margin", "second_name", "screenshot"]

LABEL_RE = re.compile(r"N[oO0]\.?\s*(\d+)")

# アイコン内の比較領域（幅・高さに対する割合）。属性/タイプ/レア度/開眼/B1 バッジを避ける
FACE_BOX = (0.22, 0.40, 0.92, 0.92)  # (left, top, right, bottom)
VEC_SIZE = 24

# スクショ上で icon_imgs のアイコン（168px）と同じ範囲になる矩形。セル間隔 pitch に対する割合で持つ
# （pitch=160px のスクショで実測: 左上 = (ラベル中心x - 82, ラベル上端 - 153.5), 拡大率 1.0）
ICON_SITE_PX = 168
ICON_PITCH_PX = 160
ICON_LEFT_RATIO = -82 / ICON_PITCH_PX
ICON_TOP_RATIO = -153.5 / ICON_PITCH_PX
ICON_SIZE_RATIO = ICON_SITE_PX / ICON_PITCH_PX
EDGE_TOLERANCE = 0.08  # 顔部分が画面右端からこの割合（アイコン幅比）まではみ出しても判定する
DEFAULT_PITCH_PER_LABEL_H = 6.0  # 横に並ぶラベルが1つしかないとき用

# 図鑑番号の範囲ごとに主に存在するレア度（121〜448 は SSR が基本だが SR の例外あり: No.124, No.232）。
# 除外はせず、範囲外のレア度の候補はスコアを RARITY_PENALTY 下げる
RARITY_BY_NO_RANGE = [
    (1, 120, {"N", "R", "SR", "SSR"}),
    (121, 448, {"SR", "SSR"}),
    (449, 832, {"KSR"}),
    (833, 1161, {"UR"}),
    (1162, 10**9, {"LR"}),
]


def allowed_rarities(no: int) -> set[str]:
    for lo, hi, rarities in RARITY_BY_NO_RANGE:
        if lo <= no <= hi:
            return rarities
    return set()


RARITY_PENALTY = 0.10

MIN_SCORE = 0.70
MIN_MARGIN = 0.05

# 精密照合（位置固定の比較で低信頼だったものだけ）:
# サイトのアイコンは絵の位置・拡大率が違うもの（コラボ・一部KSRなど）があるため、
# スクショの顔部分をテンプレートにしてサイトのアイコン内を拡大率を変えながら探す
REFINE_SIZE = 84  # 処理を軽くするため縮小して比較する
REFINE_FACE_BOX = (0.28, 0.45, 0.86, 0.86)
REFINE_SCALES = (0.8, 0.87, 0.94, 1.0, 1.07, 1.15, 1.25)
REFINE_MIN_SCORE = 0.80
REFINE_MIN_MARGIN = 0.03

_refine_cache: dict[str, np.ndarray] = {}


def refine_icon_array(path: Path) -> np.ndarray:
    key = str(path)
    if key not in _refine_cache:
        img = Image.open(path).convert("RGB").resize((REFINE_SIZE, REFINE_SIZE), Image.BILINEAR)
        _refine_cache[key] = np.asarray(img, dtype=np.float32)
    return _refine_cache[key]


def refine_scores(icon: Image.Image, icon_paths: list[Path]) -> np.ndarray:
    a = np.asarray(icon.convert("RGB").resize((REFINE_SIZE, REFINE_SIZE), Image.BILINEAR), dtype=np.float32)
    l, t, r, b = (int(REFINE_SIZE * v) for v in REFINE_FACE_BOX)
    tpl = a[t:b, l:r]
    templates = [cv2.resize(tpl, None, fx=sc, fy=sc) for sc in REFINE_SCALES]
    templates = [t for t in templates if t.shape[0] < REFINE_SIZE and t.shape[1] < REFINE_SIZE]
    out = np.full(len(icon_paths), -1.0, dtype=np.float32)
    for i, path in enumerate(icon_paths):
        site = refine_icon_array(path)
        out[i] = max(cv2.minMaxLoc(cv2.matchTemplate(site, t, cv2.TM_CCOEFF_NORMED))[1] for t in templates)
    return out


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


UNOWNED_MAX_SATURATION = 25  # 未所持（灰色の「？」）判定: 顔部分の平均彩度がこれ未満


def is_unowned(icon: Image.Image) -> bool:
    w, h = icon.size
    l, t, r, b = FACE_BOX
    face = icon.crop((int(w * l), int(h * t), int(w * r), int(h * b))).convert("HSV")
    return float(np.asarray(face)[..., 1].mean()) < UNOWNED_MAX_SATURATION


def face_vector(icon: Image.Image) -> np.ndarray:
    w, h = icon.size
    l, t, r, b = FACE_BOX
    face = icon.convert("RGB").crop((int(w * l), int(h * t), int(w * r), int(h * b)))
    v = np.asarray(face.resize((VEC_SIZE, VEC_SIZE), Image.BILINEAR), dtype=np.float32).ravel()
    v -= v.mean()
    n = np.linalg.norm(v)
    return v / n if n else v


def parse_icon_filename(path: Path) -> tuple[str, str, str]:
    """icon_<cd>_[二つ名]_<名前>.png -> (cd, 二つ名, 名前)"""
    m = re.match(r"icon_([^_]+)_\[(.*?)\]_(.*)$", path.stem)
    if m:
        return m.group(1), m.group(2), m.group(3)
    m = re.match(r"icon_([^_]+)_(.*)$", path.stem)  # 二つ名なし（例: icon_cf9290d6_錦山彰(黒)）
    if m:
        return m.group(1), "", m.group(2)
    return path.stem.split("_")[1], "", ""


def list_icon_files() -> list[Path]:
    """icon_imgs/ のアイコン。同じキャラコードのファイルが複数あるとき（改名前の古いファイル等）は新しい方だけ使う"""
    latest: dict[str, Path] = {}
    for path in ICON_DIR.glob("*.png"):
        cd = parse_icon_filename(path)[0]
        if cd not in latest or path.stat().st_mtime > latest[cd].stat().st_mtime:
            latest[cd] = path
    return sorted(latest.values())


def load_icon_index() -> tuple[list[tuple[str, str, str]], np.ndarray]:
    meta, vecs = [], []
    for path in list_icon_files():
        meta.append(parse_icon_filename(path))
        vecs.append(face_vector(Image.open(path)))
    return meta, np.stack(vecs)


def icon_paths_list() -> list[Path]:
    return list_icon_files()


def find_labels(ocr: RapidOCR, image_path: Path) -> list[dict]:
    result, _ = ocr(str(image_path))
    labels = []
    for box, text, _score in result or []:
        m = LABEL_RE.search(text.replace(" ", ""))
        if not m:
            continue
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        labels.append({
            "no": int(m.group(1)),
            "cx": (min(xs) + max(xs)) / 2,
            "top": min(ys),
            "h": max(ys) - min(ys),
        })
    return labels


def estimate_pitch(labels: list[dict]) -> float:
    """同じ行（top がほぼ同じ）で隣り合うラベルの x 間隔の中央値"""
    gaps = []
    for a in labels:
        same_row = [b["cx"] - a["cx"] for b in labels
                    if b is not a and abs(b["top"] - a["top"]) < a["h"] and b["cx"] > a["cx"]]
        if same_row:
            gaps.append(min(same_row))
    if gaps:
        return float(np.median(gaps))
    return float(np.median([lb["h"] for lb in labels])) * DEFAULT_PITCH_PER_LABEL_H


def fill_missing_labels(labels: list[dict], pitch: float, bounds: tuple[int, int] | None = None) -> list[dict]:
    """OCR で読み落としたラベルを補う。

    全行のラベルから列の x 位置を集め、各行で空いている列の番号を同じ行のラベルから推定する
    （行頭・行末の読み落としにも対応）。
    """
    rows: list[list[dict]] = []
    for lb in sorted(labels, key=lambda x: (x["top"], x["cx"])):
        row = next((r for r in rows if abs(r[0]["top"] - lb["top"]) < lb["h"]), None)
        (row.append(lb) if row is not None else rows.append([lb]))

    columns: list[float] = []
    for cx in sorted(lb["cx"] for lb in labels):
        if not columns or cx - columns[-1] > pitch / 2:
            columns.append(cx)

    # 補う範囲: ファイル名（0757_0777.png 形式）の番号範囲、なければ読めた番号の範囲
    lo, hi = bounds or (min(lb["no"] for lb in labels), max(lb["no"] for lb in labels))
    filled = list(labels)
    for row in rows:
        for col_x in columns:
            if any(abs(lb["cx"] - col_x) < pitch / 2 for lb in row):
                continue
            ref = min(row, key=lambda lb: abs(lb["cx"] - col_x))
            no = ref["no"] + round((col_x - ref["cx"]) / pitch)
            # 読めた番号の範囲内だけ補う（最終ページの空きマスに架空の番号を作らない）
            if lo <= no <= hi:
                filled.append({**ref, "no": no, "cx": col_x})
    return filled


def crop_icons(image: Image.Image, labels: list[dict], bounds: tuple[int, int] | None = None) -> list[tuple[int, Image.Image]]:
    pitch = estimate_pitch(labels)
    size = pitch * ICON_SIZE_RATIO
    icons = []
    for lb in fill_missing_labels(labels, pitch, bounds):
        left = lb["cx"] + pitch * ICON_LEFT_RATIO
        top = lb["top"] + pitch * ICON_TOP_RATIO
        # 比較に使う顔部分が画面外なら判定しない（枠の外側のはみ出しは黒で埋まるだけなので可）
        if (left + size * FACE_BOX[0] < 0 or top + size * FACE_BOX[1] < 0
                or left + size * (FACE_BOX[2] - EDGE_TOLERANCE) > image.width):
            continue
        box = tuple(int(round(v)) for v in (left, top, left + size, top + size))
        icons.append((lb["no"], image.crop(box).resize((ICON_SITE_PX, ICON_SITE_PX), Image.BILINEAR)))
    return icons


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("images", nargs="*", type=Path, help="スクショ（省略時は zukan_screenshots/ 内の全画像）")
    parser.add_argument("--apply", action="store_true", help="manual_zukan_no.csv に反映する（省略時はチェック用CSVのみ）")
    parser.add_argument("--all", action="store_true", help="チェック済み（master 入力済み・未所持判定済み）の番号も照合し直す")
    args = parser.parse_args()

    images = args.images or sorted(
        p for p in SCREENSHOT_DIR.glob("*") if p.suffix.lower() in {".png", ".jpg", ".jpeg"}
    )
    if not images:
        print(f"スクショがありません: {SCREENSHOT_DIR}")
        return

    meta, index = load_icon_index()
    icon_paths = icon_paths_list()
    zokusei_by_cd = {r["character_cd"]: r["zokusei"] for r in read_csv(ZOKUSEI_CSV)}
    # 属性が未判定のキャラは候補から外さない
    icon_zokusei = np.array([zokusei_by_cd.get(cd, "") for cd, _, _ in meta])
    type_by_cd = {r["character_cd"]: r["type"] for r in read_csv(ZOKUSEI_CSV)}
    icon_type = np.array([type_by_cd.get(cd, "") for cd, _, _ in meta])
    rarity_by_cd = {r["character_cd"]: r["rarity"] for r in read_csv(MASTER_CSV)}
    icon_rarity = np.array([rarity_by_cd.get(cd, "") for cd, _, _ in meta])
    in_master = np.array([cd in rarity_by_cd for cd, _, _ in meta])
    ng = {(r["zukan_no"], r["character_cd"]) for r in read_csv(NG_CSV)}
    approved = {(r["zukan_no"], r["character_cd"]) for r in read_csv(OK_CSV)}
    ng_by_no: dict[str, set[str]] = {}
    for no_, cd_ in ng:
        ng_by_no.setdefault(no_, set()).add(cd_)
    cd_index = {cd: i for i, (cd, _, _) in enumerate(meta)}
    ocr = RapidOCR()

    # チェック済みの番号: master に入力済み（番号→master 行）と、未所持判定済み
    # 仮番号はチェック済みに含めない（スクショがあれば照合して確定させる）
    master_by_no = {r["zukan_no"].strip(): r for r in read_csv(MASTER_CSV) if is_confirmed(r)}
    known_unowned = set() if args.all else {r["zukan_no"] for r in read_csv(UNOWNED_CSV)}

    def checked_row(image_name: str, no: int) -> dict | None:
        """チェック済みなら照合せずに結果行を返す"""
        if args.all:
            return None
        crop_file = f"{Path(image_name).stem}_{no:04d}.png"
        crop_file = crop_file if (CROP_DIR / crop_file).exists() else ""
        row = master_by_no.get(str(no))
        if row:
            return {"screenshot": image_name, "zukan_no": no, "character_cd": row["character_cd"],
                    "character_name": row["character_name"], "epithet": row["epithet"],
                    "status": "already_set", "method": "skip", "crop_file": crop_file}
        if str(no) in known_unowned:
            return {"screenshot": image_name, "zukan_no": no, "status": "unowned", "method": "skip",
                    "crop_file": crop_file}
        return None

    CROP_DIR.mkdir(exist_ok=True)
    if args.all:
        for old in CROP_DIR.glob("*.png"):
            old.unlink()

    results = []
    skipped_images = 0
    judged = 0
    for image_path in images:
        m_range = re.fullmatch(r"(\d+)_(\d+)", image_path.stem)
        bounds = (int(m_range.group(1)), int(m_range.group(2))) if m_range else None
        if bounds:
            rows = [checked_row(image_path.name, n) for n in range(bounds[0], bounds[1] + 1)]
            if all(rows):
                results.extend(rows)  # 範囲がすべてチェック済みのスクショは OCR もしない
                skipped_images += 1
                continue
        try:
            image = Image.open(image_path)
            image.load()
        except (OSError, ValueError) as e:
            print(f"読み込めないためスキップ: {image_path}（{e}）")
            continue
        labels = find_labels(ocr, image_path)
        for no, icon in crop_icons(image, labels, bounds):
            done = checked_row(image_path.name, no)
            if done:
                results.append(done)
                continue
            judged += 1
            scores = index @ face_vector(icon)
            scores[~in_master] = -1.0  # master に無いアイコン（同じ絵の重複登録など）は反映できないので候補外
            # NG を付けたキャラはこの番号の候補から外す（次点のキャラが選ばれる）
            for ng_cd in ng_by_no.get(str(no), ()):
                if ng_cd in cd_index:
                    scores[cd_index[ng_cd]] = -1.0
            zokusei = judge_attribute(icon.convert("RGB"))
            if zokusei:
                scores = np.where((icon_zokusei == zokusei) | (icon_zokusei == ""), scores, -1.0)
            rarities = allowed_rarities(no)
            scores = np.where(np.isin(icon_rarity, list(rarities)) | (icon_rarity == ""), scores, scores - RARITY_PENALTY)
            first, second = np.argsort(scores)[::-1][:2]
            score, margin = float(scores[first]), float(scores[first] - scores[second])
            ok = score >= MIN_SCORE and margin >= MIN_MARGIN
            method = "fixed"
            if not ok and not is_unowned(icon):
                # 属性・タイプ（攻/防/回/補）が合い、番号帯のレア度のキャラだけを精密照合する
                cand_mask = (scores > -1.0) & np.isin(icon_rarity, list(rarities))
                type_ = judge_type(icon.convert("RGB"))
                if type_:
                    cand_mask &= (icon_type == type_) | (icon_type == "")
                cand = np.where(cand_mask)[0]
                if len(cand) >= 2:
                    rs = refine_scores(icon, [icon_paths[i] for i in cand])
                    o = np.argsort(rs)[::-1]
                    first, second = cand[o[0]], cand[o[1]]
                    score, margin = float(rs[o[0]]), float(rs[o[0]] - rs[o[1]])
                    ok = score >= REFINE_MIN_SCORE and margin >= REFINE_MIN_MARGIN
                    method = "refine+type" if type_ else "refine"
            cd, epithet, name = meta[first]
            crop_file = f"{image_path.stem}_{no:04d}.png"
            icon.convert("RGB").save(CROP_DIR / crop_file)
            status = "ok" if ok else "low_confidence"
            if (str(no), cd) in approved:
                status = "ok"
            if is_unowned(icon):
                status = "unowned"
            results.append({
                "screenshot": image_path.name, "zukan_no": no, "zokusei": zokusei,
                "character_cd": cd, "character_name": name, "epithet": epithet,
                "score": f"{score:.3f}", "margin": f"{margin:.3f}",
                "second_cd": meta[second][0], "second_name": meta[second][2],
                "status": status, "method": method, "crop_file": crop_file,
            })

    # 同じ番号・同じキャラが別々に割り当たったものは競合として反映しない
    by_no, by_cd = {}, {}
    for r in results:
        if r["status"] == "ok":
            by_no.setdefault(r["zukan_no"], set()).add(r["character_cd"])
            by_cd.setdefault(r["character_cd"], set()).add(r["zukan_no"])
    for r in results:
        if r["status"] == "ok" and (len(by_no[r["zukan_no"]]) > 1 or len(by_cd[r["character_cd"]]) > 1):
            r["status"] = "conflict"

    master = read_csv(MASTER_CSV)
    updated = 0
    set_this_run: set[str] = set()
    for r in results:
        if r["status"] != "ok":
            continue
        if r["character_cd"] in set_this_run:
            r["status"] = "duplicate"  # スクショ同士の重なりで同じアイコンを2回読んだもの
            continue
        status, note = assign_zukan_no(master, r["character_cd"], str(r["zukan_no"]))
        if status == "applied":
            set_this_run.add(r["character_cd"])
            status = "applied" if args.apply else "would_apply"
            updated += 1
            if note:
                print(f"No.{r['zukan_no']} {r['character_name']}: {note}")
        r["status"] = status
    used_nos = {row["zukan_no"].strip() for row in master if row["zukan_no"].strip()}

    results.sort(key=lambda r: r["zukan_no"])
    write_csv(RESULT_CSV, RESULT_FIELDS, results)

    # 未所持判定済みの番号を保存（master に番号が入ったものは除く）
    unowned_nos = {str(r["zukan_no"]) for r in results if r["status"] == "unowned"} | known_unowned
    unowned_nos -= set(used_nos)
    write_csv(UNOWNED_CSV, ["zukan_no"], [{"zukan_no": n} for n in sorted(unowned_nos, key=int)])
    if args.apply and updated:
        write_csv(MASTER_CSV, MASTER_FIELDS, master)

    # チェック用: 反映後の master ＋ 判定情報。番号ありを番号順に先頭へ、未入力はその後ろ
    match_by_cd = {r["character_cd"]: r for r in results if r.get("character_cd")}
    check_rows = []
    for row in master:
        r = match_by_cd.get(row["character_cd"], {})
        check_rows.append({
            **row, "match_status": r.get("status", ""), "score": r.get("score", ""),
            "margin": r.get("margin", ""), "second_name": r.get("second_name", ""),
            "screenshot": r.get("screenshot", ""),
        })
    check_rows.sort(key=lambda x: (not x["zukan_no"].strip(), int(x["zukan_no"]) if x["zukan_no"].strip().isdigit() else 0))
    write_csv(CHECK_CSV, CHECK_FIELDS, check_rows)

    counts: dict[str, int] = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print(f"スクショ {len(images)}枚（チェック済みでOCR省略 {skipped_images}枚） / 今回照合 {judged}件 / 全 {len(results)}件: {counts}")
    print(f"master 反映対象 {updated}件{'（反映済み）' if args.apply else '（未反映。確認後 --apply で反映）'}")
    nos = {int(r["zukan_no"]) for r in results}
    unowned = sorted({int(r["zukan_no"]) for r in results if r["status"] == "unowned"})
    print(f"未所持（空欄のまま）: {unowned or 'なし'}")
    if nos:
        gaps = [n for n in range(1, max(nos) + 1) if n not in nos]
        print(f"スクショに無い番号: {gaps or 'なし'}")
    print(f"チェック用: {CHECK_CSV}")
    print(f"判定結果: {RESULT_CSV}")


if __name__ == "__main__":
    main()
