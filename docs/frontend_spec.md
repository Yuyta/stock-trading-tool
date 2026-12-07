# TradeAlgo Pro フロントエンド仕様書

React + TypeScript の画面構成と主要コンポーネントの役割をまとめます。

## ディレクトリ構成

```text
src/
├── App.tsx                 # 画面状態、API連携、ページ統合
├── AuthContext.tsx         # Cookie認証状態と useAuth の公開
├── AuthModal.tsx           # ログイン・新規登録
├── History.tsx             # 分析履歴の検索、閲覧、削除
├── SettingsModal.tsx       # 外部APIキー設定
├── api/client.ts           # Cookie認証・CSRF対応APIクライアント
├── components/
│   ├── Header.tsx
│   ├── SearchSection.tsx
│   ├── PriceChart.tsx
│   ├── SummaryCard.tsx
│   ├── LayerBreakdown.tsx
│   ├── ConfirmModal.tsx
│   ├── Toast.tsx
│   └── HelpTooltip.tsx
├── constants/glossary.ts   # 用語解説・スタイル・サンプル銘柄
├── hooks/useAuth.ts        # 認証Contextの型と参照hook
├── types.ts                # APIモデルに対応する型
└── utils/shareReport.ts    # 分析レポート生成
```

## 主な画面とコンポーネント

- `App.tsx` は認証、設定、分析、履歴、通知の状態を管理し、各画面部品を接続します。
- `SearchSection.tsx` は銘柄候補、サンプル銘柄、スタイルと推奨時間軸の連動を扱います。
- `SummaryCard.tsx` は判定、100点換算スコア、データ充実度、強み・注意点・リスク目安を表示します。
- `PriceChart.tsx` は通貨に合わせた株価表示と EMA、ボリンジャーバンド、出来高の表示切り替えを提供します。
- `LayerBreakdown.tsx` は各分析レイヤーを開閉式で表示し、用語ツールチップを付けます。
- `ConfirmModal.tsx` と `Toast.tsx` はブラウザー標準の確認・通知ダイアログを置き換えます。

## 認証とキーの保存

- JWT は `localStorage` に保存せず、`HttpOnly` Cookie で保持します。
- 状態変更 API は `api/client.ts` を通し、CSRF Cookie と `X-CSRF-Token` を送信します。
- Gemini API キーと J-Quants トークンは既定で `sessionStorage` に保存します。ユーザーが永続保存を選んだ場合だけ `localStorage` を使います。
- 外部APIキーは分析リクエストの HTTPS 本文でバックエンドに渡し、バックエンドでは永続保存しません。

## 型定義とテスト

`src/types.ts` はバックエンドの Pydantic モデルに対応します。フロントエンドの型チェックと本番ビルドは `npm run build`、ユニットテストは `npm test` で実行します。
