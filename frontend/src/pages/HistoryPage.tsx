import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { apiFetch } from '../api/client';
import type { HistoryEntry, HistoryListResponse, User } from '../types';
import { formatDateIST, formatDateTimeIST, formatINR, formatPhoneDisplay } from '../utils/format';

interface HistoryPageProps {
  user: User;
}

function getCurrentMonthBounds(): { start: string; end: string } {
  const now = new Date();
  const ist = new Date(now.toLocaleString('en-US', { timeZone: 'Asia/Kolkata' }));
  const y = ist.getFullYear();
  const m = ist.getMonth();
  const lastDay = new Date(y, m + 1, 0).getDate();
  const mm = String(m + 1).padStart(2, '0');
  return {
    start: `${y}-${mm}-01`,
    end: `${y}-${mm}-${String(lastDay).padStart(2, '0')}`,
  };
}

export function HistoryPage({ user }: HistoryPageProps) {
  const bounds = getCurrentMonthBounds();
  const [startDate, setStartDate] = useState(bounds.start);
  const [endDate, setEndDate] = useState(bounds.end);
  const [eventType, setEventType] = useState('ALL');
  const [processedBy, setProcessedBy] = useState('');
  const [method, setMethod] = useState('ALL');
  const [query, setQuery] = useState('');
  const [data, setData] = useState<HistoryListResponse | null>(null);
  const [loading, setLoading] = useState(true);

  const loadHistory = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (startDate) params.set('start_date', startDate);
      if (endDate) params.set('end_date', endDate);
      if (eventType !== 'ALL') params.set('event_type', eventType);
      if (user.role === 'OWNER' && processedBy) params.set('processed_by', processedBy);
      if (method !== 'ALL') params.set('method', method);
      if (query.trim()) params.set('q', query.trim());
      const res = await apiFetch<HistoryListResponse>(`/api/history?${params.toString()}`);
      setData(res);
    } finally {
      setLoading(false);
    }
  }, [startDate, endDate, eventType, processedBy, method, query, user.role]);

  useEffect(() => {
    const timer = setTimeout(loadHistory, 120);
    return () => clearTimeout(timer);
  }, [loadHistory]);

  function renderEventBadge(entry: HistoryEntry) {
    if (entry.is_voided) {
      return (
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full bg-surface-input border border-border text-muted font-label text-[11px] font-bold uppercase">
          VOIDED
        </span>
      );
    }
    if (entry.event_type === 'NEW_JOIN') {
      return (
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full bg-blue-500/15 border border-blue-400/40 text-blue-300 font-label text-[11px] font-bold uppercase">
          NEW MEMBER
        </span>
      );
    }
    return (
      <span className="inline-flex items-center px-2.5 py-0.5 rounded-full bg-primary-muted border border-primary/30 text-primary font-label text-[11px] font-bold uppercase">
        RENEWAL
      </span>
    );
  }

  return (
    <main className="px-4 pt-4 flex flex-col gap-4">
      <div className="flex items-baseline justify-between gap-2">
        <h1 className="font-headline text-[24px] font-bold text-on-surface">History</h1>
        <span className="text-[12px] text-muted">
          {user.role === 'OWNER' ? 'All staff events' : 'Events you processed'}
        </span>
      </div>

      {/* Filters */}
      <section className="bg-surface-card border border-border rounded-lg p-3.5 flex flex-col gap-2.5">
        <div className="flex items-center w-full min-h-[44px] bg-surface-input border border-border focus-within:border-primary rounded px-3">
          <span className="material-symbols-outlined text-primary text-[20px] mr-2 shrink-0">search</span>
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search member name or phone..."
            className="w-full bg-transparent border-0 p-0 text-[13px] text-on-surface-input placeholder:text-muted focus:ring-0 focus:outline-none"
          />
        </div>

        <div className="grid grid-cols-2 md:grid-cols-5 gap-2">
          <input
            type="date"
            aria-label="Start date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="min-h-[42px] px-2.5 rounded bg-surface-input border border-border text-[12px] tabular-nums"
          />
          <input
            type="date"
            aria-label="End date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="min-h-[42px] px-2.5 rounded bg-surface-input border border-border text-[12px] tabular-nums"
          />
          <select
            aria-label="Event type"
            value={eventType}
            onChange={(e) => setEventType(e.target.value)}
            className="min-h-[42px] px-2.5 rounded bg-surface-input border border-border text-[12px]"
          >
            <option value="ALL">All Events</option>
            <option value="NEW_JOIN">New Members</option>
            <option value="RENEWAL">Renewals</option>
          </select>
          <select
            aria-label="Payment method"
            value={method}
            onChange={(e) => setMethod(e.target.value)}
            className="min-h-[42px] px-2.5 rounded bg-surface-input border border-border text-[12px]"
          >
            <option value="ALL">All Methods</option>
            <option value="UPI">UPI</option>
            <option value="CASH">Cash</option>
            <option value="CARD">Card</option>
            <option value="OTHER">Other</option>
          </select>

          {user.role === 'OWNER' && (
            <select
              aria-label="Processed by"
              value={processedBy}
              onChange={(e) => setProcessedBy(e.target.value)}
              className="col-span-2 md:col-span-1 min-h-[42px] px-2.5 rounded bg-surface-input border border-border text-[12px]"
            >
              <option value="">All Staff</option>
              {data?.staff_options.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name}
                  {u.is_active ? '' : ' (inactive)'}
                </option>
              ))}
            </select>
          )}
        </div>
      </section>

      {/* Summary Strip */}
      {data && (
        <section className="bg-surface-card border border-border rounded-lg p-3.5 flex flex-col gap-2.5">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
            <div className="bg-surface-input border border-border rounded p-2.5">
              <p className="text-[11px] font-label text-muted uppercase">Total Events</p>
              <p className="font-headline text-[18px] font-bold tabular-nums">{data.summary.total_events}</p>
            </div>
            <div className="bg-surface-input border border-border rounded p-2.5">
              <p className="text-[11px] font-label text-muted uppercase">New Members</p>
              <p className="font-headline text-[18px] font-bold text-blue-300 tabular-nums">
                {data.summary.new_members}
              </p>
            </div>
            <div className="bg-surface-input border border-border rounded p-2.5">
              <p className="text-[11px] font-label text-muted uppercase">Renewals</p>
              <p className="font-headline text-[18px] font-bold text-primary tabular-nums">
                {data.summary.renewals}
              </p>
            </div>
            <div className="bg-surface-input border border-border rounded p-2.5">
              <p className="text-[11px] font-label text-muted uppercase">Total Collected</p>
              <p className="font-headline text-[18px] font-bold text-primary tabular-nums">
                {formatINR(data.summary.total_collected)}
              </p>
            </div>
          </div>

          {data.summary.per_user.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pt-1">
              {data.summary.per_user.map((u) => (
                <span
                  key={u.user_id}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-surface-input border border-border text-[11px] text-on-surface tabular-nums"
                >
                  <span className="font-semibold">
                    {u.name}
                    {!u.is_active && <span className="text-muted"> (inactive)</span>}
                  </span>
                  <span className="text-muted">· {u.events} ·</span>
                  <span className="text-primary font-bold">{formatINR(u.amount_collected)}</span>
                </span>
              ))}
            </div>
          )}
        </section>
      )}

      {/* Chronological Event Cards */}
      <section className="flex flex-col gap-3">
        {loading && !data ? (
          <div className="py-6 text-[14px] text-muted">Loading membership history...</div>
        ) : data && data.items.length === 0 ? (
          <div className="bg-surface-card border border-border rounded-lg p-6 text-center text-[13px] text-muted">
            No history entries match the selected filters.
          </div>
        ) : (
          data?.items.map((entry) => (
            <article
              key={entry.id}
              className={`bg-surface-card border rounded-lg p-4 flex flex-col gap-2.5 ${
                entry.is_voided ? 'border-border/50 opacity-75' : 'border-border'
              }`}
            >
              <header className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <Link
                    to={`/members/${entry.member_id}`}
                    className="font-title text-[16px] font-bold text-on-surface hover:text-primary truncate block"
                  >
                    {entry.member_name}
                    {entry.member_user_code !== null && (
                      <span className="ml-1.5 text-[12px] font-label text-muted tabular-nums">
                        #{entry.member_user_code}
                      </span>
                    )}
                  </Link>
                  <p className="text-[12px] text-muted tabular-nums">
                    {formatDateTimeIST(entry.created_at)} · {formatPhoneDisplay(entry.member_phone)}
                  </p>
                </div>

                <div className="flex flex-col items-end gap-1 shrink-0">
                  {renderEventBadge(entry)}
                  {entry.edited_at && (
                    <span
                      title={`Edited by ${entry.edited_by_name || 'User'} on ${formatDateTimeIST(entry.edited_at)}`}
                      className="inline-flex items-center px-2 py-0.5 rounded-full bg-warning-surface border border-warning/30 text-warning font-label text-[10px] font-bold uppercase"
                    >
                      Edited
                    </span>
                  )}
                </div>
              </header>

              <div className="bg-surface-input border border-border rounded p-2.5 flex items-center justify-between gap-2 flex-wrap">
                <div>
                  <p className="text-[13px] font-semibold text-on-surface">
                    {entry.plan_name}
                  </p>
                  <p className="text-[12px] text-muted tabular-nums">
                    {formatDateIST(entry.start_date)} → {formatDateIST(entry.end_date)}
                  </p>
                </div>
                <div className="text-right">
                  <p className={`font-title text-[16px] font-bold tabular-nums ${entry.is_voided ? 'line-through text-muted' : 'text-primary'}`}>
                    {formatINR(entry.amount_paid)}
                  </p>
                  <p className="text-[11px] font-label text-muted uppercase">{entry.method}</p>
                </div>
              </div>

              <footer className="flex items-center justify-between gap-2 text-[12px] text-muted">
                <div className="min-w-0">
                  <span>
                    Processed by:{' '}
                    <span className="text-on-surface font-semibold">
                      {entry.created_by_name}
                    </span>
                    {!entry.created_by_is_active && (
                      <span className="ml-1 text-[11px] text-warning">(inactive)</span>
                    )}
                  </span>
                  {entry.edited_at && (
                    <p className="text-[11px] text-warning/90">
                      Edited by {entry.edited_by_name || 'User'} · {formatDateTimeIST(entry.edited_at)}
                    </p>
                  )}
                </div>

                <Link
                  to={`/history/${entry.id}`}
                  className="shrink-0 inline-flex items-center justify-center min-h-[40px] px-3 rounded bg-surface-input border border-border hover:border-primary text-[12px] font-label font-bold text-on-surface"
                >
                  Details
                </Link>
              </footer>
            </article>
          ))
        )}
      </section>
    </main>
  );
}
