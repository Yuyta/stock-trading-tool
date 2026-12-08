import { ChevronRight, Coins, ShieldAlert, ShieldCheck, ShieldX, Target, Zap } from 'lucide-react';
import { AnalysisResult } from '../types';
import { HelpTooltip } from './HelpTooltip';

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
    return <div className="layer-status danger"><ShieldX size={16} /><span>マクロ: 緊急停止 — {blockReason}</span></div>;
  }
  if (vixMode === 'caution') {
    return <div className="layer-status warning"><ShieldAlert size={16} /><span>マクロ: 警戒モード（新規買い50%制限）</span></div>;
  }
  return <div className="layer-status success"><ShieldCheck size={16} /><span>マクロ: 正常（全フィルター通過）</span></div>;
}

export function LayerBreakdown({ result, formatPrice }: LayerBreakdownProps) {
  return (
    <div className="layer-breakdown">
                  <details className="layer-accordion" open>
                    <summary>🌐 マクロ環境</summary>
                  <MacroBadge
                    passed={result.macro.passed}
                    vixMode={result.macro.vix_mode}
                    blockReason={result.macro.block_reason}
                  />
                  <div className="layer-details" style={{ flexWrap: 'wrap' }}>
                    {result.macro.vix != null && <span className="tag">VIX <HelpTooltip termKey="vix" />: {result.macro.vix}</span>}
                    {result.macro.us10y != null && <span className="tag">米10年金利: {result.macro.us10y}%</span>}
                    {result.macro.usdjpy_change_20d != null && (
                      <span className="tag">
                        USD/JPY(20日): {result.macro.usdjpy_change_20d > 0 ? '+' : ''}{result.macro.usdjpy_change_20d}%
                        {Math.abs(result.macro.usdjpy_change_20d) >= 1.5 && (result.macro.usdjpy_change_20d > 0 ? ' 円安' : ' 円高')}
                      </span>
                    )}
                    {result.macro.oil_sigma != null && <span className="tag">原油σ: {result.macro.oil_sigma}</span>}
                    {result.macro.gold_sigma != null && <span className="tag">金σ: {result.macro.gold_sigma}</span>}
                    {result.macro.nasdaq_below_ma75 && <span className="tag danger-tag">NASDAQ 75日線下 ⚠️</span>}
                    {result.macro.market_below_ma75 && <span className="tag danger-tag">市場 75日線下 ⚠️</span>}
                    {result.macro.commodity_alert && <span className="tag danger-tag">コモディティ急騰 ⚠️</span>}
                  </div>

                  {/* Sector Rotation Info */}
                  {((result.macro.strong_sectors && result.macro.strong_sectors.length > 0) || (result.macro.weak_sectors && result.macro.weak_sectors.length > 0)) && (
                    <div className="layer-details" style={{ marginTop: '0.5rem', flexWrap: 'wrap' }}>
                      {result.macro.strong_sectors && result.macro.strong_sectors.length > 0 && (
                        <span className="tag" style={{ background: 'rgba(52, 211, 153, 0.2)', color: '#34d399', border: '1px solid rgba(52, 211, 153, 0.3)' }}>
                          🔥 資金流入セクター: {result.macro.strong_sectors.join(', ')}
                        </span>
                      )}
                      {result.macro.weak_sectors && result.macro.weak_sectors.length > 0 && (
                        <span className="tag" style={{ background: 'rgba(248, 113, 113, 0.2)', color: '#f87171', border: '1px solid rgba(248, 113, 113, 0.3)' }}>
                          ❄️ 資金流出セクター: {result.macro.weak_sectors.join(', ')}
                        </span>
                      )}
                    </div>
                  )}
                  </details>

                  {/* Layer 2: Fundamental */}
                  {result.fundamental && (
                    <details className="layer-accordion">
                      <summary>📊 ファンダメンタル・将来性</summary>
                    <div className="score-section">
                      <div className="score-section-header">
                        <span>📊 ファンダメンタル</span>
                        {result.fundamental.max_score > 0 ? (
                          <span className="score-num">{result.fundamental.sub_total} / {result.fundamental.max_score}</span>
                        ) : (
                          <span className="score-num" style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>スコア対象外</span>
                        )}
                      </div>
                      {result.fundamental.max_score > 0 && <ScoreBar value={result.fundamental.sub_total} max={result.fundamental.max_score} color="var(--accent-primary)" />}
                      <div className="sub-scores" style={{ justifyContent: 'space-between' }}>
                        <div style={{ display: 'flex', gap: '1rem' }}>
                          {result.fundamental.max_score > 0 && <span>成長性: {result.fundamental.growth_score}  割安性: {result.fundamental.valuation_score}  将来性・健全性: {result.fundamental.future_score}</span>}
                        </div>
                        <span className="tag" style={{ border: 'none', background: 'rgba(255,255,255,0.1)' }}>ソース: {result.fundamental.data_source}</span>
                      </div>
                      <div className="kv-grid">
                        {result.fundamental.per != null && <><span>PER <HelpTooltip termKey="per" /></span><span>{result.fundamental.per.toFixed(1)}倍</span></>}
                        {result.fundamental.pbr != null && <><span>PBR <HelpTooltip termKey="pbr" /></span><span>{result.fundamental.pbr.toFixed(2)}倍</span></>}
                        {result.fundamental.roe != null && <><span>ROE <HelpTooltip termKey="roe" /></span><span>{result.fundamental.roe.toFixed(1)}%</span></>}
                        {result.fundamental.op_income_growth_avg != null && <><span>営業利益成長</span><span>{result.fundamental.op_income_growth_avg.toFixed(1)}%</span></>}
                        {result.fundamental.revenue_growth != null && <><span>売上高成長率</span><span>{result.fundamental.revenue_growth.toFixed(1)}%</span></>}
                        {result.fundamental.operating_margin != null && <><span>営業利益率 <HelpTooltip termKey="operating_margin" /></span><span>{result.fundamental.operating_margin.toFixed(1)}%</span></>}
                        {result.fundamental.forward_per != null && <><span>予想PER</span><span>{result.fundamental.forward_per.toFixed(1)}倍</span></>}
                        {result.fundamental.earnings_growth != null && <><span>予想利益成長率</span><span>{result.fundamental.earnings_growth.toFixed(1)}%</span></>}
                        {result.fundamental.debt_to_equity != null && <><span>D/Eレシオ <HelpTooltip termKey="debt_to_equity" /></span><span>{result.fundamental.debt_to_equity.toFixed(1)}%</span></>}
                        {result.fundamental.current_ratio != null && <><span>流動比率 <HelpTooltip termKey="current_ratio" /></span><span>{result.fundamental.current_ratio.toFixed(2)}倍</span></>}
                        {result.fundamental.free_cash_flow != null && <><span>フリーキャッシュフロー <HelpTooltip termKey="fcf" /></span><span>{formatPrice(result.fundamental.free_cash_flow)}</span></>}
                        {result.fundamental.analyst_upside_pct != null && <><span>目標株価との乖離</span><span>{result.fundamental.analyst_upside_pct > 0 ? '+' : ''}{result.fundamental.analyst_upside_pct.toFixed(1)}%</span></>}
                      </div>
                      <ul className="reason-list">
                        {result.fundamental.reasons.map((r, i) => (
                          <li key={i}><ChevronRight size={13} />{r}</li>
                        ))}
                      </ul>
                    </div>
                    </details>
                  )}

                  {/* Layer 3: Technical */}
                  {result.technical && (
                    <details className="layer-accordion">
                      <summary>📈 テクニカル</summary>
                    <div className="score-section">
                      <div className="score-section-header">
                        <span>📈 テクニカル</span>
                        <span className="score-num">{result.technical.score} / {result.technical.max_score}</span>
                      </div>
                      {result.technical.max_score > 0 && <ScoreBar value={result.technical.score} max={result.technical.max_score} color="var(--success)" />}
                      <ul className="reason-list">
                        {result.technical.reasons.map((r, i) => (
                          <li key={i}><ChevronRight size={13} />{r}</li>
                        ))}
                      </ul>
                    </div>
                    </details>
                  )}

                  {/* Layer 4: Qualitative */}
                  {result.qualitative && (
                    <details className="layer-accordion">
                      <summary>📰 定性・ニュース</summary>
                    <div className="score-section">
                      <div className="score-section-header">
                        <span>📰 定性・ニュース</span>
                        {result.qualitative.max_score > 0 ? (
                          <span className="score-num">{result.qualitative.score} / {result.qualitative.max_score}</span>
                        ) : (
                          <span className="score-num" style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>スコア対象外</span>
                        )}
                      </div>
                      {result.qualitative.max_score > 0 && <ScoreBar value={result.qualitative.score} max={result.qualitative.max_score} color="var(--warning)" />}
                      <div className="sub-scores" style={{ justifyContent: 'flex-end', marginTop: result.qualitative.max_score > 0 ? 0 : '-0.5rem' }}>
                        <span className="tag" style={{ border: 'none', background: 'rgba(255,255,255,0.1)' }}>分析: {result.qualitative.data_source}</span>
                      </div>
                      <ul className="reason-list">
                        {result.qualitative.reasons.map((r, i) => (
                          <li key={i}><ChevronRight size={13} />{r}</li>
                        ))}
                      </ul>
                    </div>
                    </details>
                  )}

                  {/* Layer 5: Income (Dividend) */}
                  {result.income && (
                    <details className="layer-accordion">
                      <summary>💰 配当・インカム</summary>
                    <div className="score-section" style={{ borderLeft: '4px solid #FCD34D' }}>
                      <div className="score-section-header">
                        <span style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                          <Coins size={16} color="#FCD34D" />
                          配当・インカム
                        </span>
                        <span className="score-num">{result.income.score} / {result.income.max_score}</span>
                      </div>
                      <ScoreBar value={result.income.score} max={result.income.max_score} color="#FCD34D" />
                      <div className="kv-grid">
                        {result.income.dividend_yield != null && <><span>配当利回り</span><span>{result.income.dividend_yield.toFixed(2)}%</span></>}
                        {result.income.five_year_avg_yield != null && <><span>5年平均利回り</span><span>{result.income.five_year_avg_yield.toFixed(2)}%</span></>}
                        {result.income.payout_ratio != null && <><span>配当性向</span><span>{result.income.payout_ratio.toFixed(1)}%</span></>}
                        {result.income.graham_number != null && <><span>グレアム指数 <HelpTooltip termKey="graham" /></span><span>{result.income.graham_number.toFixed(2)}</span></>}
                        {result.income.fcf_dividend_coverage != null && <><span>FCF配当カバー率 <HelpTooltip termKey="fcf_coverage" /></span><span>{result.income.fcf_dividend_coverage.toFixed(2)}倍</span></>}
                        {result.income.dividend_streak_years != null && <><span>減配なしの継続年数</span><span>{result.income.dividend_streak_years}年</span></>}
                        {result.income.dividend_cut_recent != null && <><span>直近の減配</span><span>{result.income.dividend_cut_recent ? 'あり' : 'なし'}</span></>}
                      </div>
                      <ul className="reason-list">
                        {result.income.reasons.map((r, i) => (
                          <li key={i}><ChevronRight size={13} />{r}</li>
                        ))}
                      </ul>
                    </div>
                    </details>
                  )}

                  {/* Layer 6: Accumulation */}
                  {result.accumulation && (
                    <details className="layer-accordion">
                      <summary>🎯 先回り検知</summary>
                    <div className="score-section" style={{ borderLeft: '4px solid #FB7185' }}>
                      <div className="score-section-header">
                        <span style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                          <Target size={16} color="#FB7185" />
                          先回り検知
                        </span>
                        {!result.accumulation.stopped && (
                          <span className="score-num" style={{ display: 'flex', alignItems: 'center' }}>
                            {result.accumulation.signal_label && (
                              <span style={{
                                fontSize: '0.7rem',
                                background: '#FB7185',
                                color: 'white',
                                padding: '1px 6px',
                                borderRadius: '4px',
                                marginRight: '0.5rem',
                                fontWeight: 'bold'
                              }}>
                                {result.accumulation.signal_label}
                              </span>
                            )}
                            {result.accumulation.score} / {result.accumulation.max_score}
                          </span>
                        )}
                      </div>

                      {result.accumulation.stopped ? (
                        <div style={{ color: 'var(--danger)', fontSize: '0.85rem', padding: '0.5rem', background: 'rgba(239, 68, 68, 0.1)', borderRadius: '4px' }}>
                          ⛔ 先回り検知 除外: {result.accumulation.stoppers.join(', ')}
                        </div>
                      ) : (
                        <>
                          <ScoreBar value={result.accumulation.score} max={result.accumulation.max_score} color="#FB7185" />
                          <div className="kv-grid">
                            <span>確信度 (条件発火率)</span>
                            <span style={{ fontWeight: 'bold' }}>{result.accumulation.confidence?.toFixed(1)}%</span>
                            <span>スコア方向性</span>
                            <span style={{ color: result.accumulation.score_momentum > 0 ? '#34d399' : result.accumulation.score_momentum < 0 ? '#fb7185' : 'inherit' }}>
                              {result.accumulation.score_momentum > 0 ? `▲ 加速 (+${result.accumulation.score_momentum.toFixed(1)})` :
                                result.accumulation.score_momentum < 0 ? `▼ 減速 (${result.accumulation.score_momentum.toFixed(1)})` :
                                  '変化なし'}
                            </span>
                          </div>
                          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginTop: '0.8rem', marginBottom: '0.5rem' }}>
                            {result.accumulation.triggered_conditions.map((tag: string, i: number) => (
                              <span key={i} style={{
                                fontSize: '0.65rem',
                                background: 'rgba(251, 113, 133, 0.15)',
                                color: '#FB7185',
                                border: '1px solid rgba(251, 113, 133, 0.3)',
                                padding: '1px 8px',
                                borderRadius: '10px',
                                fontWeight: '500'
                              }}>
                                {tag}
                              </span>
                            ))}
                          </div>
                          <ul className="reason-list">
                            {result.accumulation.reasons.map((r: string, i: number) => (
                              <li key={i}><Zap size={13} color="#FB7185" />{r}</li>
                            ))}
                          </ul>
                        </>
                      )}
                    </div>
                    </details>
                  )}

                  {/* Risk Info */}
                  {result.risk && (
                    <details className="layer-accordion">
                      <summary>🛡 リスク管理</summary>
                    <div className="risk-section">
                      <span className="metric-title">🛡 リスク管理</span>

                      {result.risk.warnings && result.risk.warnings.length > 0 && (
                        <ul className="reason-list" style={{ marginBottom: '0.75rem', marginTop: '0.5rem' }}>
                          {result.risk.warnings.map((w, i) => (
                            <li key={`risk-warn-${i}`} style={{ color: 'var(--danger)' }}>{w}</li>
                          ))}
                        </ul>
                      )}

                      <div className="kv-grid">
                        {result.risk.liquidity_ok != null && (
                          <>
                            <span>流動性</span>
                            <span style={{ color: result.risk.liquidity_ok ? 'var(--success)' : 'var(--danger)' }}>
                              {result.risk.liquidity_ok ? '✅ 問題なし' : '❌ 低流動性注意'}
                            </span>
                          </>
                        )}
                        {result.risk.trailing_stop_base != null && (
                          <><span>{result.risk.trailing_stop_base_label}</span><span>{formatPrice(result.risk.trailing_stop_base)}</span></>
                        )}
                        {result.risk.trailing_stop_high != null && (
                          <><span>{result.risk.trailing_stop_high_label}</span><span>{formatPrice(result.risk.trailing_stop_high)}</span></>
                        )}
                      </div>
                    </div>
                    </details>
                  )}
    </div>
  );
}
