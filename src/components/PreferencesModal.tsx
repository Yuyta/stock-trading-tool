import { useEffect, useState } from 'react';
import { SlidersHorizontal, X } from 'lucide-react';
import { LayerWeights, TradeStyle, UserPreferences } from '../types';
import { STYLE_INFO } from '../constants/glossary';
import { LAYER_LABELS } from '../utils/myScore';

interface PreferencesModalProps {
  preferences: UserPreferences;
  isBusy?: boolean;
  onSave: (prefs: UserPreferences) => void;
  onCancel: () => void;
}

const STYLES: TradeStyle[] = ['long_hold', 'swing', 'day'];

/** マイスコアの重み・閾値と、既定の投資スタイルの設定 */
export function PreferencesModal({ preferences, isBusy = false, onSave, onCancel }: PreferencesModalProps) {
  const [draft, setDraft] = useState<UserPreferences>(preferences);

  useEffect(() => {
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !isBusy) onCancel();
    };
    window.addEventListener('keydown', handleEsc);
    return () => window.removeEventListener('keydown', handleEsc);
  }, [isBusy, onCancel]);

  const setWeight = (key: keyof LayerWeights, value: number) =>
    setDraft((d) => ({ ...d, layer_weights: { ...d.layer_weights, [key]: value } }));
  const allZero = Object.values(draft.layer_weights).every((w) => w === 0);

  return (
    <div className="modal-overlay" onClick={() => !isBusy && onCancel()}>
      <div className="modal-panel glass-panel animate-slide-in" role="dialog" aria-label="マイスコア設定" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
            <SlidersHorizontal size={20} style={{ color: 'var(--accent-primary)' }} />
            <span>マイスコア設定</span>
          </div>
          <button type="button" className="icon-btn" onClick={onCancel} disabled={isBusy} aria-label="閉じる">
            <X size={20} />
          </button>
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!allZero) onSave(draft);
          }}
        >
          <div className="modal-body prefs-form">
            <label className="prefs-toggle">
              <input
                type="checkbox"
                checked={draft.my_score_enabled}
                onChange={(e) => setDraft((d) => ({ ...d, my_score_enabled: e.target.checked }))}
              />
              <span>マイスコアを表示する</span>
            </label>
            <p className="perf-sub">
              各レイヤーのスコアに自分の重みを掛けて 0〜100 点に換算します。公式の判定は変わりません。
              答え合わせでは「マイスコアが基準以上なら買い」とみなした成績も表示します。
            </p>

            <fieldset className="prefs-weights" disabled={!draft.my_score_enabled}>
              <legend className="input-label">レイヤーの重み（0 で無視）</legend>
              {(Object.keys(LAYER_LABELS) as (keyof LayerWeights)[]).map((key) => (
                <label key={key} className="prefs-weight-row">
                  <span>{LAYER_LABELS[key]}</span>
                  <input
                    type="range"
                    min={0}
                    max={3}
                    step={0.5}
                    value={draft.layer_weights[key]}
                    onChange={(e) => setWeight(key, Number(e.target.value))}
                    aria-label={`${LAYER_LABELS[key]}の重み`}
                  />
                  <span className="prefs-weight-value">×{draft.layer_weights[key].toFixed(1)}</span>
                </label>
              ))}
              <label className="prefs-weight-row">
                <span>買いとみなす基準</span>
                <input
                  type="range"
                  min={0}
                  max={100}
                  step={5}
                  value={draft.buy_threshold}
                  onChange={(e) => setDraft((d) => ({ ...d, buy_threshold: Number(e.target.value) }))}
                  aria-label="買いとみなす基準"
                />
                <span className="prefs-weight-value">{draft.buy_threshold}点以上</span>
              </label>
              {allZero && <div className="note-error">少なくとも1つのレイヤーに重みを付けてください</div>}
            </fieldset>

            <label className="input-label" htmlFor="prefs-style">ログイン時の既定の投資スタイル</label>
            <select
              id="prefs-style"
              className="input"
              value={draft.default_trade_style ?? ''}
              onChange={(e) => setDraft((d) => ({ ...d, default_trade_style: (e.target.value || null) as TradeStyle | null }))}
            >
              <option value="">指定しない</option>
              {STYLES.map((s) => <option key={s} value={s}>{STYLE_INFO[s].label}</option>)}
            </select>
          </div>
          <div className="modal-footer">
            <button type="button" className="button secondary" onClick={onCancel} disabled={isBusy}>キャンセル</button>
            <button type="submit" className="button" disabled={isBusy || allZero}>{isBusy ? '保存中...' : '保存する'}</button>
          </div>
        </form>
      </div>
    </div>
  );
}
