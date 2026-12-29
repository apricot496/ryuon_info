import csv
import re
from pathlib import Path

import requests
from bs4 import BeautifulSoup

BASE_DIR = Path(__file__).resolve().parent.parent
HTML_DIR = BASE_DIR / "table_html"
CANONICAL_CSV = BASE_DIR / "maintenance_hit_words_ougi_table_urls.csv"
SOURCE_CSVS = [
    BASE_DIR / "maintenance_hit_words.csv",
    BASE_DIR / "update_hit_words.csv",
    BASE_DIR / "ougi_table_urls.csv",
]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
}


def sanitize_filename(value: str) -> str:
    value = value.replace("/", "／")
    value = re.sub(r"[\\:*?\"<>|]", "", value)
    return value.strip() or "ougi"


def read_urls(paths: list[Path]) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    for path in paths:
        if not path.exists():
            continue
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                for key in ("URL", "url"):
                    value = (row.get(key) or "").strip()
                    if value and value not in seen:
                        seen.add(value)
                        urls.append(value)
    return urls


def existing_table_numbers() -> set[str]:
    nums: set[str] = set()
    if not HTML_DIR.exists():
        return nums
    for path in HTML_DIR.iterdir():
        if not path.is_file():
            continue
        m = re.search(r"^(\d+)_", path.name)
        if m:
            nums.add(m.group(1))
    return nums


def page_table_for_ougi(soup: BeautifulSoup):
    for table in soup.find_all("table"):
        labels = " ".join(th.get_text(" ", strip=True) for th in table.find_all("th"))
        if "奥義レベル" in labels or ("奥義" in labels and ("レベル" in labels or "上昇量" in labels or "効果" in labels or "必要奥義pt" in labels)):
            return table
    return None


def extract_skill_name(table) -> str:
    text = " ".join(table.get_text(" ", strip=True).split())
    m = re.search(r"奥義\s*([^\n\r]+?)\s*Lv\.?\s*\d+", text)
    if m:
        return m.group(1).strip()

    m = re.search(r"新奥義「(.+?)」|奥義「(.+?)」", text)
    if m:
        return (m.group(1) or m.group(2)).strip()

    for keyword in ["連撃連鎖の構え", "連撃の構え", "攻連撃破の陣", "防護の陣", "撃破の陣", "背水の陣", "ボス貫通強襲"]:
        if keyword in text:
            return keyword
    return "奥義"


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


def append_url_to_csv(url: str) -> None:
    rows: list[str] = []
    if CANONICAL_CSV.exists():
        with CANONICAL_CSV.open("r", encoding="utf-8-sig", newline="") as f:
            rows = [line.strip() for line in f.read().splitlines() if line.strip()]
    if rows and rows[0].upper() == "URL":
        header = rows[0]
        rest = rows[1:]
    else:
        header = "URL"
        rest = rows
    if url in rest:
        return
    with CANONICAL_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        f.write(header + "\n")
        for item in rest:
            f.write(item + "\n")
        f.write(url + "\n")


def main() -> None:
    HTML_DIR.mkdir(exist_ok=True)
    nums = existing_table_numbers()
    urls = read_urls(SOURCE_CSVS)
    for url in urls:
        m = re.search(r"/news/(\d+)/?", url)
        if not m:
            continue
        num = m.group(1)
        if num in nums:
            continue
        try:
            res = requests.get(url, headers=HEADERS, timeout=30)
            res.raise_for_status()
        except Exception:
            continue

        soup = BeautifulSoup(res.text, "html.parser")
        table = page_table_for_ougi(soup)
        if table is None:
            continue

        title = soup.title.get_text(" ", strip=True) if soup.title else "奥義表"
        skill_name = extract_skill_name(table)
        filename = f"{num}_{sanitize_filename(skill_name)}_table.html"
        out_path = HTML_DIR / filename
        out_path.write_text(build_html(title, table), encoding="utf-8")
        append_url_to_csv(url)
        print(f"WROTE {out_path.name} -> {url}")


if __name__ == "__main__":
    main()
