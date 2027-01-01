"""ヒートアクション（HA）の効果値のうち、タップ判定の倍率が掛かる数値を求める。c_cleansing_01 から呼ぶ。

タップ判定: すべて Excellent=1.2倍 / Good=1倍 / Bad=0.8倍（rules/glossary.csv「HAのタップ判定」）。
倍率が掛かるのはゲーム内の説明文で黄色文字の数値。サイトの raw HTML では <strong> の数値がこれに当たるとみなす（推定）。

各項目の "tap_values": [{"value": "600000", "unit": "ダメージ", "excellent": "720000", "source": "サイト太字"}]
  - 対象の数値が無い HA の項目は []。HA 以外の項目にはこのキーを付けない
  - excellent は value×1.2 の計算値（ゲーム側の端数処理は未確認なので丸めない）
サイトの太字と実際が違う数値は rules/tap_scale_manual.csv（character_cd, slot, value, is_target, source）で上書きする。
太字の付け漏れとみなした数値（CANDIDATE_RES）も対象にし、source を「太字漏れの補完（推定）」とする
（抜き取り3件をゲーム画面で確認し、3件とも黄色文字だった）。一覧は tap_scale_check.csv に毎回書き出す（manual に書いた数値は出さない）。
"""
from __future__ import annotations

import csv
import re
from decimal import Decimal
from pathlib import Path

from bs4 import BeautifulSoup

BASE = Path(__file__).resolve().parent
HTML_DIR = BASE / "raw_chara_html"
MANUAL_CSV = BASE / "rules" / "tap_scale_manual.csv"
CHECK_CSV = BASE / "tap_scale_check.csv"
CHECK_FIELDS = ["character_cd", "character_name", "slot", "skill_name", "value", "unit", "context", "text_raw"]
SLOT_GROUP = "ヒートアクション"
EXCELLENT = Decimal("1.2")
SITE = "サイト太字"
FILLED = "太字漏れの補完（推定）"

NUM_RE = re.compile(r"(?<![\d.])\d+(?:\.\d+)?")
UNIT_RE = re.compile(r"%|％|秒|ダメージ|回|体")
N = r"(?P<v>\d+(?:\.\d+)?)"
# 同じ言い回しが他のキャラでは太字になっている形。太字でなければ付け漏れとみなして対象に補う
CANDIDATE_RES = [re.compile(p) for p in (
    rf"(?:攻撃力|防御力){N}[%％](?!反撃|無視)[^とし/]{{0,12}}攻撃",
    rf"与ダメージの?{N}[%％]分?(?:HP)?回復",
    rf"(?:BSCT|ヒートCT|スキルCT|クールタイム)[をが]?(?:[\d.]+秒間)?{N}[%％](?:進行|後退|減速|加速)",
    rf"秒(?:間で|後に){N}ダメージ",
    rf"行動毎{N}ダメージ",
    rf"(?:会心率|回避率|速度|攻撃力|防御力)[をが]?(?:[\d.]+秒間)?{N}[%％](?:上昇|減少)",
    rf"ヒートゲージ[をが]?{N}(?:増加|減少)",
    rf"連撃数[をが]?{N}(?:加算|増加)",
)]


def load_manual() -> dict[tuple[str, str, str], tuple[bool, str]]:
    if not MANUAL_CSV.exists():
        return {}
    with MANUAL_CSV.open(encoding="utf-8-sig", newline="") as f:
        return {(r["character_cd"], r["slot"], r["value"]): (r["is_target"] == "1", r["source"])
                for r in csv.DictReader(f)}


def strong_spans(html_path: Path) -> dict[str, tuple[str, list[tuple[int, int]]]]:
    """HA のスロット名 → (効果文, 太字の範囲)。効果文は raw JSON の effect と同じ作り方（断片ごとに strip して連結）"""
    out = {}
    for row in BeautifulSoup(html_path.read_text(encoding="utf-8"), "html.parser").find_all("tr"):
        th, td = row.find("th"), row.find("td")
        key = th.get_text("", strip=True) if th and td else ""
        if SLOT_GROUP not in key:
            continue
        text, spans = "", []
        for piece in (td.find("p") or td).find_all(string=True):
            s = piece.strip()
            if s and piece.find_parent("strong"):
                spans.append((len(text), len(text) + len(s)))
            text += s
        out[key] = (text, spans)
    return out


def scaled(value: str) -> str:
    return format((Decimal(value) * EXCELLENT).normalize(), "f")


def add_tap_values(cd: str, name: str, skills: list[dict], html_path: Path, manual: dict, used: set) -> tuple[list[dict], int]:
    """skills の HA の各項目に tap_values を付ける。戻り値: (付け漏れを補った行, 項目に割り当てられなかった数値の数)"""
    spans_by_slot = strong_spans(html_path) if html_path.exists() else {}
    checks, lost = [], 0
    for sk in skills:
        if sk["slot_group"] != SLOT_GROUP:
            continue
        slot, text = sk["slot"], sk["text_raw"]
        html_text, spans = spans_by_slot.get(slot, ("", []))
        if html_text.strip() != text:
            raise ValueError(f"raw の HTML と JSON の効果文が違う: {html_path.name} {slot}")
        cand = {m.start("v") for rx in CANDIDATE_RES for m in rx.finditer(text)}
        hits = []
        for m in NUM_RE.finditer(text):
            v = m.group(0)
            unit = UNIT_RE.match(text, m.end())
            unit = unit.group(0) if unit else ""
            target = any(a <= m.start() < b for a, b in spans)
            source = SITE
            k = (cd, slot, v)
            if k in manual:
                target, source = manual[k]
                used.add(k)
            elif not target and m.start() in cand:
                target, source = True, FILLED
                checks.append({"character_cd": cd, "character_name": name, "slot": slot, "skill_name": sk["skill_name"],
                               "value": v, "unit": unit, "context": text[max(0, m.start() - 15):m.end() + 12], "text_raw": text})
            if target:
                hits.append((m.start(), {"value": v, "unit": unit, "excellent": scaled(v), "source": source}))
        # 項目の文は効果文の一部なので、前から順に位置を探して割り当てる
        plain, pos = text.replace("　", " "), 0
        for it in sk["items"]:
            at = plain.find(it["item_text"], pos)
            if at < 0:
                it["tap_values"] = []
                continue
            pos = at + len(it["item_text"])
            it["tap_values"] = [h for p, h in hits if at <= p < pos]
        lost += len(hits) - sum(len(it["tap_values"]) for it in sk["items"])
    return checks, lost


def write_checks(rows: list[dict]) -> None:
    with CHECK_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CHECK_FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
