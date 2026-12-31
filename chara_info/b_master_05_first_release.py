"""キャラの初登場日マスタ（master_first_release.csv）に新規キャラの初登場日を追加する（差分のみ）。

master_first_release.csv に記録済みの最新の記事番号（news_no）から少し戻ったところ
（START_BACK 件前）から最新まで https://ryu.sega-online.jp/news/{n}/ を取得し、
初登場日が空欄のキャラ（b_master_04 で追加された新規キャラなど）だけを照合する。
記録済みのキャラの初登場日は変えない（図鑑番号・名前・二つ名・レアリティは master_zukan_no に合わせて更新）。
記事が無い番号（302/404）が MAX_MISSING 件続いたら最新まで取得したとみなす。

使い方:
  python b_master_05_first_release.py            # 取得 → 照合 → マスタ更新
  python b_master_05_first_release.py --dry-run  # 保存しない

照合（空白を除き、全角・半角をそろえて比較）:
  new      「[二つ名]キャラ名 NEW!」（新キャラ紹介。これがあれば最優先）
  full     「[二つ名]キャラ名」（例: SSR［夜明け呼ぶ乱舞］斎藤 一(決戦)）
  epithet  「[二つ名]」だけ（二つ名が master 内で一意のときのみ。full が無いときに使う）
  name_new / name  二つ名の無いキャラ: 「レアリティ名前 NEW!」→「レアリティ名前」
  fixed    図鑑番号 71 以下（初期リリースキャラ、INITIAL_RELEASE_DATE 固定）
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
import time
import unicodedata
from pathlib import Path

import requests
from bs4 import BeautifulSoup

CHARA_DIR = Path(__file__).resolve().parent
MASTER_CSV = CHARA_DIR / "chara_master" / "master_zukan_no.csv"
OUTPUT_CSV = CHARA_DIR / "chara_master" / "master_first_release.csv"

NEWS_URL = "https://ryu.sega-online.jp/news/{n}/"
SLEEP_SEC = 0.25
MAX_MISSING = 50
START_BACK = 30  # 予告記事などに備え、記録済みの最新記事番号からこの件数だけ戻って取得する
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

INITIAL_MAX_ZUKAN_NO = 71
INITIAL_RELEASE_DATE = "2018-11-21"

OUTPUT_FIELDS = ["character_cd", "character_name", "epithet", "rarity", "zukan_no",
                 "first_date", "match_type", "news_no", "news_title"]
MASTER_SYNC_FIELDS = ["character_name", "epithet", "rarity", "zukan_no"]


def normalize(text: str) -> str:
    """全角→半角（［］→[]、（）→() など）、空白を除く"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def fetch_page(session: requests.Session, n: int) -> dict:
    r = session.get(NEWS_URL.format(n=n), timeout=30, allow_redirects=False)
    if r.status_code != 200:
        return {"n": n, "status": r.status_code}
    r.encoding = "utf-8"
    soup = BeautifulSoup(r.text, "html.parser")
    content = soup.select_one("section.contents") or soup.body
    for side in content.select(".blockSide"):
        side.decompose()
    t = soup.find("time")
    date = (t.get("datetime") or "")[:10] if t else ""
    title = soup.title.get_text(strip=True).split("｜")[0] if soup.title else ""
    return {"n": n, "status": 200, "date": date, "title": title, "text": content.get_text(" ", strip=True)}


def fetch_news(start_n: int) -> list[dict]:
    """start_n から、記事なしが MAX_MISSING 件続くまで取得する"""
    session = requests.Session()
    session.headers.update(HEADERS)
    pages, n, missing = [], start_n, 0
    while missing < MAX_MISSING:
        try:
            page = fetch_page(session, n)
        except requests.RequestException as e:
            print(f"  news/{n}: 取得失敗 {e}")
            page = {"n": n, "status": 0}
        if page["status"] == 200:
            pages.append(page)
            missing = 0
        else:
            missing += 1
        time.sleep(SLEEP_SEC)
        n += 1
    last = pages[-1]["n"] if pages else None
    print(f"news/{start_n}〜 取得: 記事 {len(pages)} 件（最新 news/{last}）")
    return pages


def find_first(row: dict[str, str], texts: list[tuple[dict, str]], epithet_count: dict[str, int]):
    epithet, name = normalize(row["epithet"]), normalize(row["character_name"])
    if epithet:
        full = f"[{epithet}]{name}"
        found = next(((p, "new") for p, t in texts if full + "NEW" in t), None)
        if found is None:
            found = next(((p, "full") for p, t in texts if full in t), None)
        if found is None and epithet_count.get(epithet) == 1:
            found = next(((p, "epithet") for p, t in texts if f"[{epithet}]" in t), None)
        if found:
            return found
    if "(" in name:
        # 二つ名の無いキャラ（例: 沢城丈(黒)）や、二つ名なしで紹介された記事しか無いキャラ
        keys = [f"]{name}", f"「{name}」"] + [f"{rr}{name}" for rr in ("LR", "UR", "KSR", "SSR", "SR", "R", "N")]
        found = next(((p, "name_new") for p, t in texts if any(k + "NEW" in t for k in keys)), None)
        if found is None:
            found = next(((p, "name") for p, t in texts if any(k in t for k in keys)), None)
        return found
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="マスタを保存しない")
    args = parser.parse_args()

    master = read_csv(MASTER_CSV)
    existing = {r["character_cd"]: r for r in read_csv(OUTPUT_CSV)}
    if not existing:
        sys.exit(f"{OUTPUT_CSV} がありません（全件作成はこのスクリプトでは行いません）")

    out, targets = [], []
    for r in master:
        row = dict(existing.get(r["character_cd"], {k: "" for k in OUTPUT_FIELDS}))
        row["character_cd"] = r["character_cd"]
        row.update({k: r.get(k, "") for k in MASTER_SYNC_FIELDS})
        no = r["zukan_no"].strip()
        if not row.get("first_date"):
            if no.isdigit() and int(no) <= INITIAL_MAX_ZUKAN_NO and r.get("zukan_no_status") == "確定":
                row.update(first_date=INITIAL_RELEASE_DATE, match_type="fixed")
            else:
                targets.append(row)
        out.append(row)

    if targets:
        print(f"初登場日が未登録: {len(targets)} 件")
        last_no = max((int(r["news_no"]) for r in existing.values() if r.get("news_no", "").isdigit()), default=4)
        pages = fetch_news(max(4, last_no - START_BACK))
        texts = [(p, normalize(p["text"])) for p in sorted(pages, key=lambda p: (p["date"], p["n"]))]
        epithet_count: dict[str, int] = {}
        for r in master:
            e = normalize(r["epithet"])
            epithet_count[e] = epithet_count.get(e, 0) + 1
        for row in targets:
            found = find_first(row, texts, epithet_count)
            if found:
                p, mtype = found
                row.update(first_date=p["date"], match_type=mtype, news_no=str(p["n"]), news_title=p["title"])
                print(f"  {row['first_date']} [{mtype}] [{row['epithet']}] {row['character_name']}  news/{p['n']}")
            else:
                print(f"  ※ 見つからない: [{row['epithet']}] {row['character_name']}")
    else:
        print("初登場日が未登録のキャラはありません（記事は取得しない）")

    if args.dry_run:
        print("--dry-run のため保存しません")
        return
    with OUTPUT_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=OUTPUT_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(out)
    print(f"出力: {OUTPUT_CSV}（{len(out)} 行）")


if __name__ == "__main__":
    main()
