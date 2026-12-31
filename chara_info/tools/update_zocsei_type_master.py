import csv
from pathlib import Path


base = Path(__file__).resolve().parent.parent  # chara_info/
name_master_path = base / "chara_master" / "master_name.csv"
dev_master_path = base / "chara_master" / "dev_zocsei_type_master.csv"
output_path = base / "chara_master" / "zocsei_type_master.csv"

with name_master_path.open("r", newline="", encoding="utf-8-sig") as f:
    name_rows = list(csv.DictReader(f))

with dev_master_path.open("r", newline="", encoding="utf-8-sig") as f:
    dev_rows = list(csv.DictReader(f))

dev_by_cd = {row["character_cd"]: row for row in dev_rows}
seen = set()
output_rows = []

for row in name_rows:
    character_cd = row["character_cd"]
    if character_cd in seen:
        continue
    seen.add(character_cd)

    dev_row = dev_by_cd.get(character_cd, {})
    output_rows.append({
        "character_cd": character_cd,
        "character_name": row["character_name"],
        "name_master": row["name_master"],
        "zocsei": (dev_row.get("zocsei") or "").strip(),
        "type": (dev_row.get("type") or "").strip(),
    })

fieldnames = ["character_cd", "character_name", "name_master", "zocsei", "type"]
with output_path.open("w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(output_rows)

print(f"rows={len(output_rows)}")
print(f"unknown_zocsei={sum(not row['zocsei'] for row in output_rows)}")
print(f"unknown_type={sum(not row['type'] for row in output_rows)}")
