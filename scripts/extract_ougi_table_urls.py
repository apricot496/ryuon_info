import csv
import re
import sys
import time
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_INPUT = BASE_DIR / "maintenance_hit_words.csv"
OUTPUT_CSV = BASE_DIR / "ougi_table_urls.csv"


def read_urls(csv_path: Path) -> list[str]:
    urls: list[str] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            url = (row.get("URL") or "").strip()
            if url:
                urls.append(url)
    return urls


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


def has_ougi_table(url: str) -> bool:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    }
    res = requests.get(url, headers=headers, timeout=30)
    res.raise_for_status()
    soup = BeautifulSoup(res.text, "html.parser")

    for table in soup.find_all("table"):
        th_texts = [
            " ".join(th.get_text(" ", strip=True).split())
            for th in table.find_all("th")
        ]
        joined = " ".join(th_texts)
        if "奥義" in joined or "奥義レベル" in joined or "奥義Pt" in joined:
            return True
    return False


def main() -> None:
    csv_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_INPUT
    urls = read_urls(csv_path)
    if not urls:
        urls = fetch_update_urls([1, 2, 3])

    matched = []
    for url in urls:
        if has_ougi_table(url):
            matched.append(url)
        time.sleep(0.5)

    output_path = OUTPUT_CSV if not csv_path.name.endswith(".csv") else csv_path.with_name("ougi_table_urls.csv")
    with output_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["URL"])
        writer.writerows([[u] for u in matched])

    print(f"input={csv_path}")
    print(f"output={output_path}")
    print(f"matched_count={len(matched)}")
    for u in matched:
        print(u)


if __name__ == "__main__":
    main()
