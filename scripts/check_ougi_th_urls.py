import csv
import re
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).resolve().parent.parent
CSV_FILES = [
    BASE_DIR / 'maintenance_hit_words.csv',
    BASE_DIR / 'update_hit_words.csv',
    BASE_DIR / 'ougi_table_urls.csv',
]
OUTPUT_CSV = BASE_DIR / 'ougi_th_table_urls.csv'


def collect_urls() -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    for path in CSV_FILES:
        if not path.exists():
            continue
        with path.open('r', encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            for row in reader:
                for key in ('URL', 'url'):
                    value = (row.get(key) or '').strip()
                    if value and value not in seen:
                        seen.add(value)
                        urls.append(value)
    return urls


def has_ougi_th_table(url: str) -> bool:
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'
    }
    try:
        res = requests.get(url, headers=headers, timeout=30)
        res.raise_for_status()
    except Exception:
        return False
    soup = BeautifulSoup(res.text, 'html.parser')
    for table in soup.find_all('table'):
        for th in table.find_all('th'):
            text = ' '.join(th.get_text(' ', strip=True).split())
            if '奥義レベル' in text:
                return True
    return False


def main() -> None:
    urls = collect_urls()
    matched = []
    for url in urls:
        if has_ougi_th_table(url):
            matched.append(url)
        time.sleep(0.5)

    with OUTPUT_CSV.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        writer.writerow(['URL'])
        for url in matched:
            writer.writerow([url])

    print(f'checked={len(urls)}')
    print(f'matched={len(matched)}')
    for url in matched:
        print(url)


if __name__ == '__main__':
    main()
