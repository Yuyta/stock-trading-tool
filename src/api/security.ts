import { startAuthentication, type PublicKeyCredentialRequestOptionsJSON } from '@simplewebauthn/browser';
import { apiFetch, getApiErrorCode } from './client';
import { User } from '../types';

export interface SecurityStatus {
  password_login_enabled: boolean;
  totp_enabled: boolean;
  totp_enabled_at: string | null;
  passkey_count: number;
  synced_passkey_count: number;
  recovery_codes_remaining: number;
  reauth_expires_at: string | null;
  last_auth_method: string | null;
}

export interface RecoveryCodesResult {
  recovery_codes: string[];
  status: SecurityStatus;
}

export interface TotpSetup {
  secret: string;
  otpauth_uri: string;
  qr_svg: string;
}

export interface LoginResult {
  message: string;
  user: User | null;
  mfa_required: boolean;
  mfa_token: string | null;
}

/** 重要操作の前に本人確認（再認証）が必要なエラーか */
export function isReauthRequired(err: unknown): boolean {
  const code = getApiErrorCode(err);
  return code === 'reauth_required' || code === 'passkey_reauth_required';
}

export function requiresPasskeyReauth(err: unknown): boolean {
  return getApiErrorCode(err) === 'passkey_reauth_required';
}

export function getSecurityStatus(): Promise<SecurityStatus> {
  return apiFetch<SecurityStatus>('/api/security');
}

export function reauthWithPassword(password: string, code?: string, recoveryCode?: string): Promise<SecurityStatus> {
  return apiFetch<SecurityStatus>('/api/security/reauth/password', {
    method: 'POST',
    requireCsrf: true,
    body: JSON.stringify({
      password,
      code: code?.trim() || undefined,
      recovery_code: recoveryCode?.trim() || undefined,
    }),
  });
}

export async function reauthWithPasskey(): Promise<void> {
  const { challenge_id, options } = await apiFetch<{
    challenge_id: string;
    options: PublicKeyCredentialRequestOptionsJSON;
  }>('/api/passkeys/reauth/options', { method: 'POST', requireCsrf: true });
  const credential = await startAuthentication({ optionsJSON: options });
  await apiFetch('/api/passkeys/reauth/verify', {
    method: 'POST',
    requireCsrf: true,
    body: JSON.stringify({ challenge_id, credential }),
  });
}

/** パスワードの変更。パスワードログインが無効な場合は、新しいパスワードを設定して再び有効にする */
export function setPassword(newPassword: string): Promise<SecurityStatus> {
  return apiFetch<SecurityStatus>('/api/security/password', {
    method: 'POST',
    requireCsrf: true,
    body: JSON.stringify({ new_password: newPassword }),
  });
}

export function disablePasswordLogin(): Promise<RecoveryCodesResult> {
  return apiFetch<RecoveryCodesResult>('/api/security/password-login/disable', { method: 'POST', requireCsrf: true });
}

export function startTotpSetup(): Promise<TotpSetup> {
  return apiFetch<TotpSetup>('/api/security/totp/setup', { method: 'POST', requireCsrf: true });
}

export function enableTotp(code: string): Promise<RecoveryCodesResult> {
  return apiFetch<RecoveryCodesResult>('/api/security/totp/enable', {
    method: 'POST',
    requireCsrf: true,
    body: JSON.stringify({ code: code.trim() }),
  });
}

export function disableTotp(): Promise<SecurityStatus> {
  return apiFetch<SecurityStatus>('/api/security/totp', { method: 'DELETE', requireCsrf: true });
}

export function regenerateRecoveryCodes(): Promise<RecoveryCodesResult> {
  return apiFetch<RecoveryCodesResult>('/api/security/recovery-codes', { method: 'POST', requireCsrf: true });
}

export function loginWithPassword(username: string, password: string): Promise<LoginResult> {
  return apiFetch<LoginResult>('/api/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  });
}

export function completeMfaLogin(
  mfaToken: string,
  input: { code?: string; recoveryCode?: string },
): Promise<LoginResult> {
  return apiFetch<LoginResult>('/api/login/mfa', {
    method: 'POST',
    body: JSON.stringify({
      mfa_token: mfaToken,
      code: input.code?.trim() || undefined,
      recovery_code: input.recoveryCode?.trim() || undefined,
    }),
  });
}

export function loginWithRecoveryCode(
  username: string,
  recoveryCode: string,
): Promise<{ message: string; user: User; recovery_codes_remaining: number }> {
  return apiFetch('/api/login/recovery', {
    method: 'POST',
    body: JSON.stringify({ username, recovery_code: recoveryCode }),
  });
}
