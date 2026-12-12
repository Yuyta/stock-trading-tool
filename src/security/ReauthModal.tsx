import React, { useEffect, useState } from 'react';
import { AlertCircle, Info, KeyRound, Lock, RefreshCw, ShieldCheck, X } from 'lucide-react';
import { isUnauthorized } from '../api/client';
import { describePasskeyError, isPasskeyCancelled, isPasskeySupported } from '../api/passkeys';
import { SecurityStatus, getSecurityStatus, reauthWithPasskey, reauthWithPassword } from '../api/security';
import { useAuth } from '../AuthContext';

interface ReauthModalProps {
  /** パスワードログインの無効化など、パスキーでの確認が必須の場合 */
  requirePasskey: boolean;
  onComplete: (ok: boolean) => void;
}

/** 重要操作の前の本人確認ダイアログ（パスキー、またはパスワード＋必要なら確認コード） */
export function ReauthModal({ requirePasskey, onComplete }: ReauthModalProps) {
  const { setUser } = useAuth();
  const [status, setStatus] = useState<SecurityStatus | null>(null);
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [useRecoveryCode, setUseRecoveryCode] = useState(false);
  const [busy, setBusy] = useState<'passkey' | 'password' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const passkeySupported = isPasskeySupported();

  useEffect(() => {
    let cancelled = false;
    getSecurityStatus()
      .then((s) => {
        if (!cancelled) setStatus(s);
      })
      .catch((err) => {
        if (cancelled) return;
        if (isUnauthorized(err)) {
          setUser(null);
          setError('ログインの有効期限が切れました。もう一度ログインしてください。');
          return;
        }
        setError(err instanceof Error ? err.message : '状態を取得できませんでした');
      });
    return () => {
      cancelled = true;
    };
  }, [setUser]);

  useEffect(() => {
    // 背面のモーダルより先に Esc を処理し、背面まで閉じないようにする
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return;
      e.stopImmediatePropagation();
      if (!busy) onComplete(false);
    };
    window.addEventListener('keydown', handleEsc, true);
    return () => window.removeEventListener('keydown', handleEsc, true);
  }, [busy, onComplete]);

  const canUsePasskey = Boolean(status && status.passkey_count > 0 && passkeySupported);
  const canUsePassword = Boolean(status && status.password_login_enabled && !requirePasskey);

  const handlePasskey = async () => {
    setBusy('passkey');
    setError(null);
    setNotice(null);
    try {
      await reauthWithPasskey();
      onComplete(true);
    } catch (err) {
      if (isPasskeyCancelled(err)) {
        setNotice(describePasskeyError(err, 'login'));
      } else {
        setError(describePasskeyError(err, 'login'));
      }
    } finally {
      setBusy(null);
    }
  };

  const handlePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy('password');
    setError(null);
    setNotice(null);
    try {
      if (status?.totp_enabled) {
        await reauthWithPassword(password, useRecoveryCode ? undefined : code, useRecoveryCode ? code : undefined);
      } else {
        await reauthWithPassword(password);
      }
      onComplete(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : '本人確認に失敗しました');
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="modal-overlay reauth-overlay" onClick={() => !busy && onComplete(false)}>
      <div
        className="modal-panel glass-panel auth-modal animate-slide-in"
        role="dialog"
        aria-modal="true"
        aria-labelledby="reauth-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
            <ShieldCheck size={20} style={{ color: 'var(--accent-primary)' }} />
            <span id="reauth-title">本人確認</span>
          </div>
          <button type="button" className="icon-btn" onClick={() => onComplete(false)} disabled={Boolean(busy)} aria-label="閉じる">
            <X size={20} />
          </button>
        </div>

        <div className="modal-body">
          <p className="reauth-lead">
            {requirePasskey
              ? 'パスワードでのログインを無効にするには、パスキーが使えることを確認するため、パスキーで本人確認してください。'
              : 'セキュリティ保護のため、続ける前に本人確認を行ってください。'}
          </p>

          {error && (
            <div className="alert-box danger" role="alert">
              <AlertCircle size={16} />
              <span>{error}</span>
            </div>
          )}
          {notice && (
            <div className="alert-box info">
              <Info size={16} />
              <span>{notice}</span>
            </div>
          )}

          {!status && !error && (
            <div className="passkey-empty">
              <RefreshCw size={16} className="spin" /> 読み込み中...
            </div>
          )}

          {status && canUsePasskey && (
            <button type="button" className="button" onClick={handlePasskey} disabled={Boolean(busy)} style={{ width: '100%' }}>
              {busy === 'passkey' ? (
                <>
                  <RefreshCw size={18} className="spin" /> 確認中...
                </>
              ) : (
                <>
                  <KeyRound size={18} /> パスキーで確認
                </>
              )}
            </button>
          )}

          {status && requirePasskey && !canUsePasskey && (
            <div className="alert-box warning">
              <AlertCircle size={16} />
              <span>
                {passkeySupported
                  ? 'パスキーが登録されていません。先にパスキーを追加してください。'
                  : 'このブラウザはパスキーに対応していないため、この端末では操作できません。'}
              </span>
            </div>
          )}

          {status && canUsePassword && (
            <>
              {canUsePasskey && (
                <div className="auth-divider">
                  <span>または</span>
                </div>
              )}
              <form className="reauth-form" onSubmit={handlePassword}>
                <div className="input-group">
                  <label className="input-label" htmlFor="reauth-password">
                    パスワード
                  </label>
                  <input
                    id="reauth-password"
                    type="password"
                    className="input"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    autoComplete="current-password"
                    required
                    maxLength={128}
                    disabled={Boolean(busy)}
                  />
                </div>
                {status.totp_enabled && (
                  <div className="input-group">
                    <label className="input-label" htmlFor="reauth-code">
                      {useRecoveryCode ? 'リカバリーコード' : '認証アプリの確認コード（6桁）'}
                    </label>
                    <input
                      id="reauth-code"
                      type="text"
                      className="input"
                      value={code}
                      onChange={(e) => setCode(e.target.value)}
                      inputMode={useRecoveryCode ? 'text' : 'numeric'}
                      autoComplete="one-time-code"
                      placeholder={useRecoveryCode ? 'XXXXX-XXXXX' : '123456'}
                      required
                      maxLength={useRecoveryCode ? 32 : 6}
                      disabled={Boolean(busy)}
                    />
                    <button
                      type="button"
                      className="text-button link-like"
                      onClick={() => {
                        setUseRecoveryCode((v) => !v);
                        setCode('');
                      }}
                    >
                      {useRecoveryCode ? '認証アプリのコードを使う' : '認証アプリを使えない場合（リカバリーコード）'}
                    </button>
                  </div>
                )}
                <button
                  type="submit"
                  className={canUsePasskey ? 'button secondary' : 'button'}
                  disabled={Boolean(busy)}
                  style={{ width: '100%' }}
                >
                  {busy === 'password' ? (
                    <>
                      <RefreshCw size={18} className="spin" /> 確認中...
                    </>
                  ) : (
                    <>
                      <Lock size={18} /> パスワードで確認
                    </>
                  )}
                </button>
              </form>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
