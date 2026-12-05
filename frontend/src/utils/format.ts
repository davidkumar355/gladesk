const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export function formatDateIST(isoDate: string | null | undefined): string {
  if (!isoDate) return '—';
  const datePart = isoDate.slice(0, 10);
  const [y, m, d] = datePart.split('-').map(Number);
  if (!y || !m || !d) return isoDate;
  return `${String(d).padStart(2, '0')} ${MONTHS[m - 1]} ${y}`;
}

export function formatDateTimeIST(isoTimestamp: string | null | undefined): string {
  if (!isoTimestamp) return '—';
  const dt = new Date(isoTimestamp);
  if (Number.isNaN(dt.getTime())) return isoTimestamp;
  return dt.toLocaleString('en-IN', {
    timeZone: 'Asia/Kolkata',
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: true,
  });
}

export function todayISO(): string {
  const now = new Date();
  const ist = new Date(now.toLocaleString('en-US', { timeZone: 'Asia/Kolkata' }));
  const y = ist.getFullYear();
  const m = String(ist.getMonth() + 1).padStart(2, '0');
  const d = String(ist.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function addDaysISO(isoDate: string, days: number): string {
  const [y, m, d] = isoDate.slice(0, 10).split('-').map(Number);
  if (!y || !m || !d) return isoDate;
  const dt = new Date(Date.UTC(y, m - 1, d + days));
  return dt.toISOString().slice(0, 10);
}

export function formatINR(amount: number): string {
  return `₹${Number(amount || 0).toLocaleString('en-IN')}`;
}

export function formatPhoneDisplay(e164: string | null | undefined): string {
  if (!e164) return 'No phone';
  const digits = e164.replace(/\D/g, '');
  if (digits.length === 12 && digits.startsWith('91')) {
    const nat = digits.slice(2);
    return `+91 ${nat.slice(0, 5)} ${nat.slice(5)}`;
  }
  return e164;
}

export function formatDaysDelta(daysDelta: number): string {
  if (daysDelta === 0) return 'Expires today';
  if (daysDelta === 1) return '1 day left';
  if (daysDelta > 1) return `${daysDelta} days left`;
  const overdue = Math.abs(daysDelta);
  return overdue === 1 ? '1d overdue' : `${overdue}d overdue`;
}

export function formatReminderTypeLabel(reminderType: string): string {
  if (reminderType === 'EXPIRY_DAY') return 'EXPIRY DAY';
  if (reminderType === 'OVERDUE_3') return '3D OVERDUE';
  if (reminderType.startsWith('T_MINUS_')) {
    const n = reminderType.replace('T_MINUS_', '');
    return `${n} DAYS LEFT`;
  }
  return reminderType;
}
