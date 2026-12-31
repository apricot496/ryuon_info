"""icon_imgs/ の全アイコンから属性・タイプを判定し chara_master/master_zokusei_type.csv を作成する。

判定ロジックは dev_test_zokusei_type_check.ipynb と同じ。
実行:
  python chara_info/b_master_03_zokusei_type.py         # 属性・タイプが空欄のアイコンだけ判定（定期実行）
  python chara_info/b_master_03_zokusei_type.py --all   # 全アイコンを再判定
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from rapidocr_onnxruntime import RapidOCR

CHARA_DIR = Path(__file__).resolve().parent
ICON_DIR = CHARA_DIR / "icon_imgs"
NAME_MASTER_CSV = CHARA_DIR / "chara_master" / "master_name.csv"
OUTPUT_CSV = CHARA_DIR / "chara_master" / "master_zokusei_type.csv"

FIELDNAMES = ["character_cd", "character_name", "name_master", "zokusei", "type", "icon_file"]

# ---------------------------------------------------------------- タイプ判定

TYPE_NAMES = ("攻", "防", "回", "補")
TYPE_REPLACEMENTS = {"捕": "補", "补": "補", "囬": "回"}

TYPE_RGB_MIN = (125, 92, 101)  # R, G, B の下限（上限はすべて 255）
TYPE_BOX = (55, 0, 110, 55)  # (left, top, right, bottom)
TYPE_BOX_FALLBACK = (50, 0, 85, 45)  # TYPE_BOX で読めないとき用（レア度文字のノイズを避ける）
TYPE_PAD = 10  # 上記で読めないとき、文字が端に接していても読めるよう黒い余白を足して再試行する

_ocr_engine: RapidOCR | None = None


def get_ocr_engine() -> RapidOCR:
    global _ocr_engine
    if _ocr_engine is None:
        _ocr_engine = RapidOCR()
    return _ocr_engine


def create_type_mask(image: Image.Image, box=TYPE_BOX, rgb_min=TYPE_RGB_MIN) -> Image.Image:
    """RGB が rgb_min〜255 の画素を白、それ以外を黒にした白黒画像を box で切り出して返す。"""
    rgb = np.array(image.convert("RGB").crop(box))
    mask = np.all(rgb >= np.array(rgb_min), axis=-1)
    return Image.fromarray((mask * 255).astype(np.uint8), mode="L")


def normalize_type(text: str) -> str:
    for src, dst in TYPE_REPLACEMENTS.items():
        text = text.replace(src, dst)
    for name in TYPE_NAMES:
        if name in text:
            return name
    return ""


def ocr_text(mask: Image.Image, scale: int = 4) -> str:
    """白黒マスクを拡大して OCR し、検出文字列を連結して返す。"""
    engine = get_ocr_engine()
    big = mask.resize((mask.width * scale, mask.height * scale), Image.NEAREST)
    texts = []
    # 白文字/黒背景で読めなければ反転（黒文字/白背景）でも試す
    for variant in (big, ImageOps.invert(big)):
        result, _ = engine(np.array(variant.convert("RGB")))
        texts = [item[1] for item in result or []]
        if any(normalize_type(t) for t in texts):
            break
    return " ".join(texts)


def judge_type(image: Image.Image) -> str:
    """アイコン画像からタイプ（攻/防/回/補）を判定する。判定できなければ空文字。"""
    for box, pad in ((TYPE_BOX, 0), (TYPE_BOX_FALLBACK, 0), (TYPE_BOX, TYPE_PAD)):
        mask = create_type_mask(image, box)
        if pad:
            mask = ImageOps.expand(mask, border=pad, fill=0)
        type_name = normalize_type(ocr_text(mask))
        if type_name:
            return type_name
    return ""


# ---------------------------------------------------------------- 属性判定

ATTRIBUTE_BOX = (0, 0, 55, 55)  # (left, top, right, bottom)
ATTRIBUTE_CIRCLE = (27, 27, 20)  # 属性マーク内側の円 (中心x, 中心y, 半径)。外側の金枠などを除外する

# 属性ごとの RGB 範囲: ((R_min, R_max), (G_min, G_max), (B_min, B_max))
ATTRIBUTE_RGB_RANGES = {
    "心": ((127, 255), (0, 208), (0, 129)),
    "技": ((0, 136), (62, 255), (0, 170)),
    "体": ((0, 194), (40, 255), (106, 255)),
    "陽": ((175, 255), (210, 255), (0, 180)),
    "陰": ((110, 255), (0, 148), (151, 255)),
}

# その属性のアイコンで円内の範囲に入る画素数の目安。
# 陽の画素は心の範囲にも入り、陽・陰は文字色の面積が小さいため、画素数をこの値で割って比較する。
ATTRIBUTE_REF_PIXELS = {"心": 660, "技": 640, "体": 700, "陽": 290, "陰": 460}


def count_attribute_pixels(
    image: Image.Image, box=ATTRIBUTE_BOX, circle=ATTRIBUTE_CIRCLE
) -> dict[str, int]:
    """box 内の円 circle の中で各属性の RGB 範囲に入る画素数を数える（透明画素は除外）。"""
    rgba = np.array(image.convert("RGBA").crop(box))
    rgb = rgba[..., :3]
    cx, cy, r = circle
    yy, xx = np.mgrid[: rgba.shape[0], : rgba.shape[1]]
    opaque = (rgba[..., 3] > 0) & ((xx - cx) ** 2 + (yy - cy) ** 2 <= r**2)
    counts = {}
    for name, ranges in ATTRIBUTE_RGB_RANGES.items():
        lo = np.array([r[0] for r in ranges])
        hi = np.array([r[1] for r in ranges])
        mask = np.all((rgb >= lo) & (rgb <= hi), axis=-1) & opaque
        counts[name] = int(mask.sum())
    return counts


def judge_attribute(image: Image.Image) -> str:
    """アイコン画像から属性（心/技/体/陽/陰）を判定する。該当画素がなければ空文字。"""
    counts = count_attribute_pixels(image)
    if not any(counts.values()):
        return ""
    return max(counts, key=lambda name: counts[name] / ATTRIBUTE_REF_PIXELS[name])


# ---------------------------------------------------------------- CSV 入出力


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_output(rows: dict[str, dict[str, str]]) -> None:
    with OUTPUT_CSV.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        for cd in sorted(rows):
            writer.writerow({k: rows[cd].get(k, "") for k in FIELDNAMES})


def parse_icon_name(path: Path) -> tuple[str, str]:
    """icon_{cd}_[称号]_{名前}.png → (cd, 名前)"""
    parts = path.stem.split("_", 3)
    character_cd = parts[1]
    character_name = parts[3] if len(parts) > 3 else ""
    return character_cd, character_name


def parse_args(description: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--limit", type=int, default=0, help="新たに判定する最大件数（0は全件）")
    parser.add_argument("--save-every", type=int, default=100, help="途中保存する件数間隔")
    parser.add_argument("--all", action="store_true", help="全アイコンを再判定する（指定なしは空欄のみ）")
    return parser.parse_args()


def run(overwrite: bool, limit: int = 0, save_every: int = 100) -> None:
    """overwrite=True なら全件を再判定、False なら属性・タイプが空欄の行だけ判定する。"""

    names = {row["character_cd"]: row for row in read_csv(NAME_MASTER_CSV)}
    rows = {row["character_cd"]: row for row in read_csv(OUTPUT_CSV)}

    processed = skipped = 0
    for icon_path in sorted(ICON_DIR.glob("icon_*.png")):
        character_cd, name_from_file = parse_icon_name(icon_path)
        old = rows.get(character_cd, {})

        if not overwrite and old.get("zokusei") and old.get("type"):
            skipped += 1
            continue
        if limit and processed >= limit:
            break

        image = Image.open(icon_path)
        master = names.get(character_cd, {})
        rows[character_cd] = {
            "character_cd": character_cd,
            "character_name": master.get("character_name") or name_from_file,
            "name_master": master.get("name_master", ""),
            "zokusei": old.get("zokusei") if not overwrite and old.get("zokusei") else judge_attribute(image),
            "type": old.get("type") if not overwrite and old.get("type") else judge_type(image),
            "icon_file": icon_path.name,
        }
        processed += 1

        if processed % save_every == 0:
            write_output(rows)
            print(f"{processed} 件処理（スキップ {skipped} 件）")

    write_output(rows)

    unknown_zokusei = sum(1 for r in rows.values() if not r.get("zokusei"))
    unknown_type = sum(1 for r in rows.values() if not r.get("type"))
    print(f"完了: 判定 {processed} 件 / スキップ {skipped} 件 / 合計 {len(rows)} 件")
    print(f"属性不明 {unknown_zokusei} 件 / タイプ不明 {unknown_type} 件 → {OUTPUT_CSV}")


if __name__ == "__main__":
    args = parse_args("アイコンから属性・タイプを判定します。")
    run(overwrite=args.all, limit=args.limit, save_every=args.save_every)
