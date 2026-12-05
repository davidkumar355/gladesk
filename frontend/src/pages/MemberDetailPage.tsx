import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { apiFetch, ApiError } from '../api/client';
import { RenewSheet, type RenewTarget } from '../components/RenewSheet';
import { StatusBadge } from '../components/StatusBadge';
import type { MemberDetail, User } from '../types';
import {
  formatDateIST,
  formatDateTimeIST,
  formatDaysDelta,
  formatINR,
  formatPhoneDisplay,
} from '../utils/format';

interface MemberDetailPageProps {
  user: User;
}

export function MemberDetailPage({ user }: MemberDetailPageProps) {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [member, setMember] = useState<MemberDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [renewTarget, setRenewTarget] = useState<RenewTarget | null>(null);
  const [editing, setEditing] = useState(false);

  const [editName, setEditName] = useState('');
  const [editCode, setEditCode] = useState('');
  const [editPhone, setEditPhone] = useState('');
  const [editNotes, setEditNotes] = useState('');
  const [editOptIn, setEditOptIn] = useState(true);

  const loadMember = useCallback(async () => {
    if (!id) return;
    try {
      const data = await apiFetch<MemberDetail>(`/api/members/${id}`);
      setMember(data);
      setEditName(data.full_name);
      setEditCode(data.user_code ? String(data.user_code) : '');
      setEditPhone(data.phone ?? '');
      setEditNotes(data.notes);
      setEditOptIn(data.whatsapp_opt_in);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Member not found');
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    loadMember();
  }, [loadMember]);

  async function handleFreezeToggle() {
    if (!member?.current_membership) return;
    const isFrozen = member.current_membership.status_override === 'FROZEN';
    await apiFetch(`/api/members/${member.id}/${isFrozen ? 'unfreeze' : 'freeze'}`, {
      method: 'POST',
    });
    await loadMember();
  }

  async function handleArchive() {
    if (!member) return;
    if (!window.confirm(`Archive ${member.full_name}? Their records will be preserved.`)) return;
    await apiFetch(`/api/members/${member.id}`, { method: 'DELETE' });
    navigate('/members');
  }

  async function handleSendWhatsApp() {
    if (!member) return;
    const res = await apiFetch<{ wa_url: string }>('/api/reminders/direct-link', {
      method: 'POST',
      body: JSON.stringify({ member_id: member.id }),
    });
    window.open(res.wa_url, '_blank', 'noopener,noreferrer');
  }

  async function handleSaveEdit(e: FormEvent) {
    e.preventDefault();
    if (!member) return;
    setError(null);
    try {
      await apiFetch(`/api/members/${member.id}`, {
        method: 'PATCH',
        body: JSON.stringify({
          full_name: editName.trim(),
          user_code: editCode.trim() ? Number(editCode.trim()) : null,
          phone: editPhone.trim() ? editPhone.trim() : null,
          notes: editNotes.trim(),
          whatsapp_opt_in: editOptIn,
        }),
      });
      setEditing(false);
      await loadMember();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Update failed');
    }
  }

  if (loading) {
    return <div className="px-4 py-8 text-[14px] text-muted">Loading member profile...</div>;
  }

  if (!member) {
    return (
      <div className="px-4 py-8 text-[14px] text-on-error-surface">
        {error || 'Member not found.'}
      </div>
    );
  }

  const cm = member.current_membership;
  const isFrozen = cm?.status_override === 'FROZEN';

  return (
    <>
      <main className="px-4 pt-3 flex flex-col gap-5">
        {/* Top Back Row */}
        <div className="flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => navigate(-1)}
            className="inline-flex items-center gap-1.5 min-h-[44px] px-3 rounded bg-surface-card border border-border text-muted hover:text-on-surface text-[13px] font-label font-semibold"
          >
            <span className="material-symbols-outlined text-[18px]">arrow_back</span>
            <span>Back</span>
          </button>

          {member.is_archived && (
            <span className="px-2.5 py-1 rounded-full bg-error-surface border border-error/40 text-on-error-surface font-label text-[11px] font-bold uppercase">
              Archived
            </span>
          )}
        </div>

        {/* Profile & Current Membership Card */}
        <section className="bg-surface-card border border-border rounded-lg p-4 flex flex-col gap-4">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              {member.photo_path ? (
                <img
                  src={member.photo_path}
                  alt={member.full_name}
                  className="w-14 h-14 rounded-full object-cover border border-border shrink-0"
                />
              ) : (
                <div className="w-14 h-14 rounded-full bg-surface-input border border-border flex items-center justify-center font-headline text-[20px] font-bold text-primary shrink-0">
                  {member.full_name.slice(0, 1).toUpperCase()}
                </div>
              )}
              <div className="min-w-0 flex flex-col gap-0.5">
                <div className="flex items-center gap-2">
                  <h1 className="font-headline text-[20px] font-bold text-on-surface-card truncate">
                    {member.full_name}
                  </h1>
                  {member.user_code !== null && (
                    <span className="px-1.5 py-0.5 rounded-sm bg-surface-input border border-border text-muted font-label text-[11px] font-bold tabular-nums">
                      #{member.user_code}
                    </span>
                  )}
                </div>
                <p className="text-[13px] text-muted tabular-nums">
                  {formatPhoneDisplay(member.phone)}
                </p>
                <p className="text-[12px] text-muted">
                  Joined {formatDateIST(member.joined_on)} · WhatsApp{' '}
                  {member.whatsapp_opt_in ? 'Opted in' : 'Opted out'}
                </p>
              </div>
            </div>

            {cm && (
              <StatusBadge
                status={cm.computed_status}
                label={cm.computed_status === 'FROZEN' ? 'FROZEN' : cm.computed_status.replace('_', ' ')}
              />
            )}
          </div>

          {cm && (
            <div className="bg-surface-input border border-border rounded p-3 flex items-center justify-between gap-2">
              <div>
                <p className="font-label text-[11px] font-bold text-muted uppercase tracking-wider">
                  Current Plan · {cm.plan_name}
                </p>
                <p className="font-title text-[15px] font-bold text-on-surface tabular-nums">
                  {formatDateIST(cm.start_date)} → {formatDateIST(cm.end_date)}
                </p>
              </div>
              <span className="text-[13px] font-semibold text-muted tabular-nums">
                {cm.computed_status === 'FROZEN' ? 'Frozen' : formatDaysDelta(cm.days_delta)}
              </span>
            </div>
          )}

          {member.notes && (
            <p className="text-[13px] text-muted bg-surface-input/60 rounded px-3 py-2">
              Notes: {member.notes}
            </p>
          )}

          {error && (
            <div className="px-3 py-2 rounded bg-error-surface border border-error text-[13px] text-on-error-surface">
              {error}
            </div>
          )}

          {/* Action Buttons */}
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
            <button
              type="button"
              disabled={member.is_archived}
              onClick={() =>
                setRenewTarget({
                  memberId: member.id,
                  fullName: member.full_name,
                  phone: member.phone,
                  lastPlanId: cm?.plan_id,
                  status: cm?.computed_status,
                  daysDelta: cm?.days_delta,
                })
              }
              className="min-h-[44px] px-3 rounded bg-primary text-on-primary font-label text-[13px] font-bold hover:brightness-110 disabled:opacity-40"
            >
              Renew
            </button>

            <button
              type="button"
              disabled={!member.phone}
              onClick={handleSendWhatsApp}
              className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-on-surface font-label text-[13px] font-semibold hover:border-primary/50 inline-flex items-center justify-center gap-1.5 disabled:opacity-40"
            >
              <span className="material-symbols-outlined text-[16px] text-primary">chat</span>
              <span>Send WhatsApp</span>
            </button>

            <button
              type="button"
              onClick={handleFreezeToggle}
              className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-on-surface font-label text-[13px] font-semibold hover:border-warning/50"
            >
              {isFrozen ? 'Unfreeze' : 'Freeze'}
            </button>

            <button
              type="button"
              onClick={() => setEditing((v) => !v)}
              className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-on-surface font-label text-[13px] font-semibold hover:border-primary/50"
            >
              {editing ? 'Cancel Edit' : 'Edit'}
            </button>

            {member.phone ? (
              <a
                href={`tel:${member.phone}`}
                className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-on-surface font-label text-[13px] font-semibold inline-flex items-center justify-center gap-1.5"
              >
                <span className="material-symbols-outlined text-[16px] text-muted">call</span>
                <span>Call</span>
              </a>
            ) : (
              <span className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-muted font-label text-[13px] font-semibold inline-flex items-center justify-center gap-1.5 opacity-40">
                <span className="material-symbols-outlined text-[16px]">call</span>
                <span>No Phone</span>
              </span>
            )}

            {user.role === 'OWNER' && !member.is_archived && (
              <button
                type="button"
                onClick={handleArchive}
                className="min-h-[44px] px-3 rounded bg-error-surface border border-error/40 text-on-error-surface font-label text-[13px] font-semibold"
              >
                Archive
              </button>
            )}
          </div>

          {editing && (
            <form onSubmit={handleSaveEdit} className="pt-3 border-t border-border flex flex-col gap-3">
              <div className="grid grid-cols-3 gap-2">
                <input
                  type="text"
                  required
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  placeholder="Full Name"
                  className="col-span-2 min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px]"
                />
                <input
                  type="text"
                  inputMode="numeric"
                  value={editCode}
                  onChange={(e) => setEditCode(e.target.value.replace(/[^0-9]/g, ''))}
                  placeholder="#ID"
                  className="col-span-1 min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px] tabular-nums"
                />
              </div>
              <input
                type="tel"
                value={editPhone}
                onChange={(e) => setEditPhone(e.target.value)}
                placeholder="+91 9876543210 (optional)"
                className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px] tabular-nums"
              />
              <input
                type="text"
                value={editNotes}
                onChange={(e) => setEditNotes(e.target.value)}
                placeholder="Notes"
                className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px]"
              />
              <label className="flex items-center gap-2 text-[13px] text-on-surface min-h-[44px]">
                <input
                  type="checkbox"
                  checked={editOptIn}
                  onChange={(e) => setEditOptIn(e.target.checked)}
                  className="rounded bg-surface-input border-border text-primary"
                />
                <span>WhatsApp reminders opt-in</span>
              </label>
              <button
                type="submit"
                className="min-h-[44px] px-4 rounded bg-primary text-on-primary font-label text-[13px] font-bold"
              >
                Save Changes
              </button>
            </form>
          )}
        </section>

        {/* Membership History */}
        <section className="flex flex-col gap-2.5">
          <h2 className="font-headline text-[17px] font-bold text-on-surface">
            History ({member.history.length})
          </h2>
          <div className="bg-surface-card border border-border rounded-lg divide-y divide-border">
            {member.history.length === 0 ? (
              <div className="p-4 text-[13px] text-muted">No membership history entries visible.</div>
            ) : (
              member.history.map((h) => (
                <Link
                  key={h.id}
                  to={`/history/${h.id}`}
                  className="p-3.5 flex items-start justify-between gap-2 hover:bg-surface-input/60 transition-colors block"
                >
                  <div className="flex flex-col gap-0.5">
                    <div className="flex items-center gap-2 flex-wrap">
                      {h.is_voided ? (
                        <span className="px-2 py-0.5 rounded-full bg-surface-input border border-border text-muted font-label text-[10px] font-bold uppercase">
                          VOIDED
                        </span>
                      ) : h.event_type === 'NEW_JOIN' ? (
                        <span className="px-2 py-0.5 rounded-full bg-blue-500/15 border border-blue-400/40 text-blue-300 font-label text-[10px] font-bold uppercase">
                          NEW MEMBER
                        </span>
                      ) : (
                        <span className="px-2 py-0.5 rounded-full bg-primary-muted border border-primary/30 text-primary font-label text-[10px] font-bold uppercase">
                          RENEWAL
                        </span>
                      )}
                      <span className="font-title text-[14px] font-bold text-on-surface">
                        {h.plan_name}
                      </span>
                      {h.edited_at && (
                        <span className="px-2 py-0.5 rounded-full bg-warning-surface border border-warning/30 text-warning font-label text-[10px] font-bold uppercase">
                          Edited
                        </span>
                      )}
                    </div>
                    <p className="text-[12px] text-muted tabular-nums">
                      {formatDateIST(h.start_date)} → {formatDateIST(h.end_date)} · {formatDateTimeIST(h.created_at)}
                    </p>
                    <p className="text-[12px] text-muted">
                      Processed by: <span className="text-on-surface">{h.created_by_name}</span>
                      {!h.created_by_is_active && <span className="text-warning"> (inactive)</span>}
                    </p>
                  </div>
                  <div className="text-right shrink-0">
                    <p className={`font-title text-[15px] font-bold tabular-nums ${h.is_voided ? 'line-through text-muted' : 'text-primary'}`}>
                      {formatINR(h.amount_paid)}
                    </p>
                    <p className="text-[11px] font-label text-muted uppercase">{h.method}</p>
                  </div>
                </Link>
              ))
            )}
          </div>
        </section>

        {/* Payment History */}
        <section className="flex flex-col gap-2.5">
          <h2 className="font-headline text-[17px] font-bold text-on-surface">
            Payment History ({member.payments.length})
          </h2>
          <div className="bg-surface-card border border-border rounded-lg divide-y divide-border">
            {member.payments.length === 0 ? (
              <div className="p-4 text-[13px] text-muted">No payments recorded.</div>
            ) : (
              member.payments.map((p) => (
                <div key={p.id} className="p-3.5 flex items-center justify-between gap-2">
                  <div>
                    <p className="font-title text-[15px] font-bold text-on-surface-card tabular-nums">
                      {formatINR(p.amount_paid)}{' '}
                      <span className="text-[12px] font-label text-primary">· {p.method}</span>
                    </p>
                    <p className="text-[12px] text-muted">{p.note}</p>
                  </div>
                  <div className="text-right">
                    <p className="text-[12px] text-muted tabular-nums">
                      {formatDateTimeIST(p.paid_on)}
                    </p>
                    {p.received_by_name && (
                      <p className="text-[11px] text-muted">by {p.received_by_name}</p>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </section>

        {/* Reminder History */}
        <section className="flex flex-col gap-2.5">
          <h2 className="font-headline text-[17px] font-bold text-on-surface">
            Reminder History ({member.reminders.length})
          </h2>
          <div className="bg-surface-card border border-border rounded-lg divide-y divide-border">
            {member.reminders.length === 0 ? (
              <div className="p-4 text-[13px] text-muted">No reminders logged yet.</div>
            ) : (
              member.reminders.map((r) => (
                <div key={r.id} className="p-3.5 flex items-center justify-between gap-2">
                  <div>
                    <p className="text-[14px] font-semibold text-on-surface-card">
                      {r.reminder_type} · {r.channel === 'WHATSAPP_API' ? 'API' : 'Link'}
                    </p>
                    <p className="text-[12px] text-muted tabular-nums">
                      Generated {formatDateIST(r.generated_on)}
                      {r.delivered_at
                        ? ` · Delivered ${formatDateTimeIST(r.delivered_at)}`
                        : r.sent_at
                        ? ` · Sent ${formatDateTimeIST(r.sent_at)}`
                        : ''}
                    </p>
                    {r.error_message && (
                      <p className="text-[12px] text-on-error-surface mt-0.5">{r.error_message}</p>
                    )}
                    {r.skip_reason && (
                      <p className="text-[12px] text-muted mt-0.5">Skipped: {r.skip_reason}</p>
                    )}
                  </div>
                  <span className="px-2.5 py-1 rounded-full bg-surface-input border border-border font-label text-[11px] font-bold text-on-surface">
                    {r.status}
                  </span>
                </div>
              ))
            )}
          </div>
        </section>
      </main>

      <RenewSheet
        target={renewTarget}
        onClose={() => setRenewTarget(null)}
        onRenewed={loadMember}
      />
    </>
  );
}
