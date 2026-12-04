import { useCallback, useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { apiFetch } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import type { MemberSummary } from '../types';
import { formatDateIST, formatDaysDelta, formatPhoneDisplay } from '../utils/format';

const CHIPS = [
  { key: 'ALL', label: 'All' },
  { key: 'ACTIVE', label: 'Active' },
  { key: 'EXPIRING_SOON', label: 'Expiring Soon' },
  { key: 'EXPIRED', label: 'Expired' },
  { key: 'FROZEN', label: 'Frozen' },
] as const;

export function MembersListPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialStatus = searchParams.get('status') || 'ALL';
  const [query, setQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState(initialStatus);
  const [members, setMembers] = useState<MemberSummary[]>([]);
  const [loading, setLoading] = useState(true);

  const loadMembers = useCallback(async (qVal: string, sVal: string) => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (qVal.trim()) params.set('q', qVal.trim());
      if (sVal !== 'ALL') params.set('status', sVal);
      const data = await apiFetch<MemberSummary[]>(`/api/members?${params.toString()}`);
      setMembers(data);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => {
      loadMembers(query, statusFilter);
    }, 120);
    return () => clearTimeout(timer);
  }, [query, statusFilter, loadMembers]);

  function handleChipClick(key: string) {
    setStatusFilter(key);
    if (key === 'ALL') {
      searchParams.delete('status');
    } else {
      searchParams.set('status', key);
    }
    setSearchParams(searchParams, { replace: true });
  }

  return (
    <main className="px-4 pt-4 flex flex-col gap-4">
      <div className="flex items-center justify-between gap-2">
        <h1 className="font-headline text-[24px] font-bold text-on-surface">
          Members <span className="text-[14px] font-body text-muted tabular-nums">({members.length})</span>
        </h1>
        <div className="flex items-center gap-2">
          <Link
            to="/import"
            className="inline-flex items-center gap-1 min-h-[44px] px-3 rounded bg-surface-card border border-border text-[12px] font-label font-semibold text-on-surface hover:border-primary/50"
          >
            <span className="material-symbols-outlined text-[16px]">upload_file</span>
            <span>Import</span>
          </Link>
          <Link
            to="/members/new"
            className="inline-flex items-center gap-1 min-h-[44px] px-3.5 rounded bg-primary text-on-primary text-[13px] font-label font-bold hover:brightness-110"
          >
            <span className="material-symbols-outlined text-[18px]">add</span>
            <span>Add</span>
          </Link>
        </div>
      </div>

      {/* Instant Search */}
      <div className="flex items-center w-full min-h-[48px] bg-surface-input border border-border focus-within:border-primary rounded-input px-3.5">
        <span className="material-symbols-outlined text-primary text-[20px] mr-2 shrink-0">
          search
        </span>
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search name, +91 phone, or #User ID..."
          className="w-full bg-transparent border-0 p-0 text-[14px] text-on-surface-input placeholder:text-muted focus:ring-0 focus:outline-none"
        />
        {query && (
          <button
            type="button"
            onClick={() => setQuery('')}
            aria-label="Clear search"
            className="inline-flex items-center justify-center w-9 h-9 text-muted hover:text-on-surface"
          >
            <span className="material-symbols-outlined text-[18px]">close</span>
          </button>
        )}
      </div>

      {/* Status Filter Chips */}
      <div className="flex items-center gap-2 overflow-x-auto pb-1">
        {CHIPS.map((chip) => {
          const active = statusFilter === chip.key;
          return (
            <button
              key={chip.key}
              type="button"
              onClick={() => handleChipClick(chip.key)}
              className={`min-h-[44px] px-3.5 rounded-full font-label text-[12px] whitespace-nowrap transition-colors ${
                active
                  ? 'bg-primary text-on-primary font-bold'
                  : 'bg-surface-card border border-border text-muted hover:text-on-surface font-semibold'
              }`}
            >
              {chip.label}
            </button>
          );
        })}
      </div>

      {/* Member Rows */}
      <div className="flex flex-col gap-2.5 md:grid md:grid-cols-2">
        {loading && members.length === 0 ? (
          <div className="text-[14px] text-muted py-6">Loading members...</div>
        ) : members.length === 0 ? (
          <div className="md:col-span-2 bg-surface-card border border-border rounded-lg p-6 text-center text-[13px] text-muted">
            No members match your filter.
          </div>
        ) : (
          members.map((m) => {
            const cm = m.current_membership;
            const status = cm?.computed_status ?? 'EXPIRED';
            const badgeText =
              status === 'ACTIVE'
                ? 'Active'
                : status === 'FROZEN'
                ? 'Frozen'
                : cm
                ? formatDaysDelta(cm.days_delta)
                : 'No Plan';

            return (
              <Link
                key={m.id}
                to={`/members/${m.id}`}
                className="bg-surface-card border border-border hover:border-primary/40 rounded-lg p-3.5 flex items-center justify-between gap-3 transition-colors"
              >
                <div className="min-w-0 flex flex-col gap-1">
                  <div className="flex items-center gap-2">
                    <span className="font-title text-[16px] font-bold text-on-surface-card truncate">
                      {m.full_name}
                    </span>
                    {m.user_code !== null && (
                      <span className="px-1.5 py-0.5 rounded-sm bg-surface-input border border-border text-muted font-label text-[11px] font-bold tabular-nums">
                        #{m.user_code}
                      </span>
                    )}
                  </div>
                  <p className="text-[13px] text-muted tabular-nums">
                    {formatPhoneDisplay(m.phone)}
                    {cm ? ` · ${cm.plan_name} · Exp ${formatDateIST(cm.end_date)}` : ''}
                  </p>
                </div>

                <StatusBadge status={status} label={badgeText} />
              </Link>
            );
          })
        )}
      </div>
    </main>
  );
}
