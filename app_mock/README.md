# app_mock — キャラ検索＋編成シミュのモック（3種類）

## 動かし方

```bash
python chara_info/d_export_01_app_data.py   # app_mock/data/ を作る（JSON・CSV・Parquet）
python app_mock/serve.py                    # キャッシュしないサーバー（リポジトリ直下で）
# http://localhost:8765/app_mock/a_vanilla/
# http://localhost:8765/app_mock/b_preact/
# http://localhost:8765/app_mock/c_duckdb/
```

アイコンは `../../chara_info/icon_imgs/` を直接参照しています（モックなので）。

## 3つの違い

| | A 素のHTML/JS | B Preact＋htm | C DuckDB-WASM |
|---|---|---|---|
| 道具 | なし（ブラウザだけ） | Preact（React互換・3KB）を CDN から読み込み | DuckDB をブラウザで動かして SQL |
| ビルド | 不要 | 不要（本番では Vite に移行しやすい） | 不要 |
| データ | `chara.json`（入れ子・8MB、gzip後は約1MB） | 同じ | `*.parquet`（表4つ・計1MB） |
| 編成の計算 | `common/team.js`（JS） | 同じ `team.js` を共有 | SQL（マクロ `filter_match`・`mode_ok`、`PIVOT`） |
| 画面 | 3ペイン：条件／カード一覧／編成 | タブ：並べ替えできる表・効果×メンバーの表・リーダー候補。状態をURLに保持（共有リンク） | フォーム→SQLを表示して実行、SQLコンソール |
| 向き | 一番軽い。小さく始める | 画面が増えても整理しやすい。本番の候補 | データの持ち方を試す・分析。一般利用者向けには重い（初回に約30MB） |
| Cloudflare Pages | そのまま置ける | そのまま置ける（Viteなら `npm run build` の出力を置く） | そのまま置ける（wasm は CDN から） |

その他の選択肢：Streamlit（Python だけで書けるが常時動くサーバーが必要で Pages に置けない）、Astro / SvelteKit（静的書き出しでき、キャラごとのページを作ってSEOに強い）。

## 検索

- 基本：名前・二つ名、レア、属性、タイプ、性別、特性
- 効果の階層検索：スキルの種類（LS・アビリティ・EX・BS・HA）→ カテゴリ（ステータス・耐性・戦闘外 など）→ 効果名 → 対象（自身/味方/敵）→ 絞り込み（タイプ・特性など）。選択肢の（）はその条件に当たるキャラ数（`treeOptions`、C は SQL で数える）
- 奥義検索：種類（陣・構え・ボス襲撃）→ 奥義名。奥義(2)・絶技奥義も含む

## 編成シミュの決めごと

確定（ユーザー確認済み）：
- 「AとBの特性を持つ」の と・・・または はすべて OR（どちらかを持っていればよい）
- 同じカード（character_cd）は1つの編成に1枚まで
- ストーリー：リーダー含め4体＋助っ人1体。助っ人だけは自分の編成と同じカードでもよい
- ドンパチ：襲撃編成と迎撃編成をまたいでも同じカードは使えない
- タイマン：編成の中では重複不可、襲撃編成と迎撃編成の間では重複してよい
- ヒートゲージは陣営で1本（編成共通）。ヒートゲージを増減・軽減する効果はキャラ個人ではなく「編成全体」に出す（HAコストはキャラごとなので個人のまま）
- ドンパチは襲撃編成と迎撃編成をセットで組む。奥義のレベルと、ボス襲撃の獲得Ptなど戦闘外の効果は2編成の合算（`simulateDonpachi`）
- 判定は `common/team.js` の `checkPlace`（A・B・C で共通）。編成はモードごとに持つ

- 奥義を2つ持つキャラ（192体。raw では「奥義」「奥義(2)」）は、どちらか一方を選ぶ。奥義Lvは選んだ方で数える
- 絶技開眼は枠ごとの上書き。キャラごとに枠（BS・HA・AB(n)・奥義など）ごとに開眼するか選べる（既定は上の「絶技あり/通常」）
- エクストラアビリティは EX1 Lv1 → … → EX1 最大Lv → EX2 Lv1 → … の順に解放する。編成の各キャラで「解放段階」を選べる（既定は全解放）
- 「被状態異常・特殊効果確率減少」「攻撃力・会心威力上昇」のように1つの名前に複数の効果が入っているものは、書き出しで効果ごとに分ける（`split_effect`）

仮置き（要確認）：
- エクストラアビリティの途中のLvは値が分からない（サイトは最大Lv時の値だけ）ので、「値はLv最大時」として条件付き扱い
- 奥義のレベル＝セット（10体）の中でその奥義を持つキャラの数（最大Lv5）
- ドンパチ・タイマンは5体で、1枠目がリーダー。リーダースキルはリーダーの分だけ効く。助っ人のLSは効かず、アビリティは効く
- 常時効果＝リーダースキル＋アビリティ。BS・HA の効果は「発動したら」として別に出す
- 条件（〔攻撃時〕など）・確率・持続秒・「2体のみ」・判定できない絞り込み（〜状態 など）は「条件付き」として合計とは別に出す
- 同じ効果名・同じ単位は**単純に足す**（重ね方のルール＝足す／最高値だけ／重ならない、はまだ無い）
- モード：効果の mode（ドンパチ・タイマン時／襲撃時 など）と選んだモードを突き合わせる

## マート設計への示唆

モックが実際に使った表（`d_export_01_app_data.py` が出力）：

- `dim_chara`（1キャラ1行）: cd, zukan_no, name, yomi, epithet, rarity, zokusei, type, sex, first_date, url, icon, hp/atk/def/spd
- `bridge_chara_trait`（キャラ×特性）: cd, trait
- `fact_skill`（キャラ×スキル枠）: skill_id, cd, slot, slot_group, variant, skill_name, cool_time, heat_gauge, text_raw
- `bridge_chara_ougi`（キャラ×奥義）: cd, ougi
- `dim_ougi`（奥義×レベル、master_ougi.csv から）: ougi, ougi_type, level, cost, effect, note
- `fact_effect`（スキル×効果。正規化の1項目＝1行、二択は枝ごと）: skill_id, cd, slot_group, variant, item_no, or_branch, label, unresolved, scope（戦闘内/戦闘外）, mode, cond, cond_prob, side, filter, count, select, exclude_self, category, effect, amount, amount_num, duration_s, prob

足りないと分かったもの：

1. **filter を分解した表**（例 `dim_target_filter`: filter, kind=タイプ/属性/性別/特性/状態, values[]。特性は OR で確定）。今は画面とSQLの両方で文字列を毎回解釈している
2. **mode を分解した列**（applies_dp, applies_tm, applies_atk, applies_def, applies_story）。同上
3. **効果の重ね方**（`dim_effect`: effect, unit, stacking=足す/最高値/不可, 上限）。合計の正しさはここで決まる
4. **amount の単位列**（%・s・回・なし）。今は文字列から取り出している
5. **「通常/絶技」の対応**（base_slot 列）。今は slot 名から「絶技」を消して対応させている
6. **編成ルールの表**（例 `dim_formation`: 編成id, 枠数, 助っ人枠, 重複不可グループ, セット＝ドンパチの襲撃＋迎撃）。今は team.js に直書き
7. **効果がどこに効くか**の列（例 `effect_scope` = キャラ個人 / 編成全体（ヒートゲージ）/ 戦闘外（セット合算）/ 敵）。今はヒートゲージを効果名の文字列で見分けている
8. 画面用に入れ子JSONを出すか、表を分けて出すか：A/B は入れ子1本が楽、C は表のほうが楽
