import type { MembershipStatus } from '../types';

interface StatusBadgeProps {
  status: MembershipStatus;
  label?: string;
}

const STYLES: Record<MembershipStatus, string> = {
  ACTIVE: 'bg-primary-muted border-primary/30 text-primary',
  EXPIRING_SOON: 'bg-warning-surface border-warning/30 text-warning',
  EXPIRED: 'bg-error-surface border-error/40 text-on-error-surface',
  FROZEN: 'bg-surface-input border-border text-muted',
};

const DEFAULT_LABELS: Record<MembershipStatus, string> = {
  ACTIVE: 'Active',
  EXPIRING_SOON: 'Expiring Soon',
  EXPIRED: 'Expired',
  FROZEN: 'Frozen',
};

export function StatusBadge({ status, label }: StatusBadgeProps) {
  return (
    <span
      className={`inline-flex items-center px-2.5 py-1 rounded-full border font-label text-[11px] font-bold tracking-wider uppercase shrink-0 tabular-nums ${STYLES[status]}`}
    >
      {label ?? DEFAULT_LABELS[status]}
    </span>
  );
}
