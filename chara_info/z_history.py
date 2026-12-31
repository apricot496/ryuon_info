"""前回のコミット（git HEAD）と今の作業ツリーを比べ、変わった値を history/ の CSV に追記する（定期実行の最後に使う）。

history/raw_changes.csv     キャラページ（raw_chara_html）の 新規 / 更新 / 削除。
                            内容ハッシュ（改行を LF にそろえた sha256 の先頭16桁）の前後、きっかけ、old/ に移したファイル
history/master_changes.csv  マスタ CSV の行追加 / 行削除 / 値の変更（キー・列・前の値・新しい値）

きっかけ（trigger）: 新規キャラ = new / ニュースで検出して取り直し = news/<番号> / それ以外 = manual
同じ日に同じ変更を2回記録しないよう、既にある行は追記しない。
各スクリプトは変更しない（git HEAD との比較だけで記録する）。

実行: python chara_info/z_history.py
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import subprocess
from datetime import date
from pathlib import Path

CHARA_DIR = Path(__file__).resolve().parent
REPO = CHARA_DIR.parent
HISTORY_DIR = CHARA_DIR / "history"
RAW_LOG = HISTORY_DIR / "raw_changes.csv"
MASTER_LOG = HISTORY_DIR / "master_changes.csv"
RAW_DIR = CHARA_DIR / "raw_chara_html"
QUEUE_CSV = CHARA_DIR / "refetch_queue.csv"

# (今のパス, キーの列, 前の名前)。master_chara_table.csv は他のマスタを結合しただけなので記録しない
TABLES = [
    ("scraped_chara_link.csv", ["chara_info_url"], None),
    ("chara_master/master_name.csv", ["character_cd"], None),
    ("chara_master/master_zokusei_type.csv", ["character_cd"], None),
    ("chara_master/manual_zukan_no.csv", ["character_cd"], "chara_master/master_zukan_no.csv"),
    ("chara_master/manual_chara.csv", ["name_master"], "chara_master/master_chara.csv"),
    ("chara_master/master_first_release.csv", ["character_cd"], None),
    ("master_ougi/master_ougi.csv", ["ougi", "level"], None),
    ("master_ougi/manual_overrides.csv", ["ougi", "level", "column"], None),
]
RAW_FIELDS = ["date", "character_cd", "file", "event", "old_hash", "new_hash", "trigger", "old_file"]
MASTER_FIELDS = ["date", "table", "key", "column", "old", "new"]
CD_RE = re.compile(r"^raw_(c[0-9a-f]+)_")


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, check=False).stdout


def head_bytes(rel: str) -> bytes | None:
    """HEAD にあるファイルの中身（無ければ None）。rel は chara_info/ からの相対パス"""
    out = subprocess.run(["git", "-C", str(REPO), "show", f"HEAD:chara_info/{rel}"], capture_output=True)
    return out.stdout if out.returncode == 0 else None


def lf_hash(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()[:16]


def read_rows(data: bytes | None) -> list[dict[str, str]]:
    if data is None:
        return []
    return list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))


def append(path: Path, fields: list[str], rows: list[dict[str, str]]) -> int:
    """既にある行と同じものは書かない。追記した件数を返す"""
    HISTORY_DIR.mkdir(exist_ok=True)
    existing = set()
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as f:
            existing = {tuple(r.get(k, "") for k in fields) for r in csv.DictReader(f)}
    new = [r for r in rows if tuple(str(r.get(k, "")) for k in fields) not in existing]
    if not new:
        return 0
    first = not path.exists()
    with path.open("a", encoding="utf-8-sig" if first else "utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        if first:
            w.writeheader()
        w.writerows(new)
    return len(new)


def master_changes(today: str) -> list[dict[str, str]]:
    out = []
    for rel, keys, old_rel in TABLES:
        path = CHARA_DIR / rel
        if not path.exists():
            continue
        before_data = head_bytes(rel)
        if before_data is None and old_rel:
            before_data = head_bytes(old_rel)  # 名前を変えたファイルは前の名前で比べる
        after = {tuple(r[k] for k in keys): r for r in read_rows(path.read_bytes())}
        before = {tuple(r[k] for k in keys): r for r in read_rows(before_data)}
        table = Path(rel).stem
        for key in after.keys() - before.keys():
            out.append({"date": today, "table": table, "key": "|".join(key), "column": "(行追加)", "old": "", "new": ""})
        for key in before.keys() - after.keys():
            out.append({"date": today, "table": table, "key": "|".join(key), "column": "(行削除)", "old": "", "new": ""})
        for key in after.keys() & before.keys():
            a, b = after[key], before[key]
            for col in a:
                if col in b and a[col] != b[col]:
                    out.append({"date": today, "table": table, "key": "|".join(key), "column": col,
                                "old": b[col], "new": a[col]})
    return out


def raw_changes(today: str) -> list[dict[str, str]]:
    stamp = today.replace("-", "")
    triggers = {}
    if QUEUE_CSV.exists():
        with QUEUE_CSV.open(encoding="utf-8-sig", newline="") as f:
            for q in csv.DictReader(f):
                if q["status"] == "changed" and q.get("last_try") == today:
                    triggers.setdefault(q["character_cd"], f"news/{q['news_no']}")
    # HEAD から変わった raw_chara_html（追加・変更・削除）。old/ は除く
    names = git("diff", "--name-status", "--no-renames", "HEAD", "--", "chara_info/raw_chara_html").decode("utf-8")
    names += "".join(f"A\t{p}\n" for p in git("ls-files", "--others", "--exclude-standard", "--",
                                              "chara_info/raw_chara_html").decode("utf-8").splitlines())
    changed: dict[str, dict[str, str]] = {}
    for line in names.splitlines():
        status, _, p = line.partition("\t")
        p = p.strip().strip('"')
        if not p or "/old/" in p:
            continue
        name = Path(p).name
        m = CD_RE.match(name)
        if not m:
            continue
        info = changed.setdefault(m.group(1), {"added": "", "deleted": ""})
        info["deleted" if status == "D" else "added"] = name
    out = []
    old_dir = RAW_DIR / "old"
    for cd, info in changed.items():
        new_name, old_name = info["added"], info["deleted"] or info["added"]
        old_data = head_bytes(f"raw_chara_html/{old_name}") if old_name else None
        new_path = RAW_DIR / new_name if new_name else None
        new_data = new_path.read_bytes() if new_path and new_path.exists() else None
        old_h = lf_hash(old_data) if old_data is not None else ""
        new_h = lf_hash(new_data) if new_data is not None else ""
        if old_h == new_h:
            continue  # 改行コードだけの違い
        event = "新規" if not old_h else "削除" if not new_h else "更新"
        archived = sorted(old_dir.glob(f"raw_{cd}_*_{stamp}*.html")) if old_dir.exists() else []
        out.append({
            "date": today, "character_cd": cd, "file": new_name or old_name, "event": event,
            "old_hash": old_h, "new_hash": new_h,
            "trigger": "new" if event == "新規" else triggers.get(cd, "manual"),
            "old_file": f"raw_chara_html/old/{archived[-1].name}" if archived else "",
        })
    return out


def main() -> None:
    today = date.today().isoformat()
    n_raw = append(RAW_LOG, RAW_FIELDS, raw_changes(today))
    n_master = append(MASTER_LOG, MASTER_FIELDS, master_changes(today))
    print(f"履歴に追記: raw {n_raw} 件 / マスタ {n_master} 件 → {HISTORY_DIR}")


if __name__ == "__main__":
    main()
