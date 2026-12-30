import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { apiFetch } from '../api/client';
import { QuickSearchOverlay } from '../components/QuickSearchOverlay';
import { RenewSheet, type RenewTarget } from '../components/RenewSheet';
import { StatusBadge } from '../components/StatusBadge';
import type { BiometricStatus, DashboardData, DashboardRow, MemberSummary, User } from '../types';
import { formatDateIST, formatDaysDelta, formatINR, formatPhoneDisplay } from '../utils/format';

interface DashboardPageProps {
  user: User;
  onPendingChange?: (count: number) => void;
}

type BucketTab = '2days' | '5days' | 'expired';

export function DashboardPage({ user, onPendingChange }: DashboardPageProps) {
  const [data, setData] = useState<DashboardData | null>(null);
  const [bioStatus, setBioStatus] = useState<BiometricStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [activeTab, setActiveTab] = useState<BucketTab>('2days');
  const [bannerDismissed, setBannerDismissed] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [renewTarget, setRenewTarget] = useState<RenewTarget | null>(null);

  const loadDashboard = useCallback(async () => {
    try {
      const [res, bio] = await Promise.all([
        apiFetch<DashboardData>('/api/dashboard'),
        apiFetch<BiometricStatus>('/api/biometric/status').catch(() => null),
      ]);
      setData(res);
      setBioStatus(bio);
      onPendingChange?.(res.pending_reminders_count);
    } finally {
      setLoading(false);
    }
  }, [onPendingChange]);

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  async function handleRemind(memberId: number) {
    const res = await apiFetch<{ wa_url: string }>('/api/reminders/direct-link', {
      method: 'POST',
      body: JSON.stringify({ member_id: memberId }),
    });
    window.open(res.wa_url, '_blank', 'noopener,noreferrer');
  }

  function renderActionCard(row: DashboardRow) {
    return (
      <article
        key={row.member_id}
        className="bg-surface-card border border-border rounded-lg p-4 flex flex-col gap-3"
      >
        <header className="flex items-center justify-between gap-2">
          <Link
            to={`/members/${row.member_id}`}
            className="font-title text-[17px] font-bold text-on-surface-card hover:text-primary transition-colors truncate"
          >
            {row.full_name}
            {row.user_code !== null && (
              <span className="ml-2 text-[12px] font-label text-muted tabular-nums">
                #{row.user_code}
              </span>
            )}
          </Link>
          <StatusBadge status={row.status} label={formatDaysDelta(row.days_delta)} />
        </header>

        <p className="text-[13px] text-muted tabular-nums">
          {formatPhoneDisplay(row.phone)} · {row.plan_name} · Exp {formatDateIST(row.end_date)}
        </p>

        <footer className="grid grid-cols-4 gap-2 pt-0.5">
          <button
            type="button"
            onClick={() =>
              setRenewTarget({
                memberId: row.member_id,
                fullName: row.full_name,
                phone: row.phone,
                status: row.status,
                daysDelta: row.days_delta,
              })
            }
            className="col-span-2 inline-flex items-center justify-center min-h-[44px] px-3 rounded bg-primary text-on-primary font-label text-[14px] font-bold hover:brightness-110 active:scale-[0.98]"
          >
            Renew
          </button>
          <button
            type="button"
            disabled={!row.phone}
            onClick={() => handleRemind(row.member_id)}
            className="col-span-1 inline-flex items-center justify-center gap-1 min-h-[44px] px-2 rounded bg-surface-input border border-border text-on-surface font-label text-[12px] font-semibold hover:border-primary/50 disabled:opacity-40"
          >
            <span className="material-symbols-outlined text-[16px] text-primary">chat</span>
            <span>WhatsApp</span>
          </button>
          {row.phone ? (
            <a
              href={`tel:${row.phone}`}
              className="col-span-1 inline-flex items-center justify-center gap-1 min-h-[44px] px-2 rounded bg-surface-input border border-border text-on-surface font-label text-[12px] font-semibold hover:border-primary/50"
            >
              <span className="material-symbols-outlined text-[16px] text-muted">call</span>
              <span>Call</span>
            </a>
          ) : (
            <span className="col-span-1 inline-flex items-center justify-center gap-1 min-h-[44px] px-2 rounded bg-surface-input border border-border text-muted font-label text-[12px] font-semibold opacity-40">
              <span className="material-symbols-outlined text-[16px]">call</span>
              <span>Call</span>
            </span>
          )}
        </footer>
      </article>
    );
  }

  if (loading || !data) {
    return (
      <div className="px-4 py-8 text-[14px] text-muted">Loading reception dashboard...</div>
    );
  }

  const totalActionCount = data.expiring_5d_count + data.expired_count;
  const rowsForTab =
    activeTab === '2days'
      ? data.expiring_2d
      : activeTab === '5days'
      ? data.expiring_5d
      : data.expired_pending;

  return (
    <>
      <main className="px-4 pt-3 flex flex-col gap-5">
        {/* Failed API Alert Banner */}
        {data.messaging_channel === 'api' && data.failed_24h_count > 0 && !bannerDismissed && (
          <div className="flex items-start justify-between gap-2 px-3 py-2.5 rounded bg-error-surface border border-error text-on-error-surface">
            <Link to="/reminders?tab=FAILED" className="flex-1 flex flex-col gap-0.5 min-h-[28px]">
              <div className="flex items-center gap-2">
                <span className="material-symbols-outlined text-error text-[16px] shrink-0">
                  error
                </span>
                <span className="text-[12px] font-bold">
                  {data.failed_24h_count} WhatsApp reminder{data.failed_24h_count > 1 ? 's' : ''} failed. Check Reminders →
                </span>
              </div>
              {user.role === 'OWNER' && data.failed_24h_errors[0]?.error_message && (
                <p className="text-[11px] text-on-error-surface/80 pl-6">
                  Meta error ({data.failed_24h_errors[0].error_code}): {data.failed_24h_errors[0].error_message}
                </p>
              )}
            </Link>
            <button
              type="button"
              aria-label="Dismiss alert"
              onClick={() => setBannerDismissed(true)}
              className="inline-flex items-center justify-center w-8 h-8 rounded-sm text-on-error-surface hover:text-on-surface"
            >
              <span className="material-symbols-outlined text-[16px]">close</span>
            </button>
          </div>
        )}

        {/* Instant Member Search Trigger */}
        <section aria-label="Instant member search" className="flex flex-col gap-1.5">
          <button
            type="button"
            onClick={() => setSearchOpen(true)}
            className="flex items-center w-full min-h-[52px] bg-surface-input border-[1.5px] border-primary rounded-input px-3.5 shadow-[0_0_16px_rgba(57,255,20,0.16)] text-left"
          >
            <span className="material-symbols-outlined text-primary text-[22px] mr-2.5 shrink-0">
              search
            </span>
            <span className="text-[14px] text-muted truncate">
              Search name, +91 phone, or ID to renew...
            </span>
          </button>
          <p className="text-[12px] text-muted px-1">Tap any result for 1-tap renewal</p>
        </section>

        {/* KPI Overview Strip */}
        <section aria-label="Revenue and membership overview" className="flex flex-col gap-2.5">
          <div className="grid grid-cols-2 gap-3">
            <article className="bg-surface-card border border-border rounded-lg p-3.5 flex flex-col justify-between gap-1">
              <h2 className="text-[12px] font-semibold text-muted">Collected Today</h2>
              <p className="font-headline text-[24px] font-bold text-primary tabular-nums">
                {formatINR(data.collected_today)}
              </p>
            </article>

            <article className="bg-surface-card border border-border rounded-lg p-3.5 flex flex-col justify-between gap-1">
              <h2 className="text-[12px] font-semibold text-muted">Collected This Month</h2>
              <p className="font-headline text-[24px] font-bold text-on-surface-card tabular-nums">
                {formatINR(data.collected_month)}
              </p>
            </article>
          </div>

          <div className="grid grid-cols-3 gap-2">
            <Link
              to="/members?status=ACTIVE"
              className="flex items-center justify-center gap-1.5 min-h-[38px] px-2 rounded-full bg-surface-card border border-border hover:border-primary/40"
            >
              <span className="w-2 h-2 rounded-full bg-primary shrink-0" />
              <span className="text-[12px] font-semibold text-on-surface tabular-nums whitespace-nowrap">
                Active: {data.active_count}
              </span>
            </Link>

            <Link
              to="/members?status=EXPIRING_SOON"
              className="flex items-center justify-center gap-1.5 min-h-[38px] px-2 rounded-full bg-surface-card border border-border hover:border-warning/40"
            >
              <span className="w-2 h-2 rounded-full bg-warning shrink-0" />
              <span className="text-[12px] font-semibold text-on-surface tabular-nums whitespace-nowrap">
                Expiring 5d: {data.expiring_5d_count}
              </span>
            </Link>

            <Link
              to="/members?status=EXPIRED"
              className="flex items-center justify-center gap-1.5 min-h-[38px] px-2 rounded-full bg-surface-card border border-border hover:border-error/40"
            >
              <span className="w-2 h-2 rounded-full bg-error shrink-0" />
              <span className="text-[12px] font-semibold text-on-surface tabular-nums whitespace-nowrap">
                Expired: {data.expired_count}
              </span>
            </Link>
          </div>

          {bioStatus?.device_configured && (
            <Link
              to="/biometric"
              className="flex items-center justify-between gap-2 px-3.5 py-2.5 rounded-lg bg-surface-card border border-border hover:border-primary/40"
            >
              <div className="flex items-center gap-2">
                <span
                  className={`w-2 h-2 rounded-full shrink-0 ${
                    bioStatus.device_online ? 'bg-primary' : 'bg-muted'
                  }`}
                />
                <span className="text-[12px] font-semibold text-on-surface">
                  RS9n Gate: {bioStatus.device_online ? 'Online' : 'Offline'} · Today Check-ins:{' '}
                  <strong className="tabular-nums">{bioStatus.today_checkins}</strong>
                </span>
              </div>
              {bioStatus.unlinked_users > 0 && (
                <span className="px-2 py-0.5 rounded-full bg-warning-surface text-warning font-label text-[10px] font-bold">
                  {bioStatus.unlinked_users} Unlinked
                </span>
              )}
            </Link>
          )}
        </section>

        {/* Action Required Lists */}
        <section aria-label="Action required renewals" className="flex flex-col gap-3">
          <div className="flex items-baseline justify-between gap-2">
            <h1 className="font-headline text-[20px] font-bold text-on-surface">Action Required</h1>
            <span className="text-[13px] text-muted tabular-nums">{totalActionCount} pending</span>
          </div>

          <div
            role="tablist"
            aria-label="Expiry filter"
            className="grid grid-cols-3 gap-1.5 p-1 bg-surface-card border border-border rounded-full"
          >
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === '2days'}
              onClick={() => setActiveTab('2days')}
              className={`min-h-[44px] px-2 rounded-full font-label text-[12px] tabular-nums whitespace-nowrap transition-colors ${
                activeTab === '2days'
                  ? 'bg-primary text-on-primary font-bold'
                  : 'text-muted hover:text-on-surface font-semibold'
              }`}
            >
              2 Days ({data.expiring_2d.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === '5days'}
              onClick={() => setActiveTab('5days')}
              className={`min-h-[44px] px-2 rounded-full font-label text-[12px] tabular-nums whitespace-nowrap transition-colors ${
                activeTab === '5days'
                  ? 'bg-primary text-on-primary font-bold'
                  : 'text-muted hover:text-on-surface font-semibold'
              }`}
            >
              5 Days ({data.expiring_5d.length})
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'expired'}
              onClick={() => setActiveTab('expired')}
              className={`min-h-[44px] px-2 rounded-full font-label text-[12px] tabular-nums whitespace-nowrap transition-colors ${
                activeTab === 'expired'
                  ? 'bg-primary text-on-primary font-bold'
                  : 'text-error hover:text-on-surface font-semibold'
              }`}
            >
              Expired ({data.expired_pending.length})
            </button>
          </div>

          <div className="flex flex-col gap-3 md:grid md:grid-cols-2">
            {rowsForTab.length === 0 ? (
              <div className="md:col-span-2 bg-surface-card border border-border rounded-lg p-6 text-center text-[13px] text-muted">
                No members in this bucket right now.
              </div>
            ) : (
              rowsForTab.map(renderActionCard)
            )}
          </div>

          {/* Also surface Expired, Payment Pending strip under 2 Days tab just like Stitch */}
          {activeTab === '2days' && data.expired_pending.length > 0 && (
            <>
              <div className="pt-1 flex items-center gap-2">
                <span className="font-label text-[11px] font-bold text-error uppercase tracking-widest">
                  EXPIRED · PAYMENT PENDING
                </span>
                <span className="flex-1 h-px bg-border" />
              </div>
              <div className="flex flex-col gap-3 md:grid md:grid-cols-2">
                {data.expired_pending.slice(0, 4).map(renderActionCard)}
              </div>
            </>
          )}
        </section>
      </main>

      <QuickSearchOverlay
        open={searchOpen}
        onClose={() => setSearchOpen(false)}
        onRenewMember={(m: MemberSummary) =>
          setRenewTarget({
            memberId: m.id,
            fullName: m.full_name,
            phone: m.phone,
            lastPlanId: m.current_membership?.plan_id,
            status: m.current_membership?.computed_status,
            daysDelta: m.current_membership?.days_delta,
          })
        }
      />

      <RenewSheet
        target={renewTarget}
        onClose={() => setRenewTarget(null)}
        onRenewed={loadDashboard}
      />
    </>
  );
}
