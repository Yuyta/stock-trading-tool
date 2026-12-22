import { Fragment, ReactNode } from 'react';
import { ShieldAlert, ShieldCheck, ShieldX } from 'lucide-react';
import { AnalysisResult } from '../types';
import { HelpTooltip } from './HelpTooltip';
import { ReasonList } from './ReasonList';

interface LayerBreakdownProps {
  result: AnalysisResult;
  formatPrice: (value: number) => string;
}

function ScoreBar({ value, max, color }: { value: number; max: number; color: string }) {
  const pct = max > 0 ? Math.min(100, Math.max(0, (value / max) * 100)) : 0;
  return (
    <div className="score-bar-track">
      <div className="score-bar-fill" style={{ width: `${pct}%`, background: color }} />
    </div>
  );
}

function MacroBadge({ passed, vixMode, blockReason }: { passed: boolean; vixMode: string; blockReason?: string }) {
  if (!passed) {
    return <div className="layer-status danger"><ShieldX size={16} /><span>緊急停止 — {blockReason}</span></div>;
  }
  if (vixMode === 'caution') {
    return <div className="layer-status warning"><ShieldAlert size={16} /><span>警戒モード（新規買いは控えめに）</span></div>;
  }
  return <div className="layer-status success"><ShieldCheck size={16} /><span>正常（全フィルター通過）</span></div>;
}

interface LayerProps {
  title: string;
  /** 見出し行に表示するスコア。null の場合は「対象外」などの補足テキストを表示 */
  score?: { value: number; max: number; color: string } | null;
  scoreNote?: ReactNode;
  defaultOpen?: boolean;
  children: ReactNode;
}

/** 見出し行にスコアを表示する折りたたみレイヤー */
function Layer({ title, score, scoreNote, defaultOpen = false, children }: LayerProps) {
  const hasScore = score != null && score.max > 0;
  return (
    <details className="layer-accordion" open={defaultOpen}>
      <summary>
        <span className="layer-summary-title">{title}</span>
        {hasScore ? (
          <span className="layer-summary-score">{score.value} / {score.max}</span>
        ) : (
          scoreNote && <span className="layer-summary-score muted">{scoreNote}</span>
        )}
      </summary>
      <div className="layer-body">
        {hasScore && <ScoreBar value={score.value} max={score.max} color={score.color} />}
        {children}
      </div>
    </details>
  );
}

function signedPct(value: number, digits = 1): string {
  return `${value > 0 ? '+' : ''}${value.toFixed(digits)}%`;
}

export function LayerBreakdown({ result, formatPrice }: LayerBreakdownProps) {
  const { macro, fundamental, technical, qualitative, income, accumulation, risk } = result;
  // 大きな金額（FCFなど）は「−¥3.04兆」のように短縮表記する
  const currency = result.symbol.toUpperCase().endsWith('.T') ? 'JPY' : 'USD';
  const formatLargeAmount = (value: number) =>
    new Intl.NumberFormat('ja-JP', {
      style: 'currency',
      currency,
      notation: 'compact',
      maximumFractionDigits: 2,
    }).format(value);

  return (
    <div className="layer-breakdown">
      <Layer title="マクロ環境" defaultOpen>
        <MacroBadge passed={macro.passed} vixMode={macro.vix_mode} blockReason={macro.block_reason} />
        <div className="layer-details">
          {macro.vix != null && <span className="tag">VIX <HelpTooltip termKey="vix" />: {macro.vix}</span>}
          {macro.us10y != null && <span className="tag">米10年金利: {macro.us10y}%</span>}
          {macro.usdjpy_change_20d != null && (
            <span className="tag">
              USD/JPY(20日): {signedPct(macro.usdjpy_change_20d, 2)}
              {Math.abs(macro.usdjpy_change_20d) >= 1.5 && (macro.usdjpy_change_20d > 0 ? ' 円安' : ' 円高')}
            </span>
          )}
          {macro.oil_sigma != null && <span className="tag">原油σ: {macro.oil_sigma}</span>}
          {macro.gold_sigma != null && <span className="tag">金σ: {macro.gold_sigma}</span>}
          {macro.nasdaq_below_ma75 && <span className="tag danger-tag">NASDAQ 75日線下</span>}
          {macro.market_below_ma75 && <span className="tag danger-tag">日経 75日線下</span>}
          {macro.commodity_alert && <span className="tag danger-tag">コモディティ急変</span>}
          {macro.strong_sectors?.length > 0 && (
            <span className="tag success-tag">資金流入: {macro.strong_sectors.join(', ')}</span>
          )}
          {macro.weak_sectors?.length > 0 && (
            <span className="tag danger-tag">資金流出: {macro.weak_sectors.join(', ')}</span>
          )}
        </div>
      </Layer>

      {fundamental && (
        <Layer
          title="ファンダメンタル"
          score={{ value: fundamental.sub_total, max: fundamental.max_score, color: 'var(--accent-primary)' }}
          scoreNote="対象外"
        >
          <div className="layer-meta-row">
            {fundamental.max_score > 0 && (
              <span>
                成長性 {fundamental.growth_score} ・ 割安性 {fundamental.valuation_score}
                {result.trade_style === 'long_hold' && ` ・ 将来性 ${fundamental.future_score}`}
              </span>
            )}
            <span>出典: {fundamental.data_source}</span>
          </div>
          <div className="kv-grid">
            {fundamental.per != null && <><span>PER <HelpTooltip termKey="per" /></span><span>{fundamental.per.toFixed(1)}倍</span></>}
            {fundamental.pbr != null && <><span>PBR <HelpTooltip termKey="pbr" /></span><span>{fundamental.pbr.toFixed(2)}倍</span></>}
            {fundamental.roe != null && <><span>ROE <HelpTooltip termKey="roe" /></span><span>{fundamental.roe.toFixed(1)}%</span></>}
            {fundamental.op_income_growth_avg != null && <><span>営業利益成長</span><span>{signedPct(fundamental.op_income_growth_avg)}</span></>}
            {fundamental.revenue_growth != null && <><span>売上高成長率</span><span>{signedPct(fundamental.revenue_growth)}</span></>}
            {fundamental.operating_margin != null && <><span>営業利益率 <HelpTooltip termKey="operating_margin" /></span><span>{fundamental.operating_margin.toFixed(1)}%</span></>}
            {fundamental.debt_to_equity != null && <><span>D/Eレシオ <HelpTooltip termKey="debt_to_equity" /></span><span>{fundamental.debt_to_equity.toFixed(1)}%</span></>}
            {fundamental.current_ratio != null && <><span>流動比率 <HelpTooltip termKey="current_ratio" /></span><span>{fundamental.current_ratio.toFixed(2)}倍</span></>}
            {fundamental.free_cash_flow != null && <><span>FCF <HelpTooltip termKey="fcf" /></span><span>{formatLargeAmount(fundamental.free_cash_flow)}</span></>}
            {fundamental.analyst_upside_pct != null && <><span>目標株価との乖離</span><span>{signedPct(fundamental.analyst_upside_pct)}</span></>}
          </div>
          <ReasonList reasons={fundamental.reasons} collapsed />
        </Layer>
      )}

      {technical && (
        <Layer
          title="テクニカル"
          score={{ value: technical.score, max: technical.max_score, color: 'var(--success)' }}
        >
          <ReasonList reasons={technical.reasons} />
        </Layer>
      )}

      {qualitative && (
        <Layer
          title="ニュース"
          score={{ value: qualitative.score, max: qualitative.max_score, color: 'var(--warning)' }}
          scoreNote="対象外"
        >
          <div className="layer-meta-row">
            <span>分析方法: {qualitative.data_source}</span>
          </div>
          <ReasonList reasons={qualitative.reasons} />
        </Layer>
      )}

      {income && (
        <Layer
          title="配当・インカム"
          score={{ value: income.score, max: income.max_score, color: '#FCD34D' }}
          scoreNote="対象外"
        >
          <div className="kv-grid">
            {income.dividend_yield != null && <><span>配当利回り</span><span>{income.dividend_yield.toFixed(2)}%</span></>}
            {income.five_year_avg_yield != null && <><span>5年平均利回り</span><span>{income.five_year_avg_yield.toFixed(2)}%</span></>}
            {income.payout_ratio != null && <><span>配当性向</span><span>{income.payout_ratio.toFixed(1)}%</span></>}
            {income.fcf_dividend_coverage != null && <><span>FCF配当カバー率 <HelpTooltip termKey="fcf_coverage" /></span><span>{income.fcf_dividend_coverage.toFixed(2)}倍</span></>}
            {income.dividend_streak_years != null && <><span>減配なし継続</span><span>{income.dividend_streak_years}年</span></>}
            {income.graham_number != null && <><span>グレアム指数 <HelpTooltip termKey="graham" /></span><span>{income.graham_number.toFixed(2)}</span></>}
          </div>
          <ReasonList reasons={income.reasons} collapsed />
        </Layer>
      )}

      {accumulation && (
        <Layer
          title="先回り検知"
          score={accumulation.stopped ? null : { value: accumulation.score, max: accumulation.max_score, color: '#FB7185' }}
          scoreNote={accumulation.stopped ? '除外' : undefined}
        >
          {accumulation.stopped ? (
            <div className="stopped-note">除外理由: {accumulation.stoppers.join(' / ')}</div>
          ) : (
            <>
              <div className="layer-meta-row">
                <span>
                  {accumulation.signal_label && <span className="acc-label">{accumulation.signal_label}</span>}
                  確信度 {accumulation.confidence?.toFixed(0) ?? '—'}%
                </span>
                <span className={accumulation.score_momentum > 0 ? 'status-good' : accumulation.score_momentum < 0 ? 'status-bad' : ''}>
                  {accumulation.score_momentum > 0
                    ? `▲ 加速 (+${accumulation.score_momentum.toFixed(1)})`
                    : accumulation.score_momentum < 0
                      ? `▼ 減速 (${accumulation.score_momentum.toFixed(1)})`
                      : '変化なし'}
                </span>
              </div>
              {accumulation.triggered_conditions.length > 0 && (
                <div className="acc-condition-tags">
                  {accumulation.triggered_conditions.map((tag) => (
                    <span key={tag} className="acc-condition-tag">{tag}</span>
                  ))}
                </div>
              )}
              <ReasonList reasons={accumulation.reasons} />
            </>
          )}
        </Layer>
      )}

      {risk && (
        <Layer title="リスク管理">
          <div className="kv-grid">
            {risk.liquidity_ok != null && (
              <>
                <span>流動性</span>
                <span className={risk.liquidity_ok ? 'status-good' : 'status-bad'}>
                  {risk.liquidity_ok ? '問題なし' : '低流動性に注意'}
                </span>
              </>
            )}
            {(risk.expected_ranges ?? []).map((r) => (
              <Fragment key={r.horizon_days}>
                <span>予想レンジ {r.horizon_days}営業日後 <HelpTooltip termKey="expected_range" /></span>
                <span>
                  {formatPrice(r.low)}〜{formatPrice(r.high)}
                  <small className="risk-range-pct">{signedPct(r.low_pct)}〜{signedPct(r.high_pct)}</small>
                </span>
              </Fragment>
            ))}
            {risk.trailing_stop_base != null && (
              <><span>{risk.trailing_stop_base_label} <HelpTooltip termKey="stop_width" /></span><span>{formatPrice(risk.trailing_stop_base)}</span></>
            )}
            {risk.trailing_stop_high != null && (
              <><span>{risk.trailing_stop_high_label}</span><span>{formatPrice(risk.trailing_stop_high)}</span></>
            )}
          </div>
          {risk.stop_is_volatility_based && risk.annual_volatility_pct != null && (
            <p className="risk-note">
              予想レンジは約80%の確率で収まる見込みの範囲で、方向の予想ではありません。レンジと損切りの幅は、この銘柄の最近の値動き（年率{risk.annual_volatility_pct}%）から計算しています。
            </p>
          )}
          {risk.warnings?.length > 0 && <ReasonList reasons={risk.warnings} />}
        </Layer>
      )}
    </div>
  );
}
