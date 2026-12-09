import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { History } from '../History';
import * as AuthContext from '../AuthContext';

vi.mock('../AuthContext', () => ({ useAuth: vi.fn() }));

const mockFetch = vi.fn<typeof fetch>();
global.fetch = mockFetch;

function jsonResponse(body: unknown): Response {
  return { ok: true, status: 200, json: async () => body } as Response;
}

const summary = (id: string, symbol: string) => ({
  id, user_id: 'u1', symbol, symbol_name: `${symbol} Inc`, trade_style: 'swing', signal: 'Buy',
  total_score: 60, max_score: 100, analysis_mode: '基本モード', created_at: '2026-12-01T00:00:00Z', tags: [],
});

const result = (symbol: string, per: number) => ({
  symbol, symbol_name: `${symbol} Inc`, signal: symbol === 'AAPL' ? 'Buy' : 'Hold', trade_style: 'swing',
  total_score: 60, max_score: 100, normalized_score: 60, analysis_mode: '基本モード', macro: {},
  fundamental: { per, pbr: 2, roe: 15, sub_total: 30, max_score: 50 },
  technical: { score: 20, max_score: 40, current_price: 200, rsi: 55 },
});

describe('History compare mode', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(AuthContext.useAuth).mockReturnValue({
      user: { id: 'u1', username: 'alice', created_at: '2026-01-01T00:00:00Z' },
      isLoading: false,
      login: vi.fn(),
      logout: vi.fn().mockResolvedValue(undefined),
      setUser: vi.fn(),
    });
    mockFetch.mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/api/history/h1')) return jsonResponse({ ...summary('h1', 'AAPL'), result_json: JSON.stringify(result('AAPL', 30)) });
      if (url.includes('/api/history/h2')) return jsonResponse({ ...summary('h2', 'MSFT'), result_json: JSON.stringify(result('MSFT', 35)) });
      return jsonResponse([summary('h1', 'AAPL'), summary('h2', 'MSFT'), summary('h3', 'NVDA')]);
    });
  });

  it('selects items and shows a side-by-side comparison', async () => {
    const onSelectDetail = vi.fn();
    render(<History onBack={vi.fn()} onSelectDetail={onSelectDetail} />);
    await screen.findByText('AAPL Inc');

    fireEvent.click(screen.getByRole('button', { name: /比較/ }));
    const compareButton = screen.getByRole('button', { name: '比較する' });
    expect(compareButton).toBeDisabled();

    fireEvent.click(screen.getByText('AAPL Inc'));
    fireEvent.click(screen.getByLabelText('MSFT を比較対象にする'));
    expect(screen.getByText(/2件選択中/)).toBeInTheDocument();
    fireEvent.click(compareButton);

    expect(await screen.findByLabelText('銘柄比較')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText('30倍')).toBeInTheDocument());
    expect(screen.getByText('35倍')).toBeInTheDocument();
    expect(onSelectDetail).not.toHaveBeenCalled();
  });
});
