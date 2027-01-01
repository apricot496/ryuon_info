"""奥義マスタを作る。

入力:
  news_html/*.html                  ニュース（新しい記事は a_raw_02_news.py が毎日追加。過去分は tools/fetch_ougi_news_backfill.py）
  raw_chara_json/*.json             キャラが持つ奥義名（奥義の一覧はここから決める）
  raw_chara_html/*.html             キャラページの「奥義 〇〇 Lv.1（消費ポイント：N） 効果」＝現行の Lv.1
  chara_master/master_chara_table.csv  所持キャラ数・初登場日
出力（master_ougi/）:
  ougi_history.csv  ニュースから拾った奥義の記載（日付順の履歴。新規・調整前・調整後・紹介）。毎回作り直す
  master_ougi.csv   奥義×レベルの最新版（Lv.1 はキャラページを優先、Lv.2〜5 は最新のニュース）
  ougi_update_candidates.csv  既存の奥義で、ニュース・キャラページから作り直した値が master と違う項目（要確認）

更新の扱い:
  - 通常（定期実行）: master_ougi.csv にまだ無い奥義（新規奥義）の行だけ追加する。
    既にある奥義の行は変えない（人の手で直した値を守るため）。作り直した値と違う項目は
    ougi_update_candidates.csv に出す（ci_check が表示）。直すときは manual_overrides.csv に書くか --all
  - --all: 全奥義を作り直す（manual_overrides.csv は最後に上書き）

最新版の決め方:
  - 同じ奥義・レベルの記載のうち、日付が最も新しいもの（調整前は除く）
  - Lv.1 はキャラページの記載（ゲーム内の現行表示）で上書きし、ニュースと違えば note に残す
  - レベル別の消費ptが見つからないレベルは Lv.1 と同値（レベルで消費ptが変わらない奥義）
  - MAX_LEVEL の奥義はそのレベルまで（命中の構えは Lv.2 まで）
  - master_ougi/manual_overrides.csv（ougi, level, column, value）があれば最後に上書きする。手で直す値はここに書く
  - 表記統一: Lv.2〜5 は Lv.1（キャラページ）の文の数値だけをレベルの値に差し替える
    （どの数値が変わるかはニュースの Lv.1 と Lv.N を比べて決める）。Lv.1 で省かれた % はニュースから補う。
    「コスト変動」の奥義は効果がレベル共通なので Lv.1 と同文。元の文は effect_raw
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from bs4 import BeautifulSoup

CHARA = Path(__file__).resolve().parent
HERE = CHARA / "master_ougi"
NEWS_DIR = CHARA / "news_html"
HISTORY_CSV = HERE / "ougi_history.csv"
MASTER_CSV = HERE / "master_ougi.csv"
CANDIDATES_CSV = HERE / "ougi_update_candidates.csv"
CAND_FIELDS = ["ougi", "level", "column", "master", "rebuilt", "source"]
COMPARE_COLS = ["cost", "effect"]  # 既存の奥義で違いを確認する列

HIST_FIELDS = ["date", "news_no", "news_title", "ougi", "level", "kind", "cost", "effect", "url"]
MASTER_FIELDS = [
    "ougi", "ougi_type", "level", "cost", "effect", "effect_raw", "effect_source", "effect_date",
    "cost_source", "first_news_date", "holders", "first_holder_date", "note", "ref_urls",
]
# レベル表が見つからない奥義の増え方（Lv.1 の文の、その単位の数値を1レベルごとに step 増やす）
LEVEL_STEPS = {
    "攻撃の陣": ("%", 2), "防御の陣": ("%", 2),
    "逆境･攻撃の構え": ("分", 1), "逆境・防御の構え": ("分", 1),
    "特攻の構え": ("%", 5), "命中の構え": ("%", 2),
}
# Lv.1 の文をユーザー定義で置き換える（ゲーム内の文が区切りなしでつながっている・時間が省かれている等）。
# Lv.2〜5 はこの文をひな形に作る
LV1_TEXT = {
    # 2025-09-30 追加効果（news/5090）。奥義レベル・重ね掛けで変わらないため全レベル共通の文
    "忍耐の陣": "90秒間、ボス襲撃を受けた際の獲得Ptを3%低下、ボス襲撃を受ける度に奥義Ptが1増加、"
                "ボス強襲・ボス闇討を行ったキャラのボス襲撃時の獲得Pt上昇アビリティ効果値をレアリティに応じて低減（URは低減なし）",
    # 戦績の影響はなくなったため「※戦績により攻撃力を0~4%上昇」を除く
    "背水の陣": "5分間、自連合の襲撃部隊の攻撃力7%上昇と迎撃部隊の防御力2%減少",
    # 被ボス襲撃時ダメージ低下は奥義レベルでなく発動人数で変動（news/5436）
    # 被ボス襲撃時ダメージ低下は奥義レベルでなく発動人数で変動（news/5436: 1人12%〜20人50%＝10%+人数×2%）
    "防護の陣": "5分間、自連合の迎撃部隊の防御力9%上昇とキャラ被撃破時の獲得pt1.0%減少と"
                "被ボス襲撃時のダメージを（防護の陣発動あり）10%+防護の陣発動人数×2%低下",
}
# リリース済みの最大レベル（ここにない奥義は Lv.5 まで）
MAX_LEVEL = {"命中の構え": 2}
# 手動修正: ougi, level, column, value。生成後に上書きする（再生成しても手で直した値を残す）
MANUAL_CSV = HERE / "manual_overrides.csv"
# 奥義ごとの補足（ニュースの表に収まらない仕様）
NOTES = {
    "忍耐の陣": "2025-09-30調整でボス襲撃時の獲得Pt上昇の低減を追加（news/5090）。URを基準にレアリティが下がるほど低減が大きい（URは0%）。"
               "この低減は奥義レベル・重ね掛けで変わらない一定値",
    "防護の陣": "2026-05-29調整で被ボス襲撃時ダメージ低下を追加（news/5436）。奥義レベルでなく連合内の発動人数で変動"
               "（1人12%〜20人50%）。忍耐の陣と併用時の合計上限80%",
    "ボス貫通闇討": "ボス襲撃の倍率変動なし（攻撃力上昇なし）。「相手より連合Ptが低い時(割合)」は各連合の連合Ptゲージ最大値に対する残量の割合で比較 / 号令「撹乱」「警戒」の対象。アビリティ「ボス闇討の獲得Pt減少」の影響は受けない。"
                  "撹乱発動時の必要奥義pt増加は15pt（2026-11-30調整、旧25pt）（news/5677）",
    "逆境･攻撃の構え": "「相手より連合Ptが低い時(割合)」は各連合の連合Ptゲージ最大値に対する残量の割合で比較",
    "逆境・防御の構え": "「相手より連合Ptが低い時(割合)」は各連合の連合Ptゲージ最大値に対する残量の割合で比較",
    "ボス闇討": "ボス襲撃の倍率変動なし（攻撃力上昇なし）。「相手より連合Ptが低い時(割合)」は各連合の連合Ptゲージ最大値に対する残量の割合で比較 / 号令「撹乱」発動時の必要奥義pt増加は15pt（2026-11-30調整、旧25pt）（news/5677）",
}


def key(name: str) -> str:
    """表記ゆれ吸収用（全角半角・空白・中黒の違いを無視）"""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", name))


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def compact(text: str) -> str:
    """数値まわりの空白（「 50% 」など）を詰めた比較・保存用の文"""
    t = clean(unicodedata.normalize("NFKC", text))
    return re.sub(r"\s*([%％×:：、,()（）])\s*", r"\1", re.sub(r"(?<=\d)\s+|\s+(?=\d)", "", t))


def ougi_type(name: str) -> str:
    if name.endswith("構え"):
        return "構え"
    if name.endswith("陣"):
        return "陣"
    return "ボス襲撃"


# ---------------------------------------------------------------- 奥義一覧・キャラページ
OUGI_KEYS = ("奥義", "奥義(2)", "絶技奥義", "絶技奥義(2)")  # 奥義を2つ持つキャラは 奥義(2)


def load_ougi_names() -> dict[str, str]:
    names: dict[str, str] = {}
    for f in sorted(glob.glob(str(CHARA / "raw_chara_json" / "*.json"))):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        for k in OUGI_KEYS:
            n = (d.get(k) or {}).get("name", "")
            if n:
                names[key(n)] = n
    return names


FIRST_HOLDER_CD: dict[str, str] = {}  # 奥義名 → 最初に実装されたキャラの character_cd（参考URL用）


def load_holders() -> tuple[Counter, dict[str, str]]:
    table = {}
    with (CHARA / "chara_master" / "master_chara_table.csv").open(encoding="utf-8-sig") as f:
        table = {r["character_cd"]: r for r in csv.DictReader(f)}
    holders: Counter = Counter()
    first: dict[str, str] = {}
    for f in sorted(glob.glob(str(CHARA / "raw_chara_json" / "*.json"))):
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        date = table.get(d["character_cd"], {}).get("first_date", "")
        for n in {(d.get(k) or {}).get("name", "") for k in OUGI_KEYS} - {""}:
            holders[n] += 1
            if date and (n not in first or (date, d["character_cd"]) < (first[n], FIRST_HOLDER_CD[n])):  # 同日なら cd 順
                first[n] = date
                FIRST_HOLDER_CD[n] = d["character_cd"]
    return holders, first


def load_chara_page_lv1() -> dict[str, tuple[str, str]]:
    """キャラページの奥義欄 → {奥義名: (消費ポイント, 効果)}。複数キャラで違えば最多のもの"""
    seen: dict[str, Counter] = defaultdict(Counter)
    for f in glob.glob(str(CHARA / "raw_chara_html" / "*.html")):
        soup = BeautifulSoup(Path(f).read_text(encoding="utf-8"), "html.parser")
        for el in soup.find_all(string=re.compile(r"^\s*(絶技)?奥義\s*$")):
            box = el.find_parent("tr") or el.find_parent("dl") or el.find_parent("div")
            m = re.match(r"(?:絶技)?奥義\s+(.+?)\s+Lv\.1（消費ポイント：(\d+)）\s*(.*)", clean(box.get_text(" ")))
            if m:
                seen[m.group(1)][(m.group(2), compact(m.group(3)))] += 1
    return {n: c.most_common(1)[0][0] for n, c in seen.items()}


# ---------------------------------------------------------------- ニュース
def find_name(texts: list[str], names: dict[str, str]) -> str:
    """表の直前の文（近い順）から「奥義名」を探す"""
    for t in texts:
        for m in re.finditer(r"[「【]([^」】]+)[」】]", t):
            n = names.get(key(m.group(1)))
            if n:
                return n
    return ""


def split_cost(text: str) -> tuple[str, str]:
    m = re.search(r"必要奥義pt\s*[:：]?\s*(\d+)", text)
    if not m:
        return "", text
    return m.group(1), clean(text[:m.start()] + text[m.end():])


def parse_level(cell: str) -> str:
    m = re.search(r"(?:Lv|LV)\.?\s*(\d)", cell)
    return m.group(1) if m else ""


def parse_news(path: Path, names: dict[str, str]) -> list[dict[str, str]]:
    # 「<!--blank--!>」の --!> を閉じと読むかは Python のバージョンで違う（古い html.parser は後ろの表まで
    # コメントとして飲み込む）。どの環境でも同じ結果になるよう先に --> にそろえる
    soup = BeautifulSoup(path.read_text(encoding="utf-8").replace("--!>", "-->"), "html.parser")
    art = soup.select_one("article") or soup.body
    no = path.stem
    base = {
        "date": clean(soup.select_one("time").get_text()) if soup.select_one("time") else "",
        "news_no": no,
        "news_title": clean(soup.title.get_text()).split("｜")[0] if soup.title else "",
        "url": f"https://ryu.sega-online.jp/news/{no}/",
    }
    out: list[dict[str, str]] = []

    def add(ougi, level, kind, cost="", effect=""):
        out.append({**base, "ougi": ougi, "level": level, "kind": kind, "cost": cost, "effect": compact(effect)})

    for t in art.select("table"):
        rows = [[clean(c.get_text(" ")) for c in tr.select("th,td")] for tr in t.select("tr")]
        rows = [r for r in rows if r]
        if not rows:
            continue
        head = rows[0]
        prev = [clean(p.get_text(" ")) for p in t.find_all_previous(["h2", "h3", "h4", "h5", "p"], limit=3)]

        if head[:4] == ["奥義名", "消費Pt", "レベル", "効果説明"]:  # 2019年の一括調整表
            ougi, cost_after = "", ""
            for r in rows[1:]:
                if len(r) == 4:
                    ougi = names.get(key(r[0]), r[0].replace(" ", ""))
                    c = re.findall(r"(\d+)", r[1])
                    cost_after = c[-1] if c else ""
                    cost_before = c[0] if len(c) > 1 else cost_after
                    r = r[2:]
                lv, eff = r[0], r[1]
                before = re.search(r"調整前：(.*?)\s*調整後：", eff)
                after = re.search(r"(?:調整後|変更なし)：(.*)", eff)
                add(ougi, lv, "調整前", cost_before, before.group(1) if before else (after.group(1) if after else eff))
                add(ougi, lv, "調整後", cost_after, after.group(1) if after else eff)
            continue

        if head[0] == "奥義" and len(head) >= 3 and "奥義Pt" in head[1]:  # 消費奥義Pt の変更（全レベル共通）
            for r in rows[1:]:
                n = names.get(key(r[0]), r[0])
                add(n, "", "調整前", re.sub(r"\D", "", r[1]))
                add(n, "", "調整後", re.sub(r"\D", "", r[2]))
            continue

        if head[0] == "奥義名" and head[1:2] == ["効果"]:  # 「命中の構え Lv.1 | 効果」
            for r in rows[1:]:
                m = re.match(r"(.+?)\s*Lv\.(\d)", r[0])
                if m and names.get(key(m.group(1))):
                    add(names[key(m.group(1))], m.group(2), "紹介", "", r[1])
            continue

        if head[0] == "奥義レベル":
            ougi = find_name(prev, names)
            if not ougi:
                continue
            label = prev[0] if prev else ""
            kind = "調整前" if label.startswith("調整前") else "調整後" if label.startswith("調整後") else "紹介"
            if "新奥義" in " ".join(prev) or "新奥義" in base["news_title"]:
                kind = "新規" if kind == "紹介" else kind
            for r in rows[1:]:
                lv = parse_level(r[0])
                if not lv:
                    continue
                if len(head) >= 3 and head[1] == "調整前":
                    for k, cell in (("調整前", r[1]), ("調整後", r[2])):
                        cost, eff = split_cost(cell)  # 「必要奥義pt20」だけのセルは効果なし
                        add(ougi, lv, k, cost, eff)
                elif head[1] == "消費奥義Pt":
                    add(ougi, lv, kind, re.sub(r"\D", "", r[1]))
                else:
                    cost, eff = split_cost(r[1])
                    add(ougi, lv, kind, cost, eff)
            continue

        if head[0] in ("スキル名", "") and len(head) == 2:  # キャラ紹介の「奥義 | 〇〇 Lv.1 効果」
            for r in rows[1:]:
                if len(r) == 2 and r[0] in ("奥義", "絶技奥義"):
                    m = re.match(r"(.+?)\s+Lv\.(\d)\s*(.*)", r[1])
                    if m and names.get(key(m.group(1))):
                        eff = re.sub(r"\s*奥義についての詳細はこちら.*$", "", m.group(3))
                        add(names[key(m.group(1))], m.group(2), "キャラ紹介", "", eff)

    # 文章だけの効果値調整: 奥義「X」の効果値を下記の通り調整 … Lv.1：20%　Lv.2：25% …
    text = clean(art.get_text(" "))
    for m in re.finditer(r"奥義「([^」]+)」の効果値を下記の通り調整いたしました。?\s*((?:Lv\.\d：\s*[\d.]+%?\s*)+)", text):
        n = names.get(key(m.group(1)))
        if n:
            for lv, val in re.findall(r"Lv\.(\d)：\s*([\d.]+%?)", m.group(2)):
                add(n, lv, "効果値", "", val)
    # 文章だけの消費pt調整: 奥義「X」の必要奥義ptを下記の通り調整 … Lv.1：35　Lv.2：33 …
    for m in re.finditer(r"奥義「([^」]+)」の必要奥義ptを下記の通り調整いたしました。?\s*((?:Lv\.\d：\s*\d+\s*)+)", text):
        n = names.get(key(m.group(1)))
        if n:
            for lv, val in re.findall(r"Lv\.(\d)：\s*(\d+)", m.group(2)):
                add(n, lv, "調整後", val)
    return out


def apply_value_changes(rows: list[dict], history: list[dict]) -> None:
    """文章だけの効果値調整（kind=効果値）を、Lv.1 の文の数値を差し替えて各レベルに反映する"""
    latest: dict[tuple[str, str], dict] = {}
    for h in history:
        if h["kind"] == "効果値":
            k = (h["ougi"], h["level"])
            if k not in latest or date_key(h["date"]) > date_key(latest[k]["date"]):
                latest[k] = h
    by_key = {(r["ougi"], r["level"]): r for r in rows}
    for (n, lv), h in latest.items():
        r, lv1, lv1_val = by_key.get((n, lv)), by_key.get((n, "1")), latest.get((n, "1"))
        if not r or not lv1 or not lv1_val or lv1_val["effect"] not in lv1["effect"]:
            continue  # Lv.1 の文に調整後の値が無ければ差し替え位置が分からない
        if lv != "1":
            r["effect"] = lv1["effect"].replace(lv1_val["effect"], h["effect"], 1)
            r["effect_raw"] = h["effect"]
            r["effect_source"] = f"news/{h['news_no']}（Lv1表記に統一）"
            r["effect_date"] = iso(h["date"])
            r["note"] = ""
        else:
            r["note"] = " / ".join(x for x in r["note"].split(" / ") if not x.startswith("ニュース最新("))
        r["note"] = " / ".join(x for x in [r["note"], f"{iso(h['date'])}効果値調整（news/{h['news_no']}）"] if x)


def add_ref_urls(rows: list[dict], history: list[dict]) -> None:
    """参考URL: 最初の所持キャラのページ＋初登場の記事＋効果・消費pt・注記で使ったニュース（番号順、" / " 区切り）"""
    intro, first_any = {}, {}
    for h in history:  # 日付順
        first_any.setdefault(h["ougi"], h["news_no"])
        if h["kind"] == "新規":
            intro.setdefault(h["ougi"], h["news_no"])
    for r in rows:
        nos = set(re.findall(r"news/(\d+)", " ".join([r["effect_source"], r["cost_source"], r["note"],
                                                       NOTES.get(r["ougi"], "")])))
        if r["ougi"] in intro or r["ougi"] in first_any:
            nos.add(intro.get(r["ougi"]) or first_any[r["ougi"]])
        urls = [f"https://ryu.sega-online.jp/news/{n}/" for n in sorted(nos, key=int)]
        cd = FIRST_HOLDER_CD.get(r["ougi"])
        if cd:
            urls.insert(0, f"https://ryu.sega-online.jp/special/character/{cd}/")
        r["ref_urls"] = " / ".join(urls)


def date_key(d: str) -> str:
    m = re.match(r"(\d{4})年(\d{2})月(\d{2})日\s*(\d{2}):(\d{2})", d)
    return "".join(m.groups()) if m else ""


def iso(d: str) -> str:
    k = date_key(d)
    return f"{k[:4]}-{k[4:6]}-{k[6:8]}" if k else ""


# ---------------------------------------------------------------- レベル間の表記統一
NUM_RE = re.compile(r"\d+(?:\.\d+)?")
VERB_RE = re.compile(r"(上昇|低減|減少|低下|増加|回復)")


def num_tokens(t: str) -> list[tuple[float, str, int, int]]:
    """(値, 直後の単位, 開始, 終了)。単位は %・分・秒・回・Pt など、なければ '-'"""
    out = []
    for m in NUM_RE.finditer(t):
        nxt = t[m.end():m.end() + 2]
        unit = "Pt" if nxt.lower().startswith("pt") else nxt[:1] if nxt[:1] in "%分秒回体人倍" else "-"
        out.append((float(m.group()), unit, m.start(), m.end()))
    return out


def fmt(v: float, like: str) -> str:
    """元の書き方（8.0 か 8 か）に合わせて数値を文字列にする"""
    if "." in like:
        return f"{v:.{len(like.split('.')[1])}f}"
    return str(int(v)) if v == int(v) else str(v)


def enrich_lv1(page_text: str, news_lv1: str) -> str:
    """キャラページの Lv.1 で数値が省かれた節（「獲得pt上昇」など）に、ニュースの同じ順番の節の % を補う"""
    p_cl, n_cl = page_text.split("と"), news_lv1.split("と")
    for i in range(min(len(p_cl), len(n_cl))):
        if "%" in p_cl[i]:
            continue
        m = re.search(r"(\d+(?:\.\d+)?%)を?" + VERB_RE.pattern, n_cl[i])
        v = VERB_RE.search(p_cl[i])
        if m and v:
            p_cl[i] = p_cl[i][:v.start()] + m.group(1) + p_cl[i][v.start():]
    return "と".join(p_cl)


def substitute(template: str, base: str, target: str) -> str | None:
    """template（Lv.1 の文）の中で、base（ニュース Lv.1）→ target（ニュース Lv.N）で変わった数値だけを差し替える。
    数値の個数が合わない、または template 側に該当する数値が見つからなければ None"""
    b, t = num_tokens(base), num_tokens(target)
    if len(b) != len(t):
        return None
    tmpl = num_tokens(template)
    used: set[int] = set()
    repl: list[tuple[int, int, str]] = []
    for (bv, bu, *_), (tv, *_) in zip(b, t):
        if bv == tv:
            continue
        cands = [i for i, (v, u, *_) in enumerate(tmpl) if v == bv and i not in used]
        same_unit = [i for i in cands if tmpl[i][1] == bu]
        pick = (same_unit or [i for i in cands if tmpl[i][1] not in "回分秒"] or cands or [None])[0]
        if pick is None:
            return None
        used.add(pick)
        _, _, s0, e0 = tmpl[pick]
        repl.append((s0, e0, fmt(tv, template[s0:e0])))
    out = template
    for s0, e0, v in sorted(repl, reverse=True):
        out = out[:s0] + v + out[e0:]
    return out


def step_up(text: str, unit: str, step: float, times: int) -> str:
    """text の中で単位 unit が付いた最初の数値を step×times 増やす"""
    for v, u, s0, e0 in num_tokens(text):
        if u == unit:
            return text[:s0] + fmt(v + step * times, text[s0:e0]) + text[e0:]
    return text


def unify(rows: list[dict], news: dict[str, str], same_src_lv1: dict[str, str]) -> None:
    """1つの奥義の Lv.1〜5 を Lv.1（キャラページ）の表記にそろえる。rows は level 順の5行。
    news: レベル→最新ニュースの文、same_src_lv1: 記事番号→その記事の Lv.1 の文（Lv.N と同じ記事の Lv.1 と比べる）"""
    lv1 = rows[0]
    if not lv1["effect"]:
        return
    base = news.get("1", "")
    if base and lv1["effect_source"] == "chara_page":
        enriched = enrich_lv1(lv1["effect"], base)
        if enriched != lv1["effect"]:
            lv1.update(effect=enriched, effect_source="chara_page+news補完")
    for r in rows[1:]:
        if not r["effect"]:
            step = LEVEL_STEPS.get(lv1["ougi"])
            if step:
                r.update(effect=step_up(lv1["effect"], *step, int(r["level"]) - 1),
                         effect_source=f"Lv1から算出（1Lvごとに+{step[1]}{step[0]}）")
            elif "コスト変動" in lv1["effect"]:  # 効果はレベル共通、消費ptだけ変わる奥義
                r.update(effect=lv1["effect"], effect_source="Lv1と同文")
            continue
        src_lv1 = same_src_lv1.get(r["effect_source"].removeprefix("news/"), "")
        new = substitute(lv1["effect"], src_lv1, news.get(r["level"], "")) if src_lv1 else None
        if new is not None:
            r.update(effect=new, effect_source=r["effect_source"] + "（Lv1表記に統一）")
        else:
            r["note"] = " / ".join(x for x in (r["note"], "Lv1表記に統一できず（数値の対応が取れない）") if x)


# ---------------------------------------------------------------- まとめ
def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--all", action="store_true", help="既存の奥義も含めて全部作り直す")
    args = parser.parse_args()
    names = load_ougi_names()
    history: list[dict[str, str]] = []
    for p in sorted(NEWS_DIR.glob("*.html"), key=lambda p: int(p.stem)):
        history.extend(parse_news(p, names))
    history.sort(key=lambda r: (date_key(r["date"]), int(r["news_no"]), r["ougi"], r["level"], r["kind"] == "調整後"))
    with HISTORY_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HIST_FIELDS)
        w.writeheader()
        w.writerows(history)

    holders, first_holder = load_holders()
    page = load_chara_page_lv1()
    latest_eff: dict[tuple[str, str], dict] = {}
    latest_cost: dict[tuple[str, str], dict] = {}
    first_news: dict[str, str] = {}
    for r in history:  # 日付順なので後勝ち＝最新
        if r["ougi"] not in first_news:
            first_news[r["ougi"]] = iso(r["date"])
        if r["kind"] == "調整前":
            continue
        if r["effect"]:
            latest_eff[(r["ougi"], r["level"])] = r
        if r["cost"]:
            latest_cost[(r["ougi"], r["level"])] = r

    # キャラページの Lv.1 がニュース最新の Lv.1 と数値で食い違う奥義（後から調整されたとみられる）
    # 時間（〇分間・〇秒間）は除き、キャラページ側にしかない数値があれば変更ありとみなす
    # （キャラページは一部の数値を省略して書くことがあるため、ニュース側にしかない数値は見ない）
    def nums(t: str) -> set[float]:
        return {float(x) for x in re.findall(r"(\d+(?:\.\d+)?)(?!\d|\.\d|分間|秒間)", t)}
    lv1_changed = {
        n: bool(latest_eff.get((n, "1")) and n in page and nums(page[n][1]) - nums(latest_eff[(n, "1")]["effect"]))
        for n in set(names.values())
    }
    rows = []
    for n in sorted(set(names.values()), key=lambda n: (ougi_type(n), n)):
        for lv in "12345"[:MAX_LEVEL.get(n, 5)]:
            e = latest_eff.get((n, lv))
            c = latest_cost.get((n, lv))
            c_all = latest_cost.get((n, ""))  # 全レベル共通の消費Pt変更
            if c_all and (not c or date_key(c_all["date"]) > date_key(c["date"])):
                c = c_all
            row = {
                "ougi": n, "ougi_type": ougi_type(n), "level": lv,
                "cost": c["cost"] if c else "", "effect": e["effect"] if e else "", "effect_raw": e["effect"] if e else "",
                "effect_source": f"news/{e['news_no']}" if e else "", "effect_date": iso(e["date"]) if e else "",
                "cost_source": f"news/{c['news_no']}" if c else "",
                "first_news_date": first_news.get(n, ""), "holders": holders.get(n, 0),
                "first_holder_date": first_holder.get(n, ""), "note": "",
            }
            notes = []
            if lv == "1" and n in page:
                p_cost, p_eff = page[n]
                if row["effect"] and compact(row["effect"]) != p_eff:
                    notes.append(f"ニュース最新({row['effect_source']}): {row['effect']}")
                if row["cost"] and row["cost"] != p_cost:
                    notes.append(f"ニュース最新の消費pt: {row['cost']}")
                row.update(cost=p_cost, effect=p_eff, effect_raw=p_eff, effect_source="chara_page",
                           cost_source="chara_page", effect_date="")
            if lv == "1" and n in LV1_TEXT:
                row.update(effect=LV1_TEXT[n], effect_source="ユーザー定義")
            if lv == "1" and n in NOTES:
                notes.append(NOTES[n])
            if lv != "1" and row["effect"] and lv1_changed.get(n):
                notes.append("Lv.1がニュース最新版から変わっているため、このレベルの値も旧版の可能性あり（要確認）")
            if not row["cost"] and lv != "1":
                lv1 = rows[-int(lv) + 1]  # 同じ奥義の Lv.1 行
                row.update(cost=lv1["cost"], cost_source="Lv1と同値")  # レベルで消費ptが変わらない奥義
            row["note"] = " / ".join(notes)
            rows.append(row)
        unify(rows[-MAX_LEVEL.get(n, 5):], {lv: latest_eff[(n, lv)]["effect"] for lv in "12345" if (n, lv) in latest_eff},
              {h["news_no"]: h["effect"] for h in history
               if h["ougi"] == n and h["level"] == "1" and h["kind"] != "調整前" and h["effect"]})
    apply_value_changes(rows, history)
    add_ref_urls(rows, history)
    applied = 0
    if MANUAL_CSV.exists():
        by_key = {(r["ougi"], r["level"]): r for r in rows}
        with MANUAL_CSV.open(encoding="utf-8-sig", newline="") as f:
            for m in csv.DictReader(f):
                r = by_key.get((m["ougi"], m["level"]))
                if r is not None and m["column"] in r:
                    r[m["column"]] = m["value"]
                    applied += 1
                else:
                    print("手動修正の対象が見つからない:", m)
    print(f"手動修正 {applied} 件を適用")
    if not args.all and MASTER_CSV.exists():
        rows = keep_existing(rows)
    with MASTER_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=MASTER_FIELDS)
        w.writeheader()
        w.writerows(rows)
    filled = sum(1 for r in rows if r["effect"])
    print(f"履歴 {len(history)} 行 / マスタ {len(rows)} 行（効果あり {filled}、奥義 {len({r['ougi'] for r in rows})} 種）")


def keep_existing(rebuilt: list[dict]) -> list[dict]:
    """既存の奥義は master の行をそのまま使い、新規奥義の行だけ足す。違いは候補ファイルへ"""
    with MASTER_CSV.open(encoding="utf-8-sig", newline="") as f:
        current = list(csv.DictReader(f))
    have = {r["ougi"] for r in current}
    by_key = {(r["ougi"], r["level"]): r for r in current}
    added = [r for r in rebuilt if r["ougi"] not in have]
    cands = []
    for r in rebuilt:
        old = by_key.get((r["ougi"], r["level"]))
        if old is None:
            continue
        for c in COMPARE_COLS:
            if (old.get(c) or "") != (r.get(c) or ""):
                cands.append({"ougi": r["ougi"], "level": r["level"], "column": c, "master": old.get(c, ""),
                              "rebuilt": r.get(c, ""), "source": r.get(f"{c}_source", "")})
    with CANDIDATES_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAND_FIELDS)
        w.writeheader()
        w.writerows(cands)
    for n in sorted({r["ougi"] for r in added}):
        print(f"新規奥義を追加: {n}")
    print(f"既存の奥義は変更なし（作り直した値と違う項目 {len(cands)} 件 → {CANDIDATES_CSV.name}）")
    order = {(r["ougi"], r["level"]): i for i, r in enumerate(rebuilt)}  # 並びは作り直しと同じ（種類→名前→Lv）
    return sorted(current + added, key=lambda r: order.get((r["ougi"], r["level"]), len(order)))


if __name__ == "__main__":
    main()
