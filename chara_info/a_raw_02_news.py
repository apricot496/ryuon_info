"""新しいニュース記事を取得し、奥義・キャラ更新に関係する記事を保存して、取り直すキャラの候補を出す（差分のみ）。

1. news_index.csv（取得済み記事の一覧）の最新記事番号から少し戻ったところ（START_BACK 件前）から
   https://ryu.sega-online.jp/news/{n}/ を順に取得する。記事が無い番号（302/404）が MAX_MISSING 件続いたら止める。
   一覧で 200（取得済み）の番号は取り直さない。
2. 本文に SAVE_RE（奥義・調整・不具合・特性・絶技 など）が含まれる記事は news_html/{n}.html に保存する
   （b_master_07_ougi.py が奥義の履歴に使う）。
3. タイトルが UPDATE_TITLE_RE（メンテナンス終了・調整・不具合・特性・絶技 など）の記事で、
   本文に出てくるキャラ（「[二つ名]名前」または「名前(〇〇)」）を refetch_queue.csv に追加する。
   a_raw_03_refetch_updated.py --auto がキャラページを取り直す（中身が同じなら old/ に残さない）。
   ※ ガチャ・イベントの紹介記事は対象外（新キャラは a_raw_01 が取得する）

実行:
  python chara_info/a_raw_02_news.py              # 取得 → 保存 → 候補追加
  python chara_info/a_raw_02_news.py --from 5600  # 指定の記事番号から取得（取り直し・検証用）
  python chara_info/a_raw_02_news.py --dry-run    # 保存しない
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
import time
import unicodedata
from datetime import date
from pathlib import Path

import requests
from bs4 import BeautifulSoup

CHARA_DIR = Path(__file__).resolve().parent
NEWS_HTML_DIR = CHARA_DIR / "news_html"
INDEX_CSV = CHARA_DIR / "news_index.csv"
QUEUE_CSV = CHARA_DIR / "refetch_queue.csv"
CHARA_TABLE = CHARA_DIR / "chara_master" / "master_chara_table.csv"

NEWS_URL = "https://ryu.sega-online.jp/news/{n}/"
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
SLEEP_SEC = 0.5
MAX_MISSING = 20
START_BACK = 30  # 予告記事など、番号が先に振られて後から公開される記事に備えて戻る件数

SAVE_RE = re.compile(r"奥義|号令|調整|不具合|特性|絶技|性能|アップデート内容|メンテナンス終了")
UPDATE_TITLE_RE = re.compile(r"メンテナンス終了|調整|不具合|修正|特性|絶技|性能|アップデート")

INDEX_FIELDS = ["n", "status", "date", "title", "saved"]
QUEUE_FIELDS = ["character_cd", "character_name", "news_no", "news_date", "news_title",
                "detected_date", "status", "attempts", "last_try"]


def normalize(text: str) -> str:
    """全角→半角（［］→[]、（）→() など）、空白を除く"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def fetch(session: requests.Session, n: int) -> tuple[dict, str]:
    """(一覧の行, html)。記事が無ければ html は空"""
    r = session.get(NEWS_URL.format(n=n), timeout=30, allow_redirects=False)
    if r.status_code != 200:
        return {"n": n, "status": r.status_code, "date": "", "title": "", "saved": ""}, ""
    r.encoding = "utf-8"
    soup = BeautifulSoup(r.text, "html.parser")
    t = soup.find("time")
    row = {
        "n": n, "status": 200, "date": (t.get("datetime") or "")[:10] if t else "",
        "title": soup.title.get_text(strip=True).split("｜")[0] if soup.title else "", "saved": "",
    }
    return row, r.text


def body_text(html: str) -> str:
    soup = BeautifulSoup(html.replace("--!>", "-->"), "html.parser")  # 崩れたコメントの読み方を環境でそろえる
    content = soup.select_one("section.contents") or soup.select_one("article") or soup.body or soup
    for side in content.select(".blockSide"):
        side.decompose()
    return content.get_text(" ", strip=True)


def chara_keys() -> tuple[list[tuple[str, str, str]], list[tuple[str, str, str]]]:
    """(二つ名付きキー, 名前だけのキー)。各要素は (照合キー, character_cd, character_name)。
    名前だけのキーは名前に (〇〇) が付くキャラのみ（「摩耶(聖夜)」のように二つ名なしで列挙される記事用）"""
    full, bare = [], []
    for r in read_csv(CHARA_TABLE):
        name = normalize(r["character_name"])
        if r.get("epithet"):
            full.append((f"[{normalize(r['epithet'])}]{name}", r["character_cd"], r["character_name"]))
        if "(" in name:
            bare.append((name, r["character_cd"], r["character_name"]))
    return full, bare


def find_charas(text: str, keys) -> dict[str, str]:
    """本文に出てくるキャラ。二つ名で特定できた名前は、名前だけのキーで同名の別キャラを拾わない"""
    full, bare = keys
    t = normalize(text).replace("「", "[").replace("」", "]")  # 「二つ名」名前 の書き方もある
    found = {cd: name for key, cd, name in full if key in t}
    named = {normalize(n) for n in found.values()}
    for key, cd, name in bare:
        if key in t and key not in named:
            found[cd] = name
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--from", dest="start", type=int, help="この記事番号から取得する")
    parser.add_argument("--dry-run", action="store_true", help="保存しない")
    args = parser.parse_args()

    index = {int(r["n"]): r for r in read_csv(INDEX_CSV)}
    last_ok = max((n for n, r in index.items() if r["status"] == "200"), default=0)
    if not last_ok and not args.start:
        sys.exit(f"{INDEX_CSV} がありません。--from で開始番号を指定してください")
    n = args.start or max(1, last_ok - START_BACK)

    session = requests.Session()
    session.headers.update(HEADERS)
    keys = chara_keys()
    queue = read_csv(QUEUE_CSV)
    queued = {(q["character_cd"], q["news_no"]) for q in queue}
    today = date.today().isoformat()
    fetched = saved = added = 0
    missing = 0
    while missing < MAX_MISSING:
        if index.get(n, {}).get("status") == "200" and not args.start:
            n += 1
            missing = 0
            continue
        try:
            row, html = fetch(session, n)
        except requests.RequestException as e:
            print(f"  news/{n}: 取得失敗 {e}")
            row, html = {"n": n, "status": 0, "date": "", "title": "", "saved": ""}, ""
        time.sleep(SLEEP_SEC)
        if not html:
            if n > last_ok:
                missing += 1
            else:
                index.setdefault(n, row)
            n += 1
            continue
        missing = 0
        fetched += 1
        text = body_text(html)
        if SAVE_RE.search(text):
            row["saved"] = "1"
            saved += 1
            if not args.dry_run:
                NEWS_HTML_DIR.mkdir(exist_ok=True)
                (NEWS_HTML_DIR / f"{n}.html").write_text(html, encoding="utf-8")
        if UPDATE_TITLE_RE.search(row["title"]):
            for cd, name in find_charas(text, keys).items():
                if (cd, str(n)) in queued:
                    continue
                queued.add((cd, str(n)))
                queue.append({"character_cd": cd, "character_name": name, "news_no": n, "news_date": row["date"],
                              "news_title": row["title"], "detected_date": today, "status": "pending",
                              "attempts": 0, "last_try": ""})
                added += 1
                print(f"  候補: {name}（news/{n} {row['title']}）")
        print(f"news/{n} {row['date']} {row['title']}{'  [保存]' if row['saved'] else ''}")
        index[n] = row
        n += 1

    print(f"取得 {fetched} 件 / 保存 {saved} 件 / 取り直し候補の追加 {added} 件")
    if args.dry_run:
        print("--dry-run のため保存しません")
        return
    write_csv(INDEX_CSV, INDEX_FIELDS, [index[k] for k in sorted(index)])
    write_csv(QUEUE_CSV, QUEUE_FIELDS, queue)


if __name__ == "__main__":
    main()
