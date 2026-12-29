import csv
import html
import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).resolve().parent.parent
INPUT = BASE_DIR / 'ougi_details.csv'
OUTPUT_DIR = BASE_DIR / 'table_html'


def table_skill_name(table) -> str:
    text = ' '.join(table.get_text(' ', strip=True).split())
    if '攻撃時獲得Pt' in text or '獲得連撃数' in text:
        return '連撃連鎖の構え'
    if '攻撃力と獲得連撃数' in text or '迎撃部隊キャラ撃破時の獲得pt' in text:
        return '攻連撃破の陣'
    if 'ボス襲撃pt低下効果' in text:
        return 'ボス貫通強襲'
    return 'その他'


def sanitize_filename(value: str) -> str:
    value = value.replace('/', '／')
    value = re.sub(r'[\\:*?"<>|]', '', value)
    value = value.strip()
    return value or 'ougi'


def choose_best_tables(tables):
    best = {}
    for table in tables:
        skill = table_skill_name(table)
        text = ' '.join(table.get_text(' ', strip=True).split())
        score = len(re.findall(r'Lv\.?\s*\d+', text))
        key = skill
        current = best.get(key)
        if current is None:
            best[key] = (table, score, text)
            continue
        _, current_score, current_text = current
        if score > current_score or (score == current_score and len(text) > len(current_text)):
            best[key] = (table, score, text)
    return list(dict.fromkeys(table for table, _, _ in best.values()))


def extract_target_tables_from_url(url: str):
    try:
        res = requests.get(url, timeout=20)
        res.raise_for_status()
    except Exception:
        return []

    soup = BeautifulSoup(res.text, 'html.parser')
    tables = []
    seen = set()
    for table in soup.select('table'):
        headers = [th.get_text(' ', strip=True) for th in table.select('tr th')]
        labels = ' '.join(headers)
        if '奥義レベル' in labels and ('上昇量' in labels or '効果' in labels):
            html_str = str(table)
            if html_str in seen:
                continue
            seen.add(html_str)
            tables.append(table)
    return choose_best_tables(tables)


def build_table_only_html(title: str, table) -> str:
    return f'''<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8" />
  <title>{html.escape(title)}</title>
  <style>
    body {{ font-family: sans-serif; margin: 24px; }}
    table {{ border-collapse: collapse; width: min(100%, 900px); }}
    th, td {{ border: 1px solid #999; padding: 8px 10px; text-align: left; vertical-align: top; }}
    th {{ background: #f3f3f3; }}
  </style>
</head>
<body>
  <h1>{html.escape(title)}</h1>
  {table}
</body>
</html>
'''


def parse_levels(text: str):
    rows = []
    seen = set()
    pattern = re.compile(
        r'Lv\.?(\d+)\s*(?:\||\n|\r\n|\s)*'
        r'(?:必要奥義pt\s*[:：]\s*(\d+)\s*)?'
        r'(.*?)(?=(?:\s*Lv\.?\s*\d+\s*(?:\||\n|\r\n)|\s*※|\s*\Z))',
        re.DOTALL,
    )
    for m in pattern.finditer(text):
        level = m.group(1)
        req_cost = m.group(2) or ''
        cell = (m.group(3) or '').strip()
        if not cell:
            continue
        if '奥義レベル' in cell or '上昇率' in cell:
            continue
        cell = re.sub(r'^\s*必要奥義pt\s*[:：]\s*\d+\s*', '', cell)
        cell = re.sub(r'\s+', ' ', cell).strip()
        if not cell:
            continue
        key = (level, req_cost, cell)
        if key in seen:
            continue
        seen.add(key)
        rows.append((level, req_cost, cell))
    return rows


def extract_table_blocks(text: str):
    blocks = []
    parts = re.split(r'(?=奥義レベル)', text)
    for part in parts:
        chunk = part.strip()
        if not chunk or '奥義レベル' not in chunk:
            continue
        if not re.search(r'Lv\.?\s*\d+', chunk) and '必要奥義pt' not in chunk:
            continue
        if len(parse_levels(chunk)) == 0:
            continue
        blocks.append(chunk)
    return blocks


def build_html(title: str, rows):
    head = ''.join(
        f'<tr><th>{html.escape(str(level))}</th><th>{html.escape(str(req))}</th><td>{html.escape(effect)}</td></tr>'
        for level, req, effect in rows
    )
    return f'''<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8" />
  <title>{html.escape(title)}</title>
  <style>
    body {{ font-family: sans-serif; margin: 24px; }}
    table {{ border-collapse: collapse; width: min(100%, 1200px); }}
    th, td {{ border: 1px solid #999; padding: 8px 10px; text-align: left; vertical-align: top; }}
    th {{ background: #f3f3f3; }}
    td {{ white-space: normal; }}
  </style>
</head>
<body>
  <h1>{html.escape(title)}</h1>
  <table>
    <thead>
      <tr><th>レベル</th><th>必要奥義pt</th><th>効果</th></tr>
    </thead>
    <tbody>
      {head}
    </tbody>
  </table>
</body>
</html>
'''


def url_number(url: str) -> str:
    m = re.search(r'/news/(\d+)/?$', url)
    return m.group(1) if m else ''


def main():
    OUTPUT_DIR.mkdir(exist_ok=True)
    with INPUT.open('r', encoding='utf-8', newline='') as f:
        reader = csv.DictReader(f)
        for row in reader:
            url = (row.get('url') or '').strip()
            title = (row.get('title') or '').strip()
            if not url:
                continue
            tables = extract_target_tables_from_url(url)
            if not tables:
                continue

            num = url_number(url)
            if len(tables) == 1:
                filename = f'{num}_table.html' if num else 'table.html'
                out_path = OUTPUT_DIR / filename
                out_path.write_text(build_table_only_html(title, tables[0]), encoding='utf-8')
                print(f'Wrote {out_path.name} from {url}')
                continue

            for idx, table in enumerate(tables, start=1):
                skill = sanitize_filename(table_skill_name(table))
                filename = f'{num}_{idx}_{skill}_table.html' if num else f'{idx}_{skill}_table.html'
                out_path = OUTPUT_DIR / filename
                out_path.write_text(build_table_only_html(title, table), encoding='utf-8')
                print(f'Wrote {out_path.name} from {url}')

    print(f'Output directory: {OUTPUT_DIR}')


if __name__ == '__main__':
    main()
