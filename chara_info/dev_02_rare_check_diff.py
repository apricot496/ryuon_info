"""scraped_chara_link.csv のレアリティが空欄・不明のキャラだけを raw_chara_html から判定する。

実行: python chara_info/dev_02_rare_check_diff.py
"""

from dev_02_rare_check import run

if __name__ == "__main__":
    run(overwrite=False)
