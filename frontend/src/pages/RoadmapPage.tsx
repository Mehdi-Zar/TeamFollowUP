/**
 * RoadmapPage - the organisation-wide roadmap matrix (read-only).
 *
 * Renders every squad's milestones (jalons) as a year grid, squads grouped by
 * tribe in rows. Two scales: the four quarters in columns (default, readable),
 * each jalon prefixed by its month when it has one; or the year cut in 12 months,
 * where a jalon with a month sits in that month and one without sits on a band
 * across its quarter. The screen is the internal technical roadmap: technical jalons first,
 * the nature filter shows the functional ones too.
 * It is the on-screen twin of the roadmap export (HTML/PPTX). Admins get a tribe
 * filter; all users get a free-text squad search and the roadmap-domain exports.
 */
import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useI18n } from "../i18n";
import { useAuth } from "../auth";
import { JalonNature, JalonWait, RoadmapCellItem, RoadmapMatrix, Tribe } from "../types";
import { Chip, Dot, Spinner, ErrorBanner, EmptyState } from "../components/ui";
import { Rag, RoadmapStatus } from "../types";

const statusRag = (s: RoadmapStatus): Rag | "grey" =>
  s === "blocked" ? "red" : s === "at_risk" ? "amber" : s === "not_started" ? "grey" : "green";
import { useSetPageChrome } from "../components/pageChrome";
import { ListControls, ListSearch, SortSpec, applyListView, useListView } from "../components/listView";
import ExportMenu from "../components/ExportMenu";
import GearIcon from "../components/GearIcon";
import { useConfig } from "../config";

const QS = [1, 2, 3, 4];
/** The three months (1..12) of a quarter. */
const monthsOf = (q: number) => [q * 3 - 2, q * 3 - 1, q * 3];

/** Group milestones by their initiative's tag (docs/41: one lane per tag),
 *  preserving first-seen order. Mirrors the export grouping. */
function groupByTag(items: RoadmapCellItem[]): [string, RoadmapCellItem[]][] {
  const order: string[] = [];
  const map = new Map<string, RoadmapCellItem[]>();
  for (const it of items) {
    const key = (it.initiative_tag ?? "").trim();
    if (!map.has(key)) { map.set(key, []); order.push(key); }
    map.get(key)!.push(it);
  }
  return order.map((k) => [k, map.get(k)!]);
}

/** "Q3 27" or "Mars 27": where a jalon waited on falls. */
function when(w: { year: number; quarter: number; month?: number | null }, months: string[]) {
  const yy = String(w.year).slice(2);
  return w.month ? `${months[w.month - 1]} ${yy}` : `Q${w.quarter} ${yy}`;
}

/** Milestone line: its status (dot + label for screen readers), the title, the
 *  EA/GA stage coloured, the gear of a technical jalon, and what it waits on. */
function JalonLine({ it, state, onPick, months, monthTag }: {
  it: RoadmapCellItem; state: "" | "on" | "dim"; onPick: () => void; months: string[];
  /** Quarter view: the jalon's month, written before its title. */
  monthTag?: string;
}) {
  const { roadmap, t } = useI18n();
  const nat = it.nature === "tech" ? t("jalon.nature_tech_tip", { def: t("jalon.nature_tech_hint") })
    : it.nature === "func" ? t("jalon.nature_func_tip", { def: t("jalon.nature_func_hint") }) : t("jalon.nature_none");
  const waits: JalonWait[] = it.waits ?? [];
  return (
    <div className={`rmv-j${it.nature === "tech" ? " rmv-tech" : ""}${state ? ` rmv-${state}` : ""}`}
         title={[roadmap(it.status), nat, it.dependency].filter(Boolean).join(" | ")}>
      <button type="button" className="rmv-jbtn" onClick={onPick} aria-pressed={state === "on"}>
        <Dot status={statusRag(it.status)} />{" "}
        {monthTag && <span className="rmv-mtag">{monthTag}</span>}
        {it.nature === "tech" && <><GearIcon title={nat} />{" "}</>}
        {it.title}
        {it.stage && (
          <> (<span className={it.stage === "EA" ? "rmv-ea" : "rmv-ga"}>{it.stage}</span>)</>
        )}
        {!it.nature && <span className="rmv-nat"> ({nat})</span>}
      </button>
      {waits.length > 0 && (
        <span className={`rmv-wait${waits.some((w) => w.late) ? " late" : ""}`}>
          {t("jalon.waits")} : {waits.map((w) => `${w.title} (${w.squad}, ${when(w, months)})`).join(", ")}
          {waits.some((w) => w.late) && <>, {t("roadmap.late_dep")}</>}
        </span>
      )}
    </div>
  );
}

/** On-screen global roadmap: quarters in columns, squads (grouped by tribe) in
 *  rows, milestones in the cells - the in-app counterpart of the roadmap export. */
export default function RoadmapPage() {
  const { t, lang } = useI18n();
  const { effectiveRole } = useAuth();
  const isAdmin = effectiveRole === "admin";
  const [data, setData] = useState<RoadmapMatrix | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tribes, setTribes] = useState<Tribe[]>([]);
  const [tribeId, setTribeId] = useState<string>("");
  // The roadmap of a year, chosen here like on every other screen (it had none).
  // The year lives in the URL (?year=): back from a squad page, the same year.
  const { default_year } = useConfig();
  const [params, setParams] = useSearchParams();
  const year = Number(params.get("year")) || default_year;
  const setYear = (y: number) => {
    const p = new URLSearchParams(params);
    p.set("year", String(y));
    setParams(p, { replace: true });
  };
  // Quarters (the readable default) or months (the year cut in 12): in the URL
  // like the year, so a link or a back keeps it.
  const scale: "q" | "m" = params.get("vue") === "mois" ? "m" : "q";
  const setScale = (v: "q" | "m") => {
    const p = new URLSearchParams(params);
    if (v === "m") p.set("vue", "mois"); else p.delete("vue");
    setParams(p, { replace: true });
  };
  const view = useListView("roadmap", "tribe");
  // Les squads retenues. Vide = toutes: c'est l'etat de depart, et l'ecran le dit
  // plutot que de laisser croire qu'aucune n'est choisie.
  const [picked, setPicked] = useState<Set<number>>(new Set());
  // docs/42: which jalons are shown (all, functional, technical), and the jalon
  // clicked, whose links light up.
  // The roadmap is the internal technical one: technical jalons first.
  const [nature, setNature] = useState<"" | JalonNature>("tech");
  const [focus, setFocus] = useState<number | null>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setFocus(null); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => { setFocus(null); }, [year, tribeId]);

  // Load (or reload) the matrix; scoped to a tribe when the admin filter is set.
  useEffect(() => {
    setData(null);
    setError(null);
    // Two years clicked in a row: only the last answer is shown (the heavy
    // matrix of the first could arrive after and sit under the wrong year).
    let alive = true;
    api.get<RoadmapMatrix>(`/api/roadmap/matrix?year=${year}${tribeId ? `&tribe_id=${tribeId}` : ""}`)
      .then((d) => { if (alive) setData(d); }).catch((e) => { if (alive) setError(e.message); });
    return () => { alive = false; };
  }, [tribeId, year]);
  // The squads picked belong to the tribe they were picked in: kept across a
  // tribe change, the button said "3 squads" over an empty matrix.
  useEffect(() => { setPicked(new Set()); }, [tribeId]);
  // Tribe list only needed to populate the admin-only tribe filter.
  useEffect(() => {
    if (isAdmin) api.get<Tribe[]>("/api/tribes").then(setTribes).catch(() => {});
  }, [isAdmin]);

  // Par tribu d'abord, qui est l'ordre de lecture de la matrice; puis par nom, et
  // par avancement quand on cherche qui decroche.
  const sorts: SortSpec<{ squad_id: number; name: string; annual_pct: number }>[] = useMemo(() => {
    const tribeOf = new Map<number, string>();
    for (const tb of data?.tribes ?? []) for (const s of tb.squads) tribeOf.set(s.squad_id, tb.tribe_name);
    return [
      { key: "tribe", label: t("roadmap.sort_tribe"),
        cmp: (a, b) => (tribeOf.get(a.squad_id) ?? "").localeCompare(tribeOf.get(b.squad_id) ?? "")
                       || a.name.localeCompare(b.name) },
      { key: "name", label: t("roadmap.sort_name"), cmp: (a, b) => a.name.localeCompare(b.name) },
      { key: "progress", label: t("roadmap.sort_progress"),
        cmp: (a, b) => a.annual_pct - b.annual_pct || a.name.localeCompare(b.name) },
    ];
  }, [data, t]);

  useSetPageChrome({
    actions: (
      <div className="inline" style={{ gap: 10, flexWrap: "wrap" }}>
        {isAdmin && (
          <select className="w-auto" value={tribeId} onChange={(e) => setTribeId(e.target.value)} aria-label={t("roadmap.all_tribes")}>
            <option value="">{t("roadmap.all_tribes")}</option>
            {tribes.map((tr) => <option key={tr.id} value={tr.id}>{tr.name}</option>)}
          </select>
        )}
        <div className="seg" role="group" aria-label={t("roadmap.scale")}>
          {(["q", "m"] as const).map((v) => (
            <button key={v} className={v === scale ? "active" : ""} aria-pressed={v === scale} onClick={() => setScale(v)}>
              {t(v === "q" ? "roadmap.scale_q" : "roadmap.scale_m")}
            </button>
          ))}
        </div>
        <div className="seg">
          {[year - 1, year, year + 1].map((y) => (
            <button key={y} className={y === year ? "active" : ""} aria-pressed={y === year} onClick={() => setYear(y)}>{y}</button>
          ))}
        </div>
        {/* Roadmap tab: only roadmap-domain exports. The weekly report (a dashboard
            artifact) and its subscription belong on the Dashboard, not here. */}
        <ExportMenu docs={["roadmap", "dependencies"]} year={year} />
      </div>
    ),
  }, [isAdmin, tribes, tribeId, year, scale, t]);

  if (error) return <ErrorBanner message={error} />;
  if (!data) return <Spinner />;

  const all = data.tribes.flatMap((tb) => tb.squads);
  // Recherche, tri et choix de squads: on garde ce qui passe, puis on laisse
  // tomber les tribus videes, qui n'ont plus rien a montrer.
  const kept = applyListView(
    picked.size ? all.filter((s) => picked.has(s.squad_id)) : all,
    view, sorts, (s, q) => s.name.toLowerCase().includes(q));
  const keptIds = new Set(kept.map((s) => s.squad_id));
  const order = new Map(kept.map((s, i) => [s.squad_id, i]));
  const blocks = data.tribes
    .map((tb) => ({
      ...tb,
      squads: tb.squads.filter((s) => keptIds.has(s.squad_id))
                       .sort((a, b) => order.get(a.squad_id)! - order.get(b.squad_id)!),
    }))
    .filter((tb) => tb.squads.length > 0);
  const total = kept.length;
  // The jalons linked to the one clicked: what it waits on, and what waits on it.
  const linked = new Set<number>();
  if (focus != null) {
    linked.add(focus);
    for (const s of all) for (const qd of s.quarters) for (const it of qd.items) {
      if (it.id === focus) (it.waits ?? []).forEach((w) => linked.add(w.id));
      if (it.id != null && (it.waits ?? []).some((w) => w.id === focus)) linked.add(it.id);
    }
  }
  const stateOf = (it: RoadmapCellItem): "" | "on" | "dim" =>
    focus == null ? "" : it.id != null && linked.has(it.id) ? "on" : "dim";
  const shown = (it: RoadmapCellItem) => !nature || it.nature === nature;
  const months = Array.from({ length: 12 }, (_, i) =>
    new Date(2000, i, 1).toLocaleDateString(lang === "en" ? "en-GB" : "fr-FR", { month: "short" }).replace(".", ""));

  return (
    <div className="stack" style={{ gap: 14 }}>
      <div className="small muted">{t("roadmap.subtitle", { year: data.year })}</div>

      <div className="card" style={{ padding: 14 }}>
        <div className="row" style={{ gap: 12, alignItems: "flex-end", flexWrap: "wrap" }}>
          <ListSearch view={view} id="roadmap-search" />
        </div>
      </div>

      <ListControls view={view} sorts={sorts} views={false}
        extraTouched={picked.size > 0} onResetExtra={() => setPicked(new Set())}
        left={
          <div className="inline small muted" style={{ gap: 16, flexWrap: "wrap" }}>
            <span className="strong">{t("dash.legend")}</span>
            <span className="inline"><b className="rmv-ea">EA</b> {t("jalon.stage_ea")}</span>
            <span className="inline"><b className="rmv-ga">GA</b> {t("jalon.stage_ga")}</span>
            <span className="inline" title={t("jalon.nature_tech_hint")}><span className="rmv-tech"><GearIcon /></span> {t("jalon.nature_tech")}</span>
            <span className="inline" style={{ gap: 6 }}>
              <label htmlFor="rmv-nature" className="strong" style={{ margin: 0 }}>{t("roadmap.nature_filter")}</label>
              <select id="rmv-nature" className="w-auto" value={nature}
                      onChange={(e) => setNature(e.target.value as "" | JalonNature)}>
                <option value="">{t("roadmap.nature_all")}</option>
                <option value="func" title={t("jalon.nature_func_hint")}>{t("jalon.nature_func")}</option>
                <option value="tech" title={t("jalon.nature_tech_hint")}>{t("jalon.nature_tech")}</option>
              </select>
            </span>
            <span>{t("roadmap.links_hint")}</span>
          </div>
        }
        right={<SquadPicker all={all} picked={picked} onChange={setPicked} t={t} />} />

      {total === 0 ? (
        <EmptyState message={t("roadmap.empty")} />
      ) : (
        <div className="card" style={{ padding: 8 }}>
          <table className={`rmv rmv-fit${scale === "m" ? " rmv-year" : ""}`}>
            <colgroup>
              <col className="rmv-col-row" />
              {scale === "m" ? QS.flatMap(monthsOf).map((m) => <col key={m} />) : QS.map((qn) => <col key={qn} />)}
            </colgroup>
            <thead>
              <tr>
                <th className="rmv-corner" rowSpan={scale === "m" ? 2 : 1} />
                {QS.map((qn) => <th key={qn} className="rmv-q" colSpan={scale === "m" ? 3 : 1}>Q{qn} {data.year}</th>)}
              </tr>
              {scale === "m" && (
                <tr>
                  {QS.flatMap(monthsOf).map((m) => <th key={m} className="rmv-m">{months[m - 1]}</th>)}
                </tr>
              )}
            </thead>
            <tbody>
              {blocks.map((tb) => (
                <Fragment key={tb.tribe_id ?? tb.tribe_name}>
                  <tr><td className="rmv-tribe" colSpan={scale === "m" ? 13 : 5}>{tb.tribe_name}</td></tr>
                  {tb.squads.map((s) => (
                    <tr key={s.squad_id}>
                      <th className="rmv-row">
                        <Link to={`/squads/${s.squad_id}?year=${year}`}>{s.name}</Link>
                        <div className="rmv-pct">{s.annual_pct}%</div>
                      </th>
                      {QS.map((qn) => {
                        const items = (s.quarters.find((qd) => qd.q === qn)?.items ?? []).filter(shown);
                        const own = monthsOf(qn);
                        // A month outside its quarter (old data) goes on the band:
                        // never shown in a month the jalon does not claim.
                        const band = items.filter((it) => !it.month || !own.includes(it.month));
                        const lines = (list: RoadmapCellItem[], withMonth = false) => groupByTag(list).map(([theme, group], gi) => (
                          <div key={gi} className="rmv-group">
                            {theme && <div className="rmv-theme">{theme}</div>}
                            {group.map((it, i) => (
                              <JalonLine key={it.id ?? i} it={it} state={stateOf(it)} months={months}
                                         monthTag={withMonth && it.month ? months[it.month - 1] : undefined}
                                         onPick={() => setFocus((f) => (f === it.id || it.id == null ? null : it.id))} />
                            ))}
                          </div>
                        ));
                        if (scale === "q") {
                          // One cell per quarter, as before; a jalon that names its
                          // month says it first, sorted by month (no month last).
                          const byMonth = [...items].sort((a, b) => (a.month ?? 13) - (b.month ?? 13));
                          return (
                            <td key={qn} className="rmv-cell">
                              {items.length === 0 ? <span className="muted small">-</span> : lines(byMonth, true)}
                            </td>
                          );
                        }
                        // Month boxes only when a jalon names its month, or to keep
                        // the grid of an empty quarter: a row of empty boxes under
                        // a band says nothing.
                        const dated = band.length < items.length;
                        return (
                          <td key={qn} className="rmv-qcell" colSpan={3}>
                            {band.length > 0 && (
                              <div className="rmv-band" title={t("roadmap.no_month_tip")}>
                                {dated && <div className="rmv-band-h">{t("roadmap.no_month")}</div>}
                                {lines(band)}
                              </div>
                            )}
                            {(dated || band.length === 0) && <div className="rmv-months">
                              {own.map((m) => {
                                const inMonth = items.filter((it) => it.month === m);
                                return (
                                  <div key={m} className="rmv-mcell" aria-label={months[m - 1]}>
                                    {lines(inMonth)}
                                  </div>
                                );
                              })}
                            </div>}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}


/**
 * Choisir les squads affichees dans la matrice.
 *
 * Rien de coche veut dire « toutes », et le bouton le dit: laisser croire qu'aucune
 * n'est choisie alors que la matrice est pleine serait faux. Le panneau se ferme
 * en cliquant a cote, comme les autres menus de l'application.
 */
function SquadPicker({ all, picked, onChange, t }: {
  all: { squad_id: number; name: string }[];
  picked: Set<number>;
  onChange: (s: Set<number>) => void;
  t: (k: string, v?: any) => string;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    function onDoc(e: MouseEvent) {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onDoc);
    return () => document.removeEventListener("mousedown", onDoc);
  }, []);

  const toggle = (id: number) => {
    const next = new Set(picked);
    if (next.has(id)) next.delete(id); else next.add(id);
    onChange(next);
  };

  return (
    <div ref={box} style={{ position: "relative", display: "inline-block" }}>
      <button className="btn-secondary btn-sm" onClick={() => setOpen((o) => !o)}>
        {picked.size ? t("roadmap.squads_n", { n: picked.size }) : t("roadmap.squads_all")} ▾
      </button>
      {open && (
        <div className="card menu-pop" style={{ position: "absolute", right: 0, top: 38, zIndex: 60, minWidth: 240 }}>
          <div className="between" style={{ marginBottom: 8 }}>
            <span className="small muted">{t("roadmap.squads_pick")}</span>
            {picked.size > 0 && (
              <button className="btn-ghost btn-sm" onClick={() => onChange(new Set())}>
                {t("roadmap.squads_all")}
              </button>
            )}
          </div>
          <div className="chips" style={{ maxHeight: 320, overflowY: "auto" }}>
            {all.map((s) => (
              <Chip key={s.squad_id} on={picked.has(s.squad_id)} onToggle={() => toggle(s.squad_id)}>{s.name}</Chip>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
