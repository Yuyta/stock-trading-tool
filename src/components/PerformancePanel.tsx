import { useEffect, useState } from 'react';
import { AlertCircle, Target } from 'lucide-react';
import { PerformanceResponse, PerformanceStats, TradeStyle } from '../types';
import { apiFetch } from '../api/client';
import { getSignalMeta, STYLE_INFO } from '../constants/glossary';

interface PerformancePanelProps {
  onOpenDetail: (historyId: string) => void;
}

const STYLES: TradeStyle[] = ['swing', 'long_hold', 'day'];

const WIN_RULE_TEXT: Record<string, string> = {
  strong_buy: '上昇で当たり',
  buy: '上昇で当たり',
  hold: '勝敗なし',
  avoid: '下落で当たり（見送り正解）',
};

function formatPct(value: number | null | undefined, signed = true): string {
  if (value == null) return '—';
  const sign = signed && value > 0 ? '+' : '';
  return `${sign}${value.toFixed(value % 1 === 0 ? 0 : 1)}%`;
}

function returnTone(value: number | null | undefined): string {
  if (value == null) return '';
  return value > 0 ? 'up' : value < 0 ? 'down' : 'flat';
}

function StatsCell({ stats }: { stats: PerformanceStats }) {
  if (stats.evaluated === 0) {
    return <td className="perf-cell muted">評価待ち</td>;
  }
  return (
    <td className="perf-cell">
      {stats.win_rate != null && <div className="perf-win">勝率 {stats.win_rate}%</div>}
      <div className={`perf-avg ${returnTone(stats.avg_return)}`}>平均 {formatPct(stats.avg_return)}</div>
      <div className="perf-sub">n={stats.evaluated}・中央値 {formatPct(stats.median_return)}</div>
    </td>
  );
}

/** 保存済みの分析について、その後の値動きでシグナルの成績を表示する */
export function PerformancePanel({ onOpenDetail }: PerformancePanelProps) {
  const [style, setStyle] = useState<TradeStyle>('swing');
  const [data, setData] = useState<PerformanceResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setIsLoading(true);
    setError(null);
    apiFetch<PerformanceResponse>(`/api/insights/performance?trade_style=${style}`)
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : '成績の取得に失敗しました');
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [style]);

  const groups = data?.groups.filter((g) => g.count > 0) ?? [];

  return (
    <section className="performance-panel" aria-label="シグナルの答え合わせ">
      <div className="performance-toolbar">
        <div className="style-tabs" role="tablist" aria-label="答え合わせの投資スタイル">
          {STYLES.map((key) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={style === key}
              className={`style-tab ${style === key ? 'active' : ''}`}
              onClick={() => setStyle(key)}
            >
              {STYLE_INFO[key].shortLabel}
            </button>
          ))}
        </div>
        {data && (
          <span className="performance-meta">
            {data.analyzed_count}件の分析（{data.symbol_count}銘柄）を、{data.horizons.join('・')}営業日後の終値で評価
          </span>
        )}
      </div>

      {isLoading ? (
        <div className="empty-state">
          <div className="spinner" />
          <p>株価を取得して集計中...</p>
        </div>
      ) : error ? (
        <div className="alert-box danger">
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      ) : !data || data.analyzed_count === 0 ? (
        <div className="empty-state">
          <Target size={40} style={{ opacity: 0.3 }} />
          <p>このスタイルの分析履歴がまだありません。</p>
        </div>
      ) : (
        <>
          <div className="perf-table-wrap">
            <table className="perf-table">
              <thead>
                <tr>
                  <th>判定</th>
                  {data.horizons.map((h) => <th key={h}>{h}営業日後</th>)}
                </tr>
              </thead>
              <tbody>
                {data.my_score && (
                  <tr className="perf-row-myscore">
                    <th scope="row">
                      <div>マイスコア ≥ {data.my_score.threshold}</div>
                      <div className="perf-sub">{data.my_score.count}件・上昇で当たり</div>
                    </th>
                    {data.my_score.results.map((s) => <StatsCell key={s.horizon} stats={s} />)}
                  </tr>
                )}
                {groups.map((g) => (
                  <tr key={g.group}>
                    <th scope="row">
                      <div>{g.label}</div>
                      <div className="perf-sub">{g.count}件・{WIN_RULE_TEXT[g.group] ?? ''}</div>
                    </th>
                    {g.results.map((s) => <StatsCell key={s.horizon} stats={s} />)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <h3 className="perf-section-title">最近の分析とその後の値動き</h3>
          <ul className="perf-items">
            {data.items.map((item) => (
              <li key={item.history_id}>
                <button type="button" className="perf-item" onClick={() => onOpenDetail(item.history_id)}>
                  <span className="perf-item-symbol">
                    <span className="history-symbol">{item.symbol}</span>
                    {item.symbol_name && <span className="history-company-name">{item.symbol_name}</span>}
                  </span>
                  <span className="perf-item-date">
                    {new Date(item.created_at).toLocaleDateString('ja-JP')}
                  </span>
                  <span className="perf-item-signal" style={{ color: getSignalMeta(item.signal).color }}>
                    {item.signal}
                  </span>
                  <span className="perf-item-returns">
                    {item.returns.map((r) => (
                      <span key={r.horizon} className={`delta-badge ${returnTone(r.return_pct) || 'flat'}`}>
                        {r.horizon}日: {r.return_pct == null ? '待ち' : formatPct(r.return_pct)}
                      </span>
                    ))}
                  </span>
                </button>
              </li>
            ))}
          </ul>

          <ul className="perf-notes">
            <li>基準価格は分析時の株価、比較は各営業日後の終値です（配当は含みません）。同じ銘柄を同じ日に複数回分析した場合は最新の1件だけを数えます。</li>
            {data.truncated && <li>銘柄数が多いため、最近分析した{data.symbol_count}銘柄に絞って集計しています。</li>}
            {data.missing_symbols.length > 0 && (
              <li>株価を取得できなかった銘柄: {data.missing_symbols.join(', ')}</li>
            )}
            <li>過去の成績は将来の成果を保証するものではありません。</li>
          </ul>
        </>
      )}
    </section>
  );
}
