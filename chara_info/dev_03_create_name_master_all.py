"""scraped_chara_link.csv から master_name.csv と name_variant_count.csv を全件作り直す。

実行: python chara_info/dev_03_create_name_master_all.py
"""

from dev_03_name_master import run

if __name__ == "__main__":
    run(overwrite=True)
