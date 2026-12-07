import { useState, useEffect, useCallback, ReactNode } from 'react';
import { User, AuthState } from './types';
import { apiFetch } from './api/client';
import { AuthContext } from './hooks/useAuth';

// AuthContext からの既存 import を保ち、Provider と hook を同じ公開元にする。
// eslint-disable-next-line react-refresh/only-export-components
export { useAuth } from './hooks/useAuth';

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({
    user: null,
    isLoading: true,
  });

  useEffect(() => {
    // 旧バージョンの localStorage 平文JWTが残っていればセキュリティのため削除
    try {
      localStorage.removeItem('stock_analyzer_token');
    } catch {
      // ignore storage errors
    }

    const initAuth = async () => {
      try {
        const user = await apiFetch<User>('/api/me');
        setState({ user, isLoading: false });
      } catch {
        setState({ user: null, isLoading: false });
      }
    };

    initAuth();
  }, []);

  const login = useCallback((user: User) => {
    setState({ user, isLoading: false });
  }, []);

  const logout = useCallback(async () => {
    try {
      await apiFetch('/api/logout', { method: 'POST', requireCsrf: true });
    } catch {
      // セッション期限切れ等でもクライアント側状態はクリア
    } finally {
      setState({ user: null, isLoading: false });
    }
  }, []);

  const setUser = useCallback((user: User | null) => {
    setState((prev) => ({ ...prev, user }));
  }, []);

  return (
    <AuthContext.Provider value={{ ...state, login, logout, setUser }}>
      {children}
    </AuthContext.Provider>
  );
}
