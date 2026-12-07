import { useState } from 'react';
import { Activity } from 'lucide-react';
import {
  Area,
  Bar,
  CartesianGrid,
  ComposedChart,
  Legend,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { AnalysisResult } from '../types';
import { HelpTooltip } from './HelpTooltip';

interface PriceChartProps {
  result: AnalysisResult | null;
}

function getSignalColor(signal: string): string {
  if (signal.startsWith('Strong Buy')) return 'var(--success)';
  if (signal.startsWith('Buy')) return '#34d399';
  if (signal.startsWith('Hold')) return 'var(--warning)';
  if (signal.startsWith('Sell') || signal === '見送り') return 'var(--danger)';
  return 'var(--text-secondary)';
}

function formatPrice(value: number, currency: 'JPY' | 'USD'): string {
  return new Intl.NumberFormat('ja-JP', {
    style: 'currency',
    currency,
    maximumFractionDigits: currency === 'JPY' ? 0 : 2,
  }).format(value);
}

export function PriceChart({ result }: PriceChartProps) {
  const [showEma, setShowEma] = useState(true);
  const [showBollinger, setShowBollinger] = useState(true);
  const [showVolume, setShowVolume] = useState(false);
  const currency: 'JPY' | 'USD' = result?.symbol.toUpperCase().endsWith('.T') ? 'JPY' : 'USD';
  const priceLabel = (value?: number) => value == null ? '—' : formatPrice(value, currency);
  const signalColor = result ? getSignalColor(result.signal) : 'var(--accent-primary)';
  const technical = result?.technical;

  return (
    <section className="card glass-panel price-chart-card">
      <div className="card-header">
        <Activity className="card-icon" />
        <span>価格チャート（参考）</span>
      </div>

      <div className="chart-toggle-row" role="group" aria-label="チャート表示項目">
        <button type="button" className={`chart-toggle ${showEma ? 'active' : ''}`} aria-pressed={showEma} onClick={() => setShowEma((value) => !value)}>移動平均線</button>
        <button type="button" className={`chart-toggle ${showBollinger ? 'active' : ''}`} aria-pressed={showBollinger} onClick={() => setShowBollinger((value) => !value)}>ボリンジャー</button>
        <button type="button" className={`chart-toggle ${showVolume ? 'active' : ''}`} aria-pressed={showVolume} onClick={() => setShowVolume((value) => !value)}>出来高</button>
      </div>

      <div className="chart-placeholder price-chart">
        {result?.chart_data?.length ? (
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={result.chart_data} margin={{ top: 5, right: 4, left: 0, bottom: 0 }}>
              <defs>
                <linearGradient id="colorPrice" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor={signalColor} stopOpacity={0.5} />
                  <stop offset="95%" stopColor={signalColor} stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.05)" vertical={false} />
              <XAxis dataKey="time" tick={{ fill: 'var(--text-muted)', fontSize: 10 }} tickLine={false} axisLine={false} minTickGap={20} />
              <YAxis yAxisId="price" domain={['auto', 'auto']} tick={{ fill: 'var(--text-muted)', fontSize: 10 }} tickLine={false} axisLine={false} tickFormatter={(value) => formatPrice(Number(value), currency)} />
              {showVolume && <YAxis yAxisId="volume" orientation="right" hide domain={[0, 'dataMax']} />}
              <Tooltip
                contentStyle={{ backgroundColor: 'rgba(15, 23, 42, 0.96)', borderColor: 'rgba(255,255,255,0.1)', color: 'white' }}
                itemStyle={{ color: 'var(--accent-primary)' }}
                labelStyle={{ color: 'var(--text-muted)' }}
                formatter={(value, name) => name === '出来高' ? Number(value).toLocaleString('ja-JP') : formatPrice(Number(value), currency)}
              />
              <Area yAxisId="price" type="monotone" dataKey="price" stroke={signalColor} fillOpacity={1} fill="url(#colorPrice)" name="価格" />
              {showVolume && <Bar yAxisId="volume" dataKey="volume" fill="rgba(148, 163, 184, 0.25)" name="出来高" />}

              {showEma && result.trade_style === 'day' && <>
                <Line yAxisId="price" type="monotone" dataKey="ema9" stroke="#fcd34d" strokeWidth={2} dot={false} name="EMA 9" />
                <Line yAxisId="price" type="monotone" dataKey="ema20" stroke="#fb923c" strokeWidth={2} dot={false} name="EMA 20" />
                <Line yAxisId="price" type="monotone" dataKey="ema50" stroke="#a855f7" strokeWidth={2} dot={false} name="EMA 50" />
              </>}
              {showEma && result.trade_style === 'swing' && <>
                <Line yAxisId="price" type="monotone" dataKey="ema20" stroke="#fb923c" strokeWidth={2} dot={false} name="EMA 20" />
                <Line yAxisId="price" type="monotone" dataKey="ema50" stroke="#a855f7" strokeWidth={2} dot={false} name="EMA 50" />
                <Line yAxisId="price" type="monotone" dataKey="ema200" stroke="#0ea5e9" strokeWidth={2} dot={false} name="EMA 200" />
              </>}
              {showEma && result.trade_style === 'long_hold' && <Line yAxisId="price" type="monotone" dataKey="ema200" stroke="#0ea5e9" strokeWidth={2} dot={false} name="EMA 200" />}
              {showBollinger && <>
                <Line yAxisId="price" type="monotone" dataKey="bollinger_upper" stroke="rgba(255,255,255,0.3)" strokeDasharray="3 3" dot={false} name="ボリンジャー上限" />
                <Line yAxisId="price" type="monotone" dataKey="bollinger_lower" stroke="rgba(255,255,255,0.3)" strokeDasharray="3 3" dot={false} name="ボリンジャー下限" />
              </>}
              <Legend verticalAlign="top" height={30} wrapperStyle={{ fontSize: '11px', paddingBottom: '10px' }} iconSize={10} />
            </ComposedChart>
          </ResponsiveContainer>
        ) : (
          <div className="chart-empty-state">
            <p>チャートデータがありません</p>
            <p>銘柄を分析すると価格推移を表示します。</p>
          </div>
        )}
      </div>

      {technical && (
        <div className="metric-grid">
          <div className="metric-card">
            <span className="metric-title">現在値</span>
            <span className="metric-value">{priceLabel(technical.current_price)}</span>
          </div>
          <div className="metric-card">
            <span className="metric-title">RSI (14) <HelpTooltip termKey="rsi" /></span>
            <span className="metric-value">{technical.rsi ?? '—'}</span>
          </div>
          <div className="metric-card">
            <span className="metric-title">MACD (Sig) <HelpTooltip termKey="macd" /></span>
            <span className="metric-value metric-small-value">{technical.macd ?? '—'} ({technical.macd_signal ?? '—'})</span>
          </div>
          {result?.trade_style === 'day' && (
            <div className="metric-card">
              <span className="metric-title">VWAP</span>
              <span className="metric-value metric-small-value">{priceLabel(technical.vwap)}</span>
            </div>
          )}
          <div className="metric-card">
            <span className="metric-title">出来高比 <HelpTooltip termKey="rvol" /></span>
            <span className="metric-value">{technical.volume_ratio != null ? `${technical.volume_ratio}x` : '—'}</span>
          </div>
          <div className="metric-card">
            <span className="metric-title">移動平均線 <HelpTooltip termKey="ema" /></span>
            <span className="metric-value metric-small-value">
              {result?.trade_style === 'day' ? `EMA 9: ${priceLabel(technical.ema9)} / 20: ${priceLabel(technical.ema20)} / 50: ${priceLabel(technical.ema50)}`
                : result?.trade_style === 'swing' ? `EMA 20: ${priceLabel(technical.ema20)} / 50: ${priceLabel(technical.ema50)} / 200: ${priceLabel(technical.ema200)}`
                  : `EMA 200: ${priceLabel(technical.ema200)}`}
            </span>
          </div>
          <div className="metric-card">
            <span className="metric-title">ボリンジャー (±2σ)</span>
            <span className="metric-value metric-small-value">
              {technical.bollinger_lower != null && technical.bollinger_upper != null
                ? `${priceLabel(technical.bollinger_lower)} – ${priceLabel(technical.bollinger_upper)}`
                : '—'}
            </span>
          </div>
        </div>
      )}
    </section>
  );
}
