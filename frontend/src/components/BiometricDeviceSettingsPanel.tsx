import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { apiFetch, ApiError } from '../api/client';
import type {
  AdmsBlockMode,
  AdmsDateFormat,
  BiometricCommand,
  BiometricDevice,
  BiometricRawLog,
} from '../types';
import { formatDateTimeIST } from '../utils/format';

export function BiometricDeviceSettingsPanel() {
  const [device, setDevice] = useState<BiometricDevice | null>(null);
  const [name, setName] = useState('Main Gate RS9n');
  const [serialNumber, setSerialNumber] = useState('');
  const [isActive, setIsActive] = useState(true);
  const [autoSync, setAutoSync] = useState(true);
  const [blockExpired, setBlockExpired] = useState(true);
  const [honorGrace, setHonorGrace] = useState(true);
  const [dateFormat, setDateFormat] = useState<AdmsDateFormat>('ISO_DATETIME');
  const [blockMode, setBlockMode] = useState<AdmsBlockMode>('BOTH');
  const [syncInterval, setSyncInterval] = useState('10');
  const [fingerId, setFingerId] = useState('0');
  const [enrollRetry, setEnrollRetry] = useState('3');

  const [commands, setCommands] = useState<BiometricCommand[]>([]);
  const [rawLogs, setRawLogs] = useState<BiometricRawLog[]>([]);
  const [showInspector, setShowInspector] = useState(false);
  const [showVpsConfig, setShowVpsConfig] = useState(false);
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const loadBiometricAdmin = useCallback(async () => {
    try {
      const [dev, cmds, logs] = await Promise.all([
        apiFetch<BiometricDevice | null>('/api/biometric/device'),
        apiFetch<BiometricCommand[]>('/api/biometric/commands?limit=25'),
        apiFetch<BiometricRawLog[]>('/api/biometric/debug-logs'),
      ]);
      if (dev) {
        setDevice(dev);
        setName(dev.name);
        setSerialNumber(dev.serial_number);
        setIsActive(dev.is_active);
        setAutoSync(dev.auto_sync_enabled);
        setBlockExpired(dev.block_expired_enabled);
        setHonorGrace(dev.honor_grace_period);
        setDateFormat(dev.adms_date_format);
        setBlockMode(dev.adms_block_mode);
        setSyncInterval(String(dev.sync_interval_sec));
        setFingerId(String(dev.default_finger_id));
        setEnrollRetry(String(dev.enroll_retry_count));
      }
      setCommands(cmds);
      setRawLogs(logs);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Failed to load RS9n settings');
    }
  }, []);

  useEffect(() => {
    loadBiometricAdmin();
  }, [loadBiometricAdmin]);

  async function handleSaveDevice(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    setMsg(null);
    setErrMsg(null);
    try {
      const saved = await apiFetch<BiometricDevice>('/api/biometric/device', {
        method: 'PUT',
        body: JSON.stringify({
          name: name.trim() || 'Main Gate RS9n',
          serial_number: serialNumber.trim(),
          is_active: isActive,
          auto_sync_enabled: autoSync,
          block_expired_enabled: blockExpired,
          honor_grace_period: honorGrace,
          adms_date_format: dateFormat,
          adms_block_mode: blockMode,
          sync_interval_sec: Math.max(2, Number(syncInterval) || 10),
          default_finger_id: Math.min(9, Math.max(0, Number(fingerId) || 0)),
          enroll_retry_count: Math.min(5, Math.max(1, Number(enrollRetry) || 3)),
        }),
      });
      setDevice(saved);
      setMsg('RS9n biometric device settings saved.');
      await loadBiometricAdmin();
    } catch (err) {
      setErrMsg(err instanceof ApiError ? err.message : 'Could not save device settings');
    } finally {
      setSaving(false);
    }
  }

  async function handleAction(endpoint: string, label: string) {
    setMsg(null);
    setErrMsg(null);
    try {
      await apiFetch(endpoint, { method: 'POST' });
      setMsg(`${label} queued for RS9n.`);
      await loadBiometricAdmin();
    } catch (err) {
      setErrMsg(err instanceof ApiError ? err.message : `${label} failed`);
    }
  }

  async function handleRetryCommand(cmdId: number) {
    setMsg(null);
    setErrMsg(null);
    try {
      await apiFetch(`/api/biometric/commands/${cmdId}/retry`, { method: 'POST' });
      setMsg(`Command #${cmdId} re-queued.`);
      await loadBiometricAdmin();
    } catch (err) {
      setErrMsg(err instanceof ApiError ? err.message : 'Retry failed');
    }
  }

  const originHost = typeof window !== 'undefined' ? window.location.host : 'gladesk.onrender.com';
  const nginxSnippet = `server {
    listen 80 default_server;
    server_name _;

    location /iclock/ {
        proxy_pass https://${originHost}/iclock/;
        proxy_ssl_server_name on;
        proxy_set_header Host ${originHost};
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Relay-Secret "YOUR_BIOMETRIC_RELAY_SECRET";
        proxy_read_timeout 30s;
    }
}`;

  const unknownSnDetected = rawLogs.find(
    (r) => r.device_sn && (!device || r.device_sn !== device.serial_number)
  )?.device_sn;

  return (
    <section className="bg-surface-card border border-border rounded-lg p-4 flex flex-col gap-4">
      <div className="flex items-start justify-between gap-2 flex-wrap">
        <div>
          <h2 className="font-headline text-[17px] font-bold text-on-surface">
            Realtime RS9n Biometric Device
          </h2>
          <p className="text-[12px] text-muted">
            UI-controlled ADMS sync, validity gating, remote enrollment &amp; protocol inspector
          </p>
        </div>

        <span
          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border font-label text-[11px] font-bold uppercase ${
            device?.is_online
              ? 'bg-primary-muted border-primary/40 text-primary'
              : 'bg-surface-input border-border text-muted'
          }`}
        >
          <span
            className={`w-2 h-2 rounded-full ${
              device?.is_online ? 'bg-primary' : 'bg-muted'
            }`}
          />
          {device ? (device.is_online ? 'Online' : 'Offline') : 'Not Configured'}
        </span>
      </div>

      {device?.last_seen_at && (
        <p className="text-[12px] text-muted tabular-nums">
          Last ping: {formatDateTimeIST(device.last_seen_at)} · Highest PIN: #{device.highest_device_pin}
          {device.firmware_info ? ` · ${device.firmware_info}` : ''}
        </p>
      )}

      {unknownSnDetected && (
        <div className="px-3 py-2 rounded bg-warning-surface border border-warning/40 text-[12px] text-warning flex items-center justify-between gap-2 flex-wrap">
          <span>
            Detected incoming RS9n serial <strong>{unknownSnDetected}</strong>
          </span>
          <button
            type="button"
            onClick={() => setSerialNumber(unknownSnDetected)}
            className="px-2.5 py-1 rounded bg-warning text-on-warning font-label text-[11px] font-bold"
          >
            Use This SN
          </button>
        </div>
      )}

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

      <form onSubmit={handleSaveDevice} className="flex flex-col gap-3">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <div className="flex flex-col gap-1">
            <label className="font-label text-[11px] font-bold text-muted uppercase">
              Device Name
            </label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px]"
            />
          </div>
          <div className="flex flex-col gap-1">
            <label className="font-label text-[11px] font-bold text-muted uppercase">
              RS9n Serial Number (SN)
            </label>
            <input
              type="text"
              required
              value={serialNumber}
              onChange={(e) => setSerialNumber(e.target.value)}
              placeholder="e.g. RSS923120045"
              className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[14px] font-mono"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1">
          <label className="flex items-center gap-2 text-[13px] text-on-surface">
            <input
              type="checkbox"
              checked={isActive}
              onChange={(e) => setIsActive(e.target.checked)}
            />
            <span>Device active</span>
          </label>
          <label className="flex items-center gap-2 text-[13px] text-on-surface">
            <input
              type="checkbox"
              checked={autoSync}
              onChange={(e) => setAutoSync(e.target.checked)}
            />
            <span>Auto-sync on Add / Renew / Freeze / Edit</span>
          </label>
          <label className="flex items-center gap-2 text-[13px] text-on-surface">
            <input
              type="checkbox"
              checked={blockExpired}
              onChange={(e) => setBlockExpired(e.target.checked)}
            />
            <span>Auto-block expired members at gate</span>
          </label>
          <label className="flex items-center gap-2 text-[13px] text-on-surface">
            <input
              type="checkbox"
              checked={honorGrace}
              onChange={(e) => setHonorGrace(e.target.checked)}
            />
            <span>Honor Grace Period at gate</span>
          </label>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-4 gap-3 pt-1">
          <div className="flex flex-col gap-1">
            <label className="font-label text-[11px] font-bold text-muted uppercase">
              ADMS Date Format
            </label>
            <select
              value={dateFormat}
              onChange={(e) => setDateFormat(e.target.value as AdmsDateFormat)}
              className="min-h-[42px] px-2.5 rounded bg-surface-input border border-border text-[13px]"
            >
              <option value="ISO_DATETIME">YYYY-MM-DD HH:MM:SS</option>
              <option value="COMPACT_DATE">YYYYMMDD</option>
            </select>
          </div>
          <div className="flex flex-col gap-1">
            <label className="font-label text-[11px] font-bold text-muted uppercase">
              Block Method
            </label>
            <select
              value={blockMode}
              onChange={(e) => setBlockMode(e.target.value as AdmsBlockMode)}
              className="min-h-[42px] px-2.5 rounded bg-surface-input border border-border text-[13px]"
            >
              <option value="BOTH">Dates + Disable Flag</option>
              <option value="DISABLE_FLAG">Disable Flag Only</option>
              <option value="DATE_EXPIRY">Validity Dates Only</option>
            </select>
          </div>
          <div className="flex flex-col gap-1">
            <label className="font-label text-[11px] font-bold text-muted uppercase">
              Poll Interval (sec)
            </label>
            <input
              type="number"
              min={2}
              max={300}
              value={syncInterval}
              onChange={(e) => setSyncInterval(e.target.value)}
              className="min-h-[42px] px-3 rounded bg-surface-input border border-border text-[13px] tabular-nums"
            />
          </div>
          <div className="flex flex-col gap-1">
            <label className="font-label text-[11px] font-bold text-muted uppercase">
              Default Finger ID (0–9)
            </label>
            <input
              type="number"
              min={0}
              max={9}
              value={fingerId}
              onChange={(e) => setFingerId(e.target.value)}
              className="min-h-[42px] px-3 rounded bg-surface-input border border-border text-[13px] tabular-nums"
            />
          </div>
        </div>

        <div className="flex flex-wrap gap-2 pt-1">
          <button
            type="submit"
            disabled={saving}
            className="min-h-[44px] px-4 rounded bg-primary text-on-primary font-label text-[13px] font-bold hover:brightness-110 disabled:opacity-50"
          >
            {saving ? 'Saving...' : 'Save RS9n Settings'}
          </button>

          {device && (
            <>
              <button
                type="button"
                onClick={() => handleAction('/api/biometric/device/pull-users', 'Pull Users & Fingerprints')}
                className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[12px] font-label font-semibold text-on-surface hover:border-primary/50"
              >
                Pull Users from RS9n
              </button>
              <button
                type="button"
                onClick={() => handleAction('/api/biometric/device/sync-all', 'Sync All Members')}
                className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[12px] font-label font-semibold text-on-surface hover:border-primary/50"
              >
                Sync All Members
              </button>
              <button
                type="button"
                onClick={() => handleAction('/api/biometric/device/sync-time', 'Clock Sync to IST')}
                className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[12px] font-label font-semibold text-on-surface hover:border-primary/50"
              >
                Sync Clock (IST)
              </button>
            </>
          )}
        </div>
      </form>

      {/* Collapsible VPS Nginx Config Helper */}
      <div className="border-t border-border pt-3 flex flex-col gap-2">
        <div className="flex items-center justify-between gap-2 flex-wrap">
          <button
            type="button"
            onClick={() => setShowVpsConfig((v) => !v)}
            className="text-[12px] font-label font-bold text-primary underline text-left"
          >
            {showVpsConfig ? '− Hide Static-IP VPS Relay Setup' : '+ Show Static-IP VPS Relay (Nginx :80) Setup'}
          </button>
          <button
            type="button"
            onClick={() => setShowInspector((v) => !v)}
            className="text-[12px] font-label font-bold text-muted underline text-right hover:text-on-surface"
          >
            {showInspector
              ? '− Hide Queue & Protocol Inspector'
              : `+ Command Queue (${commands.length}) & Protocol Inspector (${rawLogs.length})`}
          </button>
        </div>

        {showVpsConfig && (
          <div className="bg-surface-input border border-border rounded p-3 flex flex-col gap-2">
            <p className="text-[12px] text-muted">
              1) On your AWS EC2 / Oracle Free Tier VPS Nginx, add this block (Relay Secret configured:{' '}
              <strong>{device?.relay_secret_configured ? 'Yes' : 'Optional / Not set'}</strong>).
              2) On RS9n <strong>Menu → Comm. → Cloud Server</strong>, enter your VPS Static IP &amp; Port <code>80</code>.
            </p>
            <pre className="text-[11px] font-mono bg-surface p-2.5 rounded border border-border overflow-x-auto text-on-surface">
              {nginxSnippet}
            </pre>
          </div>
        )}

        {showInspector && (
          <div className="flex flex-col gap-3 pt-1">
            <div className="bg-surface-input border border-border rounded p-3 flex flex-col gap-2">
              <div className="flex items-center justify-between">
                <h3 className="font-label text-[11px] font-bold uppercase text-muted">
                  Recent ADMS Commands ({commands.length})
                </h3>
                <button
                  type="button"
                  onClick={loadBiometricAdmin}
                  className="text-[11px] text-primary font-label font-bold underline"
                >
                  Refresh
                </button>
              </div>
              {commands.length === 0 ? (
                <p className="text-[12px] text-muted">No commands queued yet.</p>
              ) : (
                <div className="divide-y divide-border max-h-56 overflow-y-auto">
                  {commands.map((c) => (
                    <div key={c.id} className="py-2 flex items-start justify-between gap-2 text-[12px]">
                      <div className="min-w-0">
                        <p className="font-semibold text-on-surface">
                          #{c.id} {c.command_type}
                          {c.member_name ? ` · ${c.member_name}` : ''}
                        </p>
                        <p className="text-[11px] font-mono text-muted truncate">{c.payload_text}</p>
                        <p className="text-[11px] text-muted tabular-nums">
                          {formatDateTimeIST(c.created_at)} · Attempts: {c.attempts}
                          {c.error_message ? ` · ${c.error_message}` : ''}
                        </p>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-label font-bold uppercase ${
                            c.status === 'ACK'
                              ? 'bg-primary-muted text-primary'
                              : c.status === 'FAILED'
                              ? 'bg-error-surface text-on-error-surface'
                              : 'bg-surface border border-border text-muted'
                          }`}
                        >
                          {c.status}
                        </span>
                        {(c.status === 'FAILED' || c.status === 'SENT') && (
                          <button
                            type="button"
                            onClick={() => handleRetryCommand(c.id)}
                            className="px-2 py-0.5 rounded bg-surface border border-border text-[10px] font-label font-bold text-primary"
                          >
                            Retry
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="bg-surface-input border border-border rounded p-3 flex flex-col gap-2">
              <h3 className="font-label text-[11px] font-bold uppercase text-muted">
                Protocol Inspector (Last {rawLogs.length} /iclock/* packets)
              </h3>
              {rawLogs.length === 0 ? (
                <p className="text-[12px] text-muted">No RS9n traffic received yet.</p>
              ) : (
                <div className="divide-y divide-border max-h-56 overflow-y-auto">
                  {rawLogs.map((r) => (
                    <div key={r.id} className="py-1.5 text-[11px] font-mono">
                      <p className="text-on-surface">
                        [{formatDateTimeIST(r.created_at)}] {r.method} {r.path}?{r.query_string}
                      </p>
                      {r.body_preview && (
                        <p className="text-muted truncate">IN: {r.body_preview}</p>
                      )}
                      <p className="text-primary truncate">OUT: {r.response_preview}</p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
