// InitiativesPage - the "Initiatives" tab of the dashboard (docs/41).
// The subjects of the year of a tribe, each named by a short tag, across squads.
// Everyone reads them with their jalons; the tribe leader (or an admin) creates,
// renames, merges, carries over to the next year and deletes the empty ones.
// Anyone who reports for a squad also creates one, from the jalon window.
import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { useI18n } from "../i18n";
import { useAuth } from "../auth";
import { useConfig } from "../config";
import { Initiative, RoadmapStatus, Tribe } from "../types";
import { Spinner, ErrorBanner, EmptyState, Modal } from "../components/ui";
import { HtmlPreviewButton } from "../components/HtmlPreview";
import { useSetPageChrome } from "../components/pageChrome";
import { ListSearch, SortSpec, applyListView, useListView } from "../components/listView";

const STATUS_COLOR: Record<RoadmapStatus, string> = {
  not_started: "#94A3B8", on_track: "var(--green)", at_risk: "var(--orange)", blocked: "var(--red)", done: "var(--muted)",
};

export default function InitiativesPage() {
  const { t, lang } = useI18n();
  const { effectiveRole, user } = useAuth();
  const isAdmin = effectiveRole === "admin";
  const canEdit = isAdmin || effectiveRole === "tribe_leader";
  const navigate = useNavigate();
  // The instance's default year (Administration), not the browser's clock.
  const { default_year } = useConfig();
  // A link may name the year (?year=, from a squad page): it wins over the default.
  const askedYear = Number(new URLSearchParams(window.location.search).get("year")) || null;
  const [year, setYear] = useState<number>(askedYear ?? default_year);
  const [yearTouched, setYearTouched] = useState(askedYear !== null);
  useEffect(() => { if (!yearTouched) setYear(default_year); }, [default_year]);
  const [tribes, setTribes] = useState<Tribe[]>([]);
  const [tribeId, setTribeId] = useState<string>("");
  const [items, setItems] = useState<Initiative[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [opened, setOpened] = useState<Initiative | null>(null);
  const [editing, setEditing] = useState<Partial<Initiative> | null>(null);
  const [exportOpen, setExportOpen] = useState(false);
  const [reload, setReload] = useState(0);
  const view = useListView("init", "tag", true);

  // An admin on "All tribes" names no tribe: a new initiative waits for one to be
  // picked (it used to land silently in the first tribe of the list).
  const tribeForNew = isAdmin ? (tribeId ? Number(tribeId) : undefined) : user?.tribe_id;
  const qs = `?year=${year}${isAdmin && tribeId ? `&tribe_id=${tribeId}` : ""}&lang=${lang}`;

  useEffect(() => { if (isAdmin) api.get<Tribe[]>("/api/tribes").then(setTribes).catch(() => {}); }, [isAdmin]);
  // Another year or tribe empties the list; a reload after a change keeps it on screen
  // (and the sheet open over it) until the fresh one arrives.
  useEffect(() => { setItems(null); }, [year, tribeId, isAdmin]);
  useEffect(() => {
    // A late answer for a year or tribe left meanwhile is dropped.
    let alive = true;
    setError(null);
    api.get<Initiative[]>(`/api/initiatives${qs}`)
      .then((r) => { if (alive) setItems(r); })
      .catch((e) => { if (alive) setError(e.message); });
    return () => { alive = false; };
  }, [year, tribeId, isAdmin, reload]);

  const refresh = () => setReload((n) => n + 1);
  // A jalon moved from the open sheet: the sheet stays open on the reloaded initiative.
  useEffect(() => {
    if (items) setOpened((o) => (o ? items.find((i) => i.id === o.id) ?? null : o));
  }, [items]);

  useSetPageChrome({
    title: t("nav.dashboard"),
    tabs: [
      { key: "overview", label: t("dash.tab_overview") },
      { key: "initiatives", label: t("nav.initiatives") },
    ],
    activeTab: "initiatives",
    onTab: (k) => { if (k === "overview") navigate(`/?year=${year}`); },
    actions: (
      <div className="inline" style={{ gap: 10, flexWrap: "wrap" }}>
        <div className="seg">
          {[year - 1, year, year + 1].map((y) => (
            <button key={y} className={y === year ? "active" : ""} aria-pressed={y === year}
              onClick={() => { setYearTouched(true); setYear(y); }}>{y}</button>
          ))}
        </div>
        {isAdmin && (
          <select className="w-auto" value={tribeId} onChange={(e) => setTribeId(e.target.value)}>
            <option value="">{t("roadmap.all_tribes")}</option>
            {tribes.map((tr) => <option key={tr.id} value={tr.id}>{tr.name}</option>)}
          </select>
        )}
        <button className="btn-secondary btn-sm" onClick={() => setExportOpen(true)}>{t("init.export")}</button>
        {canEdit && (tribeForNew || isAdmin) && (
          // The hint sits on a wrapper: a disabled button shows no tooltip everywhere.
          <span title={tribeForNew ? undefined : t("init.new_pick_tribe")}>
            <button className="btn-secondary btn-sm" disabled={!tribeForNew}
              onClick={() => { if (tribeForNew) setEditing({ tribe_id: tribeForNew, year, tag: "", title: "", description: "" }); }}>
              + {t("init.new")}
            </button>
          </span>
        )}
      </div>
    ),
  }, [isAdmin, tribes, tribeId, year, t, tribeForNew, canEdit]);

  const sorts: SortSpec<Initiative>[] = useMemo(() => [
    { key: "tag", label: t("inits.h_tag"), cmp: (a, b) => a.tag.localeCompare(b.tag) },
    { key: "jalons", label: t("inits.h_jalons"), cmp: (a, b) => (a.jalon_count ?? 0) - (b.jalon_count ?? 0) },
    { key: "progress", label: t("inits.h_progress"), cmp: (a, b) => (a.progress ?? 0) - (b.progress ?? 0) },
  ], [t]);

  const rows = useMemo(
    () => applyListView(items ?? [], view, sorts,
      (i, q) => i.tag.toLowerCase().includes(q) || i.title.toLowerCase().includes(q)
        || (i.squads ?? []).some((s) => s.toLowerCase().includes(q))),
    [items, view.query, view.sort, view.desc, sorts]);

  if (error) return <ErrorBanner message={error} />;
  if (!items) return <Spinner />;

  const toReview = items.filter((i) => i.needs_review).length;

  return (
    <div className="stack" style={{ gap: 14 }}>
      <div className="small muted">{t("inits.subtitle", { year })}</div>
      {canEdit && toReview > 0 && (
        <div className="banner banner-amber">{t("inits.review_banner", { n: toReview })}</div>
      )}
      {items.length === 0 ? (
        <EmptyState message={t("inits.empty")} />
      ) : (
        <>
          <div className="card" style={{ padding: 14 }}>
            <div className="row" style={{ gap: 12, alignItems: "flex-end", flexWrap: "wrap" }}>
              <ListSearch view={view} id="init-search" />
              <div className="inline" style={{ gap: 6 }}>
                {sorts.map((s) => (
                  <button key={s.key} className={`btn-ghost btn-sm${view.sort === s.key ? " active" : ""}`}
                    aria-pressed={view.sort === s.key} onClick={() => view.pickSort(s.key)}>{s.label}</button>
                ))}
              </div>
            </div>
          </div>
          {rows.length === 0 ? (
            <EmptyState message={t("list.no_match")} />
          ) : (
            <div className="card" style={{ padding: 8 }}>
              <table className="init-tbl" style={{ tableLayout: "fixed", width: "100%" }}>
                <colgroup>
                  <col style={{ width: "16%" }} />
                  <col />
                  <col className="hide-narrow" style={{ width: "24%" }} />
                  <col style={{ width: 80 }} />
                  <col style={{ width: 96 }} />
                </colgroup>
                <thead>
                  <tr>
                    <th>{t("inits.h_tag")}</th>
                    <th>{t("init.h_initiative")}</th>
                    <th className="hide-narrow">{t("inits.h_squads")}</th>
                    <th>{t("inits.h_jalons")}</th>
                    <th>{t("inits.h_progress")}</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((i) => (
                    <tr key={i.id} style={{ cursor: "pointer" }} onClick={() => setOpened(i)}>
                      <td style={{ overflowWrap: "anywhere" }}>
                        <strong>{i.tag}</strong>
                        {i.needs_review && canEdit && (
                          <div className="small" style={{ color: "var(--orange)" }}>{t("inits.to_review")}</div>
                        )}
                      </td>
                      <td style={{ overflowWrap: "anywhere" }}>
                        {i.title}
                        {i.description && <div className="small muted">{i.description}</div>}
                      </td>
                      <td className="hide-narrow small" style={{ overflowWrap: "anywhere" }}>
                        {(i.squads ?? []).join(", ") || "-"}
                      </td>
                      <td>{i.jalon_count ?? 0}</td>
                      <td>{i.progress ?? 0} %</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}

      {opened && (
        <InitiativeSheet init={opened} all={items} canEdit={canEdit}
          onClose={() => setOpened(null)}
          onEdit={() => { setEditing(opened); setOpened(null); }}
          onChanged={() => { setOpened(null); refresh(); }}
          onMoved={refresh} />
      )}
      {editing && (
        <InitiativeEditor init={editing} tribeId={Number(editing.tribe_id ?? tribeForNew)}
          onClose={() => setEditing(null)} onSaved={() => { setEditing(null); refresh(); }} />
      )}
      {exportOpen && <ExportModal qs={qs} onClose={() => setExportOpen(false)} />}
    </div>
  );
}

/** An initiative opened over the list: its jalons, and for the tribe leader the
 *  actions on it (edit, merge, carry over to next year, delete when empty). */
function InitiativeSheet({ init, all, canEdit, onClose, onEdit, onChanged, onMoved }: {
  init: Initiative; all: Initiative[]; canEdit: boolean;
  onClose: () => void; onEdit: () => void; onChanged: () => void; onMoved: () => void;
}) {
  const { t, lang, roadmap } = useI18n();
  const [mode, setMode] = useState<"view" | "merge" | "carry" | "delete">("view");
  const [into, setInto] = useState<string>("");
  const [copyOpen, setCopyOpen] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const jalons = init.jalons ?? [];
  const siblings = all.filter((o) => o.id !== init.id && o.tribe_id === init.tribe_id && o.year === init.year);
  // The tribe leader files a jalon under the right initiative from its row.
  const canMove = canEdit && siblings.length > 0;
  const [moved, setMoved] = useState<string | null>(null);
  async function move(jalonId: number, title: string, intoId: number) {
    setErr(null); setMoved(null);
    try {
      await api.post(`/api/initiatives/${intoId}/jalons`, { jalon_ids: [jalonId] });
      setMoved(t("inits.moved", { title, tag: siblings.find((o) => o.id === intoId)?.tag ?? "" }));
      onMoved();
    } catch (e) { setErr(e instanceof Error && e.message ? e.message : t("common.error")); }
  }
  const when = (q: number, m?: number | null) =>
    (m ? new Date(2000, m - 1, 1).toLocaleString(lang, { month: "long" }) : `Q${q}`);

  async function run(fn: () => Promise<unknown>) {
    setErr(null);
    try { await fn(); onChanged(); }
    catch (e) { setErr(e instanceof Error && e.message ? e.message : t("common.error")); }
  }

  const footer = mode === "view" ? (
    <div className="inline" style={{ gap: 8, flexWrap: "wrap" }}>
      <button className="btn-secondary" onClick={onClose}>{t("action.close")}</button>
      {canEdit && <button className="btn-secondary" onClick={onEdit}>{t("action.edit")}</button>}
      {canEdit && siblings.length > 0 && <button className="btn-secondary" onClick={() => setMode("merge")}>{t("inits.merge")}</button>}
      {canEdit && !init.carried_to_id && <button className="btn-secondary" onClick={() => setMode("carry")}>{t("inits.carry", { year: init.year + 1 })}</button>}
      {canEdit && <button className="btn-danger" onClick={() => setMode("delete")}>{t("action.delete")}</button>}
    </div>
  ) : (
    <div className="inline" style={{ gap: 8 }}>
      <button className="btn-secondary" onClick={() => { setMode("view"); setErr(null); }}>{t("action.cancel")}</button>
      {mode === "merge" && (
        <button disabled={!into} onClick={() => run(() => api.post(`/api/initiatives/${init.id}/merge`, { into_id: Number(into) }))}>
          {t("inits.merge")}
        </button>
      )}
      {mode === "carry" && (
        <button onClick={() => run(() => api.post(`/api/initiatives/${init.id}/carry`, { copy_open_jalons: copyOpen }))}>
          {t("inits.carry", { year: init.year + 1 })}
        </button>
      )}
      {mode === "delete" && (
        <button className="btn-danger" onClick={() => run(() => api.del(`/api/initiatives/${init.id}`))}>{t("action.delete")}</button>
      )}
    </div>
  );

  return (
    <Modal width={canMove ? 900 : 720} title={`${init.tag} : ${init.title}`} onClose={onClose} footer={footer}>
      <div className="stack" style={{ gap: 12 }}>
        {err && <ErrorBanner message={err} />}
        {moved && <div className="small muted" role="status">{moved}</div>}
        {init.description && <div className="small">{init.description}</div>}
        {mode === "view" && (
          jalons.length === 0 ? (
            <div className="small muted">{t("inits.no_jalon")}</div>
          ) : (
            <table className="init-tbl" style={{ tableLayout: "fixed", width: "100%" }}>
              <colgroup><col style={{ width: canMove ? "20%" : "26%" }} /><col /><col style={{ width: 90 }} /><col style={{ width: 120 }} />
                {canMove && <col style={{ width: 190 }} />}</colgroup>
              <thead><tr>
                <th>{t("init.h_squad")}</th><th>{t("inits.h_jalon")}</th>
                <th>{t("inits.h_when")}</th><th>{t("inits.h_status")}</th>
                {canMove && <th>{t("init.h_initiative")}</th>}
              </tr></thead>
              <tbody>
                {jalons.map((j) => (
                  <tr key={j.id}>
                    <td style={{ overflowWrap: "anywhere" }}>{j.squad_name}</td>
                    <td style={{ overflowWrap: "anywhere" }}>{j.title}</td>
                    <td>{when(j.quarter, j.month)}</td>
                    <td style={{ color: STATUS_COLOR[j.status] }}>{roadmap(j.status)}</td>
                    {canMove && (
                      <td>
                        <select value={init.id} aria-label={t("inits.move_label", { title: j.title })}
                          style={{ width: "100%" }}
                          onChange={(e) => move(j.id, j.title, Number(e.target.value))}>
                          <option value={init.id}>{init.tag}</option>
                          {[...siblings].sort((x, y) => x.tag.localeCompare(y.tag, lang))
                            .map((o) => <option key={o.id} value={o.id}>{o.tag}</option>)}
                        </select>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          )
        )}
        {mode === "merge" && (
          <div className="stack" style={{ gap: 6 }}>
            <div className="small">{t("inits.merge_hint", { n: jalons.length, tag: init.tag })}</div>
            <select value={into} onChange={(e) => setInto(e.target.value)}>
              <option value="">{t("inits.merge_pick")}</option>
              {siblings.map((o) => <option key={o.id} value={o.id}>{o.tag} : {o.title}</option>)}
            </select>
          </div>
        )}
        {mode === "carry" && (
          <div className="stack" style={{ gap: 8 }}>
            <div className="small">{t("inits.carry_hint", { tag: init.tag, year: init.year + 1 })}</div>
            <label className="inline small" style={{ gap: 8 }}>
              <input type="checkbox" checked={copyOpen} onChange={(e) => setCopyOpen(e.target.checked)} />
              {t("inits.carry_copy", { n: jalons.filter((j) => j.status !== "done").length })}
            </label>
          </div>
        )}
        {mode === "delete" && (
          <div className="small">{jalons.length ? t("inits.delete_has_jalons") : t("init.confirm_del")}</div>
        )}
      </div>
    </Modal>
  );
}

/** Create or edit an initiative: tag (short, unique in the tribe and the year),
 *  title, description. An existing `id` means PUT, otherwise POST. */
export function InitiativeEditor({ init, tribeId, onClose, onSaved }: {
  init: Partial<Initiative>; tribeId: number; onClose: () => void; onSaved: () => void;
}) {
  const { t } = useI18n();
  const [f, setF] = useState<Partial<Initiative>>(init);
  const [err, setErr] = useState<string | null>(null);
  const set = (k: keyof Initiative, v: string) => setF((p) => ({ ...p, [k]: v }));
  const ok = !!f.tag?.trim() && !!f.title?.trim();
  const dirty = (f.tag ?? "") !== (init.tag ?? "") || (f.title ?? "") !== (init.title ?? "")
    || (f.description ?? "") !== (init.description ?? "");

  async function save() {
    if (!ok) return;
    setErr(null);
    const body = { tag: f.tag!.trim(), title: f.title!.trim(), description: f.description?.trim() || null };
    try {
      if (f.id) await api.put(`/api/initiatives/${f.id}`, body);
      else await api.post("/api/initiatives", { ...body, tribe_id: f.tribe_id ?? tribeId, year: f.year });
      onSaved();
    } catch (e) { setErr(e instanceof Error && e.message ? e.message : t("common.error")); }
  }

  return (
    <Modal width={560} title={f.id ? t("init.edit") : t("init.new")} onClose={onClose} dirty={dirty}
      footer={<><button className="btn-secondary" onClick={onClose}>{t("action.cancel")}</button>
        <button onClick={save} disabled={!ok}>{t("action.save")}</button></>}>
      <div className="stack" style={{ gap: 14 }}>
        {err && <ErrorBanner message={err} />}
        <div className="stack" style={{ gap: 4 }}>
          <label className="field-label">{t("inits.h_tag")} *</label>
          <input value={f.tag ?? ""} maxLength={40} placeholder={t("inits.tag_ph")} onChange={(e) => set("tag", e.target.value)} />
          <div className="small muted">{t("inits.tag_hint")}</div>
        </div>
        <div className="stack" style={{ gap: 4 }}>
          <label className="field-label">{t("init.title")} *</label>
          <input value={f.title ?? ""} maxLength={300} placeholder={t("init.title_ph")} onChange={(e) => set("title", e.target.value)} />
        </div>
        <div className="stack" style={{ gap: 4 }}>
          <label className="field-label">{t("inits.h_description")}</label>
          <textarea rows={3} value={f.description ?? ""} onChange={(e) => set("description", e.target.value)} />
        </div>
      </div>
    </Modal>
  );
}

/** The initiatives list as an HTML preview (in-app window) or a PPTX download,
 *  with the page's year and tribe. */
function ExportModal({ qs, onClose }: { qs: string; onClose: () => void }) {
  const { t } = useI18n();
  return (
    <Modal width={460} title={t("init.export_title")} onClose={onClose}
      footer={
        <div className="inline" style={{ gap: 8 }}>
          <button className="btn-secondary" onClick={onClose}>{t("action.close")}</button>
          <HtmlPreviewButton url={`/api/initiatives/report.html${qs}`} title={t("init.export_title")} label="HTML" className="btn btn-secondary" />
          <a className="btn" href={`/api/initiatives/report.pptx${qs}`} download onClick={onClose}>PPTX</a>
        </div>
      }>
      <div className="small muted">{t("init.export_hint")}</div>
    </Modal>
  );
}
