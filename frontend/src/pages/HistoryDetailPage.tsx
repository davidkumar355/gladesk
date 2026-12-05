import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { apiFetch, ApiError } from '../api/client';
import type {
  HistoryEditPreview,
  HistoryEntryDetail,
  PaymentMethod,
  Plan,
  User,
} from '../types';
import { formatDateIST, formatDateTimeIST, formatINR } from '../utils/format';

interface HistoryDetailPageProps {
  user: User;
}

const METHODS: PaymentMethod[] = ['UPI', 'CASH', 'CARD', 'OTHER'];

export function HistoryDetailPage({ user }: HistoryDetailPageProps) {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const [detail, setDetail] = useState<HistoryEntryDetail | null>(null);
  const [plans, setPlans] = useState<Plan[]>([]);
  const [staffOptions, setStaffOptions] = useState<User[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Edit form state
  const [editing, setEditing] = useState(false);
  const [planId, setPlanId] = useState<string>('');
  const [startDate, setStartDate] = useState('');
  const [manualEndDate, setManualEndDate] = useState('');
  const [overrideEndDate, setOverrideEndDate] = useState(false);
  const [amountPaid, setAmountPaid] = useState('');
  const [method, setMethod] = useState<PaymentMethod>('UPI');
  const [note, setNote] = useState('');
  const [processedBy, setProcessedBy] = useState<string>('');
  const [editReason, setEditReason] = useState('');
  const [preview, setPreview] = useState<HistoryEditPreview | null>(null);
  const [saving, setSaving] = useState(false);

  // Void modal state
  const [voiding, setVoiding] = useState(false);
  const [voidReason, setVoidReason] = useState('');

  const loadDetail = useCallback(async () => {
    if (!id) return;
    setLoading(true);
    setError(null);
    try {
      const [d, pList] = await Promise.all([
        apiFetch<HistoryEntryDetail>(`/api/history/${id}`),
        apiFetch<Plan[]>('/api/plans?include_inactive=true'),
      ]);
      setDetail(d);
      setPlans(pList);
      setPlanId(d.entry.plan_id ? String(d.entry.plan_id) : '');
      setStartDate(d.entry.start_date);
      setManualEndDate(d.entry.end_date);
      setOverrideEndDate(false);
      setAmountPaid(String(d.entry.amount_paid));
      setMethod(d.entry.method);
      setNote(d.entry.note);
      setProcessedBy(String(d.entry.created_by));

      if (user.role === 'OWNER') {
        const users = await apiFetch<User[]>('/api/users');
        setStaffOptions(users);
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Unable to load history entry.');
    } finally {
      setLoading(false);
    }
  }, [id, user.role]);

  useEffect(() => {
    loadDetail();
  }, [loadDetail]);

  function buildEditPayload() {
    return {
      plan_id: planId ? Number(planId) : null,
      start_date: startDate || null,
      amount_paid: Math.max(0, Number(amountPaid.replace(/[^0-9]/g, '')) || 0),
      method,
      note,
      processed_by: user.role === 'OWNER' && processedBy ? Number(processedBy) : null,
      manual_end_date: user.role === 'OWNER' && overrideEndDate && manualEndDate ? manualEndDate : null,
    };
  }

  async function handlePreviewEdit(e: FormEvent) {
    e.preventDefault();
    if (!detail) return;
    setError(null);
    if (!editReason.trim()) {
      setError('Edit reason is required.');
      return;
    }
    try {
      const p = await apiFetch<HistoryEditPreview>(`/api/history/${detail.entry.id}/edit-preview`, {
        method: 'POST',
        body: JSON.stringify(buildEditPayload()),
      });
      setPreview(p);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Validation failed.');
    }
  }

  async function handleConfirmSave() {
    if (!detail) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await apiFetch<HistoryEntryDetail>(`/api/history/${detail.entry.id}`, {
        method: 'PATCH',
        body: JSON.stringify({
          ...buildEditPayload(),
          edit_reason: editReason.trim(),
        }),
      });
      setDetail(updated);
      setPreview(null);
      setEditing(false);
      setEditReason('');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Save failed.');
    } finally {
      setSaving(false);
    }
  }

  async function handleVoidSubmit(e: FormEvent) {
    e.preventDefault();
    if (!detail || !voidReason.trim()) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await apiFetch<HistoryEntryDetail>(`/api/history/${detail.entry.id}/void`, {
        method: 'POST',
        body: JSON.stringify({ reason: voidReason.trim() }),
      });
      setDetail(updated);
      setVoiding(false);
      setVoidReason('');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Void failed.');
    } finally {
      setSaving(false);
    }
  }

  if (loading) {
    return <div className="px-4 py-8 text-[14px] text-muted">Loading entry details...</div>;
  }
  if (!detail) {
    return <div className="px-4 py-8 text-[14px] text-on-error-surface">{error || 'Entry not found.'}</div>;
  }

  const { entry } = detail;

  return (
    <main className="px-4 pt-4 flex flex-col gap-5 max-w-2xl mx-auto w-full">
      <div className="flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => navigate(-1)}
          className="inline-flex items-center gap-1.5 min-h-[44px] px-3 rounded bg-surface-card border border-border text-muted hover:text-on-surface text-[13px] font-label font-semibold"
        >
          <span className="material-symbols-outlined text-[18px]">arrow_back</span>
          <span>Back</span>
        </button>

        <div className="flex items-center gap-2">
          {entry.is_voided && (
            <span className="px-2.5 py-1 rounded-full bg-surface-input border border-border text-muted font-label text-[11px] font-bold uppercase">
              VOIDED
            </span>
          )}
          <span
            className={`px-2.5 py-1 rounded-full border font-label text-[11px] font-bold uppercase ${
              entry.event_type === 'NEW_JOIN'
                ? 'bg-blue-500/15 border-blue-400/40 text-blue-300'
                : 'bg-primary-muted border-primary/30 text-primary'
            }`}
          >
            {entry.event_type === 'NEW_JOIN' ? 'NEW MEMBER' : 'RENEWAL'}
          </span>
        </div>
      </div>

      {/* Entry Summary Card */}
      <section className="bg-surface-card border border-border rounded-lg p-4 flex flex-col gap-3">
        <div className="flex items-start justify-between gap-2">
          <div>
            <Link
              to={`/members/${entry.member_id}`}
              className="font-headline text-[20px] font-bold text-on-surface hover:text-primary"
            >
              {entry.member_name}
            </Link>
            <p className="text-[12px] text-muted tabular-nums">
              Created {formatDateTimeIST(entry.created_at)} · Processed by{' '}
              <span className="text-on-surface font-semibold">{entry.created_by_name}</span>
              {!entry.created_by_is_active && <span className="text-warning"> (inactive)</span>}
            </p>
          </div>
          <p className="font-headline text-[22px] font-bold text-primary tabular-nums">
            {formatINR(entry.amount_paid)}
          </p>
        </div>

        <div className="grid grid-cols-2 gap-2 bg-surface-input border border-border rounded p-3 text-[13px]">
          <div>
            <span className="text-[11px] font-label text-muted uppercase block">Plan</span>
            <span className="font-semibold">{entry.plan_name}</span>
          </div>
          <div>
            <span className="text-[11px] font-label text-muted uppercase block">Method</span>
            <span className="font-semibold">{entry.method}</span>
          </div>
          <div className="col-span-2">
            <span className="text-[11px] font-label text-muted uppercase block">Validity Period</span>
            <span className="font-semibold tabular-nums">
              {formatDateIST(entry.start_date)} → {formatDateIST(entry.end_date)}
            </span>
          </div>
          {entry.note && (
            <div className="col-span-2">
              <span className="text-[11px] font-label text-muted uppercase block">Note</span>
              <span>{entry.note}</span>
            </div>
          )}
        </div>

        {detail.latest_edit_reason && (
          <div className="px-3 py-2 rounded bg-warning-surface border border-warning/30 text-[12px] text-warning">
            Latest edit reason: {detail.latest_edit_reason} ({formatDateTimeIST(entry.edited_at)})
          </div>
        )}

        {entry.is_voided && (
          <div className="px-3 py-2 rounded bg-error-surface border border-error/40 text-[12px] text-on-error-surface">
            Voided by {entry.voided_by_name || 'Owner'} on {formatDateTimeIST(entry.voided_at)} — Reason: {entry.void_reason}
          </div>
        )}

        {error && (
          <div className="px-3 py-2 rounded bg-error-surface border border-error text-[13px] text-on-error-surface">
            {error}
          </div>
        )}

        {/* Action Buttons */}
        <div className="flex flex-col gap-2 pt-1">
          <div className="flex gap-2">
            <button
              type="button"
              disabled={!detail.can_edit}
              onClick={() => {
                setEditing((v) => !v);
                setPreview(null);
              }}
              className="flex-1 min-h-[44px] px-4 rounded bg-primary text-on-primary font-label text-[13px] font-bold hover:brightness-110 disabled:opacity-40"
            >
              {editing ? 'Cancel Edit' : 'Edit Entry'}
            </button>

            {detail.can_void && (
              <button
                type="button"
                onClick={() => setVoiding(true)}
                className="min-h-[44px] px-4 rounded bg-error-surface border border-error/40 text-on-error-surface font-label text-[13px] font-bold"
              >
                Void
              </button>
            )}
          </div>

          {!detail.can_edit && detail.edit_disabled_reason && (
            <p className="text-[12px] text-muted">{detail.edit_disabled_reason}</p>
          )}
        </div>
      </section>

      {/* Edit Form */}
      {editing && !preview && (
        <form
          onSubmit={handlePreviewEdit}
          className="bg-surface-card border border-primary/40 rounded-lg p-4 flex flex-col gap-3"
        >
          <h2 className="font-headline text-[17px] font-bold text-on-surface">Edit Membership Entry</h2>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            <div className="flex flex-col gap-1">
              <label className="text-[11px] font-label font-bold text-muted uppercase">Plan</label>
              <select
                value={planId}
                onChange={(e) => setPlanId(e.target.value)}
                className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px]"
              >
                {!entry.plan_id && <option value="">{entry.plan_name} (keep current)</option>}
                {plans.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name} ({p.duration_days}d · ₹{p.price})
                  </option>
                ))}
              </select>
            </div>

            <div className="flex flex-col gap-1">
              <label className="text-[11px] font-label font-bold text-muted uppercase">Start Date</label>
              <input
                type="date"
                required
                value={startDate}
                onChange={(e) => setStartDate(e.target.value)}
                className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px] tabular-nums"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label className="text-[11px] font-label font-bold text-muted uppercase">Amount Paid (₹)</label>
              <input
                type="text"
                inputMode="numeric"
                required
                value={amountPaid}
                onChange={(e) => setAmountPaid(e.target.value)}
                className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px] font-bold tabular-nums"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label className="text-[11px] font-label font-bold text-muted uppercase">Payment Method</label>
              <select
                value={method}
                onChange={(e) => setMethod(e.target.value as PaymentMethod)}
                className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px]"
              >
                {METHODS.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {user.role === 'OWNER' && (
            <>
              <div className="flex flex-col gap-1">
                <label className="text-[11px] font-label font-bold text-muted uppercase">
                  Processed By (Owner only)
                </label>
                <select
                  value={processedBy}
                  onChange={(e) => setProcessedBy(e.target.value)}
                  className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px]"
                >
                  {staffOptions.map((u) => (
                    <option key={u.id} value={u.id}>
                      {u.name} (@{u.username}){u.is_active ? '' : ' (inactive)'}
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex flex-col gap-1.5">
                <label className="flex items-center gap-2 text-[13px] text-on-surface">
                  <input
                    type="checkbox"
                    checked={overrideEndDate}
                    onChange={(e) => setOverrideEndDate(e.target.checked)}
                    className="rounded bg-surface-input border-border text-primary"
                  />
                  <span>Manually override computed end date (flagged in audit log)</span>
                </label>
                {overrideEndDate && (
                  <input
                    type="date"
                    value={manualEndDate}
                    onChange={(e) => setManualEndDate(e.target.value)}
                    className="min-h-[44px] px-3 rounded bg-surface-input border border-warning text-[14px] tabular-nums"
                  />
                )}
              </div>
            </>
          )}

          <div className="flex flex-col gap-1">
            <label className="text-[11px] font-label font-bold text-muted uppercase">Note</label>
            <input
              type="text"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px]"
            />
          </div>

          <div className="flex flex-col gap-1">
            <label className="text-[11px] font-label font-bold text-primary uppercase">
              Edit Reason (Mandatory) *
            </label>
            <input
              type="text"
              required
              value={editReason}
              onChange={(e) => setEditReason(e.target.value)}
              placeholder="e.g. Corrected UPI amount or start date typo"
              className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px]"
            />
          </div>

          <button
            type="submit"
            className="min-h-[48px] px-5 rounded bg-primary text-on-primary font-label text-[14px] font-bold"
          >
            Review Before &amp; After Changes
          </button>
        </form>
      )}

      {/* Before / After Confirmation Step */}
      {preview && (
        <section className="bg-surface-card border-2 border-primary rounded-lg p-4 flex flex-col gap-3">
          <h2 className="font-headline text-[18px] font-bold text-primary">Confirm Edit Changes</h2>

          <div className="bg-surface-input border border-border rounded p-3 text-[13px] flex flex-col gap-1">
            <p>
              <span className="text-muted">End Date:</span>{' '}
              <span className="font-bold tabular-nums">{formatDateIST(preview.final_end_date)}</span>
              {preview.end_date_overridden && (
                <span className="ml-2 text-warning text-[11px] font-bold">(Manual Override)</span>
              )}
            </p>
            <p className="text-[12px] text-muted">{preview.effect_summary}</p>
          </div>

          {preview.changes.length === 0 ? (
            <p className="text-[13px] text-muted">No field values changed (only note/reason will be recorded).</p>
          ) : (
            <div className="divide-y divide-border bg-surface-input rounded border border-border">
              {preview.changes.map((c) => (
                <div key={c.field} className="p-2.5 flex items-center justify-between gap-2 text-[13px]">
                  <span className="font-label text-[11px] font-bold text-muted uppercase">{c.label}</span>
                  <div className="text-right tabular-nums">
                    <span className="text-error line-through mr-2">{c.before}</span>
                    <span className="text-primary font-bold">→ {c.after}</span>
                  </div>
                </div>
              ))}
            </div>
          )}

          <div className="grid grid-cols-2 gap-2 pt-1">
            <button
              type="button"
              onClick={() => setPreview(null)}
              className="min-h-[44px] rounded bg-surface-input border border-border text-muted font-label text-[13px] font-semibold"
            >
              Back to Edit
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={handleConfirmSave}
              className="min-h-[44px] rounded bg-primary text-on-primary font-label text-[13px] font-bold disabled:opacity-50"
            >
              {saving ? 'Saving...' : 'Confirm & Save'}
            </button>
          </div>
        </section>
      )}

      {/* Void Confirmation Modal */}
      {voiding && (
        <div className="fixed inset-0 z-50 flex items-center justify-center px-4">
          <div className="fixed inset-0 bg-surface/80" onClick={() => setVoiding(false)} />
          <form
            onSubmit={handleVoidSubmit}
            className="relative z-10 w-full max-w-[400px] bg-surface-card border border-error rounded-lg p-4 flex flex-col gap-3"
          >
            <h2 className="font-headline text-[18px] font-bold text-on-error-surface">
              Void History Entry?
            </h2>
            <p className="text-[13px] text-muted">
              This marks the membership and its payment as voided, excluding them from totals, reports, and status. The entry stays visible in History.
            </p>
            <input
              type="text"
              required
              value={voidReason}
              onChange={(e) => setVoidReason(e.target.value)}
              placeholder="Mandatory reason for voiding..."
              className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px]"
            />
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => setVoiding(false)}
                className="min-h-[44px] rounded bg-surface-input border border-border text-muted font-label text-[13px] font-semibold"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={saving}
                className="min-h-[44px] rounded bg-error text-on-error font-label text-[13px] font-bold"
              >
                {saving ? 'Voiding...' : 'Confirm Void'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Read-only Edit Trail */}
      <section className="flex flex-col gap-2.5">
        <h2 className="font-headline text-[17px] font-bold text-on-surface">
          Edit Trail ({detail.edit_trail.length})
        </h2>
        <div className="bg-surface-card border border-border rounded-lg divide-y divide-border">
          {detail.edit_trail.length === 0 ? (
            <div className="p-4 text-[13px] text-muted">No edits recorded for this entry.</div>
          ) : (
            detail.edit_trail.map((item) => (
              <div key={item.id} className="p-3.5 flex flex-col gap-1.5 text-[12px]">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-on-surface">
                    {item.action === 'VOID_HISTORY_ENTRY' ? 'Voided' : 'Edited'} by {item.editor_name}
                  </span>
                  <span className="text-muted tabular-nums">{formatDateTimeIST(item.timestamp)}</span>
                </div>
                <p className="text-warning">Reason: {item.reason}</p>
                {item.end_date_overridden && (
                  <p className="text-on-error-surface font-semibold">Manual end-date override applied</p>
                )}
                <div className="bg-surface-input rounded p-2 text-[11px] text-muted overflow-x-auto">
                  <div>Before: {JSON.stringify(item.before)}</div>
                  <div>After: {JSON.stringify(item.after)}</div>
                </div>
              </div>
            ))
          )}
        </div>
      </section>
    </main>
  );
}
