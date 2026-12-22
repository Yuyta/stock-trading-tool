# TradeAlgo Pro データベース仕様書

本ツールのデータ管理は、`backend/stock_trading.db` (SQLite) によって行われています。
SQLAlchemy（ORM）を通じて各テーブルの操作・管理がなされます。

## ER図 (Entity Relationship Diagram)

```mermaid
erDiagram
    USERS ||--o{ ANALYSIS_HISTORIES : "has"
    USERS ||--o{ WEBAUTHN_CREDENTIALS : "has"
    USERS ||--o{ RECOVERY_CODES : "has"
  
    USERS {
        uuid id PK "一意識別ID (UUID)"
        string username "ユーザー名 (ユニーク)"
        string hashed_password "ハッシュ化されたパスワード"
        boolean is_active "アカウントの有効状態"
        boolean password_login_enabled "パスワードでのログイン可否"
        string totp_secret_enc "認証アプリの秘密鍵 (暗号化)"
        datetime totp_enabled_at "二要素認証の有効化日時"
        bigint totp_last_step "最後に使われたTOTPのステップ"
        string totp_pending_secret_enc "設定中の秘密鍵 (暗号化)"
        datetime totp_pending_created_at "設定開始日時"
        datetime created_at "作成日時"
    }

    RECOVERY_CODES {
        uuid id PK "一意識別ID (UUID)"
        uuid user_id FK "ユーザーへの参照 (ON DELETE CASCADE)"
        string code_hash "コードのSHA-256ハッシュ"
        datetime used_at "使用日時 (未使用はNULL)"
        datetime created_at "発行日時"
    }
  
    ANALYSIS_HISTORIES {
        uuid id PK "一意識別ID (UUID)"
        uuid user_id FK "ユーザーへの参照 (ON DELETE CASCADE)"
        string symbol "銘柄コード"
        string symbol_name "企業名"
        string trade_style "長期/スイング/デイトレ"
        string signal "Strong Buy / Buy等"
        float total_score "総合スコア"
        float max_score "最大可能スコア"
        string analysis_mode "フル/標準/デイトレ"
        string result_json "詳細な分析結果（JSON形式）"
        string metrics_json "比較・推移用の軽量指標（JSON形式）"
        datetime created_at "判定日時"
    }

    WEBAUTHN_CREDENTIALS {
        uuid id PK "一意識別ID (UUID)"
        uuid user_id FK "ユーザーへの参照 (ON DELETE CASCADE)"
        string credential_id "クレデンシャルID (base64url, ユニーク)"
        bytes public_key "COSE形式の公開鍵"
        bigint sign_count "サインカウンタ"
        string transports "トランスポート (JSON配列)"
        string name "パスキー名"
        string aaguid "認証器のAAGUID"
        boolean backed_up "同期パスキーか"
        datetime created_at "登録日時"
        datetime last_used_at "最終使用日時"
    }

    WEBAUTHN_CHALLENGES {
        uuid id PK "チャレンジID"
        string challenge "チャレンジ (base64url)"
        string purpose "registration / authentication / reauthentication"
        uuid user_id "登録時のユーザーID (ログイン時はNULL)"
        datetime expires_at "有効期限"
        datetime created_at "作成日時"
    }
```

---

## 🛠 テーブル定義詳細

### 1. `users` テーブル

ユーザー認証情報を保持します。

| カラム名            | 型           | 制約                  | 説明                                   |
| :------------------ | :----------- | :-------------------- | :------------------------------------- |
| `id`              | `Uuid`     | `Primary Key`       | ユーザーを一意に識別する内部ID。       |
| `username`        | `String`   | `Unique`, `Index` | ログインに使用するユーザー名。         |
| `hashed_password` | `String`   |                       | bcrypt等でハッシュ化されたパスワード。 |
| `is_active`       | `Boolean`  | `Default: True`     | アカウントの状態。                     |
| `password_login_enabled` | `Boolean` | `Default: True` | `False` の場合パスワードではログインできない（パスキー専用）。 |
| `totp_secret_enc` | `String` | | 認証アプリ（TOTP）の秘密鍵。`MFA_ENCRYPTION_KEY`（未設定時は `JWT_SECRET`）から導出した鍵で Fernet 暗号化。NULL なら二要素認証は無効。 |
| `totp_enabled_at` | `DateTime` | | 二要素認証を有効にした日時。 |
| `totp_last_step` | `BigInteger` | | 最後に受け付けた TOTP のステップ番号（同じコードの再利用防止）。 |
| `totp_pending_secret_enc` | `String` | | 設定途中（コード未確認）の秘密鍵（暗号化、15分有効）。 |
| `totp_pending_created_at` | `DateTime` | | 設定開始日時。 |
| `created_at`      | `DateTime` |                       | 登録日時。                             |

### 2. `analysis_histories` テーブル

実行された株式分析の結果を保存します。

| カラム名          | 型           | 制約            | 説明                                                          |
| :---------------- | :----------- | :-------------- | :------------------------------------------------------------ |
| `id`            | `Uuid`     | `Primary Key` | 履歴レコードの一意識別ID。                                    |
| `user_id`       | `Uuid`     | `Foreign Key` | `users.id` への参照。ユーザー削除時に連動して削除されます。 |
| `symbol`        | `String`   | `Index`       | 判定を行った銘柄（例: 7203, AAPL）。                          |
| `symbol_name`   | `String`   | `Index`       | 企業名（例: ソニーグループ, Apple Inc.）。                    |
| `trade_style`   | `String`   |                 | 選択したスタイル（`day`, `swing`, `long_hold`）。       |
| `signal`        | `String`   |                 | 分析によるシグナル（`Buy`, `Sell` 等）。                  |
| `total_score`   | `Float`    |                 | 算出された総合スコア。                                        |
| `max_score`     | `Float`    |                 | その時点での最大達成可能スコア。                              |
| `analysis_mode` | `String`   |                 | `フルモード`, `デイトレモード` 等。                       |
| `result_json`   | `String`   |                 | 全レイヤーの詳細データを含むJSON文字列（約18KB、大半はチャート用データ）。詳細表示時のみ読み出す。 |
| `metrics_json`  | `String`   | Nullable        | 前回比較・スコア推移用の軽量指標（株価・正規化スコア・RSI・レイヤー別スコア・先回り発火条件、数百バイト）。保存時に `result_json` から抽出。既存行は起動時に補完し、カラムが無い既存DBには `ensure_schema_compatibility` が自動追加する。 |
| `created_at`    | `DateTime` |                 | 判定を実行した日時。                                          |

### 保有銘柄: `holdings` テーブル

保有銘柄の記録です（1ユーザー50件まで）。`users.id` を参照し、ユーザー削除時に連動して削除されます。

| カラム名      | 型         | 説明                                                                 |
| :------------ | :--------- | :------------------------------------------------------------------- |
| `quantity` / `avg_cost` | `Float` | 株数と取得単価。`basis_at` の時点の株数基準で保存する。       |
| `basis_at`    | `DateTime` | 株数・取得単価を最後に入力した日時（NULL なら `created_at`）。これより後の株式分割は、保存値を変えずに表示時に換算する。既存のDBには起動時に自動で追加される。 |

### 3. `webauthn_credentials` テーブル

ユーザーが登録したパスキー（WebAuthn 公開鍵クレデンシャル）を保持します。1ユーザーにつき複数（最大20件）登録できます。秘密鍵は端末側にあり、サーバーには保存しません。

| カラム名         | 型           | 制約                      | 説明                                                                 |
| :--------------- | :----------- | :------------------------ | :------------------------------------------------------------------- |
| `id`             | `Uuid`       | `Primary Key`             | パスキーの一意識別ID（管理画面・API で使用）。                       |
| `user_id`        | `Uuid`       | `Foreign Key`, `Index`    | `users.id` への参照。ユーザー削除時に連動して削除されます。          |
| `credential_id`  | `String`     | `Unique`, `Index`         | 認証器が発行したクレデンシャルID（base64url）。ログイン時の検索キー。|
| `public_key`     | `LargeBinary`|                           | COSE 形式の公開鍵。                                                  |
| `sign_count`     | `BigInteger` | `Default: 0`              | サインカウンタ（クローン検知用。同期パスキーは常に 0）。             |
| `transports`     | `String`     |                           | `["internal","hybrid"]` 等の JSON 配列。                             |
| `name`           | `String`     |                           | ユーザーが付けた名前（例: iPhone、仕事用PC）。                       |
| `aaguid`         | `String`     |                           | 認証器の種類を示す AAGUID。                                          |
| `backed_up`      | `Boolean`    | `Default: False`          | iCloud キーチェーン等で同期されるパスキーか。                        |
| `created_at`     | `DateTime`   |                           | 登録日時。                                                           |
| `last_used_at`   | `DateTime`   |                           | 最後にログインに使用した日時。                                       |

### 4. `webauthn_challenges` テーブル

パスキー登録・ログイン時のチャレンジを一時保存します。有効期限（既定300秒）付きで、検証時に成功・失敗を問わず削除されます（使い捨て）。期限切れの行は新しいチャレンジ発行時に掃除されます。

| カラム名     | 型         | 制約          | 説明                                              |
| :----------- | :--------- | :------------ | :------------------------------------------------ |
| `id`         | `Uuid`     | `Primary Key` | クライアントに返すチャレンジID。                  |
| `challenge`  | `String`   |               | ランダムなチャレンジ値（base64url）。             |
| `purpose`    | `String`   |               | `registration` / `authentication` / `reauthentication`。 |
| `user_id`    | `Uuid`     | `Index`       | 登録時のユーザーID（ログイン用は NULL）。         |
| `expires_at` | `DateTime` | `Index`       | 有効期限。                                        |
| `created_at` | `DateTime` |               | 作成日時。                                        |

### 5. `recovery_codes` テーブル

二要素認証の有効化時・パスワードログインの無効化時に発行するリカバリーコード（1ユーザー10個）。平文は発行時に1回だけ表示し、サーバーにはハッシュのみ保存します。使用済みのコードは `used_at` を記録して再利用を防ぎます。再発行時は古いコードをすべて削除します。

| カラム名     | 型         | 制約                   | 説明                                                   |
| :----------- | :--------- | :--------------------- | :----------------------------------------------------- |
| `id`         | `Uuid`     | `Primary Key`          | 一意識別ID。                                           |
| `user_id`    | `Uuid`     | `Foreign Key`, `Index` | `users.id` への参照。ユーザー削除時に連動して削除。    |
| `code_hash`  | `String`   |                        | 正規化（大文字・ハイフン除去）したコードの SHA-256。   |
| `used_at`    | `DateTime` |                        | 使用日時（未使用は NULL）。                            |
| `created_at` | `DateTime` |                        | 発行日時。                                             |

> **スキーマ管理**: 新規テーブルはサーバー起動時の `Base.metadata.create_all` で自動作成されます（既存テーブルへのカラム追加は `database.ensure_schema_compatibility` で対応）。

---

## セキュリティとインデックス

- **インデックス**:
  - `users.username`: ユーザー認証を高速化するため。
  - `analysis_histories.symbol`: 特定の銘柄の過去履歴を素早く抽出するため。
  - `analysis_histories.symbol_name`: 企業名での検索を高速化するため。
- **データ永続化**:
  - **開発環境**: `SQLite` を使用し、`backend/stock_app.db` に保存されます。
  - **本番環境**: **Supabase (PostgreSQL)** を使用します。環境変数 `DATABASE_URL` に接続文字列を設定することで自動切り替えが行われます。
  - **自動変換**: Supabase が提供する `postgres://` / `postgresql://` 形式を、サーバー起動時に psycopg (v3) ドライバ指定の `postgresql+psycopg://` 形式へ自動変換して接続します。

---

## リレーションシップと制約

### カスケード削除 (Cascade Delete)

本システムでは、ユーザーが退会した際に関連するデータが残らないよう、SQLAlchemy レベルでカスケード削除を設定しています。

- `User` クラスにおいて `histories` / `passkeys` / `recovery_codes` リレーションシップに `cascade="all, delete-orphan"` を設定。
- これにより、`User` オブジェクトを削除すると、紐付いている全ての `AnalysisHistory` レコードもデータベースから自動的に削除されます。
