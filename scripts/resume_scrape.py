import requests
from bs4 import BeautifulSoup
import csv
import time
from urllib.parse import urljoin, urlparse, parse_qs
import os

BASE = 'https://ryu.sega-online.jp'
LIST_URL = 'https://ryu.sega-online.jp/news/information/?page={}'
INFO_CSV = os.path.join(os.path.dirname(__file__), '..', 'info.csv')


def fetch_list_page(n):
    url = LIST_URL.format(n)
    r = requests.get(url, timeout=10)
    r.raise_for_status()
    return r.text


def parse_list(html):
    soup = BeautifulSoup(html, 'html.parser')
    items = []
    for a in soup.select('a'):
        href = a.get('href')
        if not href:
            continue
        if '/news/' in href or '/information/' in href:
            title = a.get_text(strip=True)
            parent = a.parent
            date = ''
            if parent:
                d = parent.select_one('.date') or parent.select_one('time')
                if d:
                    date = d.get_text(strip=True)
            items.append((date, title, urljoin(BASE, href)))
    # dedupe by url maintaining order
    seen = set()
    out = []
    for d,t,u in items:
        if u in seen:
            continue
        seen.add(u)
        out.append((d,t,u))
    return out


def read_existing():
    rows = []
    if not os.path.exists(INFO_CSV):
        return rows
    with open(INFO_CSV, newline='', encoding='utf-8') as f:
        r = csv.reader(f)
        header = next(r, None)
        for row in r:
            if len(row) >= 3:
                rows.append((row[0], row[1], row[2]))
    return rows


def write_info(rows):
    with open(INFO_CSV, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['date','title','url'])
        for r in rows:
            w.writerow(r)


def max_page_in_rows(rows):
    maxp = 0
    for _,_,u in rows:
        try:
            p = parse_qs(urlparse(u).query).get('page')
            if p:
                n = int(p[0])
                if n > maxp:
                    maxp = n
        except Exception:
            continue
    return maxp


def main():
    existing = read_existing()
    existing_urls = {u for _,_,u in existing}
    start_page = max_page_in_rows(existing) + 1
    if start_page < 1:
        start_page = 1

    if start_page > 64:
        print('All pages already fetched (start_page > 64).')
    else:
        print(f'Starting from page {start_page} to 64')
        new_rows = []
        for n in range(start_page, 65):
            try:
                print(f'Fetching list page {n}')
                html = fetch_list_page(n)
                items = parse_list(html)
                added = 0
                for d,t,u in items:
                    if u in existing_urls:
                        continue
                    existing_urls.add(u)
                    new_rows.append((d,t,u))
                    added += 1
                print(f'Added {added} new items from page {n}')
                time.sleep(0.5)
            except Exception as e:
                print('Error fetching page', n, e)
                break

        combined = existing + new_rows
        # Deduplicate by url preserving first occurrence
        seen = set()
        deduped = []
        for d,t,u in combined:
            if u in seen:
                continue
            seen.add(u)
            deduped.append((d,t,u))

        print(f'Writing {len(deduped)} total rows to info.csv')
        write_info(deduped)

    # Remove rows with empty date
    rows = read_existing()
    filtered = [r for r in rows if r[0] and r[0].strip()]
    removed = len(rows) - len(filtered)
    if removed > 0:
        print(f'Removing {removed} rows with empty date and rewriting info.csv')
        write_info(filtered)
    else:
        print('No empty-date rows found')

    print('Done.')


if __name__ == '__main__':
    main()
