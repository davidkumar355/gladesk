import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { apiFetch } from '../api/client';
import type { ReminderItem, RemindersListResponse, User } from '../types';
import {
  formatDateIST,
  formatDateTimeIST,
  formatReminderTypeLabel,
} from '../utils/format';

interface RemindersPageProps {
  user: User;
  onPendingChange?: (count: number) => void;
}

type ReminderTab = 'PENDING' | 'SENT' | 'FAILED' | 'SKIPPED';

export function RemindersPage({ user, onPendingChange }: RemindersPageProps) {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialTab = (searchParams.get('tab')?.toUpperCase() as ReminderTab) || 'PENDING';
  const [activeTab, setActiveTab] = useState<ReminderTab>(
    ['PENDING', 'SENT', 'FAILED', 'SKIPPED'].includes(initialTab) ? initialTab : 'PENDING'
  );
  const [data, setData] = useState<RemindersListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [actionBanner, setActionBanner] = useState<string | null>(null);
  const [skippingItem, setSkippingItem] = useState<ReminderItem | null>(null);
  const [skipReason, setSkipReason] = useState('Already paid at desk');
  const cardRefs = useRef<Record<number, HTMLElement | null>>({});

  const loadReminders = useCallback(
    async (tab: ReminderTab) => {
      setLoading(true);
      try {
        const res = await apiFetch<RemindersListResponse>(`/api/reminders?tab=${tab}`);
        setData(res);
        onPendingChange?.(res.counts.pending);
      } finally {
        setLoading(false);
      }
    },
    [onPendingChange]
  );

  useEffect(() => {
    loadReminders(activeTab);
  }, [activeTab, loadReminders]);

  function switchTab(tab: ReminderTab) {
    setActiveTab(tab);
    setSearchParams({ tab }, { replace: true });
  }

  async function handleSendOnWhatsApp(item: ReminderItem, index: number) {
    if (item.wa_url) {
      window.open(item.wa_url, '_blank', 'noopener,noreferrer');
    }
    const nextItem = data?.items[index + 1];
    await apiFetch(`/api/reminders/${item.id}/mark-sent`, { method: 'POST' });
    await loadReminders(activeTab);
    if (nextItem && cardRefs.current[nextItem.id]) {
      cardRefs.current[nextItem.id]?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }

  async function handleConfirmSkip() {
    if (!skippingItem || !skipReason.trim()) return;
    await apiFetch(`/api/reminders/${skippingItem.id}/skip`, {
      method: 'POST',
      body: JSON.stringify({ reason: skipReason.trim() }),
    });
    setSkippingItem(null);
    await loadReminders(activeTab);
  }

  async function handleRetry(item: ReminderItem) {
    setActionBanner(null);
    const updated = await apiFetch<ReminderItem>(`/api/reminders/${item.id}/retry`, {
      method: 'POST',
    });
    if (updated.status === 'FAILED') {
      setActionBanner(`Retry failed for ${item.member_name}: ${updated.error_message || 'Error'}`);
    } else {
      setActionBanner(`Resent to ${item.member_name}.`);
    }
    await loadReminders(activeTab);
  }

  async function handleFallbackLink(item: ReminderItem) {
    const updated = await apiFetch<ReminderItem>(`/api/reminders/${item.id}/fallback-link`, {
      method: 'POST',
    });
    if (updated.wa_url) {
      window.open(updated.wa_url, '_blank', 'noopener,noreferrer');
    }
    await loadReminders(activeTab);
  }

  async function handleRunDailyJob() {
    const summary = await apiFetch<{
      generated: number;
      pending: number;
      sent: number;
      skipped: number;
      failed: number;
    }>('/api/reminders/run-daily', { method: 'POST' });
    setActionBanner(
      `Daily job complete: ${summary.generated} generated (${summary.pending} pending, ${summary.sent} sent, ${summary.skipped} skipped, ${summary.failed} failed).`
    );
    await loadReminders(activeTab);
  }

  const counts = data?.counts ?? { pending: 0, sent: 0, failed: 0, skipped: 0 };
  const isApiMode = data?.messaging_channel === 'api';

  return (
    <>
      <header className="px-4 pt-4 pb-3 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h1 className="font-headline text-[24px] font-bold text-on-surface">Reminders</h1>
          <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-surface-card border border-border">
            <span className="inline-block w-2 h-2 rounded-full bg-primary shrink-0" />
            <span className="text-[12px] font-semibold text-on-surface whitespace-nowrap">
              {isApiMode ? 'API Mode' : 'Link Mode'}
            </span>
          </div>
        </div>

        {user.role === 'OWNER' && (
          <button
            type="button"
            onClick={handleRunDailyJob}
            className="min-h-[44px] px-3 rounded bg-surface-card border border-border hover:border-primary/60 text-[12px] font-label font-bold text-primary"
          >
            Run Today&apos;s Job
          </button>
        )}
      </header>

      {/* 4 Top Tabs */}
      <div className="px-4 border-b border-border">
        <div role="tablist" aria-label="Reminder status" className="grid grid-cols-4 gap-1">
          {(
            [
              { key: 'PENDING', label: `Pending (${counts.pending})` },
              { key: 'SENT', label: `Sent (${counts.sent})` },
              { key: 'FAILED', label: `Failed (${counts.failed})`, dot: counts.failed > 0 },
              { key: 'SKIPPED', label: `Skipped (${counts.skipped})` },
            ] as { key: ReminderTab; label: string; dot?: boolean }[]
          ).map((t) => {
            const active = activeTab === t.key;
            return (
              <button
                key={t.key}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => switchTab(t.key)}
                className={`min-h-[44px] px-1 border-b-2 font-label text-[12px] flex items-center justify-center gap-1 transition-colors tabular-nums whitespace-nowrap ${
                  active
                    ? 'border-primary text-primary font-bold'
                    : 'border-transparent text-muted hover:text-on-surface font-semibold'
                }`}
              >
                {t.dot && <span className="w-2 h-2 rounded-full bg-error shrink-0" />}
                <span>{t.label}</span>
              </button>
            );
          })}
        </div>
      </div>

      <main className="px-4 pt-4 flex flex-col gap-3">
        {actionBanner && (
          <div className="px-3.5 py-2.5 rounded bg-surface-card border border-primary/40 text-[13px] text-on-surface flex items-center justify-between gap-2">
            <span>{actionBanner}</span>
            <button
              type="button"
              onClick={() => setActionBanner(null)}
              className="text-muted hover:text-on-surface"
            >
              <span className="material-symbols-outlined text-[18px]">close</span>
            </button>
          </div>
        )}

        {loading && !data ? (
          <div className="py-6 text-[14px] text-muted">Loading reminders...</div>
        ) : data && data.items.length === 0 ? (
          <div className="bg-surface-card border border-border rounded-lg p-6 text-center text-[13px] text-muted">
            No {activeTab.toLowerCase()} reminders right now.
          </div>
        ) : (
          data?.items.map((item, idx) => {
            const badgeStyle =
              item.reminder_type === 'EXPIRY_DAY' || item.reminder_type === 'OVERDUE_3'
                ? 'bg-error-surface border-error/40 text-on-error-surface'
                : 'bg-warning-surface border-warning/30 text-warning';

            return (
              <article
                key={item.id}
                ref={(el) => {
                  cardRefs.current[item.id] = el;
                }}
                className="bg-surface-card border border-border rounded-lg p-4 flex flex-col gap-3"
              >
                <header className="flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <Link
                      to={`/members/${item.member_id}`}
                      className="font-title text-[17px] font-bold text-on-surface-card hover:text-primary truncate block"
                    >
                      {item.member_name}
                    </Link>
                    <p className="text-[12px] text-muted tabular-nums">
                      {item.plan_name} · Exp {formatDateIST(item.expiry_date)}
                    </p>
                  </div>
                  <span
                    className={`inline-flex items-center px-2.5 py-1 rounded-full border font-label text-[11px] font-bold uppercase tracking-wider shrink-0 tabular-nums ${badgeStyle}`}
                  >
                    {formatReminderTypeLabel(item.reminder_type)}
                  </span>
                </header>

                {/* Message Preview */}
                <div className="bg-surface-input border border-border rounded p-3">
                  <p className="text-[13px] text-muted">{item.message_preview}</p>
                </div>

                {/* Status / Error Metadata */}
                {activeTab === 'SENT' && (
                  <div className="flex items-center justify-between text-[12px] text-muted tabular-nums">
                    <span>
                      {item.channel === 'WHATSAPP_API' ? 'Cloud API' : 'WhatsApp Link'} ·{' '}
                      {item.delivered_at
                        ? `Delivered ${formatDateTimeIST(item.delivered_at)}`
                        : `Sent ${formatDateTimeIST(item.sent_at)}`}
                    </span>
                    <span className="px-2.5 py-0.5 rounded-full bg-primary-muted border border-primary/30 text-primary font-label text-[11px] font-bold">
                      {item.status}
                    </span>
                  </div>
                )}

                {activeTab === 'SKIPPED' && (
                  <p className="text-[12px] text-muted">
                    Reason: {item.skip_reason || 'Skipped by staff'}
                  </p>
                )}

                {activeTab === 'FAILED' && (
                  <div className="flex flex-col gap-2">
                    <div className="px-3 py-2 rounded bg-error-surface border border-error/40 text-[12px] text-on-error-surface">
                      {item.error_code ? `[${item.error_code}] ` : ''}
                      {item.error_message || 'Delivery failed'}
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      <button
                        type="button"
                        onClick={() => handleRetry(item)}
                        className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-on-surface hover:border-primary font-label text-[13px] font-bold"
                      >
                        Retry
                      </button>
                      <button
                        type="button"
                        onClick={() => handleFallbackLink(item)}
                        className="min-h-[44px] px-3 rounded bg-primary text-on-primary font-label text-[13px] font-bold hover:brightness-110"
                      >
                        Send via link instead
                      </button>
                    </div>
                  </div>
                )}

                {/* Pending Link Mode Actions */}
                {activeTab === 'PENDING' && (
                  <footer className="flex items-center gap-2 pt-0.5">
                    <button
                      type="button"
                      onClick={() => handleSendOnWhatsApp(item, idx)}
                      className="flex-1 inline-flex items-center justify-center gap-2 min-h-[48px] px-4 rounded bg-primary text-on-primary font-label text-[14px] font-bold hover:brightness-110 active:scale-[0.98]"
                    >
                      <span className="material-symbols-outlined text-[18px]">chat</span>
                      <span>Send on WhatsApp</span>
                    </button>

                    <button
                      type="button"
                      onClick={() => {
                        setSkippingItem(item);
                        setSkipReason('Already paid at desk');
                      }}
                      className="inline-flex items-center justify-center min-h-[48px] px-4 rounded text-muted hover:text-on-surface font-label text-[13px] font-semibold"
                    >
                      Skip
                    </button>
                  </footer>
                )}
              </article>
            );
          })
        )}
      </main>

      {/* Skip Reason Modal */}
      {skippingItem && (
        <div className="fixed inset-0 z-50 flex items-center justify-center px-4">
          <div className="fixed inset-0 bg-surface/80" onClick={() => setSkippingItem(null)} />
          <div className="relative z-10 w-full max-w-[380px] bg-surface-card border border-border rounded-lg p-4 flex flex-col gap-3">
            <h2 className="font-headline text-[18px] font-bold text-on-surface">
              Skip reminder for {skippingItem.member_name}
            </h2>
            <input
              type="text"
              value={skipReason}
              onChange={(e) => setSkipReason(e.target.value)}
              placeholder="Reason for skipping..."
              className="w-full min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px] text-on-surface-input focus:border-primary focus:outline-none"
            />
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => setSkippingItem(null)}
                className="min-h-[44px] rounded bg-surface-input border border-border text-muted font-label text-[13px] font-semibold"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleConfirmSkip}
                className="min-h-[44px] rounded bg-primary text-on-primary font-label text-[13px] font-bold"
              >
                Confirm Skip
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
