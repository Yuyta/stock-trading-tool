export type TradeStyle = 'long_hold' | 'swing' | 'day';

export interface AnalyzeRequest {
  symbol: string;
  timeframe: string;
  trade_style?: TradeStyle | string;
  jquants_api_key?: string;
  gemini_api_key?: string;
}

export interface ChartDataPoint {
  time: string;
  price: number;
  volume?: number;
  ema9?: number;
  ema20?: number;
  ema50?: number;
  ema75?: number;
  ema200?: number;
  bollinger_upper?: number;
  bollinger_lower?: number;
}

export interface MacroResult {
  vix?: number;
  vix_mode: string;
  oil_sigma?: number;
  gold_sigma?: number;
  commodity_alert: boolean;
  market_below_ma75?: boolean;
  us10y?: number;
  usdjpy_trend: number;
  usdjpy_change_20d?: number | null;
  nasdaq_below_ma75?: boolean;
  strong_sectors: string[];
  weak_sectors: string[];
  passed: boolean;
  block_reason?: string;
  warnings: string[];
}

export interface FundamentalResult {
  growth_score: number;
  valuation_score: number;
  future_score: number;
  sub_total: number;
  max_score: number;
  op_income_growth_avg?: number;
  per?: number;
  forward_per?: number;
  pbr?: number;
  roe?: number;
  revenue_growth?: number;
  operating_margin?: number;
  earnings_growth?: number;
  debt_to_equity?: number;
  current_ratio?: number;
  free_cash_flow?: number;
  analyst_upside_pct?: number;
  future_outlook?: string;
  data_source: string;
  reasons: string[];
}

export interface TechnicalResult {
  score: number;
  max_score: number;
  ema9?: number;
  ema20?: number;
  ema50?: number;
  ema75?: number;
  ema200?: number;
  current_price?: number;
  golden_cross: boolean;
  above_ema75: boolean;
  rsi?: number;
  bollinger_upper?: number;
  bollinger_lower?: number;
  macd?: number;
  macd_signal?: number;
  vwap?: number;
  volume_surge: boolean;
  volume_ratio?: number;
  reasons: string[];
}

export interface QualitativeResult {
  score: number;
  max_score: number;
  sentiment: string;
  news_analyzed: boolean;
  data_source: string;
  reasons: string[];
}

export interface IncomeResult {
  score: number;
  max_score: number;
  dividend_yield?: number;
  five_year_avg_yield?: number;
  payout_ratio?: number;
  graham_number?: number;
  fcf_dividend_coverage?: number;
  dividend_streak_years?: number;
  dividend_cut_recent?: boolean;
  data_source: string;
  reasons: string[];
}

export interface AccumulationResult {
  score: number;
  max_score: number;
  confidence?: number;
  signal_label?: string;
  stopped: boolean;
  divergence_score: number;
  sector_gap_score: number;
  volatility_squeeze_score: number;
  volume_trend_score: number;
  early_trend_score: number;
  value_growth_score: number;
  combo_bonus: number;
  triggered_conditions: string[];
  stoppers: string[];
  reasons: string[];
  is_reliable: boolean;
  has_funda: boolean;
  has_supply: boolean;
  score_momentum: number;
}

/** 直近の値動きの大きさから見積もった予想レンジ（上がるか下がるかは予想しない） */
export interface ExpectedRange {
  horizon_days: number;
  low: number;
  high: number;
  low_pct: number;
  high_pct: number;
  confidence_pct: number;
}

export interface RiskInfo {
  liquidity_ok?: boolean;
  avg_daily_volume?: number;
  trailing_stop_base?: number;
  trailing_stop_base_label: string;
  trailing_stop_high?: number;
  trailing_stop_high_label: string;
  // 以下は古い履歴の result_json には含まれない
  annual_volatility_pct?: number | null;
  expected_ranges?: ExpectedRange[];
  stop_is_volatility_based?: boolean;
  warnings: string[];
}

export interface AnalysisResult {
  symbol: string;
  symbol_name?: string;
  signal: string;
  trade_style: string;
  total_score?: number;
  max_score: number;
  normalized_score?: number;
  data_completeness_pct?: number;
  analysis_mode: string;
  macro: MacroResult;
  fundamental?: FundamentalResult;
  technical?: TechnicalResult;
  qualitative?: QualitativeResult;
  income?: IncomeResult;
  accumulation?: AccumulationResult;
  risk?: RiskInfo;
  chart_data?: ChartDataPoint[];
  error?: string;
  summary_points?: string[];
  future_outlook_label?: string;
  l3_l6_divergence: boolean;
  is_near_earnings: boolean;
  sector_flow_match?: boolean;
  reliability_rating: string;
  prev_signal?: string;
  /** 取引時間中の分析。表示する株価は現在値、判定は basis_date までの確定した足に基づく */
  price_is_live?: boolean;
  basis_date?: string | null;
  splits?: { date: string; ratio: number }[];
}

export interface AppSettings {
  jquantsApiKey: string;
  geminiApiKey: string;
  persistInLocalStorage?: boolean;
}

export interface User {
  id: string;
  username: string;
  created_at: string;
}

export interface AuthState {
  user: User | null;
  isLoading: boolean;
}

/** 履歴一覧の1件（一覧 API は通信量削減のため result_json を返さない） */
export interface AnalysisHistory {
  id: string;
  user_id: string;
  symbol: string;
  symbol_name?: string;
  trade_style: string;
  signal: string;
  total_score?: number;
  max_score: number;
  analysis_mode: string;
  created_at: string;
  note?: string | null;
  tags?: string[];
}

export interface LayerDelta {
  key: string;
  label: string;
  previous?: number | null;
  current?: number | null;
  max_score?: number | null;
  delta?: number | null;
}

/** 同じ銘柄・同じ投資スタイルの直前の分析との差分 */
export interface HistoryComparison {
  previous_id: string;
  previous_created_at: string;
  previous_signal: string;
  current_signal: string;
  signal_changed: boolean;
  previous_score_pct?: number | null;
  current_score_pct?: number | null;
  score_delta?: number | null;
  previous_price?: number | null;
  current_price?: number | null;
  price_change_pct?: number | null;
  split_adjusted?: boolean;
  previous_rsi?: number | null;
  current_rsi?: number | null;
  layers: LayerDelta[];
  new_conditions: string[];
  lost_conditions: string[];
}

export interface AnalysisHistoryDetail extends AnalysisHistory {
  result_json: string;
  comparison?: HistoryComparison | null;
}

export interface HistorySaveResponse extends AnalysisHistory {
  comparison?: HistoryComparison | null;
}

export interface HistoryTimelinePoint {
  id: string;
  created_at: string;
  signal: string;
  trade_style: string;
  score_pct?: number | null;
  price?: number | null;
  rsi?: number | null;
}

export interface SearchResult {
  symbol: string;
  name: string;
  exchange: string;
  type: string;
}

// ===== 答え合わせ（シグナル成績） =====

export type PerformanceVerdict = 'insufficient' | 'similar' | 'better' | 'worse';

export interface PerformanceStats {
  horizon: number;
  evaluated: number;
  /** 同じ銘柄で評価期間が重なる分析を1件と数えた件数 */
  independent?: number;
  win_rate?: number | null;
  avg_return?: number | null;
  median_return?: number | null;
  best?: number | null;
  worst?: number | null;
  /** 市場平均（TOPIX・S&P500 連動 ETF）との差の平均 */
  avg_excess?: number | null;
  win_ci_low?: number | null;
  win_ci_high?: number | null;
  /** 判定に関係なく、分析した全銘柄で同じ「当たり」になった割合 */
  baseline_rate?: number | null;
  verdict?: PerformanceVerdict | null;
}

export interface RangeAccuracy {
  horizon: number;
  evaluated: number;
  hit_rate?: number | null;
  target: number;
}

export interface PerformanceGroup {
  group: 'strong_buy' | 'buy' | 'hold' | 'avoid' | string;
  label: string;
  count: number;
  results: PerformanceStats[];
}

export interface PerformanceItem {
  history_id: string;
  symbol: string;
  symbol_name?: string | null;
  signal: string;
  group: string;
  created_at: string;
  base_price?: number | null;
  returns: { horizon: number; return_pct?: number | null; excess_pct?: number | null }[];
}

export interface MyScorePerformance {
  threshold: number;
  count: number;
  results: PerformanceStats[];
}

export interface PerformanceResponse {
  trade_style: string;
  horizons: number[];
  analyzed_count: number;
  symbol_count: number;
  truncated: boolean;
  missing_symbols: string[];
  overall?: PerformanceStats[];
  range_accuracy?: RangeAccuracy[];
  groups: PerformanceGroup[];
  items: PerformanceItem[];
  my_score?: MyScorePerformance | null;
}

// ===== 画面 =====

export type AppView = 'home' | 'history' | 'watchlist' | 'portfolio';

// ===== ウォッチリスト =====

export interface LatestAnalysis {
  history_id: string;
  trade_style: string;
  signal: string;
  score_pct?: number | null;
  price?: number | null;
  created_at: string;
}

export interface WatchlistItem {
  id: string;
  symbol: string;
  symbol_name?: string | null;
  created_at: string;
  latest: LatestAnalysis[];
}

// ===== 保有銘柄 =====

export interface Holding {
  id: string;
  symbol: string;
  symbol_name?: string | null;
  currency: 'JPY' | 'USD' | string;
  quantity: number;
  avg_cost: number;
  acquired_on?: string | null;
  note?: string | null;
  created_at: string;
  /** 登録後の株式分割で換算した倍率（quantity / avg_cost は換算後の値） */
  split_factor?: number;
  cost_basis: number;
  current_price?: number | null;
  price_date?: string | null;
  price_source?: 'close' | 'analysis' | null;
  market_value?: number | null;
  unrealized_pl?: number | null;
  unrealized_pl_pct?: number | null;
  latest_signal?: string | null;
  latest_trade_style?: string | null;
  latest_analysis_at?: string | null;
  stop_base?: number | null;
  stop_distance_pct?: number | null;
  alerts: string[];
}

export interface PortfolioTotal {
  currency: string;
  cost_basis: number;
  market_value?: number | null;
  unrealized_pl?: number | null;
  unrealized_pl_pct?: number | null;
  priced_count: number;
  holding_count: number;
}

export interface Portfolio {
  holdings: Holding[];
  totals: PortfolioTotal[];
}

// ===== ユーザー設定（マイスコア） =====

export interface LayerWeights {
  fundamental: number;
  technical: number;
  qualitative: number;
  income: number;
  accumulation: number;
}

export interface UserPreferences {
  default_trade_style?: TradeStyle | null;
  my_score_enabled: boolean;
  layer_weights: LayerWeights;
  buy_threshold: number;
}
