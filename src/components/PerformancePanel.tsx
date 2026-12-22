import { useEffect, useState } from 'react';
import { AlertCircle, Target } from 'lucide-react';
import { PerformanceResponse, PerformanceStats, PerformanceVerdict, TradeStyle } from '../types';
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

const VERDICTS: Record<PerformanceVerdict, { label: string; className: string }> = {
  insufficient: { label: '件数不足', className: 'muted' },
  similar: { label: '全体と差なし', className: 'muted' },
  better: { label: '全体より高い', className: 'up' },
  worse: { label: '全体より低い', className: 'down' },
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

/** 判定を問わない全体の成績（各グループの勝率を見比べる基準） */
function OverallCell({ stats }: { stats: PerformanceStats }) {
  if (stats.evaluated === 0) {
    return <td className="perf-cell muted">評価待ち</td>;
  }
  return (
    <td className="perf-cell">
      <div className="perf-win">上昇 {stats.win_rate}%</div>
      <div className={`perf-avg ${returnTone(stats.avg_return)}`}>平均 {formatPct(stats.avg_return)}</div>
      <div className="perf-sub">
        n={stats.evaluated}{stats.avg_excess != null && `・市場平均との差 ${formatPct(stats.avg_excess)}`}
      </div>
    </td>
  );
}

function StatsCell({ stats }: { stats: PerformanceStats }) {
  if (stats.evaluated === 0) {
    return <td className="perf-cell muted">評価待ち</td>;
  }
  return (
    <td className="perf-cell">
      {stats.win_rate != null && (
        <div className="perf-win-row">
          <span className="perf-win">勝率 {stats.win_rate}%</span>
          {stats.verdict && (
            <span className={`perf-verdict ${VERDICTS[stats.verdict].className}`}>{VERDICTS[stats.verdict].label}</span>
          )}
        </div>
      )}
      {stats.baseline_rate != null && (
        <div className="perf-sub">
          全体 {stats.baseline_rate}%
          {stats.win_ci_low != null && stats.win_ci_high != null &&
            `・誤差の範囲 ${stats.win_ci_low.toFixed(0)}〜${stats.win_ci_high.toFixed(0)}%`}
        </div>
      )}
      <div className={`perf-avg ${returnTone(stats.avg_return)}`}>平均 {formatPct(stats.avg_return)}</div>
      {stats.avg_excess != null && <div className="perf-sub">市場平均との差 {formatPct(stats.avg_excess)}</div>}
      <div className="perf-sub">
        n={stats.evaluated}
        {stats.independent != null && stats.independent < stats.evaluated && `（重複を除くと${stats.independent}）`}
        ・中央値 {formatPct(stats.median_return)}
      </div>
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
  const rangeAccuracy = data?.range_accuracy?.filter((r) => r.evaluated > 0) ?? [];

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
                {data.overall && (
                  <tr className="perf-row-overall">
                    <th scope="row">
                      <div>分析した全銘柄</div>
                      <div className="perf-sub">{data.analyzed_count}件・比較の基準</div>
                    </th>
                    {data.overall.map((s) => <OverallCell key={s.horizon} stats={s} />)}
                  </tr>
                )}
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

          {rangeAccuracy.length > 0 && (
            <p className="perf-range">
              <strong>予想レンジの的中率</strong>
              {rangeAccuracy.map((r) => (
                <span key={r.horizon}>{r.horizon}営業日後 {r.hit_rate}%（{r.evaluated}件・目標{r.target}%）</span>
              ))}
            </p>
          )}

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
            {data.overall && (
              <>
                <li>
                  勝率は「分析した全銘柄」と比べて見てください。相場全体が上がった時期は、どの判定でも勝率が高くなります。
                  期間が重ならない分析が30件未満のときは「件数不足」と表示します。
                </li>
                <li>市場平均との差は、日本株はTOPIX、米国株はS&P500に連動するETFと同じ期間で比べた値です。</li>
              </>
            )}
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
