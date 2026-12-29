import requests
from bs4 import BeautifulSoup
import csv
import time
from urllib.parse import urljoin

BASE = 'https://ryu.sega-online.jp'
LIST_URL = 'https://ryu.sega-online.jp/news/information/?page={}'

def fetch_list_page(n):
    url = LIST_URL.format(n)
    r = requests.get(url, timeout=10)
    r.raise_for_status()
    return r.text

def parse_list(html):
    soup = BeautifulSoup(html, 'html.parser')
    items = []
    # find article list items
    for a in soup.select('a'):
        href = a.get('href')
        if not href:
            continue
        # candidate: article links often contain '/news/' or '/information/'
        if '/news/' in href or '/information/' in href:
            title = a.get_text(strip=True)
            # try to find date nearby
            parent = a.parent
            date = ''
            if parent:
                d = parent.select_one('.date') or parent.select_one('time')
                if d:
                    date = d.get_text(strip=True)
            items.append((title, urljoin(BASE, href), date))
    # dedupe by url
    seen = set()
    out = []
    for t,u,d in items:
        if u in seen:
            continue
        seen.add(u)
        out.append((d,t,u))
    return out

def save_info_csv(rows, path='info.csv'):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['date','title','url'])
        for r in rows:
            w.writerow(r)


def fetch_article(url):
    r = requests.get(url, timeout=10)
    r.raise_for_status()
    return r.text


def extract_ougi_effects(html):
    soup = BeautifulSoup(html, 'html.parser')
    text = soup.get_text('\n')
    results = []
    # look for lines mentioning レベル or Lv or 効果
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if 'レベル' in line or 'Lv' in line or '効果' in line or '奥義' in line:
            results.append(line)
    # if none found, fallback to first 20 chars of body
    if not results:
        main = soup.select_one('main') or soup.select_one('.article') or soup.body
        if main:
            results = [main.get_text('\n').strip()[:1000]]
    return results


def main():
    all_items = []
    for n in range(1,65):
        try:
            print(f'Fetching list page {n}')
            html = fetch_list_page(n)
            items = parse_list(html)
            print(f'Found {len(items)} candidates on page {n}')
            all_items.extend(items)
            time.sleep(0.5)
        except Exception as e:
            print('Error fetching page', n, e)

    # save info.csv
    save_info_csv(all_items)
    print('Saved info.csv with', len(all_items), 'rows')

    # filter titles that contain 奥義
    ougi_rows = [r for r in all_items if '奥義' in r[1] or '奥義' in r[0] or '奥義' in r[2]]
    # Note: parse_list stored rows as (date,title,url)
    ougi_rows = [r for r in all_items if '奥義' in (r[1] + r[0])]

    print('奥義候補:', len(ougi_rows))

    # fetch each and extract effects
    with open('ougi_details.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['title','url','extracted'])
        for date, title, url in ougi_rows:
            try:
                print('Fetching article', title)
                art = fetch_article(url)
                effects = extract_ougi_effects(art)
                w.writerow([title, url, '\n'.join(effects)])
                time.sleep(0.5)
            except Exception as e:
                print('Error fetching article', url, e)

    print('Finished. Outputs: info.csv, ougi_details.csv')

if __name__ == '__main__':
    main()
