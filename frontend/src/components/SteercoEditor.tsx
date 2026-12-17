// Steerco backfill grid (the report year, January to December). The monthly input
// itself lives in SteercoWizard (guided popup); this grid is the "first report"
// companion that seeds the year's months in one shot so the charts have data right away.
// Only raw values are entered here: the KPI variation vs M-1 and the SLA colours are
// computed from the numbers themselves when the one-pager is rendered.
//
// Columns come from the platform's template. A validated month is shown but cannot
// be changed here (reopen it first): the server skips it on save too.
import { useEffect, useState } from "react";
import { api, errorText } from "../api";
import { useI18n } from "../i18n";
import { clampPct, yearMonths, monthShort, PlatformTemplate } from "../steerco";

/** Year history grid: one row per month (January to December), columns = KPI counts +
 *  SLA values + incidents. Loads existing snapshots, supports paste-from-Excel (TSV),
 *  and saves all months in one shot so the charts have the year's data. */
export function BackfillGrid({ platformId, period, template, onSaved }:
  { platformId: number; period: string; template: PlatformTemplate; onSaved?: () => void }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const months = yearMonths(period);
  // grid[monthKey][colKey] = string value
  const cols = [
    ...(template.kpis ?? []).map((k) => ({ key: `kpi:${k.label}`, label: k.label })),
    ...(template.sla ?? []).map((x) => ({ key: `sla:${x.label}`, label: `SLA ${x.label}` })),
    { key: "incidents", label: t("steerco.f.incidents_count") },
  ];
  // The months already validated: read-only in the grid.
  const [locked, setLocked] = useState<Set<string>>(new Set());
  const [grid, setGrid] = useState<Record<string, Record<string, string>>>({});
  // Each month's snapshot as loaded: saving rewrites the whole month, so the grid's
  // values go on top of it and the rest (events, sub-metrics) is sent back as is.
  const [base, setBase] = useState<Record<string, any>>({});
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [msgBad, setMsgBad] = useState(false);
  // The history did not load: the grid would look empty and saving it would
  // blank the months already entered, so saving waits for a successful load.
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [loadTick, setLoadTick] = useState(0);

  useEffect(() => {
    if (!open) return;
    setLoadErr(null);
    api.get<{ months: { period: string; data: any; status?: string }[] }>(`/api/steerco/platform/${platformId}/history?period=${encodeURIComponent(period)}`)
      .then((r) => {
        const g: Record<string, Record<string, string>> = {};
        for (const m of r.months) {
          const row: Record<string, string> = {};
          for (const k of (m.data?.kpis ?? [])) row[`kpi:${k.label}`] = String(k.value ?? "");
          const svc = m.data?.sla?.services ?? [];
          (m.data?.sla?.cells ?? []).forEach((c: any, i: number) => { if (svc[i]) row[`sla:${svc[i]}`] = String(c.v ?? ""); });
          if (m.data?.incidents != null) row["incidents"] = String(m.data.incidents);
          g[m.period] = row;
        }
        setGrid(g);
        setBase(Object.fromEntries(r.months.map((m) => [m.period, m.data ?? {}])));
        setLocked(new Set(r.months.filter((m) => m.status === "validated").map((m) => m.period)));
      })
      .catch((e) => setLoadErr(errorText(e)));
  }, [open, platformId, period, loadTick]);

  // SLA columns hold percentages, so they are capped at 100.
  const clean = (ck: string, v: string) => (ck.startsWith("sla:") ? clampPct(v) : v);
  const set = (mk: string, ck: string, v: string) =>
    setGrid((g) => ({ ...g, [mk]: { ...(g[mk] ?? {}), [ck]: clean(ck, v) } }));

  // Paste TSV: rows map to months (top -> oldest), columns to `cols` in order; a
  // validated month is skipped rather than filled and refused on save.
  function onPaste(e: React.ClipboardEvent) {
    const text = e.clipboardData.getData("text");
    if (!text.includes("\t") && !text.includes("\n")) return;
    e.preventDefault();
    const rows = text.replace(/\r/g, "").split("\n").filter((r) => r.length);
    setGrid((g) => {
      const ng = { ...g };
      rows.forEach((r, ri) => {
        const mk = months[ri];
        if (!mk || locked.has(mk)) return;
        const vals = r.split("\t");
        ng[mk] = { ...(ng[mk] ?? {}) };
        cols.forEach((c, ci) => { if (vals[ci] != null && vals[ci] !== "") ng[mk][c.key] = clean(c.key, vals[ci].trim()); });
      });
      return ng;
    });
    setMsg(t("steerco.f.pasted"));
  }

  async function save() {
    if (loadErr) return;
    setBusy(true); setMsg(null); setMsgBad(false);
    try {
      const services = (template.sla ?? []).map((x) => x.label);
      const payload: Record<string, any> = {};
      for (const mk of months) {
        const row = grid[mk];
        if (locked.has(mk)) continue;
        if (!row || Object.values(row).every((v) => !v)) continue;
        const old = base[mk] ?? {};
        const oldKpis: any[] = old.kpis ?? [];
        const oldSvc: string[] = old.sla?.services ?? [];
        // The month's other content (events, sub-metric values) is kept as loaded.
        const snap: any = { ...old };
        snap.kpis = (template.kpis ?? []).map((k) => ({
          ...(oldKpis.find((o) => o?.label === k.label) ?? {}),
          label: k.label, value: row[`kpi:${k.label}`] ?? "",
        }));
        // Only the value is stored: the SLA colour is computed from it at render time.
        const cells = services.map((s) => {
          const i = oldSvc.indexOf(s);
          return { ...((i >= 0 ? old.sla?.cells?.[i] : null) ?? {}), v: row[`sla:${s}`] ?? "" };
        });
        snap.sla = { services, cells };
        snap.incidents = row["incidents"] ?? "";
        payload[mk] = snap;
      }
      await api.put(`/api/steerco/platform/${platformId}/history`, { months: payload });
      setMsg(t("steerco.f.backfill_saved", { n: Object.keys(payload).length }));
      onSaved?.();
    } catch (e: any) {
      setMsg(errorText(e)); setMsgBad(true);
    } finally { setBusy(false); }
  }

  return (
    <div className="card stack" style={{ gap: 10, padding: 14 }}>
      <div className="between" style={{ alignItems: "center" }}>
        <span className="strong" style={{ color: "var(--title)" }}>{t("steerco.f.backfill")}</span>
        <button type="button" className="btn-secondary btn-sm" onClick={() => setOpen((o) => !o)}>{open ? "▾" : "▸"} {open ? t("action.close") : t("steerco.f.backfill_open")}</button>
      </div>
      <div className="small muted">{t("steerco.f.backfill_hint")}</div>
      {open && (
        <>
          <div style={{ overflowX: "auto" }} onPaste={onPaste}>
            <table className="table" style={{ fontSize: 12 }}>
              <thead>
                <tr>
                  <th>{t("steerco.f.month")}</th>
                  {cols.map((c) => <th key={c.key} style={{ whiteSpace: "nowrap" }}>{c.label}</th>)}
                </tr>
              </thead>
              <tbody>
                {months.map((mk) => (
                  <tr key={mk}>
                    <td className="strong small" style={{ whiteSpace: "nowrap" }}
                        title={locked.has(mk) ? t("steerco.state.validated") : ""}>
                      {monthShort(mk)}{locked.has(mk) ? " 🔒" : ""}
                    </td>
                    {cols.map((c) => (
                      <td key={c.key} style={{ padding: 2 }}>
                        <input style={{ width: 64, padding: "2px 4px" }} value={grid[mk]?.[c.key] ?? ""} disabled={locked.has(mk)}
                               onChange={(e) => set(mk, c.key, e.target.value)} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="small muted">{t("steerco.f.paste_hint")}</div>
          <div className="inline" style={{ justifyContent: "flex-end", gap: 10 }}>
            {loadErr && (
              <span className="small" role="alert" style={{ color: "var(--red)" }}>
                {loadErr} <button type="button" className="btn-ghost btn-sm" onClick={() => setLoadTick((n) => n + 1)}>{t("common.retry")}</button>
              </span>
            )}
            {msg && <span className="small" role="status" style={{ color: msgBad ? "var(--red)" : "var(--green)" }}>{msg}</span>}
            <button type="button" className="btn-sm" disabled={busy || !!loadErr} onClick={save}>{t("steerco.f.backfill_save")}</button>
          </div>
        </>
      )}
    </div>
  );
}
