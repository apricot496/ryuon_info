"""icon_imgs/ の画像を複数選択し、指定した RGB 範囲のマスク画像を確認する Streamlit アプリ。

起動: streamlit run chara_info/tools/check_RGB_masked_img_app.py
"""

from pathlib import Path

import numpy as np
import streamlit as st
from PIL import Image

CHARA_DIR = Path(__file__).resolve().parent.parent  # chara_info/
ICON_DIR = CHARA_DIR / "icon_imgs"


@st.cache_data
def list_icons() -> list[str]:
    return sorted(p.name for p in ICON_DIR.glob("*.png"))


@st.cache_data
def load_rgba(name: str) -> np.ndarray:
    return np.array(Image.open(ICON_DIR / name).convert("RGBA"))


def build_mask(
    rgba: np.ndarray,
    r_range: tuple[int, int],
    g_range: tuple[int, int],
    b_range: tuple[int, int],
    ignore_transparent: bool,
    invert: bool,
) -> np.ndarray:
    r, g, b, a = (rgba[..., i] for i in range(4))
    mask = (
        (r >= r_range[0]) & (r <= r_range[1])
        & (g >= g_range[0]) & (g <= g_range[1])
        & (b >= b_range[0]) & (b <= b_range[1])
    )
    if invert:
        mask = ~mask
    if ignore_transparent:
        mask &= a > 0
    return mask


def apply_mask(rgba: np.ndarray, mask: np.ndarray, bg: tuple[int, int, int]) -> np.ndarray:
    out = np.empty((*mask.shape, 3), dtype=np.uint8)
    out[:] = bg
    out[mask] = rgba[..., :3][mask]
    return out


def main() -> None:
    st.set_page_config(page_title="RGB マスク確認", layout="wide")
    st.title("RGB マスク確認")

    icons = list_icons()
    if not icons:
        st.error(f"画像が見つかりません: {ICON_DIR}")
        return

    with st.sidebar:
        st.header("画像選択")
        keyword = st.text_input("ファイル名で絞り込み")
        candidates = [n for n in icons if keyword in n] if keyword else icons
        selected = st.multiselect(f"画像 ({len(candidates)} 件)", candidates)

        st.header("RGB 範囲")
        r_range = st.slider("R", 0, 255, (0, 255))
        g_range = st.slider("G", 0, 255, (0, 255))
        b_range = st.slider("B", 0, 255, (0, 255))

        st.header("オプション")
        invert = st.checkbox("マスクを反転")
        ignore_transparent = st.checkbox("透明ピクセルを除外", value=True)
        bg_hex = st.color_picker("マスク外の背景色", "#000000")
        bg = tuple(int(bg_hex[i : i + 2], 16) for i in (1, 3, 5))
        scale = st.slider("表示倍率", 1, 4, 1)

    if not selected:
        st.info("サイドバーから画像を選択してください。")
        return

    for name in selected:
        rgba = load_rgba(name)
        mask = build_mask(rgba, r_range, g_range, b_range, ignore_transparent, invert)
        width = rgba.shape[1] * scale

        st.subheader(name)
        ratio = mask.sum() / mask.size * 100
        st.caption(f"マスク画素数: {int(mask.sum())} / {mask.size} ({ratio:.1f}%)")

        c1, c2, c3 = st.columns(3)
        c1.image(rgba, caption="元画像", width=width)
        c2.image(mask.astype(np.uint8) * 255, caption="マスク", width=width)
        c3.image(apply_mask(rgba, mask, bg), caption="マスク適用", width=width)
        st.divider()


if __name__ == "__main__":
    main()
