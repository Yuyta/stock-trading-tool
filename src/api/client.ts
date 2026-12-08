const API_BASE = (import.meta.env.VITE_API_URL as string) || '';

export function getApiBase(): string {
  return API_BASE;
}

function getCookie(name: string): string | null {
  if (typeof document === 'undefined') return null;
  const cookies = document.cookie ? document.cookie.split('; ') : [];
  for (const cookie of cookies) {
    const idx = cookie.indexOf('=');
    if (idx === -1) continue;
    const key = decodeURIComponent(cookie.slice(0, idx));
    if (key === name) {
      return decodeURIComponent(cookie.slice(idx + 1));
    }
  }
  return null;
}

async function ensureCsrfToken(): Promise<string | null> {
  const existing = getCookie('csrf_token');
  if (existing) return existing;
  try {
    const resp = await fetch(`${API_BASE}/api/csrf`, { credentials: 'include' });
    if (resp.ok) {
      const data = await resp.json();
      return data.csrf_token || getCookie('csrf_token');
    }
  } catch {
    // テスト環境やオフライン時は無視
  }
  return getCookie('csrf_token');
}

function formatErrorDetail(detail: unknown, fallback: string): string {
  if (typeof detail === 'string' && detail.trim()) {
    return detail;
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0];
    if (first && typeof first === 'object' && 'msg' in first) {
      const msg = String((first as { msg: unknown }).msg);
      return msg.replace(/^Value error,\s*/i, '');
    }
  }
  return fallback;
}

/** HTTP ステータスを保持する API エラー（401 などを呼び出し側で判別するため） */
export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export function isUnauthorized(err: unknown): boolean {
  return err instanceof ApiError && err.status === 401;
}

export interface ApiFetchOptions extends RequestInit {
  requireCsrf?: boolean;
}

export async function apiFetch<T = unknown>(
  path: string,
  options: ApiFetchOptions = {},
): Promise<T> {
  const { requireCsrf = false, headers: customHeaders, ...rest } = options;
  const method = (rest.method || 'GET').toUpperCase();
  const headers = new Headers(customHeaders);

  if (rest.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  if (requireCsrf && ['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
    const csrfToken = await ensureCsrfToken();
    if (csrfToken) {
      headers.set('X-CSRF-Token', csrfToken);
    }
  }

  const resp = await fetch(`${API_BASE}${path}`, {
    ...rest,
    method,
    headers,
    credentials: 'include',
  });

  if (!resp.ok) {
    let message = `通信エラー (HTTP ${resp.status})`;
    try {
      const errJson = await resp.json();
      message = formatErrorDetail(errJson?.detail, message);
    } catch {
      // JSONでない場合
    }
    throw new ApiError(message, resp.status);
  }

  if (resp.status === 204) {
    return undefined as T;
  }

  return (await resp.json()) as T;
}
