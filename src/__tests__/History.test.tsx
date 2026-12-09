import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { History } from '../History';
import * as AuthContext from '../AuthContext';

const mockFetch = vi.fn<typeof fetch>();
const mockUseAuth = vi.mocked(AuthContext.useAuth);

function jsonResponse(body: unknown, ok = true, status = ok ? 200 : 500): Response {
  return { ok, status, json: async () => body } as Response;
}

// AuthContextのモック
vi.mock('../AuthContext', () => ({
  useAuth: vi.fn(),
}));

// Fetchのモック
global.fetch = mockFetch;

describe('History Component', () => {
  const mockOnBack = vi.fn();
  const mockOnSelectDetail = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    mockUseAuth.mockReturnValue({
      user: { id: 'user-1', username: 'test-user', created_at: '2026-01-01T00:00:00Z' },
      isLoading: false,
      login: vi.fn(),
      logout: vi.fn().mockResolvedValue(undefined),
      setUser: vi.fn(),
    });
  });

  it('renders history items when fetched successfully', async () => {
    const mockHistories = [
      {
        id: '1',
        symbol: '7203.T',
        symbol_name: 'Toyota Motor',
        trade_style: 'swing',
        signal: 'Buy',
        total_score: 65,
        max_score: 100,
        analysis_mode: '標準モード',
        created_at: '2024-04-18T10:00:00Z',
      }
    ];

    mockFetch.mockResolvedValue(jsonResponse(mockHistories));

    render(<History onBack={mockOnBack} onSelectDetail={mockOnSelectDetail} />);

    expect(screen.getByText('判定履歴')).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByText('7203.T')).toBeInTheDocument();
      expect(screen.getByText('Toyota Motor')).toBeInTheDocument();
      expect(screen.getByText('Buy')).toBeInTheDocument();
    });
  });

  it('shows empty state when no histories found', async () => {
    mockFetch.mockResolvedValue(jsonResponse([]));

    render(<History onBack={mockOnBack} onSelectDetail={mockOnSelectDetail} />);

    await waitFor(() => {
      expect(screen.getByText(/履歴がありません/)).toBeInTheDocument();
    });
  });

  it('shows error message when fetch fails', async () => {
    mockFetch.mockResolvedValue(jsonResponse({}, false, 500));

    render(<History onBack={mockOnBack} onSelectDetail={mockOnSelectDetail} />);

    await waitFor(() => {
      expect(screen.getByText('通信エラー (HTTP 500)')).toBeInTheDocument();
    });
  });
});

describe('History Component (detail and timeline)', () => {
  const summary = {
    id: 'h-2',
    user_id: 'user-1',
    symbol: '7203.T',
    symbol_name: 'Toyota Motor',
    trade_style: 'swing',
    signal: 'Buy',
    total_score: 62,
    max_score: 100,
    analysis_mode: '標準モード',
    created_at: '2026-12-01T10:00:00Z',
  };

  beforeEach(() => {
    vi.clearAllMocks();
    mockUseAuth.mockReturnValue({
      user: { id: 'user-1', username: 'test-user', created_at: '2026-01-01T00:00:00Z' },
      isLoading: false,
      login: vi.fn(),
      logout: vi.fn().mockResolvedValue(undefined),
      setUser: vi.fn(),
    });
  });

  it('fetches the detail with comparison when an item is selected', async () => {
    const comparison = {
      previous_id: 'h-1',
      previous_created_at: '2026-11-20T10:00:00Z',
      previous_signal: 'Hold',
      current_signal: 'Buy',
      signal_changed: true,
      layers: [],
      new_conditions: [],
      lost_conditions: [],
    };
    mockFetch.mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/api/history/h-2')) {
        return jsonResponse({ ...summary, result_json: JSON.stringify({ symbol: '7203.T', signal: 'Buy' }), comparison });
      }
      return jsonResponse([summary]);
    });
    const onSelectDetail = vi.fn();

    render(<History onBack={vi.fn()} onSelectDetail={onSelectDetail} />);
    fireEvent.click(await screen.findByText('Toyota Motor'));

    await waitFor(() => {
      expect(onSelectDetail).toHaveBeenCalledWith({ symbol: '7203.T', signal: 'Buy' }, comparison);
    });
  });

  it('opens the score timeline for the selected symbol and style', async () => {
    mockFetch.mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes('/api/history/timeline')) {
        return jsonResponse([{ id: 'h-2', created_at: summary.created_at, signal: 'Buy', trade_style: 'swing', score_pct: 62, price: 2100 }]);
      }
      return jsonResponse([summary]);
    });

    render(<History onBack={vi.fn()} onSelectDetail={vi.fn()} />);
    fireEvent.click(await screen.findByLabelText('7203.T のスコア推移を見る'));

    expect(await screen.findByText(/2回以上分析してください/)).toBeInTheDocument();
    const timelineCall = mockFetch.mock.calls.find(([input]) => String(input).includes('/api/history/timeline'));
    expect(String(timelineCall?.[0])).toContain('symbol=7203.T');
    expect(String(timelineCall?.[0])).toContain('trade_style=swing');
  });
});

describe('History Component (unauthorized)', () => {
  it('logs the user out and asks to sign in again when the API returns 401', async () => {
    const setUser = vi.fn();
    mockUseAuth.mockReturnValue({
      user: { id: 'user-1', username: 'test-user', created_at: '2026-01-01T00:00:00Z' },
      isLoading: false,
      login: vi.fn(),
      logout: vi.fn().mockResolvedValue(undefined),
      setUser,
    });
    mockFetch.mockResolvedValue(jsonResponse({ detail: '認証が必要です' }, false, 401));

    render(<History onBack={vi.fn()} onSelectDetail={vi.fn()} />);

    await waitFor(() => {
      expect(screen.getByText(/もう一度ログインしてください/)).toBeInTheDocument();
    });
    expect(setUser).toHaveBeenCalledWith(null);
  });
});
