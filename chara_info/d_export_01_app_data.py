"""アプリ用データを書き出す（モック用・試作）

入力: cleansed_chara_json/*.json（正規化済みスキル）, raw_chara_json/*.json（特性・ステータス）
出力: ../app_mock/data/
  chara.json          画面用の1ファイル（キャラ＋スキル＋効果をまとめた入れ子）
  dim_chara.csv/.parquet       キャラ1行
  bridge_chara_trait.csv/.parquet  キャラ×特性
  fact_skill.csv/.parquet      キャラ×スキル枠
  fact_effect.csv/.parquet     スキル×効果（正規化の1項目＝1行）
  bridge_chara_ougi.csv/.parquet  キャラ×奥義
  dim_ougi.csv/.parquet        奥義×レベル（master_ougi.csv から）
"""
import csv
import glob
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "app_mock", "data")
ICON_DIR = os.path.join(HERE, "icon_imgs")

TRAIT_JUNK = re.compile(r"[%％【】※]")


def load_raw():
    raw = {}
    for p in sorted(glob.glob(os.path.join(HERE, "raw_chara_json", "*.json"))):
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        raw[d["character_cd"]] = d
    return raw


def icon_map():
    m = {}
    for p in sorted(glob.glob(os.path.join(ICON_DIR, "icon_*.png"))):
        name = os.path.basename(p)
        m[name.split("_")[1]] = name
    return m


def effect_rows(n, scope=""):
    """正規化1項目 → 効果のリスト（二択は枝ごとに分ける）"""
    if "or_branches" in n:
        out = []
        for i, br in enumerate(n["or_branches"], 1):
            for e in br.get("items", [br]) if isinstance(br, dict) else br:
                for r in effect_rows(e, scope):
                    r["or_branch"] = i
                    out.append(r)
        if not out:
            out.append({"label": n.get("label", ""), "unresolved": True, "scope": scope})
        for r in out:
            r.setdefault("or_label", n.get("label", ""))
        return out
    t = n.get("target") or {}
    return [{
        "label": n.get("label", ""),
        "unresolved": bool(n.get("unresolved")),
        "scope": scope,
        "mode": n.get("mode", ""),
        "cond": " / ".join(n.get("cond") or []),
        "cond_prob": n.get("cond_prob", ""),
        "side": t.get("side", ""),
        "filter": t.get("filter", ""),
        "count": t.get("count", ""),
        "select": t.get("select", ""),
        "exclude_self": bool(t.get("exclude_self")),
        "category": n.get("category", ""),
        "effect": n.get("effect", ""),
        "amount": n.get("amount", ""),
        "duration_s": n.get("duration_s", ""),
        "prob": n.get("prob", ""),
    }]


def amount_num(a):
    m = re.match(r"^(-?\d+(?:\.\d+)?)", a or "")
    return float(m.group(1)) if m else None


def main():
    raw = load_raw()
    icons = icon_map()
    charas, dim, bridge, fskill, feff, bougi = [], [], [], [], [], []
    for p in sorted(glob.glob(os.path.join(HERE, "cleansed_chara_json", "*.json"))):
        with open(p, encoding="utf-8") as f:
            c = json.load(f)
        cd = c["character_cd"]
        m = c.get("master") or {}
        r = raw.get(cd, {})
        st = r.get("ステータス") or {}
        traits = [t for t in (r.get("特性") or []) if t and not TRAIT_JUNK.search(t)]
        ch = {
            "cd": cd,
            "zukan_no": m.get("zukan_no", ""),
            "name": m.get("name_master") or c.get("character_name", ""),
            "yomi": m.get("yomi", ""),
            "epithet": m.get("epithet") or c.get("sub_name", ""),
            "rarity": m.get("rarity", ""),
            "zokusei": m.get("zokusei", ""),
            "type": m.get("type", ""),
            "sex": m.get("sex", ""),
            "first_date": m.get("first_date", ""),
            "url": m.get("chara_info_url", ""),
            "icon": icons.get(cd, ""),
            "hp": st.get("体力"), "atk": st.get("攻撃力"),
            "def": st.get("防御力"), "spd": st.get("速度"),
            "traits": traits,
            "ougi": [],
            "skills": [],
        }
        dim.append({k: v for k, v in ch.items() if k not in ("traits", "skills", "ougi")}
                   | {"traits": "・".join(traits)})
        for t in traits:
            bridge.append({"cd": cd, "trait": t})
        for si, s in enumerate(c["skills"]):
            if s["slot_group"] == "奥義":
                if s["skill_name"] and s["skill_name"] not in ch["ougi"]:
                    ch["ougi"].append(s["skill_name"])
                    bougi.append({"cd": cd, "ougi": s["skill_name"]})
                continue
            sk = {
                "slot": s["slot"], "group": s["slot_group"], "variant": s["variant"],
                "name": s["skill_name"], "ct": s["cool_time"], "heat": s["heat_gauge"],
                "text": s["text_raw"], "effects": [],
            }
            skill_id = f"{cd}-{si:02d}"
            fskill.append({"skill_id": skill_id, "cd": cd, "slot": s["slot"],
                           "slot_group": s["slot_group"], "variant": s["variant"],
                           "skill_name": s["skill_name"], "cool_time": s["cool_time"],
                           "heat_gauge": s["heat_gauge"], "text_raw": s["text_raw"]})
            for it in s["items"]:
                n = it.get("normalized")
                if not n:
                    continue
                for e in effect_rows(n, it.get("battle_scope", "")):
                    sk["effects"].append(e)
                    feff.append({"skill_id": skill_id, "cd": cd, "slot_group": s["slot_group"],
                                 "variant": s["variant"], "item_no": it["item_no"],
                                 "or_branch": e.get("or_branch", ""),
                                 **{k: e.get(k, "") for k in (
                                     "label", "unresolved", "scope", "mode", "cond", "cond_prob", "side",
                                     "filter", "count", "select", "exclude_self", "category",
                                     "effect", "amount", "duration_s", "prob")},
                                 "amount_num": amount_num(e.get("amount"))})
            ch["skills"].append(sk)
        charas.append(ch)

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "chara.json"), "w", encoding="utf-8") as f:
        json.dump(charas, f, ensure_ascii=False, separators=(",", ":"))
    ougi_rows = []
    with open(os.path.join(HERE, "master_ougi", "master_ougi.csv"), encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            ougi_rows.append({"ougi": r["ougi"], "ougi_type": r["ougi_type"], "level": int(r["level"]),
                              "cost": r["cost"], "effect": r["effect"], "note": r["note"]})
    ougi = {}
    for r in ougi_rows:
        o = ougi.setdefault(r["ougi"], {"type": r["ougi_type"], "levels": {}})
        o["levels"][r["level"]] = {"cost": r["cost"], "effect": r["effect"], "note": r["note"]}
    with open(os.path.join(OUT, "ougi.json"), "w", encoding="utf-8") as f:
        json.dump(ougi, f, ensure_ascii=False, separators=(",", ":"))
    for name, rows in (("dim_chara", dim), ("bridge_chara_trait", bridge),
                       ("fact_skill", fskill), ("fact_effect", feff),
                       ("bridge_chara_ougi", bougi), ("dim_ougi", ougi_rows)):
        with open(os.path.join(OUT, name + ".csv"), "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        try:
            import pyarrow as pa
            import pyarrow.parquet as pq
            cols = list(rows[0].keys())
            data = {}
            for k in cols:
                vals = [r.get(k) for r in rows]
                kinds = {type(v) for v in vals if v not in (None, "")}
                if kinds and kinds <= {int, float}:
                    data[k] = [None if v in (None, "") else float(v) for v in vals]
                elif kinds == {bool}:
                    data[k] = [bool(v) for v in vals]
                else:
                    data[k] = ["" if v is None else str(v) for v in vals]
            tbl = pa.table(data)
            pq.write_table(tbl, os.path.join(OUT, name + ".parquet"))
        except ImportError:
            pass
    print(f"chara {len(charas)} / skill {len(fskill)} / effect {len(feff)} / trait {len(bridge)} -> {OUT}")


if __name__ == "__main__":
    main()
