import { useEffect } from 'react';
import { AlertTriangle, X } from 'lucide-react';

interface ConfirmModalProps {
  title: string;
  message: string;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
  isBusy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function ConfirmModal({
  title,
  message,
  confirmLabel = '実行する',
  cancelLabel = 'キャンセル',
  danger = false,
  isBusy = false,
  onConfirm,
  onCancel,
}: ConfirmModalProps) {
  useEffect(() => {
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !isBusy) onCancel();
    };
    window.addEventListener('keydown', handleEsc);
    return () => window.removeEventListener('keydown', handleEsc);
  }, [isBusy, onCancel]);

  return (
    <div className="modal-overlay" onClick={() => !isBusy && onCancel()}>
      <div className="modal-panel glass-panel confirm-modal animate-slide-in" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
            <AlertTriangle size={20} style={{ color: danger ? 'var(--danger)' : 'var(--warning)' }} />
            <span>{title}</span>
          </div>
          <button type="button" className="icon-btn" onClick={onCancel} disabled={isBusy} aria-label="閉じる">
            <X size={20} />
          </button>
        </div>

        <div className="modal-body">
          <p style={{ margin: 0, color: 'var(--text-secondary)', lineHeight: 1.6 }}>{message}</p>
        </div>

        <div className="modal-footer">
          <button type="button" className="button secondary" onClick={onCancel} disabled={isBusy}>
            {cancelLabel}
          </button>
          <button
            type="button"
            className={`button ${danger ? 'danger-btn' : ''}`}
            onClick={onConfirm}
            disabled={isBusy}
          >
            {isBusy ? '処理中...' : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
