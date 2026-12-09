# TradeAlgo Pro 📈
AI 搭載型 多角化株式分析ツール

TradeAlgo Pro は、Gemini AI とマクロ経済データ、企業の財務データ（J-Quants / yfinance）、およびテクニカル指標を組み合わせた三層構造の株式分析プラットフォームです。

---

## 主な機能
- **多層分析エンジン**:
  - **Layer 1 (マクロ)**: VIX、金利、為替、セクターローテーション等の市場リスク評価。
  - **Layer 2 (ファンダメンタル)**: PER、PBR、ROE、および営業利益成長率に基づく健全性評価。
  - **Layer 3 (テクニカル)**: EMA、RSI、MACD、ボリンジャーバンド、VWAP、出来高比による売買タイミング判定。
  - **Layer 6 (先回り検知/アキュムレーション)**: ダイバージェンス、BBスクイーズ、出来高増加トレンド等による「上昇前」の蓄積状態をスコアリングし、総合判定に統合。
- **AI 定性分析**: Gemini AI による最新ニュースの感情分析と投資判断の要約。
- **マルチ投資スタイル**:
  - **長期（配当・インカム）**: 高利回り・割安性を重視した判定。
  - **スイング（中長期）**: 上昇トレンドとファンダメンタルのバランスを重視。
  - **デイトレ（短期）**: ボラティリティと需給重視のリアルタイム分析。
- **履歴管理・検索**: 過去の分析結果を自動保存し、ソートや検索が可能。
- **ユーザー認証**: 履歴の永続化と他デバイス間での同期。ユーザー名＋パスワードに加え、**パスキー（WebAuthn）ログイン**に対応（1アカウントに複数端末のパスキーを登録可能）。

---

## 技術スタック
- **フロントエンド**: React (TypeScript), Vite, Recharts, Lucide React
- **バックエンド**: FastAPI (Python), SQLAlchemy, Pydantic
- **データベース**: SQLite (Local) / PostgreSQL (Supabase for Production)
- **外部 API**: Gemini API, J-Quants API, yfinance

---

## 分析の仕組み
TradeAlgo Pro は以下の 5 つの詳細レイヤーで銘柄を多角的に評価します。

1.  **マクロ環境レイヤー (Market Risk)**
    - VIX指数による市場のパニック度判定。
    - 米10年債利回り、ドル円、原油・金価格（コモディティ）のボラティリティ監視。
    - 主要指数（日経・NASDAQ）の75日移動平均線によるトレンド確認。
2.  **ファンダメンタルレイヤー (Fundamental Score)**
    - 収益性・成長性・割安性を数値化。
    - ROE、営業利益成長率、PER/PBR の適正度をスタイル別に評価。
3.  **テクニカルレイヤー (Technical Momentum)**
    - EMA（5/20/75/200日）、RSI、MACD、ボリンジャーバンドを使用。
    - 出来高比（RVOL）による資金流入の検知。
4.  **定性・ニュースレイヤー (Sentiment Analysis)**
    - 最新ニュース 10 件を解析。
    - Gemini AI が投資家の感情を 0〜10 スコアで算出。
5.  **先回り検知レイヤー (Accumulation Detection)**
    - アキュムレーション（蓄積）状態を 6 要素で複合判定。
    - 「これから上がりそう」な銘柄を 0〜40 点で評価し、テクニカル評価と重み付け合算（統合判定）します。

---

## 投資スタイルと推奨設定
自身の投資戦略に合わせてスタイルを選択してください：

- **長期 (配当・インカム)**:
  - **重視項目**: 配当利回り、配当性向、グレアム指数、ROE
  - **推奨時間軸**: `1d`（日足）以上
- **中長期投資 (スイング)**:
  - **重視項目**: 上昇トレンド、決算成長性、MACD
  - **推奨時間軸**: `1d`（日足）
- **短期・デイトレード**:
  - **重視項目**: RVOL（出来高）、ボラティリティ、VWAP、RSI
  - **推奨時間軸**: `5m`, `15m`（分足）
  - ※ 財務分析はスコアから除外され、需給に特化した判定を行います。

---

## API 設定と分析精度
アプリ内の「設定」から以下のキーを登録することで、分析の信頼性が向上します。

- **Gemini API キー (推奨)**:
  - 未設定の場合、キーワード照合による簡易ニュース分析に切り替わります。
- **J-Quants リフレッシュトークン**:
  - 日本株の正確な財務データ取得に使用します。
  - 未設定の場合、yfinance からの取得を試みますが精度が低下する場合があります。

---

## 開発環境のセットアップ (Local)

### 1. バックエンドの準備
```bash
cd backend
uv sync --extra test
uv run uvicorn main:app --reload
```

### 2. フロントエンドの準備
```bash
npm install
npm run dev
```
ブラウザで `http://localhost:5173` にアクセスします。

> **パスキーをローカルで試す場合**: `http://localhost:5173` で開いてください（`127.0.0.1` などの IP アドレスは WebAuthn の RP ID に使えないため、パスキーは動作しません）。開発環境では `WEBAUTHN_RP_ID=localhost`、`WEBAUTHN_ORIGINS=http://localhost:5173` が既定値です。`VITE_API_URL` で API を直接指定する場合も、ログイン Cookie を送れるよう `http://localhost:<port>` のように**同じホスト名**を指定してください。

---

## 本番環境へのデプロイガイド

### アーキテクチャ
- **フロントエンド**: **Vercel**
- **バックエンド**: **Render**
- **データベース**: **Supabase (PostgreSQL)**

### 0. データベースの準備 (Supabase)
1. [Supabase](https://supabase.com/) でプロジェクトを作成。
2. **Project Settings > Database** にて **Transaction モード (Port 6543)** の URI をコピー。
3. パスワードを埋めて `DATABASE_URL` として控える。

### 1. バックエンドのデプロイ (Render)
1. [Render](https://render.com/) で **New > Web Service** を作成。
2. **Root Directory**: `backend` に設定。
3. **Build Command**: `uv sync --frozen --no-dev`
4. **Start Command**: `uv run --frozen uvicorn main:app --host 0.0.0.0 --port $PORT`
5. **Environment Variables**:
   - `DATABASE_URL`: Supabase の接続先 URI
   - `CORS_ORIGINS`: 許可するフロントエンド URL をカンマ区切りで指定（完全一致。Vercel の各本番・Preview URL を列挙）
   - `JWT_SECRET`: Render の生成値を使用。`CORS_ORIGIN_REGEX` は Cookie 認証のため使用しません。
   - `WEBAUTHN_RP_ID` / `WEBAUTHN_ORIGINS`: パスキーログイン用（下記「4. パスキー（WebAuthn）ログインの設定」参照）。未設定の場合、本番ではパスキー機能のみ無効になります（パスワードログインは影響なし）。

### 2. フロントエンドのデプロイ (Vercel)
1. [Vercel](https://vercel.com/) にリポジトリを接続。
2. **Environment Variables**:
   - `VITE_API_URL`: Render のサービス URL（※ 次の「3. Cookie 対策」を行う場合は**未設定**にします）

### 3. ログイン Cookie 対策：Vercel の rewrites で API を同一オリジン化（推奨）

#### なぜ必要か
フロントエンド（`xxx.vercel.app`）と API（`xxx.onrender.com`）はドメインが異なるため、ブラウザから見るとログイン Cookie は**サードパーティ Cookie** になります。Safari（ITP）やサードパーティ Cookie を制限した Chrome などでは、この Cookie がブロックされ、次のような症状が出ることがあります。
- ログインしてもすぐにログアウト状態に戻る
- 分析履歴が保存されない

Vercel の **rewrites** を使い、`https://<フロントのドメイン>/api/...` へのリクエストを Vercel 経由で Render に転送すると、ブラウザからは**同一ドメインへのリクエスト**に見えるため、Cookie がファーストパーティとして扱われます。

> **Vercel 側の設定が必要です。** 次の 3 か所を変更します：① `vercel.json`（リポジトリ内のファイル）、② Vercel の環境変数、③ Render の環境変数。

#### 手順
> **順番が重要です。** Render の `COOKIE_SAMESITE` を `lax` にするのは、フロントが `/api` 経由に切り替わったことを確認した**後**にしてください。先に変更すると、別ドメインからの呼び出しで Cookie が送られなくなり、ログインできなくなります。

1. **`vercel.json` の rewrites（このリポジトリで設定済み。抜粋）**
   ```jsonc
   {
     "rewrites": [
       { "source": "/api/:path*", "destination": "https://trade-algo-pro-api.onrender.com/api/:path*" }
     ],
     "headers": [
       { "source": "/api/(.*)", "headers": [{ "key": "CDN-Cache-Control", "value": "no-store" }] },
       { "source": "/(.*)", "headers": [ /* 既存のセキュリティヘッダ */ ] }
     ]
   }
   ```
   - Render のサービス URL を変えた場合は `destination` も変更してください。
   - `CDN-Cache-Control: no-store` は、ユーザーごとに内容が異なる API 応答を Vercel の CDN がキャッシュしないようにするための設定です。
   - SPA 用のフォールバック rewrite（`/(.*)` → `/index.html`）を追加する場合は、`/api/:path*` の rewrite を**先に**書いてください（Vercel は最初に一致した rewrite を適用します）。
   - この設定だけでは動作は変わりません（`VITE_API_URL` が設定されている間、フロントは Render を直接呼び出すため）。

2. **Vercel の環境変数を変更して再デプロイ**
   - `VITE_API_URL` を**削除**（または空に）します。未設定時、フロントエンドは同じドメインの `/api/...` を呼び出します。
   - Vite の環境変数はビルド時に埋め込まれるため、変更後は**再デプロイ**が必要です。
   - Render 側の Cookie 設定は `SameSite=None; Secure` のままでも同一ドメインで動作するため、この時点では Render の変更は不要です。

3. **動作確認**（まず Preview デプロイで確認することを推奨）
   - ブラウザの開発者ツール > Network で、API 呼び出しが `https://<フロントのドメイン>/api/...` になっていること
   - ログイン後、開発者ツール > Application > Cookies で、**フロントのドメイン**に `access_token`（HttpOnly）と `csrf_token` が保存されていること
   - ページを再読み込みしてもログイン状態が維持され、分析履歴が保存されること（Safari でも確認）

4. **Render の環境変数を調整（3 の確認後）**（Blueprint で管理している場合は `render.yaml` も同様に変更）
   | 変数 | 値 | 理由 |
   | --- | --- | --- |
   | `COOKIE_SAMESITE` | `lax` | 同一ドメインになったため `none` は不要。`lax` の方が CSRF に強い |
   | `COOKIE_SECURE` | `true`（変更なし） | HTTPS 限定で Cookie を送る |
   | `CORS_ORIGINS` | Vercel の本番・Preview URL（変更なし） | CSRF 対策の Origin 検証でも使用するため、引き続き必要 |
   | `TRUSTED_PROXY_COUNT` | ログを見て決定（`2` が目安） | Vercel → Render とプロキシが 1 段増えるため |

   - `TRUSTED_PROXY_COUNT` は、レート制限やログで使う「クライアント IP」の取得に影響します。切り替え後に Render のログの `AUDIT ... ip=` を確認し、**全員が同じような Vercel のサーバー IP になっている**場合は `2` に変更してください（そのままだと全利用者が同じ IP 扱いになり、レート制限 100回/分 を共有してしまいます）。利用者ごとの実 IP が出ていれば変更不要です。

> **補足**
> - Render の URL（`*.onrender.com`）に直接アクセスする経路は残ります。Vercel 経由のアクセスだけを受け付けたい場合は、Vercel のドキュメント「Restricting your origin to Vercel traffic」にある秘密ヘッダ方式を検討してください（バックエンド側の対応が別途必要です）。
> - ローカル開発では、`vite.config.ts` のプロキシ設定により、すでに同一オリジン（`/api` → `http://127.0.0.1:8000`）で動作しています。

### 4. パスキー（WebAuthn）ログインの設定

ログイン済みのユーザーはメニューの **「パスキー管理」** から端末ごとにパスキーを追加・名前変更・削除できます。ログイン画面の **「パスキーでログイン」** から、ユーザー名・パスワードを入力せずにログインできます（iCloud キーチェーン / Google パスワードマネージャーの同期パスキーや、別端末の QR コード読み取りにも対応）。パスワードログインも引き続き利用できます。

Render（バックエンド）に次の環境変数を設定します。

| 変数 | 例 | 説明 |
| --- | --- | --- |
| `WEBAUTHN_RP_ID` | `your-app.vercel.app` | **ブラウザで開くフロントエンドのドメイン**（スキーム・ポートなし）。Render の `*.onrender.com` ではありません。独自ドメインの場合は `example.com` のように登録可能ドメインを指定するとサブドメインでも共通で使えます |
| `WEBAUTHN_ORIGINS` | `https://your-app.vercel.app` | ブラウザが送る Origin の完全一致リスト（カンマ区切り）。各 Origin のホストは `WEBAUTHN_RP_ID` と同じか、そのサブドメインである必要があります（不一致は起動時エラー） |
| `WEBAUTHN_RP_NAME` | `TradeAlgo Pro`（既定値） | 任意。パスキー作成時に OS の画面に表示されるサービス名 |
| `WEBAUTHN_CHALLENGE_TTL_SECONDS` | `300`（既定値） | 任意。登録・ログイン用チャレンジの有効期限（秒） |

> **注意**
> - パスキーは RP ID（ドメイン）に紐づきます。`vercel.app` 自体は RP ID に指定できないため、**Vercel の Preview URL（別ホスト名）では本番用に登録したパスキーは使えません**。Preview で試す場合は、その Preview の URL を RP ID / Origin に設定した別環境が必要です。
> - 運用開始後に `WEBAUTHN_RP_ID` を変更すると、登録済みのパスキーはすべて使えなくなります（独自ドメインへ移行する場合は、ユーザーにパスキーの再登録を案内してください）。
> - `/api` を Vercel rewrites 経由にしていても、直接 Render を呼ぶ構成でも、RP ID はフロントエンドのドメインです。
> - パスキー用のテーブル（`webauthn_credentials`, `webauthn_challenges`）はサーバー起動時に自動作成されます。

---

## セキュリティとAPIキー
Gemini API キーおよび J-Quants トークンは、アプリ内の **設定（Settings）** から入力します。初期設定ではブラウザーの `sessionStorage` に保存し、タブを閉じると消去します。明示的に「このブラウザにキーを記憶する」を選んだ場合のみ `localStorage` に保存します。キーは分析リクエストの HTTPS 本文で API へ送信し、サーバー側では永続保存しません。ログイン JWT は `HttpOnly` Cookie で管理します。パスキーはサーバーに公開鍵のみを保存し、秘密鍵は端末（またはパスワードマネージャー）から出ません。登録・ログイン用のチャレンジはサーバー側に保存し、短時間で失効・1回限りで使い捨てます。

---

## 免責事項
本アプリケーションが提供する情報は投資勧誘を目的としたものではありません。投資に関する最終決定は、利用者ご自身の判断において行われるようお願いいたします。ツールの判定はデータに基づく推測であり、利益を保証するものではありません。
