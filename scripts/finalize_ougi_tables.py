import csv
import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).resolve().parent.parent
INPUT = BASE_DIR / 'ougi_details.csv'
OUTPUT_DIR = BASE_DIR / 'table_html'


def url_number(url: str) -> str:
    m = re.search(r'/news/(\d+)/?$', url)
    return m.group(1) if m else ''


def title_skill_name(title: str) -> str:
    title = (title or '').strip()
    for pat in [r'新奥義[「【](.+?)[」】]', r'奥義[「【](.+?)[」】]']:
        m = re.search(pat, title)
        if m:
            return m.group(1).strip()
    return ''


def skill_name_from_table(table, title='') -> str:
    named = title_skill_name(title)
    if named:
        return named

    text = ' '.join(table.get_text(' ', strip=True).split())
    if 'ボス襲撃pt低下効果' in text:
        return 'ボス貫通強襲'
    if '獲得連撃数' in text or '攻撃時獲得Pt' in text:
        return '連撃連鎖の構え'
    if '攻撃力と獲得連撃数' in text or '迎撃部隊キャラ撃破時の獲得pt' in text:
        return '攻連撃破の陣'
    if '防護の陣' in text or '被ボス襲撃時ダメージ低下' in text:
        return '防護の陣'
    if '撃破の陣' in text:
        return '撃破の陣'
    if '忍耐の陣' in text:
        return '忍耐の陣'
    return 'その他'


def sanitize_filename(value: str) -> str:
    value = value.replace('/', '／')
    value = re.sub(r'[\\:*?"<>|]', '', value)
    return value.strip() or 'ougi'


def build_html(title: str, table) -> str:
    return f'''<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8" />
  <title>{title}</title>
  <style>
    body {{ font-family: sans-serif; margin: 24px; }}
    table {{ border-collapse: collapse; width: min(100%, 900px); }}
    th, td {{ border: 1px solid #999; padding: 8px 10px; text-align: left; vertical-align: top; }}
    th {{ background: #f3f3f3; }}
    td {{ white-space: normal; }}
  </style>
</head>
<body>
  <h1>{title}</h1>
  {table}
</body>
</html>
'''


def extract_tables(url: str):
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
        if '奥義レベル' not in labels:
            continue
        if '上昇量' not in labels and '効果' not in labels:
            continue
        key = str(table)
        if key in seen:
            continue
        seen.add(key)
        tables.append(table)

    if not tables:
        return []

    best_by_skill = {}
    for table in tables:
        skill = skill_name_from_table(table)
        text = ' '.join(table.get_text(' ', strip=True).split())
        score = len(re.findall(r'Lv\.?\s*\d+', text))
        current = best_by_skill.get(skill)
        if current is None or score > current[0] or (score == current[0] and len(text) > len(current[1])):
            best_by_skill[skill] = (score, text, table)

    return [meta[2] for meta in best_by_skill.values()]


def main():
    OUTPUT_DIR.mkdir(exist_ok=True)

    # remove stale outputs
    for path in OUTPUT_DIR.iterdir():
        if path.is_file():
            path.unlink()

    written = []
    with INPUT.open('r', encoding='utf-8', newline='') as f:
        reader = csv.DictReader(f)
        for row in reader:
            url = (row.get('url') or '').strip()
            title = (row.get('title') or '').strip()
            if not url:
                continue
            tables = extract_tables(url)
            if not tables:
                continue
            num = url_number(url)
            for table in tables:
                skill = skill_name_from_table(table, title)
                filename = f'{num}_{sanitize_filename(skill)}_table.html' if num else f'{sanitize_filename(skill)}_table.html'
                out_path = OUTPUT_DIR / filename
                out_path.write_text(build_html(title, table), encoding='utf-8')
                written.append(out_path.name)

    print(f'Generated {len(written)} files in {OUTPUT_DIR}')
    for name in sorted(written):
        print(name)


if __name__ == '__main__':
    main()
