import csv
import re
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_INPUT = BASE_DIR / "maintenance_hit_words.csv"


def read_urls(csv_path: Path) -> list[str]:
    urls: list[str] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            url = (row.get("URL") or "").strip()
            if url:
                urls.append(url)
    return urls


def has_ougi_th_table(url: str) -> bool:
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    }
    res = requests.get(url, headers=headers, timeout=30)
    res.raise_for_status()
    soup = BeautifulSoup(res.text, "html.parser")

    for table in soup.find_all("table"):
        for th in table.find_all("th"):
            text = " ".join(th.get_text(" ", strip=True).split())
            if "奥義" in text:
                return True
    return False


def main() -> None:
    csv_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_INPUT
    urls = read_urls(csv_path)
    result = []

    for url in urls:
        if has_ougi_th_table(url):
            result.append(url)
        time.sleep(0.5)

    output_path = csv_path.with_name(csv_path.stem + "_ougi_table_urls.csv")
    with output_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["URL"])
        for url in result:
            writer.writerow([url])

    print(f"input={csv_path}")
    print(f"output={output_path}")
    print(f"matched_count={len(result)}")
    for url in result:
        print(url)


if __name__ == "__main__":
    main()
