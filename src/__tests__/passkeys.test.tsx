import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as SimpleWebAuthn from '@simplewebauthn/browser';
import * as AuthContext from '../AuthContext';
import { AuthModal } from '../AuthModal';
import { PasskeySection } from '../security/PasskeySection';
import { ReauthProvider } from '../security/ReauthProvider';
import { describePasskeyError, guessDeviceName, isPasskeyCancelled } from '../api/passkeys';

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

function jsonResponse(body: unknown, status = 200): Response {
  return { ok: status >= 200 && status < 300, status, json: async () => body } as Response;
}

function domException(name: string): Error {
  const err = new Error('The operation either timed out or was not allowed.');
  err.name = name;
  return err;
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

function requestBody(path: string): Record<string, unknown> {
  const call = mockFetch.mock.calls.find(([input]) => String(input).endsWith(path));
  return JSON.parse(String(call?.[1]?.body));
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

describe('passkey helpers', () => {
  it('guesses a readable device name from the user agent', () => {
    expect(
      guessDeviceName('Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile/15E148 Safari/604.1'),
    ).toBe('iPhone Safari');
    expect(
      guessDeviceName('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36 Edg/131.0'),
    ).toBe('Windows Edge');
    expect(guessDeviceName('')).toBe('パスキー');
  });

  it('treats NotAllowedError as a user cancel', () => {
    const err = domException('NotAllowedError');
    expect(isPasskeyCancelled(err)).toBe(true);
    expect(describePasskeyError(err, 'login')).toContain('キャンセル');
    expect(isPasskeyCancelled(new Error('boom'))).toBe(false);
  });
});

describe('AuthModal passkey login', () => {
  it('logs in with a passkey and confirms the session cookie', async () => {
    const options = { challenge: 'abc', rpId: 'localhost', allowCredentials: [] };
    const assertion = { id: 'cred-1', rawId: 'cred-1', type: 'public-key', response: {} };
    mockStartAuthentication.mockResolvedValue(assertion as never);
    routeFetch([
      { method: 'POST', path: '/api/passkeys/login/options', response: () => jsonResponse({ challenge_id: 'ch-1', options }) },
      { method: 'POST', path: '/api/passkeys/login/verify', response: () => jsonResponse({ message: 'ok', user }) },
      { method: 'GET', path: '/api/me', response: () => jsonResponse(user) },
    ]);
    const onClose = vi.fn();
    const onSuccess = vi.fn();

    render(<AuthModal onClose={onClose} onSuccessMessage={onSuccess} />);
    fireEvent.click(screen.getByRole('button', { name: /パスキーでログイン/ }));

    await waitFor(() => expect(login).toHaveBeenCalledWith(user));
    expect(mockStartAuthentication).toHaveBeenCalledWith({ optionsJSON: options });
    expect(requestBody('/api/passkeys/login/verify')).toEqual({ challenge_id: 'ch-1', credential: assertion });
    expect(onSuccess).toHaveBeenCalledWith('alice としてパスキーでログインしました');
    expect(onClose).toHaveBeenCalled();
  });

  it('shows a gentle notice when the user cancels the passkey prompt', async () => {
    mockStartAuthentication.mockRejectedValue(domException('NotAllowedError'));
    routeFetch([
      {
        method: 'POST',
        path: '/api/passkeys/login/options',
        response: () => jsonResponse({ challenge_id: 'ch-1', options: { challenge: 'abc' } }),
      },
    ]);

    render(<AuthModal onClose={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: /パスキーでログイン/ }));

    expect(await screen.findByText(/パスキー認証がキャンセルされたか/)).toBeInTheDocument();
    expect(login).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: /パスキーでログイン/ })).toBeEnabled();
  });

  it('shows the server error when the passkey is not recognised', async () => {
    mockStartAuthentication.mockResolvedValue({ id: 'x' } as never);
    routeFetch([
      {
        method: 'POST',
        path: '/api/passkeys/login/options',
        response: () => jsonResponse({ challenge_id: 'ch-1', options: { challenge: 'abc' } }),
      },
      {
        method: 'POST',
        path: '/api/passkeys/login/verify',
        response: () => jsonResponse({ detail: 'パスキーでログインできませんでした。登録済みのパスキーかご確認ください。' }, 401),
      },
    ]);

    render(<AuthModal onClose={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: /パスキーでログイン/ }));

    expect(await screen.findByText(/登録済みのパスキーかご確認ください/)).toBeInTheDocument();
    expect(login).not.toHaveBeenCalled();
  });

  it('disables passkey login on unsupported browsers but keeps password login', () => {
    mockSupports.mockReturnValue(false);
    render(<AuthModal onClose={vi.fn()} />);
    expect(screen.getByRole('button', { name: /パスキーでログイン/ })).toBeDisabled();
    expect(screen.getByText(/このブラウザはパスキーに対応していません/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'ログイン' })).toBeEnabled();
  });

  it('hides the passkey option on the sign-up form', () => {
    render(<AuthModal onClose={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: '新規登録' }));
    expect(screen.queryByRole('button', { name: /パスキーでログイン/ })).not.toBeInTheDocument();
  });
});

describe('PasskeySection', () => {
  const existing = {
    id: 'pk-1',
    name: 'iPhone',
    created_at: '2026-12-01T00:00:00Z',
    last_used_at: null,
    backed_up: true,
    transports: ['internal', 'hybrid'],
  };

  beforeEach(() => {
    mockUseAuth.mockReturnValue({ user, isLoading: false, login, logout: vi.fn(), setUser });
  });

  it('lists passkeys and registers another one for this device', async () => {
    const created = { ...existing, id: 'pk-2', name: '仕事用PC', backed_up: false, transports: ['internal'] };
    const attestation = { id: 'cred-2', rawId: 'cred-2', type: 'public-key', response: {} };
    mockStartRegistration.mockResolvedValue(attestation as never);
    routeFetch([
      { method: 'GET', path: '/api/passkeys', response: () => jsonResponse([existing]) },
      {
        method: 'POST',
        path: '/api/passkeys/register/options',
        response: () => jsonResponse({ challenge_id: 'reg-1', options: { challenge: 'xyz' } }),
      },
      { method: 'POST', path: '/api/passkeys/register/verify', response: () => jsonResponse(created, 201) },
    ]);
    const onNotify = vi.fn();

    render(
      <ReauthProvider>
        <PasskeySection onNotify={onNotify} />
      </ReauthProvider>,
    );

    expect(await screen.findByText('iPhone')).toBeInTheDocument();
    expect(screen.getByText('同期')).toBeInTheDocument();
    expect(screen.getByText(/登録済みのパスキー（1件）/)).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('このデバイスにパスキーを追加'), { target: { value: '仕事用PC' } });
    fireEvent.click(screen.getByRole('button', { name: /パスキーを追加/ }));

    expect(await screen.findByText('仕事用PC')).toBeInTheDocument();
    expect(screen.getByText(/登録済みのパスキー（2件）/)).toBeInTheDocument();
    expect(requestBody('/api/passkeys/register/verify')).toEqual({
      challenge_id: 'reg-1',
      credential: attestation,
      name: '仕事用PC',
    });
    const verifyCall = mockFetch.mock.calls.find(([input]) => String(input).endsWith('/api/passkeys/register/verify'));
    expect(new Headers(verifyCall?.[1]?.headers).get('X-CSRF-Token')).toBe('test-csrf');
    expect(onNotify).toHaveBeenCalledWith('success', expect.stringContaining('仕事用PC'));
  });

  it('explains when the authenticator is already registered', async () => {
    const err = Object.assign(domException('InvalidStateError'), { code: 'ERROR_AUTHENTICATOR_PREVIOUSLY_REGISTERED' });
    mockStartRegistration.mockRejectedValue(err);
    routeFetch([
      { method: 'GET', path: '/api/passkeys', response: () => jsonResponse([existing]) },
      {
        method: 'POST',
        path: '/api/passkeys/register/options',
        response: () => jsonResponse({ challenge_id: 'reg-1', options: { challenge: 'xyz' } }),
      },
    ]);

    render(
      <ReauthProvider>
        <PasskeySection />
      </ReauthProvider>,
    );
    await screen.findByText('iPhone');
    fireEvent.click(screen.getByRole('button', { name: /パスキーを追加/ }));

    expect(await screen.findByText(/既に登録されています/)).toBeInTheDocument();
  });

  it('renames and deletes a passkey', async () => {
    routeFetch([
      { method: 'GET', path: '/api/passkeys', response: () => jsonResponse([existing]) },
      { method: 'PATCH', path: '/api/passkeys/pk-1', response: () => jsonResponse({ ...existing, name: '私のiPhone' }) },
      { method: 'DELETE', path: '/api/passkeys/pk-1', response: () => jsonResponse({ status: 'success' }) },
    ]);

    render(
      <ReauthProvider>
        <PasskeySection />
      </ReauthProvider>,
    );
    await screen.findByText('iPhone');

    fireEvent.click(screen.getByRole('button', { name: 'iPhone の名前を変更' }));
    fireEvent.change(screen.getByLabelText('パスキー名'), { target: { value: '私のiPhone' } });
    fireEvent.click(screen.getByRole('button', { name: '名前を保存' }));
    expect(await screen.findByText('私のiPhone')).toBeInTheDocument();
    expect(requestBody('/api/passkeys/pk-1')).toEqual({ name: '私のiPhone' });

    fireEvent.click(screen.getByRole('button', { name: '私のiPhone を削除' }));
    const dialog = (await screen.findByText('パスキーを削除しますか？')).closest('.modal-panel') as HTMLElement;
    fireEvent.click(within(dialog).getByRole('button', { name: '削除する' }));

    expect(await screen.findByText('まだパスキーが登録されていません。')).toBeInTheDocument();
  });

  it('returns to logged-out state when the session has expired', async () => {
    routeFetch([{ method: 'GET', path: '/api/passkeys', response: () => jsonResponse({ detail: '認証が必要です' }, 401) }]);

    render(
      <ReauthProvider>
        <PasskeySection />
      </ReauthProvider>,
    );

    expect(await screen.findByText(/もう一度ログインしてください/)).toBeInTheDocument();
    expect(setUser).toHaveBeenCalledWith(null);
  });
});
