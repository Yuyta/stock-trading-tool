import { TrendingUp, TrendingDown, Minus, Share2, RefreshCw, Sparkles, CheckCircle2, AlertCircle } from 'lucide-react';
import { AnalysisResult, TradeStyle } from '../types';
import { getSignalMeta, STYLE_INFO } from '../constants/glossary';

interface SummaryCardProps {
  result: AnalysisResult;
  isSharing: boolean;
  onShare: () => void;
}

export function SummaryCard({ result, isSharing, onShare }: SummaryCardProps) {
  const signalMeta = getSignalMeta(result.signal);
  const styleLabel = STYLE_INFO[result.trade_style as TradeStyle]?.shortLabel ?? result.trade_style;
  const pctScore =
    result.normalized_score ??
    (result.total_score != null && result.max_score > 0
      ? Math.round((result.total_score / result.max_score) * 100)
      : null);
  const completeness = result.data_completeness_pct;

  const SignalIcon =
    signalMeta.tone === 'strong-buy' || signalMeta.tone === 'buy'
      ? TrendingUp
      : signalMeta.tone === 'sell'
        ? TrendingDown
        : Minus;

  return (
    <section className="card glass-panel summary-hero animate-slide-in">
      <div className="summary-top-row">
        <div className="summary-identity">
          <div className="summary-symbol-line">
            <span className="summary-symbol">{result.symbol}</span>
            {result.symbol_name && <span className="summary-name">{result.symbol_name}</span>}
          </div>
          <div className="summary-badges-row">
            <span className="tag">{styleLabel}</span>
            <span className="tag">{result.analysis_mode}</span>
            {completeness != null && <span className={`tag completeness-tag ${completeness >= 80 ? 'completeness-high' : completeness < 50 ? 'completeness-low' : ''}`}>
              データ充実度: {completeness.toFixed(0)}%
            </span>}
            {result.reliability_rating === 'high' && <span className="tag completeness-high">先回り検知: 高信頼</span>}
            {result.reliability_rating === 'low' && <span className="tag completeness-low">先回り検知: 条件少なめ</span>}
            {result.future_outlook_label && (
              <span className="tag outlook-tag">
                <Sparkles size={12} /> 将来性: {result.future_outlook_label}
              </span>
            )}
            {result.is_near_earnings && <span className="tag danger-tag">📅 決算間近</span>}
            {result.sector_flow_match === true && <span className="tag success-tag">🎯 資金流入セクター</span>}
            {result.sector_flow_match === false && <span className="tag danger-tag">❄️ 資金流出セクター</span>}
          </div>
        </div>

        <button
          type="button"
          className="button secondary small"
          onClick={onShare}
          disabled={isSharing}
        >
          {isSharing ? <RefreshCw size={14} className="spin" /> : <Share2 size={14} />}
          <span>レポート共有</span>
        </button>
      </div>

      <div className="summary-main-grid">
        <div className="summary-signal-box" style={{ borderColor: signalMeta.color }}>
          <div className="summary-signal-icon" style={{ color: signalMeta.color }}>
            <SignalIcon size={40} />
          </div>
          <div className="summary-signal-text-wrap">
            <div className="summary-signal-sub">{signalMeta.jaSubtitle}</div>
            <div className="summary-signal-main" style={{ color: signalMeta.color }}>
              {result.signal}
            </div>
          </div>

          {pctScore !== null && (
            <div className="summary-score-gauge">
              <div className="summary-score-num" style={{ color: signalMeta.color }}>
                {pctScore.toFixed(0)}
                <span>/ 100点</span>
              </div>
              <div className="score-bar-track" style={{ width: '120px' }}>
                <div
                  className="score-bar-fill"
                  style={{ width: `${Math.min(100, Math.max(0, pctScore))}%`, background: signalMeta.color }}
                />
              </div>
            </div>
          )}
        </div>

        {result.summary_points && result.summary_points.length > 0 && (
          <div className="summary-points-box">
            <div className="summary-points-title">判定のポイント（要約）</div>
            <ul className="summary-points-list">
              {result.summary_points.map((pt, idx) => (
                <li key={idx}>
                  {/^注意点|警戒理由|市場環境/.test(pt)
                    ? <AlertCircle size={14} style={{ color: 'var(--warning)', flexShrink: 0, marginTop: '3px' }} />
                    : <CheckCircle2 size={14} style={{ color: signalMeta.color, flexShrink: 0, marginTop: '3px' }} />}
                  <span>{pt}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </section>
  );
}
