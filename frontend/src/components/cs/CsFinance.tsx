// Customer Success > Finances (docs/37 section 6, backend app/csfinance.py): the year
// at a glance, for the CS leaders only.
//
// Four figures (landing against the target, invoiced, paid, margin), then the two
// lists to act on (what to invoice by the end of the month, what waits for its
// payment), the twelve months, and the projects. A line of a list is marked
// invoiced or paid in one click; a project opens on its Billing step. The targets
// and the day rate are set in "Objectifs et taux". Internal clients: amounts
// excl. VAT, no tax. The Excel file is for the accounting.
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, errorText } from "../../api";
import { useI18n } from "../../i18n";
import { CsSettings, FinanceOverview, fmtAmount, fmtDate, fmtPct, shownSettings } from "../../cs";
import { EmptyState, ErrorBanner, Modal, Spinner, Toggle } from "../ui";
import CsProjectModal from "./CsProjectModal";

const red = { color: "var(--red)" };
const orange = { color: "var(--orange)" };
const green = { color: "var(--green)" };

export default function CsFinance({ tribeId }: { tribeId: number }) {
  const { t, lang } = useI18n();
  const thisYear = new Date().getFullYear();
  const [year, setYear] = useState(thisYear);
  const [ov, setOv] = useState<FinanceOverview | null>(null);
  const [cfg, setCfg] = useState<CsSettings | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [openId, setOpenId] = useState<number | null>(null);
  const [allProjects, setAllProjects] = useState(false);

  const load = useCallback(() => {
    setErr(null);
    Promise.all([
      api.get<FinanceOverview>(`/api/cs/finance?tribe_id=${tribeId}&year=${year}`),
      api.get<CsSettings>(`/api/cs/settings?tribe_id=${tribeId}`),
    ]).then(([o, c]) => { setOv(o); setCfg(c); }).catch((e) => setErr(errorText(e)));
  }, [tribeId, year]);
  useEffect(() => { load(); }, [load]);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const ui = useMemo(() => (cfg ? shownSettings(cfg, t) : null), [cfg, lang]);

  async function mark(id: number, status: "invoiced" | "paid") {
    setBusy(true); setErr(null);
    try { await api.put(`/api/cs/lines/${id}`, { status }); load(); }
    catch (e) { setErr(errorText(e)); }
    finally { setBusy(false); }
  }

  if (!ov || !ui) return err ? <ErrorBanner message={err} /> : <Spinner />;
  const tl = ov.tiles;
  const money = (v: number | null | undefined) => fmtAmount(v ?? 0, lang);
  const stageLabel = (k: string) => ui.stages.find((s) => s.key === k)?.label ?? k;
  const reach = tl.revenue_target ? (100 * tl.landing) / tl.revenue_target : null;
  const marginTone = tl.margin_pct === null ? undefined : tl.margin_pct < 0 ? red : tl.margin_pct < tl.margin_target ? orange : green;
  const projects = ov.projects.filter((p) => allProjects || p.in_year);
  const totals = ov.months.reduce((a, m) => ({
    invoiced: a.invoiced + m.invoiced, paid: a.paid + m.paid, planned: a.planned + m.planned, expenses: a.expenses + m.expenses,
  }), { invoiced: 0, paid: 0, planned: 0, expenses: 0 });
  const monthName = (m: number) => new Date(ov.year, m - 1, 1).toLocaleDateString(lang === "en" ? "en-GB" : "fr-FR", { month: "long" });
  const nowMonth = ov.year === thisYear ? new Date().getMonth() + 1 : 0;
  const overBudget = tl.expense_budget !== null && tl.expenses > tl.expense_budget;

  return (
    <div className="stack" style={{ gap: 16 }}>
      <div className="between" style={{ gap: 12, flexWrap: "wrap", alignItems: "center" }}>
        <div className="inline" style={{ gap: 8, alignItems: "center" }}>
          <select className="w-auto" aria-label={t("csf.year")} value={year} onChange={(e) => setYear(Number(e.target.value))}>
            {[thisYear - 2, thisYear - 1, thisYear, thisYear + 1].map((y) => <option key={y} value={y}>{y}</option>)}
          </select>
          <span className="small muted">{t("csf.ht_hint")}</span>
        </div>
        <div className="inline" style={{ gap: 8 }}>
          <button className="btn-ghost btn-sm" onClick={() => setEditing(true)}>{t("csf.settings")}</button>
          <a className="btn-secondary btn-sm" href={`/api/cs/finance.xlsx?tribe_id=${tribeId}&year=${year}&lang=${lang}`}>{t("csf.export")}</a>
        </div>
      </div>
      {err && <ErrorBanner message={err} />}
      {tl.rate_missing && (
        <div className="banner between" role="status" style={{ gap: 12, alignItems: "center" }}>
          <span>{t("csf.rate_missing")}</span>
          <button className="btn-sm" onClick={() => setEditing(true)}>{t("csf.set_rate")}</button>
        </div>
      )}

      <div className="cs-band">
        <div className="cs-band-item">
          <span className="cs-band-n">{money(tl.landing)}</span>
          <span className="cs-band-l">{t("csf.t.landing", { year: ov.year })}</span>
          <span className="cs-fin-sub" style={reach !== null && reach < 100 ? orange : undefined}>
            {tl.revenue_target ? t("csf.t.of_target", { v: money(tl.revenue_target), pct: fmtPct(reach, lang) }) : t("csf.t.no_target")}
          </span>
        </div>
        <div className="cs-band-item">
          <span className="cs-band-n">{money(tl.invoiced)}</span>
          <span className="cs-band-l">{t("csf.t.invoiced")}</span>
          <span className="cs-fin-sub">{t("csf.t.left", { v: money(tl.planned + tl.undated) })}</span>
        </div>
        <div className="cs-band-item">
          <span className="cs-band-n">{money(tl.paid)}</span>
          <span className="cs-band-l">{t("csf.t.paid")}</span>
          <span className="cs-fin-sub" style={tl.pending ? orange : undefined}>{t("csf.t.pending", { v: money(tl.pending) })}</span>
        </div>
        <div className="cs-band-item">
          <span className="cs-band-n" style={marginTone}>{tl.margin_pct === null ? "-" : fmtPct(tl.margin_pct, lang)}</span>
          <span className="cs-band-l">{t("csf.t.margin")}</span>
          <span className="cs-fin-sub">
            {tl.margin === null ? t("csf.t.no_margin") : t("csf.t.margin_sub", { v: money(tl.margin), target: fmtPct(tl.margin_target, lang) })}
          </span>
        </div>
      </div>

      <div className="cs-fin-grid">
        <section className="card stack" style={{ gap: 8 }}>
          <div className="cs-sec-head">
            <span className="strong">{t("csf.to_invoice")}</span>
            <span className="small muted">{t("csf.to_invoice_hint")}</span>
          </div>
          {ov.to_invoice.length === 0 ? <div className="small muted">{t("csf.nothing")}</div> : (
            <table className="table cs-ttable">
              <colgroup><col /><col style={{ width: 110 }} /><col style={{ width: 110 }} /><col style={{ width: 104 }} /></colgroup>
              <tbody>
                {ov.to_invoice.map((l) => (
                  <tr key={l.id}>
                    <td className="cs-cut" title={[l.project, l.label, l.cost_code].filter(Boolean).join(", ")}>
                      <button type="button" className="btn-link" onClick={() => setOpenId(l.project_id)}>{l.project}</button>
                      <span className="small muted">{`, ${l.label}`}</span>
                    </td>
                    <td className="cs-num">{money(l.amount)}</td>
                    <td style={l.late ? red : undefined}>{l.planned_on ? fmtDate(l.planned_on, lang) : <span className="muted">{t("csf.undated")}</span>}</td>
                    <td className="cs-tact"><button className="btn-secondary btn-sm" disabled={busy} onClick={() => mark(l.id, "invoiced")}>{t("csf.mark_invoiced")}</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
        <section className="card stack" style={{ gap: 8 }}>
          <div className="cs-sec-head">
            <span className="strong">{t("csf.unpaid", { n: ov.late_days })}</span>
            <span className="small muted">{t("csf.unpaid_hint")}</span>
          </div>
          {ov.unpaid.length === 0 ? <div className="small muted">{t("csf.nothing")}</div> : (
            <table className="table cs-ttable">
              <colgroup><col /><col style={{ width: 110 }} /><col style={{ width: 110 }} /><col style={{ width: 104 }} /></colgroup>
              <tbody>
                {ov.unpaid.map((l) => (
                  <tr key={l.id}>
                    <td className="cs-cut" title={[l.project, l.label, l.invoice_ref, l.cost_code].filter(Boolean).join(", ")}>
                      <button type="button" className="btn-link" onClick={() => setOpenId(l.project_id)}>{l.project}</button>
                      <span className="small muted">{`, ${l.label}`}</span>
                    </td>
                    <td className="cs-num">{money(l.amount)}</td>
                    <td style={red}>{l.days === null ? t("csf.date_unknown") : t("csf.days_ago", { n: l.days })}</td>
                    <td className="cs-tact"><button className="btn-secondary btn-sm" disabled={busy} onClick={() => mark(l.id, "paid")}>{t("csf.mark_paid")}</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>

      <section className="card stack" style={{ gap: 8 }}>
        <div className="cs-sec-head">
          <span className="strong">{t("csf.months", { year: ov.year })}</span>
          {tl.expense_budget !== null && (
            <span className="small" style={overBudget ? red : { color: "var(--muted)" }}>
              {t("csf.budget_use", { v: money(tl.expenses), budget: money(tl.expense_budget) })}
            </span>
          )}
        </div>
        <table className="table cs-ttable">
          <thead><tr>
            <th>{t("csf.month")}</th><th className="cs-num">{t("csf.h.invoiced")}</th><th className="cs-num">{t("csf.h.paid")}</th>
            <th className="cs-num">{t("csf.h.planned")}</th><th className="cs-num">{t("csf.h.expenses")}</th>
          </tr></thead>
          <tbody>
            {ov.months.map((m) => (
              <tr key={m.month} className={m.month === nowMonth ? "cs-fin-now" : undefined}>
                <td className="cs-cap">{monthName(m.month)}</td>
                <td className="cs-num">{m.invoiced ? money(m.invoiced) : <span className="muted">-</span>}</td>
                <td className="cs-num">{m.paid ? money(m.paid) : <span className="muted">-</span>}</td>
                <td className="cs-num">{m.planned ? money(m.planned) : <span className="muted">-</span>}</td>
                <td className="cs-num">{m.expenses ? money(m.expenses) : <span className="muted">-</span>}</td>
              </tr>
            ))}
            {tl.undated > 0 && (
              <tr><td className="muted">{t("csf.undated")}</td><td /><td /><td className="cs-num">{money(tl.undated)}</td><td /></tr>
            )}
            <tr className="cs-fin-total">
              <td>{t("csf.total")}</td><td className="cs-num">{money(totals.invoiced)}</td><td className="cs-num">{money(totals.paid)}</td>
              <td className="cs-num">{money(totals.planned + tl.undated)}</td><td className="cs-num">{money(totals.expenses)}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section className="card stack" style={{ gap: 8 }}>
        <div className="cs-sec-head" style={{ justifyContent: "space-between" }}>
          <span className="strong">{t("csf.projects")}</span>
          <Toggle checked={allProjects} onChange={setAllProjects}>{t("csf.all_projects")}</Toggle>
        </div>
        {projects.length === 0 ? <EmptyState message={t("csf.no_project", { year: ov.year })} /> : (
          <table className="table cs-ttable">
            <colgroup><col /><col style={{ width: "11%" }} /><col style={{ width: "11%" }} /><col style={{ width: "11%" }} />
              <col style={{ width: "11%" }} /><col style={{ width: "11%" }} /><col style={{ width: "9%" }} /></colgroup>
            <thead><tr>
              <th>{t("cs.h.project")}</th><th className="cs-num">{t("csf.h.sold")}</th><th className="cs-num">{t("csf.h.invoiced")}</th>
              <th className="cs-num">{t("csf.h.paid")}</th><th className="cs-num">{t("csf.h.to_invoice")}</th>
              <th className="cs-num">{t("csf.h.cost")}</th><th className="cs-num">{t("csf.h.margin")}</th>
            </tr></thead>
            <tbody>
              {projects.map((p) => (
                <tr key={p.id}>
                  <td className="cs-cut" title={[p.title, p.client, stageLabel(p.stage)].filter(Boolean).join(", ")}>
                    <button type="button" className="btn-link" onClick={() => setOpenId(p.id)}>{p.title}</button>
                    {p.client && <span className="small muted">{`, ${p.client}`}</span>}
                  </td>
                  <td className="cs-num">{money(p.sold)}</td>
                  <td className="cs-num">{money(p.invoiced)}</td>
                  <td className="cs-num">{money(p.paid)}</td>
                  <td className="cs-num" style={p.to_invoice ? orange : undefined}>{money(p.to_invoice)}</td>
                  <td className="cs-num" title={p.rate_missing ? t("csf.rate_missing_short") : undefined}>{money(p.cost)}</td>
                  <td className="cs-num" style={p.margin_pct === null ? undefined : p.margin_pct < 0 ? red : p.margin_pct < tl.margin_target ? orange : undefined}>
                    {p.margin_pct === null ? <span className="muted">-</span> : fmtPct(p.margin_pct, lang)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      {editing && <SettingsModal tribeId={tribeId} year={ov.year} value={ov.settings} onClose={() => setEditing(false)}
                                 onSaved={() => { setEditing(false); load(); }} />}
      {openId !== null && <CsProjectModal projectId={openId} settings={ui} initialStep="billing"
                                          onClose={() => { setOpenId(null); load(); }} onChanged={() => {}} />}
    </div>
  );
}

/** The day rate, the margin target, and the year's revenue target and expense budget. */
function SettingsModal({ tribeId, year, value, onClose, onSaved }: {
  tribeId: number; year: number; value: FinanceOverview["settings"]; onClose: () => void; onSaved: () => void;
}) {
  const { t } = useI18n();
  const str = (v: number | null) => (v === null ? "" : String(v));
  const [d, setD] = useState({
    day_rate: str(value.day_rate), margin_target: str(value.margin_target),
    revenue_target: str(value.revenue_target), expense_budget: str(value.expense_budget),
  });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const num = (v: string) => (v.trim() === "" ? null : Number(v));
  async function save() {
    setBusy(true); setErr(null);
    try {
      await api.put(`/api/cs/finance/settings?tribe_id=${tribeId}`, {
        day_rate: num(d.day_rate), margin_target: num(d.margin_target) ?? 15,
        year, revenue_target: num(d.revenue_target), expense_budget: num(d.expense_budget),
      });
      onSaved();
    } catch (e) { setErr(errorText(e)); setBusy(false); }
  }
  const field = (k: keyof typeof d, label: string, hint: string) => (
    <label className="cs-field">
      <span className="cs-label">{label}</span>
      <input type="number" step="0.01" value={d[k]} onChange={(e) => setD({ ...d, [k]: e.target.value })} />
      <span className="small muted">{hint}</span>
    </label>
  );
  return (
    <Modal title={t("csf.settings")} onClose={onClose} width={620}
           footer={<div className="inline" style={{ gap: 8, justifyContent: "flex-end", width: "100%" }}>
             <button className="btn-secondary btn-sm" onClick={onClose}>{t("action.cancel")}</button>
             <button className="btn-sm" disabled={busy} onClick={save}>{t("action.save")}</button>
           </div>}>
      <div className="stack" style={{ gap: 16 }}>
        {err && <ErrorBanner message={err} />}
        <div className="strong">{t("csf.s.year", { year })}</div>
        <div className="cs-form">
          {field("revenue_target", t("csf.s.revenue_target"), t("csf.s.revenue_target_hint"))}
          {field("expense_budget", t("csf.s.expense_budget"), t("csf.s.expense_budget_hint"))}
        </div>
        <div className="strong">{t("csf.s.all_years")}</div>
        <div className="cs-form">
          {field("day_rate", t("csf.s.day_rate"), t("csf.s.day_rate_hint"))}
          {field("margin_target", t("csf.s.margin_target"), t("csf.s.margin_target_hint"))}
        </div>
      </div>
    </Modal>
  );
}
