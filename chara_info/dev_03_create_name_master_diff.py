"""master_name.csv の既存行は残し、scraped_chara_link.csv の新規キャラだけ追加する。
name_variant_count.csv は毎回集計し直す。

実行: python chara_info/dev_03_create_name_master_diff.py
"""

from dev_03_name_master import run

if __name__ == "__main__":
    run(overwrite=False)
