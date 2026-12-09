import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { Watchlist } from '../Watchlist';
import * as AuthContext from '../AuthContext';

vi.mock('../AuthContext', () => ({ useAuth: vi.fn() }));

const mockFetch = vi.fn<typeof fetch>();
global.fetch = mockFetch;

function jsonResponse(body: unknown, status = 200): Response {
  return { ok: status < 400, status, json: async () => body } as Response;
}

const items = [
  { id: 'w1', symbol: '7203.T', symbol_name: 'Toyota', created_at: '2026-12-01T00:00:00Z', latest: [
    { history_id: 'h1', trade_style: 'swing', signal: 'Hold', score_pct: 50, price: 3000, created_at: '2026-12-01T00:00:00Z' },
  ] },
  { id: 'w2', symbol: 'AAPL', symbol_name: 'Apple', created_at: '2026-12-01T00:00:00Z', latest: [] },
];

const settings = { jquantsRefreshToken: '', geminiApiKey: '' };

describe('Watchlist', () => {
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

  it('lists items with the latest analysis for the selected style', async () => {
    mockFetch.mockResolvedValue(jsonResponse(items));
    render(<Watchlist settings={settings} onBack={vi.fn()} onOpenResult={vi.fn()} />);

    expect(await screen.findByText('Toyota')).toBeInTheDocument();
    expect(screen.getByText('Hold')).toBeInTheDocument();
    expect(screen.getByText('50 / 100点')).toBeInTheDocument();
    expect(screen.getByText('このスタイルでは未分析')).toBeInTheDocument();
  });

  it('re-analyzes every item sequentially and highlights signal changes', async () => {
    const analyzed: string[] = [];
    mockFetch.mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith('/api/watchlist')) return jsonResponse(items);
      if (url.endsWith('/api/analyze')) {
        const body = JSON.parse(String(init?.body));
        analyzed.push(`${body.symbol}:${body.trade_style}:${body.timeframe}`);
        return jsonResponse({ symbol: body.symbol, signal: 'Buy', trade_style: 'swing', normalized_score: 62, max_score: 100, analysis_mode: '基本モード', macro: {} });
      }
      if (url.endsWith('/api/history')) {
        const body = JSON.parse(String(init?.body));
        const comparison = body.symbol === '7203.T'
          ? { previous_id: 'h1', previous_created_at: '2026-12-01T00:00:00Z', previous_signal: 'Hold', current_signal: 'Buy', signal_changed: true, score_delta: 12, layers: [], new_conditions: [], lost_conditions: [] }
          : null;
        return jsonResponse({ id: `new-${body.symbol}`, created_at: '2026-12-10T00:00:00Z', comparison });
      }
      return jsonResponse({});
    });
    const onNotify = vi.fn();
    render(<Watchlist settings={settings} onBack={vi.fn()} onOpenResult={vi.fn()} onNotify={onNotify} />);
    fireEvent.click(await screen.findByText('一括再分析'));

    await waitFor(() => expect(onNotify).toHaveBeenCalledWith('success', '2銘柄を再分析しました。判定が変わった銘柄: 1件'), { timeout: 4000 });
    expect(analyzed).toEqual(['7203.T:swing:1d', 'AAPL:swing:1d']);
    expect(screen.getByText('判定変化: Hold → Buy')).toBeInTheDocument();
    expect(screen.getByText('+12')).toBeInTheDocument();
  });

  it('adds a symbol', async () => {
    mockFetch.mockImplementation(async (_input, init) => {
      if (init?.method === 'POST') {
        return jsonResponse({ id: 'w3', symbol: 'MSFT', symbol_name: null, created_at: '2026-12-10T00:00:00Z', latest: [] }, 201);
      }
      return jsonResponse([]);
    });
    render(<Watchlist settings={settings} onBack={vi.fn()} onOpenResult={vi.fn()} />);
    await screen.findByText(/ウォッチリストは空です/);
    fireEvent.change(screen.getByLabelText('追加する銘柄コード'), { target: { value: 'msft' } });
    fireEvent.click(screen.getByText('追加'));
    expect(await screen.findByText('MSFT')).toBeInTheDocument();
  });
});
