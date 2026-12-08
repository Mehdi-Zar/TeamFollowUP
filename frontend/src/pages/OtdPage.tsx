// OtdPage: the confidential OTD menu (docs/41, ADR 0026).
//
// An OTD is the management's commitment on the date of ONE jalon. It weighs on
// the squad leader's bonus, so it lives here only: the admin and the tribe
// leader see and write every OTD of their scope, the leader and the co-leaders
// of a squad see the OTDs of the squads they lead and declare their delivery.
// Anyone else gets nothing from /api/otds, and this page then says so.
//
// The list is a table (one row per OTD) and a row opens its window over the
// list. The OTDs of the former model are "frozen": they keep the status and the
// jalons they had on the day of the migration, and only their delivery can still
// be declared.
import { useEffect, useMemo, useRef, useState } from "react";
import { api, errorText } from "../api";
import { useAuth } from "../auth";
import { useConfig } from "../config";
import { useI18n } from "../i18n";
import { Otd, OtdCandidate, OtdJalon, OtdList, OtdStatus } from "../types";
import { ErrorBanner, Modal, Spinner } from "../components/ui";
import { HtmlPreviewModal } from "../components/HtmlPreview";
import { useSetPageChrome } from "../components/pageChrome";
import { Col, SortTh, TableSearch, useTableView } from "../components/tableView";
import "./OtdPage.css";

type T = (key: string, vars?: Record<string, string | number>) => string;

/** The colour of a status, written in words: kept, to watch, missed, out of play. */
const STATUS_COLOR: Record<string, string> = {
  on_track: "var(--title)", at_risk: "var(--orange)", late: "var(--red)", delivered: "var(--green)",
  delivered_late: "var(--orange)", not_delivered: "var(--red)", cancelled: "var(--grey)", unscoped: "var(--grey)",
};

/** "03/2026" when the jalon has a month, "T1 2026" (Q1 2026) otherwise. */
function plannedText(j: { year: number; quarter: number; month?: number | null }, t: T): string {
  if (j.month) return `${String(j.month).padStart(2, "0")}/${j.year}`;
  return t("otdmenu.quarter", { q: j.quarter, y: j.year });
}

/** A date input value (YYYY-MM-DD) from an ISO date or datetime. */
const dayOf = (iso?: string | null) => (iso ? String(iso).slice(0, 10) : "");
/** What the API takes for a day: midnight UTC of that day. */
const isoDay = (d: string) => `${d}T00:00:00Z`;

/** The status of an OTD, in words and in its colour (no pill, no dot). */
function StatusText({ status, reasons }: { status: OtdStatus | string; reasons?: string[] }) {
  const { t } = useI18n();
  return (
    <span className="strong" style={{ color: STATUS_COLOR[status] ?? "var(--text)" }}
          title={(reasons ?? []).map((r) => t(`otdmenu.reason.${r}`)).join(". ") || undefined}>
      {t(`otdmenu.status.${status}`)}
    </span>
  );
}

/** What the delivery column says: declared delivered on a day, not delivered, or nothing. */
function deliveryText(o: Otd, t: T, fmt: (d?: string | null) => string): string {
  if (o.declared_status === "not_delivered") return t("otdmenu.not_delivered");
  if (o.declared_status && o.declared_on) return t("otdmenu.delivered_on", { d: fmt(o.declared_on) });
  return "-";
}

export default function OtdPage() {
  const { t, lang, formatDate } = useI18n();
  const { user, effectiveRole, isPreview } = useAuth();
  const { default_year } = useConfig();
  // A link may name the year (?year=): it wins over the instance's default year.
  const askedYear = Number(new URLSearchParams(window.location.search).get("year")) || null;
  const [year, setYear] = useState<number>(askedYear ?? default_year);
  const [yearTouched, setYearTouched] = useState(askedYear !== null);
  useEffect(() => { if (!yearTouched) setYear(default_year); }, [default_year]);

  const [access, setAccess] = useState<{ visible: boolean; manage: boolean } | null>(null);
  const [data, setData] = useState<OtdList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [squadId, setSquadId] = useState<string>("");
  // The squads of the year, kept from the unfiltered list so the filter keeps
  // offering every squad once one is picked.
  const [squads, setSquads] = useState<{ id: number; name: string }[]>([]);
  const [reload, setReload] = useState(0);
  const [opened, setOpened] = useState<Otd | null>(null);
  const [creating, setCreating] = useState(false);
  const [preview, setPreview] = useState<{ url: string; title: string } | null>(null);
  const refresh = () => setReload((n) => n + 1);

  useEffect(() => {
    let alive = true;
    api.get<{ visible: boolean; manage: boolean }>("/api/otds/access")
      .then((r) => { if (alive) setAccess(r); })
      .catch(() => { if (alive) setAccess({ visible: false, manage: false }); });
    return () => { alive = false; };
  }, [user?.id, effectiveRole, isPreview]);

  // A new year: the squad filter starts over (the squads may differ).
  useEffect(() => { setSquadId(""); }, [year]);

  useEffect(() => {
    let alive = true;
    setError(null);
    api.get<OtdList>(`/api/otds?year=${year}${squadId ? `&squad_id=${squadId}` : ""}`)
      .then((r) => {
        if (!alive) return;
        setData(r);
        if (!squadId) {
          const seen = new Map<number, string>();
          r.items.forEach((o) => { if (o.squad_id != null) seen.set(o.squad_id, o.squad_name ?? String(o.squad_id)); });
          setSquads([...seen].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name)));
        }
      })
      .catch((e) => { if (alive) setError(errorText(e)); });
    return () => { alive = false; };
  }, [year, squadId, reload, user?.id, effectiveRole, isPreview]);

  const exportQs = `year=${year}${squadId ? `&squad_id=${squadId}` : ""}&lang=${lang}`;
  const canCreate = !!data?.can_create;

  useSetPageChrome({
    title: t("otdmenu.title"),
    actions: (
      <div className="inline" style={{ gap: 10, flexWrap: "wrap" }}>
        <div className="seg">
          {[year - 1, year, year + 1].map((y) => (
            <button key={y} className={y === year ? "active" : ""} aria-pressed={y === year}
                    onClick={() => { setYearTouched(true); setYear(y); }}>{y}</button>
          ))}
        </div>
        {squads.length > 1 && (
          <select className="w-auto" value={squadId} onChange={(e) => setSquadId(e.target.value)}
                  aria-label={t("otdmenu.squad_filter")}>
            <option value="">{t("otdmenu.all_squads")}</option>
            {squads.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        )}
        {access?.visible && (
          <ExportMenu qs={exportQs} onHtml={() => setPreview({
            url: `/api/otds/export.html?${exportQs}`, title: t("otdmenu.export_title", { year }) })} />
        )}
        {canCreate && (
          <button className="btn-secondary btn-sm" onClick={() => setCreating(true)}>+ {t("otdmenu.new")}</button>
        )}
      </div>
    ),
  }, [year, squadId, squads, t, lang, canCreate, access?.visible]);

  const cols: Col<Otd>[] = useMemo(() => [
    { key: "squad", value: (o) => o.squad_name ?? "" },
    { key: "jalon", value: (o) => o.jalon?.title ?? o.label,
      text: (o) => `${o.jalon?.title ?? o.label} ${o.jalon?.initiative_tag ?? ""}` },
    { key: "planned", value: (o) => o.jalon?.planned_end ?? "" },
    { key: "committed", value: (o) => o.committed_date ?? "" },
    { key: "status", value: (o) => t(`otdmenu.status.${o.status}`) },
    { key: "delivery", value: (o) => o.declared_on ?? o.declared_status ?? "" },
  ], [t]);
  const view = useTableView<Otd>("otdmenu.table", data?.items ?? [], cols);

  if (error) return <ErrorBanner message={error} />;
  if (!data || !access) return <Spinner />;

  if (!access.visible) {
    return (
      <div className="card stack" style={{ gap: 8, maxWidth: 620 }}>
        <h2 style={{ margin: 0 }}>{t("otdmenu.title")}</h2>
        <div className="small muted">{t("otdmenu.no_access")}</div>
      </div>
    );
  }

  const rate = data.rate;
  return (
    <div className="stack" style={{ gap: 14 }}>
      <div className="small muted">{t("otdmenu.subtitle", { year })}</div>
      <div className="otdm-rate">
        {rate.due > 0 && rate.pct != null
          ? <>{t("otdmenu.rate_label")}{t("common.colon")}<strong>{rate.pct} %</strong>{" "}
              {t("otdmenu.rate_detail", { on_time: rate.on_time, due: rate.due })}</>
          : <>{t("otdmenu.rate_label")}{t("common.colon")}{t("otdmenu.rate_none")}</>}
      </div>

      {data.items.length === 0 ? (
        <div className="card small muted">{t("otdmenu.empty", { year })}</div>
      ) : (
        <div className="card">
          {data.items.length > 3 && <TableSearch view={view} id="otdmenu-search" />}
          <table className="otdm-table">
            <thead>
              <tr>
                <SortTh view={view} col="squad" className="otdm-c-squad">{t("otdmenu.h_squad")}</SortTh>
                <SortTh view={view} col="jalon">{t("otdmenu.h_jalon")}</SortTh>
                <SortTh view={view} col="planned" className="otdm-c-planned">{t("otdmenu.h_planned")}</SortTh>
                <SortTh view={view} col="committed" className="otdm-c-committed">{t("otdmenu.h_committed")}</SortTh>
                <SortTh view={view} col="status" className="otdm-c-status">{t("otdmenu.h_status")}</SortTh>
                <SortTh view={view} col="delivery" className="otdm-c-delivery">{t("otdmenu.h_delivery")}</SortTh>
              </tr>
            </thead>
            <tbody>
              {view.rows.map((o) => (
                <tr key={o.id} onClick={() => setOpened(o)}>
                  <td className="otdm-c-squad">{o.squad_name ?? "-"}</td>
                  <td>
                    <button type="button" className="otdm-open"
                            onClick={(e) => { e.stopPropagation(); setOpened(o); }}>
                      {o.jalon?.title ?? o.label}
                    </button>
                    {o.jalon?.initiative_tag && (
                      <div className="small muted">{t("otdmenu.initiative", { tag: o.jalon.initiative_tag })}</div>
                    )}
                    {o.frozen && (
                      <div className="small muted">
                        {t("otdmenu.frozen")}
                        {(o.frozen_snapshot?.jalons?.length ?? 0) > 0 &&
                          `, ${t("otdmenu.frozen_count", { n: o.frozen_snapshot!.jalons!.length })}`}
                      </div>
                    )}
                  </td>
                  <td className="otdm-c-planned">{o.jalon ? plannedText(o.jalon, t) : "-"}</td>
                  <td className="otdm-c-committed">
                    {formatDate(o.committed_date)}
                    {o.initial_committed_date && (
                      <div className="small muted">
                        {t("otdmenu.moved", { d: formatDate(o.initial_committed_date),
                                              n: `${o.shift_days > 0 ? "+" : ""}${o.shift_days}` })}
                      </div>
                    )}
                  </td>
                  <td className="otdm-c-status"><StatusText status={o.status} reasons={o.reasons} /></td>
                  <td className="otdm-c-delivery">{deliveryText(o, t, formatDate)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {view.query.trim() && view.rows.length === 0 && (
            <div className="small muted" style={{ padding: 8 }}>{t("list.no_match")}</div>
          )}
        </div>
      )}

      {opened && (
        <OtdModal otd={opened} onClose={() => setOpened(null)}
                  onChanged={(o) => { if (o) setOpened(o); else setOpened(null); refresh(); }} />
      )}
      {creating && (
        <NewOtdModal year={year} onClose={() => setCreating(false)}
                     onCreated={() => { setCreating(false); refresh(); }} />
      )}
      {preview && <HtmlPreviewModal url={preview.url} title={preview.title} onClose={() => setPreview(null)} />}
    </div>
  );
}

/** The export menu of the page: Excel and PowerPoint download, HTML opens in an
 *  in-app window. Scoped like the list (the server applies the same rule). */
function ExportMenu({ qs, onHtml }: { qs: string; onHtml: () => void }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDoc); document.removeEventListener("keydown", onKey); };
  }, [open]);
  return (
    <div ref={ref} className="otdm-export">
      <button className="btn btn-secondary btn-sm" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {t("otdmenu.export")} ▾
      </button>
      {open && (
        <div className="card menu-pop" role="menu">
          <a className="menu-item" role="menuitem" href={`/api/otds/export.xlsx?${qs}`} download
             onClick={() => setOpen(false)}>{t("otdmenu.export_xlsx")}</a>
          <button className="menu-item" role="menuitem" onClick={() => { setOpen(false); onHtml(); }}>
            {t("otdmenu.export_html")}
          </button>
          <a className="menu-item" role="menuitem" href={`/api/otds/export.pptx?${qs}`} download
             onClick={() => setOpen(false)}>{t("otdmenu.export_pptx")}</a>
        </div>
      )}
    </div>
  );
}

/** The delivery as the window edits it. */
type Delivery = { mode: "" | "delivered" | "not_delivered"; on: string; note: string };

const deliveryOf = (o: Otd): Delivery => ({
  mode: o.declared_status === "not_delivered" ? "not_delivered" : o.declared_status ? "delivered" : "",
  on: dayOf(o.declared_on),
  note: o.declared_note ?? "",
});

const sameDelivery = (a: Delivery, b: Delivery) =>
  a.mode === b.mode && (a.mode !== "delivered" || a.on === b.on) && (a.mode === "" || a.note.trim() === b.note.trim());

/** The window of one OTD: what it commits to and why it has its status; the
 *  tribe leader (or admin) edits, cancels or deletes it; the squad's leadership
 *  declares its delivery. */
function OtdModal({ otd, onClose, onChanged }: {
  otd: Otd; onClose: () => void;
  /** After a change: the OTD as the server now returns it, or null once deleted. */
  onChanged: (o: Otd | null) => void;
}) {
  const { t, formatDate } = useI18n();
  const canEdit = !!otd.can_edit;
  const canDeclare = !!otd.can_declare;

  const initialEdit = { committed: dayOf(otd.committed_date), description: otd.description ?? "", budget: otd.budget_ref ?? "" };
  const [edit, setEdit] = useState(initialEdit);
  const initialDelivery = deliveryOf(otd);
  const [d, setD] = useState<Delivery>(initialDelivery);
  const [cancelling, setCancelling] = useState(false);
  const [cancelReason, setCancelReason] = useState("");
  const [deleting, setDeleting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  // A new version of the OTD (after a save): the fields start from it again.
  useEffect(() => {
    setEdit({ committed: dayOf(otd.committed_date), description: otd.description ?? "", budget: otd.budget_ref ?? "" });
    setD(deliveryOf(otd));
  }, [otd]);

  const editChanged = canEdit && (
    (!otd.frozen && edit.committed !== initialEdit.committed)
    || edit.description.trim() !== initialEdit.description.trim()
    || edit.budget.trim() !== initialEdit.budget.trim());
  const deliveryChanged = canDeclare && !sameDelivery(d, initialDelivery);
  const dirty = editChanged || deliveryChanged || (cancelling && !!cancelReason.trim());
  const editValid = otd.frozen || !!edit.committed;
  const deliveryValid = d.mode !== "delivered" || !!d.on;
  const canSave = (editChanged || deliveryChanged) && editValid && deliveryValid && !busy;

  async function run(fn: () => Promise<Otd | null>) {
    setBusy(true); setErr(null);
    try { onChanged(await fn()); }
    catch (e) { setErr(errorText(e)); }
    finally { setBusy(false); }
  }

  function save() {
    if (!canSave) return;
    run(async () => {
      let out: Otd = otd;
      if (editChanged) {
        const body: Record<string, unknown> = {
          description: edit.description.trim() || null,
          budget_ref: edit.budget.trim() || null,
        };
        if (!otd.frozen && edit.committed !== initialEdit.committed) body.committed_date = isoDay(edit.committed);
        out = await api.put<Otd>(`/api/otds/${otd.id}`, body);
      }
      if (deliveryChanged) {
        out = await api.put<Otd>(`/api/otds/${otd.id}/delivery`, {
          delivered_on: d.mode === "delivered" && d.on ? isoDay(d.on) : null,
          not_delivered: d.mode === "not_delivered",
          note: d.mode ? (d.note.trim() || null) : null,
        });
      }
      return out;
    });
  }

  const due = dayOf(otd.committed_date);
  const lateBy = d.mode === "delivered" && d.on && due ? Math.round((Date.parse(d.on) - Date.parse(due)) / 86400000) : null;
  const j: OtdJalon | null | undefined = otd.jalon;
  const snap = otd.frozen ? otd.frozen_snapshot : null;

  return (
    <Modal width={720} title={j?.title ?? otd.label} onClose={onClose} dirty={dirty}
      footer={
        <div className="between" style={{ width: "100%", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          <div>
            {canEdit && !deleting && (
              <button className="btn-ghost btn-sm" style={{ color: "var(--red)" }} onClick={() => setDeleting(true)}>
                {t("otdmenu.delete")}
              </button>
            )}
          </div>
          <div className="inline" style={{ gap: 8 }}>
            <button className="btn-secondary" onClick={onClose}>{t("action.close")}</button>
            {(canEdit || canDeclare) && (
              <button onClick={save} disabled={!canSave}>{busy ? t("common.saving") : t("action.save")}</button>
            )}
          </div>
        </div>
      }>
      <div className="stack" style={{ gap: 16 }}>
        {err && <ErrorBanner message={err} />}
        {deleting && (
          <div className="banner banner-red stack" style={{ gap: 8 }} role="alert">
            <span className="small">{t("otdmenu.delete_confirm")}</span>
            <div className="inline" style={{ gap: 8 }}>
              <button className="btn-danger btn-sm" disabled={busy}
                      onClick={() => run(async () => { await api.del(`/api/otds/${otd.id}`); return null; })}>
                {t("otdmenu.delete_yes")}
              </button>
              <button className="btn-ghost btn-sm" onClick={() => setDeleting(false)}>{t("action.cancel")}</button>
            </div>
          </div>
        )}

        <dl className="otdm-facts">
          <dt>{t("otdmenu.f_squad")}</dt><dd>{otd.squad_name ?? "-"}</dd>
          <dt>{t("otdmenu.f_jalon")}</dt>
          <dd>
            {j ? j.title : otd.label}
            {j?.initiative_tag && (
              <div className="small muted">
                {t("otdmenu.initiative", { tag: j.initiative_tag })}
                {j.initiative_title ? `${t("common.colon")}${j.initiative_title}` : ""}
              </div>
            )}
          </dd>
          {j && <><dt>{t("otdmenu.f_planned")}</dt><dd>{plannedText(j, t)}</dd></>}
          <dt>{t("otdmenu.f_committed")}</dt>
          <dd>
            {formatDate(otd.committed_date)}
            {otd.initial_committed_date && (
              <div className="small muted">
                {t("otdmenu.moved", { d: formatDate(otd.initial_committed_date),
                                      n: `${otd.shift_days > 0 ? "+" : ""}${otd.shift_days}` })}
              </div>
            )}
          </dd>
          <dt>{t("otdmenu.f_status")}</dt>
          <dd>
            <StatusText status={otd.status} />
            {otd.reasons.length > 0 && (
              <ul className="otdm-list muted">
                {otd.reasons.map((r) => <li key={r}>{t(`otdmenu.reason.${r}`)}</li>)}
              </ul>
            )}
          </dd>
          {!canEdit && otd.description && <><dt>{t("otdmenu.f_description")}</dt><dd>{otd.description}</dd></>}
          {!canEdit && otd.budget_ref && <><dt>{t("otdmenu.f_budget")}</dt><dd>{otd.budget_ref}</dd></>}
          {otd.cancelled_at && (
            <><dt>{t("otdmenu.section_cancel")}</dt>
              <dd>{t("otdmenu.cancelled_on", { d: formatDate(otd.cancelled_at), reason: otd.cancel_reason ?? "" })}</dd></>
          )}
        </dl>

        {otd.frozen && (
          <div className="otdm-section">
            <h4>{t("otdmenu.frozen")}</h4>
            <div className="small muted" style={{ marginBottom: 8 }}>
              {snap?.frozen_on ? t("otdmenu.frozen_hint_on", { d: formatDate(snap.frozen_on) }) : t("otdmenu.frozen_hint")}
            </div>
            <div className="small strong" style={{ marginBottom: 4 }}>{t("otdmenu.frozen_jalons")}</div>
            {(snap?.jalons?.length ?? 0) === 0 ? (
              <div className="small muted">{t("otdmenu.frozen_jalons_none")}</div>
            ) : (
              <ul className="otdm-list">
                {snap!.jalons!.map((fj, i) => (
                  <li key={fj.id ?? i}>
                    {fj.title}{" "}
                    <span className="muted">
                      ({[t("otdmenu.quarter", { q: fj.quarter, y: fj.year }), fj.squad].filter(Boolean).join(", ")})
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {canEdit && (
          <div className="otdm-section stack" style={{ gap: 12 }}>
            <h4>{t("otdmenu.section_edit")}</h4>
            {!otd.frozen && (
              <div className="stack" style={{ gap: 4, maxWidth: 260 }}>
                <label className="field-label" htmlFor="otdm-committed">{t("otdmenu.f_committed")} *</label>
                <input id="otdm-committed" type="date" value={edit.committed}
                       onChange={(e) => setEdit({ ...edit, committed: e.target.value })} />
              </div>
            )}
            {!otd.frozen && <span className="small muted">{t("otdmenu.f_committed_hint")}</span>}
            <div className="stack" style={{ gap: 4 }}>
              <label className="field-label" htmlFor="otdm-desc">{t("otdmenu.f_description")}</label>
              <textarea id="otdm-desc" rows={3} value={edit.description}
                        onChange={(e) => setEdit({ ...edit, description: e.target.value })} />
            </div>
            <div className="stack" style={{ gap: 4, maxWidth: 320 }}>
              <label className="field-label" htmlFor="otdm-budget">{t("otdmenu.f_budget")}</label>
              <input id="otdm-budget" maxLength={100} value={edit.budget}
                     onChange={(e) => setEdit({ ...edit, budget: e.target.value })} />
            </div>
          </div>
        )}

        {canDeclare && (
          <div className="otdm-section stack" style={{ gap: 10 }}>
            <h4>{t("otdmenu.section_delivery")}</h4>
            <div className="stack" style={{ gap: 4, maxWidth: 460 }}>
              <label className="field-label" htmlFor="otdm-delivery">{t("otdmenu.delivery_mode")}</label>
              <select id="otdm-delivery" value={d.mode}
                      onChange={(e) => setD({ ...d, mode: e.target.value as Delivery["mode"] })}>
                <option value="">{t(otd.frozen ? "otdmenu.delivery_computed_frozen" : "otdmenu.delivery_computed")}</option>
                <option value="delivered">{t("otdmenu.delivery_done")}</option>
                <option value="not_delivered">{t("otdmenu.delivery_not")}</option>
              </select>
            </div>
            {d.mode && (
              <div className="row">
                {d.mode === "delivered" && (
                  <div className="col" style={{ maxWidth: 240 }}>
                    <label htmlFor="otdm-delivery-on">{t("otdmenu.delivery_on")} *</label>
                    <input id="otdm-delivery-on" type="date" value={d.on} onChange={(e) => setD({ ...d, on: e.target.value })} />
                    {lateBy != null && (
                      <span className="small" style={{ color: lateBy > 0 ? "var(--orange)" : "var(--green)" }}>
                        {lateBy > 0 ? t("otdmenu.delivery_late_by", { n: lateBy }) : t("otdmenu.delivery_on_time")}
                      </span>
                    )}
                    {!d.on && <span className="small" style={{ color: "var(--orange)" }}>{t("otdmenu.delivery_needs_date")}</span>}
                  </div>
                )}
                <div className="col">
                  <label htmlFor="otdm-delivery-note">{t("otdmenu.delivery_note")}</label>
                  <input id="otdm-delivery-note" maxLength={2000} value={d.note}
                         onChange={(e) => setD({ ...d, note: e.target.value })} />
                </div>
              </div>
            )}
            <span className="small muted">{t("otdmenu.delivery_hint")}</span>
          </div>
        )}
        {!canDeclare && otd.declared_status && (
          <div className="small">{deliveryText(otd, t, formatDate)}{otd.declared_note ? `${t("common.colon")}${otd.declared_note}` : ""}</div>
        )}

        {canEdit && (
          <div className="otdm-section stack" style={{ gap: 8 }}>
            <h4>{t("otdmenu.section_cancel")}</h4>
            {otd.cancelled_at ? (
              <div>
                <button className="btn-secondary btn-sm" disabled={busy}
                        onClick={() => run(() => api.put<Otd>(`/api/otds/${otd.id}`, { cancelled: false }))}>
                  {t("otdmenu.restore")}
                </button>
              </div>
            ) : cancelling ? (
              <>
                <label className="field-label" htmlFor="otdm-cancel-reason">{t("otdmenu.cancel_reason")} *</label>
                <textarea id="otdm-cancel-reason" rows={2} value={cancelReason} autoFocus
                          onChange={(e) => setCancelReason(e.target.value)} />
                <div className="inline" style={{ gap: 8 }}>
                  <button className="btn-danger btn-sm" disabled={busy || !cancelReason.trim()}
                          onClick={() => run(async () => {
                            const o = await api.put<Otd>(`/api/otds/${otd.id}`, { cancelled: true, cancel_reason: cancelReason.trim() });
                            setCancelling(false); setCancelReason("");
                            return o;
                          })}>
                    {t("otdmenu.cancel_confirm")}
                  </button>
                  <button className="btn-ghost btn-sm" onClick={() => { setCancelling(false); setCancelReason(""); }}>
                    {t("action.cancel")}
                  </button>
                </div>
              </>
            ) : (
              <>
                <span className="small muted">{t("otdmenu.cancel_hint")}</span>
                <div>
                  <button className="btn-secondary btn-sm" onClick={() => setCancelling(true)}>{t("otdmenu.cancel")}</button>
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </Modal>
  );
}

/** "Nouvel OTD": a jalon without an OTD yet (by squad), the committed date, and
 *  optionally a description and a budget reference. Tribe leader or admin. */
function NewOtdModal({ year, onClose, onCreated }: { year: number; onClose: () => void; onCreated: () => void }) {
  const { t } = useI18n();
  const [cands, setCands] = useState<OtdCandidate[] | null>(null);
  const [jalonId, setJalonId] = useState("");
  const [committed, setCommitted] = useState("");
  const [description, setDescription] = useState("");
  const [budget, setBudget] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api.get<OtdCandidate[]>(`/api/otds/candidate-jalons?year=${year}`)
      .then((r) => { if (alive) setCands(r); })
      .catch((e) => { if (alive) { setCands([]); setErr(errorText(e)); } });
    return () => { alive = false; };
  }, [year]);

  // Grouped by squad, in the server's order (squad, quarter, month, title).
  const groups = useMemo(() => {
    const out: { squad: string; items: OtdCandidate[] }[] = [];
    (cands ?? []).forEach((c) => {
      const g = out.find((x) => x.squad === c.squad_name);
      if (g) g.items.push(c); else out.push({ squad: c.squad_name, items: [c] });
    });
    return out;
  }, [cands]);

  const ok = !!jalonId && !!committed && !busy;
  const dirty = !!jalonId || !!committed || !!description.trim() || !!budget.trim();

  async function create() {
    if (!ok) return;
    setBusy(true); setErr(null);
    try {
      await api.post("/api/otds", {
        roadmap_item_id: Number(jalonId), committed_date: isoDay(committed),
        description: description.trim() || null, budget_ref: budget.trim() || null,
      });
      onCreated();
    } catch (e) { setErr(errorText(e)); }
    finally { setBusy(false); }
  }

  return (
    <Modal width={600} title={t("otdmenu.new_title")} onClose={onClose} dirty={dirty}
      footer={<>
        <button className="btn-secondary" onClick={onClose}>{t("action.cancel")}</button>
        <button onClick={create} disabled={!ok}>{busy ? t("common.saving") : t("otdmenu.create")}</button>
      </>}>
      <div className="stack" style={{ gap: 14 }}>
        {err && <ErrorBanner message={err} />}
        {cands === null ? <Spinner /> : cands.length === 0 ? (
          <div className="small muted">{t("otdmenu.new_none", { year })}</div>
        ) : (
          <>
            <div className="stack" style={{ gap: 4 }}>
              <label className="field-label" htmlFor="otdm-new-jalon">{t("otdmenu.f_jalon")} *</label>
              <select id="otdm-new-jalon" value={jalonId} onChange={(e) => setJalonId(e.target.value)}>
                <option value="">{t("otdmenu.new_pick")}</option>
                {groups.map((g) => (
                  <optgroup key={g.squad} label={g.squad}>
                    {g.items.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.initiative_tag
                          ? t("otdmenu.cand_label", { tag: c.initiative_tag, title: c.title, planned: plannedText(c, t) })
                          : t("otdmenu.cand_label_notag", { title: c.title, planned: plannedText(c, t) })}
                      </option>
                    ))}
                  </optgroup>
                ))}
              </select>
            </div>
            <div className="stack" style={{ gap: 4, maxWidth: 260 }}>
              <label className="field-label" htmlFor="otdm-new-date">{t("otdmenu.f_committed")} *</label>
              <input id="otdm-new-date" type="date" value={committed} onChange={(e) => setCommitted(e.target.value)} />
            </div>
            <span className="small muted">{t("otdmenu.new_date_hint")}</span>
            <div className="stack" style={{ gap: 4 }}>
              <label className="field-label" htmlFor="otdm-new-desc">{t("otdmenu.f_description")}</label>
              <textarea id="otdm-new-desc" rows={3} value={description} onChange={(e) => setDescription(e.target.value)} />
            </div>
            <div className="stack" style={{ gap: 4, maxWidth: 320 }}>
              <label className="field-label" htmlFor="otdm-new-budget">{t("otdmenu.f_budget")}</label>
              <input id="otdm-new-budget" maxLength={100} value={budget} onChange={(e) => setBudget(e.target.value)} />
            </div>
          </>
        )}
      </div>
    </Modal>
  );
}
