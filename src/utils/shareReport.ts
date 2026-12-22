import { AnalysisResult } from '../types';

export function formatSignedPct(value: number | null | undefined): string {
  if (value == null) return '—';
  return `${value > 0 ? '+' : ''}${value}%`;
}

export function buildShareSummaryText(result: AnalysisResult): string {
  const dateStr = new Date().toLocaleString('ja-JP', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });

  const styleLabelMap: Record<string, string> = {
    long_hold: '長期 (将来性・配当重視)',
    swing: '中長期 (スイング)',
    day: '短期 (デイトレ)',
  };

  const { macro, fundamental, technical, qualitative, accumulation, risk, income } = result;
  const pct =
    result.normalized_score ??
    (result.total_score != null && result.max_score > 0
      ? Math.round((result.total_score / result.max_score) * 100)
      : '—');

  let summaryText =
    `【TradeAlgo Pro 分析レポート】\n` +
    `発行日時: ${dateStr}\n` +
    `銘柄: ${result.symbol}${result.symbol_name ? ` (${result.symbol_name})` : ''}\n` +
    `トレードスタイル: ${styleLabelMap[result.trade_style] ?? result.trade_style}\n` +
    `判定: ${result.signal}\n` +
    `総合スコア: ${pct}/100点 (${result.analysis_mode})\n` +
    `========================\n\n`;

  if (result.summary_points?.length) {
    summaryText += `■ 要約\n${result.summary_points.map((p) => `・${p}`).join('\n')}\n\n`;
  }

  summaryText +=
    `■ マクロ環境 (判定: ${macro.passed ? '正常' : '警戒'})\n` +
    `・VIX: ${macro.vix ?? '—'} (${macro.vix_mode})\n` +
    `・米10年債: ${macro.us10y ?? '—'}% / USD/JPY(20日): ${formatSignedPct(macro.usdjpy_change_20d)}\n\n`;

  if (fundamental) {
    summaryText +=
      `■ ファンダメンタル・将来性 (${fundamental.sub_total}/${fundamental.max_score})\n` +
      `・PER: ${fundamental.per ?? '—'}倍 / PBR: ${fundamental.pbr ?? '—'}倍 / ROE: ${fundamental.roe ?? '—'}%\n` +
      `${fundamental.future_outlook ? `・将来性評価: ${fundamental.future_outlook}\n` : ''}` +
      `・根拠:\n${fundamental.reasons.map((r) => `  - ${r}`).join('\n')}\n\n`;
  }

  if (income) {
    summaryText +=
      `■ 配当・持続性 (${income.score}/${income.max_score})\n` +
      `・利回り: ${income.dividend_yield ?? '—'}% / 配当性向: ${income.payout_ratio ?? '—'}%\n` +
      `・FCFカバー率: ${income.fcf_dividend_coverage ?? '—'}倍 / 連続維持: ${income.dividend_streak_years ?? '—'}年\n\n`;
  }

  if (technical) {
    summaryText +=
      `■ テクニカル (${technical.score}/${technical.max_score})\n` +
      `・現在値: ${technical.current_price?.toLocaleString() ?? '—'} / RSI: ${technical.rsi ?? '—'} / 出来高比: ${technical.volume_ratio ?? '—'}x\n\n`;
  }

  if (qualitative) {
    summaryText += `■ 定性・ニュース (${qualitative.score}/${qualitative.max_score}, ${qualitative.data_source})\n\n`;
  }

  if (accumulation) {
    summaryText += `■ 先回り検知 (${accumulation.score}/${accumulation.max_score}, 確信度: ${accumulation.confidence ?? '—'}%)\n\n`;
  }

  if (risk) {
    summaryText +=
      `■ リスク管理\n` +
      `${(risk.expected_ranges ?? []).map((r) => `・予想レンジ (${r.horizon_days}営業日後・約${r.confidence_pct}%の確率): ${r.low.toLocaleString()}〜${r.high.toLocaleString()}\n`).join('')}` +
      `${risk.trailing_stop_base ? `・${risk.trailing_stop_base_label}: ${risk.trailing_stop_base.toLocaleString()}\n` : ''}` +
      `${risk.trailing_stop_high ? `・${risk.trailing_stop_high_label}: ${risk.trailing_stop_high.toLocaleString()}\n` : ''}\n`;
  }

  summaryText += `----------\n#株 #株式分析 #TradeAlgoPro`;
  return summaryText;
}

export async function shareAnalysisReport(result: AnalysisResult): Promise<'shared' | 'copied' | 'cancelled' | 'failed'> {
  const summaryText = buildShareSummaryText(result);
  try {
    if (navigator.share) {
      await navigator.share({
        title: `TradeAlgo Pro: ${result.symbol} 判定`,
        text: summaryText,
      });
      return 'shared';
    }
  } catch (err) {
    if (err instanceof Error && err.name === 'AbortError') {
      return 'cancelled';
    }
  }

  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(summaryText);
      return 'copied';
    }
    const textArea = document.createElement('textarea');
    textArea.value = summaryText;
    textArea.style.position = 'fixed';
    textArea.style.left = '-9999px';
    document.body.appendChild(textArea);
    textArea.focus();
    textArea.select();
    document.execCommand('copy');
    textArea.remove();
    return 'copied';
  } catch {
    return 'failed';
  }
}
