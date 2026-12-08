import { useState, useEffect, useRef } from 'react';
import { Search, PlayCircle, RefreshCw, AlertCircle, X, Compass } from 'lucide-react';
import { apiFetch } from '../api/client';
import { QUICK_TICKERS, STYLE_INFO } from '../constants/glossary';
import { SearchResult, TradeStyle } from '../types';

interface SearchSectionProps {
  symbol: string;
  tradeStyle: TradeStyle;
  timeframe: string;
  isAnalyzing: boolean;
  backendOnline: boolean | null;
  onChangeSymbol: (val: string) => void;
  onChangeStyle: (style: TradeStyle) => void;
  onChangeTimeframe: (tf: string) => void;
  onAnalyze: (overrideSymbol?: string) => void;
}

export function SearchSection({
  symbol,
  tradeStyle,
  timeframe,
  isAnalyzing,
  backendOnline,
  onChangeSymbol,
  onChangeStyle,
  onChangeTimeframe,
  onAnalyze,
}: SearchSectionProps) {
  const [searchResults, setSearchResults] = useState<SearchResult[]>([]);
  const [showDropdown, setShowDropdown] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const dropdownRef = useRef<HTMLDivElement>(null);
  const justSelectedRef = useRef(false);

  useEffect(() => {
    if (justSelectedRef.current) {
      justSelectedRef.current = false;
      return;
    }

    const timer = setTimeout(async () => {
      if (symbol.trim().length >= 2) {
        try {
          const data = await apiFetch<{ results: SearchResult[] }>(
            `/api/search?q=${encodeURIComponent(symbol.trim())}`,
          );
          setSearchResults(data.results || []);
          setShowDropdown((data.results || []).length > 0);
          setActiveIndex(-1);
        } catch {
          // 検索失敗時は候補のみクリア
        }
      } else {
        setSearchResults([]);
        setShowDropdown(false);
      }
    }, 350);

    return () => clearTimeout(timer);
  }, [symbol]);

  useEffect(() => {
    const handleOutside = (e: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setShowDropdown(false);
      }
    };
    document.addEventListener('mousedown', handleOutside);
    return () => document.removeEventListener('mousedown', handleOutside);
  }, []);

  const selectCandidate = (item: SearchResult) => {
    if (item.symbol === 'NOTICE') return;
    justSelectedRef.current = true;
    onChangeSymbol(item.symbol);
    setSearchResults([]);
    setShowDropdown(false);
    setActiveIndex(-1);
  };

  const handleSubmit = () => {
    const isTickerLike = /^[\w\d.-]+$/i.test(symbol.trim());
    if (!isTickerLike && searchResults.length > 0 && searchResults[0].symbol !== 'NOTICE') {
      const resolved = searchResults[0].symbol;
      justSelectedRef.current = true;
      onChangeSymbol(resolved);
      setSearchResults([]);
      setShowDropdown(false);
      onAnalyze(resolved);
      return;
    }
    setShowDropdown(false);
    onAnalyze();
  };

  const isIntraday = ['1m', '5m', '15m', '1h'].includes(timeframe);
  const hasStyleTimeframeWarning =
    (tradeStyle !== 'day' && isIntraday) ||
    (tradeStyle === 'day' && ['1d', '1wk'].includes(timeframe));

  return (
    <section className="card glass-panel search-hero animate-slide-in">
      {/* トレードスタイル選択タブ */}
      <div className="style-selector-row">
        <div className="style-tabs" role="tablist" aria-label="投資スタイル選択">
          {(Object.keys(STYLE_INFO) as TradeStyle[]).map((styleKey) => (
            <button
              key={styleKey}
              type="button"
              role="tab"
              aria-selected={tradeStyle === styleKey}
              className={`style-tab ${tradeStyle === styleKey ? 'active' : ''}`}
              onClick={() => onChangeStyle(styleKey)}
            >
              {STYLE_INFO[styleKey].label}
            </button>
          ))}
        </div>
        <p className="style-guide-text">
          <Compass size={14} />
          <span>{STYLE_INFO[tradeStyle].description}</span>
        </p>
      </div>

      {/* 検索・時間軸・実行バー */}
      <div className="search-controls-row">
        <div className="input-group search-autocomplete-container" ref={dropdownRef} style={{ flex: 2 }}>
          <label className="input-label" htmlFor="symbol-input">
            銘柄コード / 企業名（英語）
          </label>
          <div className="symbol-input-box">
            <Search size={17} className="symbol-input-icon" />
            <input
              id="symbol-input"
              type="text"
              className="input symbol-input-field"
              value={symbol}
              onChange={(e) => onChangeSymbol(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'ArrowDown' && showDropdown) {
                  e.preventDefault();
                  setActiveIndex((prev) => Math.min(searchResults.length - 1, prev + 1));
                } else if (e.key === 'ArrowUp' && showDropdown) {
                  e.preventDefault();
                  setActiveIndex((prev) => Math.max(-1, prev - 1));
                } else if (e.key === 'Enter') {
                  e.preventDefault();
                  if (showDropdown && activeIndex >= 0 && searchResults[activeIndex]) {
                    const picked = searchResults[activeIndex];
                    if (picked.symbol !== 'NOTICE') {
                      selectCandidate(picked);
                      onAnalyze(picked.symbol);
                      return;
                    }
                  }
                  handleSubmit();
                } else if (e.key === 'Escape') {
                  setShowDropdown(false);
                }
              }}
              onFocus={() => {
                if (!justSelectedRef.current && searchResults.length > 0) {
                  setShowDropdown(true);
                }
              }}
              placeholder="例: 7203, Sony, AAPL, NVDA"
              autoComplete="off"
            />
            {symbol && (
              <button
                type="button"
                className="symbol-clear-btn"
                onClick={() => {
                  onChangeSymbol('');
                  setSearchResults([]);
                  setShowDropdown(false);
                }}
                aria-label="入力をクリア"
              >
                <X size={15} />
              </button>
            )}
          </div>

          {showDropdown && (
            <div className="search-dropdown glass-panel">
              {searchResults.map((res, i) => (
                <div
                  key={`${res.symbol}-${i}`}
                  className={`search-item ${res.symbol === 'NOTICE' ? 'search-hint' : ''} ${i === activeIndex ? 'highlighted' : ''}`}
                  onClick={() => selectCandidate(res)}
                >
                  <div className="search-item-primary">
                    <span className="search-item-symbol">{res.symbol}</span>
                    <span className="search-item-name">{res.name}</span>
                  </div>
                  <div className="search-item-secondary">
                    <span className="search-item-exchange">{res.exchange}</span>
                    {res.type && <span className="search-item-type">{res.type}</span>}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="input-group" style={{ minWidth: '140px' }}>
          <label className="input-label" htmlFor="timeframe-select">
            時間軸
          </label>
          <select
            id="timeframe-select"
            className="input"
            value={timeframe}
            onChange={(e) => onChangeTimeframe(e.target.value)}
          >
            <option value="1m">1分足</option>
            <option value="5m">5分足</option>
            <option value="15m">15分足</option>
            <option value="1h">1時間足</option>
            <option value="1d">日足（推奨）</option>
            <option value="1wk">週足</option>
          </select>
        </div>

        <div className="analyze-btn-wrap">
          <button
            type="button"
            className="button analyze-btn"
            onClick={handleSubmit}
            disabled={isAnalyzing || !symbol.trim() || backendOnline === false}
          >
            {isAnalyzing ? (
              <>
                <RefreshCw size={18} className="spin" />
                <span>分析中...</span>
              </>
            ) : (
              <>
                <PlayCircle size={18} />
                <span>自動判定を開始</span>
              </>
            )}
          </button>
        </div>
      </div>

      {/* 人気銘柄クイックチップ */}
      <div className="quick-tickers-row">
        <span className="quick-tickers-label">お試し銘柄:</span>
        {QUICK_TICKERS.map((item) => (
          <button
            key={item.symbol}
            type="button"
            className="quick-chip"
            onClick={() => {
              justSelectedRef.current = true;
              onChangeSymbol(item.symbol);
              setShowDropdown(false);
            }}
          >
            {item.label}
          </button>
        ))}
      </div>

      {hasStyleTimeframeWarning && (
        <div className="alert-box warning">
          <AlertCircle size={16} />
          <span>
            {tradeStyle === 'day'
              ? 'デイトレでは「5分足」などの短い時間軸をおすすめします。日足・週足は短期の値動きを反映しません。'
              : '長期・スイングでは「日足」または「週足」での分析をおすすめします。分足では長期トレンドを十分に評価できません。'}
          </span>
        </div>
      )}

      {backendOnline === false && (
        <div className="alert-box warning">
          <AlertCircle size={16} />
          <span>
            {import.meta.env.DEV ? (
              <>
                バックエンドAPIに接続できません。<code>backend/</code> で{' '}
                <code>uv run uvicorn main:app --reload</code> を実行してください。
              </>
            ) : (
              'サーバーに接続できません。起動中の可能性があるため、自動で再接続を試みています…'
            )}
          </span>
        </div>
      )}
    </section>
  );
}
