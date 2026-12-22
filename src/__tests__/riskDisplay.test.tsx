import { render, screen } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { LayerBreakdown } from '../components/LayerBreakdown';
import { SummaryCard } from '../components/SummaryCard';
import { AnalysisResult, RiskInfo } from '../types';
import { buildShareSummaryText } from '../utils/shareReport';

const risk: RiskInfo = {
  liquidity_ok: true,
  trailing_stop_base: 948,
  trailing_stop_base_label: '損切り目安 (−5.2%)',
  trailing_stop_high: 930,
  trailing_stop_high_label: '高値から −7.4%',
  annual_volatility_pct: 16.5,
  expected_ranges: [{ horizon_days: 20, low: 930.5, high: 1074.6, low_pct: -6.9, high_pct: 7.5, confidence_pct: 80 }],
  stop_is_volatility_based: true,
  warnings: [],
};

const result: AnalysisResult = {
  symbol: '7203.T',
  signal: 'Buy',
  trade_style: 'swing',
  max_score: 100,
  normalized_score: 70,
  analysis_mode: '基本モード',
  macro: {
    vix_mode: 'normal', commodity_alert: false, usdjpy_trend: 0, strong_sectors: [], weak_sectors: [], passed: true, warnings: [],
  },
  risk,
  summary_points: ['予想レンジ: 20営業日後は 930.50〜1,074.60 に約80%の確率で収まる見込み'],
  l3_l6_divergence: false,
  is_near_earnings: false,
  reliability_rating: 'normal',
};

const formatPrice = (v: number) => `¥${v}`;

describe('予想レンジと損切り目安の表示', () => {
  it('shows the range, its basis and the volatility based stop', () => {
    render(<LayerBreakdown result={result} formatPrice={formatPrice} />);
    expect(screen.getByText(/予想レンジ 20営業日後/)).toBeInTheDocument();
    expect(screen.getByText(/¥930.5〜¥1074.6/)).toBeInTheDocument();
    expect(screen.getByText('-6.9%〜+7.5%')).toBeInTheDocument();
    expect(screen.getByText(/方向の予想ではありません.*年率16.5%/)).toBeInTheDocument();
    expect(buildShareSummaryText(result)).toContain('予想レンジ (20営業日後・約80%の確率): 930.5〜1,074.6');
  });

  it('still renders old history without the new fields', () => {
    const old = {
      liquidity_ok: true, trailing_stop_base: 930, trailing_stop_base_label: '損切り目安 (−7%)',
      trailing_stop_high_label: '高値から −10%', warnings: [],
    } as RiskInfo;
    render(<LayerBreakdown result={{ ...result, risk: old }} formatPrice={formatPrice} />);
    expect(screen.getByText(/損切り目安 \(−7%\)/)).toBeInTheDocument();
    expect(screen.queryByText(/方向の予想ではありません/)).not.toBeInTheDocument();
    expect(buildShareSummaryText({ ...result, risk: old })).not.toContain('・予想レンジ (');
  });

  it('explains which bar the signal is based on while the latest one is still open', () => {
    const { rerender } = render(<SummaryCard result={result} isSharing={false} onShare={vi.fn()} />);
    expect(screen.getByText('予想レンジ')).toBeInTheDocument();
    expect(screen.queryByText(/値が確定した/)).not.toBeInTheDocument();
    rerender(
      <SummaryCard result={{ ...result, price_is_live: true, basis_date: '2026-12-22' }} isSharing={false} onShare={vi.fn()} />,
    );
    expect(screen.getByText(/値が確定した12\/22の足まで/)).toBeInTheDocument();
  });
});
