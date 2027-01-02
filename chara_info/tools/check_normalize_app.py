"""【手動用】スキルの原文と正規化を見比べて OK / NG とメモを付けるローカルアプリ。

- cleansed_chara_json を読み、数値だけが違うものは1つの型にまとめて出す（1回の判定が同じ型の全件に効く）
- 判定とメモは chara_info/rules/normalize_check.csv に、押すたびに保存する
- 判定は「原文の型＋正規化の型」に付く。規則を直して正規化が変わると「再確認」に戻り、前回の判定とメモを並べて出す
- 判定の行は消さない（未確認に戻してメモも空にしたときだけ消える）

実行: python chara_info/tools/check_normalize_app.py  → http://127.0.0.1:8766/
"""

from __future__ import annotations

import csv
import json
import os
import re
import threading
from collections import defaultdict
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CHARA_DIR = Path(__file__).resolve().parent.parent  # chara_info/
JSON_DIR = CHARA_DIR / "cleansed_chara_json"
CHECK_CSV = Path(os.environ.get("NORMALIZE_CHECK_CSV") or CHARA_DIR / "rules" / "normalize_check.csv")  # 動作確認のときだけ保存先を変える
HTML = Path(__file__).with_name("check_normalize_app.html")
PORT = int(os.environ.get("NORMALIZE_CHECK_PORT") or 8766)
STATUSES = {"OK", "NG", ""}
FIELDS = ["status", "memo", "item_text", "label", "character_cd", "character_name", "slot", "skill_name",
          "updated_at", "text_type", "label_type"]
NO_LABEL = "（正規化なし）"
LOCK = threading.Lock()


def to_type(text: str) -> str:
    return re.sub(r"\d+(?:\.\d+)?", "n", text)


def read_checks() -> dict[tuple[str, str], dict[str, str]]:
    if not CHECK_CSV.exists():
        return {}
    with CHECK_CSV.open("r", newline="", encoding="utf-8-sig") as f:
        return {(r["text_type"], r["label_type"]): r for r in csv.DictReader(f)}


def save_check(row: dict[str, str]) -> None:
    """ファイルを読み直してから1行だけ差し替える（別の画面や手での編集を上書きしない）。"""
    with LOCK:
        checks = read_checks()
        key = (row["text_type"], row["label_type"])
        if row["status"] or row["memo"]:
            checks[key] = row
        else:
            checks.pop(key, None)
        tmp = CHECK_CSV.with_suffix(".tmp")
        with tmp.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(checks.values())
        os.replace(tmp, CHECK_CSV)


def load_data() -> dict:
    skills, groups = [], {}
    for path in sorted(JSON_DIR.glob("cleansed_*.json")):
        d = json.loads(path.read_text(encoding="utf-8"))
        for s in d["skills"]:
            if not s["items"]:
                continue
            items = []
            for i, it in enumerate(s["items"]):
                n = it.get("normalized") or {}
                text, label = it["item_text_filled"], n.get("label") or NO_LABEL
                items.append({"raw": it["item_text"], "text": text, "label": label, "n": n,
                              "tap": [f"{t['value']}{t['unit']}→{t['excellent']}" for t in it.get("tap_values", [])]})
                g = groups.setdefault((to_type(text), to_type(label)), {
                    "text_type": to_type(text), "label_type": to_type(label), "category": n.get("category", ""),
                    "slots": set(), "flag": "", "refs": []})
                g["slots"].add(s["slot_group"])
                g["flag"] = g["flag"] or ("正規化なし" if not n else "未対応" if n.get("unresolved")
                                          else "一部が原文のまま" if n.get("leftover") else "")
                g["refs"].append([len(skills), i])
            skills.append({"cd": d["character_cd"], "chara": d["character_name"], "sub": d["sub_name"],
                           "url": (d.get("master") or {}).get("chara_info_url", ""), "slot": s["slot"],
                           "name": s["skill_name"], "raw": s["text_raw"], "note": s.get("note", ""), "items": items})

    with LOCK:
        checks = read_checks()
    # 規則を直して今のデータに無くなった判定 → 同じ原文の型、それも無ければ（区切りが変わった）同じスキルの項目に「前回」として出す
    text_types = {t for t, _ in groups}
    by_text, by_skill = defaultdict(list), defaultdict(list)
    for key, r in checks.items():
        if key in groups:
            continue
        if key[0] in text_types:
            by_text[key[0]].append(r)
        else:
            by_skill[(r["character_cd"], r["slot"], r["skill_name"])].append(r)
    out = []
    for key, g in groups.items():
        r = checks.get(key)
        g["status"], g["memo"] = (r["status"], r["memo"]) if r else ("", "")
        prev = list(by_text.get(key[0], []))
        for si, _ in g["refs"] if by_skill else []:
            s = skills[si]
            prev += [p for p in by_skill.get((s["cd"], s["slot"], s["name"]), []) if p not in prev]
        g["prev"] = [{k: p[k] for k in ("status", "memo", "item_text", "label", "updated_at")} for p in prev]
        g["slots"] = sorted(g["slots"])
        out.append(g)
    out.sort(key=lambda g: -len(g["refs"]))
    return {"skills": skills, "groups": out, "csv": str(CHECK_CSV)}


class Handler(BaseHTTPRequestHandler):
    def reply(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def reply_json(self, code: int, data: dict) -> None:
        self.reply(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def local_only(self) -> bool:  # 外のサイトから名前を偽って読み書きされないようにする
        if self.headers.get("Host", "") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
            return True
        self.reply_json(403, {"error": "forbidden"})
        return False

    def do_GET(self) -> None:
        if not self.local_only():
            return
        if self.path == "/":
            self.reply(200, HTML.read_bytes(), "text/html; charset=utf-8")
        elif self.path == "/api/data":
            try:
                self.reply_json(200, load_data())
            except (OSError, ValueError, KeyError) as e:
                self.reply_json(500, {"error": f"読み込めません: {e}"})
        else:
            self.reply_json(404, {"error": "not found"})

    def do_POST(self) -> None:
        if not self.local_only():
            return
        if self.path != "/api/check" or not self.headers.get("Content-Type", "").startswith("application/json"):
            self.reply_json(404, {"error": "not found"})
            return
        try:
            data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            row = {k: str(data.get(k, "")) for k in FIELDS}
            if row["status"] not in STATUSES or not row["text_type"] or not row["label_type"]:
                raise ValueError("判定の内容が正しくありません")
            row["memo"] = row["memo"].strip()
            row["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            save_check(row)
        except PermissionError:
            self.reply_json(500, {"error": "保存できません。CSV を Excel などで開いていたら閉じてください"})
        except (OSError, ValueError, KeyError) as e:
            self.reply_json(500, {"error": f"保存できません: {e}"})
        else:
            self.reply_json(200, {"ok": True})

    def log_message(self, *args) -> None:
        pass


class Server(ThreadingHTTPServer):
    allow_reuse_address = False  # Windows で二重起動に気づけるように


if __name__ == "__main__":
    with Server(("127.0.0.1", PORT), Handler) as httpd:
        print(f"http://127.0.0.1:{PORT}/  （止めるときは Ctrl+C）", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
