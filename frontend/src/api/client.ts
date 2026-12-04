import type { User } from '../types';

const TOKEN_KEY = 'gladesk_token';
const USER_KEY = 'gladesk_user';

export class ApiError extends Error {
  status: number;
  detail: unknown;

  constructor(message: string, status: number, detail: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

export function getStoredToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function getStoredUser(): User | null {
  const raw = localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as User;
  } catch {
    return null;
  }
}

export function setAuthSession(token: string, user: User): void {
  localStorage.setItem(TOKEN_KEY, token);
  localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function clearAuthSession(): void {
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(USER_KEY);
}

export async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const resp = await fetch(path, { ...options, headers });

  if (resp.status === 401 && !path.startsWith('/api/auth/login')) {
    clearAuthSession();
    window.location.href = '/login';
    throw new ApiError('Session expired. Please log in again.', 401, null);
  }

  if (!resp.ok) {
    let payload: unknown = null;
    let msg = `Request failed (${resp.status})`;
    try {
      payload = await resp.json();
      if (payload && typeof payload === 'object' && 'detail' in payload) {
        const d = (payload as { detail: unknown }).detail;
        if (typeof d === 'string') {
          msg = d;
        } else if (d && typeof d === 'object' && 'message' in d) {
          msg = String((d as { message: unknown }).message);
        }
      }
    } catch {
      msg = await resp.text();
    }
    throw new ApiError(msg, resp.status, (payload as { detail?: unknown })?.detail ?? payload);
  }

  if (resp.status === 204) {
    return undefined as T;
  }
  return (await resp.json()) as T;
}

export async function downloadAuthorizedFile(path: string, fallbackName: string): Promise<void> {
  const token = getStoredToken();
  const resp = await fetch(path, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!resp.ok) {
    throw new Error(`Download failed (${resp.status})`);
  }
  const blob = await resp.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  const cd = resp.headers.get('Content-Disposition') || '';
  const match = cd.match(/filename="?([^"]+)"?/i);
  link.href = url;
  link.download = match ? match[1] : fallbackName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
