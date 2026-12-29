import csv
import json
import re
import time
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_CSV = BASE_DIR / "update_hit_words.csv"
KEYWORDS = ["奥義", "号令", "バランス", "調整"]


def fetch_update_urls(pages: list[int]) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    }

    for page in pages:
        url = f"https://ryu.sega-online.jp/news/update/?page={page}"
        res = requests.get(url, headers=headers, timeout=30)
        res.raise_for_status()

        soup = BeautifulSoup(res.text, "html.parser")
        for a in soup.find_all("a", href=True):
            href = (a.get("href") or "").strip()
            if not href or "/news/" not in href or "/news/update" in href:
                continue

            full_url = href if href.startswith("http") else urljoin("https://ryu.sega-online.jp", href)
            if not re.search(r"/news/\d+/?$", full_url):
                continue
            if full_url not in seen:
                seen.add(full_url)
                urls.append(full_url)

        time.sleep(0.5)

    return urls


def fetch_article_text(url: str) -> str:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    }
    res = requests.get(url, headers=headers, timeout=30)
    res.raise_for_status()

    soup = BeautifulSoup(res.text, "html.parser")
    body = soup.select_one("article") or soup.select_one("main") or soup.body
    text = body.get_text(" ", strip=True) if body is not None else soup.get_text(" ", strip=True)
    return " ".join(text.split())


def find_hit_words(url: str) -> list[str]:
    text = fetch_article_text(url)
    return [word for word in KEYWORDS if word in text]


def main() -> None:
    urls = fetch_update_urls([1, 2, 3])
    rows = []

    for url in urls:
        hits = find_hit_words(url)
        if hits:
            rows.append({
                "HIT_WORDS": json.dumps(hits, ensure_ascii=False),
                "URL": url,
            })
        time.sleep(0.5)

    with OUTPUT_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["HIT_WORDS", "URL"])
        writer.writeheader()
        writer.writerows(rows)

    print(f"Saved: {OUTPUT_CSV}")
    print(f"Matched rows: {len(rows)}")
    for row in rows[:10]:
        print(row)


if __name__ == "__main__":
    main()
