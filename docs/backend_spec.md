# TradeAlgo Pro バックエンド仕様書

このドキュメントでは、TradeAlgo Pro（株式自動判定ツール）のバックエンド側のディレクトリ構成、および各プログラムファイルの役割について解説します。

## 📁 バックエンド ディレクトリ構成

```text
backend/
├── main.py            # APIサーバーのエントリーポイント (FastAPI)
├── models.py          # Pydanticデータモデル (リクエスト/レスポンス型)
├── db_models.py       # SQLAlchemyデータベースモデル (User, History)
├── database.py        # データベース接続設定 (SQLite/PostgreSQL自動切替)
├── auth_utils.py      # 認証ユーティリティ (JWT, パスワードハッシュ)
├── analyzer.py        # 判定アルゴリズム・スコアリングロジックコア
├── data_fetcher.py    # 外部API（yfinance, J-Quants）データ収集
├── requirements.txt   # Python パッケージ依存関係
├── stock_app.db       # ローカルデータベース (SQLite/自動生成)
└── render.yaml        # Render デプロイ用設定ファイル
```

## 🚀 デプロイとインフラ構成

本アプリケーションは、スケーラビリティとコスト（無料枠）のバランスを考慮し、以下の構成でデプロイ可能です。

- **フロントエンド (Vercel)**: React (Vite) をホスティング。バックエンドURLは環境変数 `VITE_API_URL` で設定。
- **バックエンド (Render)**: FastAPI サーバーをホスティング。`render.yaml` に基づき自動デプロイ。
- **データベース (Supabase)**: マネージド PostgreSQL を使用。Render の無料枠制限を回避しつつ、データの永続化を実現。

## 📄 各ファイルの詳細説明

### 1. `main.py`
**役割：APIサーバーのエントリーポイント**
* FastAPI フレームワークを使用してWebサーバーを立ち上げます。
* **CORS設定**: 環境変数 `CORS_ORIGINS` による許可に加え、正規表現 `https://stock-trading-tool-.*\.vercel\.app` を用いてVercelのプレビュー環境URLを動的に許可します。
* **認証エンドポイント**:
  * `/api/signup`: 新規ユーザー登録。
  * `/api/login`: ログインとJWTトークンの発行。
  * `/api/me`: 現在のログインユーザー情報取得。
  * `/api/user` (DELETE): ユーザーアカウントの削除（退会）。関連する履歴・パスキーも自動的に削除されます。
* **パスキー（WebAuthn）エンドポイント** (`routers/passkeys.py`、`py_webauthn` を使用):
  * `/api/passkeys/register/options` (POST, 要ログイン・CSRF): パスキー登録オプションの発行（discoverable credential 必須・UV preferred・登録済みパスキーは excludeCredentials）。
  * `/api/passkeys/register/verify` (POST, 要ログイン・CSRF): 登録レスポンスの検証と保存。1ユーザー最大20件。
  * `/api/passkeys` (GET, 要ログイン): 登録済みパスキー一覧。
  * `/api/passkeys/{id}` (PATCH / DELETE, 要ログイン・CSRF): パスキー名の変更・削除。
  * `/api/passkeys/login/options` (POST): ログイン用オプションの発行（allowCredentials 空 = ユーザー名入力不要）。
  * `/api/passkeys/login/verify` (POST): 署名・Origin・RP ID・サインカウンタを検証し、パスワードログインと同じセッション Cookie を発行。
  * チャレンジは `webauthn_challenges` テーブルに保存し、有効期限（既定300秒）付き・検証時に必ず削除（使い捨て）。登録・ログインとも IP 単位で 10回/分 のレート制限。
  * 設定: `WEBAUTHN_RP_ID`, `WEBAUTHN_ORIGINS`, `WEBAUTHN_RP_NAME`, `WEBAUTHN_CHALLENGE_TTL_SECONDS`（README 参照）。本番で未設定の場合は 503 を返し、パスワードログインには影響しません。
* **分析・履歴エンドポイント**:
  * `/api/analyze`: 銘柄判定の実行。
  * `/api/search`: 企業名や銘柄コードからシンボル候補を検索。
    * **優先表示ロジック**: 日本市場（東証、名証、福証、札証）の銘柄を検索結果の最上位に表示。`.T` (東京) などのサフィックスや、取引所名に含まれる「Tokyo, Osaka, Nagoya, Sapporo, Fukuoka」等のキーワードを基に動的に判定・ソートします。
  * `/api/history` (POST): 分析結果の永続化。同じ銘柄・同じ投資スタイルの直前の分析があれば、差分（`comparison`）を返す。
  * `/api/history` (GET): 保存された履歴の一覧（検索・ソート対応）。Supabase の Egress 削減のため `result_json` は含めない。
  * `/api/history/timeline` (GET): 銘柄ごとのスコア・株価・RSI の推移（古い順。`symbol` 必須、`trade_style` で絞り込み可能）。
  * `/api/history/{history_id}` (GET): 履歴1件の詳細（`result_json`）と、その時点の前回分析との差分（`comparison`）。
  * `/api/history/{history_id}` (DELETE): 特定の履歴の削除。

### 2. `db_models.py` / `database.py`
**役割：データベース層**
* SQLAlchemy を使用して `stock_trading.db` (SQLite) を操作。
* 詳細なテーブル定義やER図については、**[データベース仕様書](./db_spec.md)** を参照してください。
* **User**: ユーザー名とハッシュ化されたパスワードを保持。
* **AnalysisHistory**: ユーザーに紐付いた分析結果（銘柄、スタイル、判定、スコア、結果の詳細JSON）を保持。
* **WebAuthnCredential**: ユーザーに紐付いたパスキー（公開鍵・サインカウンタ等）。1ユーザーにつき複数。
* **WebAuthnChallenge**: パスキー登録・ログイン用の使い捨てチャレンジ。

### 3. `auth_utils.py`
**役割：セキュリティ・認証**
* `passlib` (bcrypt) を使用したパスワードのハッシュ化と検証。
* `python-jose` を使用したJWTトークンの生成とデコード。
* `get_current_user` 依存関係により、保護されたエンドポイントへのアクセスを制限。

### 4. `analyzer.py`
**役割：コア分析アルゴリズムとスコアリング**
* 銘柄データを取得し、スタイル（長期/スイング/デイトレ）に合わせた重み付けでスコアリングを実施。
* **Layer 1-6**: マクロ、ファンダメンタル、テクニカル、定性、配当インカムに加え、先回り検知（L6）を統合分析。
* **統合シグナリング**: `Layer 6` と `Layer 3` を中心とした重み付け合算スコアに基づき、ストッパー条件（決算日、200MA等）を最優先適用して最終シグナルを判定。

### 5. `data_fetcher.py`
**役割：データ収集**
* `yfinance`: 株価履歴、ニュース、基本財務データの取得。
* `J-Quants API`: 日本株の高度な財務データの取得（APIキー設定時）。

### 6. `models.py`
**役割：データスキーマ定義**
* フロントエンドとのインターフェースとなるPydanticモデル。
* `AnalysisResult` にはチャートデータから各レイヤーの詳細スコアまで全てが含まれます。

### 7. `pyproject.toml` / `uv.lock`
* `pyproject.toml` に本番依存とテスト用 optional dependency を定義します。
* `uv.lock` に再現可能な解決結果を記録し、ローカル・CI・Render で `uv` を使います。
* `requirements.txt` は互換用途として残しています。

### 8. `start.bat`
* Windows環境向けに、`uv sync --extra test` と `uv run uvicorn ...` による依存同期・API起動を自動化します。

## 🧪 ユニットテスト
* **フレームワーク**: `pytest`
* **テスト実行** (`backend/` から): `uv sync --extra test` の後、`uv run --frozen python -m pytest tests`
* **テスト対象**: `analyzer.py` のロジック, `main.py` のエンドポイント
* **CI/CD**: GitHub Actions (`.github/workflows/test.yml`) でプッシュ時に自動実行
