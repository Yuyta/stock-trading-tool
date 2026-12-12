import React, { useState } from 'react';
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

function validatePassword(password: string, confirm: string): string | null {
  if (password.length < 8) return 'パスワードは8文字以上にしてください';
  if (!/[A-Za-z]/.test(password) || !/\d/.test(password)) return 'パスワードは英字と数字をそれぞれ1文字以上含めてください';
  if (password !== confirm) return '確認用のパスワードが一致しません';
  return null;
}

/** パスワードの変更・パスワードログインの無効化 / 再有効化 */
export function PasswordSection({ status, onStatusChange, onRecoveryCodes, onNotify }: PasswordSectionProps) {
  const runWithReauth = useReauth();
  const [showForm, setShowForm] = useState(false);
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmDisable, setConfirmDisable] = useState(false);
  const enabled = status.password_login_enabled;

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
        'パスワードでのログインを無効にしました。パスキーを登録した端末をすべて失った場合は、ユーザー名とこのリカバリーコードでログインできます。',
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
    <section className="security-section" aria-labelledby="security-password-title">
      <h3 className="security-section-title" id="security-password-title">
        <Lock size={16} /> パスワード
        {enabled ? <span className="security-pill on">ログインに使用可</span> : <span className="security-pill off">無効（パスキー専用）</span>}
      </h3>
      <p className="security-section-desc">
        {enabled
          ? 'パスキーを使えない端末ではパスワードでログインします。すべての端末でパスキーを使えるなら、パスワードでのログインを無効にすると、パスワードの漏えい・使い回し・偽サイトによる乗っ取りを防げます。'
          : 'パスワードではログインできません。パスキーを使えない端末を使う必要が出た場合は、新しいパスワードを設定して有効にできます。'}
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
            <span className="input-hint">8文字以上、英字と数字をそれぞれ1文字以上。他のサービスと同じパスワードは使わないでください。</span>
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
          <span className="input-hint">設定すると、この端末以外はすべてログアウトされます。</span>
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

      {enabled && status.passkey_count === 0 && (
        <span className="input-hint">パスワードでのログインを無効にするには、先にパスキーを追加してください。</span>
      )}

      {confirmDisable &&
        createPortal(
          <ConfirmModal
            title="パスワードでのログインを無効にしますか？"
            message={`無効にすると、パスワードではログインできなくなり、パスワードでログイン中の他の端末もログアウトされます。パスキーのない端末では、スマホで QR コードを読み取ってログインしてください。パスワードでしかログインできない端末を使い続ける場合は、無効にせず「二要素認証」を設定してください。続けると、端末をすべて失ったとき用のリカバリーコードを発行します（パスキーでの本人確認が必要です）。`}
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
}
