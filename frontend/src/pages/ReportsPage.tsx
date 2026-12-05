import { useCallback, useEffect, useState } from 'react';
import { apiFetch } from '../api/client';
import type { ReportsData } from '../types';
import { formatINR } from '../utils/format';

function defaultRange() {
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

export function ReportsPage() {
  const bounds = defaultRange();
  const [startDate, setStartDate] = useState(bounds.start);
  const [endDate, setEndDate] = useState(bounds.end);
  const [data, setData] = useState<ReportsData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadReports = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (startDate) params.set('start_date', startDate);
      if (endDate) params.set('end_date', endDate);
      const res = await apiFetch<ReportsData>(`/api/reports?${params.toString()}`);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load reports');
    } finally {
      setLoading(false);
    }
  }, [startDate, endDate]);

  useEffect(() => {
    loadReports();
  }, [loadReports]);

  if (loading && !data) {
    return <div className="px-4 py-8 text-[14px] text-muted">Loading owner reports...</div>;
  }
  if (error || !data) {
    return (
      <div className="px-4 py-8 text-[14px] text-on-error-surface">
        {error || 'Owner access required.'}
      </div>
    );
  }

  const maxRevenue = Math.max(1, ...data.monthly_revenue.map((m) => m.total));
  const upiAmt = data.by_method.UPI || 0;
  const cashAmt = data.by_method.CASH || 0;
  const cardOtherAmt = (data.by_method.CARD || 0) + (data.by_method.OTHER || 0);

  return (
    <main className="px-4 pt-4 flex flex-col gap-5">
      <div className="flex items-baseline justify-between">
        <h1 className="font-headline text-[24px] font-bold text-on-surface">Reports</h1>
        <span className="text-[13px] text-muted">{data.month_label}</span>
      </div>

      {/* Monthly Collection Breakdown */}
      <section className="bg-surface-card border border-border rounded-lg p-4 flex flex-col gap-3">
        <div className="flex items-baseline justify-between">
          <h2 className="text-[12px] font-label font-bold text-muted uppercase tracking-wider">
            Monthly Collection
          </h2>
          <span className="font-headline text-[24px] font-bold text-primary tabular-nums">
            {formatINR(data.total_collected)}
          </span>
        </div>

        <div className="grid grid-cols-3 gap-2">
          <div className="bg-surface-input border border-border rounded p-3">
            <p className="text-[11px] font-label font-bold text-muted uppercase">UPI</p>
            <p className="font-title text-[16px] font-bold text-on-surface tabular-nums">
              {formatINR(upiAmt)}
            </p>
          </div>
          <div className="bg-surface-input border border-border rounded p-3">
            <p className="text-[11px] font-label font-bold text-muted uppercase">Cash</p>
            <p className="font-title text-[16px] font-bold text-on-surface tabular-nums">
              {formatINR(cashAmt)}
            </p>
          </div>
          <div className="bg-surface-input border border-border rounded p-3">
            <p className="text-[11px] font-label font-bold text-muted uppercase">Card / Other</p>
            <p className="font-title text-[16px] font-bold text-on-surface tabular-nums">
              {formatINR(cardOtherAmt)}
            </p>
          </div>
        </div>
      </section>

      {/* Joins, Renewals, Lapses, Retention */}
      <section className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <article className="bg-surface-card border border-border rounded-lg p-3.5">
          <p className="text-[12px] text-muted">New Joins</p>
          <p className="font-headline text-[24px] font-bold text-primary tabular-nums">
            {data.new_joins}
          </p>
        </article>
        <article className="bg-surface-card border border-border rounded-lg p-3.5">
          <p className="text-[12px] text-muted">Renewals</p>
          <p className="font-headline text-[24px] font-bold text-on-surface tabular-nums">
            {data.renewals}
          </p>
        </article>
        <article className="bg-surface-card border border-border rounded-lg p-3.5">
          <p className="text-[12px] text-muted">Lapses (This Mo)</p>
          <p className="font-headline text-[24px] font-bold text-error tabular-nums">
            {data.lapses}
          </p>
        </article>
        <article className="bg-surface-card border border-border rounded-lg p-3.5">
          <p className="text-[12px] text-muted">Retention</p>
          <p className="font-headline text-[24px] font-bold text-on-surface tabular-nums">
            {data.retention_percent}%
          </p>
          <p className="text-[11px] text-muted tabular-nums">
            {data.last_month_renewed_count}/{data.last_month_expired_total} last mo expired
          </p>
        </article>
      </section>

      {/* API Mode Delivery Metrics */}
      {data.messaging_channel === 'api' && (
        <section className="bg-surface-card border border-border rounded-lg p-4 grid grid-cols-2 gap-3">
          <div>
            <p className="text-[12px] text-muted">API Messages Sent (This Mo)</p>
            <p className="font-headline text-[22px] font-bold text-on-surface tabular-nums">
              {data.api_sent_this_month ?? 0}
            </p>
          </div>
          <div>
            <p className="text-[12px] text-muted">Delivery Rate</p>
            <p className="font-headline text-[22px] font-bold text-primary tabular-nums">
              {data.api_delivery_rate ?? 0}%
            </p>
          </div>
        </section>
      )}

      {/* By Staff Breakdown */}
      <section className="bg-surface-card border border-border rounded-lg p-4 flex flex-col gap-3">
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <h2 className="font-headline text-[17px] font-bold text-on-surface">By Staff</h2>
          <div className="flex items-center gap-2">
            <input
              type="date"
              aria-label="By staff start date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
              className="min-h-[38px] px-2.5 rounded bg-surface-input border border-border text-[12px] tabular-nums"
            />
            <span className="text-muted text-[12px]">→</span>
            <input
              type="date"
              aria-label="By staff end date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
              className="min-h-[38px] px-2.5 rounded bg-surface-input border border-border text-[12px] tabular-nums"
            />
          </div>
        </div>

        {data.by_staff.length === 0 ? (
          <p className="text-[13px] text-muted py-2">No non-voided entries in this date range.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse min-w-[540px]">
              <thead>
                <tr className="border-b border-border text-[11px] font-label text-muted uppercase">
                  <th className="py-2 pr-3">Staff</th>
                  <th className="py-2 px-2 text-right">Events</th>
                  <th className="py-2 px-2 text-right">New</th>
                  <th className="py-2 px-2 text-right">Renewals</th>
                  <th className="py-2 px-2 text-right">UPI</th>
                  <th className="py-2 px-2 text-right">Cash</th>
                  <th className="py-2 px-2 text-right">Other</th>
                  <th className="py-2 pl-2 text-right">Total</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60 text-[13px] tabular-nums">
                {data.by_staff.map((row) => (
                  <tr key={row.user_id}>
                    <td className="py-2.5 pr-3 font-semibold text-on-surface">
                      {row.name}
                      {!row.is_active && (
                        <span className="ml-1 text-[11px] text-warning">(inactive)</span>
                      )}
                    </td>
                    <td className="py-2.5 px-2 text-right">{row.events}</td>
                    <td className="py-2.5 px-2 text-right text-blue-300">{row.new_members}</td>
                    <td className="py-2.5 px-2 text-right text-primary">{row.renewals}</td>
                    <td className="py-2.5 px-2 text-right text-muted">
                      {formatINR(row.by_method.UPI || 0)}
                    </td>
                    <td className="py-2.5 px-2 text-right text-muted">
                      {formatINR(row.by_method.CASH || 0)}
                    </td>
                    <td className="py-2.5 px-2 text-right text-muted">
                      {formatINR((row.by_method.CARD || 0) + (row.by_method.OTHER || 0))}
                    </td>
                    <td className="py-2.5 pl-2 text-right font-bold text-primary">
                      {formatINR(row.total_collected)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* 6-Month Revenue Chart */}
      <section className="bg-surface-card border border-border rounded-lg p-4 flex flex-col gap-4">
        <h2 className="font-headline text-[17px] font-bold text-on-surface">
          Month-by-Month Revenue (₹)
        </h2>
        <div className="grid grid-cols-6 gap-2 items-end h-44 pt-4">
          {data.monthly_revenue.map((pt) => {
            const pct = Math.max(6, Math.round((pt.total / maxRevenue) * 100));
            return (
              <div key={pt.month} className="h-full flex flex-col items-center justify-end gap-1.5">
                <span className="text-[10px] text-muted tabular-nums truncate max-w-full">
                  {pt.total >= 1000 ? `₹${(pt.total / 1000).toFixed(1)}k` : formatINR(pt.total)}
                </span>
                <div className="w-full flex-1 flex items-end">
                  <div
                    className="w-full rounded-t bg-primary/90 transition-all"
                    style={{ height: `${pct}%` }}
                    title={`${pt.label}: ${formatINR(pt.total)}`}
                  />
                </div>
                <span className="text-[11px] font-label text-muted whitespace-nowrap">
                  {pt.label.split(' ')[0]}
                </span>
              </div>
            );
          })}
        </div>
      </section>
    </main>
  );
}
