import json
import time
from pathlib import Path

import pandas as pd
import requests
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).resolve().parent.parent
INPUT_CSV = BASE_DIR / "maintenance_endings.csv"
OUTPUT_CSV = BASE_DIR / "maintenance_hit_words.csv"
KEYWORDS = ["奥義", "号令", "バランス", "調整"]


def fetch_article_body_text(url: str) -> str:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    }
    res = requests.get(url, headers=headers, timeout=30)
    res.raise_for_status()

    soup = BeautifulSoup(res.text, "html.parser")

    body = soup.select_one("article") or soup.select_one("main") or soup.body
    if body is None:
        return " ".join(soup.get_text(" ", strip=True).split())

    return " ".join(body.get_text(" ", strip=True).split())


def find_hit_words(url: str) -> list[str]:
    text = fetch_article_body_text(url)
    return [word for word in KEYWORDS if word in text]


def main() -> None:
    df = pd.read_csv(INPUT_CSV)
    rows = []

    for _, row in df.iterrows():
        url = str(row["URL"]).strip()
        hits = find_hit_words(url)
        if not hits:
            time.sleep(0.5)
            continue

        rows.append({
            "HIT_WORDS": json.dumps(hits, ensure_ascii=False),
            "URL": url,
        })
        time.sleep(0.5)

    result = pd.DataFrame(rows, columns=["HIT_WORDS", "URL"])
    result.to_csv(OUTPUT_CSV, index=False, encoding="utf-8-sig")

    print(result)
    print(f"saved: {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
