import { createContext, useContext } from 'react';

/** 本人確認ダイアログをユーザーが閉じた（操作を中止した）ことを表すエラー。呼び出し側では通知不要。 */
export class ReauthCancelledError extends Error {
  constructor() {
    super('本人確認がキャンセルされました');
    this.name = 'ReauthCancelledError';
  }
}

export function isReauthCancelled(err: unknown): boolean {
  return err instanceof ReauthCancelledError;
}

/**
 * 重要操作を実行し、サーバーが「本人確認が必要」と返した場合は本人確認ダイアログを表示して、
 * 確認できたら同じ操作をもう一度実行する。
 */
export type RunWithReauth = <T>(operation: () => Promise<T>) => Promise<T>;

export const ReauthContext = createContext<RunWithReauth | undefined>(undefined);

export function useReauth(): RunWithReauth {
  const context = useContext(ReauthContext);
  if (context === undefined) {
    throw new Error('useReauth must be used within a ReauthContext provider');
  }
  return context;
}
