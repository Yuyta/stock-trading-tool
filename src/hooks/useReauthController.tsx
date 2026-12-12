import { ReactNode, useCallback, useRef, useState } from 'react';
import { isReauthRequired, requiresPasskeyReauth } from '../api/security';
import { ReauthModal } from '../security/ReauthModal';
import { ReauthCancelledError, RunWithReauth } from './useReauth';

interface PendingReauth {
  requirePasskey: boolean;
  resolve: (ok: boolean) => void;
}

/** 本人確認ダイアログの状態を持ち、runWithReauth と表示用の要素を返す */
export function useReauthController(): { runWithReauth: RunWithReauth; modal: ReactNode } {
  const [pending, setPending] = useState<PendingReauth | null>(null);
  const pendingRef = useRef<PendingReauth | null>(null);

  const askReauth = useCallback(
    (requirePasskey: boolean) =>
      new Promise<boolean>((resolve) => {
        const next = { requirePasskey, resolve };
        pendingRef.current = next;
        setPending(next);
      }),
    [],
  );

  const finish = useCallback((ok: boolean) => {
    pendingRef.current?.resolve(ok);
    pendingRef.current = null;
    setPending(null);
  }, []);

  const runWithReauth = useCallback<RunWithReauth>(
    async (operation) => {
      try {
        return await operation();
      } catch (err) {
        if (!isReauthRequired(err)) throw err;
        const ok = await askReauth(requiresPasskeyReauth(err));
        if (!ok) throw new ReauthCancelledError();
        return operation();
      }
    },
    [askReauth],
  );

  const modal = pending ? (
    <ReauthModal requirePasskey={pending.requirePasskey} onComplete={finish} />
  ) : null;

  return { runWithReauth, modal };
}
