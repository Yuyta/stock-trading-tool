import { ReactNode } from 'react';
import { ReauthContext } from '../hooks/useReauth';
import { useReauthController } from '../hooks/useReauthController';

export function ReauthProvider({ children }: { children: ReactNode }) {
  const { runWithReauth, modal } = useReauthController();
  return (
    <ReauthContext.Provider value={runWithReauth}>
      {children}
      {modal}
    </ReauthContext.Provider>
  );
}
