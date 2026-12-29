import csv
import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).resolve().parent.parent
TABLE_HTML_DIR = BASE_DIR / "table_html"
OUTPUT_CSV = BASE_DIR / "maintenance_hit_words_ougi_table_urls.csv"


def extract_table_html_urls() -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()

    if not TABLE_HTML_DIR.exists():
        return urls

    for path in sorted(TABLE_HTML_DIR.glob("*.html"), key=lambda p: p.name):
        m = re.match(r"^(\d+)", path.name)
        if not m:
            continue
        num = m.group(1)
        url = f"https://ryu.sega-online.jp/news/{num}/"
        if url not in seen:
            seen.add(url)
            urls.append(url)

    return urls


def main() -> None:
    urls = extract_table_html_urls()
    with OUTPUT_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["URL"])
        for url in urls:
            writer.writerow([url])

    print(f"output={OUTPUT_CSV}")
    print(f"count={len(urls)}")
    for url in urls:
        print(url)


if __name__ == "__main__":
    main()
