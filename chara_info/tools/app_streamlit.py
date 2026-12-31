from pathlib import Path

import pandas as pd
import streamlit as st


CHARA_DIR = Path(__file__).resolve().parent.parent  # chara_info/
CHARACTER_CSV = CHARA_DIR / "scraped_chara_link.csv"
zokusei_TYPE_CSV = CHARA_DIR / "chara_master" / "master_zokusei_type.csv"
ICON_DIR = CHARA_DIR / "icon_imgs"

RARITY_ORDER = ["N", "R", "SR", "SSR", "KSR", "UR", "LR"]
ATTRIBUTE_OPTIONS = ["心", "技", "体", "陽", "陰"]
TYPE_OPTIONS = ["攻", "防", "回", "補"]


@st.cache_data(ttl=60)
def load_data() -> pd.DataFrame:
    characters = pd.read_csv(CHARACTER_CSV, encoding="utf-8-sig")

    characters["character_cd"] = (
        characters["chara_info_url"]
        .astype(str)
        .str.rstrip("/")
        .str.rsplit("/", n=1)
        .str[-1]
    )

    zokusei_type = pd.read_csv(zokusei_TYPE_CSV, encoding="utf-8-sig")
    zokusei_type = zokusei_type[["character_cd", "zokusei", "type"]].copy()

    characters = characters.merge(zokusei_type, on="character_cd", how="left")

    if "rarity" not in characters.columns:
        characters["rarity"] = ""

    characters["zokusei"] = characters["zokusei"].fillna("").replace("", "未判定")
    characters["type"] = characters["type"].fillna("").replace("", "未判定")
    characters["rarity"] = characters["rarity"].fillna("").replace("", "未判定")

    return characters


st.set_page_config(page_title="キャラクター画像確認", layout="wide")
st.title("キャラクター画像一覧")

characters = load_data()

left, center, right, search = st.columns([1.2, 1.2, 1.2, 2])

with left:
    selected_rarity = st.multiselect("レアリティ", RARITY_ORDER + ["未判定"])
with center:
    selected_attribute = st.multiselect("属性", ATTRIBUTE_OPTIONS + ["未判定"])
with right:
    selected_type = st.multiselect("タイプ", TYPE_OPTIONS + ["未判定"])
with search:
    name_query = st.text_input("名前・二つ名で検索")

filtered = characters.copy()

if selected_rarity:
    filtered = filtered[filtered["rarity"].isin(selected_rarity)]
if selected_attribute:
    filtered = filtered[filtered["zokusei"].isin(selected_attribute)]
if selected_type:
    filtered = filtered[filtered["type"].isin(selected_type)]
if name_query:
    query = name_query.strip()
    filtered = filtered[
        filtered["character_name"].astype(str).str.contains(query, case=False, na=False)
        | filtered["epithet"].astype(str).str.contains(query, case=False, na=False)
    ]

st.caption(f"表示件数: {len(filtered)} / {len(characters)}")

if filtered.empty:
    st.warning("該当するキャラクターがありません。")
else:
    icon_files = {}
    for path in ICON_DIR.glob("*.png"):
        stem = path.stem
        if stem.startswith("icon_"):
            stem = stem[len("icon_"):]
        character_cd = stem.split("_", 1)[0]
        icon_files.setdefault(character_cd, path)

    columns_per_row = 5
    for start in range(0, len(filtered), columns_per_row):
        chunk = filtered.iloc[start:start + columns_per_row]
        cols = st.columns(columns_per_row)

        for col, (_, row) in zip(cols, chunk.iterrows(), strict=False):
            character_cd = row["character_cd"]
            icon_path = ICON_DIR / row["image_filename"]

            if not icon_path.exists():
                icon_path = icon_files.get(character_cd)

            with col:
                if icon_path and icon_path.exists():
                    st.image(str(icon_path), use_container_width=True)
                else:
                    st.info("画像なし")

                st.markdown(f"**{row['character_name']}**")
                if row["epithet"]:
                    st.caption(row["epithet"])

                st.caption(
                    f"レア: {row['rarity']}  属性: {row['zokusei']}  タイプ: {row['type']}"
                )
