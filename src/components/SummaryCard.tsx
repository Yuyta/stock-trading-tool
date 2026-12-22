import { TrendingUp, TrendingDown, Minus, Share2, RefreshCw } from 'lucide-react';
import { AnalysisResult, TradeStyle } from '../types';
import { getSignalMeta, STYLE_INFO } from '../constants/glossary';

interface SummaryCardProps {
  result: AnalysisResult;
  isSharing: boolean;
  onShare: () => void;
}

type PointTone = 'good' | 'warn' | 'neutral';

const POINT_LABEL_TONES: Record<string, PointTone> = {
  強み: 'good',
  注意点: 'warn',
  予想レンジ: 'neutral',
  リスク管理目安: 'neutral',
};

/** 「強み: 〜」形式の要約をラベルと本文に分ける。総合判定の文は上部の判定表示と重複するため除外する。 */
function toSummaryItems(points: string[]): Array<{ label?: string; tone: PointTone; text: string }> {
  return points
    .filter((pt) => !pt.startsWith('総合判定'))
    .map((pt) => {
      const sep = pt.indexOf(': ');
      const label = sep > 0 ? pt.slice(0, sep) : undefined;
      if (label && label in POINT_LABEL_TONES) {
        return { label, tone: POINT_LABEL_TONES[label], text: pt.slice(sep + 2) };
      }
      return { tone: 'neutral' as PointTone, text: pt };
    });
}

/** "2026-12-22" → "12/22"、"2026-12-22 10:05" → "12/22 10:05" */
function formatBasis(value: string): string {
  const [day, time] = value.split(' ');
  const [, month, date] = day.split('-');
  return `${Number(month)}/${Number(date)}${time ? ` ${time}` : ''}`;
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
  const summaryItems = toSummaryItems(result.summary_points ?? []);
  const outlookCautious = result.future_outlook_label?.includes('慎重');

  const SignalIcon =
    signalMeta.tone === 'strong-buy' || signalMeta.tone === 'buy'
      ? TrendingUp
      : signalMeta.tone === 'sell'
        ? TrendingDown
        : Minus;

  // 判断に影響する注目情報だけをタグで表示する（詳細は各レイヤーに記載）
  const tags: Array<{ text: string; className: string }> = [];
  if (result.future_outlook_label) {
    tags.push({
      text: `将来性: ${result.future_outlook_label.replace(/（.*）$/, '')}`,
      className: outlookCautious ? 'completeness-low' : 'success-tag',
    });
  }
  if (result.is_near_earnings) tags.push({ text: '決算間近', className: 'danger-tag' });
  if (result.sector_flow_match === true) tags.push({ text: '資金流入セクター', className: 'success-tag' });
  if (result.sector_flow_match === false) tags.push({ text: '資金流出セクター', className: 'danger-tag' });

  return (
    <section className="card glass-panel summary-hero animate-slide-in">
      <div className="summary-top-row">
        <div className="summary-identity">
          <div className="summary-symbol-line">
            <span className="summary-symbol">{result.symbol}</span>
            {result.symbol_name && <span className="summary-name">{result.symbol_name}</span>}
          </div>
          <div className="summary-meta">
            {styleLabel} ・ {result.analysis_mode}
            {completeness != null && completeness < 80 && ` ・ データ充実度 ${completeness.toFixed(0)}%`}
          </div>
          {result.price_is_live && result.basis_date && (
            <div className="summary-meta">
              判定は値が確定した{formatBasis(result.basis_date)}の足まで（株価は現在値）
            </div>
          )}
        </div>

        <button
          type="button"
          className="button secondary small summary-share-btn"
          onClick={onShare}
          disabled={isSharing}
          aria-label="レポートを共有"
        >
          {isSharing ? <RefreshCw size={14} className="spin" /> : <Share2 size={14} />}
          <span>共有</span>
        </button>
      </div>

      {tags.length > 0 && (
        <div className="summary-badges-row">
          {tags.map((tag) => (
            <span key={tag.text} className={`tag ${tag.className}`}>{tag.text}</span>
          ))}
        </div>
      )}

      <div className="summary-main-grid">
        <div className="summary-signal-box" style={{ borderColor: signalMeta.color }}>
          <div className="summary-signal-icon" style={{ color: signalMeta.color }}>
            <SignalIcon size={32} />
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
              <div className="score-bar-track" style={{ width: '100px' }}>
                <div
                  className="score-bar-fill"
                  style={{ width: `${Math.min(100, Math.max(0, pctScore))}%`, background: signalMeta.color }}
                />
              </div>
            </div>
          )}
        </div>

        {summaryItems.length > 0 && (
          <div className="summary-points-box">
            <ul className="summary-points-list">
              {summaryItems.map((item, idx) => (
                <li key={idx}>
                  {item.label && (
                    <span className={`summary-point-label ${item.tone}`}>
                      {item.label === 'リスク管理目安' ? 'リスク' : item.label === '注意点' ? '注意' : item.label}
                    </span>
                  )}
                  <span>{item.text}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </section>
  );
}
