import csv
import os
import re

BASE_DIR = os.path.dirname(__file__)
INPUT = os.path.join(BASE_DIR, '..', 'ougi_details.csv')
OUTPUT = os.path.join(BASE_DIR, '..', 'ougi_record.csv')


def parse_date_from_title(title: str) -> str:
    m = re.match(r'^(\d{4}年\d{1,2}月\d{1,2}日\s+\d{1,2}:\d{2})', title)
    return m.group(1) if m else ''


def parse_ougi_name(text: str, title: str) -> str:
    for pat in [r'新奥義[「【](.+?)[」】]', r'奥義[「【](.+?)[」】]']:
        m = re.search(pat, text)
        if m:
            return m.group(1).strip()
    for pat in [r'新奥義[「【](.+?)[」】]', r'奥義[「【](.+?)[」】]']:
        m = re.search(pat, title)
        if m:
            return m.group(1).strip()
    return ''


def parse_levels(text: str):
    rows = []
    seen = set()

    # Match entire block for each level, e.g.:
    # Lv.1
    # 必要奥義pt：115
    # 敵連合...攻撃力を6%上昇させてボス襲撃を行う
    # until the next Lv.N or the footer marker.
    pattern = re.compile(
        r'Lv\.?\s*(\d+)\s*(?:\||\n|\r\n|\s)*'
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

    if rows:
        return rows

    # fallback: keep the original 3-line extraction for plain text pages
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for i, line in enumerate(lines):
        if not re.match(r'^(?:Lv\.?\s*\d+|レベル\s*\d+)$', line):
            continue
        level = re.search(r'(\d+)', line).group(1)
        eff = []
        req = ''
        for j in range(i + 1, min(i + 4, len(lines))):
            nxt = lines[j]
            if re.match(r'^(?:Lv\.?\s*\d+|レベル\s*\d+)$', nxt):
                break
            if '必要奥義pt' in nxt:
                m = re.search(r'必要奥義pt\s*[:：]\s*(\d+)', nxt)
                if m:
                    req = m.group(1)
                continue
            eff.append(nxt)
        effect = ' '.join(eff).strip()
        if effect or req:
            rows.append((level, req, effect))
    return rows


def main():
    if not os.path.exists(INPUT):
        print(f'input not found: {INPUT}')
        return

    records = []
    with open(INPUT, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            title = (row.get('title') or '').strip()
            url = (row.get('url') or '').strip()
            extracted = (row.get('extracted') or '').strip()
            if not extracted:
                continue

            date = parse_date_from_title(title)
            name = parse_ougi_name(extracted, title)
            if not name:
                continue
            for level, req_cost, effect in parse_levels(extracted):
                records.append({
                    'date': date,
                    '奥義名': name,
                    'レベル': level,
                    '必要奥義pt': req_cost,
                    '効果': effect,
                    'URL': url,
                })

    seen = set()
    unique = []
    for rec in records:
        key = (rec['date'], rec['奥義名'], rec['レベル'], rec['URL'])
        if key in seen:
            continue
        seen.add(key)
        unique.append(rec)

    with open(OUTPUT, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=['date', '奥義名', 'レベル', '必要奥義pt', '効果', 'URL'])
        writer.writeheader()
        writer.writerows(unique)

    print(f'Wrote {OUTPUT} with {len(unique)} rows')


if __name__ == '__main__':
    main()
