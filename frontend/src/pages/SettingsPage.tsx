import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { apiFetch, ApiError, downloadAuthorizedFile } from '../api/client';
import { BiometricDeviceSettingsPanel } from '../components/BiometricDeviceSettingsPanel';
import type { MessagingChannel, Plan, RenewalMode, SettingsData, User } from '../types';
import { formatDateTimeIST, formatINR } from '../utils/format';

interface SettingsPageProps {
  currentUser: User;
}

export function SettingsPage({ currentUser }: SettingsPageProps) {
  const [settings, setSettings] = useState<SettingsData | null>(null);
  const [plans, setPlans] = useState<Plan[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [missingEnvVars, setMissingEnvVars] = useState<string[]>([]);

  // Editable form state
  const [gymName, setGymName] = useState('');
  const [gymPhone, setGymPhone] = useState('');
  const [graceDays, setGraceDays] = useState('0');
  const [reminderDays, setReminderDays] = useState('5,2');
  const [renewalMode, setRenewalMode] = useState<RenewalMode>('EXTEND_FROM_EXPIRY');
  const [channel, setChannel] = useState<MessagingChannel>('link');
  const [templates, setTemplates] = useState<Record<string, string>>({});
  const [apiNames, setApiNames] = useState<Record<string, string>>({});

  // Test message & staff creation
  const [testPhone, setTestPhone] = useState('');
  const [testResult, setTestResult] = useState<string | null>(null);
  const [newStaffName, setNewStaffName] = useState('');
  const [newStaffUsername, setNewStaffUsername] = useState('');
  const [newStaffPassword, setNewStaffPassword] = useState('');
  const [newStaffRole, setNewStaffRole] = useState<'OWNER' | 'STAFF'>('OWNER');
  const [editingUserId, setEditingUserId] = useState<number | null>(null);
  const [editUserName, setEditUserName] = useState('');
  const [editUserUsername, setEditUserUsername] = useState('');
  const [editUserRole, setEditUserRole] = useState<'OWNER' | 'STAFF'>('OWNER');
  const [resetUserId, setResetUserId] = useState<number | null>(null);
  const [tempPassword, setTempPassword] = useState('');

  const loadAll = useCallback(async () => {
    try {
      const [s, p, u] = await Promise.all([
        apiFetch<SettingsData>('/api/settings'),
        apiFetch<Plan[]>('/api/plans?include_inactive=true'),
        apiFetch<User[]>('/api/users'),
      ]);
      setSettings(s);
      setPlans(p);
      setUsers(u);
      setGymName(s.gym_name);
      setGymPhone(s.gym_phone);
      setGraceDays(String(s.grace_period_days));
      setReminderDays(s.reminder_days_before);
      setRenewalMode(s.renewal_mode);
      setChannel(s.messaging_channel);
      setTemplates(s.whatsapp_templates);
      setApiNames(s.api_template_names);
      setMissingEnvVars(s.missing_whatsapp_env_vars);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load settings');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  async function handleSaveSettings(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setToast(null);
    try {
      const updated = await apiFetch<SettingsData>('/api/settings', {
        method: 'PATCH',
        body: JSON.stringify({
          gym_name: gymName.trim(),
          gym_phone: gymPhone.trim(),
          grace_period_days: Number(graceDays) || 0,
          reminder_days_before: reminderDays.trim(),
          renewal_mode: renewalMode,
          messaging_channel: channel,
          whatsapp_templates: templates,
          api_template_names: apiNames,
        }),
      });
      setSettings(updated);
      setChannel(updated.messaging_channel);
      setToast('Settings saved.');
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
        if (err.detail && typeof err.detail === 'object' && 'missing_env_vars' in err.detail) {
          setMissingEnvVars((err.detail as { missing_env_vars: string[] }).missing_env_vars);
          setChannel('link');
        }
      }
    }
  }

  async function handlePlanPriceChange(plan: Plan, newPriceRaw: string) {
    const price = Math.max(0, Number(newPriceRaw.replace(/[^0-9]/g, '')) || 0);
    await apiFetch(`/api/plans/${plan.id}`, {
      method: 'PATCH',
      body: JSON.stringify({ price }),
    });
    setToast(`Updated ${plan.name} price to ${formatINR(price)}.`);
    await loadAll();
  }

  async function handleSendTestMessage() {
    setTestResult(null);
    setError(null);
    try {
      const res = await apiFetch<{
        success: boolean;
        provider_message_id: string | null;
        error_code: string | null;
        error_message: string | null;
      }>('/api/settings/test-message', {
        method: 'POST',
        body: JSON.stringify({ phone: testPhone }),
      });
      if (res.success) {
        setTestResult(`Sent! wamid: ${res.provider_message_id}`);
      } else {
        setTestResult(`Failed (${res.error_code}): ${res.error_message}`);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Test send failed');
    }
  }

  async function handleCreateStaff(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await apiFetch('/api/users', {
        method: 'POST',
        body: JSON.stringify({
          name: newStaffName.trim(),
          username: newStaffUsername.trim(),
          password: newStaffPassword,
          role: newStaffRole,
        }),
      });
      setNewStaffName('');
      setNewStaffUsername('');
      setNewStaffPassword('');
      setNewStaffRole('OWNER');
      setToast('Account created.');
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not create staff user');
    }
  }

  async function handleToggleUser(u: User) {
    setError(null);
    setToast(null);
    try {
      await apiFetch(`/api/users/${u.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ is_active: !u.is_active }),
      });
      setToast(`${u.name} is now ${!u.is_active ? 'active' : 'inactive'}.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to update staff status.');
    }
  }

  async function handleSaveStaffEdit(e: FormEvent, userId: number) {
    e.preventDefault();
    setError(null);
    setToast(null);
    try {
      await apiFetch(`/api/users/${userId}`, {
        method: 'PATCH',
        body: JSON.stringify({
          name: editUserName.trim(),
          username: editUserUsername.trim(),
          role: editUserRole,
        }),
      });
      setEditingUserId(null);
      setToast('Account updated.');
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to update staff account.');
    }
  }

  async function handleResetStaffPassword(e: FormEvent, userId: number) {
    e.preventDefault();
    setError(null);
    setToast(null);
    try {
      await apiFetch(`/api/users/${userId}/reset-password`, {
        method: 'POST',
        body: JSON.stringify({ temporary_password: tempPassword }),
      });
      setResetUserId(null);
      setTempPassword('');
      setToast('Temporary password set. User must change it on next login.');
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to reset password.');
    }
  }

  if (loading || !settings) {
    return <div className="px-4 py-8 text-[14px] text-muted">Loading settings...</div>;
  }

  return (
    <main className="px-4 pt-4 flex flex-col gap-5">
      <div className="flex items-center justify-between gap-2">
        <h1 className="font-headline text-[24px] font-bold text-on-surface">Settings</h1>
        <button
          type="button"
          onClick={() => downloadAuthorizedFile('/api/backups/download', 'gymdesk-backup.db')}
          className="inline-flex items-center gap-1.5 min-h-[44px] px-3.5 rounded bg-surface-card border border-border hover:border-primary/60 text-[12px] font-label font-bold text-on-surface"
        >
          <span className="material-symbols-outlined text-[18px] text-primary">download</span>
          <span>Download Backup</span>
        </button>
      </div>

      {toast && (
        <div className="px-3.5 py-2.5 rounded bg-primary-muted border border-primary/40 text-[13px] text-primary">
          {toast}
        </div>
      )}
      {error && (
        <div className="px-3.5 py-2.5 rounded bg-error-surface border border-error text-[13px] text-on-error-surface">
          {error}
        </div>
      )}

      {/* Core Gym & Messaging Settings */}
      <form onSubmit={handleSaveSettings} className="bg-surface-card border border-border rounded-lg p-4 flex flex-col gap-4">
        <h2 className="font-headline text-[17px] font-bold text-on-surface">Gym &amp; Reminder Rules</h2>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div className="flex flex-col gap-1">
            <label className="text-[11px] font-label font-bold text-muted uppercase">Gym Name</label>
            <input
              type="text"
              value={gymName}
              onChange={(e) => setGymName(e.target.value)}
              className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px]"
            />
          </div>
          <div className="flex flex-col gap-1">
            <label className="text-[11px] font-label font-bold text-muted uppercase">Gym Phone (+91)</label>
            <input
              type="text"
              value={gymPhone}
              onChange={(e) => setGymPhone(e.target.value)}
              className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px] tabular-nums"
            />
          </div>
          <div className="flex flex-col gap-1">
            <label className="text-[11px] font-label font-bold text-muted uppercase">Reminder Days Before</label>
            <input
              type="text"
              value={reminderDays}
              onChange={(e) => setReminderDays(e.target.value)}
              placeholder="5,2"
              className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px]"
            />
          </div>
          <div className="flex flex-col gap-1">
            <label className="text-[11px] font-label font-bold text-muted uppercase">Grace Period (Days)</label>
            <input
              type="number"
              min={0}
              max={60}
              value={graceDays}
              onChange={(e) => setGraceDays(e.target.value)}
              className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px] tabular-nums"
            />
          </div>
        </div>

        <div className="flex flex-col gap-1.5">
          <span className="text-[11px] font-label font-bold text-muted uppercase">Renewal Mode</span>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
            {(
              [
                { key: 'EXTEND_FROM_EXPIRY', label: 'Extend from Expiry (no days lost)' },
                { key: 'RESTART_FROM_PAYMENT_DATE', label: 'Restart from Payment Date' },
              ] as const
            ).map((opt) => (
              <button
                key={opt.key}
                type="button"
                onClick={() => setRenewalMode(opt.key)}
                className={`min-h-[44px] px-3 rounded text-left text-[13px] font-semibold border transition-colors ${
                  renewalMode === opt.key
                    ? 'bg-primary-muted border-primary text-primary'
                    : 'bg-surface-input border-border text-muted'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
        </div>

        {/* Messaging Channel Toggle */}
        <div className="pt-2 border-t border-border flex flex-col gap-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] font-label font-bold text-muted uppercase">
              WhatsApp Messaging Channel
            </span>
            <span className="text-[12px] text-muted">
              Last webhook: {settings.last_webhook_at ? formatDateTimeIST(settings.last_webhook_at) : 'Never'}
            </span>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => setChannel('link')}
              className={`min-h-[44px] px-3 rounded font-label text-[13px] font-bold ${
                channel === 'link'
                  ? 'bg-primary text-on-primary'
                  : 'bg-surface-input border border-border text-muted'
              }`}
            >
              Link Mode (wa.me, Free)
            </button>
            <button
              type="button"
              onClick={() => setChannel('api')}
              className={`min-h-[44px] px-3 rounded font-label text-[13px] font-bold ${
                channel === 'api'
                  ? 'bg-primary text-on-primary'
                  : 'bg-surface-input border border-border text-muted'
              }`}
            >
              Meta Cloud API
            </button>
          </div>

          {missingEnvVars.length > 0 && (
            <p className="text-[12px] text-warning bg-warning-surface border border-warning/30 rounded px-3 py-2">
              Missing env vars for API mode: {missingEnvVars.join(', ')}
            </p>
          )}
        </div>

        {/* Link Mode Templates */}
        <div className="pt-2 border-t border-border flex flex-col gap-2.5">
          <span className="text-[11px] font-label font-bold text-muted uppercase">
            Link Mode Templates (Placeholders: {'{name}'}, {'{expiry_date}'}, {'{gym_name}'}, {'{plan}'}, {'{amount}'}, {'{days_left}'})
          </span>
          {['T_MINUS_5', 'T_MINUS_2', 'EXPIRY_DAY', 'OVERDUE_3'].map((key) => (
            <div key={key} className="flex flex-col gap-1">
              <div className="flex items-center justify-between gap-2">
                <label className="text-[11px] font-label font-bold text-primary">{key}</label>
                <input
                  type="text"
                  value={apiNames[key] || ''}
                  onChange={(e) => setApiNames((prev) => ({ ...prev, [key]: e.target.value }))}
                  placeholder="Meta template name"
                  title="Meta Cloud API template name"
                  className="min-h-[34px] px-2.5 rounded bg-surface-input border border-border text-[12px] text-muted w-48"
                />
              </div>
              <textarea
                rows={2}
                value={templates[key] || ''}
                onChange={(e) => setTemplates((prev) => ({ ...prev, [key]: e.target.value }))}
                className="w-full p-2.5 rounded bg-surface-input border border-border text-[13px] text-on-surface-input focus:border-primary focus:outline-none"
              />
            </div>
          ))}
        </div>

        <button
          type="submit"
          className="min-h-[48px] px-5 rounded bg-primary text-on-primary font-label text-[14px] font-bold hover:brightness-110"
        >
          Save Settings
        </button>
      </form>

      {/* Send Test Message (API Mode) */}
      <section className="bg-surface-card border border-border rounded-lg p-4 flex flex-col gap-3">
        <h2 className="font-headline text-[17px] font-bold text-on-surface">
          Test WhatsApp Cloud API Message
        </h2>
        <div className="flex gap-2">
          <input
            type="tel"
            value={testPhone}
            onChange={(e) => setTestPhone(e.target.value)}
            placeholder="+91 9876543210"
            className="flex-1 min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px] tabular-nums"
          />
          <button
            type="button"
            onClick={handleSendTestMessage}
            className="min-h-[44px] px-4 rounded bg-primary text-on-primary font-label text-[13px] font-bold"
          >
            Send test message
          </button>
        </div>
        {testResult && <p className="text-[13px] text-muted">{testResult}</p>}
      </section>

      {/* Plans & Prices */}
      <section className="bg-surface-card border border-border rounded-lg p-4 flex flex-col gap-3">
        <h2 className="font-headline text-[17px] font-bold text-on-surface">Plans &amp; Prices</h2>
        <div className="divide-y divide-border">
          {plans.map((plan) => (
            <div key={plan.id} className="py-2.5 flex items-center justify-between gap-3">
              <div>
                <p className="font-title text-[15px] font-bold text-on-surface">{plan.name}</p>
                <p className="text-[12px] text-muted">{plan.duration_days} days</p>
              </div>
              <div className="flex items-center gap-2">
                <input
                  type="number"
                  defaultValue={plan.price}
                  onBlur={(e) => {
                    if (Number(e.target.value) !== plan.price) {
                      handlePlanPriceChange(plan, e.target.value);
                    }
                  }}
                  className="w-28 min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px] font-bold tabular-nums text-right"
                />
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Partner & Staff Accounts */}
      <section className="bg-surface-card border border-border rounded-lg p-4 flex flex-col gap-3">
        <h2 className="font-headline text-[17px] font-bold text-on-surface">Partner &amp; Staff Accounts</h2>
        <div className="divide-y divide-border">
          {users.map((u) => {
            const isSelf = u.id === currentUser.id;
            const isEditing = editingUserId === u.id;
            const isResetting = resetUserId === u.id;
            return (
              <div key={u.id} className="py-3 flex flex-col gap-2">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div>
                    <p className="text-[14px] font-semibold text-on-surface">
                      {u.name}{' '}
                      <span className="text-[12px] text-muted">(@{u.username})</span>
                      {!u.is_active && (
                        <span className="ml-1.5 text-[11px] text-warning">(inactive)</span>
                      )}
                    </p>
                    <p className="text-[11px] font-label uppercase text-primary">
                      {u.role}
                      {u.must_change_password ? ' · TEMP PASSWORD PENDING' : ''}
                    </p>
                  </div>

                  <div className="flex items-center gap-1.5 flex-wrap">
                    <button
                      type="button"
                      onClick={() => {
                        if (isEditing) {
                          setEditingUserId(null);
                        } else {
                          setEditingUserId(u.id);
                          setEditUserName(u.name);
                          setEditUserUsername(u.username);
                          setEditUserRole(u.role);
                          setResetUserId(null);
                        }
                      }}
                      className="min-h-[38px] px-2.5 rounded bg-surface-input border border-border text-[12px] font-label font-semibold text-on-surface"
                    >
                      {isEditing ? 'Cancel' : 'Edit'}
                    </button>

                    <button
                      type="button"
                      onClick={() => {
                        if (isResetting) {
                          setResetUserId(null);
                        } else {
                          setResetUserId(u.id);
                          setTempPassword('');
                          setEditingUserId(null);
                        }
                      }}
                      className="min-h-[38px] px-2.5 rounded bg-surface-input border border-border text-[12px] font-label font-semibold text-warning"
                    >
                      {isResetting ? 'Cancel' : 'Reset Password'}
                    </button>

                    <button
                      type="button"
                      disabled={isSelf}
                      title={isSelf ? 'You cannot deactivate your own account' : undefined}
                      onClick={() => handleToggleUser(u)}
                      className={`min-h-[38px] px-3 rounded font-label text-[12px] font-bold border disabled:opacity-40 ${
                        u.is_active
                          ? 'bg-primary-muted border-primary/30 text-primary'
                          : 'bg-error-surface border-error/40 text-on-error-surface'
                      }`}
                    >
                      {u.is_active ? 'Active' : 'Inactive'}
                    </button>
                  </div>
                </div>

                {isEditing && (
                  <form
                    onSubmit={(e) => handleSaveStaffEdit(e, u.id)}
                    className="grid grid-cols-1 md:grid-cols-4 gap-2 pt-1"
                  >
                    <input
                      type="text"
                      required
                      value={editUserName}
                      onChange={(e) => setEditUserName(e.target.value)}
                      placeholder="Full name"
                      className="min-h-[42px] px-3 rounded bg-surface-input border border-border text-[13px]"
                    />
                    <input
                      type="text"
                      required
                      minLength={4}
                      maxLength={30}
                      value={editUserUsername}
                      onChange={(e) => setEditUserUsername(e.target.value)}
                      placeholder="Username"
                      className="min-h-[42px] px-3 rounded bg-surface-input border border-border text-[13px]"
                    />
                    <select
                      value={editUserRole}
                      onChange={(e) => setEditUserRole(e.target.value as 'OWNER' | 'STAFF')}
                      className="min-h-[42px] px-3 rounded bg-surface-input border border-border text-[13px]"
                    >
                      <option value="OWNER">OWNER (Full Access)</option>
                      <option value="STAFF">STAFF</option>
                    </select>
                    <button
                      type="submit"
                      className="min-h-[42px] px-4 rounded bg-primary text-on-primary font-label text-[13px] font-bold"
                    >
                      Save User
                    </button>
                  </form>
                )}

                {isResetting && (
                  <form
                    onSubmit={(e) => handleResetStaffPassword(e, u.id)}
                    className="flex gap-2 pt-1"
                  >
                    <input
                      type="password"
                      required
                      minLength={8}
                      value={tempPassword}
                      onChange={(e) => setTempPassword(e.target.value)}
                      placeholder="Temporary password (min 8 chars)"
                      className="flex-1 min-h-[42px] px-3 rounded bg-surface-input border border-warning text-[13px]"
                    />
                    <button
                      type="submit"
                      className="min-h-[42px] px-4 rounded bg-warning text-on-warning font-label text-[13px] font-bold"
                    >
                      Set Temp Password
                    </button>
                  </form>
                )}
              </div>
            );
          })}
        </div>

        <form onSubmit={handleCreateStaff} className="pt-2 border-t border-border grid grid-cols-1 md:grid-cols-5 gap-2">
          <input
            type="text"
            required
            placeholder="Name"
            value={newStaffName}
            onChange={(e) => setNewStaffName(e.target.value)}
            className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[13px]"
          />
          <input
            type="text"
            required
            minLength={4}
            maxLength={30}
            placeholder="Username"
            value={newStaffUsername}
            onChange={(e) => setNewStaffUsername(e.target.value)}
            className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[13px]"
          />
          <input
            type="password"
            required
            minLength={8}
            placeholder="Password (min 8)"
            value={newStaffPassword}
            onChange={(e) => setNewStaffPassword(e.target.value)}
            className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[13px]"
          />
          <select
            value={newStaffRole}
            onChange={(e) => setNewStaffRole(e.target.value as 'OWNER' | 'STAFF')}
            className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[13px]"
          >
            <option value="OWNER">OWNER (Partner)</option>
            <option value="STAFF">STAFF</option>
          </select>
          <button
            type="submit"
            className="min-h-[44px] px-4 rounded bg-primary text-on-primary font-label text-[13px] font-bold"
          >
            Add Account
          </button>
        </form>
      </section>

      <BiometricDeviceSettingsPanel />
    </main>
  );
}
