import React, { useCallback, useEffect, useState } from 'react';
import { AlertCircle, AlertTriangle, ArrowLeft, Briefcase, Pencil, Play, Plus, RefreshCw, Trash2 } from 'lucide-react';
import { Holding, Portfolio as PortfolioData } from './types';
import { apiFetch, isUnauthorized } from './api/client';
import { useAuth } from './AuthContext';
import { getSignalMeta } from './constants/glossary';
import { ConfirmModal } from './components/ConfirmModal';
import { HoldingFormModal, HoldingFormValues } from './components/HoldingFormModal';

interface PortfolioProps {
  onBack: () => void;
  onAnalyzeSymbol: (symbol: string) => void;
  onNotify?: (type: 'success' | 'error' | 'info', text: string) => void;
}

function money(value: number | null | undefined, currency: string): string {
  if (value == null) return '—';
  return new Intl.NumberFormat('ja-JP', {
    style: 'currency',
    currency,
    maximumFractionDigits: currency === 'JPY' ? 0 : 2,
  }).format(value);
}

function signedPct(value: number | null | undefined): string {
  if (value == null) return '—';
  return `${value > 0 ? '+' : ''}${value.toFixed(2)}%`;
}

function tone(value: number | null | undefined): string {
  if (value == null || value === 0) return '';
  return value > 0 ? 'up' : 'down';
}

export const Portfolio: React.FC<PortfolioProps> = ({ onBack, onAnalyzeSymbol, onNotify }) => {
  const { setUser } = useAuth();
  const [data, setData] = useState<PortfolioData | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<Holding | 'new' | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<Holding | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);

  const handleAuthError = useCallback((err: unknown): boolean => {
    if (isUnauthorized(err)) {
      setUser(null);
      setError('ログインの有効期限が切れたか、ログイン情報を確認できませんでした。もう一度ログインしてください。');
      return true;
    }
    return false;
  }, [setUser]);

  const fetchPortfolio = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      setData(await apiFetch<PortfolioData>('/api/portfolio'));
    } catch (err) {
      if (!handleAuthError(err)) setError(err instanceof Error ? err.message : '保有銘柄の取得に失敗しました');
    } finally {
      setIsLoading(false);
    }
  }, [handleAuthError]);

  useEffect(() => {
    void fetchPortfolio();
  }, [fetchPortfolio]);

  const save = async (values: HoldingFormValues) => {
    setIsSaving(true);
    try {
      if (editing && editing !== 'new') {
        // 株数・単価を送ると「今の株数基準で入力した」ことになるため、変更したときだけ送る
        const amountsChanged = values.quantity !== editing.quantity || values.avg_cost !== editing.avg_cost;
        await apiFetch(`/api/portfolio/holdings/${editing.id}`, {
          method: 'PATCH',
          requireCsrf: true,
          body: JSON.stringify({
            ...(amountsChanged && { quantity: values.quantity, avg_cost: values.avg_cost }),
            acquired_on: values.acquired_on,
            note: values.note,
          }),
        });
      } else {
        await apiFetch('/api/portfolio/holdings', { method: 'POST', requireCsrf: true, body: JSON.stringify(values) });
      }
      setEditing(null);
      onNotify?.('success', '保有銘柄を保存しました');
      await fetchPortfolio();
    } catch (err) {
      if (!handleAuthError(err)) onNotify?.('error', err instanceof Error ? err.message : '保存に失敗しました');
    } finally {
      setIsSaving(false);
    }
  };

  const confirmDelete = async () => {
    if (!pendingDelete) return;
    setIsDeleting(true);
    try {
      await apiFetch(`/api/portfolio/holdings/${pendingDelete.id}`, { method: 'DELETE', requireCsrf: true });
      setData((prev) => prev && {
        ...prev,
        holdings: prev.holdings.filter((h) => h.id !== pendingDelete.id),
      });
      setPendingDelete(null);
      await fetchPortfolio();
    } catch (err) {
      if (!handleAuthError(err)) onNotify?.('error', err instanceof Error ? err.message : '削除に失敗しました');
    } finally {
      setIsDeleting(false);
    }
  };

  const holdings = data?.holdings ?? [];

  return (
    <div className="history-container animate-slide-in">
      {editing && (
        <HoldingFormModal
          holding={editing === 'new' ? null : editing}
          isBusy={isSaving}
          onSave={(values) => { void save(values); }}
          onCancel={() => setEditing(null)}
        />
      )}
      {pendingDelete && (
        <ConfirmModal
          title="保有銘柄の削除"
          message={`${pendingDelete.symbol}（${pendingDelete.quantity}株）の記録を削除しますか？`}
          confirmLabel="削除する"
          danger
          isBusy={isDeleting}
          onConfirm={() => { void confirmDelete(); }}
          onCancel={() => setPendingDelete(null)}
        />
      )}

      <div className="card glass-panel">
        <div className="card-header" style={{ justifyContent: 'space-between' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
            <button type="button" className="button secondary icon-only" onClick={onBack} title="戻る">
              <ArrowLeft size={18} />
            </button>
            <Briefcase className="card-icon" />
            <span>保有銘柄</span>
          </div>
          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <button type="button" className="button secondary small" onClick={() => { void fetchPortfolio(); }} disabled={isLoading}>
              <RefreshCw size={15} className={isLoading ? 'spin' : ''} />
              <span>更新</span>
            </button>
            <button type="button" className="button small" onClick={() => setEditing('new')}>
              <Plus size={15} />
              <span>追加</span>
            </button>
          </div>
        </div>

        {data && data.totals.length > 0 && (
          <div className="portfolio-totals">
            {data.totals.map((t) => (
              <div key={t.currency} className="portfolio-total-card">
                <div className="comparison-stat-label">{t.currency === 'JPY' ? '日本株（円）' : '米国株など（ドル）'}・{t.holding_count}件</div>
                <div className="portfolio-total-value">{money(t.market_value, t.currency)}</div>
                <div className={`portfolio-total-pl ${tone(t.unrealized_pl)}`}>
                  {money(t.unrealized_pl, t.currency)}（{signedPct(t.unrealized_pl_pct)}）
                </div>
                <div className="perf-sub">
                  取得額 {money(t.cost_basis, t.currency)}
                  {t.priced_count < t.holding_count && `・${t.holding_count - t.priced_count}件は現在値不明のため評価額に含めていません`}
                </div>
              </div>
            ))}
          </div>
        )}

        {error && (
          <div className="alert-box danger">
            <AlertCircle size={16} />
            <span>{error}</span>
          </div>
        )}

        {isLoading && !data ? (
          <div className="empty-state"><div className="spinner" /><p>現在値を取得中...</p></div>
        ) : holdings.length === 0 && !error ? (
          <div className="empty-state">
            <Briefcase size={40} style={{ opacity: 0.3 }} />
            <p>保有銘柄はまだ登録されていません。<br />「追加」から株数と取得単価を登録すると、評価損益を確認できます。</p>
          </div>
        ) : (
          <div className="perf-table-wrap">
            <table className="perf-table portfolio-table">
              <thead>
                <tr>
                  <th>銘柄</th>
                  <th>株数 / 取得単価</th>
                  <th>現在値</th>
                  <th>評価損益</th>
                  <th>最新の判定</th>
                  <th>損切り目安まで</th>
                  <th aria-label="操作" />
                </tr>
              </thead>
              <tbody>
                {holdings.map((h) => (
                  <tr key={h.id} className={h.alerts.length ? 'has-alert' : ''}>
                    <td>
                      <div className="history-symbol">{h.symbol}</div>
                      {h.symbol_name && <div className="perf-sub">{h.symbol_name}</div>}
                      {h.note && <div className="perf-sub">{h.note}</div>}
                      {h.alerts.map((a) => (
                        <div key={a} className="portfolio-alert"><AlertTriangle size={12} /> {a}</div>
                      ))}
                    </td>
                    <td>
                      <div>{h.quantity.toLocaleString('ja-JP')}株</div>
                      <div className="perf-sub">{money(h.avg_cost, h.currency)}</div>
                      {(h.split_factor ?? 1) !== 1 && <div className="perf-sub">株式分割を反映済み</div>}
                    </td>
                    <td>
                      <div>{money(h.current_price, h.currency)}</div>
                      <div className="perf-sub">
                        {h.price_source === 'close' && h.price_date && `${h.price_date} 終値`}
                        {h.price_source === 'analysis' && '最新分析時の株価'}
                      </div>
                    </td>
                    <td className={`portfolio-pl ${tone(h.unrealized_pl)}`}>
                      <div>{money(h.unrealized_pl, h.currency)}</div>
                      <div className="perf-sub">{signedPct(h.unrealized_pl_pct)}</div>
                    </td>
                    <td>
                      {h.latest_signal ? (
                        <>
                          <div style={{ color: getSignalMeta(h.latest_signal).color, fontWeight: 700 }}>{h.latest_signal}</div>
                          {h.latest_analysis_at && <div className="perf-sub">{new Date(h.latest_analysis_at).toLocaleDateString('ja-JP')}</div>}
                        </>
                      ) : (
                        <span className="perf-sub">未分析</span>
                      )}
                    </td>
                    <td>
                      {h.stop_base != null ? (
                        <>
                          <div className={tone(h.stop_distance_pct) === 'down' ? 'portfolio-pl down' : ''}>{signedPct(h.stop_distance_pct)}</div>
                          <div className="perf-sub">{money(h.stop_base, h.currency)}</div>
                        </>
                      ) : (
                        <span className="perf-sub">—</span>
                      )}
                    </td>
                    <td className="portfolio-actions">
                      <button type="button" className="button secondary icon-only timeline-button" onClick={() => onAnalyzeSymbol(h.symbol)}
                        title="この銘柄を分析" aria-label={`${h.symbol} を分析`}>
                        <Play size={15} />
                      </button>
                      <button type="button" className="button secondary icon-only timeline-button" onClick={() => setEditing(h)}
                        title="編集" aria-label={`${h.symbol} を編集`}>
                        <Pencil size={15} />
                      </button>
                      <button type="button" className="button secondary icon-only timeline-button" onClick={() => setPendingDelete(h)}
                        title="削除" aria-label={`${h.symbol} を削除`}>
                        <Trash2 size={15} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <ul className="perf-notes">
          <li>このページは保有状況の記録・確認用です。売買の発注は行いません。</li>
          <li>現在値は直近の終値です（取得できない場合は最新の分析時の株価）。損切り目安は最新の分析結果の値です。</li>
          <li>登録後に株式分割・併合があった銘柄は、株数と取得単価を自動で換算します（取得額は変わりません）。</li>
          <li>評価損益に配当・手数料・税金は含みません。</li>
        </ul>
      </div>
    </div>
  );
};
