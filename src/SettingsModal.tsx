import { useState, useEffect } from 'react';
import { Settings, X, Key, ExternalLink, ShieldAlert } from 'lucide-react';
import { AppSettings } from './types';

interface Props {
  settings: AppSettings;
  onSave: (s: AppSettings) => void;
  onClose: () => void;
}

export function SettingsModal({ settings, onSave, onClose }: Props) {
  const [local, setLocal] = useState<AppSettings>({ ...settings });

  useEffect(() => {
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleEsc);
    return () => window.removeEventListener('keydown', handleEsc);
  }, [onClose]);

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-panel glass-panel animate-slide-in" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
            <Settings size={20} style={{ color: 'var(--accent-primary)' }} />
            <span>API キー設定</span>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="閉じる">
            <X size={20} />
          </button>
        </div>

        <div className="modal-body">
          <div className="settings-notice">
            <ShieldAlert size={18} style={{ color: 'var(--accent-primary)' }} />
            <span>キーは分析時のみ送信され、サーバーには保存されません。タブを閉じると消去されます。</span>
          </div>

          <div className="input-group">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <span className="input-label">
                <Key size={14} style={{ display: 'inline', marginRight: '6px', verticalAlign: 'middle' }} />
                J-Quants API キー（任意）
              </span>
              <a
                href="https://jpx-jquants.com/"
                target="_blank"
                rel="noopener noreferrer"
                className="settings-link"
              >
                取得する <ExternalLink size={12} />
              </a>
            </div>
            <input
              type="password"
              className="input"
              placeholder="日本株の公式決算データで精度向上"
              value={local.jquantsApiKey}
              onChange={(e) => setLocal({ ...local, jquantsApiKey: e.target.value })}
              autoComplete="off"
              aria-label="J-Quants API キー"
            />
            <small className="input-hint">
              J-Quantsのダッシュボードで発行したV2のAPIキーを入力します。以前のリフレッシュトークンは2026年6月に廃止され、使えません。
            </small>
          </div>

          <div className="input-group">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <span className="input-label">
                <Key size={14} style={{ display: 'inline', marginRight: '6px', verticalAlign: 'middle' }} />
                Google Gemini API キー（任意）
              </span>
              <a
                href="https://aistudio.google.com/app/apikey"
                target="_blank"
                rel="noopener noreferrer"
                className="settings-link"
              >
                取得する <ExternalLink size={12} />
              </a>
            </div>
            <input
              type="password"
              className="input"
              placeholder="ニュースのAI分析に使用（未設定時は簡易分析）"
              value={local.geminiApiKey}
              onChange={(e) => setLocal({ ...local, geminiApiKey: e.target.value })}
              autoComplete="off"
            />
          </div>

          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={Boolean(local.persistInLocalStorage)}
              onChange={(e) => setLocal({ ...local, persistInLocalStorage: e.target.checked })}
            />
            <span>
              このブラウザにキーを記憶する
              <small>共有PCではオフにしてください</small>
            </span>
          </label>
        </div>

        <div className="modal-footer">
          <button
            type="button"
            className="button secondary"
            onClick={() => {
              onSave({ jquantsApiKey: '', geminiApiKey: '', persistInLocalStorage: false });
              onClose();
            }}
          >
            キーを消去
          </button>
          <button type="button" className="button secondary" onClick={onClose}>
            キャンセル
          </button>
          <button
            type="button"
            className="button"
            onClick={() => {
              onSave(local);
              onClose();
            }}
          >
            保存
          </button>
        </div>
      </div>
    </div>
  );
}
