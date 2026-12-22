import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Portfolio } from '../Portfolio';
import * as AuthContext from '../AuthContext';

vi.mock('../AuthContext', () => ({ useAuth: vi.fn() }));

const mockFetch = vi.fn<typeof fetch>();
global.fetch = mockFetch;

function jsonResponse(body: unknown, status = 200): Response {
  return { ok: status < 400, status, json: async () => body } as Response;
}

const portfolio = {
  holdings: [
    {
      id: 'p1', symbol: '7203.T', symbol_name: 'Toyota', currency: 'JPY', quantity: 100, avg_cost: 2000,
      created_at: '2026-12-01T00:00:00Z', cost_basis: 200000, current_price: 1800, price_date: '2026-12-09',
      price_source: 'close', market_value: 180000, unrealized_pl: -20000, unrealized_pl_pct: -10,
      latest_signal: '見送り', latest_trade_style: 'swing', latest_analysis_at: '2026-12-08T00:00:00Z',
      stop_base: 1850, stop_distance_pct: -2.78, alerts: ['損切り目安を下回っています'],
    },
  ],
  totals: [
    { currency: 'JPY', cost_basis: 200000, market_value: 180000, unrealized_pl: -20000, unrealized_pl_pct: -10, priced_count: 1, holding_count: 1 },
  ],
};

describe('Portfolio', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    document.cookie = 'csrf_token=test-csrf';
    vi.mocked(AuthContext.useAuth).mockReturnValue({
      user: { id: 'u1', username: 'alice', created_at: '2026-01-01T00:00:00Z' },
      isLoading: false,
      login: vi.fn(),
      logout: vi.fn().mockResolvedValue(undefined),
      setUser: vi.fn(),
    });
  });

  it('shows holdings, totals and alerts', async () => {
    mockFetch.mockResolvedValue(jsonResponse(portfolio));
    const onAnalyzeSymbol = vi.fn();
    render(<Portfolio onBack={vi.fn()} onAnalyzeSymbol={onAnalyzeSymbol} />);

    expect(await screen.findByText('Toyota')).toBeInTheDocument();
    expect(screen.getByText('損切り目安を下回っています', { exact: false })).toBeInTheDocument();
    expect(screen.getByText('日本株（円）・1件')).toBeInTheDocument();
    expect(screen.getAllByText('-10.00%').length).toBeGreaterThan(0);
    expect(screen.getByText('2026-12-09 終値')).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText('7203.T を分析'));
    expect(onAnalyzeSymbol).toHaveBeenCalledWith('7203.T');
  });

  it('adds a holding through the form', async () => {
    mockFetch.mockImplementation(async (_input, init) => {
      if (init?.method === 'POST') return jsonResponse({}, 201);
      return jsonResponse({ holdings: [], totals: [] });
    });
    render(<Portfolio onBack={vi.fn()} onAnalyzeSymbol={vi.fn()} />);
    await screen.findByText(/保有銘柄はまだ登録されていません/);

    fireEvent.click(screen.getByText('追加'));
    const save = screen.getByText('保存する');
    expect(save).toBeDisabled();
    fireEvent.change(screen.getByLabelText('銘柄コード'), { target: { value: 'aapl' } });
    fireEvent.change(screen.getByLabelText('株数'), { target: { value: '10' } });
    fireEvent.change(screen.getByLabelText('取得単価（1株）'), { target: { value: '150.5' } });
    fireEvent.click(save);

    await waitFor(() => {
      const post = mockFetch.mock.calls.find(([, init]) => init?.method === 'POST');
      expect(JSON.parse(String(post?.[1]?.body))).toEqual({ symbol: 'AAPL', quantity: 10, avg_cost: 150.5, acquired_on: null, note: null });
    });
  });

  it('shows split-adjusted shares and keeps them when only the note is edited', async () => {
    const split = { ...portfolio.holdings[0], quantity: 500, avg_cost: 400, split_factor: 5 };
    mockFetch.mockImplementation(async () => jsonResponse({ ...portfolio, holdings: [split] }));
    render(<Portfolio onBack={vi.fn()} onAnalyzeSymbol={vi.fn()} />);
    expect(await screen.findByText('株式分割を反映済み')).toBeInTheDocument();

    const patchBody = () => {
      const calls = mockFetch.mock.calls.filter(([, init]) => init?.method === 'PATCH');
      return JSON.parse(String(calls[calls.length - 1]?.[1]?.body ?? '{}'));
    };
    fireEvent.click(screen.getByLabelText('7203.T を編集'));
    fireEvent.change(screen.getByLabelText('メモ（任意）'), { target: { value: '長期' } });
    fireEvent.click(screen.getByText('保存する'));
    await waitFor(() => expect(patchBody()).toEqual({ acquired_on: null, note: '長期' }));

    await waitFor(() => expect(screen.queryByText('保存する')).not.toBeInTheDocument());
    fireEvent.click(screen.getByLabelText('7203.T を編集'));
    fireEvent.change(screen.getByLabelText('株数'), { target: { value: '600' } });
    fireEvent.click(screen.getByText('保存する'));
    await waitFor(() => expect(patchBody()).toEqual({ quantity: 600, avg_cost: 400, acquired_on: null, note: null }));
  });
});
