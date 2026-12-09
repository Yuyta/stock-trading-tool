import { AnalysisResult, AppSettings, HistorySaveResponse, TradeStyle } from '../types';
import { apiFetch } from './client';

export interface AnalyzeParams {
  symbol: string;
  timeframe: string;
  tradeStyle: TradeStyle;
  settings: AppSettings;
}

/** 銘柄を分析する（API キーはブラウザ側の設定から都度送る） */
export function analyzeSymbol({ symbol, timeframe, tradeStyle, settings }: AnalyzeParams): Promise<AnalysisResult> {
  return apiFetch<AnalysisResult>('/api/analyze', {
    method: 'POST',
    body: JSON.stringify({
      symbol: symbol.trim().toUpperCase(),
      timeframe,
      trade_style: tradeStyle,
      jquants_refresh_token: settings.jquantsRefreshToken || undefined,
      gemini_api_key: settings.geminiApiKey || undefined,
    }),
  });
}

/** 分析結果を履歴に保存し、前回分析との比較を受け取る（ログイン時のみ呼ぶ） */
export function saveAnalysisHistory(data: AnalysisResult): Promise<HistorySaveResponse> {
  return apiFetch<HistorySaveResponse>('/api/history', {
    method: 'POST',
    requireCsrf: true,
    body: JSON.stringify({
      symbol: data.symbol,
      symbol_name: data.symbol_name,
      trade_style: data.trade_style,
      signal: data.signal,
      total_score: data.total_score,
      max_score: data.max_score,
      analysis_mode: data.analysis_mode,
      result_json: JSON.stringify(data),
    }),
  });
}

/** スタイルごとの既定の時間軸 */
export function defaultTimeframe(style: TradeStyle): string {
  return style === 'day' ? '5m' : '1d';
}
