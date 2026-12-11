# construction_list
工事案件リスト管理

## 構成

- `docs/key-rules.md`：案件ID・施設ID・企業ID・製品IDの命名規則と突合ルール
- `schema/`：マスタの列定義（製品・施設・企業）
- `scripts/keys.py`：型番・施設名・企業名の正規化と ID 発番
- `scripts/build_product_master.py`：製品マスタ（Sheets）から統合製品マスタを生成
- `scripts/build_facility_master.py`：ニュースDB（Notion）から施設マスタを作り、フォーキャストと照合して次アクション一覧を生成

マスタ本体は Google Drive のスプレッドシートを正本とし、このリポジトリには規則とコードを置きます。
