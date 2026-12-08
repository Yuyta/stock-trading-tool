import { render, screen, waitFor } from '@testing-library/react';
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
        result_json: JSON.stringify({ symbol: '7203.T', signal: 'Buy' })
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
