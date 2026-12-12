import React, { useState, useEffect } from 'react';
import { LogIn, UserPlus, X, RefreshCw, AlertCircle, CheckCircle2, KeyRound, Info, Smartphone, FileKey2, ArrowLeft } from 'lucide-react';
import { apiFetch, getApiErrorCode, isUnauthorized } from './api/client';
import { describePasskeyError, isPasskeyCancelled, isPasskeySupported, loginWithPasskey } from './api/passkeys';
import { completeMfaLogin, loginWithPassword, loginWithRecoveryCode } from './api/security';
import { useAuth } from './AuthContext';
import { User } from './types';

const COOKIE_BLOCKED_MESSAGE =
  'ログイン情報（Cookie）をブラウザに保存できませんでした。ブラウザの Cookie 設定（サードパーティ Cookie のブロックなど）をご確認ください。解決しない場合は管理者にお問い合わせください。';

/**
 * ログイン Cookie が実際に保存・送信されるかを確認する。
 * サードパーティ Cookie のブロックや SameSite 設定の不一致があると、ログイン応答は成功しても
 * 以降の API（履歴など）が 401 になるため、ここで検知してログイン済み表示にしない。
 * @returns Cookie が使える場合 true
 */
async function confirmSessionCookie(): Promise<boolean> {
  try {
    await apiFetch<User>('/api/me');
    return true;
  } catch (meErr) {
    if (isUnauthorized(meErr)) return false;
    throw meErr;
  }
}

/** ログイン画面の段階: 通常 / 二要素認証のコード入力 / リカバリーコードでのログイン */
type LoginStep = 'credentials' | 'mfa' | 'recovery';

interface AuthModalProps {
  onClose: () => void;
  onSuccessMessage?: (msg: string) => void;
}

export function AuthModal({ onClose, onSuccessMessage }: AuthModalProps) {
  const { login: setAuth } = useAuth();
  const [isLogin, setIsLogin] = useState(true);
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [infoMsg, setInfoMsg] = useState<string | null>(null);
  const [isPasskeyLoading, setIsPasskeyLoading] = useState(false);
  const [passkeyNotice, setPasskeyNotice] = useState<string | null>(null);
  const [step, setStep] = useState<LoginStep>('credentials');
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [mfaCode, setMfaCode] = useState('');
  const [useRecoveryForMfa, setUseRecoveryForMfa] = useState(false);
  const [recoveryCode, setRecoveryCode] = useState('');
  const [passwordDisabled, setPasswordDisabled] = useState(false);
  const passkeySupported = isPasskeySupported();
  const isBusy = isLoading || isPasskeyLoading;

  useEffect(() => {
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleEsc);
    return () => window.removeEventListener('keydown', handleEsc);
  }, [onClose]);

  const clearMessages = () => {
    setError(null);
    setInfoMsg(null);
    setPasskeyNotice(null);
  };

  /** セッション Cookie を確認してからログイン済みにする */
  const finishLogin = async (loggedIn: User, message: string) => {
    if (!(await confirmSessionCookie())) {
      setError(COOKIE_BLOCKED_MESSAGE);
      return;
    }
    setAuth(loggedIn);
    onSuccessMessage?.(message);
    onClose();
  };

  const goToStep = (next: LoginStep) => {
    clearMessages();
    setStep(next);
    setMfaCode('');
    setRecoveryCode('');
    setUseRecoveryForMfa(false);
    if (next === 'credentials') setMfaToken(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsLoading(true);
    clearMessages();
    setPasswordDisabled(false);

    try {
      if (isLogin) {
        const data = await loginWithPassword(username, password);
        if (data.mfa_required && data.mfa_token) {
          // パスワードは正しい。二要素認証のコード入力へ進む（まだセッションは発行されていない）
          setPassword('');
          setMfaToken(data.mfa_token);
          setStep('mfa');
          return;
        }
        if (!data.user) {
          setError('ログインに失敗しました');
          return;
        }
        await finishLogin(data.user, `${data.user.username} としてログインしました`);
      } else {
        await apiFetch<User>('/api/signup', {
          method: 'POST',
          body: JSON.stringify({ username, password }),
        });
        setIsLogin(true);
        setPassword('');
        setInfoMsg('アカウントを作成しました。続けてログインしてください。');
      }
    } catch (err: unknown) {
      if (getApiErrorCode(err) === 'password_login_disabled') setPasswordDisabled(true);
      setError(err instanceof Error ? err.message : 'エラーが発生しました');
    } finally {
      setIsLoading(false);
    }
  };

  const handleMfaSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mfaToken) return;
    setIsLoading(true);
    clearMessages();
    try {
      const data = await completeMfaLogin(
        mfaToken,
        useRecoveryForMfa ? { recoveryCode: mfaCode } : { code: mfaCode },
      );
      if (!data.user) {
        setError('ログインに失敗しました');
        return;
      }
      // リカバリーコード利用時はサーバーの文言（残りの個数を含む）をそのまま使う
      await finishLogin(
        data.user,
        useRecoveryForMfa ? `${data.user.username} として${data.message}` : `${data.user.username} としてログインしました`,
      );
    } catch (err: unknown) {
      if (isUnauthorized(err) && /有効期限/.test(err instanceof Error ? err.message : '')) {
        // パスワード確認から時間が経った場合はやり直してもらう
        goToStep('credentials');
      }
      setError(err instanceof Error ? err.message : 'エラーが発生しました');
      setMfaCode('');
    } finally {
      setIsLoading(false);
    }
  };

  const handleRecoverySubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsLoading(true);
    clearMessages();
    try {
      const data = await loginWithRecoveryCode(username, recoveryCode);
      await finishLogin(data.user, data.message);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : 'エラーが発生しました');
    } finally {
      setIsLoading(false);
    }
  };

  const handlePasskeyLogin = async () => {
    setIsPasskeyLoading(true);
    setError(null);
    setInfoMsg(null);
    setPasskeyNotice(null);

    try {
      const data = await loginWithPasskey();
      await finishLogin(data.user, `${data.user.username} としてパスキーでログインしました`);
    } catch (err: unknown) {
      const message = describePasskeyError(err, 'login');
      if (isPasskeyCancelled(err)) {
        setPasskeyNotice(message);
      } else {
        setError(message);
      }
    } finally {
      setIsPasskeyLoading(false);
    }
  };

  const messages = (
    <>
      {error && (
        <div className="alert-box danger">
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      )}

      {passkeyNotice && (
        <div className="alert-box info">
          <Info size={16} />
          <span>{passkeyNotice}</span>
        </div>
      )}

      {infoMsg && (
        <div className="alert-box success">
          <CheckCircle2 size={16} />
          <span>{infoMsg}</span>
        </div>
      )}
    </>
  );

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-panel glass-panel auth-modal animate-slide-in" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
            {step === 'mfa' ? (
              <Smartphone size={20} style={{ color: 'var(--accent-primary)' }} />
            ) : step === 'recovery' ? (
              <FileKey2 size={20} style={{ color: 'var(--accent-primary)' }} />
            ) : isLogin ? (
              <LogIn size={20} style={{ color: 'var(--accent-primary)' }} />
            ) : (
              <UserPlus size={20} style={{ color: 'var(--accent-primary)' }} />
            )}
            <span>
              {step === 'mfa'
                ? '二要素認証'
                : step === 'recovery'
                  ? 'リカバリーコードでログイン'
                  : isLogin
                    ? 'ログイン'
                    : '新規アカウント作成'}
            </span>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="閉じる">
            <X size={20} />
          </button>
        </div>

        {step === 'mfa' ? (
          <form onSubmit={handleMfaSubmit} className="modal-body">
            {messages}
            <p className="reauth-lead">
              {useRecoveryForMfa
                ? '保存しておいたリカバリーコードを入力してください（各コードは1回だけ使えます）。'
                : 'スマホの認証アプリに表示されている6桁の確認コードを入力してください。'}
            </p>
            <div className="input-group">
              <label className="input-label" htmlFor="login-mfa-code">
                {useRecoveryForMfa ? 'リカバリーコード' : '確認コード（6桁）'}
              </label>
              <input
                id="login-mfa-code"
                type="text"
                className="input"
                value={mfaCode}
                onChange={(e) => setMfaCode(useRecoveryForMfa ? e.target.value : e.target.value.replace(/[^0-9]/g, ''))}
                inputMode={useRecoveryForMfa ? 'text' : 'numeric'}
                autoComplete="one-time-code"
                placeholder={useRecoveryForMfa ? 'XXXXX-XXXXX' : '123456'}
                maxLength={useRecoveryForMfa ? 32 : 6}
                required
                autoFocus
              />
              <button
                type="button"
                className="text-button link-like"
                onClick={() => {
                  setUseRecoveryForMfa((v) => !v);
                  setMfaCode('');
                  clearMessages();
                }}
              >
                {useRecoveryForMfa ? '認証アプリのコードを使う' : '認証アプリを使えない場合（リカバリーコード）'}
              </button>
            </div>
            <button type="submit" className="button" disabled={isBusy} style={{ width: '100%' }}>
              {isLoading ? (
                <>
                  <RefreshCw size={18} className="spin" /> 確認中...
                </>
              ) : (
                'ログイン'
              )}
            </button>
            <button type="button" className="text-button link-like back-link" onClick={() => goToStep('credentials')}>
              <ArrowLeft size={14} /> 戻る
            </button>
          </form>
        ) : step === 'recovery' ? (
          <form onSubmit={handleRecoverySubmit} className="modal-body">
            {messages}
            <p className="reauth-lead">
              パスワードでのログインを無効にしていて、パスキーを登録した端末をすべて使えなくなった場合に使います。ログイン後、新しい端末でパスキーを登録してください。
            </p>
            <div className="input-group">
              <label className="input-label" htmlFor="recovery-username">
                ユーザー名
              </label>
              <input
                id="recovery-username"
                type="text"
                className="input"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                maxLength={32}
                autoComplete="username"
              />
            </div>
            <div className="input-group">
              <label className="input-label" htmlFor="recovery-code">
                リカバリーコード
              </label>
              <input
                id="recovery-code"
                type="text"
                className="input"
                value={recoveryCode}
                onChange={(e) => setRecoveryCode(e.target.value)}
                placeholder="XXXXX-XXXXX"
                required
                maxLength={32}
                autoComplete="one-time-code"
              />
              <span className="input-hint">
                パスワードでもログインできるアカウントの場合は、通常のログイン画面でパスワードを入力した後の確認コード入力で使えます。
              </span>
            </div>
            <button type="submit" className="button" disabled={isBusy} style={{ width: '100%' }}>
              {isLoading ? (
                <>
                  <RefreshCw size={18} className="spin" /> 確認中...
                </>
              ) : (
                'ログイン'
              )}
            </button>
            <button type="button" className="text-button link-like back-link" onClick={() => goToStep('credentials')}>
              <ArrowLeft size={14} /> 戻る
            </button>
          </form>
        ) : (
        <form onSubmit={handleSubmit} className="modal-body">
          {messages}

          <div className="input-group">
            <label className="input-label">ユーザー名</label>
            <input
              type="text"
              className="input"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder={isLogin ? 'ユーザー名' : '半角英数字・_・-（3〜32文字）'}
              required
              minLength={isLogin ? 1 : 3}
              maxLength={32}
              autoComplete="username"
            />
          </div>

          <div className="input-group">
            <label className="input-label">パスワード</label>
            <input
              type="password"
              className="input"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={isLogin ? 'パスワード' : '8文字以上（英字と数字を含む）'}
              required
              minLength={isLogin ? 1 : 8}
              maxLength={72}
              autoComplete={isLogin ? 'current-password' : 'new-password'}
            />
            {!isLogin && (
              <span className="input-hint">
                安全のため8文字以上、英字と数字をそれぞれ1文字以上含めてください。
              </span>
            )}
          </div>

          <button type="submit" className="button" disabled={isBusy} style={{ width: '100%' }}>
            {isLoading ? (
              <>
                <RefreshCw size={18} className="spin" /> 実行中...
              </>
            ) : isLogin ? (
              'ログイン'
            ) : (
              'アカウント作成'
            )}
          </button>

          {isLogin && (
            <div className={passwordDisabled ? 'passkey-login highlighted' : 'passkey-login'}>
              <div className="auth-divider">
                <span>または</span>
              </div>
              <button
                type="button"
                className="button secondary"
                onClick={handlePasskeyLogin}
                disabled={isBusy || !passkeySupported}
                style={{ width: '100%' }}
              >
                {isPasskeyLoading ? (
                  <>
                    <RefreshCw size={18} className="spin" /> 認証中...
                  </>
                ) : (
                  <>
                    <KeyRound size={18} /> パスキーでログイン
                  </>
                )}
              </button>
              <span className="input-hint">
                {passkeySupported
                  ? 'ユーザー名・パスワードの入力は不要です。登録済みの端末の指紋・顔認証・PIN で本人確認します（別の端末で QR コードを読み取ってログインすることもできます）。'
                  : 'このブラウザはパスキーに対応していません。最新のブラウザをご利用いただくか、パスワードでログインしてください。'}
              </span>
              <button type="button" className="text-button link-like" onClick={() => goToStep('recovery')}>
                パスキーの端末をすべてなくした場合（リカバリーコードでログイン）
              </button>
            </div>
          )}

          <div style={{ textAlign: 'center', fontSize: '0.88rem', color: 'var(--text-secondary)' }}>
            {isLogin ? (
              <>
                アカウントをお持ちでないですか？{' '}
                <button
                  type="button"
                  className="text-button"
                  onClick={() => {
                    setIsLogin(false);
                    setError(null);
                    setInfoMsg(null);
                    setPasskeyNotice(null);
                  }}
                  style={{ color: 'var(--accent-primary)', textDecoration: 'underline' }}
                >
                  新規登録
                </button>
              </>
            ) : (
              <>
                既にアカウントをお持ちですか？{' '}
                <button
                  type="button"
                  className="text-button"
                  onClick={() => {
                    setIsLogin(true);
                    setError(null);
                    setInfoMsg(null);
                    setPasskeyNotice(null);
                  }}
                  style={{ color: 'var(--accent-primary)', textDecoration: 'underline' }}
                >
                  ログイン
                </button>
              </>
            )}
          </div>
        </form>
        )}
      </div>
    </div>
  );
}
