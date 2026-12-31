"""奥義関連ニュースの HTML を取得してキャッシュする（取得済みはスキップ、1秒間隔）。

入力: リポジトリ直下の ougi_links.csv, maintenance_hit_words.csv, update_hit_words.csv, ougi_table_urls.csv
      ＋ このフォルダの extra_urls.csv（手で追加する記事）
出力: chara_info/master_ougi/news_html/{news_no}.html
"""
from __future__ import annotations

import csv
import re
import time
from pathlib import Path

import requests

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / "news_html"
SOURCES = ["ougi_links.csv", "maintenance_hit_words.csv", "update_hit_words.csv", "ougi_table_urls.csv"]
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept-Language": "ja-JP,ja;q=0.9"}


def news_numbers() -> list[int]:
    nums: set[int] = set()
    for p in [ROOT / n for n in SOURCES] + [HERE / "extra_urls.csv"]:
        if p.exists():
            nums.update(int(n) for n in re.findall(r"/news/(\d+)/", p.read_text(encoding="utf-8-sig")))
    return sorted(nums)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    nums = news_numbers()
    print(f"{len(nums)} 件")
    for n in nums:
        path = OUT / f"{n}.html"
        if path.exists():
            continue
        res = requests.get(f"https://ryu.sega-online.jp/news/{n}/", headers=HEADERS, timeout=30)
        if res.ok:
            res.encoding = "utf-8"
            path.write_text(res.text, encoding="utf-8")
        else:
            print("NG", n, res.status_code)
        time.sleep(1)


if __name__ == "__main__":
    main()
