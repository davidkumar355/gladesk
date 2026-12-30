import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { apiFetch, ApiError } from '../api/client';
import type {
  AttendanceLog,
  BiometricIdentity,
  BiometricStatus,
  MemberSummary,
  User,
} from '../types';
import { formatDateTimeIST, todayISO } from '../utils/format';

interface BiometricPageProps {
  user: User;
}

export function BiometricPage({ user }: BiometricPageProps) {
  const navigate = useNavigate();
  const [status, setStatus] = useState<BiometricStatus | null>(null);
  const [checkins, setCheckins] = useState<AttendanceLog[]>([]);
  const [unlinked, setUnlinked] = useState<BiometricIdentity[]>([]);
  const [members, setMembers] = useState<MemberSummary[]>([]);
  const [selectedMemberByIdent, setSelectedMemberByIdent] = useState<Record<number, string>>({});
  const [selectedDate, setSelectedDate] = useState(todayISO());
  const [activeTab, setActiveTab] = useState<'checkins' | 'unlinked'>('checkins');
  const [loading, setLoading] = useState(true);
  const [msg, setMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      const [st, logs, unl, mems] = await Promise.all([
        apiFetch<BiometricStatus>('/api/biometric/status'),
        apiFetch<AttendanceLog[]>(`/api/biometric/checkins?date=${selectedDate}`),
        apiFetch<BiometricIdentity[]>('/api/biometric/unlinked'),
        apiFetch<MemberSummary[]>('/api/members'),
      ]);
      setStatus(st);
      setCheckins(logs);
      setUnlinked(unl);
      setMembers(mems);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Failed to load biometric data');
    } finally {
      setLoading(false);
    }
  }, [selectedDate]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  async function handleLinkUser(ident: BiometricIdentity) {
    const memberId = Number(selectedMemberByIdent[ident.id]);
    if (!memberId) return;
    setMsg(null);
    setErrMsg(null);
    try {
      await apiFetch(`/api/biometric/unlinked/${ident.id}/link`, {
        method: 'POST',
        body: JSON.stringify({ member_id: memberId }),
      });
      setMsg(`Linked RS9n User #${ident.device_pin} and queued membership sync.`);
      await loadData();
    } catch (err) {
      setErrMsg(err instanceof ApiError ? err.message : 'Linking failed');
    }
  }

  return (
    <main className="px-4 pt-4 flex flex-col gap-4">
      <header className="flex items-center justify-between gap-2 flex-wrap">
        <div>
          <h1 className="font-headline text-[24px] font-bold text-on-surface">
            Gate &amp; Check-ins
          </h1>
          <p className="text-[12px] text-muted">
            Realtime RS9n attendance punches and unlinked biometric profiles
          </p>
        </div>

        <div className="flex items-center gap-2">
          <span
            className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full border font-label text-[11px] font-bold uppercase ${
              status?.device_online
                ? 'bg-primary-muted border-primary/40 text-primary'
                : 'bg-surface-card border-border text-muted'
            }`}
          >
            <span
              className={`w-2 h-2 rounded-full ${
                status?.device_online ? 'bg-primary' : 'bg-muted'
              }`}
            />
            {status?.device_configured
              ? status.device_online
                ? `${status.device_name || 'RS9n'} Online`
                : 'RS9n Offline'
              : 'RS9n Not Configured'}
          </span>

          {user.role === 'OWNER' && (
            <Link
              to="/settings"
              className="min-h-[38px] px-3 rounded bg-surface-card border border-border text-[12px] font-label font-semibold text-on-surface inline-flex items-center"
            >
              RS9n Settings
            </Link>
          )}
        </div>
      </header>

      {msg && (
        <div className="px-3 py-2 rounded bg-primary-muted border border-primary/40 text-[13px] text-primary">
          {msg}
        </div>
      )}
      {errMsg && (
        <div className="px-3 py-2 rounded bg-error-surface border border-error text-[13px] text-on-error-surface">
          {errMsg}
        </div>
      )}

      {/* Tabs */}
      <div className="grid grid-cols-2 gap-1 border-b border-border">
        <button
          type="button"
          onClick={() => setActiveTab('checkins')}
          className={`min-h-[44px] border-b-2 font-label text-[13px] font-semibold ${
            activeTab === 'checkins'
              ? 'border-primary text-primary'
              : 'border-transparent text-muted hover:text-on-surface'
          }`}
        >
          Check-ins ({checkins.length})
        </button>
        <button
          type="button"
          onClick={() => setActiveTab('unlinked')}
          className={`min-h-[44px] border-b-2 font-label text-[13px] font-semibold ${
            activeTab === 'unlinked'
              ? 'border-primary text-primary'
              : 'border-transparent text-muted hover:text-on-surface'
          }`}
        >
          Unlinked RS9n Users ({unlinked.length})
        </button>
      </div>

      {activeTab === 'checkins' && (
        <section className="flex flex-col gap-3">
          <div className="flex items-center justify-between gap-2">
            <input
              type="date"
              value={selectedDate}
              onChange={(e) => setSelectedDate(e.target.value)}
              className="min-h-[40px] px-3 rounded bg-surface-card border border-border text-[13px] tabular-nums"
            />
            <button
              type="button"
              onClick={loadData}
              className="min-h-[40px] px-3 rounded bg-surface-card border border-border text-[12px] font-label font-semibold text-primary"
            >
              Refresh
            </button>
          </div>

          <div className="bg-surface-card border border-border rounded-lg divide-y divide-border">
            {loading ? (
              <div className="p-4 text-[13px] text-muted">Loading check-ins...</div>
            ) : checkins.length === 0 ? (
              <div className="p-4 text-[13px] text-muted">No check-ins recorded for {selectedDate}.</div>
            ) : (
              checkins.map((log) => (
                <div key={log.id} className="p-3.5 flex items-center justify-between gap-2">
                  <div>
                    {log.member_id ? (
                      <Link
                        to={`/members/${log.member_id}`}
                        className="font-title text-[15px] font-bold text-on-surface hover:text-primary"
                      >
                        {log.member_name}{' '}
                        <span className="text-[12px] text-muted tabular-nums">
                          #{log.member_user_code ?? log.device_pin}
                        </span>
                      </Link>
                    ) : (
                      <p className="font-title text-[15px] font-bold text-warning">
                        Unlinked User #{log.device_pin}
                      </p>
                    )}
                    <p className="text-[12px] text-muted tabular-nums">
                      {formatDateTimeIST(log.checked_in_at)} · {log.verify_mode}
                    </p>
                  </div>
                  <span
                    className={`px-2.5 py-1 rounded-full font-label text-[11px] font-bold uppercase ${
                      log.verify_status === 'ALLOWED'
                        ? 'bg-primary-muted text-primary'
                        : 'bg-error-surface text-on-error-surface'
                    }`}
                  >
                    {log.verify_status}
                  </span>
                </div>
              ))
            )}
          </div>
        </section>
      )}

      {activeTab === 'unlinked' && (
        <section className="flex flex-col gap-3">
          <p className="text-[12px] text-muted">
            Users enrolled directly on the RS9n keypad appear here until linked to a GlaDesk member profile.
          </p>
          <div className="bg-surface-card border border-border rounded-lg divide-y divide-border">
            {unlinked.length === 0 ? (
              <div className="p-4 text-[13px] text-muted">
                All RS9n users are linked to GlaDesk members.
              </div>
            ) : (
              unlinked.map((ident) => (
                <div key={ident.id} className="p-3.5 flex flex-col gap-2.5">
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <div>
                      <p className="font-title text-[15px] font-bold text-on-surface">
                        #{ident.device_pin}{' '}
                        {ident.device_name ? `· ${ident.device_name}` : '· Unnamed on RS9n'}
                      </p>
                      <p className="text-[12px] text-muted">
                        Fingerprints stored: {ident.finger_count}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => {
                        const qs = new URLSearchParams({
                          user_code: String(ident.device_pin),
                          ...(ident.device_name ? { name: ident.device_name } : {}),
                        });
                        navigate(`/members/new?${qs.toString()}`);
                      }}
                      className="min-h-[38px] px-3 rounded bg-primary text-on-primary font-label text-[12px] font-bold"
                    >
                      + Create Member (#{ident.device_pin})
                    </button>
                  </div>

                  <div className="flex items-center gap-2">
                    <select
                      value={selectedMemberByIdent[ident.id] || ''}
                      onChange={(e) =>
                        setSelectedMemberByIdent((prev) => ({
                          ...prev,
                          [ident.id]: e.target.value,
                        }))
                      }
                      className="flex-1 min-h-[40px] px-2.5 rounded bg-surface-input border border-border text-[13px]"
                    >
                      <option value="">Link to existing member...</option>
                      {members.map((m) => (
                        <option key={m.id} value={m.id}>
                          {m.full_name} {m.user_code ? `(#${m.user_code})` : ''}
                        </option>
                      ))}
                    </select>
                    <button
                      type="button"
                      disabled={!selectedMemberByIdent[ident.id]}
                      onClick={() => handleLinkUser(ident)}
                      className="min-h-[40px] px-3 rounded bg-surface-input border border-border text-[12px] font-label font-semibold text-primary disabled:opacity-40"
                    >
                      Link &amp; Sync
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </section>
      )}
    </main>
  );
}
