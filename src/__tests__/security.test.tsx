import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as SimpleWebAuthn from '@simplewebauthn/browser';
import * as AuthContext from '../AuthContext';
import { AuthModal } from '../AuthModal';
import { ApiError, apiFetch, getApiErrorCode } from '../api/client';
import { SecurityStatus } from '../api/security';
import { assessSecurity } from '../security/assessSecurity';
import { ReauthProvider } from '../security/ReauthProvider';
import { SecurityModal } from '../security/SecurityModal';

vi.mock('@simplewebauthn/browser', () => ({
  browserSupportsWebAuthn: vi.fn(() => true),
  startRegistration: vi.fn(),
  startAuthentication: vi.fn(),
}));

vi.mock('../AuthContext', () => ({
  useAuth: vi.fn(),
}));

const mockFetch = vi.fn<typeof fetch>();
global.fetch = mockFetch;

const mockUseAuth = vi.mocked(AuthContext.useAuth);
const mockSupports = vi.mocked(SimpleWebAuthn.browserSupportsWebAuthn);
const mockStartAuthentication = vi.mocked(SimpleWebAuthn.startAuthentication);
const mockStartRegistration = vi.mocked(SimpleWebAuthn.startRegistration);

const user = { id: 'user-1', username: 'alice', created_at: '2026-01-01T00:00:00Z' };

const baseStatus: SecurityStatus = {
  password_login_enabled: true,
  totp_enabled: false,
  totp_enabled_at: null,
  passkey_count: 0,
  synced_passkey_count: 0,
  recovery_codes_remaining: 0,
  reauth_expires_at: null,
  last_auth_method: 'pwd',
};

const recoveryCodes = Array.from({ length: 10 }, (_, i) => `AAAAA-BBBB${i}`);

function jsonResponse(body: unknown, status = 200): Response {
  return { ok: status >= 200 && status < 300, status, json: async () => body } as Response;
}

type Route = { method: string; path: string; response: () => Response };

function routeFetch(routes: Route[]) {
  mockFetch.mockImplementation(async (input, init) => {
    const url = String(input);
    const method = (init?.method || 'GET').toUpperCase();
    const route = routes.find((r) => r.method === method && url.endsWith(r.path));
    if (!route) throw new Error(`Unexpected request: ${method} ${url}`);
    return route.response();
  });
}

function requestBodies(path: string): Record<string, unknown>[] {
  return mockFetch.mock.calls
    .filter(([input]) => String(input).endsWith(path))
    .map(([, init]) => (init?.body ? JSON.parse(String(init.body)) : {}));
}

const login = vi.fn();
const setUser = vi.fn();

beforeEach(() => {
  vi.clearAllMocks();
  mockSupports.mockReturnValue(true);
  document.cookie = 'csrf_token=test-csrf';
  mockUseAuth.mockReturnValue({
    user: null,
    isLoading: false,
    login,
    logout: vi.fn().mockResolvedValue(undefined),
    setUser,
  });
});

describe('ApiError code', () => {
  it('keeps the machine-readable code and shows the message of structured errors', async () => {
    routeFetch([
      {
        method: 'POST',
        path: '/api/security/totp/setup',
        response: () => jsonResponse({ detail: { code: 'reauth_required', message: '本人確認をもう一度行ってください。' } }, 403),
      },
    ]);
    const err = await apiFetch('/api/security/totp/setup', { method: 'POST' }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).message).toBe('本人確認をもう一度行ってください。');
    expect((err as ApiError).status).toBe(403);
    expect(getApiErrorCode(err)).toBe('reauth_required');
  });
});

describe('assessSecurity', () => {
  it('recommends a configuration based on how each device signs in', () => {
    expect(assessSecurity(baseStatus).level).toBe('weak');
    expect(assessSecurity({ ...baseStatus, passkey_count: 2 })).toMatchObject({
      level: 'weak',
      title: 'パスキー ＋ パスワード（二要素認証なし）',
    });
    expect(assessSecurity({ ...baseStatus, passkey_count: 1, totp_enabled: true })).toMatchObject({
      level: 'strong',
      title: 'パスキー ＋ パスワード（二要素認証つき）',
    });
    expect(assessSecurity({ ...baseStatus, totp_enabled: true }).level).toBe('strong');
    expect(assessSecurity({ ...baseStatus, passkey_count: 1, password_login_enabled: false }).level).toBe('best');
  });
});

describe('AuthModal two-step login', () => {
  it('asks for the authenticator code after the password when 2FA is enabled', async () => {
    routeFetch([
      {
        method: 'POST',
        path: '/api/login',
        response: () => jsonResponse({ message: '確認コードを入力', user: null, mfa_required: true, mfa_token: 'mfa-1' }),
      },
      {
        method: 'POST',
        path: '/api/login/mfa',
        response: () => jsonResponse({ message: 'ログインしました', user, mfa_required: false, mfa_token: null }),
      },
      { method: 'GET', path: '/api/me', response: () => jsonResponse(user) },
    ]);
    const onClose = vi.fn();
    const onSuccess = vi.fn();
    render(<AuthModal onClose={onClose} onSuccessMessage={onSuccess} />);

    fireEvent.change(screen.getByPlaceholderText('ユーザー名'), { target: { value: 'alice' } });
    fireEvent.change(screen.getByPlaceholderText('パスワード'), { target: { value: 'Password123' } });
    fireEvent.click(screen.getByRole('button', { name: 'ログイン' }));

    const codeInput = await screen.findByLabelText('確認コード（6桁）');
    // パスワードだけではログイン済みにならない
    expect(login).not.toHaveBeenCalled();
    fireEvent.change(codeInput, { target: { value: '12a3456' } });
    expect(codeInput).toHaveValue('123456');
    fireEvent.click(screen.getByRole('button', { name: 'ログイン' }));

    await waitFor(() => expect(login).toHaveBeenCalledWith(user));
    expect(requestBodies('/api/login/mfa')[0]).toEqual({ mfa_token: 'mfa-1', code: '123456' });
    expect(onClose).toHaveBeenCalled();
  });

  it('accepts a recovery code instead of the authenticator code', async () => {
    routeFetch([
      {
        method: 'POST',
        path: '/api/login',
        response: () => jsonResponse({ message: '', user: null, mfa_required: true, mfa_token: 'mfa-1' }),
      },
      {
        method: 'POST',
        path: '/api/login/mfa',
        response: () =>
          jsonResponse({ message: 'リカバリーコードでログインしました（残り 9 個）', user, mfa_required: false, mfa_token: null }),
      },
      { method: 'GET', path: '/api/me', response: () => jsonResponse(user) },
    ]);
    const onSuccess = vi.fn();
    render(<AuthModal onClose={vi.fn()} onSuccessMessage={onSuccess} />);
    fireEvent.change(screen.getByPlaceholderText('ユーザー名'), { target: { value: 'alice' } });
    fireEvent.change(screen.getByPlaceholderText('パスワード'), { target: { value: 'Password123' } });
    fireEvent.click(screen.getByRole('button', { name: 'ログイン' }));

    fireEvent.click(await screen.findByRole('button', { name: /認証アプリを使えない場合/ }));
    fireEvent.change(screen.getByLabelText('リカバリーコード'), { target: { value: 'aaaaa-bbbb0' } });
    fireEvent.click(screen.getByRole('button', { name: 'ログイン' }));

    await waitFor(() => expect(login).toHaveBeenCalledWith(user));
    expect(requestBodies('/api/login/mfa')[0]).toEqual({ mfa_token: 'mfa-1', recovery_code: 'aaaaa-bbbb0' });
    expect(onSuccess).toHaveBeenCalledWith(expect.stringContaining('残り 9 個'));
  });

  it('points passkey-only accounts to passkey login and recovery codes', async () => {
    routeFetch([
      {
        method: 'POST',
        path: '/api/login',
        response: () =>
          jsonResponse(
            {
              detail: {
                code: 'password_login_disabled',
                message: 'このアカウントはパスワードでのログインを無効にしています。パスキーでログインしてください。',
              },
            },
            403,
          ),
      },
      {
        method: 'POST',
        path: '/api/login/recovery',
        response: () => jsonResponse({ message: 'リカバリーコードでログインしました', user, recovery_codes_remaining: 9 }),
      },
      { method: 'GET', path: '/api/me', response: () => jsonResponse(user) },
    ]);
    const { container } = render(<AuthModal onClose={vi.fn()} />);
    fireEvent.change(screen.getByPlaceholderText('ユーザー名'), { target: { value: 'alice' } });
    fireEvent.change(screen.getByPlaceholderText('パスワード'), { target: { value: 'whatever1' } });
    fireEvent.click(screen.getByRole('button', { name: 'ログイン' }));

    expect(await screen.findByText(/パスワードでのログインを無効にしています/)).toBeInTheDocument();
    expect(container.querySelector('.passkey-login.highlighted')).not.toBeNull();

    fireEvent.click(screen.getByRole('button', { name: /リカバリーコードでログイン/ }));
    expect(screen.getByLabelText('ユーザー名')).toHaveValue('alice');
    fireEvent.change(screen.getByLabelText('リカバリーコード'), { target: { value: 'AAAAA-BBBB0' } });
    fireEvent.click(screen.getByRole('button', { name: 'ログイン' }));

    await waitFor(() => expect(login).toHaveBeenCalledWith(user));
    expect(requestBodies('/api/login/recovery')[0]).toEqual({ username: 'alice', recovery_code: 'AAAAA-BBBB0' });
  });
});

describe('SecurityModal', () => {
  beforeEach(() => {
    mockUseAuth.mockReturnValue({ user, isLoading: false, login, logout: vi.fn(), setUser });
  });

  function renderModal() {
    const onNotify = vi.fn();
    render(
      <ReauthProvider>
        <SecurityModal onClose={vi.fn()} onNotify={onNotify} />
      </ReauthProvider>,
    );
    return { onNotify };
  }

  it('re-authenticates with the password, enables 2FA and shows recovery codes once', async () => {
    let reauthed = false;
    let status = { ...baseStatus, passkey_count: 1 };
    routeFetch([
      { method: 'GET', path: '/api/security', response: () => jsonResponse(status) },
      { method: 'GET', path: '/api/passkeys', response: () => jsonResponse([]) },
      {
        method: 'POST',
        path: '/api/security/totp/setup',
        response: () =>
          reauthed
            ? jsonResponse({ secret: 'JBSWY3DPEHPK3PXP', otpauth_uri: 'otpauth://totp/x', qr_svg: 'data:image/svg+xml;base64,AA==' })
            : jsonResponse({ detail: { code: 'reauth_required', message: '本人確認をもう一度行ってください。' } }, 403),
      },
      {
        method: 'POST',
        path: '/api/security/reauth/password',
        response: () => {
          reauthed = true;
          return jsonResponse(status);
        },
      },
      {
        method: 'POST',
        path: '/api/security/totp/enable',
        response: () => {
          status = { ...status, totp_enabled: true, recovery_codes_remaining: 10 };
          return jsonResponse({ recovery_codes: recoveryCodes, status });
        },
      },
    ]);
    const { onNotify } = renderModal();

    expect(await screen.findByText('パスキー ＋ パスワード（二要素認証なし）')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /認証アプリを設定/ }));

    // 本人確認ダイアログ（パスキーとパスワードのどちらでも確認できる）
    const reauthDialog = await screen.findByRole('dialog', { name: '本人確認' });
    expect(within(reauthDialog).getByRole('button', { name: /パスキーで確認/ })).toBeInTheDocument();
    fireEvent.change(within(reauthDialog).getByLabelText('パスワード'), { target: { value: 'Password123' } });
    fireEvent.click(within(reauthDialog).getByRole('button', { name: /パスワードで確認/ }));

    // 確認後に元の操作が自動で再実行される
    expect(await screen.findByAltText('認証アプリ用の QR コード')).toBeInTheDocument();
    expect(screen.queryByRole('dialog', { name: '本人確認' })).not.toBeInTheDocument();
    expect(screen.getByLabelText('セットアップキー')).toHaveTextContent('JBSW Y3DP EHPK 3PXP');
    expect(requestBodies('/api/security/reauth/password')[0]).toEqual({ password: 'Password123' });

    fireEvent.change(screen.getByLabelText('確認コード（6桁）'), { target: { value: '654321' } });
    fireEvent.click(screen.getByRole('button', { name: /有効にする/ }));

    const list = await screen.findByRole('list', { name: 'リカバリーコード' });
    expect(within(list).getAllByRole('listitem')).toHaveLength(10);
    expect(onNotify).toHaveBeenCalledWith('success', expect.stringContaining('二要素認証を有効にしました'));

    fireEvent.click(screen.getByRole('button', { name: '保存しました' }));
    expect(await screen.findByText('パスキー ＋ パスワード（二要素認証つき）')).toBeInTheDocument();
    expect(screen.getByText('残り 10 個')).toBeInTheDocument();
    expect(screen.queryByRole('list', { name: 'リカバリーコード' })).not.toBeInTheDocument();
  });

  it('requires passkey re-authentication before disabling password login', async () => {
    let passkeyVerified = false;
    let status = { ...baseStatus, passkey_count: 1, synced_passkey_count: 1 };
    mockStartAuthentication.mockResolvedValue({ id: 'cred-1' } as never);
    routeFetch([
      { method: 'GET', path: '/api/security', response: () => jsonResponse(status) },
      { method: 'GET', path: '/api/passkeys', response: () => jsonResponse([]) },
      {
        method: 'POST',
        path: '/api/security/password-login/disable',
        response: () => {
          if (!passkeyVerified) {
            return jsonResponse(
              { detail: { code: 'passkey_reauth_required', message: 'パスキーで本人確認してください。' } },
              403,
            );
          }
          status = { ...status, password_login_enabled: false, recovery_codes_remaining: 10 };
          return jsonResponse({ recovery_codes: recoveryCodes, status });
        },
      },
      {
        method: 'POST',
        path: '/api/passkeys/reauth/options',
        response: () => jsonResponse({ challenge_id: 're-1', options: { challenge: 'abc' } }),
      },
      {
        method: 'POST',
        path: '/api/passkeys/reauth/verify',
        response: () => {
          passkeyVerified = true;
          return jsonResponse(status);
        },
      },
    ]);
    renderModal();

    fireEvent.click(await screen.findByRole('button', { name: 'パスワードでのログインを無効にする' }));
    const confirm = (await screen.findByText('パスワードでのログインを無効にしますか？')).closest('.modal-panel') as HTMLElement;
    fireEvent.click(within(confirm).getByRole('button', { name: '無効にする' }));

    const reauthDialog = await screen.findByRole('dialog', { name: '本人確認' });
    // パスキー必須のため、パスワードでの確認は出さない
    expect(within(reauthDialog).queryByLabelText('パスワード')).not.toBeInTheDocument();
    fireEvent.click(within(reauthDialog).getByRole('button', { name: /パスキーで確認/ }));

    expect(await screen.findByRole('list', { name: 'リカバリーコード' })).toBeInTheDocument();
    expect(requestBodies('/api/passkeys/reauth/verify')[0]).toEqual({ challenge_id: 're-1', credential: { id: 'cred-1' } });
    fireEvent.click(screen.getByRole('button', { name: '保存しました' }));
    expect(await screen.findByText('パスキー専用（最も安全）')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'パスワードを設定して有効にする' })).toBeInTheDocument();
  });

  it('stops quietly when the user closes the re-authentication dialog', async () => {
    routeFetch([
      { method: 'GET', path: '/api/security', response: () => jsonResponse(baseStatus) },
      { method: 'GET', path: '/api/passkeys', response: () => jsonResponse([]) },
      {
        method: 'POST',
        path: '/api/security/totp/setup',
        response: () => jsonResponse({ detail: { code: 'reauth_required', message: '本人確認をもう一度行ってください。' } }, 403),
      },
    ]);
    renderModal();
    fireEvent.click(await screen.findByRole('button', { name: /認証アプリを設定/ }));
    const reauthDialog = await screen.findByRole('dialog', { name: '本人確認' });
    fireEvent.click(within(reauthDialog).getByRole('button', { name: '閉じる' }));

    await waitFor(() => expect(screen.queryByRole('dialog', { name: '本人確認' })).not.toBeInTheDocument());
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: /認証アプリを設定/ })).toBeInTheDocument();
  });

  describe('after adding a passkey', () => {
    const created = {
      id: 'pk-1',
      name: 'Windows Chrome',
      created_at: '2026-12-12T00:00:00Z',
      last_used_at: null,
      backed_up: false,
      transports: ['internal'],
    };

    function passkeyRoutes(getStatus: () => SecurityStatus, extra: Route[] = []): Route[] {
      let registered = false;
      return [
        { method: 'GET', path: '/api/security', response: () => jsonResponse(getStatus()) },
        { method: 'GET', path: '/api/passkeys', response: () => jsonResponse(registered ? [created] : []) },
        {
          method: 'POST',
          path: '/api/passkeys/register/options',
          response: () => jsonResponse({ challenge_id: 'reg-1', options: { challenge: 'xyz' } }),
        },
        {
          method: 'POST',
          path: '/api/passkeys/register/verify',
          response: () => {
            registered = true;
            return jsonResponse(created, 201);
          },
        },
        ...extra,
      ];
    }

    beforeEach(() => {
      mockStartRegistration.mockResolvedValue({ id: 'cred-1' } as never);
    });

    it('asks about password-only devices and starts 2FA setup when there are some', async () => {
      let status = { ...baseStatus };
      routeFetch(
        passkeyRoutes(() => status, [
          {
            method: 'POST',
            path: '/api/security/totp/setup',
            response: () =>
              jsonResponse({ secret: 'JBSWY3DPEHPK3PXP', otpauth_uri: 'otpauth://totp/x', qr_svg: 'data:image/svg+xml;base64,AA==' }),
          },
        ]),
      );
      renderModal();
      await screen.findByText('パスワードのみ');
      expect(screen.queryByText('パスワードでしかログインできない端末はありますか？')).not.toBeInTheDocument();

      status = { ...status, passkey_count: 1 };
      fireEvent.click(screen.getByRole('button', { name: /パスキーを追加/ }));
      expect(await screen.findByText('パスワードでしかログインできない端末はありますか？')).toBeInTheDocument();

      fireEvent.click(screen.getByRole('button', { name: 'ある → 二要素認証を設定' }));
      expect(await screen.findByAltText('認証アプリ用の QR コード')).toBeInTheDocument();
      expect(screen.queryByText('パスワードでしかログインできない端末はありますか？')).not.toBeInTheDocument();
    });

    it('offers to disable password login when every device can use passkeys', async () => {
      let status = { ...baseStatus };
      routeFetch(passkeyRoutes(() => status));
      renderModal();
      await screen.findByText('パスワードのみ');

      status = { ...status, passkey_count: 1 };
      fireEvent.click(screen.getByRole('button', { name: /パスキーを追加/ }));
      fireEvent.click(await screen.findByRole('button', { name: 'ない → パスワードを無効に' }));

      expect(await screen.findByText('パスワードでのログインを無効にしますか？')).toBeInTheDocument();
    });

    it('does not ask when 2FA already protects the password', async () => {
      let status = { ...baseStatus, totp_enabled: true, recovery_codes_remaining: 10 };
      routeFetch(passkeyRoutes(() => status));
      renderModal();
      await screen.findByText('パスワード ＋ 二要素認証');

      status = { ...status, passkey_count: 1 };
      fireEvent.click(screen.getByRole('button', { name: /パスキーを追加/ }));
      expect(await screen.findByText('パスキー ＋ パスワード（二要素認証つき）')).toBeInTheDocument();
      expect(screen.queryByText('パスワードでしかログインできない端末はありますか？')).not.toBeInTheDocument();
    });
  });
});
