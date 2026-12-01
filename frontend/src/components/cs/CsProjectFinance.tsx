// A project's finances, in its Billing step (docs/37 section 6): the CS leaders only.
//
// A line of figures (sold, invoiced, paid, cost, margin), then the schedule (each
// instalment to invoice, invoiced or paid, changed in place), the monthly run, and
// the cost: days at the tribe's day rate plus the external expenses. Every line
// is saved at once, like the project's follow-up tables.
import { useCallback, useEffect, useState } from "react";
import { api, errorText } from "../../api";
import { useI18n } from "../../i18n";
import { BILLINGS, Billing, BillingLine, Expense, LineKind, ProjectFinance, fmtAmount, fmtDate, fmtPct, todayIso } from "../../cs";
import { ErrorBanner, Spinner } from "../ui";

const red = { color: "var(--red)" };
const orange = { color: "var(--orange)" };

export default function CsProjectFinance({ projectId, onChanged }: { projectId: number; onChanged: () => void }) {
  const { t, lang } = useI18n();
  const [f, setF] = useState<ProjectFinance | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.get<ProjectFinance>(`/api/cs/projects/${projectId}/finance`).then(setF).catch((e) => setErr(errorText(e)));
  }, [projectId]);
  useEffect(() => { load(); }, [load]);

  /** Calls the API (which answers the whole finances), shows a failure, tells the list. */
  async function run(fn: () => Promise<ProjectFinance | unknown>): Promise<boolean> {
    setBusy(true); setErr(null);
    try {
      const out = await fn();
      if (out && typeof out === "object" && "lines" in (out as object)) setF(out as ProjectFinance); else load();
      onChanged();
      return true;
    } catch (e) { setErr(errorText(e)); return false; }
    finally { setBusy(false); }
  }

  if (!f) return err ? <ErrorBanner message={err} /> : <Spinner />;
  const money = (v: number | null | undefined) => fmtAmount(v ?? 0, lang);
  const marginStyle = f.margin_pct === null ? undefined : f.margin_pct < 0 ? red : f.margin_pct < f.margin_target ? orange : undefined;

  return (
    <div className="stack" style={{ gap: 24 }}>
      {err && <ErrorBanner message={err} />}
      <div className="cs-fin-sum">
        <span><span className="small muted">{t("csf.h.sold")}</span><b>{money(f.sold)}</b></span>
        <span><span className="small muted">{t("csf.h.invoiced")}</span><b>{money(f.invoiced)}</b></span>
        <span><span className="small muted">{t("csf.h.paid")}</span><b>{money(f.paid)}</b></span>
        <span><span className="small muted">{t("csf.h.cost")}</span><b>{money(f.cost)}</b></span>
        <span><span className="small muted">{t("csf.h.margin")}</span>
          <b style={marginStyle}>{f.margin === null ? "-" : `${money(f.margin)} (${fmtPct(f.margin_pct, lang)})`}</b></span>
      </div>

      <section className="stack" style={{ gap: 8 }}>
        <div className="cs-sec-head">
          <span className="strong">{t("csf.schedule")}</span>
          <span className="small muted">{t("csf.schedule_hint")}</span>
        </div>
        {f.unscheduled !== null && Math.abs(f.unscheduled) >= 0.01 && (
          <div className="small" style={orange}>
            {f.unscheduled > 0 ? t("csf.unscheduled", { v: money(f.unscheduled) }) : t("csf.overscheduled", { v: money(-f.unscheduled) })}
          </div>
        )}
        <Schedule f={f} busy={busy} run={run} />
        <RunForm projectId={projectId} busy={busy} run={run} />
      </section>

      <section className="stack" style={{ gap: 8 }}>
        <div className="cs-sec-head">
          <span className="strong">{t("csf.cost")}</span>
          <span className="small muted">
            {f.day_rate !== null ? t("csf.cost_hint", { rate: money(f.day_rate) }) : t("csf.rate_missing_short")}
          </span>
        </div>
        <Days f={f} busy={busy} run={run} />
        <Expenses f={f} busy={busy} run={run} />
      </section>
    </div>
  );
}

type Run = (fn: () => Promise<ProjectFinance | unknown>) => Promise<boolean>;
const enter = (fn: () => void, ok: boolean) => (e: React.KeyboardEvent) => { if (e.key === "Enter" && ok) fn(); };

// ----- The schedule ---------------------------------------------------------

type LineDraft = { kind: LineKind; label: string; amount: string; planned_on: string; status: Billing; invoice_ref: string };
const blankLine = (): LineDraft => ({ kind: "build", label: "", amount: "", planned_on: "", status: "todo", invoice_ref: "" });

function Schedule({ f, busy, run }: { f: ProjectFinance; busy: boolean; run: Run }) {
  const { t, lang } = useI18n();
  const [draft, setDraft] = useState<LineDraft>(blankLine());
  const [editing, setEditing] = useState<{ id: number; d: LineDraft } | null>(null);
  const body = (d: LineDraft) => ({
    kind: d.kind, label: d.label, amount: d.amount === "" ? null : Number(d.amount),
    planned_on: d.planned_on || null, status: d.status, invoice_ref: d.invoice_ref || null,
  });
  const ok = (d: LineDraft) => d.amount !== "" && Number(d.amount) >= 0;
  const add = () => run(() => api.post(`/api/cs/projects/${f.project_id}/lines`, body(draft))).then((x) => x && setDraft(blankLine()));
  const save = () => editing && run(() => api.put(`/api/cs/lines/${editing.id}`, body(editing.d))).then((x) => x && setEditing(null));
  const remove = (l: BillingLine) => window.confirm(t("csf.line_delete_confirm")) && run(() => api.del(`/api/cs/lines/${l.id}`));
  const today = todayIso();

  const inputs = (d: LineDraft, set: (d: LineDraft) => void, onEnter: (e: React.KeyboardEvent) => void, focus = false) => (
    <>
      <td><select aria-label={t("csf.h.kind")} value={d.kind} onChange={(e) => set({ ...d, kind: e.target.value as LineKind })}>
        <option value="build">{t("csf.kind.build")}</option><option value="run">{t("csf.kind.run")}</option>
      </select></td>
      <td><input aria-label={t("csf.h.label")} placeholder={t("csf.h.label")} maxLength={255} value={d.label} autoFocus={focus}
                 onChange={(e) => set({ ...d, label: e.target.value })} onKeyDown={onEnter} /></td>
      <td><input type="number" min={0} step="0.01" aria-label={t("csf.h.amount")} placeholder={t("csf.h.amount")} value={d.amount}
                 onChange={(e) => set({ ...d, amount: e.target.value })} onKeyDown={onEnter} /></td>
      <td><input type="date" aria-label={t("csf.h.planned_on")} value={d.planned_on} onChange={(e) => set({ ...d, planned_on: e.target.value })} /></td>
      <td><select aria-label={t("csf.h.status")} value={d.status} onChange={(e) => set({ ...d, status: e.target.value as Billing })}>
        {BILLINGS.map((b) => <option key={b} value={b}>{t(`cs.bill.${b}`)}</option>)}
      </select></td>
      <td><input aria-label={t("csf.h.ref")} placeholder={t("csf.h.ref")} maxLength={100} value={d.invoice_ref}
                 onChange={(e) => set({ ...d, invoice_ref: e.target.value })} onKeyDown={onEnter} /></td>
    </>
  );
  const when = (l: BillingLine) => l.status === "paid" ? t("csf.paid_on", { d: fmtDate(l.paid_on, lang) })
    : l.status === "invoiced" ? t("csf.invoiced_on", { d: fmtDate(l.invoiced_on, lang) }) : "";

  return (
    <table className="table cs-ttable">
      <colgroup><col style={{ width: 92 }} /><col /><col style={{ width: 120 }} /><col style={{ width: 150 }} />
        <col style={{ width: 130 }} /><col style={{ width: 130 }} /><col style={{ width: 128 }} /></colgroup>
      <thead><tr>
        <th>{t("csf.h.kind")}</th><th>{t("csf.h.label")}</th><th className="cs-num">{t("csf.h.amount")}</th>
        <th>{t("csf.h.planned_on")}</th><th>{t("csf.h.status")}</th><th>{t("csf.h.ref")}</th><th />
      </tr></thead>
      <tbody>
        {!editing && (
          <tr className="cs-newrow">
            {inputs(draft, setDraft, enter(add, ok(draft)))}
            <td className="cs-tact"><button className="btn-sm" disabled={busy || !ok(draft)} onClick={add}>{t("action.add")}</button></td>
          </tr>
        )}
        {f.lines.length === 0 && <tr><td colSpan={7} className="small muted">{t("csf.no_line")}</td></tr>}
        {f.lines.map((l) => editing?.id === l.id ? (
          <tr key={l.id} className="cs-newrow">
            {inputs(editing.d, (d) => setEditing({ id: l.id, d }), enter(save, ok(editing.d)), true)}
            <td className="cs-tact">
              <button className="btn-ghost btn-sm" onClick={() => setEditing(null)}>{t("action.cancel")}</button>
              <button className="btn-sm" disabled={busy || !ok(editing.d)} onClick={save}>{t("action.save")}</button>
            </td>
          </tr>
        ) : (
          <tr key={l.id}>
            <td>{t(`csf.kind.${l.kind}`)}</td>
            <td className="cs-cut" title={l.label}>{l.label}</td>
            <td className="cs-num">{fmtAmount(l.amount, lang)}</td>
            <td style={l.status === "todo" && l.planned_on && l.planned_on < today ? red : undefined}>
              {l.planned_on ? fmtDate(l.planned_on, lang) : <span className="muted">-</span>}
            </td>
            <td>
              <select aria-label={t("csf.h.status")} value={l.status} disabled={busy}
                      onChange={(e) => run(() => api.put(`/api/cs/lines/${l.id}`, { status: e.target.value }))}>
                {BILLINGS.map((b) => <option key={b} value={b}>{t(`cs.bill.${b}`)}</option>)}
              </select>
              {when(l) && <div className="small muted">{when(l)}</div>}
            </td>
            <td className="cs-cut" title={l.invoice_ref ?? undefined}>{l.invoice_ref || <span className="muted">-</span>}</td>
            <td className="cs-tact">{!editing && (
              <>
                <button className="btn-ghost btn-sm" onClick={() => setEditing({ id: l.id, d: {
                  kind: l.kind, label: l.label, amount: String(l.amount), planned_on: l.planned_on ?? "", status: l.status,
                  invoice_ref: l.invoice_ref ?? "" } })}>{t("action.edit")}</button>
                <button className="btn-ghost btn-sm" onClick={() => remove(l)}>{t("action.delete")}</button>
              </>
            )}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** A monthly run: one instalment a month, from a month, for a number of months. */
function RunForm({ projectId, busy, run }: { projectId: number; busy: boolean; run: Run }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [d, setD] = useState({ amount: "", start: todayIso().slice(0, 7), months: "12", label: "Run" });
  const ok = d.amount !== "" && Number(d.amount) > 0 && /^\d{4}-\d{2}$/.test(d.start) && Number(d.months) >= 1 && Number(d.months) <= 60;
  const go = () => run(() => api.post(`/api/cs/projects/${projectId}/lines/run`, {
    amount: Number(d.amount), start: d.start, months: Number(d.months), label: d.label,
  })).then((x) => x && setOpen(false));
  if (!open) return <div><button className="btn-ghost btn-sm" onClick={() => setOpen(true)}>+ {t("csf.run_add")}</button></div>;
  return (
    <div className="cs-optional on">
      <div className="small muted" style={{ marginBottom: 12 }}>{t("csf.run_hint")}</div>
      <div className="cs-form" style={{ gridTemplateColumns: "repeat(4, minmax(0, 1fr))" }}>
        <label className="cs-field"><span className="cs-label">{t("csf.run_amount")}</span>
          <input type="number" min={0} step="0.01" value={d.amount} autoFocus onChange={(e) => setD({ ...d, amount: e.target.value })} /></label>
        <label className="cs-field"><span className="cs-label">{t("csf.run_start")}</span>
          <input type="month" value={d.start} onChange={(e) => setD({ ...d, start: e.target.value })} /></label>
        <label className="cs-field"><span className="cs-label">{t("csf.run_months")}</span>
          <input type="number" min={1} max={60} value={d.months} onChange={(e) => setD({ ...d, months: e.target.value })} /></label>
        <label className="cs-field"><span className="cs-label">{t("csf.h.label")}</span>
          <input maxLength={200} value={d.label} onChange={(e) => setD({ ...d, label: e.target.value })} /></label>
      </div>
      <div className="inline" style={{ gap: 8, marginTop: 12 }}>
        <button className="btn-sm" disabled={busy || !ok} onClick={go}>{t("csf.run_create", { n: Number(d.months) || 0 })}</button>
        <button className="btn-ghost btn-sm" onClick={() => setOpen(false)}>{t("action.cancel")}</button>
      </div>
    </div>
  );
}

// ----- The cost ---------------------------------------------------------------

function Days({ f, busy, run }: { f: ProjectFinance; busy: boolean; run: Run }) {
  const { t, lang } = useI18n();
  const str = (v: number | null) => (v === null ? "" : String(v));
  const [d, setD] = useState({ est: str(f.days_estimated), spent: str(f.days_spent) });
  useEffect(() => { setD({ est: str(f.days_estimated), spent: str(f.days_spent) }); }, [f.days_estimated, f.days_spent]);
  const save = (k: "days_estimated" | "days_spent", v: string) => {
    const cur = k === "days_estimated" ? f.days_estimated : f.days_spent;
    const next = v.trim() === "" ? null : Number(v);
    if (next === cur) return;
    run(() => api.put(`/api/cs/projects/${f.project_id}/finance`, { [k]: next }));
  };
  return (
    <div className="cs-form" style={{ gridTemplateColumns: "repeat(3, minmax(0, 1fr))" }}>
      <label className="cs-field"><span className="cs-label">{t("csf.days_estimated")}</span>
        <input type="number" min={0} step="0.5" value={d.est} disabled={busy} onChange={(e) => setD({ ...d, est: e.target.value })}
               onBlur={(e) => save("days_estimated", e.target.value)} /></label>
      <label className="cs-field"><span className="cs-label">{t("csf.days_spent")}</span>
        <input type="number" min={0} step="0.5" value={d.spent} disabled={busy} onChange={(e) => setD({ ...d, spent: e.target.value })}
               onBlur={(e) => save("days_spent", e.target.value)} /></label>
      <div className="cs-field"><span className="cs-label">{t("csf.labour")}</span>
        <span style={{ padding: "6px 0" }}>{f.labour === null ? <span className="muted">-</span>
          : t("csf.labour_v", { v: fmtAmount(f.labour, lang), n: f.days })}</span></div>
    </div>
  );
}

type ExpDraft = { label: string; amount: string; spent_on: string };
const blankExp = (): ExpDraft => ({ label: "", amount: "", spent_on: todayIso() });

function Expenses({ f, busy, run }: { f: ProjectFinance; busy: boolean; run: Run }) {
  const { t, lang } = useI18n();
  const [draft, setDraft] = useState<ExpDraft>(blankExp());
  const [editing, setEditing] = useState<{ id: number; d: ExpDraft } | null>(null);
  const body = (d: ExpDraft) => ({ label: d.label, amount: d.amount === "" ? null : Number(d.amount), spent_on: d.spent_on || null });
  const ok = (d: ExpDraft) => !!d.label.trim() && d.amount !== "";
  const add = () => run(() => api.post(`/api/cs/projects/${f.project_id}/expenses`, body(draft))).then((x) => x && setDraft(blankExp()));
  const save = () => editing && run(() => api.put(`/api/cs/expenses/${editing.id}`, body(editing.d))).then((x) => x && setEditing(null));
  const remove = (e: Expense) => window.confirm(t("csf.expense_delete_confirm")) && run(() => api.del(`/api/cs/expenses/${e.id}`));
  const inputs = (d: ExpDraft, set: (d: ExpDraft) => void, onEnter: (e: React.KeyboardEvent) => void, focus = false) => (
    <>
      <td><input type="date" aria-label={t("csf.h.date")} value={d.spent_on} onChange={(e) => set({ ...d, spent_on: e.target.value })} /></td>
      <td><input aria-label={t("csf.expense")} placeholder={t("csf.expense_ph")} maxLength={255} value={d.label} autoFocus={focus}
                 onChange={(e) => set({ ...d, label: e.target.value })} onKeyDown={onEnter} /></td>
      <td><input type="number" min={0} step="0.01" aria-label={t("csf.h.amount")} placeholder={t("csf.h.amount")} value={d.amount}
                 onChange={(e) => set({ ...d, amount: e.target.value })} onKeyDown={onEnter} /></td>
    </>
  );
  return (
    <table className="table cs-ttable">
      <colgroup><col style={{ width: 150 }} /><col /><col style={{ width: 130 }} /><col style={{ width: 128 }} /></colgroup>
      <thead><tr><th>{t("csf.h.date")}</th><th>{t("csf.expense")}</th><th className="cs-num">{t("csf.h.amount")}</th><th /></tr></thead>
      <tbody>
        {!editing && (
          <tr className="cs-newrow">
            {inputs(draft, setDraft, enter(add, ok(draft)))}
            <td className="cs-tact"><button className="btn-sm" disabled={busy || !ok(draft)} onClick={add}>{t("action.add")}</button></td>
          </tr>
        )}
        {f.expenses.length === 0 && <tr><td colSpan={4} className="small muted">{t("csf.no_expense")}</td></tr>}
        {f.expenses.map((e) => editing?.id === e.id ? (
          <tr key={e.id} className="cs-newrow">
            {inputs(editing.d, (d) => setEditing({ id: e.id, d }), enter(save, ok(editing.d)), true)}
            <td className="cs-tact">
              <button className="btn-ghost btn-sm" onClick={() => setEditing(null)}>{t("action.cancel")}</button>
              <button className="btn-sm" disabled={busy || !ok(editing.d)} onClick={save}>{t("action.save")}</button>
            </td>
          </tr>
        ) : (
          <tr key={e.id}>
            <td>{e.spent_on ? fmtDate(e.spent_on, lang) : <span className="muted">-</span>}</td>
            <td className="cs-cut" title={e.label}>{e.label}</td>
            <td className="cs-num">{fmtAmount(e.amount, lang)}</td>
            <td className="cs-tact">{!editing && (
              <>
                <button className="btn-ghost btn-sm" onClick={() => setEditing({ id: e.id, d: { label: e.label, amount: String(e.amount), spent_on: e.spent_on ?? "" } })}>{t("action.edit")}</button>
                <button className="btn-ghost btn-sm" onClick={() => remove(e)}>{t("action.delete")}</button>
              </>
            )}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
