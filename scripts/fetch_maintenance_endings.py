import re
from pathlib import Path
from urllib.parse import urljoin

import pandas as pd
import requests
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_CSV = BASE_DIR / "maintenance_endings.csv"
BASE_URL = "https://ryu.sega-online.jp/news/maintenance/?page={page}"
TITLE_KEYWORD = "メンテナンス終了のお知らせ"


def extract_title(text: str) -> str:
    """リンク本文から表題だけを抽出する。"""
    cleaned = " ".join(text.split())
    match = re.search(
        r"(?P<title>(?:\d{4}年)?\d{1,2}[\/月]\d{1,2}(?:日)?\s*メンテナンス終了のお知らせ|\d{1,2}月\d{1,2}日\s*メンテナンス終了のお知らせ)",
        cleaned,
    )
    if match:
        return match.group("title").strip()

    # フォールバック: 「... 3/16 メンテナンス終了のお知らせ」などの形でタイトルが含まれる場合
    idx = cleaned.find(TITLE_KEYWORD)
    if idx != -1:
        prefix = cleaned[:idx].strip()
        if prefix:
            return re.sub(r"^(?:\d{4}年|\d{1,2}月|\d{1,2}/)?", "", prefix).strip() + " " + TITLE_KEYWORD
    return TITLE_KEYWORD


def fetch_maintenance_endings(page: int = 1) -> pd.DataFrame:
    url = BASE_URL.format(page=page)
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    }
    res = requests.get(url, headers=headers, timeout=30)
    res.raise_for_status()

    soup = BeautifulSoup(res.text, "html.parser")
    records = []
    seen = set()

    for a in soup.find_all("a", href=True):
        text = " ".join(a.get_text(" ", strip=True).split())
        href = a.get("href", "").strip()

        if not href or TITLE_KEYWORD not in text:
            continue

        title = extract_title(text)
        if not title:
            continue

        full_url = urljoin("https://ryu.sega-online.jp", href)
        key = (title, full_url)
        if key in seen:
            continue
        seen.add(key)
        records.append({"表題": title, "URL": full_url})

    df = pd.DataFrame(records, columns=["表題", "URL"])
    return df.drop_duplicates().reset_index(drop=True)


def fetch_all_maintenance_endings(pages=range(1, 71)) -> pd.DataFrame:
    frames = []
    for page in pages:
        df = fetch_maintenance_endings(page=page)
        if not df.empty:
            frames.append(df)

    if not frames:
        return pd.DataFrame(columns=["表題", "URL"])

    combined = pd.concat(frames, ignore_index=True)
    return combined.drop_duplicates(subset=["表題", "URL"]).reset_index(drop=True)


def main() -> None:
    df = fetch_all_maintenance_endings(range(1, 71))
    df.to_csv(OUTPUT_CSV, index=False, encoding="utf-8-sig")
    print(df)
    print(f"CSV saved: {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
