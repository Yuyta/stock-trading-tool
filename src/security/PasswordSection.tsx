import React, { forwardRef, useImperativeHandle, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AlertCircle, Lock, RefreshCw } from 'lucide-react';
import { ConfirmModal } from '../components/ConfirmModal';
import { isReauthCancelled, useReauth } from '../hooks/useReauth';
import { SecurityStatus, disablePasswordLogin, setPassword } from '../api/security';

interface PasswordSectionProps {
  status: SecurityStatus;
  onStatusChange: (status: SecurityStatus) => void;
  onRecoveryCodes: (codes: string[], reason: string) => void;
  onNotify?: (type: 'success' | 'error' | 'info', text: string) => void;
}

/** 外からパスワードログインの無効化を始めるための操作（パスキー追加直後の案内から使う） */
export interface PasswordSectionHandle {
  requestDisable: () => void;
}

function validatePassword(password: string, confirm: string): string | null {
  if (password.length < 8) return 'パスワードは8文字以上にしてください';
  if (!/[A-Za-z]/.test(password) || !/\d/.test(password)) return 'パスワードは英字と数字をそれぞれ1文字以上含めてください';
  if (password !== confirm) return '確認用のパスワードが一致しません';
  return null;
}

/** パスワードの変更・パスワードログインの無効化 / 再有効化 */
export const PasswordSection = forwardRef<PasswordSectionHandle, PasswordSectionProps>(function PasswordSection(
  { status, onStatusChange, onRecoveryCodes, onNotify },
  ref,
) {
  const runWithReauth = useReauth();
  const sectionRef = useRef<HTMLElement>(null);
  const [showForm, setShowForm] = useState(false);
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmDisable, setConfirmDisable] = useState(false);
  const enabled = status.password_login_enabled;

  useImperativeHandle(ref, () => ({
    requestDisable: () => {
      sectionRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'start' });
      if (status.password_login_enabled && status.passkey_count > 0) setConfirmDisable(true);
    },
  }));

  const resetForm = () => {
    setShowForm(false);
    setNewPassword('');
    setConfirmPassword('');
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const invalid = validatePassword(newPassword, confirmPassword);
    if (invalid) {
      setError(invalid);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const next = await runWithReauth(() => setPassword(newPassword));
      onStatusChange(next);
      resetForm();
      onNotify?.(
        'success',
        enabled
          ? 'パスワードを変更しました。他の端末はログアウトされました。'
          : 'パスワードでのログインを有効にしました。他の端末はログアウトされました。',
      );
    } catch (err) {
      if (!isReauthCancelled(err)) setError(err instanceof Error ? err.message : 'パスワードを設定できませんでした');
    } finally {
      setBusy(false);
    }
  };

  const handleDisable = async () => {
    setBusy(true);
    setError(null);
    try {
      const result = await runWithReauth(() => disablePasswordLogin());
      setConfirmDisable(false);
      onStatusChange(result.status);
      onRecoveryCodes(
        result.recovery_codes,
        'パスワードでのログインを無効にしました。端末をすべて失ったときは、このコードでログインできます。',
      );
      onNotify?.('success', 'パスワードでのログインを無効にしました。他の端末はログアウトされました。');
    } catch (err) {
      setConfirmDisable(false);
      if (!isReauthCancelled(err)) setError(err instanceof Error ? err.message : '無効にできませんでした');
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="security-section" aria-labelledby="security-password-title" ref={sectionRef}>
      <h3 className="security-section-title" id="security-password-title">
        <Lock size={16} /> パスワード
        {enabled ? <span className="security-pill on">ログインに使用可</span> : <span className="security-pill off">無効（パスキー専用）</span>}
      </h3>
      <p className="security-section-desc">
        {enabled ? 'パスキーを使えない端末用です。' : 'パスワードではログインできません。必要になったら再設定できます。'}
      </p>

      {error && (
        <div className="alert-box danger" role="alert">
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      )}

      {showForm ? (
        <form className="password-form" onSubmit={handleSubmit}>
          <div className="input-group">
            <label className="input-label" htmlFor="security-new-password">
              新しいパスワード
            </label>
            <input
              id="security-new-password"
              type="password"
              className="input"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              autoComplete="new-password"
              minLength={8}
              maxLength={72}
              required
              disabled={busy}
            />
            <span className="input-hint">8文字以上、英字と数字を含む</span>
          </div>
          <div className="input-group">
            <label className="input-label" htmlFor="security-confirm-password">
              新しいパスワード（確認）
            </label>
            <input
              id="security-confirm-password"
              type="password"
              className="input"
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              autoComplete="new-password"
              maxLength={72}
              required
              disabled={busy}
            />
          </div>
          <div className="security-actions">
            <button type="button" className="button secondary" onClick={resetForm} disabled={busy}>
              キャンセル
            </button>
            <button type="submit" className="button" disabled={busy}>
              {busy ? <RefreshCw size={16} className="spin" /> : null} {enabled ? '変更する' : '設定して有効にする'}
            </button>
          </div>
        </form>
      ) : (
        <div className="security-actions start">
          <button type="button" className="button secondary" onClick={() => setShowForm(true)} disabled={busy}>
            {enabled ? 'パスワードを変更' : 'パスワードを設定して有効にする'}
          </button>
          {enabled && status.passkey_count > 0 && (
            <button type="button" className="button secondary danger-outline" onClick={() => setConfirmDisable(true)} disabled={busy}>
              パスワードでのログインを無効にする
            </button>
          )}
        </div>
      )}


      {confirmDisable &&
        createPortal(
          <ConfirmModal
            title="パスワードでのログインを無効にしますか？"
            message="パスキーでしかログインできなくなり、他の端末はログアウトされます。パスワードしか使えない端末がある場合は、代わりに二要素認証を設定してください。"
            confirmLabel="無効にする"
            danger
            isBusy={busy}
            onConfirm={() => {
              void handleDisable();
            }}
            onCancel={() => setConfirmDisable(false)}
          />,
          document.body,
        )}
    </section>
  );
});
