import { useEffect, useMemo, useRef, useState } from 'react';
import { ChartLine, X } from 'lucide-react';
import {
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { HistoryTimelinePoint, TradeStyle } from '../types';
import { apiFetch } from '../api/client';
import { getSignalMeta, STYLE_INFO } from '../constants/glossary';

export interface TimelineTarget {
  symbol: string;
  symbolName?: string;
  tradeStyle: string;
}

interface ScoreTimelineProps {
  target: TimelineTarget;
  onClose: () => void;
}

interface ChartPoint extends HistoryTimelinePoint {
  label: string;
}

function formatShortDate(value: string): string {
  return new Date(value).toLocaleString('ja-JP', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

interface DotProps {
  cx?: number;
  cy?: number;
  payload?: ChartPoint;
}

/** 判定ごとに色を変えた点 */
function SignalDot({ cx, cy, payload }: DotProps) {
  if (cx == null || cy == null || !payload) return null;
  return <circle cx={cx} cy={cy} r={4} fill={getSignalMeta(payload.signal).color} stroke="var(--bg-primary)" strokeWidth={1} />;
}

interface TooltipProps {
  active?: boolean;
  payload?: Array<{ payload: ChartPoint }>;
  formatPrice: (value: number) => string;
}

function TimelineTooltip({ active, payload, formatPrice }: TooltipProps) {
  if (!active || !payload?.length) return null;
  const point = payload[0].payload;
  return (
    <div className="timeline-tooltip">
      <div className="timeline-tooltip-date">{formatShortDate(point.created_at)}</div>
      <div style={{ color: getSignalMeta(point.signal).color, fontWeight: 700 }}>{point.signal}</div>
      <div>スコア: {point.score_pct ?? '—'} / 100</div>
      <div>株価: {point.price != null ? formatPrice(point.price) : '—'}</div>
      {point.rsi != null && <div>RSI: {point.rsi.toFixed(1)}</div>}
    </div>
  );
}

/** 銘柄ごとの総合スコアと株価の推移（同じ投資スタイルの履歴のみ） */
export function ScoreTimeline({ target, onClose }: ScoreTimelineProps) {
  const [points, setPoints] = useState<HistoryTimelinePoint[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const panelRef = useRef<HTMLElement>(null);

  useEffect(() => {
    // 一覧の下の方から開いた場合でもパネルが見えるようにする（jsdom 等の未対応環境では何もしない）
    panelRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' });
  }, [target.symbol, target.tradeStyle]);

  useEffect(() => {
    let cancelled = false;
    setIsLoading(true);
    setError(null);
    const query = new URLSearchParams({ symbol: target.symbol, trade_style: target.tradeStyle });
    apiFetch<HistoryTimelinePoint[]>(`/api/history/timeline?${query.toString()}`)
      .then((data) => {
        if (!cancelled) setPoints(data);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : '推移の取得に失敗しました');
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [target.symbol, target.tradeStyle]);

  const currency = target.symbol.toUpperCase().endsWith('.T') ? 'JPY' : 'USD';
  const formatPrice = useMemo(() => {
    const formatter = new Intl.NumberFormat('ja-JP', {
      style: 'currency',
      currency,
      maximumFractionDigits: currency === 'JPY' ? 0 : 2,
    });
    return (value: number) => formatter.format(value);
  }, [currency]);

  const chartData: ChartPoint[] = points.map((p) => ({ ...p, label: formatShortDate(p.created_at) }));
  const hasPrice = chartData.some((p) => p.price != null);
  const styleLabel = STYLE_INFO[target.tradeStyle as TradeStyle]?.shortLabel ?? target.tradeStyle;

  return (
    <section ref={panelRef} className="timeline-panel glass-panel" aria-label={`${target.symbol} のスコア推移`}>
      <div className="timeline-header">
        <div className="timeline-title">
          <ChartLine size={18} className="card-icon" />
          <span>スコア推移</span>
          <span className="history-symbol">{target.symbol}</span>
          {target.symbolName && <span className="history-company-name">{target.symbolName}</span>}
          <span className="tag">{styleLabel}</span>
        </div>
        <button type="button" className="button secondary icon-only" onClick={onClose} title="閉じる" aria-label="推移を閉じる">
          <X size={16} />
        </button>
      </div>

      {isLoading ? (
        <div className="empty-state">
          <div className="spinner" />
        </div>
      ) : error ? (
        <div className="alert-box danger">
          <span>{error}</span>
        </div>
      ) : chartData.length < 2 ? (
        <div className="empty-state">
          <p>推移を表示するには、同じ銘柄・同じ投資スタイルで2回以上分析してください。</p>
        </div>
      ) : (
        <div className="timeline-chart">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={chartData} margin={{ top: 10, right: 10, bottom: 0, left: 0 }}>
              <CartesianGrid stroke="var(--border-glass)" strokeDasharray="3 3" />
              <XAxis dataKey="label" tick={{ fill: 'var(--text-secondary)', fontSize: 11 }} minTickGap={20} />
              <YAxis
                yAxisId="score"
                domain={[0, 100]}
                tick={{ fill: 'var(--text-secondary)', fontSize: 11 }}
                width={36}
              />
              {hasPrice && (
                <YAxis
                  yAxisId="price"
                  orientation="right"
                  domain={['auto', 'auto']}
                  tick={{ fill: 'var(--text-secondary)', fontSize: 11 }}
                  tickFormatter={(v: number) => formatPrice(v)}
                  width={80}
                />
              )}
              <Tooltip content={<TimelineTooltip formatPrice={formatPrice} />} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Line
                yAxisId="score"
                type="monotone"
                dataKey="score_pct"
                name="総合スコア"
                stroke="var(--accent-primary)"
                strokeWidth={2}
                dot={<SignalDot />}
                connectNulls
                isAnimationActive={false}
              />
              {hasPrice && (
                <Line
                  yAxisId="price"
                  type="monotone"
                  dataKey="price"
                  name="株価（分析時）"
                  stroke="var(--text-secondary)"
                  strokeDasharray="4 3"
                  dot={false}
                  connectNulls
                  isAnimationActive={false}
                />
              )}
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      )}
      <p className="timeline-note">点の色は判定（緑: 買い / 黄: 様子見 / 赤: 見送り）を表します。</p>
    </section>
  );
}
