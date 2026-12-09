import React, { useState, useEffect } from 'react';
import { LogIn, UserPlus, X, RefreshCw, AlertCircle, CheckCircle2, KeyRound, Info } from 'lucide-react';
import { apiFetch, isUnauthorized } from './api/client';
import { describePasskeyError, isPasskeyCancelled, isPasskeySupported, loginWithPasskey } from './api/passkeys';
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
  const passkeySupported = isPasskeySupported();
  const isBusy = isLoading || isPasskeyLoading;

  useEffect(() => {
    const handleEsc = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleEsc);
    return () => window.removeEventListener('keydown', handleEsc);
  }, [onClose]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsLoading(true);
    setError(null);
    setInfoMsg(null);
    setPasskeyNotice(null);

    try {
      if (isLogin) {
        const data = await apiFetch<{ message: string; user: User }>('/api/login', {
          method: 'POST',
          body: JSON.stringify({ username, password }),
        });
        if (!(await confirmSessionCookie())) {
          setError(COOKIE_BLOCKED_MESSAGE);
          return;
        }
        setAuth(data.user);
        onSuccessMessage?.(`${data.user.username} としてログインしました`);
        onClose();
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
      if (!(await confirmSessionCookie())) {
        setError(COOKIE_BLOCKED_MESSAGE);
        return;
      }
      setAuth(data.user);
      onSuccessMessage?.(`${data.user.username} としてパスキーでログインしました`);
      onClose();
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

  return (
    <div className="modal-overlay" onClick={onClose}>
      <div className="modal-panel glass-panel auth-modal animate-slide-in" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
            {isLogin ? <LogIn size={20} style={{ color: 'var(--accent-primary)' }} /> : <UserPlus size={20} style={{ color: 'var(--accent-primary)' }} />}
            <span>{isLogin ? 'ログイン' : '新規アカウント作成'}</span>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="閉じる">
            <X size={20} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="modal-body">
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
            <div className="passkey-login">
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
      </div>
    </div>
  );
}
