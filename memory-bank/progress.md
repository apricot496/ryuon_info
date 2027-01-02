# Progress

**What works**

- `ougi_details.csv` から奥義記事本文を読んで、`奥義レベル` で始まる効果テーブルの抽出を行えるようにした
- 生成した抽出結果を HTML 形式で保存できるスクリプトを用意した

- `chara_info/tools/manual_zukan_no_from_screenshot.py`（手動用）: ゲーム内図鑑スクショ（`chara_info/zukan_screenshots/`）から図鑑番号を画像照合で読み取り `manual_zukan_no.csv` の空欄に反映。既定はチェック用CSV出力のみ、`--apply` で master 反映。属性一致＋番号帯レア度（ソフト制約。121〜448 は SR/SSR: No.124, 232 が SR）で絞り込み。No.1〜168 全件判定済み（未反映）
- `chara_info/tools/manual_zukan_no_check_app.py`（streamlit）: スクショ切り出しとサイトアイコンを並べて目視確認、NG（`zukan_no_work/zukan_no_ng.csv`）/低信頼の OK（`zukan_no_ok.csv`）を付け、「反映」ボタンで master に書き込み。未所持（灰色「？」、彩度で判定）は空欄のまま、空欄・抜け番号チェックあり。2026-12-19 時点で No.1〜1272 のうち 845件反映、447件未所持、No.1268 のみ未確定（master に該当キャラ未登録の可能性。LR枠111に対し master LR 110件）。照合は既定でチェック済み（master 入力済み・`zukan_no_unowned.csv`）を除外、`--all` で全件

- `manual_zukan_no.csv` に `zukan_no_status`（確定/仮/未判明）。`chara_info/b_master_04_zukan_no.py（旧 dev_06）`: dev_05 が追加した新規キャラに「既知最大番号+1」から仮番号（同時リリースは順番不確定）。スクショ照合で仮番号は上書きされ確定に
- `chara_info/tools/manual_zukan_no_from_name_order.py`（手動用）: 図鑑を名前順で撮ったスクショ（`スクショテスト/名前順/` 0001.png〜）で未所持番号を推定。前後の所持キャラ名（アイコン照合）＋name_variant_count で名前境目の振り分け×番号帯レア度×OCR属性タイプ×消去法。chara_master の yomi で未所持名の位置も決める。目視指定は `zukan_no_name_order_manual.csv`。結果 `zukan_no_name_order_result.csv`（全件）・`_confirmed.csv`（決定）・`_choices.csv`（2択）、`--apply` で unique/elimination のみ確定反映。1体も所持していない名前（35名41体）は位置が分からず other_name（要確認）
- `chara_info/b_master_05_first_release.py`: ニュース記事（news/4〜、1秒間隔、`news_cache/news_pages.jsonl` に保存し続きから取得）から初登場日 → `chara_master/master_first_release.csv`。照合は「[二つ名]名前 NEW!」優先→「[二つ名]名前」→一意の「[二つ名]」→名前のみ（二つ名なしの(黒)など）。全1276件に日付あり。図鑑No.71以下は固定日（INITIAL_RELEASE_DATE）
- `chara_info/tools/manual_zukan_no_from_release_date.py`（手動用）: 初登場日（前後の確定番号の日付の間）×レア度帯×OCR属性タイプ×名前順結果×消去法×同候補グループは日付順割当で未確定番号を推定。名前順なしでも名前順決定69件と全一致。2026-12-26 に448件を反映し zukan_no_master は1276件すべて確定（No.1〜1276、重複・欠番なし）
- `chara_info/b_master_06_chara_table.py`: 各マスタを結合した大テーブル `chara_master/master_chara_table.csv`（図鑑番号順。図鑑番号・確定状況・cd・名前・二つ名・レア度・属性・タイプ・name_master・yomi・sex・初登場日・キャラURL・初登場記事URL/タイトル）。dev_07 の後に実行
- 2026-12-29 方針: GitHub Actions 運用。全件取得は行わない（dev_04 は diff のみ、dev_07 は master_first_release の最新 news_no−30 から最新まで取得し未登録キャラだけ照合、news_cache 不使用）。マスタは `master_〇〇.csv` 形式に改名（master_zukan_no / master_name / master_zokusei_type / master_chara / master_first_release / master_chara_table）。`a_raw_03_refetch_updated.py`: アップデート対象キャラの raw を `raw_chara_html/old/`・`raw_chara_json/old/` に `_YYYYMMDD` 付きで退避してから取り直す（アップデートのお知らせの書き方が統一されていないため自動検出はしない。ローカルでキャラページ URL かキャラコードを指定して手動実行）
- GitHub Actions: `.github/workflows/update_chara.yml`（毎日18:00 JST＋手動、a_raw_01〜03 → b_master_01〜07 → c_cleansing_01 の diff → `chara_info/ci_check.py` で要確認をジョブサマリへ → 変更を直接コミット）。`requirements-ci.txt`、`.gitignore`（スクショ・crops は除外、icon_imgs・news_cache はコミット）、`.gitattributes`（CSV は改行変換なし）。dev_01 diff は既存キャラに到達しないと異常終了。2026-12-29 ローカル通し実行で新キャラ リリ(聖夜) を仮 No.1277・初登場 2026-12-29 で取得。2026-12-30 git 初期化・GitHub（apricot496/ryuon_info, private）へ push 済み（作者は noreply アドレス）。メモ・指示書.md・要件定義書・chara_info/要件定義.md・.claude/・.vscode/ はコミット対象外

- `chara_info/c_cleansing_03_tap_scale.py`（2027-01-02、c_cleansing_01 から呼ぶ）: HA の各項目に `tap_values`（タップ判定の倍率が掛かる数値と Excellent=1.2倍の値）。raw HTML の `<strong>` をゲーム内の黄色文字とみなす（推定）。違う数値は `rules/tap_scale_manual.csv` で上書き。太字の付け漏れとみなした数値も対象に補う（抜き取り3件とも黄色文字。`tap_scale_check.csv` に一覧、source で区別）

- `chara_info/c_cleansing_01_skill_text.py`: raw_chara_json から `cleansed_chara_json/cleansed_<cd>_<名前>.json`（キャラ別、スキル枠ごとに text_raw と items。10,249枠・16,487項目）を作成。source_hash（raw の内容ハッシュ）で差分のみ再作成、raw 更新時は前版を `cleansed_chara_json/old/` に `_YYYYMMDD` 付きで退避、raw 削除キャラも退避、規則変更時は上書き、`--all` で全再作成。旧 skill_master/*.csv は削除。"master" に master_chara_table.csv の図鑑番号・属性・タイプ・レアリティ・初登場日・URL 等（マスタ変更時は上書き）。分割規則: レベル最大時注記→level_note、括弧外※→note、括弧外「/」・述語後の「と」「し」で分割
- ルール表 `chara_info/rules/`: mode_rules.csv（モード別編成）、target_rules.csv（対象選択）、dict_effect_seed.csv（効果語彙・ストーリー/救援で味方から無効の効果）、mode_modifiers.csv（タイマン固定ダメ等0.5倍・攻撃支援・特効ボーナス）、combo_bonus.csv（総連撃→Pt上昇%）、glossary.csv（ゲージ単位、連撃数、迎撃部隊の持ち越し・同時マッチ合算、Pt%加算など）

- `chara_info/master_ougi/`: tools/fetch_ougi_news_backfill.py（直下の ougi_links / maintenance_hit_words / update_hit_words / ougi_table_urls の239記事を news_html/ にキャッシュ）→ b_master_07_ougi.py で ougi_history.csv（ニュースの奥義記載610行: 新規/紹介/キャラ紹介/調整前/調整後）と master_ougi.csv（30奥義×Lv1〜5）。Lv1 はキャラページ（raw_chara_html）の現行表示を優先、Lv2〜5 は最新ニュース。Lv2〜5 不明: ボス貫通闇討・ボス闇討(効果)・命中・攻撃の陣・特攻・逆境2種・防御の陣
  - 2027-01-01: 定期実行では新規奥義の行だけ追加し、既存の行は変えない（違いは ougi_update_candidates.csv → ci_check に表示、全部作り直しは --all）。HTML の「--!>」は読む前に「-->」に直す（Python のバージョンで解析結果が違ったため）
  - 2026-12-31: 全30奥義×Lv埋め済み（147行）。文章のみの調整（効果値・必要奥義pt）も解析、ref_urls 列追加。手動修正は manual_overrides.csv。残る要確認: 仁王の構え Lv2〜5

**Not started / backlog**

- 正規化（c_cleansing_02）: 2027-01-01 に c_cleansing_01 へ組み込み済み（読めた割合 97%、未対応は unresolved=true）。残り: まれな言い回し約450件、表記ゆれの確認
- アプリ（静的サイト / Cloudflare Pages）は正規化後

- 出力HTMLの内容レビュー

**Known issues**

- 一部の記事では同一テーブルが重複して抽出される場合があり、重複除去の見直しが必要な可能性がある

_Keep bullets factual and small; link issues or PRs when useful._
- 2027-01-01 整理: dev_02〜04 の _all/_diff を本体に統合（`--all` で全件）、dev_05+06 を `b_master_04_zukan_no.py` に統合（dev_06 は空き番号）、手動用スクリプト・ノートブックを `chara_info/tools/`（notebooks/）へ移動
- 2027-01-01 命名変更: a_raw_*（取得）/ b_master_*（マスタ）/ c_cleansing_*（クレンジング）。00 は共通ライブラリ
  - a_raw_02_news.py（新規）: news_index.csv の続きから新記事を取得、関係記事を news_html/ に保存、メンテ・調整記事に出るキャラを refetch_queue.csv へ
  - a_raw_03_refetch_updated.py --auto: queue の pending を取り直し、ページが同じなら old/ に残さない（最大3日再試行）
  - b_master_07_ougi.py を Actions に追加（入力は chara_info/news_html/）。過去分取得は tools/fetch_ougi_news_backfill.py
  - c_cleansing_01: rules_version を廃止。毎回全件計算し中身が変わったファイルだけ書く（raw の source_hash が変われば old 退避）
  - ci_check: 取り直し待ち・奥義の要確認を追加
- 2027-01-01 手入力を含むファイルは `manual_` を付ける: chara_master/manual_chara.csv（読み・性別、旧 master_chara）、chara_master/manual_zukan_no.csv（確定番号＋自動の仮番号、旧 master_zukan_no）、master_ougi/manual_overrides.csv・manual_extra_urls.csv。rules/ は全部手入力
- 2027-01-01 `chara_info/z_history.py`: git HEAD と比べて history/raw_changes.csv（キャラページの新規/更新/削除、内容ハッシュ前後、きっかけ news/番号・new・manual、old/ のファイル）と history/master_changes.csv（マスタの行追加/削除/値の変更）に追記。Actions の最後（コミット前）に実行
- 2027-01-02 `a_raw_04_news_all.py`（手動実行、Actions 未登録）: 全ニュースを raw_news/news_{n}_{カテゴリ}_{title}.html に保存。取得済みと記事なし（_missing.csv）は飛ばして再開。glossary.csv を約40行→100行に拡充
