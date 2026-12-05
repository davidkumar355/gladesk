import { useState, type FormEvent } from 'react';
import { apiFetch, ApiError, setAuthSession } from '../api/client';
import type { User } from '../types';

interface MyAccountPageProps {
  user: User;
  onUserUpdated: (user: User) => void;
}

function getPasswordStrengthHint(pw: string): { label: string; colorClass: string } {
  if (!pw) return { label: 'Minimum 8 characters', colorClass: 'text-muted' };
  if (pw.length < 8) return { label: 'Too short (need at least 8 characters)', colorClass: 'text-error' };
  const hasDigits = /\d/.test(pw);
  const hasLetters = /[a-zA-Z]/.test(pw);
  const hasSymbols = /[^a-zA-Z0-9]/.test(pw);
  if (pw.length >= 12 && hasDigits && hasLetters && hasSymbols) {
    return { label: 'Strong password', colorClass: 'text-primary' };
  }
  if (pw.length >= 10 && ((hasDigits && hasLetters) || hasSymbols)) {
    return { label: 'Good password', colorClass: 'text-primary' };
  }
  return { label: 'Acceptable (longer with mixed characters is stronger)', colorClass: 'text-warning' };
}

export function MyAccountPage({ user, onUserUpdated }: MyAccountPageProps) {
  // Change Username state
  const [newUsername, setNewUsername] = useState(user.username);
  const [usernamePassword, setUsernamePassword] = useState('');
  const [usernameLoading, setUsernameLoading] = useState(false);
  const [usernameMsg, setUsernameMsg] = useState<string | null>(null);
  const [usernameErr, setUsernameErr] = useState<string | null>(null);

  // Change Password state
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [pwLoading, setPwLoading] = useState(false);
  const [pwMsg, setPwMsg] = useState<string | null>(null);
  const [pwErr, setPwErr] = useState<string | null>(null);

  const strength = getPasswordStrengthHint(newPassword);

  async function handleUsernameSubmit(e: FormEvent) {
    e.preventDefault();
    setUsernameErr(null);
    setUsernameMsg(null);
    setUsernameLoading(true);
    try {
      const res = await apiFetch<{ access_token: string; user: User }>('/api/account/username', {
        method: 'PATCH',
        body: JSON.stringify({
          new_username: newUsername.trim(),
          current_password: usernamePassword,
        }),
      });
      setAuthSession(res.access_token, res.user);
      onUserUpdated(res.user);
      setUsernamePassword('');
      setUsernameMsg(`Username updated to @${res.user.username}.`);
    } catch (err) {
      setUsernameErr(err instanceof ApiError ? err.message : 'Failed to update username.');
    } finally {
      setUsernameLoading(false);
    }
  }

  async function handlePasswordSubmit(e: FormEvent) {
    e.preventDefault();
    setPwErr(null);
    setPwMsg(null);

    if (newPassword !== confirmPassword) {
      setPwErr('New password and confirmation do not match.');
      return;
    }

    setPwLoading(true);
    try {
      const res = await apiFetch<{ access_token: string; user: User }>('/api/account/password', {
        method: 'PATCH',
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      });
      setAuthSession(res.access_token, res.user);
      onUserUpdated(res.user);
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setPwMsg('Password updated. All other active sessions have been signed out.');
    } catch (err) {
      setPwErr(err instanceof ApiError ? err.message : 'Failed to update password.');
    } finally {
      setPwLoading(false);
    }
  }

  return (
    <main className="px-4 pt-4 flex flex-col gap-5 max-w-xl mx-auto w-full">
      <div>
        <h1 className="font-headline text-[24px] font-bold text-on-surface">My Account</h1>
        <p className="text-[13px] text-muted">
          Signed in as <span className="text-on-surface font-semibold">{user.name}</span> (@{user.username}) · {user.role}
        </p>
      </div>

      {user.must_change_password && (
        <div className="px-4 py-3 rounded-lg bg-warning-surface border border-warning/40 text-warning text-[13px] font-semibold">
          Action required: please change your temporary/default password before accessing the rest of the app.
        </div>
      )}

      {/* Change Password */}
      <form
        onSubmit={handlePasswordSubmit}
        className="bg-surface-card border border-border rounded-lg p-4 flex flex-col gap-3.5"
      >
        <h2 className="font-headline text-[17px] font-bold text-on-surface">Change Password</h2>

        <div className="flex flex-col gap-1">
          <label className="text-[11px] font-label font-bold text-muted uppercase">
            Current Password
          </label>
          <input
            type="password"
            required
            autoComplete="current-password"
            value={currentPassword}
            onChange={(e) => setCurrentPassword(e.target.value)}
            className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px]"
          />
        </div>

        <div className="flex flex-col gap-1">
          <label className="text-[11px] font-label font-bold text-muted uppercase">
            New Password
          </label>
          <input
            type="password"
            required
            minLength={8}
            autoComplete="new-password"
            value={newPassword}
            onChange={(e) => setNewPassword(e.target.value)}
            className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px]"
          />
          <span className={`text-[12px] ${strength.colorClass}`}>{strength.label}</span>
        </div>

        <div className="flex flex-col gap-1">
          <label className="text-[11px] font-label font-bold text-muted uppercase">
            Confirm New Password
          </label>
          <input
            type="password"
            required
            minLength={8}
            autoComplete="new-password"
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px]"
          />
        </div>

        {pwErr && (
          <div className="px-3 py-2 rounded bg-error-surface border border-error text-[13px] text-on-error-surface">
            {pwErr}
          </div>
        )}
        {pwMsg && (
          <div className="px-3 py-2 rounded bg-primary-muted border border-primary/40 text-[13px] text-primary">
            {pwMsg}
          </div>
        )}

        <button
          type="submit"
          disabled={pwLoading}
          className="min-h-[48px] px-5 rounded bg-primary text-on-primary font-label text-[14px] font-bold hover:brightness-110 disabled:opacity-50"
        >
          {pwLoading ? 'Updating...' : 'Update Password'}
        </button>
      </form>

      {/* Change Username */}
      <form
        onSubmit={handleUsernameSubmit}
        className={`bg-surface-card border border-border rounded-lg p-4 flex flex-col gap-3.5 ${
          user.must_change_password ? 'opacity-60 pointer-events-none' : ''
        }`}
      >
        <div>
          <h2 className="font-headline text-[17px] font-bold text-on-surface">Change Username</h2>
          <p className="text-[12px] text-muted">
            4–30 characters: letters, numbers, underscore (_), or dot (.)
          </p>
        </div>

        <div className="flex flex-col gap-1">
          <label className="text-[11px] font-label font-bold text-muted uppercase">
            New Username
          </label>
          <input
            type="text"
            required
            minLength={4}
            maxLength={30}
            value={newUsername}
            onChange={(e) => setNewUsername(e.target.value)}
            className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px]"
          />
        </div>

        <div className="flex flex-col gap-1">
          <label className="text-[11px] font-label font-bold text-muted uppercase">
            Current Password (to confirm)
          </label>
          <input
            type="password"
            required
            autoComplete="current-password"
            value={usernamePassword}
            onChange={(e) => setUsernamePassword(e.target.value)}
            className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px]"
          />
        </div>

        {usernameErr && (
          <div className="px-3 py-2 rounded bg-error-surface border border-error text-[13px] text-on-error-surface">
            {usernameErr}
          </div>
        )}
        {usernameMsg && (
          <div className="px-3 py-2 rounded bg-primary-muted border border-primary/40 text-[13px] text-primary">
            {usernameMsg}
          </div>
        )}

        <button
          type="submit"
          disabled={usernameLoading || user.must_change_password}
          className="min-h-[48px] px-5 rounded bg-surface-input border border-border hover:border-primary text-on-surface font-label text-[14px] font-bold disabled:opacity-50"
        >
          {usernameLoading ? 'Saving...' : 'Update Username'}
        </button>
      </form>
    </main>
  );
}
