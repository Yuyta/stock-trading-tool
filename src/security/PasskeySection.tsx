import { useCallback, useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import {
  KeyRound,
  X,
  Plus,
  Pencil,
  Trash2,
  RefreshCw,
  AlertCircle,
  Cloud,
  Check,
} from 'lucide-react';
import { isUnauthorized } from '../api/client';
import {
  Passkey,
  PASSKEY_NAME_MAX,
  deletePasskey,
  describePasskeyError,
  guessDeviceName,
  isPasskeyCancelled,
  isPasskeySupported,
  listPasskeys,
  registerPasskey,
  renamePasskey,
} from '../api/passkeys';
import { useAuth } from '../AuthContext';
import { ConfirmModal } from '../components/ConfirmModal';
import { isReauthCancelled, useReauth } from '../hooks/useReauth';

interface PasskeySectionProps {
  onNotify?: (type: 'success' | 'error' | 'info', text: string) => void;
  /** パスキーの件数が変わったとき（セキュリティ状態の再取得用） */
  onChanged?: () => void;
}

const SESSION_EXPIRED_MESSAGE =
  'ログインの有効期限が切れたか、ログイン情報を確認できませんでした。もう一度ログインしてください。';

function formatDate(value: string | null): string {
  if (!value) return '';
  return new Date(value).toLocaleString('ja-JP', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

/** セキュリティ設定内のパスキー一覧・追加・名前変更・削除 */
export function PasskeySection({ onNotify, onChanged }: PasskeySectionProps) {
  const { setUser } = useAuth();
  const runWithReauth = useReauth();
  const supported = isPasskeySupported();
  const [passkeys, setPasskeys] = useState<Passkey[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [isRegistering, setIsRegistering] = useState(false);
  const [newName, setNewName] = useState(() => guessDeviceName());
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingName, setEditingName] = useState('');
  const [savingId, setSavingId] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Passkey | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);

  const handleApiError = useCallback(
    (err: unknown, fallback: string) => {
      if (isUnauthorized(err)) {
        setUser(null);
        setError(SESSION_EXPIRED_MESSAGE);
        return;
      }
      setError(err instanceof Error ? err.message : fallback);
    },
    [setUser],
  );

  const load = useCallback(async () => {
    setIsLoading(true);
    try {
      setPasskeys(await listPasskeys());
    } catch (err) {
      handleApiError(err, 'パスキー一覧の取得に失敗しました');
    } finally {
      setIsLoading(false);
    }
  }, [handleApiError]);

  useEffect(() => {
    load();
  }, [load]);

  const handleRegister = async () => {
    setIsRegistering(true);
    setError(null);
    setNotice(null);
    try {
      const created = await runWithReauth(() => registerPasskey(newName));
      setPasskeys((current) => [...current, created]);
      onNotify?.('success', `パスキー「${created.name}」を登録しました。次回からパスキーでログインできます。`);
      onChanged?.();
    } catch (err) {
      if (isReauthCancelled(err)) {
        // 本人確認を中止した場合は何もしない
      } else if (isUnauthorized(err)) {
        handleApiError(err, '');
      } else if (isPasskeyCancelled(err)) {
        setNotice(describePasskeyError(err, 'register'));
      } else {
        setError(describePasskeyError(err, 'register'));
      }
    } finally {
      setIsRegistering(false);
    }
  };

  const startEditing = (passkey: Passkey) => {
    setEditingId(passkey.id);
    setEditingName(passkey.name);
    setError(null);
  };

  const handleRename = async (passkey: Passkey) => {
    const name = editingName.trim();
    if (!name) {
      setError('パスキー名を入力してください');
      return;
    }
    if (name === passkey.name) {
      setEditingId(null);
      return;
    }
    setSavingId(passkey.id);
    setError(null);
    try {
      const updated = await renamePasskey(passkey.id, name);
      setPasskeys((current) => current.map((p) => (p.id === updated.id ? updated : p)));
      setEditingId(null);
    } catch (err) {
      handleApiError(err, 'パスキー名の変更に失敗しました');
    } finally {
      setSavingId(null);
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    setIsDeleting(true);
    setError(null);
    try {
      await runWithReauth(() => deletePasskey(deleteTarget.id));
      setPasskeys((current) => current.filter((p) => p.id !== deleteTarget.id));
      onNotify?.('success', `パスキー「${deleteTarget.name}」を削除しました`);
      setDeleteTarget(null);
      onChanged?.();
    } catch (err) {
      setDeleteTarget(null);
      if (!isReauthCancelled(err)) handleApiError(err, 'パスキーの削除に失敗しました');
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <section className="security-section" aria-labelledby="security-passkeys-title">
      <h3 className="security-section-title" id="security-passkeys-title">
        <KeyRound size={16} /> パスキー
      </h3>
      <p className="security-section-desc">
        端末の指紋・顔認証・PIN でログインする、最も安全な方法です（偽サイトに騙されてもログイン情報が盗まれません）。ログインに使う端末ごとに追加できます。iCloud キーチェーンや Google パスワードマネージャーに保存したパスキーは同期先の端末でも使え、パスキーのない PC からはスマホで QR コードを読み取ってログインできます。
      </p>

      {error && (
        <div className="alert-box danger" role="alert">
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      )}

      {notice && (
        <div className="alert-box info">
          <AlertCircle size={16} />
          <span>{notice}</span>
        </div>
      )}

      <div className="input-group">
        <label className="input-label" htmlFor="passkey-new-name">
          このデバイスにパスキーを追加
        </label>
        {supported ? (
          <div className="passkey-add-row">
            <input
              id="passkey-new-name"
              type="text"
              className="input"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="パスキー名（例: iPhone、仕事用PC）"
              maxLength={PASSKEY_NAME_MAX}
              autoComplete="off"
              disabled={isRegistering}
            />
            <button type="button" className="button" onClick={handleRegister} disabled={isRegistering}>
              {isRegistering ? (
                <>
                  <RefreshCw size={16} className="spin" /> 登録中...
                </>
              ) : (
                <>
                  <Plus size={16} /> パスキーを追加
                </>
              )}
            </button>
          </div>
        ) : (
          <div className="alert-box warning">
            <AlertCircle size={16} />
            <span>このブラウザはパスキーに対応していません。最新のブラウザでお試しください。</span>
          </div>
        )}
        <span className="input-hint">
          どの端末のパスキーか分かる名前を付けておくと、紛失時などに削除しやすくなります。
        </span>
      </div>

      <div className="input-group">
        <span className="input-label">登録済みのパスキー{!isLoading && `（${passkeys.length}件）`}</span>
        {isLoading ? (
          <div className="passkey-empty">
            <RefreshCw size={16} className="spin" /> 読み込み中...
          </div>
        ) : passkeys.length === 0 ? (
          <div className="passkey-empty">まだパスキーが登録されていません。</div>
        ) : (
          <ul className="passkey-list">
            {passkeys.map((passkey) => (
              <li key={passkey.id} className="passkey-item">
                <KeyRound size={18} className="passkey-item-icon" />
                <div className="passkey-item-main">
                  {editingId === passkey.id ? (
                    <form
                      className="passkey-rename-row"
                      onSubmit={(e) => {
                        e.preventDefault();
                        handleRename(passkey);
                      }}
                    >
                      <input
                        type="text"
                        className="input"
                        value={editingName}
                        onChange={(e) => setEditingName(e.target.value)}
                        maxLength={PASSKEY_NAME_MAX}
                        aria-label="パスキー名"
                        autoFocus
                        disabled={savingId === passkey.id}
                      />
                      <button
                        type="submit"
                        className="icon-btn"
                        aria-label="名前を保存"
                        disabled={savingId === passkey.id}
                      >
                        <Check size={18} />
                      </button>
                      <button
                        type="button"
                        className="icon-btn"
                        aria-label="名前の変更をキャンセル"
                        onClick={() => setEditingId(null)}
                        disabled={savingId === passkey.id}
                      >
                        <X size={18} />
                      </button>
                    </form>
                  ) : (
                    <div className="passkey-item-name">
                      <span>{passkey.name}</span>
                      {passkey.backed_up && (
                        <span className="passkey-badge" title="iCloud キーチェーンや Google パスワードマネージャーなどで同期されるパスキー">
                          <Cloud size={12} /> 同期
                        </span>
                      )}
                    </div>
                  )}
                  <div className="passkey-item-meta">
                    登録: {formatDate(passkey.created_at)}
                    {' ・ '}
                    {passkey.last_used_at ? `最終使用: ${formatDate(passkey.last_used_at)}` : '未使用'}
                  </div>
                </div>
                {editingId !== passkey.id && (
                  <div className="passkey-item-actions">
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label={`${passkey.name} の名前を変更`}
                      title="名前を変更"
                      onClick={() => startEditing(passkey)}
                    >
                      <Pencil size={16} />
                    </button>
                    <button
                      type="button"
                      className="icon-btn danger"
                      aria-label={`${passkey.name} を削除`}
                      title="削除"
                      onClick={() => setDeleteTarget(passkey)}
                    >
                      <Trash2 size={16} />
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* モーダル内の transform の影響を受けないよう body 直下に表示する */}
      {deleteTarget &&
        createPortal(
          <ConfirmModal
            title="パスキーを削除しますか？"
            message={`「${deleteTarget.name}」を削除すると、このパスキーではログインできなくなります。端末側（iCloud キーチェーン等）に保存されたパスキーは、必要に応じて端末の設定から削除してください。`}
            confirmLabel="削除する"
            danger
            isBusy={isDeleting}
            onConfirm={handleDelete}
            onCancel={() => setDeleteTarget(null)}
          />,
          document.body,
        )}
    </section>
  );
}
