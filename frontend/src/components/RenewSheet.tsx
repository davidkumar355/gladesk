import { useEffect, useState } from 'react';
import { apiFetch, ApiError } from '../api/client';
import type { MembershipStatus, PaymentMethod, Plan, RenewPreview } from '../types';
import { formatDateIST, formatDaysDelta, formatINR, formatPhoneDisplay } from '../utils/format';
import { StatusBadge } from './StatusBadge';

export interface RenewTarget {
  memberId: number;
  fullName: string;
  phone: string;
  lastPlanId?: number | null;
  status?: MembershipStatus;
  daysDelta?: number;
}

interface RenewSheetProps {
  target: RenewTarget | null;
  onClose: () => void;
  onRenewed: () => void;
}

const METHODS: PaymentMethod[] = ['UPI', 'CASH', 'CARD', 'OTHER'];

export function RenewSheet({ target, onClose, onRenewed }: RenewSheetProps) {
  const [plans, setPlans] = useState<Plan[]>([]);
  const [selectedPlanId, setSelectedPlanId] = useState<number | null>(null);
  const [preview, setPreview] = useState<RenewPreview | null>(null);
  const [amountPaid, setAmountPaid] = useState<string>('');
  const [method, setMethod] = useState<PaymentMethod>('UPI');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!target) return;
    setError(null);
    apiFetch<Plan[]>('/api/plans')
      .then((list) => {
        setPlans(list);
        const preferred =
          list.find((p) => p.id === target.lastPlanId) ??
          list.find((p) => p.name === 'Quarterly') ??
          list[0];
        if (preferred) {
          setSelectedPlanId(preferred.id);
          setAmountPaid(String(preferred.price));
        }
      })
      .catch((err) => setError(err instanceof Error ? err.message : 'Failed to load plans'));
  }, [target]);

  useEffect(() => {
    if (!target || !selectedPlanId) return;
    apiFetch<RenewPreview>(
      `/api/members/${target.memberId}/renew-preview?plan_id=${selectedPlanId}`
    )
      .then((p) => {
        setPreview(p);
      })
      .catch((err) => setError(err instanceof Error ? err.message : 'Could not preview dates'));
  }, [target, selectedPlanId]);

  if (!target) return null;

  const numericAmount = Math.max(0, Number(amountPaid.replace(/[^0-9]/g, '')) || 0);

  async function handleConfirm() {
    if (!target || !selectedPlanId) return;
    setSubmitting(true);
    setError(null);
    try {
      await apiFetch(`/api/members/${target.memberId}/renew`, {
        method: 'POST',
        body: JSON.stringify({
          plan_id: selectedPlanId,
          amount_paid: numericAmount,
          method,
        }),
      });
      onRenewed();
      onClose();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Renewal failed');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-end md:items-center justify-center">
      <div className="fixed inset-0 bg-surface/80" onClick={onClose} aria-hidden="true" />
      <section
        role="dialog"
        aria-modal="true"
        aria-labelledby="renew-sheet-title"
        className="relative z-10 w-full max-w-[440px] bg-surface-card border-t md:border border-border rounded-t-lg md:rounded-lg px-4 pt-3 pb-6 flex flex-col gap-4 shadow-[0_-16px_48px_rgba(0,0,0,0.85)] max-h-[92vh] overflow-y-auto"
      >
        <div className="flex justify-center pb-0.5 md:hidden" aria-hidden="true">
          <span className="w-10 h-1 rounded-full bg-border" />
        </div>

        <header className="flex items-start justify-between gap-2">
          <div className="flex flex-col gap-1">
            <h2 id="renew-sheet-title" className="font-headline text-[20px] font-bold text-on-surface-card">
              Renew Membership
            </h2>
            <p className="text-[14px] text-muted tabular-nums">
              {target.fullName} ({formatPhoneDisplay(target.phone)})
            </p>
            {target.status && target.daysDelta !== undefined && (
              <div className="pt-0.5">
                <StatusBadge status={target.status} label={formatDaysDelta(target.daysDelta)} />
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close renewal sheet"
            className="inline-flex items-center justify-center w-11 h-11 rounded bg-surface-card border border-border text-muted hover:text-on-surface"
          >
            <span className="material-symbols-outlined text-[20px]">close</span>
          </button>
        </header>

        <div className="flex flex-col gap-2">
          <span className="font-label text-[11px] font-bold text-muted uppercase tracking-wider">
            Select Plan
          </span>
          <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="Membership plan">
            {plans.map((plan) => {
              const active = plan.id === selectedPlanId;
              return (
                <button
                  key={plan.id}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  onClick={() => {
                    setSelectedPlanId(plan.id);
                    setAmountPaid(String(plan.price));
                  }}
                  className={`min-h-[56px] p-3 rounded text-left flex flex-col justify-center gap-0.5 transition-colors ${
                    active
                      ? 'bg-primary-muted/70 border-[1.5px] border-primary'
                      : 'bg-surface-input border border-border hover:border-muted/60'
                  }`}
                >
                  <span className={`text-[12px] font-semibold ${active ? 'text-primary' : 'text-muted'}`}>
                    {plan.name} · {plan.duration_days}d
                  </span>
                  <span className="font-title text-[17px] font-bold text-on-surface tabular-nums">
                    {formatINR(plan.price)}
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="bg-surface-input border border-border border-l-4 border-l-primary rounded px-3.5 py-3 flex flex-col gap-1">
          <span className="font-label text-[11px] font-bold text-primary uppercase tracking-wider">
            NEW VALIDITY (AUTO-CALCULATED)
          </span>
          <p className="font-title text-[17px] font-bold text-on-surface tabular-nums">
            {preview
              ? `${formatDateIST(preview.start_date)}  →  ${formatDateIST(preview.end_date)}`
              : 'Calculating...'}
          </p>
        </div>

        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="renew-amount-paid"
              className="font-label text-[11px] font-bold text-muted uppercase tracking-wider"
            >
              Amount Paid (₹)
            </label>
            <input
              id="renew-amount-paid"
              type="text"
              inputMode="numeric"
              value={amountPaid}
              onChange={(e) => setAmountPaid(e.target.value)}
              className="w-full min-h-[48px] px-3.5 rounded bg-surface-input border border-border font-headline text-[17px] font-bold text-on-surface-input tabular-nums focus:border-primary focus:ring-1 focus:ring-primary focus:outline-none"
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <span className="font-label text-[11px] font-bold text-muted uppercase tracking-wider">
              Payment Method
            </span>
            <div className="grid grid-cols-4 gap-2" role="radiogroup" aria-label="Payment method">
              {METHODS.map((m) => {
                const active = method === m;
                return (
                  <button
                    key={m}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => setMethod(m)}
                    className={`min-h-[44px] px-2 rounded font-label text-[12px] font-bold transition-colors ${
                      active
                        ? 'bg-primary text-on-primary'
                        : 'bg-surface-input border border-border text-muted hover:text-on-surface'
                    }`}
                  >
                    {m}
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {error && (
          <div className="px-3 py-2.5 rounded bg-error-surface border border-error text-[13px] text-on-error-surface">
            {error}
          </div>
        )}

        <button
          type="button"
          disabled={submitting || !selectedPlanId}
          onClick={handleConfirm}
          className="w-full min-h-[52px] px-5 rounded bg-primary text-on-primary font-label text-[14px] font-bold hover:brightness-110 active:scale-[0.98] disabled:opacity-50 tabular-nums"
        >
          {submitting ? 'Processing...' : `Confirm Renewal · ${formatINR(numericAmount)}`}
        </button>
      </section>
    </div>
  );
}
