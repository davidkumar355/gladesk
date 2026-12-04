import { useState, type FormEvent } from 'react';
import { apiFetch, ApiError, setAuthSession } from '../api/client';
import type { User } from '../types';

interface LoginPageProps {
  onSuccess: (user: User) => void;
}

export function LoginPage({ onSuccess }: LoginPageProps) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const data = await apiFetch<{ access_token: string; user: User }>('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ username: username.trim(), password }),
      });
      setAuthSession(data.access_token, data.user);
      onSuccess(data.user);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to sign in');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen w-full bg-surface flex items-center justify-center px-4">
      <div className="w-full max-w-[390px] bg-surface-card border border-border rounded-lg p-6 flex flex-col gap-6">
        <div className="flex flex-col gap-1">
          <div className="inline-flex items-baseline">
            <span className="font-headline text-[32px] font-extrabold text-on-surface tracking-tight">
              Glad
            </span>
            <span className="font-headline text-[32px] font-extrabold text-primary tracking-tight">
              esk
            </span>
          </div>
          <p className="text-[14px] text-muted">
            Reception desk membership &amp; WhatsApp renewal manager
          </p>
        </div>

        <form onSubmit={handleSubmit} className="flex flex-col gap-4">
          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="login-username"
              className="font-label text-[11px] font-bold text-muted uppercase tracking-wider"
            >
              Username
            </label>
            <input
              id="login-username"
              type="text"
              autoComplete="username"
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="owner or desk"
              className="w-full min-h-[48px] px-3.5 rounded bg-surface-input border border-border text-[14px] text-on-surface-input placeholder:text-muted focus:border-primary focus:ring-1 focus:ring-primary focus:outline-none"
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="login-password"
              className="font-label text-[11px] font-bold text-muted uppercase tracking-wider"
            >
              Password
            </label>
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="w-full min-h-[48px] px-3.5 rounded bg-surface-input border border-border text-[14px] text-on-surface-input placeholder:text-muted focus:border-primary focus:ring-1 focus:ring-primary focus:outline-none"
            />
          </div>

          {error && (
            <div className="px-3 py-2.5 rounded bg-error-surface border border-error text-[13px] text-on-error-surface">
              {error}
            </div>
          )}

          <button
            type="submit"
            disabled={loading}
            className="w-full min-h-[52px] px-5 rounded bg-primary text-on-primary font-label text-[14px] font-bold hover:brightness-110 active:scale-[0.98] disabled:opacity-50"
          >
            {loading ? 'Signing in...' : 'Sign In'}
          </button>
        </form>
      </div>
    </div>
  );
}
