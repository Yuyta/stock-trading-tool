import { fireEvent, render, screen } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { computeMyScore, DEFAULT_PREFERENCES } from '../utils/myScore';
import { PreferencesModal } from '../components/PreferencesModal';
import { MyScoreBadge } from '../components/MyScoreBadge';
import { AnalysisResult } from '../types';

const result = {
  symbol: 'AAPL', signal: 'Hold', trade_style: 'swing', max_score: 100, analysis_mode: '基本モード', macro: {},
  fundamental: { sub_total: 40, max_score: 50 },
  technical: { score: 10, max_score: 40 },
  income: { score: 0, max_score: 0 },
} as unknown as AnalysisResult;

const weights = { fundamental: 1, technical: 1, qualitative: 1, income: 1, accumulation: 1 };

describe('computeMyScore', () => {
  it('matches the server-side formula', () => {
    expect(computeMyScore(result, weights)).toBe(55.6);
    expect(computeMyScore(result, { ...weights, fundamental: 2 })).toBe(64.3);
    expect(computeMyScore(result, { ...weights, fundamental: 0, technical: 0 })).toBeNull();
  });
});

describe('MyScoreBadge', () => {
  it('shows whether the score passes the threshold', () => {
    const { rerender } = render(
      <MyScoreBadge result={result} preferences={{ ...DEFAULT_PREFERENCES, my_score_enabled: true, buy_threshold: 50 }} onEdit={vi.fn()} />,
    );
    expect(screen.getByText('55.6 / 100')).toBeInTheDocument();
    expect(screen.getByText('基準 50 点以上（買い候補）')).toBeInTheDocument();
    rerender(<MyScoreBadge result={result} preferences={{ ...DEFAULT_PREFERENCES, my_score_enabled: true, buy_threshold: 60 }} onEdit={vi.fn()} />);
    expect(screen.getByText('基準 60 点未満')).toBeInTheDocument();
  });
});

describe('PreferencesModal', () => {
  it('edits weights, threshold and default style', () => {
    const onSave = vi.fn();
    render(<PreferencesModal preferences={DEFAULT_PREFERENCES} onSave={onSave} onCancel={vi.fn()} />);

    fireEvent.click(screen.getByLabelText('マイスコアを表示する'));
    fireEvent.change(screen.getByLabelText('ファンダメンタルの重み'), { target: { value: '2.5' } });
    fireEvent.change(screen.getByLabelText('買いとみなす基準'), { target: { value: '70' } });
    fireEvent.change(screen.getByLabelText('ログイン時の既定の投資スタイル'), { target: { value: 'day' } });
    fireEvent.click(screen.getByText('保存する'));

    expect(onSave).toHaveBeenCalledWith({
      default_trade_style: 'day',
      my_score_enabled: true,
      buy_threshold: 70,
      layer_weights: { ...weights, fundamental: 2.5 },
    });
  });

  it('blocks saving when every weight is zero', () => {
    render(<PreferencesModal preferences={{ ...DEFAULT_PREFERENCES, my_score_enabled: true }} onSave={vi.fn()} onCancel={vi.fn()} />);
    for (const label of ['ファンダメンタル', 'テクニカル', 'ニュース', '配当・インカム', '先回り検知']) {
      fireEvent.change(screen.getByLabelText(`${label}の重み`), { target: { value: '0' } });
    }
    expect(screen.getByText('少なくとも1つのレイヤーに重みを付けてください')).toBeInTheDocument();
    expect(screen.getByText('保存する')).toBeDisabled();
  });
});
