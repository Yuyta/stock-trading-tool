# 設計書（TradeAlgo Pro アップデートアーキテクチャ）

## 1. システム構成

```text
[ブラウザ (React + Vite)]
   │  HTTPS / Credentials (HttpOnly Cookie + X-CSRF-Token)
   ▼
[Web/Static Host (Vercel)] ── セキュリティヘッダ (CSP, HSTS, XFO)
   │  /api/* (Same-Origin Proxy または 明示許可された CORS Origin)
   ▼
[API Server (FastAPI / Render)]
   ├── Middleware: SecurityHeaders / CORS / SlidingWindowRateLimiter / AuditLogging
   ├── Routers: auth (/api/signup, /api/login, /api/logout, /api/me, /api/user, /api/csrf)
   │            analysis (/api/analyze, /api/search, /api/health, /api/health/db)
   │            history (/api/history, /api/history/{id})
   ├── Services:
   │    ├── data_fetcher.py (yfinance + J-Quants + TTL Macro Cache + Safe RSS Parser)
   │    └── analysis/ (macro, fundamental, technical, qualitative, income, accumulation, risk, engine)
   └── Database (SQLite / PostgreSQL via SQLAlchemy)
```

---

## 2. ディレクトリ構成設計

### 2.1 バックエンド (`backend/`)
```text
backend/
├── main.py                  # FastAPI アプリ初期化・ミドルウェア・ルーター登録
├── config.py                # 環境変数・本番セキュリティ検証・定数管理
├── database.py              # SQLAlchemy 接続管理 + スキーマ互換チェック
├── db_models.py             # User (token_version追加), AnalysisHistory
├── models.py                # 厳格な入力バリデーション付き Pydantic スキーマ
├── auth_utils.py            # bcrypt, JWT (sub=user.id, tv, jti), CSRF検証, Cookie設定
├── rate_limiter.py          # エンドポイント別・TTL/上限付きスライディングウィンドウ制限
├── data_fetcher.py          # 価格・マクロ(キャッシュ付)・財務(CF/BS/成長/配当履歴)・ニュース取得
├── analyzer.py              # 後方互換ファサード (analysis/engine へ委譲)
├── routers/
│   ├── auth.py              # 認証・退会・セッション管理エンドポイント
│   ├── analysis.py          # 分析・銘柄検索・ヘルスチェック
│   └── history.py           # 履歴CRUD
└── services/
    └── analysis/
        ├── __init__.py
        ├── utils.py         # 数値検証・クランプ・指標ヘルパー
        ├── macro.py         # Layer 1: マクロ環境・セクターローテーション
        ├── fundamental.py   # Layer 2: 収益性・バリュエーション + 長期将来性/健全性
        ├── technical.py     # Layer 3: スタイル別正規化テクニカル (40点満点)
        ├── qualitative.py   # Layer 4: ニュース感情・長期事業展望 AI分析
        ├── income.py        # Layer 5: 配当・インカム + 持続性・連続配当履歴
        ├── accumulation.py  # Layer 6: 先回り検知 (6要素 + コンボ)
        ├── bars.py          # 取引時間中の未確定の足の判定
        ├── volatility.py    # 値動きの大きさ・予想レンジ・損切り幅
        ├── risk.py          # リスク管理・損切り目安
        └── engine.py        # 統合スコアリング・制約・ストッパー・要約テキスト生成
```

### 2.2 フロントエンド (`src/`)
```text
src/
├── api/
│   └── client.ts            # 統一APIクライアント (Cookie認証・CSRFヘッダ・エラー整形)
├── constants/
│   └── glossary.ts          # 初心者向け用語解説・スタイル説明データ
├── components/
│   ├── Header.tsx           # ナビゲーション・接続ステータス・ユーザーメニュー
│   ├── SearchSection.tsx    # 銘柄入力・オートコンプリート・サンプル銘柄・スタイル/時間軸連動
│   ├── PriceChart.tsx       # インタラクティブチャート (指標トグル・出来高表示・主要指標)
│   ├── SummaryCard.tsx      # 結論ファースト総合判定カード + 3点要約 + バッジ
│   ├── LayerBreakdown.tsx   # タブ切替式レイヤー詳細 + 初心者向けツールチップ
│   ├── ConfirmModal.tsx     # window.confirm 置換用モーダル
│   └── Toast.tsx            # alert() 置換用トースト通知
├── App.tsx                  # 画面状態・レイアウト統合
├── AuthContext.tsx          # Cookieベース認証コンテキスト
├── AuthModal.tsx            # ログイン / サインアップモーダル（パスワード要件ガイド付き）
├── SettingsModal.tsx        # APIキー設定モーダル（sessionStorage基本・正確な説明）
├── History.tsx              # 判定履歴一覧（安全なJSONパース・カスタム確認削除）
└── types.ts                 # バックエンドモデルと同期した型定義
```

---

## 3. セキュリティ設計

### 3.1 認証・CSRF・Cookie 設計
- **JWT 構造**:
  - `sub`: `str(user.id)`（UUID、変更不可）
  - `tv`: `user.token_version`（ログアウト・退会等でインクリメント）
  - `jti`: ランダム UUID
  - `iat`, `exp`: UTC (`datetime.now(timezone.utc)`)
- **Cookie 配信**:
  - Cookie名: `access_token`（`HttpOnly=True`, `Path=/`, `SameSite=lax` またはクロスオリジン環境変数指定時は `none` + `Secure=True`）
  - 既存テストや Bearer ヘッダ利用クライアントとの後方互換として、`Authorization: Bearer` ヘッダも受け入れつつ、ブラウザ UI からは `HttpOnly` Cookie のみを利用する（`localStorage` へトークンを一切書かない）。
- **CSRF 保護 (Double Submit Cookie)**:
  - ログイン成功時および `GET /api/csrf` で `csrf_token` Cookie（`HttpOnly=False`, JS読取可）を発行。
  - Cookie 認証による変更系リクエスト（`POST /api/history`, `DELETE /api/history/*`, `DELETE /api/user`, `POST /api/logout`）では、ヘッダ `X-CSRF-Token` と `csrf_token` Cookie の一致（定数時間比較 `hmac.compare_digest`）を検証する。

### 3.2 レート制限とIP識別
- プロキシ環境での正確なIP取得: `TRUSTED_PROXY_COUNT` 等に基づき `X-Forwarded-For` を安全に解析（デフォルトは直近クライアントIP、設定時のみプロキシ手前IP採用）。
- エンドポイント区分：
  - `auth_strict`（`/api/login`, `/api/signup`）: 10回 / 60秒（ブルートフォース対策）
  - `analyze`（`/api/analyze`）: 20回 / 60秒（計算・外部API負荷保護）
  - `general`（その他）: 90回 / 60秒
- ストア上限（例：最大10,000 IPキー）と定期期限切れ掃除によりメモリリークを防止する。

### 3.3 ログとエラー制御
- `logging.Filter` を実装し、万一例外メッセージやヘッダに `AIza...`（Geminiキー）や Bearer トークン等のパターンが含まれても `[REDACTED]` へマスクする。
- API レスポンスの `reasons` や `error` には生のスタックトレースや `str(e)` を返さない。

---

## 4. 判定ロジック・長期将来性設計

### 4.1 統合スコア計算フローの修正
1. 各レイヤー（L1〜L6）の独立スコア算出（この時点で L6 の信頼性減点・バランス補正も完結させる）。
2. スタイル別ウェイトと減衰係数（例：長期で EMA200 未満の L3 減衰、デイトレレンジ減衰等）を適用。
3. **有効満点の正規化**: データが取得できた項目のみを分母として `ratio = integrated_total / integrated_max`（0.0〜1.0）を算出し、100点換算で分かりやすく提示する。
4. **モメンタム計算**: 減衰前の生 L3 スコア同士（本日 vs 前日）で比較し、不整合を排除する。`long_hold` では前日比の短期ノイズによる即 `Sell / Avoid` 降格を行わない。

### 4.2 長期保有（`long_hold`）の将来性スコア拡張
`FundamentalResult`（最大 40 点 + 将来性・健全性拡張、または内部配点再編で `max_score` 管理）および `IncomeResult` に以下を組み込む：
- **財務安全性（Financial Health: 最大 15 点）**:
  - D/Eレシオ / 自己資本比率（低レバレッジなら加点、過剰負債は減点）
  - 営業キャッシュフロー黒字 ＆ フリーキャッシュフロー（FCF）黒字
  - 流動比率（短期支払能力 ≥ 1.2 で加点）
- **将来成長性・事業の質（Future Prospects: 最大 15 点）**:
  - 売上高成長率（Revenue Growth）
  - 営業利益率（Operating Margin: 10%以上で高収益・競争優位）
  - Forward PER vs Trailing PER 改善（来期増益期待） / 予想利益成長率
- **既存指標（収益・割安性: 最大 30 点）**:
  - 営業利益成長率（10点）、PER（6点）、PBR（6点）、ROE（8点）
- **長期保有でのレイヤー重み**:
  - L2（ファンダ＋将来性・健全性）: `1.6`
  - L5（配当・持続性：FCF配当カバー率＋連続配当実績追加）: `1.5`
  - L4（定性・AI事業展望）: `1.0`
  - L3（長期テクニカル：200日線・RSI・52週位置）: `0.7`
  - L6（先回り検知：長期蓄積）: `0.9`

### 4.3 サマリー自動生成（`summary_points`）
`AnalysisResult` にユーザー・初心者向けの `summary_points: List[str]`（最大3〜5個の要点）および `future_outlook_label: Optional[str]` を追加し、バックエンドがロジックの根拠から自然な日本語の要点を返す。

総合スコアの正規化値 (`normalized_score`) とデータ充実度 (`data_completeness_pct`) は別々に返す。データ充実度は、スタイル別の全レイヤー配点に対して実際に取得できた満点の重み付き比率であり、先回り検知レイヤーの信頼度とは区別して表示する。J-Quants の成長率は2期以上のFY実績がある場合のみ計算し、FYが不足しているときは四半期データを混ぜない。
