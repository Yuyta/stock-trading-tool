import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import App from '../App';
import * as AuthContext from '../AuthContext';

const mockFetch = vi.fn<typeof fetch>();
const mockUseAuth = vi.mocked(AuthContext.useAuth);

function jsonResponse(body: unknown, ok = true): Response {
  return { ok, json: async () => body } as Response;
}

// AuthContextのモック
vi.mock('../AuthContext', () => ({
  useAuth: vi.fn(),
  AuthProvider: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
}));

// Fetchのモック
global.fetch = mockFetch;

describe('App Component', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    sessionStorage.clear();
    mockUseAuth.mockReturnValue({
      user: null,
      isLoading: false,
      login: vi.fn(),
      logout: vi.fn().mockResolvedValue(undefined),
      setUser: vi.fn(),
    });

    mockFetch.mockResolvedValue(jsonResponse({ status: 'ok' }));
  });

  it('renders correctly and shows basic mode when the health check succeeds', async () => {
    render(<App />);
    
    expect(screen.getByText('TradeAlgo Pro')).toBeInTheDocument();
    
    // ヘルスチェックの確認
    await waitFor(() => {
      expect(screen.getByText('基本モード')).toBeInTheDocument();
    });
  });

  it('updates symbol input on change', () => {
    render(<App />);
    const input = screen.getByPlaceholderText('例: 7203, Sony, AAPL, NVDA');
    fireEvent.change(input, { target: { value: 'AAPL' } });
    expect((input as HTMLInputElement).value).toBe('AAPL');
  });

  it('starts analysis when button is clicked', async () => {
    const mockResult = {
      symbol: 'AAPL',
      signal: 'Buy',
      trade_style: 'swing',
      total_score: 70,
      max_score: 100,
      analysis_mode: '標準モード',
      macro: { passed: true, vix_mode: 'normal' },
      chart_data: [],
    };

    mockFetch.mockImplementation((input) => {
      if (String(input).includes('/api/analyze')) {
        return Promise.resolve(jsonResponse(mockResult));
      }
      return Promise.resolve(jsonResponse({ results: [] }));
    });

    render(<App />);
    const input = screen.getByPlaceholderText('例: 7203, Sony, AAPL, NVDA');
    fireEvent.change(input, { target: { value: 'AAPL' } });
    
    const analyzeButton = screen.getByText('自動判定を開始');
    fireEvent.click(analyzeButton);

    await waitFor(() => {
      expect(screen.getByText('Buy')).toBeInTheDocument();
    });
  });

  it('drops the retired J-Quants token but keeps the other saved keys', async () => {
    localStorage.setItem('stock_analyzer_settings', JSON.stringify({
      jquantsRefreshToken: 'old-token', geminiApiKey: 'gemini-key', persistInLocalStorage: true,
    }));
    render(<App />);
    await waitFor(() => {
      expect(screen.getByText('Gemini')).toBeInTheDocument();
    });
    expect(JSON.parse(localStorage.getItem('stock_analyzer_settings') ?? '{}')).toEqual({
      jquantsApiKey: '', geminiApiKey: 'gemini-key', persistInLocalStorage: true,
    });
  });
});
