"""icon_imgs/ の全アイコンの属性・タイプを再判定し master_zokusei_type.csv を作り直す。

実行: python chara_info/dev_04_zokusei_type_check_all.py [--limit N]
"""

from dev_04_zokusei_type_check import parse_args, run

if __name__ == "__main__":
    args = parse_args("全アイコンの属性・タイプを再判定します。")
    run(overwrite=True, limit=args.limit, save_every=args.save_every)
