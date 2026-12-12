import React, { forwardRef, useImperativeHandle, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AlertCircle, Smartphone, RefreshCw } from 'lucide-react';
import { ConfirmModal } from '../components/ConfirmModal';
import { isReauthCancelled, useReauth } from '../hooks/useReauth';
import { SecurityStatus, TotpSetup, disableTotp, enableTotp, startTotpSetup } from '../api/security';

interface TotpSectionProps {
  status: SecurityStatus;
  onStatusChange: (status: SecurityStatus) => void;
  onRecoveryCodes: (codes: string[], reason: string) => void;
  onNotify?: (type: 'success' | 'error' | 'info', text: string) => void;
}

/** 外から設定を開始するための操作（パスキー追加直後の案内から使う） */
export interface TotpSectionHandle {
  startSetup: () => void;
}

function formatSecret(secret: string): string {
  return secret.replace(/(.{4})/g, '$1 ').trim();
}

/** 認証アプリ（Google Authenticator / Microsoft Authenticator / 1Password など）による二要素認証 */
export const TotpSection = forwardRef<TotpSectionHandle, TotpSectionProps>(function TotpSection(
  { status, onStatusChange, onRecoveryCodes, onNotify },
  ref,
) {
  const runWithReauth = useReauth();
  const sectionRef = useRef<HTMLElement>(null);
  const [setup, setSetup] = useState<TotpSetup | null>(null);
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmDisable, setConfirmDisable] = useState(false);

  const handleStart = async () => {
    setBusy(true);
    setError(null);
    try {
      setSetup(await runWithReauth(() => startTotpSetup()));
      setCode('');
    } catch (err) {
      if (!isReauthCancelled(err)) setError(err instanceof Error ? err.message : '設定を開始できませんでした');
    } finally {
      setBusy(false);
    }
  };

  useImperativeHandle(ref, () => ({
    startSetup: () => {
      sectionRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'start' });
      if (!setup && !busy) void handleStart();
    },
  }));

  const handleEnable = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result = await runWithReauth(() => enableTotp(code));
      setSetup(null);
      setCode('');
      onStatusChange(result.status);
      onRecoveryCodes(
        result.recovery_codes,
        '二要素認証を有効にしました。認証アプリを使えないときは、このコードでログインできます。',
      );
      onNotify?.('success', '二要素認証を有効にしました。他の端末では再ログインが必要です。');
    } catch (err) {
      if (!isReauthCancelled(err)) setError(err instanceof Error ? err.message : '有効にできませんでした');
    } finally {
      setBusy(false);
    }
  };

  const handleDisable = async () => {
    setBusy(true);
    setError(null);
    try {
      onStatusChange(await runWithReauth(() => disableTotp()));
      setConfirmDisable(false);
      onNotify?.('success', '二要素認証を解除しました');
    } catch (err) {
      setConfirmDisable(false);
      if (!isReauthCancelled(err)) setError(err instanceof Error ? err.message : '解除できませんでした');
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="security-section" aria-labelledby="security-totp-title" ref={sectionRef}>
      <h3 className="security-section-title" id="security-totp-title">
        <Smartphone size={16} /> 二要素認証（認証アプリ）
        {status.totp_enabled ? (
          <span className="security-pill on">有効</span>
        ) : (
          <span className="security-pill off">未設定</span>
        )}
      </h3>
      <p className="security-section-desc">
        パスワードでのログイン時に、認証アプリの6桁コードも求めます。
      </p>

      {error && (
        <div className="alert-box danger" role="alert">
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      )}

      {!status.password_login_enabled && !status.totp_enabled && (
        <span className="input-hint">パスキー専用のため不要です。</span>
      )}

      {status.totp_enabled && (
        <div className="security-row">
          <span className="security-row-text">
            {status.totp_enabled_at
              ? `${new Date(status.totp_enabled_at).toLocaleDateString('ja-JP')} から有効`
              : '有効'}
          </span>
          <button type="button" className="button secondary small" onClick={() => setConfirmDisable(true)} disabled={busy}>
            解除する
          </button>
        </div>
      )}

      {!status.totp_enabled && status.password_login_enabled && !setup && (
        <button type="button" className="button secondary" onClick={handleStart} disabled={busy}>
          {busy ? <RefreshCw size={16} className="spin" /> : <Smartphone size={16} />} 認証アプリを設定
        </button>
      )}

      {setup && (
        <form className="totp-setup" onSubmit={handleEnable}>
          <p className="security-section-desc">認証アプリ（Google Authenticator など）で読み取り、表示された6桁のコードを入力してください。</p>
          <div className="totp-qr-row">
            <img className="totp-qr" src={setup.qr_svg} alt="認証アプリ用の QR コード" width={180} height={180} />
            <div className="totp-secret">
              <span className="input-hint">読み取れない場合はこのキーを入力</span>
              <code aria-label="セットアップキー">{formatSecret(setup.secret)}</code>
            </div>
          </div>
          <div className="input-group">
            <label className="input-label" htmlFor="totp-code">
              確認コード（6桁）
            </label>
            <input
              id="totp-code"
              type="text"
              className="input"
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/[^0-9]/g, ''))}
              inputMode="numeric"
              autoComplete="one-time-code"
              placeholder="123456"
              maxLength={6}
              required
              disabled={busy}
            />
          </div>
          <div className="security-actions">
            <button type="button" className="button secondary" onClick={() => setSetup(null)} disabled={busy}>
              キャンセル
            </button>
            <button type="submit" className="button" disabled={busy || code.length !== 6}>
              {busy ? <RefreshCw size={16} className="spin" /> : null} 有効にする
            </button>
          </div>
        </form>
      )}

      {confirmDisable &&
        createPortal(
          <ConfirmModal
            title="二要素認証を解除しますか？"
            message={
              status.password_login_enabled
                ? 'パスワードだけでログインできる状態に戻ります。'
                : '二要素認証の設定を削除します。'
            }
            confirmLabel="解除する"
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
