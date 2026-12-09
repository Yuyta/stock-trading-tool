import React, { useCallback, useEffect, useRef, useState } from 'react';
import { AlertCircle, ArrowLeft, Eye, Play, Plus, RefreshCw, Square, Trash2 } from 'lucide-react';
import {
  AnalysisHistoryDetail,
  AnalysisResult,
  AppSettings,
  HistoryComparison,
  TradeStyle,
  WatchlistItem,
} from './types';
import { apiFetch, isUnauthorized } from './api/client';
import { analyzeSymbol, defaultTimeframe, saveAnalysisHistory } from './api/analysis';
import { useAuth } from './AuthContext';
import { getSignalMeta, STYLE_INFO } from './constants/glossary';

interface WatchlistProps {
  settings: AppSettings;
  onBack: () => void;
  onOpenResult: (result: AnalysisResult, comparison: HistoryComparison | null) => void;
  onNotify?: (type: 'success' | 'error' | 'info', text: string) => void;
}

type RunStatus = 'waiting' | 'running' | 'done' | 'error';

interface RunState {
  status: RunStatus;
  result?: AnalysisResult;
  comparison?: HistoryComparison | null;
  error?: string;
}

const STYLES: TradeStyle[] = ['swing', 'long_hold', 'day'];
// 分析 API のレート制限（20回/分）に余裕を持たせるための間隔
const RUN_INTERVAL_MS = 1500;

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

function formatDate(value: string): string {
  return new Date(value).toLocaleString('ja-JP', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

export const Watchlist: React.FC<WatchlistProps> = ({ settings, onBack, onOpenResult, onNotify }) => {
  const { setUser } = useAuth();
  const [items, setItems] = useState<WatchlistItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [style, setStyle] = useState<TradeStyle>('swing');
  const [newSymbol, setNewSymbol] = useState('');
  const [isAdding, setIsAdding] = useState(false);
  const [runStates, setRunStates] = useState<Record<string, RunState>>({});
  const [isRunning, setIsRunning] = useState(false);
  const cancelRef = useRef(false);

  const handleAuthError = useCallback(
    (err: unknown): boolean => {
      if (isUnauthorized(err)) {
        setUser(null);
        setError('ログインの有効期限が切れたか、ログイン情報を確認できませんでした。もう一度ログインしてください。');
        return true;
      }
      return false;
    },
    [setUser],
  );

  const fetchItems = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      setItems(await apiFetch<WatchlistItem[]>('/api/watchlist'));
    } catch (err) {
      if (!handleAuthError(err)) setError(err instanceof Error ? err.message : 'ウォッチリストの取得に失敗しました');
    } finally {
      setIsLoading(false);
    }
  }, [handleAuthError]);

  useEffect(() => {
    void fetchItems();
  }, [fetchItems]);

  useEffect(() => () => {
    cancelRef.current = true;
  }, []);

  const addItem = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newSymbol.trim()) return;
    setIsAdding(true);
    try {
      const created = await apiFetch<WatchlistItem>('/api/watchlist', {
        method: 'POST',
        requireCsrf: true,
        body: JSON.stringify({ symbol: newSymbol.trim() }),
      });
      setItems((prev) => [...prev, created]);
      setNewSymbol('');
    } catch (err) {
      if (!handleAuthError(err)) onNotify?.('error', err instanceof Error ? err.message : '追加に失敗しました');
    } finally {
      setIsAdding(false);
    }
  };

  const removeItem = async (item: WatchlistItem) => {
    try {
      await apiFetch(`/api/watchlist/${item.id}`, { method: 'DELETE', requireCsrf: true });
      setItems((prev) => prev.filter((i) => i.id !== item.id));
    } catch (err) {
      if (!handleAuthError(err)) onNotify?.('error', err instanceof Error ? err.message : '削除に失敗しました');
    }
  };

  const runOne = async (item: WatchlistItem): Promise<RunState> => {
    setRunStates((prev) => ({ ...prev, [item.id]: { status: 'running' } }));
    try {
      const result = await analyzeSymbol({ symbol: item.symbol, timeframe: defaultTimeframe(style), tradeStyle: style, settings });
      const saved = await saveAnalysisHistory(result);
      const state: RunState = { status: 'done', result, comparison: saved.comparison ?? null };
      setRunStates((prev) => ({ ...prev, [item.id]: state }));
      // 一覧の「最新の分析」も更新する
      setItems((prev) => prev.map((i) => (i.id !== item.id ? i : {
        ...i,
        symbol_name: i.symbol_name ?? result.symbol_name,
        latest: [
          {
            history_id: saved.id,
            trade_style: style,
            signal: result.signal,
            score_pct: result.normalized_score ?? null,
            price: result.technical?.current_price ?? null,
            created_at: saved.created_at,
          },
          ...i.latest.filter((l) => l.trade_style !== style),
        ],
      })));
      return state;
    } catch (err) {
      if (handleAuthError(err)) cancelRef.current = true;
      const state: RunState = { status: 'error', error: err instanceof Error ? err.message : '分析に失敗しました' };
      setRunStates((prev) => ({ ...prev, [item.id]: state }));
      return state;
    }
  };

  const runAll = async () => {
    if (isRunning || items.length === 0) return;
    cancelRef.current = false;
    setIsRunning(true);
    setRunStates(Object.fromEntries(items.map((i) => [i.id, { status: 'waiting' as RunStatus }])));
    let changed = 0;
    let done = 0;
    for (const [index, item] of items.entries()) {
      if (cancelRef.current) break;
      const state = await runOne(item);
      if (state.status === 'done') {
        done += 1;
        if (state.comparison?.signal_changed) changed += 1;
      }
      if (index < items.length - 1 && !cancelRef.current) await sleep(RUN_INTERVAL_MS);
    }
    setIsRunning(false);
    if (cancelRef.current) {
      onNotify?.('info', `一括再分析を中断しました（${done}銘柄完了）`);
    } else {
      onNotify?.('success', `${done}銘柄を再分析しました。判定が変わった銘柄: ${changed}件`);
    }
  };

  const runSingle = async (item: WatchlistItem) => {
    if (isRunning) return;
    setIsRunning(true);
    await runOne(item);
    setIsRunning(false);
  };

  const openItem = async (item: WatchlistItem) => {
    const run = runStates[item.id];
    if (run?.status === 'done' && run.result) {
      onOpenResult(run.result, run.comparison ?? null);
      return;
    }
    const latest = item.latest.find((l) => l.trade_style === style) ?? item.latest[0];
    if (!latest) {
      onNotify?.('info', 'この銘柄はまだ分析されていません。「分析」を押してください。');
      return;
    }
    try {
      const detail = await apiFetch<AnalysisHistoryDetail>(`/api/history/${latest.history_id}`);
      onOpenResult(JSON.parse(detail.result_json) as AnalysisResult, detail.comparison ?? null);
    } catch (err) {
      if (!handleAuthError(err)) onNotify?.('error', err instanceof Error ? err.message : '分析結果の取得に失敗しました');
    }
  };

  const runningCount = Object.values(runStates).filter((s) => s.status === 'done' || s.status === 'error').length;

  return (
    <div className="history-container animate-slide-in">
      <div className="card glass-panel">
        <div className="card-header" style={{ justifyContent: 'space-between' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
            <button type="button" className="button secondary icon-only" onClick={onBack} title="戻る">
              <ArrowLeft size={18} />
            </button>
            <Eye className="card-icon" />
            <span>ウォッチリスト</span>
          </div>
          <button type="button" className="button secondary small" onClick={() => { void fetchItems(); }} disabled={isLoading || isRunning}>
            <RefreshCw size={15} className={isLoading ? 'spin' : ''} />
            <span>更新</span>
          </button>
        </div>

        <form className="search-box watchlist-add" onSubmit={addItem}>
          <div className="search-input-wrapper">
            <Plus size={18} className="search-icon" />
            <input
              type="text"
              placeholder="銘柄コードを追加（例: 7203.T, AAPL）"
              value={newSymbol}
              maxLength={15}
              onChange={(e) => setNewSymbol(e.target.value)}
              aria-label="追加する銘柄コード"
            />
          </div>
          <button type="submit" className="button small" disabled={isAdding || !newSymbol.trim()}>
            追加
          </button>
        </form>

        <div className="watchlist-toolbar">
          <div className="style-tabs" role="tablist" aria-label="再分析の投資スタイル">
            {STYLES.map((key) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={style === key}
                className={`style-tab ${style === key ? 'active' : ''}`}
                onClick={() => setStyle(key)}
                disabled={isRunning}
              >
                {STYLE_INFO[key].shortLabel}
              </button>
            ))}
          </div>
          {isRunning ? (
            <button type="button" className="button secondary small" onClick={() => { cancelRef.current = true; }}>
              <Square size={14} />
              <span>中断（{runningCount}/{items.length}）</span>
            </button>
          ) : (
            <button type="button" className="button small" onClick={() => { void runAll(); }} disabled={items.length === 0}>
              <Play size={14} />
              <span>一括再分析</span>
            </button>
          )}
        </div>
        <p className="watchlist-note">
          1銘柄ずつ順番に分析し、結果は履歴に保存されます（{items.length}銘柄でおよそ{Math.max(1, Math.round(items.length * 8 / 60))}分）。
          {settings.geminiApiKey && ` Gemini API キーを設定しているため、1銘柄につき1回 Gemini API を呼び出します（計${items.length}回）。`}
        </p>

        {error && (
          <div className="alert-box danger">
            <AlertCircle size={16} />
            <span>{error}</span>
          </div>
        )}

        <div className="history-list">
          {isLoading && items.length === 0 ? (
            <div className="empty-state"><div className="spinner" /></div>
          ) : items.length === 0 ? (
            <div className="empty-state">
              <Eye size={40} style={{ opacity: 0.3 }} />
              <p>ウォッチリストは空です。<br />銘柄コードを追加するか、分析結果の「ウォッチリストに追加」から登録できます。</p>
            </div>
          ) : (
            items.map((item) => {
              const latest = item.latest.find((l) => l.trade_style === style);
              const run = runStates[item.id];
              const comparison = run?.comparison;
              const signal = run?.result?.signal ?? latest?.signal;
              return (
                <div
                  key={item.id}
                  className={`history-item glass-panel hover-effect watchlist-item ${comparison?.signal_changed ? 'signal-changed' : ''}`}
                  onClick={() => { void openItem(item); }}
                >
                  <div className="history-item-main">
                    <div className="history-item-info">
                      <div className="history-symbol-row">
                        <span className="history-symbol">{item.symbol}</span>
                        {item.symbol_name && <span className="history-company-name">{item.symbol_name}</span>}
                      </div>
                      <div className="history-item-details">
                        {run?.status === 'waiting' && <span className="tag">待機中</span>}
                        {run?.status === 'running' && <span className="tag">分析中...</span>}
                        {run?.status === 'error' && <span className="tag watchlist-error" title={run.error}>失敗: {run.error}</span>}
                        {comparison?.signal_changed && (
                          <span className="tag comparison-changed">
                            判定変化: {comparison.previous_signal} → {comparison.current_signal}
                          </span>
                        )}
                        {run?.status === 'done' && comparison && !comparison.signal_changed && <span className="tag">判定据え置き</span>}
                        {!run && latest && <span className="history-date">最終分析 {formatDate(latest.created_at)}</span>}
                        {!run && !latest && <span className="history-date">このスタイルでは未分析</span>}
                      </div>
                    </div>
                    <div className="history-item-result">
                      {signal ? (
                        <div className="history-signal" style={{ color: getSignalMeta(signal).color }}>{signal}</div>
                      ) : (
                        <div className="history-signal muted">—</div>
                      )}
                      {(run?.result?.normalized_score ?? latest?.score_pct) != null && (
                        <div className="history-score">
                          {Math.round((run?.result?.normalized_score ?? latest?.score_pct) as number)} / 100点
                          {comparison?.score_delta != null && comparison.score_delta !== 0 && (
                            <span className={`delta-badge ${comparison.score_delta > 0 ? 'up' : 'down'}`}>
                              {comparison.score_delta > 0 ? '+' : ''}{comparison.score_delta}
                            </span>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                  <div className="history-actions">
                    <button
                      type="button"
                      className="button secondary icon-only timeline-button"
                      onClick={(e) => { e.stopPropagation(); void runSingle(item); }}
                      disabled={isRunning}
                      title="この銘柄を分析"
                      aria-label={`${item.symbol} を分析`}
                    >
                      {run?.status === 'running' ? <RefreshCw size={16} className="spin" /> : <Play size={16} />}
                    </button>
                    <button
                      type="button"
                      className="button secondary icon-only delete-button"
                      onClick={(e) => { e.stopPropagation(); void removeItem(item); }}
                      disabled={isRunning}
                      title="ウォッチリストから外す"
                      aria-label={`${item.symbol} をウォッチリストから外す`}
                    >
                      <Trash2 size={16} />
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
};
