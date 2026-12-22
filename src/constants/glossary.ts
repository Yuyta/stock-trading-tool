import { TradeStyle } from '../types';

export interface GlossaryEntry {
  title: string;
  summary: string;
  guide: string;
}

export const GLOSSARY: Record<string, GlossaryEntry> = {
  per: {
    title: 'PER（株価収益率）',
    summary: '株価が「1株あたり純利益」の何倍かを表す割安性の指標です。',
    guide: '一般的に15倍以下だと割安とされますが、成長企業は高くても許容される場合があります。',
  },
  pbr: {
    title: 'PBR（株価純資産倍率）',
    summary: '会社の解散価値（純資産）に対して株価が何倍かを示します。',
    guide: '1.0倍未満は資産価値より株価が安い「超割安圏」の目安になります。',
  },
  roe: {
    title: 'ROE（自己資本利益率）',
    summary: '株主から預かったお金でどれだけ効率よく利益を稼いだかの指標です。',
    guide: '8%以上が合格点、10〜15%以上は稼ぐ力が非常に高い優良企業の目安です。',
  },
  fcf: {
    title: 'フリーキャッシュフロー（FCF）',
    summary: '本業で稼いだ現金から設備投資を引いた「会社が自由に使える現金」です。',
    guide: '長期保有では配当支払いや借金返済の原資になるため、プラス維持が重要です。',
  },
  debt_to_equity: {
    title: 'D/Eレシオ（負債資本倍率）',
    summary: '自己資本に対して借入金（有利子負債）がどの程度あるかを示します。',
    guide: '100%（1倍）以下が健全な目安、50%以下は財務盤石と評価されやすいです。',
  },
  current_ratio: {
    title: '流動比率',
    summary: '1年以内に支払う負債に対して、換金しやすい資産が何倍あるかの指標です。',
    guide: '120%（1.2倍）〜150%以上あると短期的な資金繰りに余裕があります。',
  },
  operating_margin: {
    title: '営業利益率',
    summary: '売上高のうち本業の利益として何%残ったかを表す競争力の指標です。',
    guide: '10%以上なら価格決定力や強いビジネスモデルを持つ傾向があります。',
  },
  graham: {
    title: 'グレアム指数（PER × PBR）',
    summary: '著名投資家ベンジャミン・グレアムが提唱した割安判定の指標です。',
    guide: '米国株は22.5以下、日本株は30以下が割安の目安とされています。',
  },
  fcf_coverage: {
    title: 'FCF配当カバー率',
    summary: 'フリーキャッシュフローが年間配当支払額の何倍あるかを示します。',
    guide: '1.0倍以上なら無理のない配当、1.5倍以上なら減配リスクが低いと言えます。',
  },
  rsi: {
    title: 'RSI（相対力指数）',
    summary: '直近の値動きから「買われすぎ／売られすぎ」を0〜100で表します。',
    guide: '70以上は買われすぎ警戒、30以下は売られすぎ（反発期待）の目安です。',
  },
  rvol: {
    title: 'RVOL（相対出来高）',
    summary: '普段（過去20平均）と比べて今日の売買量が何倍活発かを示します。',
    guide: '1.5倍以上は投資家の注目・資金流入が増えているサインです。',
  },
  ema: {
    title: 'EMA（指数平滑移動平均線）',
    summary: '直近の株価に重みを置いてトレンドの方向性を示すラインです。',
    guide: '株価がEMAより上かつ線が上向きなら上昇トレンドの目安になります。',
  },
  macd: {
    title: 'MACD',
    summary: '2本の移動平均線の差からトレンド転換を捉える指標です。',
    guide: 'MACDがシグナル線を上抜けると上昇サイン（ゴールデンクロス）です。',
  },
  vix: {
    title: 'VIX指数（恐怖指数）',
    summary: '市場全体の不安・警戒感の大きさを表す指数です。',
    guide: '20以下が平穏、30超は警戒、40超はパニック相場として買いを抑制します。',
  },
  expected_range: {
    title: '予想レンジ',
    summary: '最近の値動きの大きさから計算した、その日の終値が約80%の確率で収まる見込みの範囲です。',
    guide: '上がるか下がるかの予想ではありません。5回に1回ほどは範囲の外に出ます。',
  },
  stop_width: {
    title: '損切りの目安の幅',
    summary: '値動きの大きい銘柄ほど幅を広くし、普段の揺れだけで損切りにかかるのを減らします。',
    guide: '過去約60営業日の値動きから計算します。日足以外と上場直後の銘柄は固定の幅です。',
  },
  accumulation: {
    title: '先回り検知（アキュムレーション）',
    summary: '本格上昇の前に大口資金が静かに株を集める兆候を複合判定します。',
    guide: 'ダイバージェンス・ボラ収縮・出来高増加・割安成長など6要素で評価します。',
  },
};

export const STYLE_INFO: Record<
  TradeStyle,
  {
    label: string;
    shortLabel: string;
    recommendedTimeframe: string;
    description: string;
  }
> = {
  long_hold: {
    label: '長期（将来性・配当重視）',
    shortLabel: '長期保有',
    recommendedTimeframe: '1d',
    description: '企業の将来性・財務健全性・キャッシュフロー・配当の持続性を重視してじっくり評価します。',
  },
  swing: {
    label: '中長期（スイング）',
    shortLabel: 'スイング',
    recommendedTimeframe: '1d',
    description: '数週間〜数ヶ月の値動きを想定し、業績と上昇トレンド・需給のバランスを重視します。',
  },
  day: {
    label: '短期（デイトレ）',
    shortLabel: 'デイトレ',
    recommendedTimeframe: '5m',
    description: '短期チャートと出来高（RVOL）・ニュースの勢いに特化して判定します（長期財務は除外）。',
  },
};

export const QUICK_TICKERS = [
  { symbol: '7203.T', label: 'トヨタ (7203)' },
  { symbol: '6758.T', label: 'ソニーG (6758)' },
  { symbol: '9432.T', label: 'NTT (9432)' },
  { symbol: 'AAPL', label: 'Apple' },
  { symbol: 'NVDA', label: 'NVIDIA' },
];

export function getSignalMeta(signal: string): {
  color: string;
  jaSubtitle: string;
  tone: 'strong-buy' | 'buy' | 'hold' | 'sell';
} {
  if (signal.startsWith('Strong Buy')) {
    return { color: 'var(--success)', jaSubtitle: '強い買い推奨', tone: 'strong-buy' };
  }
  if (signal.startsWith('Buy')) {
    return { color: '#34d399', jaSubtitle: '買い・仕込み検討', tone: 'buy' };
  }
  if (signal.startsWith('Hold')) {
    return { color: 'var(--warning)', jaSubtitle: '保有・様子見', tone: 'hold' };
  }
  return { color: 'var(--danger)', jaSubtitle: '見送り・警戒', tone: 'sell' };
}
