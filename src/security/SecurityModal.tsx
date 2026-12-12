import { useCallback, useEffect, useRef, useState } from 'react';
import { AlertCircle, FileKey2, RefreshCw, Shield, X } from 'lucide-react';
import { isUnauthorized } from '../api/client';
import { SecurityStatus, getSecurityStatus, regenerateRecoveryCodes } from '../api/security';
import { useAuth } from '../AuthContext';
import { isReauthCancelled, useReauth } from '../hooks/useReauth';
import { PasskeySection } from './PasskeySection';
import { PasswordSection } from './PasswordSection';
import { RecoveryCodesPanel } from './RecoveryCodesPanel';
import { SecurityOverview } from './SecurityOverview';
import { TotpSection } from './TotpSection';

interface SecurityModalProps {
  onClose: () => void;
  onNotify?: (type: 'success' | 'error' | 'info', text: string) => void;
}

const SESSION_EXPIRED_MESSAGE =
  'ログインの有効期限が切れたか、ログイン情報を確認できませんでした。もう一度ログインしてください。';

interface IssuedCodes {
  codes: string[];
  reason: string;
}

/** セキュリティ設定（ログイン方法の組み合わせ・パスキー・二要素認証・パスワード・リカバリーコード） */
export function SecurityModal({ onClose, onNotify }: SecurityModalProps) {
  const { user, setUser } = useAuth();
  const runWithReauth = useReauth();
  const [status, setStatus] = useState<SecurityStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [issued, setIssued] = useState<IssuedCodes | null>(null);
  const [regenerating, setRegenerating] = useState(false);
  const overlayRef = useRef<HTMLDivElement>(null);

  const refresh = useCallback(async () => {
    try {
      setStatus(await getSecurityStatus());
    } catch (err) {
      if (isUnauthorized(err)) {
        setUser(null);
        setError(SESSION_EXPIRED_MESSAGE);
        return;
      }
      setError(err instanceof Error ? err.message : 'セキュリティ設定を取得できませんでした');
    }
  }, [setUser]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    // リカバリーコードの表示中は Esc で閉じない（保存前に消えてしまうのを防ぐ）
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || issued) return;
      // 削除確認など、上に重なったダイアログがある場合はそちらだけを閉じる
      const overlays = document.querySelectorAll('.modal-overlay');
      if (overlays[overlays.length - 1] !== overlayRef.current) return;
      onClose();
    };
    window.addEventListener('keydown', handleEsc);
    return () => window.removeEventListener('keydown', handleEsc);
  }, [onClose, issued]);

  const showCodes = useCallback((codes: string[], reason: string) => setIssued({ codes, reason }), []);

  const handleRegenerate = async () => {
    setRegenerating(true);
    setError(null);
    try {
      const result = await runWithReauth(() => regenerateRecoveryCodes());
      setStatus(result.status);
      showCodes(result.recovery_codes, '新しいリカバリーコードを発行しました。以前のコードは使えなくなりました。');
    } catch (err) {
      if (!isReauthCancelled(err)) setError(err instanceof Error ? err.message : 'リカバリーコードを発行できませんでした');
    } finally {
      setRegenerating(false);
    }
  };

  const needsRecoveryCodes = Boolean(status && (status.totp_enabled || !status.password_login_enabled));

  return (
    <div className="modal-overlay" ref={overlayRef} onClick={() => !issued && onClose()}>
      <div
        className="modal-panel glass-panel security-modal animate-slide-in"
        role="dialog"
        aria-modal="true"
        aria-labelledby="security-modal-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
            <Shield size={20} style={{ color: 'var(--accent-primary)' }} />
            <span id="security-modal-title">セキュリティ設定</span>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="閉じる" disabled={Boolean(issued)}>
            <X size={20} />
          </button>
        </div>

        <div className="modal-body">
          {error && (
            <div className="alert-box danger" role="alert">
              <AlertCircle size={16} />
              <span>{error}</span>
            </div>
          )}

          {issued ? (
            <RecoveryCodesPanel
              codes={issued.codes}
              username={user?.username ?? 'account'}
              reason={issued.reason}
              onDone={() => setIssued(null)}
            />
          ) : !status ? (
            !error && (
              <div className="passkey-empty">
                <RefreshCw size={16} className="spin" /> 読み込み中...
              </div>
            )
          ) : (
            <>
              <SecurityOverview status={status} />
              <PasskeySection onNotify={onNotify} onChanged={() => void refresh()} />
              <TotpSection status={status} onStatusChange={setStatus} onRecoveryCodes={showCodes} onNotify={onNotify} />
              <PasswordSection status={status} onStatusChange={setStatus} onRecoveryCodes={showCodes} onNotify={onNotify} />

              {needsRecoveryCodes && (
                <section className="security-section" aria-labelledby="security-recovery-title">
                  <h3 className="security-section-title" id="security-recovery-title">
                    <FileKey2 size={16} /> リカバリーコード
                    <span className={status.recovery_codes_remaining <= 3 ? 'security-pill off' : 'security-pill on'}>
                      残り {status.recovery_codes_remaining} 個
                    </span>
                  </h3>
                  <p className="security-section-desc">
                    {status.password_login_enabled
                      ? '認証アプリを使えなくなったときに、パスワードと一緒に入力するとログインできます。'
                      : 'パスキーを登録した端末をすべて失ったときに、ユーザー名と一緒に入力するとログインできます。'}
                    各コードは1回だけ使えます。
                  </p>
                  {status.recovery_codes_remaining <= 3 && (
                    <div className="alert-box warning">
                      <AlertCircle size={16} />
                      <span>残りが少なくなっています。新しいコードを発行してください。</span>
                    </div>
                  )}
                  <button type="button" className="button secondary" onClick={handleRegenerate} disabled={regenerating}>
                    {regenerating ? <RefreshCw size={16} className="spin" /> : <FileKey2 size={16} />} 新しいコードを発行
                  </button>
                </section>
              )}
            </>
          )}
        </div>

        {!issued && (
          <div className="modal-footer">
            <button type="button" className="button secondary" onClick={onClose}>
              閉じる
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
