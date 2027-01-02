"""公式ニュースの全記事を raw_news/news_{n}_{カテゴリ}_{title}.html に保存する（途中で止めても続きから再開できる）。

- 最新の記事番号は https://ryu.sega-online.jp/news/ の一覧から調べる
- raw_news/ にファイルがある番号は取得しない。1記事ごとに保存するので、Ctrl+C で止めてよい
- 記事が無い番号（302/404）は raw_news/_missing.csv に記録して次から飛ばす。
  最新から RECHECK 件以内は、番号が先に振られて後から公開されることがあるので毎回調べ直す
- a_raw_02_news.py の news_index.csv で「無い」と分かっている古い番号も飛ばす
- 通信エラーの番号は記録せず、次の実行で取り直す

実行:
  python chara_info/a_raw_04_news_all.py             # 取得していない記事をすべて取得
  python chara_info/a_raw_04_news_all.py --limit 100 # 100件だけ進める
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests
from bs4 import BeautifulSoup

CHARA_DIR = Path(__file__).resolve().parent
RAW_DIR = CHARA_DIR / "raw_news"
MISSING_CSV = RAW_DIR / "_missing.csv"
INDEX_CSV = CHARA_DIR / "news_index.csv"

LIST_URL = "https://ryu.sega-online.jp/news/"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
WORKERS = 2
INTERVAL_SEC = 0.3      # リクエストの開始間隔（全体で）
RECHECK = 100
MAX_ERRORS = 10         # 通信エラーがこの件数続いたら止める
MAX_TITLE_BYTES = 180   # ファイル名の上限（255バイト）に収める

_local = threading.local()
_lock = threading.Lock()
_next_at = 0.0


def get(url: str) -> requests.Response:
    """間隔をあけて取得する。5xx・429 は例外にする"""
    global _next_at
    with _lock:
        wait = max(0.0, _next_at - time.monotonic())
        _next_at = time.monotonic() + wait + INTERVAL_SEC
    time.sleep(wait)
    if not hasattr(_local, "session"):
        _local.session = requests.Session()
        _local.session.headers.update(HEADERS)
    r = _local.session.get(url, timeout=30, allow_redirects=False)
    if r.status_code == 429 or r.status_code >= 500:
        r.raise_for_status()
    return r


def latest_no() -> int:
    nums = [int(n) for n in re.findall(r"/news/(\d+)/", get(LIST_URL).text)]
    if not nums:
        sys.exit("ニュース一覧から記事番号を読めませんでした")
    return max(nums)


def safe_name(text: str) -> str:
    """ファイル名に使えない文字を全角にし、長すぎるものは切る"""
    text = unicodedata.normalize("NFC", re.sub(r"\s+", " ", text)).strip()
    text = text.translate(str.maketrans('\\/:*?"<>|', "＼／：＊？”＜＞｜"))
    return text.encode("utf-8")[:MAX_TITLE_BYTES].decode("utf-8", "ignore").rstrip(". ")


def file_name(n: int, html: bytes) -> str:
    soup = BeautifulSoup(html.decode("utf-8", "replace").replace("--!>", "-->"), "html.parser")
    icon = soup.select_one("article .topicIcon img")
    title = soup.select_one("article header h1")
    title_text = title.get_text(" ", strip=True) if title else ""
    if not title_text and soup.title:
        title_text = soup.title.get_text(strip=True).split("｜『龍が如く")[0]
    category = safe_name(icon.get("alt", "")) if icon else ""
    return f"news_{n}_{category or '不明'}_{safe_name(title_text) or '無題'}.html"


def fetch(n: int) -> tuple[int, int, str]:
    """(番号, ステータス, 保存したファイル名)"""
    r = get(f"{LIST_URL}{n}/")
    if r.status_code != 200:
        return n, r.status_code, ""
    name = file_name(n, r.content)
    tmp = RAW_DIR / f"{n}.part"  # 書き込み中に止めても壊れたファイルを取得済みとみなさない
    tmp.write_bytes(r.content)
    tmp.replace(RAW_DIR / name)
    return n, 200, name


def load_missing(latest: int) -> dict[int, str]:
    missing: dict[int, str] = {}
    for path in (INDEX_CSV, MISSING_CSV):
        if path.exists():
            with path.open(encoding="utf-8-sig", newline="") as f:
                missing.update({int(r["n"]): r["status"] for r in csv.DictReader(f) if r["status"] in ("302", "404")})
    return {n: s for n, s in missing.items() if n <= latest - RECHECK}


def write_missing(missing: dict[int, str]) -> None:
    with MISSING_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["n", "status"])
        w.writerows(sorted(missing.items()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, help="今回調べる番号の上限")
    args = parser.parse_args()

    RAW_DIR.mkdir(exist_ok=True)
    for part in RAW_DIR.glob("*.part"):
        part.unlink()
    latest = latest_no()
    missing = load_missing(latest)
    done = {int(m.group(1)) for p in RAW_DIR.glob("news_*.html") if (m := re.match(r"news_(\d+)_", p.name))}
    todo = [n for n in range(1, latest + 1) if n not in done and n not in missing][: args.limit]
    print(f"最新 {latest} / 取得済み {len(done)} / 記事なし {len(missing)} / 今回 {len(todo)} 件", flush=True)

    saved = errors = streak = 0
    pool = ThreadPoolExecutor(WORKERS)
    try:
        futures = {pool.submit(fetch, n): n for n in todo}
        for i, fut in enumerate(as_completed(futures), 1):
            try:
                n, status, name = fut.result()
            except requests.RequestException as e:
                errors += 1
                streak += 1
                print(f"  news/{futures[fut]}: 取得失敗 {e}", flush=True)
                if streak >= MAX_ERRORS:
                    sys.exit(f"通信エラーが {MAX_ERRORS} 件続いたので止めます。もう一度実行すると続きから始まります")
                continue
            streak = 0
            if name:
                saved += 1
            else:
                missing[n] = str(status)
            if i % 100 == 0:
                print(f"  {i}/{len(todo)} 件（最後に news/{n}）", flush=True)
    except KeyboardInterrupt:
        print("中断しました。もう一度実行すると続きから始まります")
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
        write_missing(missing)
        print(f"保存 {saved} 件 / 失敗 {errors} 件")


if __name__ == "__main__":
    main()
