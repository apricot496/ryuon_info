import csv
import json
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).resolve().parent.parent
INPUT_FILES = [
    BASE_DIR / "info.csv",
    BASE_DIR / "maintenance_endings.csv",
]
OUTPUT_CSV = BASE_DIR / "target_body_hit_urls.csv"
TARGET_NAMES = [
    "攻撃の構え",
    "忍耐の陣",
]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
}


def collect_urls() -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    for path in INPUT_FILES:
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                for key in ("url", "URL"):
                    value = (row.get(key) or "").strip()
                    if value and value not in seen:
                        seen.add(value)
                        urls.append(value)
    return urls


def main() -> None:
    urls = collect_urls()
    matched = []

    for url in urls:
        try:
            res = requests.get(url, headers=HEADERS, timeout=30)
            res.raise_for_status()
        except Exception:
            continue

        soup = BeautifulSoup(res.text, "html.parser")
        title = soup.title.get_text(" ", strip=True) if soup.title else ""
        body = soup.get_text(" ", strip=True)
        hits = [name for name in TARGET_NAMES if name in title or name in body]
        if hits:
            matched.append((hits, url))

        time.sleep(0.5)

    with OUTPUT_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["HIT_WORDS", "URL"])
        for hits, url in matched:
            writer.writerow([json.dumps(hits, ensure_ascii=False), url])

    print(f"candidate_urls={len(urls)}")
    print(f"body_hit_count={len(matched)}")
    for hits, url in matched:
        print(f"{hits}\t{url}")


if __name__ == "__main__":
    main()
