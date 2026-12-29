"""master_zokusei_type.csv で属性・タイプが未判定（新規キャラ・空欄）のアイコンだけ判定する。

実行: python chara_info/dev_04_zokusei_type_check_diff.py [--limit N]
"""

from dev_04_zokusei_type_check import parse_args, run

if __name__ == "__main__":
    args = parse_args("未判定のアイコンだけ属性・タイプを判定します。")
    run(overwrite=False, limit=args.limit, save_every=args.save_every)
