import { Columns3, X } from 'lucide-react';
import {
  Legend,
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
} from 'recharts';
import { AnalysisResult, TradeStyle } from '../types';
import { getSignalMeta, STYLE_INFO } from '../constants/glossary';

export interface CompareEntry {
  id: string;
  createdAt: string;
  result: AnalysisResult;
}

interface StockCompareProps {
  entries: CompareEntry[];
  onClose: () => void;
}

// 系列ごとの色（最大4銘柄）
const COMPARE_COLORS = ['#3b82f6', '#10b981', '#f59e0b', '#ec4899'];

function pct(score?: number | null, max?: number | null): number | null {
  if (score == null || !max) return null;
  return Math.round(Math.max(0, Math.min(100, (score / max) * 100)));
}

const LAYERS: { label: string; value: (r: AnalysisResult) => number | null }[] = [
  { label: '総合', value: (r) => r.normalized_score ?? pct(r.total_score, r.max_score) },
  { label: 'ファンダ', value: (r) => pct(r.fundamental?.sub_total, r.fundamental?.max_score) },
  { label: 'テクニカル', value: (r) => pct(r.technical?.score, r.technical?.max_score) },
  { label: 'ニュース', value: (r) => pct(r.qualitative?.score, r.qualitative?.max_score) },
  { label: '配当', value: (r) => pct(r.income?.score, r.income?.max_score) },
  { label: '先回り', value: (r) => pct(r.accumulation?.score, r.accumulation?.max_score) },
];

function num(value: number | null | undefined, suffix = '', digits = 1): string {
  if (value == null) return '—';
  return `${value.toLocaleString('ja-JP', { maximumFractionDigits: digits })}${suffix}`;
}

function price(r: AnalysisResult): string {
  const value = r.technical?.current_price;
  if (value == null) return '—';
  const currency = r.symbol.toUpperCase().endsWith('.T') ? 'JPY' : 'USD';
  return new Intl.NumberFormat('ja-JP', { style: 'currency', currency, maximumFractionDigits: currency === 'JPY' ? 0 : 2 }).format(value);
}

const ROWS: { label: string; render: (r: AnalysisResult) => string }[] = [
  { label: 'スタイル', render: (r) => STYLE_INFO[r.trade_style as TradeStyle]?.shortLabel ?? r.trade_style },
  { label: '総合スコア', render: (r) => num(r.normalized_score ?? pct(r.total_score, r.max_score), ' / 100', 0) },
  { label: '株価（分析時）', render: price },
  { label: 'PER', render: (r) => num(r.fundamental?.per, '倍') },
  { label: 'PBR', render: (r) => num(r.fundamental?.pbr, '倍', 2) },
  { label: 'ROE', render: (r) => num(r.fundamental?.roe, '%') },
  { label: '配当利回り', render: (r) => num(r.income?.dividend_yield, '%', 2) },
  { label: 'RSI', render: (r) => num(r.technical?.rsi) },
  { label: '先回り確信度', render: (r) => num(r.accumulation?.confidence, '%', 0) },
];

/** 2〜4銘柄の分析結果をレーダーチャートと表で並べる */
export function StockCompare({ entries, onClose }: StockCompareProps) {
  const chartData = LAYERS.map((layer) => {
    const row: Record<string, string | number | null> = { layer: layer.label };
    entries.forEach((entry, i) => {
      row[`s${i}`] = layer.value(entry.result);
    });
    return row;
  });

  return (
    <section className="timeline-panel glass-panel compare-panel" aria-label="銘柄比較">
      <div className="timeline-header">
        <div className="timeline-title">
          <Columns3 size={18} className="card-icon" />
          <span>銘柄比較</span>
          <span className="perf-sub">各レイヤーを満点に対する割合（%）で表示</span>
        </div>
        <button type="button" className="button secondary icon-only" onClick={onClose} title="閉じる" aria-label="比較を閉じる">
          <X size={16} />
        </button>
      </div>

      <div className="compare-chart">
        <ResponsiveContainer width="100%" height="100%">
          <RadarChart data={chartData} outerRadius="72%">
            <PolarGrid stroke="var(--border-glass)" />
            <PolarAngleAxis dataKey="layer" tick={{ fill: 'var(--text-secondary)', fontSize: 12 }} />
            <PolarRadiusAxis domain={[0, 100]} tick={false} axisLine={false} />
            <Tooltip formatter={(value) => (value == null ? '—' : `${value}%`)} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
            {entries.map((entry, i) => (
              <Radar
                key={entry.id}
                name={entry.result.symbol}
                dataKey={`s${i}`}
                stroke={COMPARE_COLORS[i]}
                fill={COMPARE_COLORS[i]}
                fillOpacity={0.12}
                isAnimationActive={false}
              />
            ))}
          </RadarChart>
        </ResponsiveContainer>
      </div>

      <div className="perf-table-wrap">
        <table className="perf-table compare-table">
          <thead>
            <tr>
              <th />
              {entries.map((entry, i) => (
                <th key={entry.id} style={{ borderTop: `3px solid ${COMPARE_COLORS[i]}` }}>
                  <div className="history-symbol">{entry.result.symbol}</div>
                  {entry.result.symbol_name && <div className="perf-sub">{entry.result.symbol_name}</div>}
                  <div className="perf-sub">{new Date(entry.createdAt).toLocaleDateString('ja-JP')}</div>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">判定</th>
              {entries.map((entry) => (
                <td key={entry.id} style={{ color: getSignalMeta(entry.result.signal).color, fontWeight: 700 }}>
                  {entry.result.signal}
                </td>
              ))}
            </tr>
            {ROWS.map((row) => (
              <tr key={row.label}>
                <th scope="row">{row.label}</th>
                {entries.map((entry) => <td key={entry.id}>{row.render(entry.result)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {new Set(entries.map((e) => e.result.trade_style)).size > 1 && (
        <p className="timeline-note">投資スタイルが異なる分析を含むため、スコアの基準が揃っていません。</p>
      )}
    </section>
  );
}
