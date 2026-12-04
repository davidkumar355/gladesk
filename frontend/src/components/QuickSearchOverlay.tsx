import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiFetch } from '../api/client';
import type { MemberSummary } from '../types';
import { formatDateIST, formatDaysDelta, formatPhoneDisplay } from '../utils/format';
import { StatusBadge } from './StatusBadge';

interface QuickSearchOverlayProps {
  open: boolean;
  onClose: () => void;
  onRenewMember: (member: MemberSummary) => void;
}

export function QuickSearchOverlay({ open, onClose, onRenewMember }: QuickSearchOverlayProps) {
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<MemberSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();

  useEffect(() => {
    if (open) {
      setTimeout(() => inputRef.current?.focus(), 40);
    } else {
      setQuery('');
      setResults([]);
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const trimmed = query.trim();
    if (!trimmed) {
      setResults([]);
      return;
    }
    const timer = setTimeout(async () => {
      setLoading(true);
      try {
        const data = await apiFetch<MemberSummary[]>(
          `/api/members?q=${encodeURIComponent(trimmed)}`
        );
        setResults(data.slice(0, 8));
      } catch {
        setResults([]);
      } finally {
        setLoading(false);
      }
    }, 140);
    return () => clearTimeout(timer);
  }, [query, open]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex flex-col items-center">
      <div
        className="fixed inset-0 bg-surface/80 backdrop-blur-[2px]"
        onClick={onClose}
        aria-label="Dismiss search overlay"
      />
      <div className="relative z-10 w-full max-w-[440px] md:max-w-xl px-4 pt-4 flex flex-col gap-3">
        <div className="flex items-center w-full min-h-[52px] bg-surface-input border-[1.5px] border-primary rounded-input px-3.5 shadow-[0_0_20px_rgba(57,255,20,0.22)]">
          <span className="material-symbols-outlined text-primary text-[22px] mr-2.5 shrink-0">
            search
          </span>
          <input
            ref={inputRef}
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search name, +91 phone, or ID (e.g. 186)..."
            className="w-full bg-transparent border-0 p-0 text-[14px] text-on-surface-input placeholder:text-muted focus:ring-0 focus:outline-none"
          />
          <button
            type="button"
            onClick={() => {
              if (query) {
                setQuery('');
              } else {
                onClose();
              }
            }}
            aria-label="Clear or close search"
            className="inline-flex items-center justify-center w-11 h-11 -mr-2 rounded-full text-muted hover:text-on-surface"
          >
            <span className="material-symbols-outlined text-[20px]">close</span>
          </button>
        </div>

        {query.trim().length > 0 && (
          <div className="bg-surface-card border border-border rounded-lg divide-y divide-border overflow-hidden shadow-[0_16px_40px_rgba(0,0,0,0.75)] max-h-[65vh] overflow-y-auto">
            {loading && results.length === 0 ? (
              <div className="p-4 text-[13px] text-muted">Searching members...</div>
            ) : results.length === 0 ? (
              <div className="p-4 text-[13px] text-muted">No matching members found.</div>
            ) : (
              results.map((m) => {
                const cm = m.current_membership;
                const badgeLabel = cm
                  ? cm.computed_status === 'ACTIVE'
                    ? `Active · ${formatDateIST(cm.end_date)}`
                    : cm.computed_status === 'FROZEN'
                    ? 'Frozen'
                    : formatDaysDelta(cm.days_delta)
                  : 'No Plan';
                return (
                  <div
                    key={m.id}
                    className="p-3.5 flex items-center justify-between gap-3 bg-surface-card hover:bg-surface-input transition-colors"
                  >
                    <button
                      type="button"
                      onClick={() => {
                        onClose();
                        navigate(`/members/${m.id}`);
                      }}
                      className="min-w-0 flex-1 text-left flex flex-col gap-1"
                    >
                      <div className="flex items-center gap-2">
                        <span className="font-title text-[15px] font-bold text-on-surface-card truncate">
                          {m.full_name}
                        </span>
                        {m.user_code !== null && (
                          <span className="inline-flex items-center px-1.5 py-0.5 rounded-sm bg-surface-input border border-border text-muted font-label text-[11px] font-bold tabular-nums">
                            #{m.user_code}
                          </span>
                        )}
                      </div>
                      <p className="text-[13px] text-muted tabular-nums">
                        {formatPhoneDisplay(m.phone)}
                      </p>
                      {cm && (
                        <div className="pt-0.5">
                          <StatusBadge status={cm.computed_status} label={badgeLabel} />
                        </div>
                      )}
                    </button>

                    {cm && cm.computed_status !== 'ACTIVE' ? (
                      <button
                        type="button"
                        onClick={() => {
                          onClose();
                          onRenewMember(m);
                        }}
                        className="shrink-0 inline-flex items-center justify-center min-h-[44px] px-4 rounded bg-primary text-on-primary font-label text-[14px] font-bold hover:brightness-110 active:scale-[0.98]"
                      >
                        Renew
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={() => {
                          onClose();
                          navigate(`/members/${m.id}`);
                        }}
                        className="shrink-0 inline-flex items-center justify-center min-h-[44px] px-4 rounded bg-surface-input border border-border text-on-surface hover:border-primary/40 font-label text-[13px] font-semibold"
                      >
                        View
                      </button>
                    )}
                  </div>
                );
              })
            )}
          </div>
        )}

        <p className="text-[12px] text-muted text-center">Tap outside results to dismiss</p>
      </div>
    </div>
  );
}
