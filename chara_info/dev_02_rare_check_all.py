"""scraped_chara_link.csv の全キャラのレアリティを raw_chara_html から再判定する。

実行: python chara_info/dev_02_rare_check_all.py
"""

from dev_02_rare_check import run

if __name__ == "__main__":
    run(overwrite=True)
