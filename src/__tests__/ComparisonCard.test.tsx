import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { ComparisonCard } from '../components/ComparisonCard';
import { HistoryComparison } from '../types';

const base: HistoryComparison = {
  previous_id: 'h-1',
  previous_created_at: '2026-11-20T10:00:00Z',
  previous_signal: 'Hold',
  current_signal: 'Buy',
  signal_changed: true,
  previous_score_pct: 50,
  current_score_pct: 62.5,
  score_delta: 12.5,
  previous_price: 2000,
  current_price: 2100,
  price_change_pct: 5,
  previous_rsi: 45,
  current_rsi: 58,
  layers: [
    { key: 'technical', label: 'テクニカル', previous: 15, current: 25, max_score: 40, delta: 10 },
    { key: 'income', label: '配当・インカム', previous: null, current: null, max_score: 30, delta: null },
  ],
  new_conditions: ['出来高増加'],
  lost_conditions: ['BBスクイーズ'],
};

const formatPrice = (v: number) => `¥${v}`;

describe('ComparisonCard', () => {
  it('shows signal change, deltas and condition changes', () => {
    render(<ComparisonCard comparison={base} formatPrice={formatPrice} />);

    expect(screen.getByText('判定が変化')).toBeInTheDocument();
    expect(screen.getByText('Hold')).toBeInTheDocument();
    expect(screen.getByText('+12.5点')).toBeInTheDocument();
    expect(screen.getByText('¥2000 → ¥2100')).toBeInTheDocument();
    expect(screen.getByText('+5%')).toBeInTheDocument();
    expect(screen.getByText('テクニカル')).toBeInTheDocument();
    expect(screen.queryByText('配当・インカム')).not.toBeInTheDocument();
    expect(screen.getByText('出来高増加')).toBeInTheDocument();
    expect(screen.getByText('BBスクイーズ')).toBeInTheDocument();
  });

  it('marks an unchanged signal and shows negative deltas', () => {
    render(
      <ComparisonCard
        comparison={{ ...base, current_signal: 'Hold', signal_changed: false, score_delta: -3, price_change_pct: -1.25, new_conditions: [], lost_conditions: [] }}
        formatPrice={formatPrice}
      />,
    );

    expect(screen.getByText('判定は据え置き')).toBeInTheDocument();
    expect(screen.getByText('-3点')).toBeInTheDocument();
    expect(screen.getByText('-1.25%')).toBeInTheDocument();
    expect(screen.queryByText('新たに発火した先回り条件')).not.toBeInTheDocument();
  });

  it('notes when the previous price was converted for a stock split', () => {
    const { rerender } = render(<ComparisonCard comparison={base} formatPrice={formatPrice} />);
    expect(screen.queryByText(/株式分割後の値に換算/)).not.toBeInTheDocument();
    rerender(<ComparisonCard comparison={{ ...base, split_adjusted: true }} formatPrice={formatPrice} />);
    expect(screen.getByText(/株式分割後の値に換算/)).toBeInTheDocument();
  });
});
