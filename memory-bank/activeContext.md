# Active context

**Current focus** (one short paragraph):

奥義記事から「奥義レベル」に始まる効果テーブルを抽出し、個別のHTMLファイルとして保存する処理を実装している。

**In progress**:

- [x] 「奥義レベル」に始まるテーブル抽出ロジックの検討
- [ ] HTML出力スクリプトの実行・検証

**Decisions (recent)**:

- 抽出対象は `ougi_details.csv` の `extracted` 列で、`奥義レベル` で始まるブロックを分離する方式を採用
- 各テーブルは `0001_1.html` のような 4 桁 + `_n` 形式のファイル名で出力する

**Open questions**:

- なし

_Update when the task or branch focus changes._
