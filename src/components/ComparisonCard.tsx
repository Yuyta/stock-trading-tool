import { ArrowRight, GitCompareArrows } from 'lucide-react';
import { HistoryComparison } from '../types';
import { getSignalMeta } from '../constants/glossary';

interface ComparisonCardProps {
  comparison: HistoryComparison;
  formatPrice: (value: number) => string;
}

function formatDateTime(value: string): string {
  return new Date(value).toLocaleString('ja-JP', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function formatNumber(value: number | null | undefined, digits = 1): string {
  if (value == null) return '—';
  return Number.isInteger(value) ? String(value) : value.toFixed(digits);
}

function DeltaBadge({ value, suffix = '', digits = 1 }: { value: number | null | undefined; suffix?: string; digits?: number }) {
  if (value == null) return null;
  const tone = value > 0 ? 'up' : value < 0 ? 'down' : 'flat';
  const sign = value > 0 ? '+' : '';
  return (
    <span className={`delta-badge ${tone}`}>
      {sign}{formatNumber(value, digits)}{suffix}
    </span>
  );
}

/** 同じ銘柄・同じ投資スタイルの前回分析との差分を表示する */
export function ComparisonCard({ comparison: c, formatPrice }: ComparisonCardProps) {
  const prevMeta = getSignalMeta(c.previous_signal);
  const currMeta = getSignalMeta(c.current_signal);
  const priceLabel = (value?: number | null) => (value == null ? '—' : formatPrice(value));
  const layers = c.layers.filter((layer) => layer.previous != null || layer.current != null);

  return (
    <section className="comparison-card" aria-label="前回の分析との比較">
      <div className="comparison-header">
        <span className="comparison-title">
          <GitCompareArrows size={16} />
          前回の分析との比較
        </span>
        <span className="comparison-date">前回: {formatDateTime(c.previous_created_at)}</span>
      </div>

      <div className="comparison-signal-row">
        <span className="comparison-signal" style={{ color: prevMeta.color }}>{c.previous_signal}</span>
        <ArrowRight size={16} className="comparison-arrow" />
        <span className="comparison-signal" style={{ color: currMeta.color }}>{c.current_signal}</span>
        {c.signal_changed ? (
          <span className="tag comparison-changed">判定が変化</span>
        ) : (
          <span className="tag">判定は据え置き</span>
        )}
      </div>

      <div className="comparison-stats">
        <div className="comparison-stat">
          <span className="comparison-stat-label">総合スコア</span>
          <span className="comparison-stat-value">
            {formatNumber(c.previous_score_pct)} → {formatNumber(c.current_score_pct)}
          </span>
          <DeltaBadge value={c.score_delta} suffix="点" />
        </div>
        <div className="comparison-stat">
          <span className="comparison-stat-label">株価</span>
          <span className="comparison-stat-value">
            {priceLabel(c.previous_price)} → {priceLabel(c.current_price)}
          </span>
          <DeltaBadge value={c.price_change_pct} suffix="%" digits={2} />
          {c.split_adjusted && <span className="perf-sub">前回の株価は株式分割後の値に換算</span>}
        </div>
        {(c.previous_rsi != null || c.current_rsi != null) && (
          <div className="comparison-stat">
            <span className="comparison-stat-label">RSI</span>
            <span className="comparison-stat-value">
              {formatNumber(c.previous_rsi)} → {formatNumber(c.current_rsi)}
            </span>
          </div>
        )}
      </div>

      {layers.length > 0 && (
        <ul className="comparison-layers">
          {layers.map((layer) => (
            <li key={layer.key}>
              <span className="comparison-layer-label">{layer.label}</span>
              <span className="comparison-layer-value">
                {formatNumber(layer.previous)} → {formatNumber(layer.current)}
                {layer.max_score != null && <span className="comparison-layer-max"> / {formatNumber(layer.max_score)}</span>}
              </span>
              <DeltaBadge value={layer.delta} />
            </li>
          ))}
        </ul>
      )}

      {(c.new_conditions.length > 0 || c.lost_conditions.length > 0) && (
        <div className="comparison-conditions">
          {c.new_conditions.length > 0 && (
            <div>
              <span className="comparison-stat-label">新たに発火した先回り条件</span>
              <div className="comparison-tags">
                {c.new_conditions.map((cond) => (
                  <span key={cond} className="tag condition-new">{cond}</span>
                ))}
              </div>
            </div>
          )}
          {c.lost_conditions.length > 0 && (
            <div>
              <span className="comparison-stat-label">消えた先回り条件</span>
              <div className="comparison-tags">
                {c.lost_conditions.map((cond) => (
                  <span key={cond} className="tag condition-lost">{cond}</span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
