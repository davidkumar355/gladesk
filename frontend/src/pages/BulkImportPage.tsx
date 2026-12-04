import { useState, type ChangeEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { apiFetch, ApiError } from '../api/client';
import type { ImportPreviewResponse } from '../types';
import { formatDateIST, formatINR } from '../utils/format';

interface QuickEntryRow {
  user_code: string;
  name: string;
  phone: string;
  plan: string;
  start_date: string;
  end_date: string;
  amount_paid: string;
}

const emptyRow = (): QuickEntryRow => ({
  user_code: '',
  name: '',
  phone: '',
  plan: 'Monthly',
  start_date: '',
  end_date: '',
  amount_paid: '1000',
});

export function BulkImportPage() {
  const navigate = useNavigate();
  const [mode, setMode] = useState<'grid' | 'csv'>('grid');
  const [gridRows, setGridRows] = useState<QuickEntryRow[]>([emptyRow(), emptyRow(), emptyRow()]);
  const [preview, setPreview] = useState<ImportPreviewResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  function updateCell(idx: number, key: keyof QuickEntryRow, val: string) {
    setGridRows((prev) => prev.map((r, i) => (i === idx ? { ...r, [key]: val } : r)));
  }

  async function handleValidateGrid() {
    setLoading(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const nonEmpty = gridRows.filter((r) => r.name.trim() || r.phone.trim());
      if (nonEmpty.length === 0) {
        setError('Enter at least one member row first.');
        setLoading(false);
        return;
      }
      const res = await apiFetch<ImportPreviewResponse>('/api/import/preview', {
        method: 'POST',
        body: JSON.stringify({
          rows: nonEmpty.map((r) => ({
            user_code: r.user_code.trim() ? Number(r.user_code.trim()) : null,
            name: r.name,
            phone: r.phone,
            plan: r.plan,
            start_date: r.start_date,
            end_date: r.end_date,
            amount_paid: r.amount_paid,
          })),
        }),
      });
      setPreview(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Validation failed');
    } finally {
      setLoading(false);
    }
  }

  async function handleCsvUpload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setLoading(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const res = await apiFetch<ImportPreviewResponse>('/api/import/preview-csv', {
        method: 'POST',
        body: fd,
      });
      setPreview(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'CSV parse failed');
    } finally {
      setLoading(false);
    }
  }

  async function handleCommitValid() {
    if (!preview) return;
    const validRows = preview.rows.filter((r) => r.valid);
    if (validRows.length === 0) return;
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<{ imported_count: number }>('/api/import/commit', {
        method: 'POST',
        body: JSON.stringify({
          rows: validRows.map((r) => ({
            name: r.name,
            phone: r.normalized_phone,
            user_code: r.user_code,
            plan_id: r.plan_id,
            plan_name: r.plan,
            start_date: r.start_date,
            end_date: r.end_date,
            amount_paid: r.amount_paid ?? 0,
          })),
        }),
      });
      setSuccessMsg(`Imported ${res.imported_count} members successfully.`);
      setPreview(null);
      setGridRows([emptyRow(), emptyRow(), emptyRow()]);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Import commit failed');
    } finally {
      setLoading(false);
    }
  }

  function downloadSampleCsv() {
    const csv =
      'name,phone,plan,start_date,end_date,amount_paid,user_code\n' +
      'Suresh Raina,9876500999,Monthly,2026-12-01,2026-12-30,1000,201\n' +
      'Meena Kumari,9811199888,Quarterly,2026-11-15,2027-02-12,2700,202\n';
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'gladesk-import-sample.csv';
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <main className="px-4 pt-4 flex flex-col gap-4">
      <div className="flex items-center justify-between gap-2">
        <div>
          <h1 className="font-headline text-[24px] font-bold text-on-surface">Bulk Import</h1>
          <p className="text-[13px] text-muted">
            Fast diary entry grid or CSV upload with row-level validation
          </p>
        </div>
        <button
          type="button"
          onClick={() => navigate('/members')}
          className="min-h-[44px] px-3 rounded bg-surface-card border border-border text-[13px] font-label font-semibold text-on-surface"
        >
          Members
        </button>
      </div>

      {/* Mode Switch */}
      <div className="grid grid-cols-2 gap-2 p-1 bg-surface-card border border-border rounded-full max-w-md">
        <button
          type="button"
          onClick={() => {
            setMode('grid');
            setPreview(null);
          }}
          className={`min-h-[44px] rounded-full font-label text-[13px] font-bold ${
            mode === 'grid' ? 'bg-primary text-on-primary' : 'text-muted'
          }`}
        >
          Quick Entry Grid
        </button>
        <button
          type="button"
          onClick={() => {
            setMode('csv');
            setPreview(null);
          }}
          className={`min-h-[44px] rounded-full font-label text-[13px] font-bold ${
            mode === 'csv' ? 'bg-primary text-on-primary' : 'text-muted'
          }`}
        >
          CSV Upload
        </button>
      </div>

      {successMsg && (
        <div className="px-3.5 py-2.5 rounded bg-primary-muted border border-primary/40 text-[13px] text-primary">
          {successMsg}
        </div>
      )}
      {error && (
        <div className="px-3.5 py-2.5 rounded bg-error-surface border border-error text-[13px] text-on-error-surface">
          {error}
        </div>
      )}

      {mode === 'grid' ? (
        <section className="bg-surface-card border border-border rounded-lg p-3 flex flex-col gap-3">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse min-w-[760px]">
              <thead>
                <tr className="border-b border-border text-[11px] font-label text-muted uppercase">
                  <th className="p-2 w-20">#ID</th>
                  <th className="p-2">Name *</th>
                  <th className="p-2">Phone (+91) *</th>
                  <th className="p-2">Plan *</th>
                  <th className="p-2">Start Date *</th>
                  <th className="p-2">End Date *</th>
                  <th className="p-2 w-28">Paid (₹)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {gridRows.map((row, idx) => (
                  <tr key={idx}>
                    <td className="p-1.5">
                      <input
                        type="text"
                        inputMode="numeric"
                        placeholder="186"
                        value={row.user_code}
                        onChange={(e) => updateCell(idx, 'user_code', e.target.value.replace(/[^0-9]/g, ''))}
                        className="w-full min-h-[42px] px-2 rounded bg-surface-input border border-border text-[13px] tabular-nums"
                      />
                    </td>
                    <td className="p-1.5">
                      <input
                        type="text"
                        placeholder="Full name"
                        value={row.name}
                        onChange={(e) => updateCell(idx, 'name', e.target.value)}
                        className="w-full min-h-[42px] px-2.5 rounded bg-surface-input border border-border text-[13px]"
                      />
                    </td>
                    <td className="p-1.5">
                      <input
                        type="tel"
                        placeholder="9876543210"
                        value={row.phone}
                        onChange={(e) => updateCell(idx, 'phone', e.target.value)}
                        className="w-full min-h-[42px] px-2.5 rounded bg-surface-input border border-border text-[13px] tabular-nums"
                      />
                    </td>
                    <td className="p-1.5">
                      <select
                        value={row.plan}
                        onChange={(e) => updateCell(idx, 'plan', e.target.value)}
                        className="w-full min-h-[42px] px-2 rounded bg-surface-input border border-border text-[13px]"
                      >
                        <option value="Monthly">Monthly</option>
                        <option value="Quarterly">Quarterly</option>
                        <option value="Half-Yearly">Half-Yearly</option>
                        <option value="Annual">Annual</option>
                      </select>
                    </td>
                    <td className="p-1.5">
                      <input
                        type="date"
                        value={row.start_date}
                        onChange={(e) => updateCell(idx, 'start_date', e.target.value)}
                        className="w-full min-h-[42px] px-2 rounded bg-surface-input border border-border text-[13px]"
                      />
                    </td>
                    <td className="p-1.5">
                      <input
                        type="date"
                        value={row.end_date}
                        onChange={(e) => updateCell(idx, 'end_date', e.target.value)}
                        className="w-full min-h-[42px] px-2 rounded bg-surface-input border border-border text-[13px]"
                      />
                    </td>
                    <td className="p-1.5">
                      <input
                        type="text"
                        inputMode="numeric"
                        value={row.amount_paid}
                        onChange={(e) => updateCell(idx, 'amount_paid', e.target.value)}
                        className="w-full min-h-[42px] px-2.5 rounded bg-surface-input border border-border text-[13px] tabular-nums"
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setGridRows((r) => [...r, emptyRow()])}
                className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[13px] font-label font-semibold text-on-surface"
              >
                + Add Row
              </button>
              <button
                type="button"
                onClick={() =>
                  setGridRows((r) => [...r, emptyRow(), emptyRow(), emptyRow(), emptyRow(), emptyRow()])
                }
                className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[13px] font-label font-semibold text-on-surface"
              >
                + 5 Rows
              </button>
            </div>
            <button
              type="button"
              disabled={loading}
              onClick={handleValidateGrid}
              className="min-h-[44px] px-5 rounded bg-primary text-on-primary font-label text-[13px] font-bold"
            >
              {loading ? 'Validating...' : 'Validate Rows'}
            </button>
          </div>
        </section>
      ) : (
        <section className="bg-surface-card border border-border rounded-lg p-4 flex flex-col gap-3">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <p className="text-[13px] text-muted">
              Required CSV columns: <code className="text-on-surface">name, phone, plan, start_date, end_date, amount_paid</code>
            </p>
            <button
              type="button"
              onClick={downloadSampleCsv}
              className="min-h-[44px] px-3 rounded bg-surface-input border border-border text-[12px] font-label font-bold text-primary"
            >
              Download Sample CSV
            </button>
          </div>
          <input
            type="file"
            accept=".csv,text/csv"
            onChange={handleCsvUpload}
            className="text-[13px] text-muted file:mr-3 file:min-h-[44px] file:px-4 file:rounded file:border-0 file:bg-primary file:text-on-primary file:font-label file:text-[13px] file:font-bold"
          />
        </section>
      )}

      {/* Validation Preview */}
      {preview && (
        <section className="bg-surface-card border border-border rounded-lg p-4 flex flex-col gap-3">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <p className="text-[14px] font-semibold">
              Preview: <span className="text-primary">{preview.valid_count} valid</span> ·{' '}
              <span className="text-error">{preview.invalid_count} errors</span>
            </p>
            {preview.valid_count > 0 && (
              <button
                type="button"
                disabled={loading}
                onClick={handleCommitValid}
                className="min-h-[44px] px-5 rounded bg-primary text-on-primary font-label text-[13px] font-bold"
              >
                Import {preview.valid_count} Valid Member{preview.valid_count > 1 ? 's' : ''}
              </button>
            )}
          </div>

          <div className="divide-y divide-border">
            {preview.rows.map((r) => (
              <div key={r.row_number} className="py-2.5 flex items-start justify-between gap-3">
                <div>
                  <p className="text-[14px] font-semibold text-on-surface">
                    Row {r.row_number}: {r.name || '—'}{' '}
                    <span className="text-muted text-[12px]">({r.normalized_phone || r.phone})</span>
                  </p>
                  <p className="text-[12px] text-muted tabular-nums">
                    {r.plan} · {formatDateIST(r.start_date)} → {formatDateIST(r.end_date)} ·{' '}
                    {r.amount_paid !== null ? formatINR(r.amount_paid) : '—'}
                  </p>
                  {!r.valid && (
                    <p className="text-[12px] text-on-error-surface mt-0.5">{r.errors.join(' ')}</p>
                  )}
                </div>
                <span
                  className={`px-2 py-0.5 rounded-full font-label text-[11px] font-bold ${
                    r.valid
                      ? 'bg-primary-muted text-primary'
                      : 'bg-error-surface text-on-error-surface'
                  }`}
                >
                  {r.valid ? 'READY' : 'ERROR'}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}
    </main>
  );
}
