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
            <div>
              <strong>セキュリティと取り扱いについて</strong>
              <p style={{ margin: '0.25rem 0 0', lineHeight: 1.5 }}>
                APIキーは分析実行時のみHTTPS経由でAPIへ送信され、サーバーのDBやログには保存されません。初期設定ではブラウザのタブを閉じると自動消去（SessionStorage）されます。
              </p>
            </div>
          </div>

          <div className="input-group">
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <span className="input-label">
                <Key size={14} style={{ display: 'inline', marginRight: '6px', verticalAlign: 'middle' }} />
                J-Quants リフレッシュトークン（任意）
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
              placeholder="日本株の公式財務データ連携に使用"
              value={local.jquantsRefreshToken}
              onChange={(e) => setLocal({ ...local, jquantsRefreshToken: e.target.value })}
              autoComplete="off"
            />
            <span className="input-hint">
              未設定でもYahoo Financeから日本株データを取得できますが、設定すると公式決算数値で精度が向上します。
            </span>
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
              placeholder="ニュースのAI感情・事業展望分析に使用"
              value={local.geminiApiKey}
              onChange={(e) => setLocal({ ...local, geminiApiKey: e.target.value })}
              autoComplete="off"
            />
            <span className="input-hint">未設定の場合はキーワードベースの簡易分析に切り替わります。</span>
          </div>

          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={Boolean(local.persistInLocalStorage)}
              onChange={(e) => setLocal({ ...local, persistInLocalStorage: e.target.checked })}
            />
            <span>
              このブラウザにキーを記憶する（非推奨：共有PCでは必ずオフにしてください）
            </span>
          </label>
        </div>

        <div className="modal-footer">
          <button
            type="button"
            className="button secondary"
            onClick={() => {
              onSave({ jquantsRefreshToken: '', geminiApiKey: '', persistInLocalStorage: false });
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
