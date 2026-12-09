import React, { useState, useEffect, useCallback } from 'react';
import {
  ChevronRight,
  Search,
  ArrowUpDown,
  Calendar,
  Tag,
  BarChart3,
  ArrowLeft,
  RefreshCw,
  AlertCircle,
  Clock,
  Trash2,
  ChartLine,
  Target,
  NotebookPen,
  X,
  Columns3,
} from 'lucide-react';
import { AnalysisHistory, AnalysisHistoryDetail, AnalysisResult, HistoryComparison } from './types';
import { apiFetch, isUnauthorized } from './api/client';
import { useAuth } from './AuthContext';
import { getSignalMeta } from './constants/glossary';
import { ConfirmModal } from './components/ConfirmModal';
import { ScoreTimeline, TimelineTarget } from './components/ScoreTimeline';
import { PerformancePanel } from './components/PerformancePanel';
import { NoteEditorModal } from './components/NoteEditorModal';
import { CompareEntry, StockCompare } from './components/StockCompare';

const MAX_COMPARE = 4;

interface HistoryProps {
  onBack: () => void;
  onSelectDetail: (result: AnalysisResult, comparison: HistoryComparison | null) => void;
  onNotify?: (type: 'success' | 'error' | 'info', text: string) => void;
}

function safeParseResult(rawJson: string): AnalysisResult | null {
  try {
    const parsed = JSON.parse(rawJson);
    return parsed && typeof parsed === 'object' ? (parsed as AnalysisResult) : null;
  } catch {
    return null;
  }
}

export const History: React.FC<HistoryProps> = ({ onBack, onSelectDetail, onNotify }) => {
  const { user, setUser } = useAuth();
  const [histories, setHistories] = useState<AnalysisHistory[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isDeleting, setIsDeleting] = useState<string | null>(null);
  const [pendingDeleteId, setPendingDeleteId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [searchSymbol, setSearchSymbol] = useState('');
  const [sortBy, setSortBy] = useState<'created_at' | 'symbol'>('created_at');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');
  const [openingId, setOpeningId] = useState<string | null>(null);
  const [timelineTarget, setTimelineTarget] = useState<TimelineTarget | null>(null);
  const [mode, setMode] = useState<'list' | 'performance'>('list');
  const [tagFilter, setTagFilter] = useState<string | null>(null);
  const [editing, setEditing] = useState<AnalysisHistory | null>(null);
  const [isSavingNote, setIsSavingNote] = useState(false);
  const [compareMode, setCompareMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [isComparing, setIsComparing] = useState(false);
  const [compareEntries, setCompareEntries] = useState<CompareEntry[] | null>(null);

  const fetchHistories = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const query = new URLSearchParams({
        sort_by: sortBy,
        order: sortOrder,
      });
      if (searchSymbol.trim()) query.append('symbol', searchSymbol.trim());
      if (tagFilter) query.append('tag', tagFilter);

      const data = await apiFetch<AnalysisHistory[]>(`/api/history?${query.toString()}`);
      setHistories(data);
    } catch (err) {
      if (isUnauthorized(err)) {
        // セッション切れ・Cookie 未送信時はログアウト状態に戻し、再ログインを促す
        setUser(null);
        setError('ログインの有効期限が切れたか、ログイン情報を確認できませんでした。もう一度ログインしてください。');
        return;
      }
      setError(err instanceof Error ? err.message : '履歴の取得に失敗しました');
    } finally {
      setIsLoading(false);
    }
  }, [sortBy, sortOrder, searchSymbol, tagFilter, setUser]);

  useEffect(() => {
    if (user) {
      fetchHistories();
    } else {
      setIsLoading(false);
    }
  }, [user, sortBy, sortOrder, fetchHistories]);

  const confirmDelete = async () => {
    if (!pendingDeleteId) return;
    const id = pendingDeleteId;
    setIsDeleting(id);
    try {
      await apiFetch(`/api/history/${id}`, {
        method: 'DELETE',
        requireCsrf: true,
      });
      setHistories((prev) => prev.filter((h) => h.id !== id));
      onNotify?.('success', '履歴を削除しました');
    } catch (err) {
      onNotify?.('error', err instanceof Error ? err.message : '削除エラーが発生しました');
    } finally {
      setIsDeleting(null);
      setPendingDeleteId(null);
    }
  };

  /** 一覧には result_json が含まれないため、選択時に詳細（前回比較つき）を1件だけ取得する */
  const openDetail = async (id: string) => {
    if (openingId) return;
    setOpeningId(id);
    try {
      const detail = await apiFetch<AnalysisHistoryDetail>(`/api/history/${id}`);
      const parsed = safeParseResult(detail.result_json);
      if (parsed) {
        onSelectDetail(parsed, detail.comparison ?? null);
      } else {
        onNotify?.('error', '履歴データの読み込みに失敗しました');
      }
    } catch (err) {
      if (isUnauthorized(err)) {
        setUser(null);
        setError('ログインの有効期限が切れたか、ログイン情報を確認できませんでした。もう一度ログインしてください。');
        return;
      }
      onNotify?.('error', err instanceof Error ? err.message : '履歴の取得に失敗しました');
    } finally {
      setOpeningId(null);
    }
  };

  const saveNote = async (note: string, tags: string[]) => {
    if (!editing) return;
    setIsSavingNote(true);
    try {
      const updated = await apiFetch<AnalysisHistory>(`/api/history/${editing.id}`, {
        method: 'PATCH',
        requireCsrf: true,
        body: JSON.stringify({ note, tags }),
      });
      setHistories((prev) => prev.map((h) => (h.id === updated.id ? { ...h, note: updated.note, tags: updated.tags } : h)));
      setEditing(null);
      onNotify?.('success', 'メモを保存しました');
    } catch (err) {
      onNotify?.('error', err instanceof Error ? err.message : 'メモの保存に失敗しました');
    } finally {
      setIsSavingNote(false);
    }
  };

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    fetchHistories();
  };

  const toggleSelected = (id: string) => {
    setSelectedIds((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id);
      if (prev.length >= MAX_COMPARE) {
        onNotify?.('info', `比較できるのは${MAX_COMPARE}件までです`);
        return prev;
      }
      return [...prev, id];
    });
  };

  /** 選んだ履歴の詳細を取得して比較パネルを開く（一覧には result_json が含まれないため） */
  const startCompare = async () => {
    setIsComparing(true);
    try {
      const details = await Promise.all(
        selectedIds.map((id) => apiFetch<AnalysisHistoryDetail>(`/api/history/${id}`)),
      );
      const entries: CompareEntry[] = [];
      for (const detail of details) {
        const parsed = safeParseResult(detail.result_json);
        if (parsed) entries.push({ id: detail.id, createdAt: detail.created_at, result: parsed });
      }
      setCompareEntries(entries);
      setCompareMode(false);
      setSelectedIds([]);
    } catch (err) {
      if (isUnauthorized(err)) {
        setUser(null);
        setError('ログインの有効期限が切れたか、ログイン情報を確認できませんでした。もう一度ログインしてください。');
        return;
      }
      onNotify?.('error', err instanceof Error ? err.message : '比較データの取得に失敗しました');
    } finally {
      setIsComparing(false);
    }
  };

  const toggleSort = (field: 'created_at' | 'symbol') => {
    if (sortBy === field) {
      setSortOrder((prev) => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(field);
      setSortOrder('desc');
    }
  };

  const formatDate = (dateStr: string) =>
    new Date(dateStr).toLocaleString('ja-JP', {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });

  return (
    <div className="history-container animate-slide-in">
      {editing && (
        <NoteEditorModal
          title={`${editing.symbol} のメモ・タグ`}
          initialNote={editing.note}
          initialTags={editing.tags}
          isBusy={isSavingNote}
          onSave={(note, tags) => { void saveNote(note, tags); }}
          onCancel={() => setEditing(null)}
        />
      )}

      {pendingDeleteId && (
        <ConfirmModal
          title="履歴の削除"
          message="この分析履歴を削除しますか？この操作は取り消せません。"
          confirmLabel="削除する"
          danger
          isBusy={isDeleting === pendingDeleteId}
          onConfirm={confirmDelete}
          onCancel={() => setPendingDeleteId(null)}
        />
      )}

      <div className="card glass-panel">
        <div className="card-header" style={{ justifyContent: 'space-between' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
            <button type="button" className="button secondary icon-only" onClick={onBack} title="戻る">
              <ArrowLeft size={18} />
            </button>
            <Clock className="card-icon" />
            <span>判定履歴</span>
          </div>
          {mode === 'list' && (
            <button type="button" className="button secondary small" onClick={fetchHistories} disabled={isLoading}>
              <RefreshCw size={15} className={isLoading ? 'spin' : ''} />
              <span>更新</span>
            </button>
          )}
        </div>

        <div className="history-mode-tabs" role="tablist" aria-label="履歴の表示切り替え">
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'list'}
            className={`sort-tab ${mode === 'list' ? 'active' : ''}`}
            onClick={() => setMode('list')}
          >
            <Clock size={14} />
            履歴一覧
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'performance'}
            className={`sort-tab ${mode === 'performance' ? 'active' : ''}`}
            onClick={() => setMode('performance')}
          >
            <Target size={14} />
            答え合わせ
          </button>
        </div>

        {mode === 'performance' ? (
          <PerformancePanel onOpenDetail={(id) => { void openDetail(id); }} />
        ) : (
        <>

        <div className="history-controls">
          <form onSubmit={handleSearch} className="search-box">
            <div className="search-input-wrapper">
              <Search size={18} className="search-icon" />
              <input
                type="text"
                placeholder="銘柄コード・企業名・メモで絞り込み..."
                value={searchSymbol}
                onChange={(e) => setSearchSymbol(e.target.value)}
              />
            </div>
            <button type="submit" className="button small" disabled={isLoading}>
              検索
            </button>
          </form>

          <div className="sort-buttons">
            <button
              type="button"
              className={`sort-tab ${sortBy === 'created_at' ? 'active' : ''}`}
              onClick={() => toggleSort('created_at')}
            >
              <Calendar size={14} />
              分析日時
              {sortBy === 'created_at' && <ArrowUpDown size={12} className={sortOrder} />}
            </button>
            <button
              type="button"
              className={`sort-tab ${sortBy === 'symbol' ? 'active' : ''}`}
              onClick={() => toggleSort('symbol')}
            >
              <Tag size={14} />
              銘柄
              {sortBy === 'symbol' && <ArrowUpDown size={12} className={sortOrder} />}
            </button>
            <button
              type="button"
              className={`sort-tab ${compareMode ? 'active' : ''}`}
              aria-pressed={compareMode}
              onClick={() => {
                setCompareMode((v) => !v);
                setSelectedIds([]);
              }}
            >
              <Columns3 size={14} />
              比較
            </button>
          </div>
        </div>

        {compareMode && (
          <div className="compare-bar">
            <span>比較する分析を{MAX_COMPARE}件まで選んでください（{selectedIds.length}件選択中）</span>
            <button
              type="button"
              className="button small"
              disabled={selectedIds.length < 2 || isComparing}
              onClick={() => { void startCompare(); }}
            >
              {isComparing ? '読み込み中...' : '比較する'}
            </button>
          </div>
        )}

        {compareEntries && (
          <StockCompare entries={compareEntries} onClose={() => setCompareEntries(null)} />
        )}

        {tagFilter && (
          <div className="tag-filter-row">
            <span className="tag tag-filter">
              タグ: #{tagFilter}
              <button type="button" className="tag-filter-clear" onClick={() => setTagFilter(null)} aria-label="タグの絞り込みを解除">
                <X size={12} />
              </button>
            </span>
          </div>
        )}

        {timelineTarget && (
          <ScoreTimeline target={timelineTarget} onClose={() => setTimelineTarget(null)} />
        )}

        <div className="history-list">
          {isLoading && histories.length === 0 ? (
            <div className="empty-state">
              <div className="spinner" />
              <p>履歴を読み込み中...</p>
            </div>
          ) : error ? (
            <div className="alert-box danger">
              <AlertCircle size={16} />
              <span>{error}</span>
            </div>
          ) : histories.length === 0 ? (
            <div className="empty-state">
              <BarChart3 size={48} style={{ opacity: 0.3, marginBottom: '0.5rem' }} />
              <p>
                履歴がありません。
                <br />
                分析を実行して結果を保存しましょう。
              </p>
            </div>
          ) : (
            histories.map((item) => {
              const signalMeta = getSignalMeta(item.signal);
              const pct = item.total_score != null && item.max_score > 0
                ? Math.round((item.total_score / item.max_score) * 100)
                : null;
              return (
                <div
                  key={item.id}
                  className={`history-item glass-panel hover-effect ${openingId === item.id ? 'is-opening' : ''} ${selectedIds.includes(item.id) ? 'is-selected' : ''}`}
                  aria-busy={openingId === item.id}
                  onClick={() => {
                    if (compareMode) toggleSelected(item.id);
                    else void openDetail(item.id);
                  }}
                >
                  {compareMode && (
                    <input
                      type="checkbox"
                      className="compare-checkbox"
                      checked={selectedIds.includes(item.id)}
                      onChange={() => toggleSelected(item.id)}
                      onClick={(e) => e.stopPropagation()}
                      aria-label={`${item.symbol} を比較対象にする`}
                    />
                  )}
                  <div className="history-item-main">
                    <div className="history-item-info">
                      <div className="history-item-top">
                        <div className="history-symbol-row">
                          <span className="history-symbol">{item.symbol}</span>
                          {item.symbol_name && (
                            <span className="history-company-name">{item.symbol_name}</span>
                          )}
                        </div>
                        <span className="history-date">{formatDate(item.created_at)}</span>
                      </div>
                      <div className="history-item-details">
                        <span className="tag">
                          {item.trade_style === 'long_hold' ? '長期保有' : item.trade_style === 'day' ? 'デイトレ' : 'スイング'}
                        </span>
                        <span className="tag">{item.analysis_mode}</span>
                        {item.tags?.map((t) => (
                          <button
                            key={t}
                            type="button"
                            className="tag tag-chip"
                            onClick={(e) => {
                              e.stopPropagation();
                              setTagFilter(t);
                            }}
                            title={`#${t} で絞り込む`}
                          >
                            #{t}
                          </button>
                        ))}
                      </div>
                      {item.note && <p className="history-note">{item.note}</p>}
                    </div>

                    <div className="history-item-result">
                      <div className="history-signal" style={{ color: signalMeta.color }}>
                        {item.signal}
                      </div>
                      {pct !== null && (
                        <div className="history-score">{pct} / 100点</div>
                      )}
                    </div>
                  </div>

                  <div className="history-actions">
                    <button
                      type="button"
                      className={`button secondary icon-only timeline-button ${item.note || item.tags?.length ? 'has-note' : ''}`}
                      onClick={(e) => {
                        e.stopPropagation();
                        setEditing(item);
                      }}
                      title="メモ・タグを編集"
                      aria-label={`${item.symbol} のメモ・タグを編集`}
                    >
                      <NotebookPen size={16} />
                    </button>
                    <button
                      type="button"
                      className="button secondary icon-only timeline-button"
                      onClick={(e) => {
                        e.stopPropagation();
                        setTimelineTarget({
                          symbol: item.symbol,
                          symbolName: item.symbol_name,
                          tradeStyle: item.trade_style,
                        });
                      }}
                      title="スコア推移を見る"
                      aria-label={`${item.symbol} のスコア推移を見る`}
                    >
                      <ChartLine size={16} />
                    </button>
                    <button
                      type="button"
                      className="button secondary icon-only delete-button"
                      onClick={(e) => {
                        e.stopPropagation();
                        setPendingDeleteId(item.id);
                      }}
                      disabled={isDeleting === item.id}
                      title="削除"
                    >
                      {isDeleting === item.id ? <RefreshCw size={16} className="spin" /> : <Trash2 size={16} />}
                    </button>
                    {openingId === item.id ? (
                      <RefreshCw size={18} className="spin history-arrow" />
                    ) : (
                      <ChevronRight size={20} className="history-arrow" />
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>
        </>
        )}
      </div>
    </div>
  );
};
