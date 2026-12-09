import {
  browserSupportsWebAuthn,
  startAuthentication,
  startRegistration,
  type PublicKeyCredentialCreationOptionsJSON,
  type PublicKeyCredentialRequestOptionsJSON,
} from '@simplewebauthn/browser';
import { apiFetch } from './client';
import { User } from '../types';

export interface Passkey {
  id: string;
  name: string;
  created_at: string | null;
  last_used_at: string | null;
  backed_up: boolean;
  transports: string[];
}

interface OptionsResponse<T> {
  challenge_id: string;
  options: T;
}

export const PASSKEY_NAME_MAX = 64;

export function isPasskeySupported(): boolean {
  return browserSupportsWebAuthn();
}

/** ユーザーキャンセルやタイムアウトなど「エラー表示ではなく案内で済む」失敗か */
export function isPasskeyCancelled(err: unknown): boolean {
  if (!(err instanceof Error)) return false;
  const code = (err as { code?: string }).code;
  return err.name === 'NotAllowedError' || err.name === 'AbortError' || code === 'ERROR_CEREMONY_ABORTED';
}

/** WebAuthn / API エラーを利用者向けの日本語メッセージに変換する */
export function describePasskeyError(err: unknown, action: 'register' | 'login'): string {
  if (isPasskeyCancelled(err)) {
    return action === 'register'
      ? 'パスキーの登録がキャンセルされたか、時間切れになりました。'
      : 'パスキー認証がキャンセルされたか、時間切れになりました。';
  }
  if (err instanceof Error) {
    const code = (err as { code?: string }).code;
    if (code === 'ERROR_AUTHENTICATOR_PREVIOUSLY_REGISTERED' || err.name === 'InvalidStateError') {
      return 'この端末（認証器）のパスキーは既に登録されています。';
    }
    if (code === 'ERROR_INVALID_DOMAIN' || code === 'ERROR_INVALID_RP_ID' || err.name === 'SecurityError') {
      return 'このページのドメインではパスキーを利用できません。管理者にお問い合わせください。';
    }
    if (code === 'ERROR_AUTHENTICATOR_MISSING_DISCOVERABLE_CREDENTIAL_SUPPORT') {
      return 'この認証器はパスキー（検出可能な認証情報）に対応していません。別の端末やセキュリティキーをお試しください。';
    }
    if (err.message === 'WebAuthn is not supported in this browser') {
      return 'このブラウザはパスキーに対応していません。最新のブラウザでお試しください。';
    }
    if (err.name === 'ApiError') {
      return err.message;
    }
  }
  return action === 'register'
    ? 'パスキーを登録できませんでした。もう一度お試しください。'
    : 'パスキーでログインできませんでした。もう一度お試しください。';
}

/** 登録時のパスキー名の初期値（どの端末で登録したか分かるように） */
export function guessDeviceName(userAgent: string = typeof navigator !== 'undefined' ? navigator.userAgent : ''): string {
  const ua = userAgent;
  let device = '';
  if (/iPhone/i.test(ua)) device = 'iPhone';
  else if (/iPad/i.test(ua)) device = 'iPad';
  else if (/Android/i.test(ua)) device = 'Android';
  else if (/Macintosh|Mac OS X/i.test(ua)) device = 'Mac';
  else if (/Windows/i.test(ua)) device = 'Windows';
  else if (/CrOS/i.test(ua)) device = 'Chromebook';
  else if (/Linux/i.test(ua)) device = 'Linux';

  let browser = '';
  if (/Edg\//i.test(ua)) browser = 'Edge';
  else if (/Firefox\//i.test(ua)) browser = 'Firefox';
  else if (/Chrome\//i.test(ua) || /CriOS\//i.test(ua)) browser = 'Chrome';
  else if (/Safari\//i.test(ua)) browser = 'Safari';

  const name = [device, browser].filter(Boolean).join(' ');
  return name || 'パスキー';
}

export async function listPasskeys(): Promise<Passkey[]> {
  return apiFetch<Passkey[]>('/api/passkeys');
}

export async function registerPasskey(name: string): Promise<Passkey> {
  const { challenge_id, options } = await apiFetch<OptionsResponse<PublicKeyCredentialCreationOptionsJSON>>(
    '/api/passkeys/register/options',
    { method: 'POST', requireCsrf: true },
  );
  const credential = await startRegistration({ optionsJSON: options });
  return apiFetch<Passkey>('/api/passkeys/register/verify', {
    method: 'POST',
    requireCsrf: true,
    body: JSON.stringify({ challenge_id, credential, name: name.trim() || undefined }),
  });
}

export async function renamePasskey(id: string, name: string): Promise<Passkey> {
  return apiFetch<Passkey>(`/api/passkeys/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    requireCsrf: true,
    body: JSON.stringify({ name }),
  });
}

export async function deletePasskey(id: string): Promise<void> {
  await apiFetch(`/api/passkeys/${encodeURIComponent(id)}`, { method: 'DELETE', requireCsrf: true });
}

export async function loginWithPasskey(): Promise<{ message: string; user: User }> {
  const { challenge_id, options } = await apiFetch<OptionsResponse<PublicKeyCredentialRequestOptionsJSON>>(
    '/api/passkeys/login/options',
    { method: 'POST' },
  );
  const credential = await startAuthentication({ optionsJSON: options });
  return apiFetch<{ message: string; user: User }>('/api/passkeys/login/verify', {
    method: 'POST',
    body: JSON.stringify({ challenge_id, credential }),
  });
}
