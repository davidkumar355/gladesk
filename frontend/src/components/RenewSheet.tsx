import { useEffect, useState } from 'react';
import { apiFetch, ApiError } from '../api/client';
import type { MembershipStatus, PaymentMethod, Plan, RenewPreview } from '../types';
import { addDaysISO, formatDateIST, formatDaysDelta, formatINR, formatPhoneDisplay } from '../utils/format';
import { StatusBadge } from './StatusBadge';

export interface RenewTarget {
  memberId: number;
  fullName: string;
  phone: string | null;
  lastPlanId?: number | null;
  status?: MembershipStatus;
  daysDelta?: number;
}

interface RenewSheetProps {
  target: RenewTarget | null;
  onClose: () => void;
  onRenewed: () => void;
}

type PlanPillKey = 'monthly' | 'quarterly' | 'custom';
const METHODS: PaymentMethod[] = ['UPI', 'CASH', 'CARD', 'OTHER'];

export function RenewSheet({ target, onClose, onRenewed }: RenewSheetProps) {
  const [plans, setPlans] = useState<Plan[]>([]);
  const [planPill, setPlanPill] = useState<PlanPillKey>('monthly');
  const [customMonths, setCustomMonths] = useState('6');
  const [customPrice, setCustomPrice] = useState('5000');

  const [preview, setPreview] = useState<RenewPreview | null>(null);
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [startEdited, setStartEdited] = useState(false);
  const [endEdited, setEndEdited] = useState(false);

  const [amountPaid, setAmountPaid] = useState<string>('');
  const [method, setMethod] = useState<PaymentMethod>('UPI');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const monthlyPlan = plans.find((p) => p.name.toLowerCase() === 'monthly') ?? plans[0];
  const quarterlyPlan = plans.find((p) => p.name.toLowerCase() === 'quarterly') ?? plans[1];

  const activeDurationDays =
    planPill === 'monthly'
      ? (monthlyPlan?.duration_days ?? 30)
      : planPill === 'quarterly'
      ? (quarterlyPlan?.duration_days ?? 90)
      : Math.max(1, Number(customMonths) || 1) * 30;

  useEffect(() => {
    if (!target) return;
    setError(null);
    setPlanPill('monthly');
    setCustomMonths('6');
    setCustomPrice('5000');
    setStartEdited(false);
    setEndEdited(false);
    setStartDate('');
    setEndDate('');
    setPreview(null);

    apiFetch<Plan[]>('/api/plans')
      .then((list) => {
        setPlans(list);
        const mPlan = list.find((p) => p.name.toLowerCase() === 'monthly') ?? list[0];
        if (mPlan) {
          setAmountPaid(String(mPlan.price));
        }
      })
      .catch((err) => setError(err instanceof Error ? err.message : 'Failed to load plans'));
  }, [target]);

  useEffect(() => {
    if (!target) return;
    const qs = new URLSearchParams();
    if (planPill === 'monthly') {
      if (!monthlyPlan) return;
      qs.set('plan_id', String(monthlyPlan.id));
    } else if (planPill === 'quarterly') {
      if (!quarterlyPlan) return;
      qs.set('plan_id', String(quarterlyPlan.id));
    } else {
      const months = Math.max(1, Number(customMonths) || 1);
      const price = Math.max(0, Number(customPrice.replace(/[^0-9]/g, '')) || 0);
      qs.set('custom_months', String(months));
      qs.set('custom_price', String(price));
    }

    let cancelled = false;
    apiFetch<RenewPreview>(`/api/members/${target.memberId}/renew-preview?${qs.toString()}`)
      .then((p) => {
        if (cancelled) return;
        setPreview(p);
        if (!startEdited) {
          setStartDate(p.start_date);
          if (!endEdited) {
            setEndDate(p.end_date);
          }
        } else if (!endEdited) {
          setEndDate((prevEnd) => {
            const baseStart = startDate || p.start_date;
            return baseStart ? addDaysISO(baseStart, p.duration_days - 1) : prevEnd;
          });
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Could not preview dates');
        }
      });

    return () => {
      cancelled = true;
    };
  }, [target, planPill, monthlyPlan, quarterlyPlan, customMonths, customPrice, startEdited, endEdited, startDate]);

  if (!target) return null;

  const numericAmount = Math.max(0, Number(amountPaid.replace(/[^0-9]/g, '')) || 0);
  const datesInvalid = Boolean(startDate && endDate && endDate < startDate);
  const isCustomDates = Boolean(
    preview && (startDate !== preview.start_date || endDate !== preview.end_date)
  );

  function selectPill(key: PlanPillKey) {
    setPlanPill(key);
    setEndEdited(false);
    if (key === 'monthly' && monthlyPlan) {
      setAmountPaid(String(monthlyPlan.price));
      if (startEdited && startDate) {
        setEndDate(addDaysISO(startDate, monthlyPlan.duration_days - 1));
      }
    } else if (key === 'quarterly' && quarterlyPlan) {
      setAmountPaid(String(quarterlyPlan.price));
      if (startEdited && startDate) {
        setEndDate(addDaysISO(startDate, quarterlyPlan.duration_days - 1));
      }
    } else if (key === 'custom') {
      const cleaned = customPrice.replace(/[^0-9]/g, '');
      setAmountPaid(cleaned || '0');
      if (startEdited && startDate) {
        const dur = Math.max(1, Number(customMonths) || 1) * 30;
        setEndDate(addDaysISO(startDate, dur - 1));
      }
    }
  }

  function handleStartDateChange(val: string) {
    setStartDate(val);
    setStartEdited(true);
    if (val && !endEdited) {
      setEndDate(addDaysISO(val, activeDurationDays - 1));
    }
  }

  function handleEndDateChange(val: string) {
    setEndDate(val);
    setEndEdited(true);
  }

  function handleResetDates() {
    setStartEdited(false);
    setEndEdited(false);
    if (preview) {
      setStartDate(preview.start_date);
      setEndDate(preview.end_date);
    }
  }

  async function handleConfirm() {
    if (!target || datesInvalid) return;
    setSubmitting(true);
    setError(null);
    try {
      const body: Record<string, unknown> = {
        amount_paid: numericAmount,
        method,
        start_date: startDate || null,
        end_date: endDate || null,
      };
      if (planPill === 'monthly' && monthlyPlan) {
        body.plan_id = monthlyPlan.id;
      } else if (planPill === 'quarterly' && quarterlyPlan) {
        body.plan_id = quarterlyPlan.id;
      } else {
        body.custom_months = Math.max(1, Number(customMonths) || 1);
        body.custom_price = Math.max(0, Number(customPrice.replace(/[^0-9]/g, '')) || numericAmount);
      }

      await apiFetch(`/api/members/${target.memberId}/renew`, {
        method: 'POST',
        body: JSON.stringify(body),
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

        {/* Plan Selector Pills (Monthly, Quarterly, Custom) */}
        <div className="flex flex-col gap-2">
          <span className="font-label text-[11px] font-bold text-muted uppercase tracking-wider">
            Select Plan
          </span>
          <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-label="Membership plan">
            <button
              type="button"
              role="radio"
              aria-checked={planPill === 'monthly'}
              onClick={() => selectPill('monthly')}
              className={`min-h-[56px] px-2 py-2 rounded font-label flex flex-col items-center justify-center gap-0.5 transition-colors ${
                planPill === 'monthly'
                  ? 'bg-primary-muted/70 border-[1.5px] border-primary text-on-surface'
                  : 'bg-surface-input border border-border text-on-surface hover:border-muted/60'
              }`}
            >
              <span className={`text-[12px] font-semibold ${planPill === 'monthly' ? 'text-primary' : 'text-muted'}`}>
                Monthly
              </span>
              <span className="font-title text-[15px] font-bold tabular-nums">
                {formatINR(monthlyPlan?.price ?? 1000)}
              </span>
            </button>

            <button
              type="button"
              role="radio"
              aria-checked={planPill === 'quarterly'}
              onClick={() => selectPill('quarterly')}
              className={`min-h-[56px] px-2 py-2 rounded font-label flex flex-col items-center justify-center gap-0.5 transition-colors ${
                planPill === 'quarterly'
                  ? 'bg-primary-muted/70 border-[1.5px] border-primary text-on-surface'
                  : 'bg-surface-input border border-border text-on-surface hover:border-muted/60'
              }`}
            >
              <span className={`text-[12px] font-semibold ${planPill === 'quarterly' ? 'text-primary' : 'text-muted'}`}>
                Quarterly
              </span>
              <span className="font-title text-[15px] font-bold tabular-nums">
                {formatINR(quarterlyPlan?.price ?? 2700)}
              </span>
            </button>

            <button
              type="button"
              role="radio"
              aria-checked={planPill === 'custom'}
              onClick={() => selectPill('custom')}
              className={`min-h-[56px] px-2 py-2 rounded font-label flex flex-col items-center justify-center gap-0.5 transition-colors ${
                planPill === 'custom'
                  ? 'bg-primary-muted/70 border-[1.5px] border-primary text-on-surface'
                  : 'bg-surface-input border border-border text-on-surface hover:border-muted/60'
              }`}
            >
              <span className={`text-[12px] font-semibold ${planPill === 'custom' ? 'text-primary' : 'text-muted'}`}>
                Custom
              </span>
              <span className="text-[12px] font-semibold text-muted">Price &amp; Mo</span>
            </button>
          </div>

          {planPill === 'custom' && (
            <div className="grid grid-cols-2 gap-2 bg-surface-input border border-primary/50 rounded-lg p-3">
              <div className="flex flex-col gap-1">
                <label
                  htmlFor="renew-custom-months"
                  className="font-label text-[11px] font-bold text-muted uppercase tracking-wider"
                >
                  Months
                </label>
                <input
                  id="renew-custom-months"
                  type="number"
                  min={1}
                  max={60}
                  value={customMonths}
                  onChange={(e) => {
                    const nextMo = e.target.value;
                    setCustomMonths(nextMo);
                    if (startEdited && startDate && !endEdited) {
                      const dur = Math.max(1, Number(nextMo) || 1) * 30;
                      setEndDate(addDaysISO(startDate, dur - 1));
                    }
                  }}
                  className="w-full min-h-[44px] px-3 rounded bg-surface-card border border-border text-[14px] text-on-surface-card tabular-nums focus:border-primary focus:outline-none"
                />
              </div>
              <div className="flex flex-col gap-1">
                <label
                  htmlFor="renew-custom-price"
                  className="font-label text-[11px] font-bold text-muted uppercase tracking-wider"
                >
                  Price (₹)
                </label>
                <input
                  id="renew-custom-price"
                  type="text"
                  inputMode="numeric"
                  value={customPrice}
                  onChange={(e) => {
                    setCustomPrice(e.target.value);
                    setAmountPaid(e.target.value.replace(/[^0-9]/g, ''));
                  }}
                  className="w-full min-h-[44px] px-3 rounded bg-surface-card border border-border font-headline text-[15px] font-bold text-on-surface-card tabular-nums focus:border-primary focus:outline-none"
                />
              </div>
            </div>
          )}
        </div>

        {/* Validity Dates (Auto-calculated + Editable) */}
        <div className="bg-surface-input border border-border border-l-4 border-l-primary rounded px-3.5 py-3 flex flex-col gap-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="font-label text-[11px] font-bold text-primary uppercase tracking-wider">
              {isCustomDates ? 'NEW VALIDITY (CUSTOM)' : 'NEW VALIDITY (AUTO-CALCULATED)'}
            </span>
            {isCustomDates && (
              <button
                type="button"
                onClick={handleResetDates}
                className="font-label text-[11px] font-bold text-primary underline hover:brightness-110"
              >
                Reset to auto
              </button>
            )}
          </div>

          <p className="font-title text-[16px] font-bold text-on-surface tabular-nums">
            {startDate && endDate
              ? `${formatDateIST(startDate)}  →  ${formatDateIST(endDate)}`
              : 'Calculating...'}
          </p>

          <div className="grid grid-cols-2 gap-2">
            <div className="flex flex-col gap-1">
              <label
                htmlFor="renew-start-date"
                className="font-label text-[10px] font-bold text-muted uppercase tracking-wider"
              >
                Start Date
              </label>
              <input
                id="renew-start-date"
                type="date"
                value={startDate}
                onChange={(e) => handleStartDateChange(e.target.value)}
                className="w-full min-h-[40px] px-2.5 rounded bg-surface-card border border-border text-[13px] text-on-surface-card tabular-nums focus:border-primary focus:outline-none"
              />
            </div>

            <div className="flex flex-col gap-1">
              <label
                htmlFor="renew-end-date"
                className="font-label text-[10px] font-bold text-muted uppercase tracking-wider"
              >
                End Date
              </label>
              <input
                id="renew-end-date"
                type="date"
                value={endDate}
                onChange={(e) => handleEndDateChange(e.target.value)}
                className="w-full min-h-[40px] px-2.5 rounded bg-surface-card border border-border text-[13px] text-on-surface-card tabular-nums focus:border-primary focus:outline-none"
              />
            </div>
          </div>

          {datesInvalid && (
            <p className="text-[12px] text-on-error-surface">
              End date cannot be earlier than start date.
            </p>
          )}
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
          disabled={submitting || !startDate || !endDate || datesInvalid}
          onClick={handleConfirm}
          className="w-full min-h-[52px] px-5 rounded bg-primary text-on-primary font-label text-[14px] font-bold hover:brightness-110 active:scale-[0.98] disabled:opacity-50 tabular-nums"
        >
          {submitting ? 'Processing...' : `Confirm Renewal · ${formatINR(numericAmount)}`}
        </button>
      </section>
    </div>
  );
}
