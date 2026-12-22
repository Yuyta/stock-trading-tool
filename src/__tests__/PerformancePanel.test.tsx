import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { PerformancePanel } from '../components/PerformancePanel';

const mockFetch = vi.fn<typeof fetch>();
global.fetch = mockFetch;

function jsonResponse(body: unknown): Response {
  return { ok: true, status: 200, json: async () => body } as Response;
}

const stats = (horizon: number, evaluated: number, win: number | null, avg: number | null) => ({
  horizon, evaluated, win_rate: win, avg_return: avg, median_return: avg, best: avg, worst: avg,
});

const response = {
  trade_style: 'swing',
  horizons: [5, 20],
  analyzed_count: 3,
  symbol_count: 2,
  truncated: false,
  missing_symbols: ['ZZZ'],
  groups: [
    { group: 'strong_buy', label: '強い買い', count: 0, results: [stats(5, 0, null, null), stats(20, 0, null, null)] },
    { group: 'buy', label: '買い', count: 2, results: [stats(5, 2, 50, 1.5), stats(20, 0, null, null)] },
    { group: 'hold', label: '様子見', count: 0, results: [stats(5, 0, null, null), stats(20, 0, null, null)] },
    { group: 'avoid', label: '見送り・売り', count: 1, results: [stats(5, 1, 100, -4), stats(20, 0, null, null)] },
  ],
  items: [
    { history_id: 'h1', symbol: 'AAPL', symbol_name: 'Apple', signal: 'Buy', group: 'buy', created_at: '2026-11-01T00:00:00Z', base_price: 100, returns: [{ horizon: 5, return_pct: 3 }, { horizon: 20, return_pct: null }] },
  ],
  my_score: null,
};

describe('PerformancePanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockFetch.mockResolvedValue(jsonResponse(response));
  });

  it('renders group stats, pending cells and recent items', async () => {
    const onOpenDetail = vi.fn();
    render(<PerformancePanel onOpenDetail={onOpenDetail} />);

    expect(await screen.findByText('勝率 50%')).toBeInTheDocument();
    expect(screen.getByText('平均 +1.5%')).toBeInTheDocument();
    expect(screen.getByText('平均 -4%')).toBeInTheDocument();
    expect(screen.getAllByText('評価待ち')).toHaveLength(2);
    expect(screen.queryByText('強い買い')).not.toBeInTheDocument();
    expect(screen.getByText(/株価を取得できなかった銘柄: ZZZ/)).toBeInTheDocument();
    expect(screen.getByText('20日: 待ち')).toBeInTheDocument();

    fireEvent.click(screen.getByText('Apple'));
    expect(onOpenDetail).toHaveBeenCalledWith('h1');
  });

  it('refetches when the trade style changes', async () => {
    render(<PerformancePanel onOpenDetail={vi.fn()} />);
    await screen.findByText('勝率 50%');
    fireEvent.click(screen.getByRole('tab', { name: '長期保有' }));
    await waitFor(() => {
      expect(String(mockFetch.mock.calls[mockFetch.mock.calls.length - 1]?.[0])).toContain('trade_style=long_hold');
    });
  });

  it('compares win rates with the overall baseline and flags small samples', async () => {
    const buy = {
      ...stats(5, 60, 56, 1.2), independent: 45, avg_excess: -0.3,
      win_ci_low: 41.2, win_ci_high: 69.8, baseline_rate: 57.3, verdict: 'similar',
    };
    const avoid = { ...stats(5, 4, 100, -4), independent: 4, baseline_rate: 42.7, verdict: 'insufficient' };
    mockFetch.mockResolvedValue(jsonResponse({
      ...response,
      horizons: [5],
      overall: [{ ...stats(5, 64, 57.3, 1.4), avg_excess: 0.1 }],
      range_accuracy: [{ horizon: 5, evaluated: 40, hit_rate: 82.5, target: 80 }],
      groups: [
        { group: 'buy', label: '買い', count: 60, results: [buy] },
        { group: 'avoid', label: '見送り・売り', count: 4, results: [avoid] },
      ],
    }));
    render(<PerformancePanel onOpenDetail={vi.fn()} />);

    expect(await screen.findByText('分析した全銘柄')).toBeInTheDocument();
    expect(screen.getByText('上昇 57.3%')).toBeInTheDocument();
    expect(screen.getByText('全体と差なし')).toBeInTheDocument();
    expect(screen.getByText('件数不足')).toBeInTheDocument();
    expect(screen.getByText('全体 57.3%・誤差の範囲 41〜70%')).toBeInTheDocument();
    expect(screen.getByText('市場平均との差 -0.3%')).toBeInTheDocument();
    expect(screen.getByText(/重複を除くと45/)).toBeInTheDocument();
    expect(screen.getByText('5営業日後 82.5%（40件・目標80%）')).toBeInTheDocument();
  });
});
