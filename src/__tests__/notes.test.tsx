import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { parseTags } from '../utils/tags';
import { History } from '../History';
import * as AuthContext from '../AuthContext';

vi.mock('../AuthContext', () => ({ useAuth: vi.fn() }));

const mockFetch = vi.fn<typeof fetch>();
global.fetch = mockFetch;

function jsonResponse(body: unknown): Response {
  return { ok: true, status: 200, json: async () => body } as Response;
}

describe('parseTags', () => {
  it('splits by commas and spaces, strips # and removes duplicates', () => {
    expect(parseTags('決算, 打診買い #長期、決算  ')).toEqual(['決算', '打診買い', '長期']);
    expect(parseTags('   ')).toEqual([]);
  });
});

describe('History notes and tags', () => {
  const item = {
    id: 'h1', user_id: 'u1', symbol: 'AAPL', symbol_name: 'Apple', trade_style: 'swing', signal: 'Buy',
    total_score: 60, max_score: 100, analysis_mode: '基本モード', created_at: '2026-12-01T00:00:00Z',
    note: '決算前に打診', tags: ['決算'],
  };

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

  it('shows note and tags, filters by tag and saves edits', async () => {
    mockFetch.mockImplementation(async (_input, init) => {
      if (init?.method === 'PATCH') {
        const body = JSON.parse(String(init.body));
        return jsonResponse({ ...item, ...body });
      }
      return jsonResponse([item]);
    });
    render(<History onBack={vi.fn()} onSelectDetail={vi.fn()} />);

    expect(await screen.findByText('決算前に打診')).toBeInTheDocument();
    fireEvent.click(screen.getByText('#決算'));
    await waitFor(() => {
      expect(mockFetch.mock.calls.some(([u]) => String(u).includes('tag=%E6%B1%BA%E7%AE%97'))).toBe(true);
    });
    // 絞り込みの再取得が終わってから編集する（更新ボタンが再度押せる＝読み込み完了）
    expect(await screen.findByText(/タグ: #決算/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText('更新').closest('button')).not.toBeDisabled());

    fireEvent.click(screen.getByLabelText('AAPL のメモ・タグを編集'));
    fireEvent.change(screen.getByLabelText('メモ（なぜ買った・見送ったか など）'), { target: { value: '買い増し' } });
    fireEvent.change(screen.getByLabelText('タグ（カンマ・スペース区切り）'), { target: { value: '決算, #押し目' } });
    fireEvent.click(screen.getByText('保存する'));

    expect(await screen.findByText('買い増し', { selector: 'p' })).toBeInTheDocument();
    expect(screen.getByText('#押し目')).toBeInTheDocument();
    const patch = mockFetch.mock.calls.find(([, init]) => init?.method === 'PATCH');
    expect(JSON.parse(String(patch?.[1]?.body))).toEqual({ note: '買い増し', tags: ['決算', '押し目'] });
  });
});
