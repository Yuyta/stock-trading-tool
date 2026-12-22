import { useState, useEffect, useRef, useCallback } from 'react';
import { BarChart3, AlertCircle, Eye } from 'lucide-react';
import { AnalysisResult, AppSettings, AppView, HistoryComparison, TradeStyle, UserPreferences } from './types';
import { analyzeSymbol, defaultTimeframe, saveAnalysisHistory } from './api/analysis';
import { DEFAULT_PREFERENCES } from './utils/myScore';
import { PreferencesModal } from './components/PreferencesModal';
import { MyScoreBadge } from './components/MyScoreBadge';
import { SettingsModal } from './SettingsModal';
import { useAuth } from './AuthContext';
import { AuthModal } from './AuthModal';
import { SecurityModal } from './security/SecurityModal';
import { ReauthContext, isReauthCancelled } from './hooks/useReauth';
import { useReauthController } from './hooks/useReauthController';
import { History } from './History';
import { Watchlist } from './Watchlist';
import { Portfolio } from './Portfolio';
import { apiFetch, isUnauthorized } from './api/client';
import { Header } from './components/Header';
import { SearchSection } from './components/SearchSection';
import { SummaryCard } from './components/SummaryCard';
import { ConfirmModal } from './components/ConfirmModal';
import { ToastContainer, ToastMessage } from './components/Toast';
import { PriceChart } from './components/PriceChart';
import { LayerBreakdown } from './components/LayerBreakdown';
import { ComparisonCard } from './components/ComparisonCard';
import { formatSignedPct } from './utils/shareReport';
import './App.css';

const SETTINGS_KEY = 'stock_analyzer_settings';

const defaultSettings: AppSettings = { jquantsApiKey: '', geminiApiKey: '' };

/** 保存済みの設定から今使う項目だけを読む。廃止された J-Quants V1 のトークンは引き継がない。 */
function parseSettings(raw: string): AppSettings {
  const saved = JSON.parse(raw) as Partial<AppSettings>;
  return {
    jquantsApiKey: saved.jquantsApiKey ?? '',
    geminiApiKey: saved.geminiApiKey ?? '',
    persistInLocalStorage: Boolean(saved.persistInLocalStorage),
  };
}

function loadSettings(): AppSettings {
  try {
    const sessionRaw = sessionStorage.getItem(SETTINGS_KEY);
    const savedRaw = sessionRaw ?? localStorage.getItem(SETTINGS_KEY);
    if (!savedRaw) return defaultSettings;
    const saved = parseSettings(savedRaw);
    if (sessionRaw) saved.persistInLocalStorage = false;
    // 旧版の保存内容を今の形に書き直す（常に localStorage に保存していた版からの移行と、廃止した項目の消去）
    saveSettings(saved);
    return saved;
  } catch {
    return defaultSettings;
  }
}

function saveSettings(s: AppSettings) {
  if (s.persistInLocalStorage) {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(s));
    sessionStorage.removeItem(SETTINGS_KEY);
  } else {
    sessionStorage.setItem(SETTINGS_KEY, JSON.stringify({ ...s, persistInLocalStorage: false }));
    localStorage.removeItem(SETTINGS_KEY);
  }
}

export default function App() {
  const [symbol, setSymbol] = useState('');
  const [timeframe, setTimeframe] = useState('1d');
  const [tradeStyle, setTradeStyle] = useState<TradeStyle>('long_hold');
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [result, setResult] = useState<AnalysisResult | null>(null);
  // 同じ銘柄・同じ投資スタイルの前回分析との差分（ログイン時のみ）
  const [comparison, setComparison] = useState<HistoryComparison | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showSettings, setShowSettings] = useState(false);
  const [settings, setSettings] = useState<AppSettings>(loadSettings);
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);
  const [isSharing, setIsSharing] = useState(false);
  const [showAuth, setShowAuth] = useState(false);
  const [showSecurity, setShowSecurity] = useState(false);
  const { user, logout, setUser } = useAuth();
  const { runWithReauth, modal: reauthModal } = useReauthController();
  const [view, setView] = useState<AppView>('home');
  const [preferences, setPreferences] = useState<UserPreferences>(DEFAULT_PREFERENCES);
  const [showPreferences, setShowPreferences] = useState(false);
  const [isSavingPreferences, setIsSavingPreferences] = useState(false);
  // 既定の投資スタイルはログインしたユーザーごとに1回だけ適用する（その後の手動変更を上書きしない）
  const appliedDefaultStyleFor = useRef<string | null>(null);
  const [isMenuOpen, setIsMenuOpen] = useState(false);
  const [showWithdrawConfirm, setShowWithdrawConfirm] = useState(false);
  const [isWithdrawing, setIsWithdrawing] = useState(false);
  const [toasts, setToasts] = useState<ToastMessage[]>([]);
  const toastId = useRef(0);
  const dismissToast = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);
  const notify = (type: ToastMessage['type'], text: string) => {
    const id = ++toastId.current;
    setToasts((current) => [...current, { id, type, text }].slice(-4));
  };

  useEffect(() => {
    // 本番 (Render 無料枠) はコールドスタートで初回接続に失敗し得るため、オフライン時は定期的に再確認する
    let cancelled = false;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    const checkHealth = () => {
      apiFetch('/api/health')
        .then(() => {
          if (!cancelled) setBackendOnline(true);
        })
        .catch(() => {
          if (cancelled) return;
          setBackendOnline(false);
          retryTimer = setTimeout(checkHealth, 10_000);
        });
    };
    checkHealth();
    return () => {
      cancelled = true;
      if (retryTimer) clearTimeout(retryTimer);
    };
  }, []);

  useEffect(() => {
    if (!user) {
      setPreferences(DEFAULT_PREFERENCES);
      appliedDefaultStyleFor.current = null;
      return;
    }
    let cancelled = false;
    apiFetch<UserPreferences>('/api/preferences')
      .then((prefs) => {
        if (cancelled) return;
        setPreferences(prefs);
        if (prefs.default_trade_style && appliedDefaultStyleFor.current !== user.id) {
          setTradeStyle(prefs.default_trade_style);
          setTimeframe(defaultTimeframe(prefs.default_trade_style));
        }
        appliedDefaultStyleFor.current = user.id;
      })
      .catch(() => {
        // 設定が読めなくても分析はできるので既定値のまま続ける
      });
    return () => {
      cancelled = true;
    };
  }, [user]);

  const savePreferences = async (prefs: UserPreferences) => {
    setIsSavingPreferences(true);
    try {
      const saved = await apiFetch<UserPreferences>('/api/preferences', {
        method: 'PUT',
        requireCsrf: true,
        body: JSON.stringify(prefs),
      });
      setPreferences(saved);
      setShowPreferences(false);
      notify('success', 'マイスコア設定を保存しました。');
    } catch (e) {
      if (isUnauthorized(e)) {
        setUser(null);
        notify('error', 'ログイン情報を確認できませんでした。もう一度ログインしてください。');
        return;
      }
      notify('error', e instanceof Error ? e.message : '設定を保存できませんでした。');
    } finally {
      setIsSavingPreferences(false);
    }
  };

  const handleSaveSettings = (s: AppSettings) => {
    setSettings(s);
    saveSettings(s);
  };

  const handleAnalyze = async (overrideSymbol?: string) => {
    const currentSymbol = overrideSymbol || symbol;

    if (!currentSymbol.trim()) return;
    setIsAnalyzing(true);
    setResult(null);
    setComparison(null);
    setError(null);
    try {
      const data = await analyzeSymbol({ symbol: currentSymbol, timeframe, tradeStyle, settings });
      setResult(data);
      setSymbol(data.symbol); // 正しいシンボル（例: 7867）に更新

      // ログイン中なら履歴を保存
      if (user) {
        try {
          const saved = await saveAnalysisHistory(data);
          setComparison(saved.comparison ?? null);
        } catch (saveErr) {
          console.error('Failed to save history:', saveErr);
          if (isUnauthorized(saveErr)) {
            setUser(null);
            notify('error', 'ログイン情報を確認できなかったため、履歴に保存できませんでした。もう一度ログインしてください。');
          } else {
            notify('error', '分析結果を履歴に保存できませんでした。');
          }
        }
      }
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : '通信エラー');
    } finally {
      setIsAnalyzing(false);
    }
  };

  /** 履歴・ウォッチリストから選んだ結果を分析画面に表示する */
  const showResult = (res: AnalysisResult, previousComparison: HistoryComparison | null) => {
    setResult(res);
    setComparison(previousComparison);
    setError(null);
    setView('home');
    // スムーズに結果パネルへスクロール
    setTimeout(() => {
      const resultsPanel = document.querySelector('.result-panel');
      resultsPanel?.scrollIntoView({ behavior: 'smooth' });
    }, 100);
  };

  /** 保有銘柄などから選んだ銘柄を、今の投資スタイルで分析する */
  const analyzeFromList = (target: string) => {
    setView('home');
    setSymbol(target);
    void handleAnalyze(target);
  };

  const addToWatchlist = async () => {
    if (!result) return;
    try {
      await apiFetch('/api/watchlist', {
        method: 'POST',
        requireCsrf: true,
        body: JSON.stringify({ symbol: result.symbol, symbol_name: result.symbol_name }),
      });
      notify('success', `${result.symbol} をウォッチリストに追加しました。`);
    } catch (e) {
      if (isUnauthorized(e)) {
        setUser(null);
        notify('error', 'ログイン情報を確認できませんでした。もう一度ログインしてください。');
        return;
      }
      notify('error', e instanceof Error ? e.message : 'ウォッチリストに追加できませんでした。');
    }
  };

  const copyToClipboard = async (text: string) => {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }

    // Fallback for non-secure contexts (HTTP) or browsers missing Clipboard API
    const textArea = document.createElement("textarea");
    textArea.value = text;
    textArea.style.position = "fixed";
    textArea.style.left = "-9999px";
    textArea.style.top = "0";
    document.body.appendChild(textArea);
    textArea.focus();
    textArea.select();
    try {
      document.execCommand('copy');
      textArea.remove();
      return true;
    } catch {
      textArea.remove();
      return false;
    }
  };

  const handleWithdraw = async () => {
    setIsWithdrawing(true);
    try {
      // 退会は取り消せないため、直近に本人確認していない場合は本人確認を求める
      await runWithReauth(() =>
        apiFetch('/api/user', {
          method: 'DELETE',
          requireCsrf: true,
        }),
      );
      await logout();
      setIsMenuOpen(false);
      setShowWithdrawConfirm(false);
      notify('success', '退会処理が完了しました。');
    } catch (e) {
      if (isReauthCancelled(e)) return;
      notify('error', e instanceof Error ? e.message : '退会処理に失敗しました。');
    } finally {
      setIsWithdrawing(false);
    }
  };

  const handleShare = async () => {
    if (!result) return;
    setIsSharing(true);

    const now = new Date();
    const dateStr = now.toLocaleString('ja-JP', {
      year: 'numeric', month: '2-digit', day: '2-digit',
      hour: '2-digit', minute: '2-digit'
    });

    const { macro, fundamental, technical, qualitative, accumulation, risk } = result;
    const styleLabelMap: Record<string, string> = {
      long_hold: '長期 (配当・インカム)',
      swing: '中長期 (スイング)',
      day: '短期 (デイトレ)'
    };

    let summaryText = `【TradeAlgo Pro 分析レポート】\n` +
      `発行日時: ${dateStr}\n` +
      `銘柄: ${result.symbol}\n` +
      `トレードスタイル: ${styleLabelMap[result.trade_style] ?? result.trade_style}\n` +
      `判定: ${result.signal}\n` +
      `総合スコア: ${result.total_score}/${result.max_score} (${result.analysis_mode})\n` +
      `========================\n\n` +
      `■ 1. マクロ環境 (判定: ${macro.passed ? '正常' : '警戒'})\n` +
      `・VIX: ${macro.vix ?? '—'} (${macro.vix_mode})\n` +
      `・米10年債: ${macro.us10y ?? '—'}%\n` +
      `・ドル円騰落(20日): ${formatSignedPct(macro.usdjpy_change_20d)}\n` +
      `・原油σ: ${macro.oil_sigma ?? '—'} / 金σ: ${macro.gold_sigma ?? '—'}\n` +
      `${macro.nasdaq_below_ma75 ? '⚠️ NASDAQ 75日線下\n' : ''}` +
      `${macro.market_below_ma75 ? '⚠️ 市場 75日線下\n' : ''}` +
      `${macro.commodity_alert ? '⚠️ コモディティ急騰警報\n' : ''}` +
      `${macro.strong_sectors?.length ? `🔥 流入: ${macro.strong_sectors.join(', ')}\n` : ''}` +
      `${macro.weak_sectors?.length ? `❄️ 流出: ${macro.weak_sectors.join(', ')}\n` : ''}` +
      `${macro.block_reason ? `理由: ${macro.block_reason}\n` : ''}\n`;

    if (fundamental) {
      summaryText += `■ 2. ファンダメンタル (スコア: ${fundamental.sub_total}/${fundamental.max_score})\n` +
        `・PER: ${fundamental.per ?? '—'}倍 / PBR: ${fundamental.pbr ?? '—'}倍\n` +
        `・ROE: ${fundamental.roe ?? '—'}% / 営業利益成長: ${fundamental.op_income_growth_avg ?? '—'}%\n` +
        `・根拠:\n ${fundamental.reasons.map(r => `  - ${r}`).join('\n')}\n` +
        `  (ソース: ${fundamental.data_source})\n\n`;
    }

    if (technical) {
      summaryText += `■ 3. テクニカル (スコア: ${technical.score}/${technical.max_score})\n` +
        `・現在値: ${technical.current_price?.toLocaleString() ?? '—'} / RSI(14): ${technical.rsi ?? '—'}\n` +
        `・MACD: ${technical.macd ?? '—'} (Sig: ${technical.macd_signal ?? '—'})\n` +
        `・VWAP: ${technical.vwap?.toLocaleString() ?? '—'} / 出来高比: ${technical.volume_ratio ?? '—'}x\n` +
        `・ボリンジャー: ${technical.bollinger_lower?.toLocaleString() ?? '—'} - ${technical.bollinger_upper?.toLocaleString() ?? '—'}\n` +
        `・EMA: ${result.trade_style === 'day' ? `[9] ${technical.ema9?.toLocaleString() ?? '—'} [20] ${technical.ema20?.toLocaleString() ?? '—'} [50] ${technical.ema50?.toLocaleString() ?? '—'}` :
          result.trade_style === 'swing' ? `[20] ${technical.ema20?.toLocaleString() ?? '—'} [50] ${technical.ema50?.toLocaleString() ?? '—'} [200] ${technical.ema200?.toLocaleString() ?? '—'}` :
            `[200] ${technical.ema200?.toLocaleString() ?? '—'}`
        }\n` +
        `・根拠:\n ${technical.reasons.map(r => `  - ${r}`).join('\n')}\n\n`;
    }

    if (qualitative) {
      summaryText += `■ 4. 定性・ニュース (スコア: ${qualitative.score}/${qualitative.max_score})\n` +
        `・根拠:\n ${qualitative.reasons.map(r => `  - ${r}`).join('\n')}\n` +
        `  (ソース: ${qualitative.data_source})\n\n`;
    }

    if (accumulation) {
      summaryText += `■ 5. 先回り検知 (期待値スコア: ${accumulation.score}/${accumulation.max_score})\n` +
        `・確信度: ${accumulation.confidence ?? '—'}%\n` +
        `${accumulation.signal_label ? `・レベル: ${accumulation.signal_label}\n` : ''}` +
        `・発火条件: ${accumulation.triggered_conditions.join(', ') || 'なし'}\n` +
        `${accumulation.stopped ? `⚠️ 除外理由: ${accumulation.stoppers.join(', ')}\n` : ''}` +
        `・根拠:\n ${accumulation.reasons.map(r => `  - ${r}`).join('\n')}\n\n`;
    }

    if (risk) {
      summaryText += `■ ⚖️ リスク管理\n` +
        `・流動性: ${risk.liquidity_ok ? '✅ 問題なし' : '❌ 要注意'}\n` +
        `${(risk.expected_ranges ?? []).map(r => `・予想レンジ(${r.horizon_days}営業日後・約${r.confidence_pct}%): ${r.low.toLocaleString()}〜${r.high.toLocaleString()}\n`).join('')}` +
        `${risk.trailing_stop_base ? `・${risk.trailing_stop_base_label}: ${risk.trailing_stop_base.toLocaleString()}\n` : ''}` +
        `${risk.trailing_stop_high ? `・${risk.trailing_stop_high_label}: ${risk.trailing_stop_high.toLocaleString()}\n` : ''}` +
        `${risk.warnings?.length ? `⚠️ 警告:\n ${risk.warnings.map(w => `  - ${w}`).join('\n')}\n` : ''}\n`;
    }

    if (result.income) {
      const inc = result.income;
      summaryText += `■ 💰 配当・インカム (スコア: ${inc.score}/${inc.max_score})\n` +
        `・利回り: ${inc.dividend_yield ?? '—'}% / 5年平均: ${inc.five_year_avg_yield ?? '—'}%\n` +
        `・配当性向: ${inc.payout_ratio ?? '—'}%\n` +
        `・グレアム指数: ${inc.graham_number ?? '—'}\n` +
        `・根拠:\n ${inc.reasons.map(r => `  - ${r}`).join('\n')}\n\n`;
    }

    summaryText += `----------\n#株 #テクニカル分析 #TradeAlgoPro`;

    const shareData: ShareData = {
      title: `TradeAlgo Pro: ${result.symbol} 判定`,
      text: summaryText,
    };

    try {
      if (navigator.share) {
        // --- Navigator Share (Text Only) ---
        await navigator.share(shareData);
      } else {
        throw new Error('Web Share API not supported');
      }
    } catch (err) {
      if ((err as Error).name !== 'AbortError') {
        console.warn('Navigator Share failed, trying Clipboard copy', err);
        const copied = await copyToClipboard(summaryText);
        if (copied) {
          notify('success', '分析レポートをクリップボードにコピーしました。');
        } else {
          notify('error', '共有に失敗しました。');
        }
      }
    } finally {
      setIsSharing(false);
    }
  };

  const currency = result?.symbol.toUpperCase().endsWith('.T') ? 'JPY' : 'USD';
  const formatPrice = (value: number) => new Intl.NumberFormat('ja-JP', {
    style: 'currency',
    currency,
    maximumFractionDigits: currency === 'JPY' ? 0 : 2,
  }).format(value);

  return (
    <ReauthContext.Provider value={runWithReauth}>
      <div className="app-container">
        {showSettings && (
          <SettingsModal
            settings={settings}
            onSave={handleSaveSettings}
            onClose={() => setShowSettings(false)}
          />
        )}

        {showAuth && (
          <AuthModal onClose={() => setShowAuth(false)} onSuccessMessage={(message) => notify('success', message)} />
        )}

        {showPreferences && user && (
          <PreferencesModal
            preferences={preferences}
            isBusy={isSavingPreferences}
            onSave={(prefs) => { void savePreferences(prefs); }}
            onCancel={() => setShowPreferences(false)}
          />
        )}

        {showSecurity && user && (
          <SecurityModal onClose={() => setShowSecurity(false)} onNotify={notify} />
        )}

        {showWithdrawConfirm && (
          <ConfirmModal
            title="退会しますか？"
            message="退会するとアカウントと保存済みの分析履歴が削除され、この操作は取り消せません。"
            confirmLabel="退会する"
            danger
            isBusy={isWithdrawing}
            onConfirm={() => { void handleWithdraw(); }}
            onCancel={() => setShowWithdrawConfirm(false)}
          />
        )}

        <ToastContainer toasts={toasts} onDismiss={dismissToast} />

        <Header
          backendOnline={backendOnline}
          settings={settings}
          user={user}
          view={view}
          isMenuOpen={isMenuOpen}
          onToggleMenu={() => setIsMenuOpen((open) => !open)}
          onCloseMenu={() => setIsMenuOpen(false)}
          onNavigate={setView}
          onOpenAuth={() => setShowAuth(true)}
          onOpenSettings={() => setShowSettings(true)}
          onOpenSecurity={() => setShowSecurity(true)}
          onOpenPreferences={() => setShowPreferences(true)}
          onLogout={() => { void logout(); }}
          onRequestWithdraw={() => setShowWithdrawConfirm(true)}
        />

        <main className="main-content">
          {view === 'history' ? (
            <History onBack={() => setView('home')} onSelectDetail={showResult} onNotify={notify} />
          ) : view === 'watchlist' ? (
            <Watchlist settings={settings} onBack={() => setView('home')} onOpenResult={showResult} onNotify={notify} />
          ) : view === 'portfolio' ? (
            <Portfolio onBack={() => setView('home')} onAnalyzeSymbol={analyzeFromList} onNotify={notify} />
          ) : (
            <>
              <div>
                <SearchSection
                  symbol={symbol}
                  tradeStyle={tradeStyle}
                  timeframe={timeframe}
                  isAnalyzing={isAnalyzing}
                  backendOnline={backendOnline}
                  onChangeSymbol={setSymbol}
                  onChangeStyle={(style) => {
                    setTradeStyle(style);
                    setTimeframe(style === 'day' ? '5m' : '1d');
                  }}
                  onChangeTimeframe={setTimeframe}
                  onAnalyze={handleAnalyze}
                />
                <PriceChart result={result} />
              </div>

              {/* Right column: Results */}
              <div className="card glass-panel result-panel">
                <div className="card-header" style={{ justifyContent: 'space-between' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
                    <AlertCircle className="card-icon" />
                    <span>AI 判定結果</span>
                  </div>
                  {user && result && !isAnalyzing && (
                    <button type="button" className="button secondary small" onClick={() => { void addToWatchlist(); }}>
                      <Eye size={15} />
                      <span>ウォッチリストに追加</span>
                    </button>
                  )}
                </div>

                {!result && !isAnalyzing && !error && (
                  <div className="empty-state">
                    <BarChart3 size={48} style={{ opacity: 0.3, marginBottom: '1rem' }} />
                    <p>銘柄を入力して<br />「自動判定を開始」をクリック</p>
                  </div>
                )}

                {isAnalyzing && (
                  <div className="empty-state">
                    <div className="spinner" style={{ marginBottom: '1rem' }} />
                    <p>三層分析を実行中...</p>
                    <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>マクロ → ファンダメンタル → テクニカル</p>
                  </div>
                )}

                {error && (
                  <div className="alert-box danger">
                    <AlertCircle size={16} />
                    <span>{error}</span>
                  </div>
                )}

                {result && !isAnalyzing && (
                  <div className="result-body animate-slide-in">
                    <SummaryCard result={result} isSharing={isSharing} onShare={() => { void handleShare(); }} />

                    {user && preferences.my_score_enabled && (
                      <MyScoreBadge result={result} preferences={preferences} onEdit={() => setShowPreferences(true)} />
                    )}

                    {comparison && <ComparisonCard comparison={comparison} formatPrice={formatPrice} />}

                    {result.error && (
                      <div className="alert-box warning">
                        <AlertCircle size={14} />
                        <span>{result.error}</span>
                      </div>
                    )}

                    <LayerBreakdown result={result} formatPrice={formatPrice} />
                  </div>
                )}
              </div>
            </>
          )}
        </main>
        <footer className="app-disclaimer">
          本アプリの分析結果は情報提供を目的とした参考情報であり、特定の金融商品の売買を推奨する投資助言ではありません。
          投資判断はご自身の責任で行ってください。
        </footer>
        {reauthModal}
      </div>
    </ReauthContext.Provider>
  );
}
