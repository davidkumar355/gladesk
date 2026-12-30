import { useEffect, useState, type FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { apiFetch, ApiError } from '../api/client';
import type { MemberDetail, PaymentMethod, Plan } from '../types';
import { addDaysISO, formatINR, todayISO } from '../utils/format';

type PlanPillKey = 'monthly' | 'quarterly' | 'custom';

export function AddMemberPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const initialUserCode = searchParams.get('user_code') || '';
  const initialName = searchParams.get('name') || '';

  const [plans, setPlans] = useState<Plan[]>([]);
  const [fullName, setFullName] = useState(initialName);
  const [userCode, setUserCode] = useState(initialUserCode);
  const [queueBiometricEnroll, setQueueBiometricEnroll] = useState(false);
  const [phone, setPhone] = useState('');
  const [planPill, setPlanPill] = useState<PlanPillKey>('quarterly');
  const [customMonths, setCustomMonths] = useState('6');
  const [customPrice, setCustomPrice] = useState('5000');
  const [startDate, setStartDate] = useState(todayISO());
  const [endDate, setEndDate] = useState(() => addDaysISO(todayISO(), 89));
  const [endDateEdited, setEndDateEdited] = useState(false);
  const [amountPaid, setAmountPaid] = useState('2700');
  const [method, setMethod] = useState<PaymentMethod>('UPI');
  const [whatsappOptIn, setWhatsappOptIn] = useState(true);
  const [showOptional, setShowOptional] = useState(false);
  const [dob, setDob] = useState('');
  const [notes, setNotes] = useState('');
  const [photoFile, setPhotoFile] = useState<File | null>(null);

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [duplicateMember, setDuplicateMember] = useState<{
    id: number;
    full_name: string;
    phone: string;
  } | null>(null);

  useEffect(() => {
    Promise.all([
      apiFetch<Plan[]>('/api/plans'),
      apiFetch<{ next_user_code: number }>('/api/members/next-code'),
    ])
      .then(([planList, codeRes]) => {
        setPlans(planList);
        if (!initialUserCode) {
          setUserCode(String(codeRes.next_user_code));
        }
        const qPlan = planList.find((p) => p.name.toLowerCase() === 'quarterly') ?? planList[0];
        if (qPlan) {
          setAmountPaid(String(qPlan.price));
        }
      })
      .catch(() => {});
  }, []);

  const monthlyPlan = plans.find((p) => p.name.toLowerCase() === 'monthly');
  const quarterlyPlan = plans.find((p) => p.name.toLowerCase() === 'quarterly');

  function getDurationForPill(key: PlanPillKey, monthsStr = customMonths): number {
    if (key === 'monthly') return monthlyPlan?.duration_days ?? 30;
    if (key === 'quarterly') return quarterlyPlan?.duration_days ?? 90;
    return Math.max(1, Number(monthsStr) || 1) * 30;
  }

  function selectPill(key: PlanPillKey) {
    setPlanPill(key);
    setEndDateEdited(false);
    setEndDate(addDaysISO(startDate || todayISO(), getDurationForPill(key) - 1));
    if (key === 'monthly' && monthlyPlan) {
      setAmountPaid(String(monthlyPlan.price));
    } else if (key === 'quarterly' && quarterlyPlan) {
      setAmountPaid(String(quarterlyPlan.price));
    } else if (key === 'custom') {
      const cleaned = customPrice.replace(/[^0-9]/g, '');
      setAmountPaid(cleaned || '0');
    }
  }

  const numericAmount = Math.max(0, Number(amountPaid.replace(/[^0-9]/g, '')) || 0);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setDuplicateMember(null);

    try {
      const parsedCode = userCode.trim() ? Number(userCode.trim()) : null;
      const body: Record<string, unknown> = {
        full_name: fullName.trim(),
        user_code: parsedCode,
        phone: phone.trim() ? phone.trim() : null,
        start_date: startDate || todayISO(),
        end_date: endDate || null,
        amount_paid: numericAmount,
        method,
        whatsapp_opt_in: whatsappOptIn,
        date_of_birth: dob || null,
        notes: notes.trim(),
      };

      if (planPill === 'monthly' && monthlyPlan) {
        body.plan_id = monthlyPlan.id;
      } else if (planPill === 'quarterly' && quarterlyPlan) {
        body.plan_id = quarterlyPlan.id;
      } else {
        body.custom_months = Math.max(1, Number(customMonths) || 1);
        body.custom_price = Math.max(0, Number(customPrice.replace(/[^0-9]/g, '')) || numericAmount);
      }

      const created = await apiFetch<MemberDetail>('/api/members', {
        method: 'POST',
        body: JSON.stringify(body),
      });

      if (photoFile) {
        const fd = new FormData();
        fd.append('file', photoFile);
        await apiFetch(`/api/members/${created.id}/photo`, {
          method: 'POST',
          body: fd,
        });
      }

      if (queueBiometricEnroll) {
        await apiFetch(`/api/biometric/members/${created.id}/enroll`, {
          method: 'POST',
          body: JSON.stringify({}),
        }).catch(() => {});
      }

      navigate(`/members/${created.id}`);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
        if (err.status === 409 && err.detail && typeof err.detail === 'object' && 'existing_member' in err.detail) {
          setDuplicateMember(
            (err.detail as { existing_member: { id: number; full_name: string; phone: string } })
              .existing_member
          );
        }
      } else {
        setError('Could not save member.');
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen w-full max-w-[440px] md:max-w-xl mx-auto bg-surface flex flex-col pb-24">
      <header className="px-4 pt-3 pb-3 flex items-center gap-3 border-b border-border">
        <button
          type="button"
          onClick={() => navigate(-1)}
          aria-label="Back"
          className="inline-flex items-center justify-center w-11 h-11 rounded bg-surface-card border border-border text-muted hover:text-on-surface"
        >
          <span className="material-symbols-outlined text-[20px]">arrow_back</span>
        </button>
        <h1 className="font-headline text-[20px] font-bold text-on-surface">New Member</h1>
      </header>

      <form id="new-member-form" onSubmit={handleSubmit} className="px-4 pt-4 flex flex-col gap-4">
        {/* Full Name & User ID */}
        <div className="grid grid-cols-3 gap-2">
          <div className="col-span-2 flex flex-col gap-1.5">
            <label
              htmlFor="member-name"
              className="font-label text-[11px] font-bold text-muted uppercase tracking-wider"
            >
              Full Name
            </label>
            <input
              id="member-name"
              type="text"
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Enter member name"
              className="w-full min-h-[48px] px-3.5 rounded bg-surface-card border border-border text-[14px] text-on-surface-card placeholder:text-muted focus:border-primary focus:ring-1 focus:ring-primary focus:outline-none"
            />
          </div>

          <div className="col-span-1 flex flex-col gap-1.5">
            <label
              htmlFor="member-id"
              className="font-label text-[11px] font-bold text-muted uppercase tracking-wider"
            >
              User ID
            </label>
            <div className="flex items-stretch min-h-[48px] rounded bg-surface-card border border-border focus-within:border-primary focus-within:ring-1 focus-within:ring-primary overflow-hidden">
              <span className="inline-flex items-center pl-3 pr-1 font-label text-[12px] font-semibold text-muted tabular-nums shrink-0">
                #
              </span>
              <input
                id="member-id"
                type="text"
                inputMode="numeric"
                value={userCode}
                onChange={(e) => setUserCode(e.target.value.replace(/[^0-9]/g, ''))}
                placeholder="186"
                className="w-full min-h-[48px] pr-3 pl-0.5 bg-transparent border-0 font-headline text-[15px] font-bold text-on-surface-card placeholder:text-muted tabular-nums focus:ring-0 focus:outline-none"
              />
            </div>
          </div>
        </div>

        {/* Phone Number (Optional) with fixed +91 prefix chip */}
        <div className="flex flex-col gap-1.5">
          <label
            htmlFor="member-phone"
            className="font-label text-[11px] font-bold text-muted uppercase tracking-wider"
          >
            Phone Number <span className="font-normal text-muted/80">(Optional)</span>
          </label>
          <div className="flex items-stretch min-h-[48px] rounded bg-surface-card border border-border focus-within:border-primary focus-within:ring-1 focus-within:ring-primary overflow-hidden">
            <span className="inline-flex items-center px-3.5 bg-surface-input border-r border-border font-label text-[14px] font-bold text-muted tabular-nums shrink-0">
              +91
            </span>
            <input
              id="member-phone"
              type="tel"
              inputMode="numeric"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="98765 43210 (leave blank to skip)"
              className="w-full min-h-[48px] px-3.5 bg-transparent border-0 text-[14px] text-on-surface-card placeholder:text-muted tabular-nums focus:ring-0 focus:outline-none"
            />
          </div>
        </div>

        {error && (
          <div className="px-3.5 py-3 rounded bg-error-surface border border-error text-[13px] text-on-error-surface flex flex-col gap-1.5">
            <span>{error}</span>
            {duplicateMember && (
              <Link
                to={`/members/${duplicateMember.id}`}
                className="font-label font-bold text-primary underline inline-flex items-center gap-1"
              >
                Open existing profile: {duplicateMember.full_name} →
              </Link>
            )}
          </div>
        )}

        {/* Plan Selector Pills (Monthly, Quarterly, Custom) */}
        <div className="flex flex-col gap-2">
          <span className="font-label text-[11px] font-bold text-muted uppercase tracking-wider">
            Plan
          </span>
          <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-label="Membership plan">
            <button
              type="button"
              role="radio"
              aria-checked={planPill === 'monthly'}
              onClick={() => selectPill('monthly')}
              className={`min-h-[52px] px-2 py-2 rounded font-label flex flex-col items-center justify-center gap-0.5 transition-colors ${
                planPill === 'monthly'
                  ? 'bg-primary text-on-primary font-bold'
                  : 'bg-surface-card border border-border text-on-surface hover:border-muted/60'
              }`}
            >
              <span className="text-[12px]">Monthly</span>
              <span className={`text-[11px] tabular-nums ${planPill === 'monthly' ? '' : 'text-muted'}`}>
                {formatINR(monthlyPlan?.price ?? 1000)}
              </span>
            </button>

            <button
              type="button"
              role="radio"
              aria-checked={planPill === 'quarterly'}
              onClick={() => selectPill('quarterly')}
              className={`min-h-[52px] px-2 py-2 rounded font-label flex flex-col items-center justify-center gap-0.5 transition-colors ${
                planPill === 'quarterly'
                  ? 'bg-primary text-on-primary font-bold'
                  : 'bg-surface-card border border-border text-on-surface hover:border-muted/60'
              }`}
            >
              <span className="text-[12px]">Quarterly</span>
              <span className={`text-[11px] tabular-nums ${planPill === 'quarterly' ? '' : 'text-muted'}`}>
                {formatINR(quarterlyPlan?.price ?? 2700)}
              </span>
            </button>

            <button
              type="button"
              role="radio"
              aria-checked={planPill === 'custom'}
              onClick={() => selectPill('custom')}
              className={`min-h-[52px] px-2 py-2 rounded font-label flex flex-col items-center justify-center gap-0.5 transition-colors ${
                planPill === 'custom'
                  ? 'bg-primary text-on-primary font-bold'
                  : 'bg-surface-card border border-border text-on-surface hover:border-muted/60'
              }`}
            >
              <span className="text-[12px]">Custom</span>
              <span className={`text-[11px] ${planPill === 'custom' ? '' : 'text-muted'}`}>
                Price &amp; Mo
              </span>
            </button>
          </div>

          {planPill === 'custom' && (
            <div className="grid grid-cols-2 gap-2 bg-surface-card border border-primary/50 rounded-lg p-3">
              <div className="flex flex-col gap-1">
                <label
                  htmlFor="custom-months"
                  className="font-label text-[11px] font-bold text-muted uppercase tracking-wider"
                >
                  Months
                </label>
                <input
                  id="custom-months"
                  type="number"
                  min={1}
                  max={60}
                  value={customMonths}
                  onChange={(e) => {
                    const nextMo = e.target.value;
                    setCustomMonths(nextMo);
                    if (!endDateEdited) {
                      setEndDate(addDaysISO(startDate || todayISO(), getDurationForPill('custom', nextMo) - 1));
                    }
                  }}
                  className="w-full min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px] text-on-surface-input tabular-nums focus:border-primary focus:outline-none"
                />
              </div>
              <div className="flex flex-col gap-1">
                <label
                  htmlFor="custom-price"
                  className="font-label text-[11px] font-bold text-muted uppercase tracking-wider"
                >
                  Price (₹)
                </label>
                <input
                  id="custom-price"
                  type="text"
                  inputMode="numeric"
                  value={customPrice}
                  onChange={(e) => {
                    setCustomPrice(e.target.value);
                    setAmountPaid(e.target.value.replace(/[^0-9]/g, ''));
                  }}
                  className="w-full min-h-[44px] px-3 rounded bg-surface-input border border-border font-headline text-[15px] font-bold text-on-surface-input tabular-nums focus:border-primary focus:outline-none"
                />
              </div>
            </div>
          )}
        </div>

        {/* Start Date & End Date side-by-side */}
        <div className="grid grid-cols-2 gap-2">
          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="start-date"
              className="font-label text-[11px] font-bold text-muted uppercase tracking-wider"
            >
              Start Date
            </label>
            <input
              id="start-date"
              type="date"
              value={startDate}
              onChange={(e) => {
                const nextStart = e.target.value;
                setStartDate(nextStart);
                if (nextStart && !endDateEdited) {
                  setEndDate(addDaysISO(nextStart, getDurationForPill(planPill) - 1));
                }
              }}
              className="w-full min-h-[48px] px-3 rounded bg-surface-card border border-border text-[14px] text-on-surface-card tabular-nums focus:border-primary focus:outline-none"
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <div className="flex items-center justify-between gap-1">
              <label
                htmlFor="end-date"
                className="font-label text-[11px] font-bold text-muted uppercase tracking-wider"
              >
                End Date
              </label>
              {endDateEdited && (
                <button
                  type="button"
                  onClick={() => {
                    setEndDateEdited(false);
                    setEndDate(addDaysISO(startDate || todayISO(), getDurationForPill(planPill) - 1));
                  }}
                  className="font-label text-[10px] font-bold text-primary underline"
                >
                  Auto
                </button>
              )}
            </div>
            <input
              id="end-date"
              type="date"
              value={endDate}
              onChange={(e) => {
                setEndDate(e.target.value);
                setEndDateEdited(true);
              }}
              className="w-full min-h-[48px] px-3 rounded bg-surface-card border border-border text-[14px] text-on-surface-card tabular-nums focus:border-primary focus:outline-none"
            />
          </div>
        </div>

        {/* Amount Paid */}
        <div className="flex flex-col gap-1.5">
          <label
            htmlFor="amount-paid"
            className="font-label text-[11px] font-bold text-muted uppercase tracking-wider"
          >
            Amount Paid (₹)
          </label>
          <input
            id="amount-paid"
            type="text"
            inputMode="numeric"
            value={amountPaid}
            onChange={(e) => setAmountPaid(e.target.value)}
            className="w-full min-h-[48px] px-3.5 rounded bg-surface-card border border-border font-headline text-[15px] font-bold text-on-surface-card tabular-nums focus:border-primary focus:outline-none"
          />
        </div>

        {/* Payment Method Chips */}
        <div className="flex flex-col gap-1.5">
          <span className="font-label text-[11px] font-bold text-muted uppercase tracking-wider">
            Payment Method
          </span>
          <div className="grid grid-cols-4 gap-2" role="radiogroup" aria-label="Payment method">
            {(['UPI', 'CASH', 'CARD', 'OTHER'] as PaymentMethod[]).map((m) => {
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
                      : 'bg-surface-card border border-border text-muted hover:text-on-surface'
                  }`}
                >
                  {m === 'CASH' ? 'Cash' : m}
                </button>
              );
            })}
          </div>
        </div>

        {/* WhatsApp Consent Toggle */}
        <div className="bg-surface-card border border-border rounded-lg p-3.5 flex items-center justify-between gap-3">
          <span id="wa-consent-label" className="text-[13px] text-on-surface-card">
            Member agrees to receive WhatsApp reminders
          </span>
          <button
            type="button"
            role="switch"
            aria-checked={whatsappOptIn}
            aria-labelledby="wa-consent-label"
            onClick={() => setWhatsappOptIn((v) => !v)}
            className={`relative inline-flex h-7 w-12 shrink-0 cursor-pointer items-center rounded-full p-0.5 transition-colors ${
              whatsappOptIn ? 'bg-primary' : 'bg-border'
            }`}
          >
            <span
              className={`inline-block h-6 w-6 rounded-full bg-on-primary transition-transform ${
                whatsappOptIn ? 'translate-x-5' : 'translate-x-0'
              }`}
            />
          </button>
        </div>

        {/* Biometric RS9n Enroll Trigger */}
        <label className="bg-surface-card border border-border rounded-lg p-3.5 flex items-center justify-between gap-3 cursor-pointer">
          <span className="text-[13px] text-on-surface-card">
            Trigger RS9n fingerprint enrollment prompt right after saving
          </span>
          <input
            type="checkbox"
            checked={queueBiometricEnroll}
            onChange={(e) => setQueueBiometricEnroll(e.target.checked)}
            className="h-5 w-5 rounded border-border bg-surface-input text-primary"
          />
        </label>

        {/* Collapsible Optional Details */}
        <div className="flex flex-col gap-3">
          <button
            type="button"
            aria-expanded={showOptional}
            onClick={() => setShowOptional((v) => !v)}
            className="inline-flex items-center gap-1.5 min-h-[44px] text-primary hover:brightness-110 font-label text-[12px] font-semibold text-left"
          >
            <span>{showOptional ? '− Hide optional details' : '+ Add optional details (Photo, DOB, Notes)'}</span>
          </button>

          {showOptional && (
            <div className="flex flex-col gap-3 bg-surface-card border border-border rounded-lg p-4">
              <div className="flex flex-col gap-1.5">
                <label
                  htmlFor="member-photo"
                  className="font-label text-[11px] font-bold text-muted uppercase tracking-wider"
                >
                  Photo
                </label>
                <input
                  id="member-photo"
                  type="file"
                  accept="image/jpeg,image/png,image/webp"
                  onChange={(e) => setPhotoFile(e.target.files?.[0] ?? null)}
                  className="text-[13px] text-muted file:mr-3 file:min-h-[40px] file:px-3 file:rounded file:border-0 file:bg-surface-input file:text-on-surface file:font-label file:text-[12px]"
                />
              </div>
              <div className="flex flex-col gap-1.5">
                <label
                  htmlFor="member-dob"
                  className="font-label text-[11px] font-bold text-muted uppercase tracking-wider"
                >
                  Date of Birth
                </label>
                <input
                  id="member-dob"
                  type="date"
                  value={dob}
                  onChange={(e) => setDob(e.target.value)}
                  className="w-full min-h-[48px] px-3.5 rounded bg-surface-input border border-border text-[14px] text-on-surface-input focus:border-primary focus:outline-none"
                />
              </div>
              <div className="flex flex-col gap-1.5">
                <label
                  htmlFor="member-notes"
                  className="font-label text-[11px] font-bold text-muted uppercase tracking-wider"
                >
                  Notes
                </label>
                <input
                  id="member-notes"
                  type="text"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  placeholder="Morning batch, health notes..."
                  className="w-full min-h-[48px] px-3.5 rounded bg-surface-input border border-border text-[14px] text-on-surface-input placeholder:text-muted focus:border-primary focus:outline-none"
                />
              </div>
            </div>
          )}
        </div>
      </form>

      {/* Sticky Bottom Full-Width CTA */}
      <div className="fixed bottom-0 left-1/2 -translate-x-1/2 w-full max-w-[440px] md:max-w-xl bg-surface border-t border-border px-4 py-3 z-20">
        <button
          type="submit"
          form="new-member-form"
          disabled={submitting}
          className="w-full min-h-[52px] px-5 rounded bg-primary text-on-primary font-label text-[14px] font-bold hover:brightness-110 active:scale-[0.98] disabled:opacity-50 tabular-nums"
        >
          {submitting ? 'Saving...' : `Save & Collect ${formatINR(numericAmount)}`}
        </button>
      </div>
    </div>
  );
}
