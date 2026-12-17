/**
 * EntryPage - the reporting screen where a squad's data is entered/updated.
 *
 * Lets a user pick a squad + year and edit its quarterly roadmap (milestones),
 * KPIs, key messages and mood, then "submit" a snapshot of the
 * current state. Which squads appear depends on the role: admins / tribe leaders
 * (and preview mode) see all squads; a squad leader only sees the squads they
 * lead. Write access is decided per squad by `canEditSquad`.
 *
 * Chaque jalon appartient a une initiative de la tribe pour son annee: on la
 * choisit dans la fenetre du jalon, ou on la cree a la volee (tag et intitule)
 * quand le sujet n'existe pas encore. Les OTD sont confidentiels et ne vivent que
 * dans leur propre menu: rien ici n'en parle (docs/41).
 *
 * L'ecran est un parcours: une etape a la fois, une barre qui dit ou l'on en est
 * et ce qui reste, et un bandeau qui rappelle quelle squad et quelle semaine on
 * remplit. Les etapes sont construites a partir des services actifs, chacune
 * derriere son drapeau de module comme avant.
 */
import { createPortal } from "react-dom";
import { Fragment, ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api, errorText, reportSaveError } from "../api";
import { useAuth } from "../auth";
import { useI18n } from "../i18n";
import { useConfig, useModule } from "../config";
import { Dependency, Initiative, JalonRef, Kpi, Member, RoadmapItem, Squad, SquadDetail, Tribe, Trend, Role } from "../types";
import { Dot, Spinner, ErrorBanner, EmptyState, Modal, SectionCard as Card, StageBadge, Toggle } from "../components/ui";
import TeamMood, { moodAge, WEEKLY_STALE_DAYS } from "../components/TeamMood";
import KeyMessagesPanel from "../components/KeyMessagesPanel";
import PickOrType from "../components/PickOrType";
import { StepLayout } from "../components/StepLayout";
import GearIcon from "../components/GearIcon";
import { usePeople } from "../components/usePeople";
import { canEditSquad, contributesTo, leadsSquad } from "../perms";
import { useSetPageChrome } from "../components/pageChrome";
import { roadmapRag } from "../labels";
import { SortSpec, useListView } from "../components/listView";
import { BudgetPanel } from "./SquadDetailPage";


/**
 * Reporting root. Owns the squad/year selection, loads the selected SquadDetail,
 * and orchestrates the section editors plus the submit-snapshot flow. Read-only
 * when the viewer cannot write to the squad.
 */
export default function EntryPage() {
  const { user, effectiveRole } = useAuth();
  // The team is set up in My squads: the link only for whoever may open it (a
  // contributor does the reporting, not the team).
  const { t, roadmap, trend, freshness, formatDate } = useI18n();
  const { default_year } = useConfig();
  const moduleOn = useModule();
  const roadmapOn = moduleOn("squad_content", "roadmap");
  const kpisOn = moduleOn("squad_content", "kpis");
  const role = (effectiveRole ?? "member") as Role;
  const [squads, setSquads] = useState<Squad[]>([]);
  const [tribes, setTribes] = useState<Tribe[]>([]);
  const [squadId, setSquadId] = useState<number | null>(null);
  const [params] = useSearchParams();
  const navigate = useNavigate();
  // A link that names the year (?year=, from the squad page) wins over the default.
  const askedYear = Number(params.get("year")) || null;
  const [year, setYear] = useState<number>(askedYear ?? default_year);
  const [yearTouched, setYearTouched] = useState(askedYear !== null);
  useEffect(() => { if (!yearTouched) setYear(default_year); }, [default_year]);
  const [squad, setSquad] = useState<SquadDetail | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [recapError, setRecapError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [recap, setRecap] = useState(false);
  // L'etape courante. On repart de la premiere en changeant de squad ou d'annee:
  // rester au milieu d'un parcours qui n'est plus le meme desoriente plus qu'il
  // ne fait gagner du temps.
  const [step, setStep] = useState(0);
  useEffect(() => { setStep(0); }, [squadId, year]);

  // Squad picker scope: leaders/admins (and preview mode) can report on any
  // squad; a squad leader is limited to the squads they lead, as leader OR as
  // co-leader. Forgetting the second half would grant the right server-side and
  // hide the squad from the only screen that uses it.
  // The preview shows what the simulated person sees: no extra squads.
  const canPickAll = role === "admin" || role === "tribe_leader";
  // Leading it, or being named its contributor: both do the squad's reporting.
  const leads = (s: Squad) => s.leader_user_id === user?.id || (s.co_leader_user_ids ?? []).includes(user?.id ?? -1)
    || contributesTo(user?.id, s);
  const editable = useMemo(() => (canPickAll ? squads : squads.filter(leads)), [squads, user, canPickAll]);

  useEffect(() => {
    api.get<Squad[]>("/api/squads").then(setSquads).catch((e) => setError(e.message));
    api.get<Tribe[]>("/api/tribes").then(setTribes).catch(() => {});
  }, []);
  useEffect(() => {
    // Open on the squad one leads: a squad leader lands on their own squad, and so
    // does a tribe leader or admin who also leads one.
    // A link "update in the reporting" names the squad (?squad=): open that one.
    if (editable.length && squadId === null) {
      const asked = Number(params.get("squad"));
      const target = editable.find((s) => s.id === asked) ?? editable.find(leads) ?? editable[0];
      setSquadId(target.id);
    }
  }, [editable, squadId]);

  // The latest request wins: switching squad or year quickly used to let an older
  // answer land last, showing squad A under squad B's name.
  const reqRef = useRef(0);
  // Whether the squad and year on screen have loaded once. Read from a ref, not
  // from `squad`: the first load after a switch runs in a closure that still holds
  // the previous squad, and its failure then went to the banner of a page that
  // was never shown, leaving the spinner turning forever.
  const loadedRef = useRef(false);
  async function reload() {
    if (squadId === null) return;
    const n = ++reqRef.current;
    try {
      const d = await api.get<SquadDetail>(`/api/squads/${squadId}?year=${year}`);
      if (n === reqRef.current) { loadedRef.current = true; setSquad(d); setActionError(null); }
    } catch (e) {
      if (n !== reqRef.current) return;
      // Without the catch a 403/404 left the spinner turning forever. Once the page
      // is up, a failed refresh is a banner, not the whole screen.
      if (loadedRef.current) setActionError(errorText(e)); else setError(errorText(e));
    }
  }
  useEffect(() => {
    loadedRef.current = false;
    setSquad(null);
    // Another squad or year gets its own chance: the failure of the previous one
    // no longer hides the page.
    setError(null);
    if (squadId !== null) reload();
  }, [squadId, year]);

  // What changed since the squad's last submission of this year, step by step
  // (GET .../snapshots/pending): it drives each step's state and the badge.
  const [pending, setPending] = useState<Pending | null>(null);
  useEffect(() => {
    if (squadId === null) return;
    let alive = true;  // the answer of another squad or year is dropped
    api.get<Pending>(`/api/squads/${squadId}/snapshots/pending?year=${year}`)
      .then((p) => { if (alive) setPending(p); }).catch(() => { if (alive) setPending(null); });
    return () => { alive = false; };
  }, [squadId, year, squad]);

  async function confirmSubmit() {
    if (squadId === null) return;
    setRecapError(null);
    try {
      await api.post(`/api/squads/${squadId}/snapshots`, { year });
      setRecap(false);
      // Leave the form: staying on it looked as if nothing had happened. The squad
      // page says it was received and holds the new snapshot in its history.
      navigate(`/squads/${squadId}?year=${year}`, { state: { submitted: true } });
    } catch (e) {
      // Said in the recap window, which stays open to retry.
      setRecapError(errorText(e));
    }
  }

  // Per-squad write permission (drives read-only banner + disabled submit).
  const contributes = squad ? contributesTo(user?.id, squad) : false;
  const writeAllowed = squad ? canEditSquad(role, user?.id, squad) || contributes : false;
  // Les jalons et les messages cles appartiennent a qui dirige la squad,
  // co-leaders compris, et pas au tribe leader qui passe par cet ecran en apercu.
  // Meme regle que le serveur (assert_leads_squad), pour qu'aucun bouton ne
  // finisse en 403.
  // A contributor does the reporting as well (deps.reports_for_squad).
  const ownsSquad = squad ? leadsSquad(role, user?.id, squad) || contributes : false;

  useSetPageChrome(
    editable.length
      ? {
          actions: (
            <>
              {/* A choice only when there is one to make: with a single squad (the
                  usual squad leader) its name stands where the picker was. */}
              {editable.length > 1 ? (
                <select className="w-auto" aria-label={t("entry.pick_squad")} value={squadId ?? ""} onChange={(e) => setSquadId(Number(e.target.value))}>
                  {editable.map((s) => (
                    <option key={s.id} value={s.id}>{s.name}</option>
                  ))}
                </select>
              ) : (
                <span className="strong">{editable[0].name}</span>
              )}
              <div className="seg">
                {[year - 1, year, year + 1].map((y) => (
                  <button key={y} className={y === year ? "active" : ""} aria-pressed={y === year} onClick={() => { setYear(y); setYearTouched(true); }}>{y}</button>
                ))}
              </div>
            </>
          ),
        }
      : {},
    [editable, squadId, year, t]
  );

  if (error) return <ErrorBanner message={error} />;
  if (editable.length === 0) return <EmptyState message={t("entry.no_squad")} />;

  // Les etapes, construites a partir des services actifs: une etape vide apprend
  // a traverser les etapes. `done` n'est pas une condition de passage, c'est un
  // etat: rien n'empeche de sauter une etape, on veut seulement qu'elle le dise.
  // Pas d'etape pour les initiatives: on les choisit (ou on en cree une) dans la
  // fenetre de chaque jalon, et le tribe leader les range dans l'onglet
  // Initiatives du tableau de bord. L'OTD n'est pas ici: il a son menu (docs/41).
  // A step's state says what the squad has to do now: fill it (never submitted),
  // or submit what changed since the last submission. A mood from March no
  // longer ticks this week's step.
  const submitted = !!pending?.last;
  // Submitted, nothing changed since, but long enough ago that the dashboard
  // shows the squad as stale: the page asks for a confirmation too, instead of
  // saying "up to date" while the dashboard says the opposite.
  const staleConfirm = submitted && !pending?.any && !!squad?.freshness?.is_stale;
  const stateOf = (hasContent: boolean, section: PendingSection, optional = false): StepState => {
    if (submitted) return pending!.changed[section] ? "changed" : hasContent ? "unchanged" : optional ? "optional" : "todo";
    return hasContent ? "done" : optional ? "optional" : "todo";
  };
  // The squad's own leadership submits; a tribe leader reading this screen
  // corrects what the server lets them, but does not submit for the squad.
  const maySubmit = writeAllowed && ownsSquad;
  const steps: Step[] = squad ? [
    ...(roadmapOn ? [{
      key: "jalons",
      state: stateOf(squad.roadmap_items.length > 0, "roadmap"),
      // Milestones and key messages belong to the squad's own leadership: the
      // server refuses the tribe leader (assert_leads_squad), so does the screen.
      // The "not concerned" box of a quarter without jalons lives here too: it is
      // all that remains of the former progress step (docs/41).
      node: <RoadmapEditor squad={squad} year={year} onChange={reload} readonly={!ownsSquad}
                           naOn naReadonly={!writeAllowed}
                           t={t} roadmap={roadmap} squads={squads} tribes={tribes} />,
    }] : []),
    ...(kpisOn && squad.kpis_enabled ? [{
      key: "kpis",
      state: stateOf(squad.kpis.length > 0, "kpis"),
      node: <KpisEditor squad={squad} onChange={reload} readonly={!writeAllowed} t={t} trend={trend} />,
    }] : []),
    {
      key: "km",
      state: stateOf(squad.key_messages.length > 0, "key_messages"),
      node: <KeyMessagesPanel squad={squad} canEdit={ownsSquad} onChange={reload} />,
    },
    {
      key: "mood",
      // A mood from another week no longer answers this week's question.
      state: squad.mood && (moodAge(squad.mood_at) ?? 0) > WEEKLY_STALE_DAYS
        ? "refresh" as StepState : stateOf(!!squad.mood, "mood"),
      node: (
        <div className="step-center">
          <TeamMood squadId={squad.id} mood={squad.mood as any} moodAt={squad.mood_at}
                    comment={squad.mood_comment} canEdit={writeAllowed} onChange={reload} big />
        </div>
      ),
    },
    // Le budget se renseigne avec le reste du reporting: le consomme et
    // l'atterrissage de la squad, par sa direction (leader, co-leaders), jamais
    // par ses contributeurs, a qui le serveur ne l'envoie pas. L'enveloppe reste
    // au tribe leader (le serveur ignore un total envoye par quelqu'un d'autre).
    ...(squad.budget_enabled && squad.budget ? [{
      key: "budget",
      state: (squad.budget.spent != null || squad.budget.forecast != null ? "done" : "todo") as StepState,
      node: <BudgetPanel squad={squad} canEdit={canEditSquad(role, user?.id, squad)} onChange={reload}
                         canToggle={role === "admin" || role === "tribe_leader"} />,
    }] : []),
    {
      key: "submit",
      state: (pending?.any || staleConfirm ? "tosubmit" : submitted ? "uptodate" : "todo") as StepState,
      node: (
        <div className="step-center stack" style={{ gap: 14, alignItems: "center" }}>
          <SubmitChecklist squad={squad} t={t} flags={{ roadmapOn, kpisOn }} />
          <button className="btn" disabled={!maySubmit} onClick={() => setRecap(true)}>
            {t("action.submit")}
          </button>
          {!ownsSquad && writeAllowed && <div className="small muted">{t("entry.submit_owner_only")}</div>}
        </div>
      ),
    },
  ] : [];

  const at = Math.min(step, Math.max(0, steps.length - 1));
  const current = steps[at];

  return (
    <div className="stack" style={{ gap: 18 }}>
      {/* Quel reporting, pour qui: avant tout le reste, parce que savoir ou l'on
          est vient avant savoir quoi faire. */}
      {squad && <ReportingHeader squad={squad} t={t} formatDate={formatDate} freshness={freshness} />}

      {actionError && <ErrorBanner message={actionError} />}

      {!squad ? (
        <Spinner />
      ) : (
        <>
          {!writeAllowed && <div className="banner" style={{ background: "var(--ice-soft)" }}>{t("entry.readonly")}</div>}
          {writeAllowed && !ownsSquad && (
            <div className="banner" style={{ background: "var(--ice-soft)" }}>{t("entry.not_owner")}</div>
          )}
          {pending && (pending.last ? pending.any || staleConfirm : maySubmit) && at !== steps.length - 1 && (
            <div className="banner between" style={{ alignItems: "center", gap: 10 }}>
              <span className="small">
                {pending.last
                  ? pending.any
                    ? t("entry.unsubmitted", { date: formatDate(pending.last.submitted_at) })
                    : t("entry.confirm_stale", { date: formatDate(pending.last.submitted_at) })
                  : t("entry.never_submitted", { year })}
              </span>
              <button className="btn-secondary btn-sm" onClick={() => setStep(steps.length - 1)}>{t("entry.go_submit")}</button>
            </div>
          )}

          {/* La barre d'etapes: ce qui reste a faire, et par ou passer. Elle a
              remplace la bande decorative qui annoncait la meme demarche sans
              permettre de la suivre. */}
          <StepRail steps={steps} at={at} onGo={setStep} t={t} />

          <div className="step-panel stack" style={{ gap: 16 }}>
            <div>
              {/* Le meme rang qu'en tete de la barre: on doit pouvoir dire ou
                  l'on est sans remonter les yeux. */}
              <h2 style={{ margin: 0 }}>
                <span className="step-panel-num">{at + 1}</span>
                {t(`entry.step.${current.key}_t`)}
              </h2>
              <div className="small muted">{t(`entry.step.${current.key}_d`)}</div>
            </div>
            {current.node}
          </div>

          <div className="between" style={{ flexWrap: "wrap", gap: 10 }}>
            <button className="btn-secondary btn-sm" disabled={at === 0}
                    onClick={() => setStep(at - 1)}>‹ {t("common.prev")}</button>
            <span className="small muted">{t("entry.step_of", { n: at + 1, total: steps.length })}</span>
            {/* The last step ends on its own Submit button: no "next" after it. */}
            {at < steps.length - 1
              ? <button className="btn-sm" onClick={() => setStep(at + 1)}>{t("common.next")} ›</button>
              : <span />}
          </div>
        </>
      )}

      {recap && squad && <SubmitRecap squad={squad} year={year} pending={pending} formatDate={formatDate}
                                      flags={{ roadmapOn, kpisOn }}
                                      error={recapError}
                                      onConfirm={confirmSubmit} onCancel={() => { setRecap(false); setRecapError(null); }} t={t} />}
    </div>
  );
}


/** The state of a step, against the squad's last submission of the year. */
type StepState = "todo" | "done" | "optional" | "changed" | "unchanged" | "tosubmit" | "uptodate" | "refresh";
type PendingSection = "roadmap" | "key_messages" | "mood" | "kpis" | "progress";
/** GET /api/squads/{id}/snapshots/pending */
type Pending = {
  last: { cycle_label: string; submitted_at: string } | null;
  changed: Record<PendingSection, boolean>;
  any: boolean;
};

/** Une etape du reporting: son rang, son etat, et ce qu'elle montre. */
type Step = {
  key: string;
  state: StepState;
  node: ReactNode;
};


/**
 * La barre d'etapes.
 *
 * Elle remplace la bande decorative qui listait les memes temps sans y mener. Un
 * mode d'emploi qui ne fait pas avancer se lit une fois puis se saute; celui-ci
 * est le chemin lui-meme, et il dit en plus ce qui est deja rempli.
 */
/** States shown with a tick: nothing left to do on that step. */
const OK_STATES = new Set<StepState>(["done", "unchanged", "uptodate"]);

function StepRail({ steps, at, onGo, t }: {
  steps: Step[]; at: number; onGo: (i: number) => void; t: (k: string, v?: any) => string;
}) {
  return (
    <ol className="step-rail">
      {steps.map((s, i) => (
        <Fragment key={s.key}>
          {/* Le chevron entre deux etapes: il dit que l'une mene a l'autre. Une
              rangee de cartes posees cote a cote se lit comme un menu, ou l'on
              choisit; une suite fleche se lit comme un parcours, ou l'on avance. */}
          {i > 0 && <li className="step-arrow" aria-hidden>›</li>}
          <li>
            <button className={`step-chip${i === at ? " on" : ""}`} onClick={() => onGo(i)}
                    aria-current={i === at ? "step" : undefined}>
              {/* Le numero, et le coche quand l'etape est remplie. La pastille
                  portait une icone par etape, mais deux etapes partageaient la
                  meme et aucune ne nommait la sienne: un rang, lui, dit ou l'on
                  en est dans la suite, ce qui est la seule chose qu'on lui
                  demande. */}
              <span className={`step-num${i === at ? " on" : OK_STATES.has(s.state) ? " done" : ""}`}>
                {OK_STATES.has(s.state) ? "✓" : i + 1}
              </span>
              <span className="step-body">
                <span className="step-title">{t(`entry.step.${s.key}_t`)}</span>
                <span className="step-state">{t(`entry.state.${s.state}`)}</span>
              </span>
            </button>
          </li>
        </Fragment>
      ))}
    </ol>
  );
}

/**
 * Ce qui est rempli et ce qui ne l'est pas, avant d'envoyer.
 *
 * Aucune de ces lignes ne bloque l'envoi: une squad peut legitimement n'avoir ni
 * KPI ni message cle. Seul ce que le reporting fait remplir y figure:
 * l'equipe se regle dans Mes squads, elle n'a rien a faire ici. Elles sont montrees sur la derniere etape, la ou l'on
 * peut encore y faire quelque chose, et non plus seulement dans la fenetre de
 * confirmation.
 */
function SubmitChecklist({ squad, t, flags }: {
  squad: any; t: (k: string) => string;
  flags: { roadmapOn: boolean; kpisOn: boolean };
}) {
  // Only what this screen lets one fill, for the services that are on: the
  // progress percentage is computed, and a KPI line only exists when the squad
  // tracks KPIs.
  const items: Array<[boolean, string]> = [
    ...(flags.roadmapOn ? [[squad.roadmap_items.length > 0, t("entry.check.jalons")] as [boolean, string]] : []),
    ...(flags.kpisOn && squad.kpis_enabled ? [[squad.kpis.length > 0, t("entry.check.kpis")] as [boolean, string]] : []),
    [(squad.key_messages?.length ?? 0) > 0, t("entry.check.km")],
    [!!squad.mood, t("entry.check.mood")],
  ];
  return (
    <div className="stack" style={{ gap: 6 }}>
      {items.map(([ok, label], i) => (
        <div key={i} className="inline">
          <span className={`badge ${ok ? "badge-green" : "badge-grey"}`}>{ok ? "✓" : "○"}</span>
          <span className="small">{label}</span>
        </div>
      ))}
    </div>
  );
}

/**
 * Pre-submit confirmation. Shows the same readiness check as the last step, then
 * asks for the snapshot; none of the lines block submission.
 */
function SubmitRecap({ squad, year, pending, formatDate, flags, error, onConfirm, onCancel, t }: any) {
  const [busy, setBusy] = useState(false);
  return (
    <Modal title={t("entry.submit_recap_year", { name: squad.name, year })} onClose={onCancel} dirty={busy}>
        {/* What "Submit" does, said once and plainly: it was nowhere. */}
        <div className="small">{t("entry.submit_what", { year })}</div>
        {pending?.last && !pending.any && (
          <div className="small muted" style={{ marginTop: 6 }}>
            {t("entry.submit_nothing_new", { date: formatDate(pending.last.submitted_at) })}
          </div>
        )}
        <div className="stack" style={{ margin: "12px 0" }}>
          <SubmitChecklist squad={squad} t={t} flags={flags} />
        </div>
        {error && <ErrorBanner message={error} />}
        <div className="inline" style={{ justifyContent: "flex-end", gap: 8 }}>
          <button className="btn-secondary" onClick={onCancel} disabled={busy}>{t("action.cancel")}</button>
          <button disabled={busy} onClick={async () => { setBusy(true); try { await onConfirm(); } finally { setBusy(false); } }}>
            {busy ? t("common.sending") : error ? t("common.retry") : t("entry.submit_confirm")}
          </button>
        </div>
    </Modal>
  );
}

/** A new milestone made from an existing one ("Dupliquer"): same nature,
 *  initiative, stage, owner, texts and dependencies, the title marked as a
 *  copy, the status back to "not started". Nothing is created until the wizard's
 *  last step. */
function copyJalon(j: Partial<RoadmapItem>, copyWord: string): Partial<RoadmapItem> {
  const deps = (j.dependency_list ?? []).map((d) => ({
    kind: d.kind, squad_id: d.squad_id ?? null, tribe_id: d.tribe_id ?? null, jalon_id: d.jalon_id ?? null,
    text: d.text ?? null, jalon_title: d.jalon_title, jalon_squad: d.jalon_squad, jalon_year: d.jalon_year,
    jalon_quarter: d.jalon_quarter, jalon_month: d.jalon_month, jalon_status: d.jalon_status, jalon_nature: d.jalon_nature,
  }));
  return {
    squad_id: j.squad_id, year: j.year, quarter: j.quarter, month: j.month ?? null,
    title: `${j.title ?? ""} ${copyWord}`.trim().slice(0, 500), nature: j.nature ?? undefined,
    initiative_id: j.initiative_id, initiative_tag: j.initiative_tag,
    release_stage: j.release_stage, release_stage_other: j.release_stage_other,
    description: j.description ?? "", success_criteria: j.success_criteria ?? "", user_benefit: j.user_benefit ?? "",
    risks: j.risks ?? "", owner: j.owner ?? "", status: "not_started",
    dependencies: j.dependencies ?? "", dependency_kind: j.dependency_kind ?? null,
    dependency_squad_id: j.dependency_squad_id ?? null, dependency_tribe_id: j.dependency_tribe_id ?? null,
    dependency_list: deps as Dependency[],
  };
}

/** Blank milestone pre-set to the given quarter, seeding the "new jalon" form. */
function emptyJalon(year: number, quarter: number): Partial<RoadmapItem> {
  return { year, quarter, month: null, title: "", release_stage: "EA", description: "", success_criteria: "", user_benefit: "", dependencies: "", dependency_kind: null, dependency_squad_id: null, dependency_tribe_id: null, risks: "", owner: "", status: "not_started" };
}

/**
 * Roadmap editor: one QuarterEditor row per quarter, the full width, plus a
 * JalonModal for create/edit. Four columns side by side cut every title short.
 * `save` decides POST (new) vs PUT (existing, stripping id/squad_id). Read-only
 * mode hides add/edit affordances. Rien a exporter d'ici: cette page sert a saisir,
 * et les documents se prennent dans le menu Exporter de la barre de page, un seul
 * endroit pour tous les formats et toutes les portees.
 */
/** Severity order of a milestone status, the most worrying first. */
const STATUS_RANK: Record<string, number> = { blocked: 0, at_risk: 1, on_track: 2, not_started: 3, done: 4 };

/** The filters of the milestones step, besides the search. */
type JalonFilters = { status: string; initiative: string; stage: string; owner: string; nature: string };
const NO_FILTER: JalonFilters = { status: "", initiative: "", stage: "", owner: "", nature: "" };

/** A month of the year in words, in the interface language ("Mai", "May"). */
function monthLabel(m: number, lang: string): string {
  const s = new Date(2000, m - 1, 1).toLocaleDateString(lang === "en" ? "en-GB" : "fr-FR", { month: "long" });
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** The three months of a quarter (Q2: 4, 5, 6). */
const monthsOf = (q: number) => [3 * q - 2, 3 * q - 1, 3 * q];

function RoadmapEditor({ squad, year, onChange, readonly, naOn, naReadonly, t, roadmap, squads, tribes }: any) {
  const [editing, setEditing] = useState<Partial<RoadmapItem> | null>(null);
  // Sort and search are reading preferences, kept per browser like the other lists.
  const view = useListView("entry.jalons", "order", true);
  const [flt, setFlt] = useState<JalonFilters>(NO_FILTER);
  const all: RoadmapItem[] = squad.roadmap_items;
  // The initiatives the squad's milestones belong to, for the filter (by tag).
  const inits = Array.from(new Map(all.map((r) => [r.initiative_id, r.initiative_tag || `#${r.initiative_id}`])).entries())
    .sort((a, b) => a[1].localeCompare(b[1], undefined, { sensitivity: "base" }));
  const owners = Array.from(new Set(all.map((r) => r.owner).filter(Boolean) as string[])).sort((a, b) => a.localeCompare(b));
  const byText = (a?: string | null, b?: string | null) => (a || "~").localeCompare(b || "~", undefined, { sensitivity: "base" });
  const sorts: SortSpec<RoadmapItem>[] = [
    { key: "order", label: t("jalon.sort_order"), cmp: (a, b) => a.display_order - b.display_order || a.id - b.id },
    { key: "status", label: t("jalon.sort_status"), cmp: (a, b) => STATUS_RANK[a.status] - STATUS_RANK[b.status] || byText(a.title, b.title) },
    { key: "title", label: t("jalon.sort_title"), cmp: (a, b) => byText(a.title, b.title) },
    { key: "initiative", label: t("jalon.sort_initiative"), cmp: (a, b) => byText(a.initiative_tag, b.initiative_tag) || byText(a.title, b.title) },
    { key: "owner", label: t("jalon.sort_owner"), cmp: (a, b) => byText(a.owner, b.owner) || byText(a.title, b.title) },
    { key: "stage", label: t("jalon.sort_stage"), cmp: (a, b) => byText(a.release_stage, b.release_stage) || byText(a.title, b.title) },
  ];
  const filtering = !!view.query.trim() || Object.values(flt).some(Boolean);
  /** The milestones of a quarter this toolbar lets through, in its order. */
  function shown(items: RoadmapItem[]): RoadmapItem[] {
    const needle = view.query.trim().toLowerCase();
    let out = items.filter((r) =>
      (!needle || [r.title, r.initiative_tag, r.initiative_title, r.owner, r.description, r.dependency_label]
        .some((x) => (x || "").toLowerCase().includes(needle)))
      && (!flt.status || r.status === flt.status)
      && (!flt.initiative || String(r.initiative_id) === flt.initiative)
      && (!flt.stage || r.release_stage === flt.stage)
      && (!flt.nature || (flt.nature === "-" ? !r.nature : r.nature === flt.nature))
      && (!flt.owner || (flt.owner === "-" ? !r.owner : r.owner === flt.owner)));
    const spec = sorts.find((s) => s.key === view.sort) ?? sorts[0];
    out = [...out].sort(spec.cmp);
    if (view.desc) out.reverse();
    return out;
  }
  const matching = filtering ? [1, 2, 3, 4].reduce((n, q) => n + shown(all.filter((r) => r.quarter === q)).length, 0) : all.length;
  const sel = (key: keyof JalonFilters, label: string, options: [string, string][]) => (
    <div className="tb-field">
      <label htmlFor={`jf-${key}`} className="tb-label">{label}</label>
      <select id={`jf-${key}`} className={flt[key] ? "tb-on" : ""} value={flt[key]}
              onChange={(e) => setFlt((f) => ({ ...f, [key]: e.target.value }))}>
        <option value="">{t("jalon.filter_all")}</option>
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </div>
  );
  // A failed save is shown in the milestone window (it stayed open, silently).
  const [err, setErr] = useState<string | null>(null);
  const fail = (e: unknown) => setErr(errorText(e));

  async function save(data: Partial<RoadmapItem>) {
    setErr(null);
    try {
      if (data.id) {
        const { id, squad_id, initiative_tag, initiative_title, ...patch } = data as any;
        await api.put(`/api/roadmap-items/${data.id}`, patch);
      } else {
        await api.post("/api/roadmap-items", { ...data, squad_id: squad.id });
      }
      setEditing(null);
      onChange();
    } catch (e) { fail(e); }
  }
  async function remove(item: RoadmapItem) {
    setErr(null);
    try {
      await api.del(`/api/roadmap-items/${item.id}`);
      onChange();
    } catch (e) { fail(e); }
  }

  return (
    <Card title={t("squad.roadmap", { year })} hint={t("entry.roadmap_hint")}>
      {err && !editing && <ErrorBanner message={err} />}
      {/* docs/42: the jalons written before 5.2 have no nature yet. */}
      {all.some((r) => !r.nature) && (
        <div className="banner banner-amber small" role="status" style={{ marginBottom: 8 }}>
          {readonly ? t("jalon.to_qualify_ro", { n: all.filter((r) => !r.nature).length })
            : <button type="button" className="btn-ghost btn-sm" style={{ padding: 0, color: "inherit" }}
                      onClick={() => setFlt({ ...NO_FILTER, nature: "-" })}>
                {t("jalon.to_qualify_n", { n: all.filter((r) => !r.nature).length })}
              </button>}
        </div>
      )}
      {all.length > 0 && (
        <div className="toolbar">
          <div className="toolbar-fields">
            <div className="tb-field tb-search">
              <label htmlFor="jalon-search" className="tb-label">{t("list.search")}</label>
              <input id="jalon-search" type="search" value={view.query} placeholder={t("jalon.search_ph")}
                     className={view.query ? "tb-on" : ""} onChange={(e) => view.setQuery(e.target.value)} />
            </div>
            {sel("status", t("jalon.status"), ["blocked", "at_risk", "on_track", "not_started", "done"].map((s) => [s, roadmap(s)]))}
            {inits.length > 1 && sel("initiative", t("jalon.initiative"), inits.map(([id, tag]) => [String(id), tag]))}
            {sel("stage", t("jalon.stage"), [["EA", "EA"], ["GA", "GA"], ["NP", t("jalon.stage_np")], ["OT", t("jalon.stage_ot")]])}
            {sel("nature", t("jalon.nature"), [["func", t("jalon.nature_func")], ["tech", t("jalon.nature_tech")], ["-", t("jalon.nature_none")]])}
            {owners.length > 0 && sel("owner", t("jalon.owner"), [...owners.map((x) => [x, x] as [string, string]), ["-", t("jalon.filter_no_owner")]])}
          </div>
          <div className="toolbar-foot">
            <span className="small muted">
              {filtering ? t("jalon.filter_count", { n: matching, total: all.length }) : t("jalon.count_all", { n: all.length })}
            </span>
            <span className="toolbar-sort">
              <label htmlFor="jalon-sort" className="small muted">{t("list.sort")}</label>
              <select id="jalon-sort" value={view.sort} onChange={(e) => view.pickSort(e.target.value)}>
                {sorts.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
              </select>
              <button type="button" className="btn-secondary btn-sm tb-dir" onClick={() => view.pickSort(view.sort)}
                      title={t("list.sort_flip")} aria-label={t("list.sort_flip")}>
                {view.desc ? t("jalon.sort_desc") : t("jalon.sort_asc")}
              </button>
              {(filtering || view.sort !== "order" || view.desc) && (
                <button type="button" className="btn-ghost btn-sm" onClick={() => { view.reset(); setFlt(NO_FILTER); }}>{t("list.reset")}</button>
              )}
            </span>
          </div>
        </div>
      )}
      <div className="stack" style={{ gap: 12 }}>
        {[1, 2, 3, 4].map((q) => (
          <QuarterEditor
            key={q}
            shown={shown}
            filtering={filtering}
            squad={squad}
            year={year}
            quarter={q}
            onChange={onChange}
            readonly={readonly}
            naOn={naOn}
            naReadonly={naReadonly}
            t={t}
            roadmap={roadmap}
            // A card's failed write (status, delete) is not this window's error.
            onAdd={() => { setErr(null); setEditing(emptyJalon(year, q)); }}
            onEdit={(it: RoadmapItem) => { setErr(null); setEditing(it); }}
            onRemove={remove}
            onStatus={async (it: RoadmapItem, status: string) => {
              setErr(null);
              try { await api.put(`/api/roadmap-items/${it.id}`, { status }); onChange(); } catch (e) { fail(e); }
            }}
          />
        ))}
      </div>
      {editing && (
        <JalonModal key={editing.id ?? `new-${editing.title ?? ""}-${editing.quarter}`}
                    jalon={editing} members={squad.members} onSave={save} error={err}
                    onDuplicate={editing.id ? () => { setErr(null); setEditing(copyJalon(editing, t("jalon.copy_suffix"))); } : undefined}
                    sources={editing.id ? undefined : all}
                    onStartFrom={(src: RoadmapItem) => { setErr(null);
                      setEditing({ ...copyJalon(src, t("jalon.copy_suffix")), year: editing.year, quarter: editing.quarter, month: null }); }}
                    onDelete={editing.id ? async () => { await remove(editing as RoadmapItem); setEditing(null); } : undefined}
                    onCancel={() => { setEditing(null); setErr(null); }} t={t} roadmap={roadmap} squads={squads} tribes={tribes}
                    currentSquadId={squad.id} tribeId={squad.tribe_id} />
      )}
    </Card>
  );
}

/**
 * One quarter, one row the full width: its header (progress derived from the
 * milestones, the N/A box when it has none, the add button), then a line per
 * milestone in aligned columns: status, initiative tag, title (and month), stage,
 * owner, status menu.
 * Rows are clickable to edit unless read-only. Progress is derived, never entered.
 */
function QuarterEditor({ squad, year, quarter, readonly, naOn, naReadonly, t, roadmap, onAdd, onEdit, onStatus, onChange, shown, filtering }: any) {
  const { lang } = useI18n();
  // Progress counts every milestone of the quarter; the list shows what the
  // toolbar lets through, in its order.
  const items = squad.roadmap_items.filter((r: RoadmapItem) => r.quarter === quarter);
  const visible: RoadmapItem[] = shown ? shown(items) : items;
  // Progress is auto-derived from milestone advancement (share done), never typed.
  const total = items.length;
  const done = items.filter((r: RoadmapItem) => r.status === "done").length;
  const pct = total ? Math.round((100 * done) / total) : 0;
  // A quarter without jalons is not "0 % done": it is either nothing planned, or
  // a quarter that does not concern the squad (it started in Q3), said N/A.
  const na = !!squad.quarter_progress?.[String(quarter)]?.not_applicable;
  const [naErr, setNaErr] = useState<string | null>(null);
  async function setNa(v: boolean) {
    setNaErr(null);
    try {
      await api.put(`/api/squads/${squad.id}/quarter-progress`, { year, quarter, not_applicable: v });
      onChange();
    } catch (e) { setNaErr(errorText(e)); }
  }
  const now = new Date();
  const isCurrent = now.getFullYear() === year && Math.floor(now.getMonth() / 3) + 1 === quarter;

  return (
    <section className={`q-row${isCurrent ? " current" : ""}`}>
      <div className="q-head">
        <span className="q-pill">Q{quarter}</span>
        <span className="strong" style={{ color: "var(--title)" }}>{year}</span>
        {isCurrent && <span className="badge badge-navy">{t("entry.q_current")}</span>}
        {total > 0 ? (
          <span className="q-progress" title={t("entry.progress_auto")}>
            <span className="q-bar" aria-label={`${pct}%`}><span style={{ width: `${pct}%` }} /></span>
            <span className="small muted">{pct}%, {done}/{total}</span>
          </span>
        ) : (
          <span className="small muted" title={t("entry.q_na_hint")}>{na ? t("entry.q_na_short") : t("entry.q_nothing")}</span>
        )}
        <span style={{ flex: 1 }} />
        {total === 0 && naOn && (
          <Toggle checked={na} disabled={naReadonly} onChange={setNa} title={t("entry.q_na_hint")}>
            <span className="small">{t("entry.q_na_box")}</span>
          </Toggle>
        )}
        {!readonly && (
          <button className="btn-secondary btn-sm" onClick={onAdd}>+ {t("jalon.add")}</button>
        )}
      </div>
      {naErr && <div className="small" style={{ color: "var(--red)" }}>{naErr}</div>}
      {filtering && items.length > 0 && visible.length === 0 && (
        <div className="small muted" style={{ padding: "4px 2px" }}>{t("jalon.filter_none_here", { n: items.length })}</div>
      )}
      {visible.length > 0 && (
        <div className="q-items">
          {visible.map((r: RoadmapItem) => (
            <div key={r.id} className="q-item">
              <Dot status={roadmapRag(r.status)} />
              {/* The initiative's tag, in words: the title of the initiative on hover. */}
              <span className="q-theme small strong" title={r.initiative_title ?? undefined}>{r.initiative_tag ?? ""}</span>
              {/* The title opens the milestone: a button, so the keyboard reaches it. */}
              <button type="button" className="btn-ghost q-title" disabled={readonly}
                      onClick={() => onEdit(r)} title={t("jalon.details")}>
                {r.nature === "tech" && <><GearIcon title={t("jalon.nature_tech_tip", { def: t("jalon.nature_tech_hint") })} />{" "}</>}
                {r.title}
                {r.month ? <span className="small muted">{` (${monthLabel(r.month, lang)})`}</span> : null}
                {!r.nature && <span className="small" style={{ color: "var(--orange)" }}>{` (${t("jalon.nature_none")})`}</span>}
                {(r.dependency_list ?? []).some((d) => d.kind === "jalon" && d.late) &&
                  <span className="small" style={{ color: "var(--red)" }}>{`, ${t("roadmap.late_dep")}`}</span>}
                {(r.dependents_count ?? 0) > 0 &&
                  <span className="small muted">{`, ${t("jalon.unblocks_n", { n: r.dependents_count })}`}</span>}
              </button>
              <span><StageBadge stage={r.release_stage} other={r.release_stage_other} /></span>
              <span className="small muted q-owner">{r.owner ?? ""}</span>
              {/* The weekly gesture, in one click: the status, changed where it shows. */}
              {!readonly ? (
                <select className="small" aria-label={`${t("jalon.status")} ${r.title}`} value={r.status}
                        onChange={(e) => onStatus(r, e.target.value)}>
                  {["not_started", "on_track", "at_risk", "blocked", "done"].map((st) => <option key={st} value={st}>{roadmap(st)}</option>)}
                </select>
              ) : <span className="small">{roadmap(r.status)}</span>}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

/**
 * The initiative of a milestone: one of the tribe's initiatives of the
 * milestone's year, shown "TAG : title", or a new one created on the spot. The
 * last entry of the list opens a small form (tag, title, description) right
 * under it; once created, the initiative is selected. The server refuses a tag
 * already taken in the tribe and the year (409), said in the form.
 *
 * A milestone moved to another year needs an initiative of that year: the one
 * with the same tag (the carried copy) is taken when it exists, else the field
 * asks for a choice.
 */
function InitiativePicker({ tribeId, year, value, onChange, t, lostHint = false }: {
  tribeId: number; year: number; value: number | null | undefined; onChange: (id: number | null) => void; t: any;
  /** The window changed the year and found no initiative of the same tag there. */
  lostHint?: boolean;
}) {
  const [list, setList] = useState<Initiative[] | null>(null);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [draft, setDraft] = useState({ tag: "", title: "", description: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  // The tag of the initiative held before a change of year, to find its copy.
  const lastTag = useRef<string | null>(null);
  const [lost, setLost] = useState(false);

  useEffect(() => {
    let alive = true;
    setList(null); setLoadErr(null);
    api.get<Initiative[]>(`/api/initiatives?year=${year}&tribe_id=${tribeId}`)
      .then((r) => { if (alive) setList([...r].sort((a, b) => a.tag.localeCompare(b.tag, undefined, { sensitivity: "base" }))); })
      .catch((e) => { if (alive) { setList([]); setLoadErr(errorText(e)); } });
    return () => { alive = false; };
  }, [tribeId, year]);

  useEffect(() => {
    // A list that failed to load says nothing about the saved initiative: it is
    // kept as is (it was dropped, the milestone then saved without it).
    if (!list || loadErr) return;
    const cur = list.find((i) => i.id === value);
    if (cur) { lastTag.current = cur.tag; setLost(false); return; }
    if (value == null) return;
    // Not in this year's list: the same tag this year, else a choice to make.
    const same = lastTag.current
      ? list.find((i) => i.tag.localeCompare(lastTag.current!, undefined, { sensitivity: "base" }) === 0) : undefined;
    if (same) onChange(same.id); else { setLost(true); onChange(null); }
  }, [list, value, loadErr]);

  async function create() {
    setBusy(true); setErr(null);
    try {
      const made = await api.post<Initiative>("/api/initiatives", {
        tribe_id: tribeId, year, tag: draft.tag.trim(), title: draft.title.trim(),
        description: draft.description.trim() || null,
      });
      setList((l) => [...(l ?? []), made].sort((a, b) => a.tag.localeCompare(b.tag, undefined, { sensitivity: "base" })));
      setCreating(false); setDraft({ tag: "", title: "", description: "" });
      onChange(made.id);
    } catch (e) { setErr(errorText(e)); }
    finally { setBusy(false); }
  }

  return (
    <div className="stack" style={{ gap: 6 }}>
      <div className="between" style={{ alignItems: "flex-end", gap: 8 }}>
        <label htmlFor="jalon-initiative" style={{ margin: 0 }}>{t("jalon.initiative")} *</label>
        <button type="button" className="btn-secondary btn-sm" onClick={() => { setCreating(true); setErr(null); }}>
          + {t("jalon.init_new_btn")}
        </button>
      </div>
      {list === null ? <div className="small muted">{t("common.loading")}</div> : (
        <select id="jalon-initiative" value={value ?? ""}
                onChange={(e) => {
                  const v = e.target.value;
                  onChange(v ? Number(v) : null);
                }}>
          <option value="">{t("jalon.initiative_pick")}</option>
          {list.map((i) => <option key={i.id} value={i.id}>{`${i.tag}${t("common.colon")}${i.title}`}</option>)}
        </select>
      )}
      {loadErr && <div className="small" style={{ color: "var(--red)" }}>{loadErr}</div>}
      {(lost || lostHint) && !creating && value == null && (
        <div className="small" style={{ color: "var(--orange)" }}>{t("jalon.initiative_other_year", { year })}</div>
      )}
      {list?.length === 0 && !loadErr && (
        <div className="small muted">{t("jalon.initiative_none_year", { year })}</div>
      )}
      {(list?.length ?? 0) > 0 && <div className="small muted">{t("jalon.initiative_hint")}</div>}
      {/* A window of its own, over the milestone's (docs/42): the milestone's
          window keeps what was typed, and gets the new initiative once made. */}
      {creating && createPortal(
        <Modal title={t("jalon.init_new_title", { year })} width={560} dirty={!!(draft.tag || draft.title || draft.description)}
               onClose={() => { setCreating(false); setErr(null); }}
               footer={
                 <div className="inline" style={{ gap: 8, justifyContent: "flex-end", width: "100%" }}>
                   <button type="button" className="btn-secondary btn-sm" disabled={busy}
                           onClick={() => { setCreating(false); setErr(null); }}>{t("action.cancel")}</button>
                   <button type="button" className="btn-sm" disabled={busy || !draft.tag.trim() || !draft.title.trim()}
                           onClick={create}>{busy ? t("common.saving") : t("jalon.init_create")}</button>
                 </div>
               }>
          <div className="stack" style={{ gap: 10 }}>
            <div className="row" style={{ gap: 10 }}>
              <div style={{ width: 160 }}>
                <label htmlFor="init-new-tag">{t("jalon.init_tag")} *</label>
                <input id="init-new-tag" autoFocus maxLength={40} placeholder={t("jalon.init_tag_ph")} value={draft.tag}
                       onChange={(e) => setDraft({ ...draft, tag: e.target.value })} />
              </div>
              <div className="col">
                <label htmlFor="init-new-title">{t("jalon.init_title")} *</label>
                <input id="init-new-title" maxLength={300} placeholder={t("jalon.init_title_ph")} value={draft.title}
                       onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
              </div>
            </div>
            <div className="small muted">{t("jalon.init_tag_hint")}</div>
            <div>
              <label htmlFor="init-new-desc">{t("jalon.init_desc")}</label>
              <textarea id="init-new-desc" rows={3} value={draft.description}
                        onChange={(e) => setDraft({ ...draft, description: e.target.value })} />
            </div>
            {err && <ErrorBanner message={err} />}
          </div>
        </Modal>,
        document.body,
      )}
    </div>
  );
}

/**
 * Milestone create/edit form (modal). Beyond the plain fields it asks for the
 * milestone's initiative (InitiativePicker), an optional month inside the
 * quarter, owner suggestions from squad members, and dependencies that can be
 * free text, other squads or tribes. Title and initiative are required to save.
 */
function JalonModal({ jalon, members, onSave, onCancel, onDelete, onDuplicate, sources, onStartFrom, error, t, roadmap, squads, tribes, currentSquadId, tribeId }: any) {
  const { lang } = useI18n();
  const [f, setF] = useState<Partial<RoadmapItem>>(jalon);
  const [saving, setSaving] = useState(false);
  // Anything typed: the window no longer closes on a stray click or Escape.
  const dirty = JSON.stringify(f) !== JSON.stringify(jalon);
  // Deleting asks once more, inside the window (a browser dialog is not used here).
  const [confirmDel, setConfirmDel] = useState(false);
  const set = (k: string, v: any) => setF((p) => ({ ...p, [k]: v }));
  // The owner: the squad's members first, then anyone with an account in the app.
  const people = usePeople("all");
  const memberNames: string[] = members.map((m: Member) => m.full_name);
  const ownerNames = [...memberNames, ...people.map((p) => p.name).filter((n) => !memberNames.includes(n))];
  // A month belongs to its quarter: a quarter that changes drops a month it no longer holds.
  const setQuarter = (q: number) => setF((p) => ({ ...p, quarter: q, month: p.month && monthsOf(q).includes(p.month) ? p.month : null }));
  // A milestone may depend on any squad, of any tribe: /api/squads only lists
  // one's own scope, so a dependency on another tribe's squad showed "none".
  type SquadName = { id: number; name: string; tribe_id: number; tribe_name: string };
  const [allSquads, setAllSquads] = useState<SquadName[] | null>(null);
  useEffect(() => { api.get<SquadName[]>("/api/tribes/squad-names").then(setAllSquads).catch(() => setAllSquads(null)); }, []);
  const ownTribe = squads.find((s: Squad) => s.id === currentSquadId)?.tribe_id;
  const depSquads: { id: number; label: string }[] = (allSquads
    ? [...allSquads].sort((a, b) => Number(b.tribe_id === ownTribe) - Number(a.tribe_id === ownTribe))
        .map((s) => ({ id: s.id, label: s.tribe_id === ownTribe ? s.name : `${s.name} (${s.tribe_name})` }))
    : squads.map((s: Squad) => ({ id: s.id, label: s.name })))
    .filter((s: { id: number }) => s.id !== currentSquadId);
  const field = (label: string, key: string, area = false) => (
    <div>
      <label htmlFor={`jf-${key}`}>{label}</label>
      {area ? (
        <textarea id={`jf-${key}`} rows={2} value={(f as any)[key] ?? ""} onChange={(e) => set(key, e.target.value)} />
      ) : (
        <input id={`jf-${key}`} value={(f as any)[key] ?? ""} maxLength={key === "title" ? 500 : 2000} onChange={(e) => set(key, e.target.value)} />
      )}
    </div>
  );
  // docs/42: the window walks through four steps, as the Customer Success one
  // does. A new milestone starts on its nature; one that exists opens on the
  // essentials, or on the nature while it is still to qualify.
  const ownTribeName = (allSquads ?? []).find((s) => s.id === currentSquadId)?.tribe_name ?? null;
  const STEPS = ["nature", "essential", "deps", "details"] as const;
  const [at, setAtRaw] = useState(f.nature ? 1 : 0);
  // A new milestone is walked through in order, Next by Next: a step opens once
  // the ones before it are done, and "Create" waits for the last one. One that
  // exists opens on any step and saves from any of them.
  const isNew = !f.id;
  // docs/42: a new milestone first asks how to start, blank or from one that
  // exists (then the squad's milestones, right here). A copy skips it.
  const [start, setStart] = useState<"choose" | "pick" | null>(
    isNew && !f.title?.trim() && sources?.length > 0 && onStartFrom ? "choose" : null);
  // A copy ("Dupliquer") arrives complete: every step is open at once.
  const [reached, setReached] = useState(f.nature ? (f.title?.trim() && f.initiative_id ? 3 : 1) : 0);
  const setAt = (i: number) => { setAtRaw(i); setReached((r) => Math.max(r, i)); };
  const current = STEPS[at];
  const deps = f.dependency_list ?? [];
  const nDeps = f.dependency_list ? deps.length
    : (f.dependency_kind || f.dependencies?.trim() ? 1 : 0);
  const details = ["description", "success_criteria", "user_benefit", "risks"].filter((k) => ((f as any)[k] ?? "").trim());
  const missing: string[] = [];
  if (!f.nature) missing.push(t("jalon.nature"));
  if (!f.title?.trim()) missing.push(t("jalon.title"));
  if (!f.initiative_id) missing.push(t("jalon.initiative"));
  if (f.release_stage === "OT" && !f.release_stage_other?.trim()) missing.push(t("jalon.stage"));
  // What the current step still needs before Next.
  const stepMissing = at === 0 ? (f.nature ? [] : [t("jalon.nature")])
    : at === 1 ? missing.filter((m) => m !== t("jalon.nature")) : [];
  const lastStep = at === STEPS.length - 1;
  const shownMissing = isNew ? stepMissing : missing;
  const todo = t("jalon.step_todo");
  const meta: Record<typeof STEPS[number], { text: string; done: boolean }> = {
    nature: { text: f.nature ? t(`jalon.nature_${f.nature}`) : todo, done: !!f.nature },
    essential: { text: f.title?.trim() && f.initiative_id ? `${whenLabel({ year: f.year ?? jalon.year, quarter: f.quarter ?? 1, month: f.month }, lang)}, ${roadmap(f.status ?? "on_track")}` : todo,
                 done: !!(f.title?.trim() && f.initiative_id) },
    deps: { text: nDeps ? t("jalon.step_deps_n", { n: nDeps }) : t("jalon.step_none"), done: nDeps > 0 },
    details: { text: details.length ? t("jalon.step_details_n", { n: details.length }) : t("jalon.step_optional"), done: details.length > 0 },
  };
  async function save() { setSaving(true); try { await onSave(f); } finally { setSaving(false); } }
  // A change of year carries the initiative over here, not in the picker (which
  // is only mounted on its step): the initiative is emptied at once, so nothing
  // saves a previous year's initiative under the new year, then the one already
  // chosen for that year comes back (the milestone's own one, back on its year),
  // else this year's initiative of the same tag, else a choice to make.
  const initByYear = useRef(new Map<number, number | null>());
  const initLists = useRef(new Map<number, Promise<Initiative[]>>());
  const listOf = (y: number) => {
    let l = initLists.current.get(y);
    if (!l) {
      l = api.get<Initiative[]>(`/api/initiatives?year=${y}&tribe_id=${tribeId}`);
      l.catch(() => initLists.current.delete(y));
      initLists.current.set(y, l);
    }
    return l;
  };
  const [initLost, setInitLost] = useState(false);
  const yearSeq = useRef(0);
  async function changeYear(y: number) {
    const from = f.year ?? jalon.year;
    const cur = f.initiative_id ?? null;
    if (y === from) return;
    const n = ++yearSeq.current;
    initByYear.current.set(from, cur);
    setInitLost(false);
    const kept = initByYear.current.get(y);
    if (kept != null) { setF((p) => ({ ...p, year: y, initiative_id: kept })); return; }
    // null, as the picker sets it: "none chosen yet" (the type has no null).
    setF((p) => ({ ...p, year: y, initiative_id: null as unknown as number }));
    if (cur == null) return;
    let next: number | null = null;
    try {
      const [fromList, toList] = await Promise.all([listOf(from), listOf(y)]);
      const tag = fromList.find((i) => i.id === cur)?.tag;
      next = tag ? toList.find((i) => i.tag.localeCompare(tag, undefined, { sensitivity: "base" }) === 0)?.id ?? null : null;
    } catch { /* the picker says the list failed; the initiative stays to choose */ }
    // Dropped when the year moved again meanwhile, or an initiative was picked.
    if (n !== yearSeq.current) return;
    setF((p) => (p.year === y && p.initiative_id == null ? { ...p, initiative_id: next as unknown as number } : p));
    if (next == null) setInitLost(true);
  }
  const title = f.id ? t("jalon.edit") : f.nature ? t(f.nature === "tech" ? "jalon.new_tech" : "jalon.new_func") : t("jalon.new");
  if (start) {
    return (
      <Modal width={920} onClose={onCancel} title={t("jalon.new")}
        footer={
          <div className="between" style={{ width: "100%", alignItems: "center" }}>
            <span>{start === "pick" && (
              <button className="btn-secondary btn-sm" onClick={() => setStart("choose")}>‹ {t("common.prev")}</button>)}</span>
            <button className="btn-secondary btn-sm" onClick={onCancel}>{t("action.cancel")}</button>
          </div>
        }>
        {start === "choose" ? (
          <div className="nature-cards" style={{ padding: "8px 0" }}>
            <button type="button" className="nature-card" autoFocus onClick={() => setStart(null)}>
              <span className="nature-card-title">{t("jalon.start_blank")}</span>
              <span className="nature-card-desc">{t("jalon.start_blank_hint")}</span>
            </button>
            <button type="button" className="nature-card" onClick={() => setStart("pick")}>
              <span className="nature-card-title">{t("jalon.from_existing")}</span>
              <span className="nature-card-desc">{t("jalon.start_copy_hint")}</span>
            </button>
          </div>
        ) : (
          <SourceTable sources={sources} t={t} lang={lang} roadmap={roadmap} onPick={(src: RoadmapItem) => onStartFrom(src)} />
        )}
      </Modal>
    );
  }
  return (
    <Modal width={920} onClose={onCancel} dirty={dirty}
      title={
        <span className="sq-title">
          <span>{f.title?.trim() || title}</span>
          {f.title?.trim() && <span className="sq-title-sub">{title}</span>}
        </span>
      }
      footer={
        <div className="between" style={{ width: "100%", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <span className="inline" style={{ gap: 12 }}>
            {onDelete && !confirmDel && (
              <button className="btn-ghost btn-sm" style={{ color: "var(--red)" }} onClick={() => setConfirmDel(true)}>{t("jalon.delete")}</button>
            )}
            {onDelete && confirmDel && (
              <span className="inline" style={{ gap: 6 }}>
                <span className="small">{t("jalon.delete_confirm")}</span>
                <button className="btn-danger btn-sm" onClick={onDelete}>{t("action.delete")}</button>
                <button className="btn-ghost btn-sm" onClick={() => setConfirmDel(false)}>{t("action.cancel")}</button>
              </span>
            )}
            {onDuplicate && !confirmDel && (
              <button className="btn-ghost btn-sm" disabled={dirty} onClick={onDuplicate}
                      title={dirty ? t("jalon.duplicate_save_first") : t("jalon.duplicate_hint")}>{t("jalon.duplicate")}</button>
            )}
            {!confirmDel && shownMissing.length > 0 && (
              <span className="small muted">{t("jalon.step_missing", { list: shownMissing.join(", ") })}</span>
            )}
          </span>
          <span className="inline" style={{ gap: 8 }}>
            <button className="btn-secondary btn-sm" onClick={onCancel}>{t("action.cancel")}</button>
            <button className="btn-secondary btn-sm" disabled={at === 0} onClick={() => setAt(at - 1)}>‹ {t("common.prev")}</button>
            {!lastStep && (
              <button className={`${isNew ? "" : "btn-secondary "}btn-sm`} disabled={stepMissing.length > 0}
                      onClick={() => setAt(at + 1)}>{t("common.next")} ›</button>
            )}
            {/* One save at a time: a double click used to create the milestone twice. */}
            {(!isNew || lastStep) && (
              <button className="btn-sm" onClick={save} disabled={saving || missing.length > 0}>
                {saving ? t("common.saving") : f.id ? t("action.save") : t("jalon.create")}
              </button>
            )}
          </span>
        </div>
      }
    >
      <StepLayout ariaLabel={title} at={at} onGo={(i) => { if (isNew ? i <= reached : (i === 0 || f.nature)) setAt(i); }}
                  desc={current === "nature" ? undefined : t(`jalon.stepd_${current}`)}
                  steps={STEPS.map((k) => ({ key: k, title: t(`jalon.step_${k}`), meta: meta[k].text, done: meta[k].done }))}>
        {error && <div style={{ marginBottom: 10 }}><ErrorBanner message={error} /></div>}

        {current === "nature" && (
          <>
            <NatureChoice value={f.nature ?? null} t={t}
                          onPick={(n) => { set("nature", n); if (!f.id || !f.nature) setAt(1); }} />
          </>
        )}

        {current === "essential" && (
          <div className="stack" style={{ gap: 12 }}>
            {field(t("jalon.title") + " *", "title")}
            <InitiativePicker tribeId={tribeId} year={f.year ?? jalon.year} value={f.initiative_id}
                              lostHint={initLost}
                              onChange={(id) => { setInitLost(false); set("initiative_id", id); }} t={t} />
            {/* The quarter and the year can change: a milestone that slips from Q4 to
                next year's Q1 moves, it is not recreated (and keeps its links). */}
            <div className="row" style={{ gap: 12 }}>
              <div className="col">
                <label htmlFor="jalon-quarter">{t("jalon.quarter")}</label>
                <select id="jalon-quarter" value={f.quarter ?? 1} onChange={(e) => setQuarter(Number(e.target.value))}>
                  {[1, 2, 3, 4].map((q) => <option key={q} value={q}>Q{q}</option>)}
                </select>
              </div>
              <div className="col">
                <label htmlFor="jalon-year">{t("entry.header_year")}</label>
                <select id="jalon-year" value={f.year ?? jalon.year} onChange={(e) => { void changeYear(Number(e.target.value)); }}>
                  {[(jalon.year ?? 0), (jalon.year ?? 0) + 1].map((y) => <option key={y} value={y}>{y}</option>)}
                </select>
              </div>
              {/* Optional, and only the three months of the chosen quarter. */}
              <div className="col">
                <label htmlFor="jalon-month">{t("jalon.month")}</label>
                <select id="jalon-month" value={f.month ?? ""} onChange={(e) => set("month", e.target.value ? Number(e.target.value) : null)}>
                  <option value="">{t("jalon.month_none")}</option>
                  {monthsOf(f.quarter ?? 1).map((m) => <option key={m} value={m}>{monthLabel(m, lang)}</option>)}
                </select>
              </div>
            </div>
            <div className="row" style={{ gap: 12 }}>
              <div className="col">
                <label htmlFor="jalon-stage">{t("jalon.stage")} *</label>
                <select id="jalon-stage" value={f.release_stage ?? "EA"} onChange={(e) => set("release_stage", e.target.value)}>
                  <option value="EA">EA ({t("jalon.stage_ea")})</option>
                  <option value="GA">GA ({t("jalon.stage_ga")})</option>
                  <option value="NP">{t("jalon.stage_np")}</option>
                  <option value="OT">{t("jalon.stage_ot")}</option>
                </select>
                {f.release_stage === "OT" && (
                  <input style={{ marginTop: 6 }} maxLength={80} required placeholder={t("jalon.stage_other_ph")}
                         aria-label={t("jalon.stage_other_ph")} value={f.release_stage_other ?? ""}
                         onChange={(e) => set("release_stage_other", e.target.value)} />
                )}
                {(f.release_stage === "NP" || f.release_stage === "OT") && (
                  <div className="small muted" style={{ marginTop: 4 }}>{t("jalon.stage_no_tag")}</div>
                )}
              </div>
              <div className="col">
                <label htmlFor="jalon-status">{t("jalon.status")}</label>
                <select id="jalon-status" value={f.status} onChange={(e) => set("status", e.target.value)}>
                  {["not_started", "on_track", "at_risk", "blocked", "done"].map((s) => (
                    <option key={s} value={s}>{roadmap(s)}</option>
                  ))}
                </select>
              </div>
            </div>
            <div>
              <label htmlFor="jalon-owner">{t("jalon.owner")}</label>
              {/* The squad's members, else a name typed freely (someone outside the team). */}
              <PickOrType id="jalon-owner" maxLength={255} textPlaceholder={t("jalon.owner_ph")}
                groups={[
                  { label: t("pick.group_team"), options: members.map((m: Member) => ({ value: m.full_name, label: m.role_title ? `${m.full_name} (${m.role_title})` : m.full_name })) },
                  { label: t("pick.group_others"), options: ownerNames.slice(memberNames.length).map((n) => ({ value: n, label: n })) },
                ]}
                picked={ownerNames.includes(f.owner ?? "") ? f.owner : null}
                text={ownerNames.includes(f.owner ?? "") ? "" : f.owner}
                onPick={(v) => set("owner", v ?? "")} onText={(txt) => set("owner", txt)} />
            </div>
          </div>
        )}

        {current === "deps" && (
          <div className="stack" style={{ gap: 16 }}>
            <JalonDependencies f={f} setF={setF} depSquads={depSquads} tribes={tribes} t={t} lang={lang}
                               ownTribeName={ownTribeName} tribeId={tribeId} />
            {f.id && <JalonUnblocks jalon={jalon} f={f} t={t} lang={lang} />}
          </div>
        )}

        {current === "details" && (
          <div className="stack" style={{ gap: 12 }}>
            {field(t("jalon.desc"), "description", true)}
            {field(t("jalon.success"), "success_criteria", true)}
            {field(t("jalon.benefit"), "user_benefit", true)}
            {field(t("jalon.risks"), "risks", true)}
          </div>
        )}
      </StepLayout>
    </Modal>
  );
}

/** "Q3 27" or "mars 27": where a jalon falls. */
function whenLabel(j: { year: number; quarter: number; month?: number | null }, lang: string): string {
  const yy = String(j.year).slice(2);
  return j.month ? `${monthLabel(j.month, lang)} ${yy}` : `Q${j.quarter} ${yy}`;
}

/** The month a jalon is expected by, comparable (docs/42, as jalondeps.planned_end). */
const endOf = (x: { year?: number | null; quarter?: number | null; month?: number | null }) =>
  (x.year ?? 0) * 12 + (x.month || (x.quarter ?? 4) * 3);

/** Does ``target`` not hold for ``waiting``? Not done and later, or at risk or blocked. */
function depLate(waiting: { year?: number | null; quarter?: number | null; month?: number | null; status?: string | null },
                 target: { year: number; quarter: number; month?: number | null; status?: string | null }): boolean {
  if (waiting.status === "done" || target.status === "done") return false;
  if (target.status === "at_risk" || target.status === "blocked") return true;
  return endOf(target) > endOf(waiting);
}

/** What waits on this jalon (docs/42, "Débloque"), read only. When the change
 *  typed would no longer hold for some of them (later, at risk, blocked), the
 *  window names them before saving. No mail is sent. */
function JalonUnblocks({ jalon, f, t, lang }: { jalon: Partial<RoadmapItem>; f: Partial<RoadmapItem>; t: any; lang: string }) {
  const [list, setList] = useState<JalonRef[] | null>(null);
  useEffect(() => {
    if (!jalon.id) return;
    api.get<JalonRef[]>(`/api/roadmap-items/${jalon.id}/dependents`).then(setList).catch(() => setList([]));
  }, [jalon.id]);
  if (!list) return null;
  const me = { year: f.year ?? 0, quarter: f.quarter ?? 4, month: f.month, status: f.status };
  const before = { year: jalon.year ?? 0, quarter: jalon.quarter ?? 4, month: jalon.month, status: jalon.status };
  const changed = JSON.stringify(me) !== JSON.stringify(before);
  const hit = changed ? list.filter((d) => depLate(d, me) && !depLate(d, before)) : [];
  return (
    <div>
      <label>{t("jalon.unblocks")}</label>
      {list.length === 0 ? <div className="small muted">{t("jalon.unblocks_none")}</div> : (
        <ul className="small" style={{ margin: 0, paddingLeft: 18 }}>
          {list.map((d) => (
            <li key={d.id}>{d.title} ({d.squad_name}, {whenLabel(d, lang)}){d.late ? `, ${t("roadmap.late_dep")}` : ""}</li>
          ))}
        </ul>
      )}
      {hit.length > 0 && (
        <div className="banner banner-amber small" role="status" style={{ marginTop: 6 }}>
          {t("jalon.unblocks_warn", { n: hit.length })}{" "}
          {hit.map((d) => `${d.title} (${d.squad_name})`).join(", ")}
        </div>
      )}
    </div>
  );
}

/**
 * What a milestone waits on (docs/42). Above, the dependencies chosen, one line
 * each. Below, every jalon one can wait on in a table with a box to tick, so
 * nobody has to know a title: filters by tribe (one's own first), squad,
 * initiative (the jalon's own by default) and nature (technical by default for
 * a functional jalon), plus a search across them all. Two buttons on top add
 * a squad or a tribe, or something outside the app, each in a small window. The list is what the server
 * keeps (dependency_list).
 */

function JalonDependencies({ f, setF, depSquads, tribes, t, lang, ownTribeName, tribeId }: {
  f: Partial<RoadmapItem>; setF: (fn: (p: Partial<RoadmapItem>) => Partial<RoadmapItem>) => void;
  depSquads: { id: number; label: string }[]; tribes: Tribe[]; t: any; lang: string;
  ownTribeName?: string | null; tribeId?: number | null;
}) {
  const { roadmap } = useI18n();
  // The jalons one can wait on, every tribe, around the jalon's year.
  const [pickable, setPickable] = useState<JalonRef[] | null>(null);
  const year = f.year;
  useEffect(() => {
    if (!year) return;
    api.get<JalonRef[]>(`/api/roadmap-items/pickable?year=${year}${f.id ? `&exclude_id=${f.id}` : ""}`)
      .then(setPickable).catch(() => setPickable([]));
  }, [year, f.id]);
  // The jalon's own initiative tag, to filter on it by default.
  const [ownTag, setOwnTag] = useState<string | null | undefined>(f.initiative_tag ?? undefined);
  useEffect(() => {
    if (!year || !tribeId || !f.initiative_id) { setOwnTag(null); return; }
    api.get<{ id: number; tag: string }[]>(`/api/initiatives?year=${year}&tribe_id=${tribeId}`)
      .then((r) => setOwnTag(r.find((i) => i.id === f.initiative_id)?.tag ?? null)).catch(() => setOwnTag(null));
  }, [year, tribeId, f.initiative_id]);

  const ALL = "";
  const [q, setQ] = useState("");
  const [fTribe, setFTribe] = useState<string>(ownTribeName ?? ALL);
  const [fSquad, setFSquad] = useState<string>(ALL);
  const [fInit, setFInit] = useState<string | null>(null);   // null: not set yet, follows the jalon's own
  const [fNat, setFNat] = useState<string>(ALL);
  useEffect(() => { if (ownTribeName && fTribe === ALL && fSquad === ALL) setFTribe(ownTribeName); }, [ownTribeName]); // eslint-disable-line react-hooks/exhaustive-deps
  // The jalon's own initiative by default, but only when it holds something to
  // pick: an empty table is no start.
  const ownTagUseful = !!ownTag && (pickable ?? []).some((j) => j.initiative_tag === ownTag
    && (fTribe === ALL || j.tribe_name === fTribe));
  const initFilter = fInit ?? (ownTagUseful ? ownTag! : ALL);

  const jalonOf = (id?: number | null) => pickable?.find((j) => j.id === id);
  // A milestone written before the list carries its one dependency in the single fields.
  const deps: Dependency[] = f.dependency_list ?? (
    f.dependency_kind === "squad" && f.dependency_squad_id ? [{ kind: "squad", squad_id: f.dependency_squad_id }]
    : f.dependency_kind === "tribe" && f.dependency_tribe_id ? [{ kind: "tribe", tribe_id: f.dependency_tribe_id }]
    : f.dependencies?.trim() ? [{ kind: "text", text: f.dependencies.trim() }] : []);
  const has = (d: Dependency) => deps.some((x) => x.kind === d.kind && (x.squad_id ?? null) === (d.squad_id ?? null)
    && (x.tribe_id ?? null) === (d.tribe_id ?? null) && (x.jalon_id ?? null) === (d.jalon_id ?? null)
    && (x.text ?? "").toLowerCase() === (d.text ?? "").toLowerCase());
  const setList = (list: Dependency[]) => setF((p) => ({ ...p, dependency_list: list }));
  const toggleJalon = (id: number) => {
    const d: Dependency = { kind: "jalon", jalon_id: id };
    setList(has(d) ? deps.filter((x) => !(x.kind === "jalon" && x.jalon_id === id)) : [...deps, d]);
  };

  // The filters' choices, each narrowed by the ones before it.
  const all = pickable ?? [];
  const uniq = (xs: (string | null | undefined)[]) => [...new Set(xs.filter(Boolean) as string[])].sort((a, b) => a.localeCompare(b));
  const tribeOpts = uniq(all.map((j) => j.tribe_name));
  const inTribe = all.filter((j) => fTribe === ALL || j.tribe_name === fTribe);
  const squadOpts = uniq(inTribe.map((j) => j.squad_name));
  const initOpts = uniq(inTribe.map((j) => j.initiative_tag));
  const needle = q.trim().toLowerCase();
  const myEnd = endOf(f);
  const rows = all
    .filter((j) => fTribe === ALL || j.tribe_name === fTribe)
    .filter((j) => fSquad === ALL || j.squad_name === fSquad)
    .filter((j) => initFilter === ALL || j.initiative_tag === initFilter)
    .filter((j) => fNat === ALL || j.nature === fNat)
    .filter((j) => !needle || `${j.title} ${j.squad_name ?? ""} ${j.tribe_name ?? ""} ${j.initiative_tag ?? ""}`.toLowerCase().includes(needle))
    .sort((a, b) => (Number(a.status === "done") - Number(b.status === "done"))
      || (f.nature === "func" ? Number(a.nature !== "tech") - Number(b.nature !== "tech") : 0)
      || (Number(endOf(a) > myEnd) - Number(endOf(b) > myEnd)) || (endOf(a) - endOf(b)) || a.title.localeCompare(b.title));
  const filtered = fTribe !== ALL || fSquad !== ALL || initFilter !== ALL || fNat !== ALL || !!needle;
  const clear = () => { setFTribe(ALL); setFSquad(ALL); setFInit(ALL); setFNat(ALL); setQ(""); };

  // The other kinds of dependency, each from its button on top: a squad or a
  // tribe (one list), or something outside the app (a name typed).
  const [adding, setAdding] = useState<null | "org" | "ext">(null);
  const [orgPick, setOrgPick] = useState("");
  const [extText, setExtText] = useState("");
  const closeAdd = () => { setAdding(null); setOrgPick(""); setExtText(""); };
  function addOrg() {
    if (orgPick.startsWith("t:")) { const d: Dependency = { kind: "tribe", tribe_id: Number(orgPick.slice(2)) }; if (!has(d)) setList([...deps, d]); }
    if (orgPick.startsWith("s:")) { const d: Dependency = { kind: "squad", squad_id: Number(orgPick.slice(2)) }; if (!has(d)) setList([...deps, d]); }
    closeAdd();
  }
  function addExt() {
    const v = extText.trim().slice(0, 500);
    if (v && !has({ kind: "text", text: v })) setList([...deps, { kind: "text", text: v }]);
    closeAdd();
  }

  // One chosen dependency, said in full.
  function Row({ d, i }: { d: Dependency; i: number }) {
    let kind = d.kind === "text" ? t("jalon.dep_kind_text") : t(`jalon.dep_${d.kind}`);
    let title = d.kind === "squad" ? (depSquads.find((s) => s.id === d.squad_id)?.label ?? d.label ?? "?")
      : d.kind === "tribe" ? (tribes.find((x) => x.id === d.tribe_id)?.name ?? d.label ?? "?")
      : d.kind === "text" ? (d.text ?? "") : (d.jalon_title ?? d.label ?? "?");
    let meta = "", tech = false, late = false;
    if (d.kind === "jalon") {
      const j = jalonOf(d.jalon_id);
      const target = j ? { year: j.year, quarter: j.quarter, month: j.month, status: j.status }
        : d.jalon_year ? { year: d.jalon_year, quarter: d.jalon_quarter ?? 4, month: d.jalon_month, status: d.jalon_status ?? "on_track" } : null;
      if (j) title = j.title;
      tech = (j?.nature ?? d.jalon_nature) === "tech";
      kind = tech ? t("jalon.nature_tech") : t("jalon.dep_jalon");
      if (target) {
        meta = `${j?.squad_name ?? d.jalon_squad ?? "?"}, ${whenLabel(target, lang)}, ${roadmap(target.status ?? "on_track")}`;
        late = depLate(f, target);
      }
    }
    return (
      <li className="dep-row">
        <span className="dep-row-kind" title={tech ? t("jalon.nature_tech_hint") : undefined}>{tech && <><GearIcon />{" "}</>}{kind}</span>
        <span className="dep-row-main">
          <span className="dep-row-title">{title}</span>
          {meta && <span className="dep-row-meta">{meta}</span>}
          {late && <span className="dep-row-late">{t("jalon.dep_late_short")}</span>}
        </span>
        <button type="button" className="btn-ghost btn-sm" aria-label={t("jalon.dep_remove", { name: title })}
                onClick={() => setList(deps.filter((_, k) => k !== i))}>{t("jalon.dep_remove_short")}</button>
      </li>
    );
  }

  const sel = (id: string, label: string, value: string, onChange: (v: string) => void, opts: [string, string][]) => (
    <div className="dep-filter">
      <label htmlFor={id}>{label}</label>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value={ALL}>{t("jalon.dep_f_all")}</option>
        {opts.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </div>
  );
  return (
    <div className="stack" style={{ gap: 14 }}>
      <div>
        <div className="between" style={{ alignItems: "center", gap: 8, marginBottom: 6 }}>
          <div className="dep-label" style={{ margin: 0 }}>{t("jalon.deps_chosen", { n: deps.length })}</div>
          <span className="inline" style={{ gap: 6 }}>
            <button type="button" className="btn-secondary btn-sm" onClick={() => setAdding("org")}>+ {t("jalon.dep_add_org")}</button>
            <button type="button" className="btn-secondary btn-sm" onClick={() => setAdding("ext")}>+ {t("jalon.dep_add_ext")}</button>
          </span>
        </div>
        {deps.length > 0
          ? <ul className="dep-rows">{deps.map((d, i) => <Row key={`${d.kind}-${d.squad_id ?? d.tribe_id ?? d.jalon_id ?? d.text}`} d={d} i={i} />)}</ul>
          : <div className="small muted">{t("jalon.dep_none_hint")}</div>}
      </div>

      <div>
        <div className="dep-label">{t("jalon.dep_pick_jalons")}</div>
        <div className="dep-filters">
          <div className="dep-filter dep-filter-q">
            <label htmlFor="dep-q">{t("jalon.dep_f_search")}</label>
            <input id="dep-q" value={q} placeholder={t("jalon.dep_table_search_ph")} onChange={(e) => setQ(e.target.value)} />
          </div>
          {sel("dep-f-tribe", t("jalon.dep_f_tribe"), fTribe, (v) => { setFTribe(v); setFSquad(ALL); setFInit(ALL); }, tribeOpts.map((x) => [x, x]))}
          {sel("dep-f-squad", t("jalon.dep_f_squad"), fSquad, setFSquad, squadOpts.map((x) => [x, x]))}
          {sel("dep-f-init", t("jalon.dep_f_init"), initFilter, setFInit, initOpts.map((x) => [x, x]))}
          {sel("dep-f-nat", t("jalon.nature"), fNat, setFNat, [["tech", t("jalon.nature_tech")], ["func", t("jalon.nature_func")]])}
        </div>
        <div className="between small muted" style={{ margin: "6px 0" }}>
          <span>{pickable === null ? t("common.loading") : t("jalon.dep_table_count", { n: rows.length })}</span>
          {filtered && <button type="button" className="btn-ghost btn-sm" onClick={clear}>{t("jalon.dep_clear_filters")}</button>}
        </div>
        <div className="dep-table-wrap">
          <table className="dep-table">
            <thead>
              <tr>
                <th style={{ width: 34 }} aria-label={t("jalon.dep_pick_col")}></th>
                <th>{t("jalon.title")}</th>
                <th style={{ width: "24%" }}>{t("jalon.dep_f_squad")}</th>
                <th style={{ width: 86 }}>{t("jalon.dep_when")}</th>
                <th style={{ width: 96 }}>{t("jalon.status")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((j) => {
                const on = has({ kind: "jalon", jalon_id: j.id });
                const late = on && depLate(f, j);
                return (
                  <tr key={j.id} className={on ? "on" : ""} onClick={() => toggleJalon(j.id)}>
                    <td><input type="checkbox" checked={on} onChange={() => toggleJalon(j.id)} onClick={(e) => e.stopPropagation()}
                               aria-label={j.title} /></td>
                    <td>
                      <span className="dep-t-title">
                        {j.nature === "tech" && <><GearIcon title={t("jalon.nature_tech_tip", { def: t("jalon.nature_tech_hint") })} />{" "}</>}
                        {j.title}
                      </span>
                      {j.initiative_tag && <span className="dep-t-sub">{j.initiative_tag}</span>}
                      {late && <span className="dep-row-late">{t("jalon.dep_late_short")}</span>}
                    </td>
                    <td>{j.squad_name}{j.tribe_name && j.tribe_name !== ownTribeName && <span className="dep-t-sub">{j.tribe_name}</span>}</td>
                    <td>{whenLabel(j, lang)}</td>
                    <td>{roadmap(j.status)}</td>
                  </tr>
                );
              })}
              {pickable !== null && rows.length === 0 && (
                <tr><td colSpan={5} className="small muted" style={{ padding: 12 }}>
                  {t("jalon.dep_table_empty")}{" "}
                  {filtered && <button type="button" className="btn-ghost btn-sm" onClick={clear}>{t("jalon.dep_clear_filters")}</button>}
                </td></tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {adding === "org" && createPortal(
        <Modal title={t("jalon.dep_add_org_title")} width={480} onClose={closeAdd}
               footer={<div className="inline" style={{ gap: 8, justifyContent: "flex-end", width: "100%" }}>
                 <button type="button" className="btn-secondary btn-sm" onClick={closeAdd}>{t("action.cancel")}</button>
                 <button type="button" className="btn-sm" disabled={!orgPick} onClick={addOrg}>{t("jalon.dep_add_btn")}</button>
               </div>}>
          <label htmlFor="dep-org">{t("jalon.dep_org_label")}</label>
          <select id="dep-org" autoFocus value={orgPick} onChange={(e) => setOrgPick(e.target.value)}>
            <option value="">{t("jalon.dep_org_pick")}</option>
            <optgroup label={t("jalon.dep_sec_squads")}>
              {depSquads.filter((sq) => !has({ kind: "squad", squad_id: sq.id })).map((sq) => (
                <option key={sq.id} value={`s:${sq.id}`}>{sq.label}</option>
              ))}
            </optgroup>
            <optgroup label={t("jalon.dep_sec_tribes")}>
              {tribes.filter((tr) => !has({ kind: "tribe", tribe_id: tr.id })).map((tr) => (
                <option key={tr.id} value={`t:${tr.id}`}>{tr.name}</option>
              ))}
            </optgroup>
          </select>
          <div className="small muted" style={{ marginTop: 6 }}>{t("jalon.dep_org_hint")}</div>
        </Modal>, document.body)}
      {adding === "ext" && createPortal(
        <Modal title={t("jalon.dep_add_ext_title")} width={480} onClose={closeAdd} dirty={!!extText.trim()}
               footer={<div className="inline" style={{ gap: 8, justifyContent: "flex-end", width: "100%" }}>
                 <button type="button" className="btn-secondary btn-sm" onClick={closeAdd}>{t("action.cancel")}</button>
                 <button type="button" className="btn-sm" disabled={!extText.trim()} onClick={addExt}>{t("jalon.dep_add_btn")}</button>
               </div>}>
          <label htmlFor="dep-ext">{t("jalon.dep_ext_label")}</label>
          <input id="dep-ext" autoFocus maxLength={500} value={extText} placeholder={t("jalon.dep_ext_ph")}
                 onChange={(e) => setExtText(e.target.value)}
                 onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addExt(); } }} />
        </Modal>, document.body)}
    </div>
  );
}

/** "Partir d'un jalon existant": the squad's milestones, newest year first,
 *  searchable; a click starts the new one from it. */
/** The squad's milestones to start a new one from (docs/42): a click carries
 *  everything over. */
function SourceTable({ sources, onPick, t, lang, roadmap }: {
  sources: RoadmapItem[]; onPick: (r: RoadmapItem) => void; t: any; lang: string; roadmap: (s: any) => string;
}) {
  const [q, setQ] = useState("");
  const needle = q.trim().toLowerCase();
  const rows = [...sources]
    .filter((r) => !needle || `${r.title} ${r.initiative_tag ?? ""} ${r.owner ?? ""}`.toLowerCase().includes(needle))
    .sort((a, b) => (b.year - a.year) || (b.quarter - a.quarter) || a.title.localeCompare(b.title));
  return (
      <div className="stack" style={{ gap: 10 }}>
        <input autoFocus value={q} placeholder={t("jalon.dep_table_search_ph")} aria-label={t("jalon.dep_f_search")}
               onChange={(e) => setQ(e.target.value)} />
        <div className="dep-table-wrap">
          <table className="dep-table">
            <thead><tr>
              <th>{t("jalon.title")}</th>
              <th style={{ width: 86 }}>{t("jalon.dep_when")}</th>
              <th style={{ width: 110 }}>{t("jalon.status")}</th>
            </tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} onClick={() => onPick(r)} tabIndex={0}
                    onKeyDown={(e) => { if (e.key === "Enter") onPick(r); }}>
                  <td>
                    <span className="dep-t-title">{r.nature === "tech" && <><GearIcon />{" "}</>}{r.title}</span>
                    {r.initiative_tag && <span className="dep-t-sub">{r.initiative_tag}</span>}
                  </td>
                  <td>{whenLabel(r, lang)}</td>
                  <td>{roadmap(r.status)}</td>
                </tr>
              ))}
              {rows.length === 0 && <tr><td colSpan={3} className="small muted" style={{ padding: 12 }}>{t("jalon.dep_table_empty")}</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
  );
}

/** First step of a milestone (docs/42): what kind of milestone it is. */
function NatureChoice({ value, onPick, t }: { value: "tech" | "func" | null; onPick: (n: "tech" | "func") => void; t: any }) {
  return (
    <div className="nature-cards" role="radiogroup" aria-label={t("jalon.nature")}>
      {(["func", "tech"] as const).map((n) => (
        <button key={n} type="button" role="radio" aria-checked={value === n}
                className={`nature-card${value === n ? " on" : ""}`} onClick={() => onPick(n)}>
          <span className="nature-card-title">{n === "tech" && <><GearIcon />{" "}</>}{t(`jalon.nature_${n}`)}</span>
          <span className="nature-card-desc">{t(`jalon.nature_${n}_hint`)}</span>
        </button>
      ))}
    </div>
  );
}

/**
 * KPI editor: name, trend, current/target/unit per KPI. Read-only mode disables
 * inputs. Only rendered when the squad has KPIs enabled and the module is on.
 */
export function KpisEditor({ squad, onChange, readonly, t, trend }: any) {
  const [name, setName] = useState("");
  const [err, setErr] = useState<string | null>(null);
  // These fields save when one leaves them: say it, or nobody knows it left.
  const [saved, setSaved] = useState(false);
  const trends: Trend[] = ["on_target", "under_pressure", "missed"];
  // Every write reports its failure here instead of an unhandled promise.
  async function run(fn: () => Promise<unknown>) {
    setErr(null);
    try {
      await fn(); onChange();
      setSaved(true); setTimeout(() => setSaved(false), 1800);
    } catch (e) { setErr(errorText(e)); reportSaveError(errorText(e)); }
  }
  // The KPI whose deletion waits for a second click.
  const [deleting, setDeleting] = useState<number | null>(null);
  // A name left blank is refused here, in words, and put back.
  function saveName(input: HTMLInputElement, k: Kpi) {
    const v = input.value.trim();
    if (!v) { setErr(t("entry.kpi_name_required")); input.value = k.name; return; }
    if (v !== k.name) update(k, { name: v });
  }
  // A number field: sent when readable, refused (and put back) when not.
  function saveNumber(input: HTMLInputElement, k: Kpi, key: "current_value" | "target_value") {
    const v = num(input.value);
    if (v === undefined) {
      setErr(t("entry.kpi_bad_number"));
      input.value = k[key] == null ? "" : String(k[key]);
      return;
    }
    if (v === (k[key] ?? null)) return;
    update(k, { [key]: v } as Partial<Kpi>);
  }
  // Parse a numeric input into a number or null (blank / non-numeric -> null).
  // "12,5" is a number in French: accept the comma. An unreadable value is
  // refused with a message instead of silently sent as empty (the value vanished).
  const num = (v: string): number | null | undefined => {
    const x = v.trim().replace(/\s/g, "").replace(",", ".");
    if (x === "") return null;
    const n = Number(x);
    return Number.isNaN(n) ? undefined : n;
  };
  async function add() {
    if (!name.trim()) return;
    await run(async () => {
      await api.post("/api/kpis", { squad_id: squad.id, name: name.trim(), trend_status: "on_target" });
      setName("");
    });
  }
  const update = (k: Kpi, patch: Partial<Kpi>) => run(() => api.put(`/api/kpis/${k.id}`, patch));
  const remove = (k: Kpi) => run(() => api.del(`/api/kpis/${k.id}`));
  return (
    <Card title={t("squad.kpis")} hint={t("entry.kpi_hint")}>
      <>
          {err && <ErrorBanner message={err} />}
          {saved && <div className="small" style={{ color: "var(--green)" }}>{t("common.saved")}</div>}
          {squad.kpis.map((k: Kpi) => (
            <div key={k.id} className="item-row" style={{ flexWrap: "wrap" }}>
              {readonly ? <span className="grow" style={{ minWidth: 140 }}>{k.name}</span> : (
                <input className="grow" style={{ minWidth: 140 }} aria-label={t("entry.kpi_name")} defaultValue={k.name} maxLength={255} onBlur={(e) => saveName(e.target, k)} />
              )}
              <select className="w-auto" style={{ maxWidth: 150 }} value={k.trend_status} disabled={readonly} onChange={(e) => update(k, { trend_status: e.target.value as Trend })}>
                {trends.map((tr) => (<option key={tr} value={tr}>{trend(tr)}</option>))}
              </select>
              <input className="w-auto" style={{ width: 80 }} placeholder={t("kpi.value_ph")} aria-label={t("kpi.value_ph")} disabled={readonly} defaultValue={k.current_value ?? ""} onBlur={(e) => saveNumber(e.target, k, "current_value")} />
              <input className="w-auto" style={{ width: 80 }} placeholder={t("kpi.target_ph")} aria-label={t("kpi.target_ph")} disabled={readonly} defaultValue={k.target_value ?? ""} onBlur={(e) => saveNumber(e.target, k, "target_value")} />
              <input className="w-auto" style={{ width: 80 }} placeholder={t("kpi.unit_ph")} aria-label={t("kpi.unit_ph")} disabled={readonly} maxLength={50} defaultValue={k.unit ?? ""} onBlur={(e) => e.target.value !== (k.unit ?? "") && update(k, { unit: e.target.value || null })} />
              {!readonly && (deleting === k.id ? (
                <span className="inline" style={{ gap: 6 }}>
                  <button className="btn-danger btn-sm" onClick={() => { setDeleting(null); remove(k); }}>{t("action.delete")}</button>
                  <button className="btn-ghost btn-sm" onClick={() => setDeleting(null)}>{t("action.cancel")}</button>
                </span>
              ) : (
                <button className="btn-danger btn-sm" onClick={() => setDeleting(k.id)} aria-label={`${t("action.delete")} ${k.name}`}>✕</button>
              ))}
            </div>
          ))}
          {!readonly && (
            <div className="inline" style={{ marginTop: 8 }}>
              <input placeholder={t("entry.new_kpi")} value={name} onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && add()} />
              <button className="btn-secondary btn-sm" onClick={add}>{t("action.add")}</button>
            </div>
          )}
      </>
    </Card>
  );
}


/* ---- Visual "how to report" intro: a hero line + a 4-step graphic flow ---- */
/**
 * Le bandeau d'entete: quel reporting, pour quelle squad, quelle semaine.
 *
 * La semaine est celle d'aujourd'hui, en numerotation ISO (celle des calendriers
 * d'entreprise), avec ses deux bornes: un numero seul ne se verifie pas, une
 * plage de dates si. L'annee affichee est celle du reporting en cours, qui n'est
 * pas toujours l'annee courante en janvier comme en decembre.
 */
function ReportingHeader({ squad, t, formatDate, freshness }: {
  squad: SquadDetail;
  t: (k: string, v?: any) => string;
  formatDate: (iso?: string | null) => string;
  freshness: (f: any) => string;
}) {
  const now = new Date();
  const { week, monday, sunday } = isoWeekOf(now);
  // Reporting on another year than the current one: the week of today means
  // nothing for it, the year is what is being filled.
  const otherYear = squad.year !== now.getFullYear();
  return (
    <div className="reporting-banner">
      <div className="rb-main">
        <div className="rb-eyebrow">{t("entry.header_eyebrow")}</div>
        <div className="rb-title">{squad.name}</div>
        <div className="rb-sub">
          {otherYear ? t("entry.header_other_year", { year: squad.year }) : t("entry.header_week", {
            week,
            from: formatDate(monday.toISOString()),
            to: formatDate(sunday.toISOString()),
          })}
        </div>
      </div>
      <div className="rb-side">
        <div className="rb-chip">
          <span className="rb-chip-label">{t("entry.header_year")}</span>
          <span className="rb-chip-value">{squad.year}</span>
        </div>
        <div className="rb-chip">
          <span className="rb-chip-label">{t("entry.header_today")}</span>
          <span className="rb-chip-value">{formatDate(now.toISOString())}</span>
        </div>
        <div className="rb-chip">
          <span className="rb-chip-label">{t("entry.last_submit")}</span>
          <span className="rb-chip-value">{freshness(squad.freshness)}</span>
        </div>
      </div>
    </div>
  );
}

/** Le numero de semaine ISO d'une date, et les lundi/dimanche qui l'encadrent.
 *
 *  ISO parce que c'est la numerotation des calendriers d'entreprise: la semaine
 *  commence le lundi et la semaine 1 est celle qui contient le premier jeudi de
 *  l'annee. Compter autrement donnerait un numero different de celui que porte
 *  l'invitation du comite. */
function isoWeekOf(d: Date): { week: number; monday: Date; sunday: Date } {
  const t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  const dayOfWeek = t.getUTCDay() || 7;          // dimanche vaut 7, pas 0
  const monday = new Date(t);
  monday.setUTCDate(t.getUTCDate() - (dayOfWeek - 1));
  const sunday = new Date(monday);
  sunday.setUTCDate(monday.getUTCDate() + 6);
  // Le jeudi de la semaine decide de l'annee a laquelle elle appartient.
  const thursday = new Date(t);
  thursday.setUTCDate(t.getUTCDate() + 4 - dayOfWeek);
  const jan1 = new Date(Date.UTC(thursday.getUTCFullYear(), 0, 1));
  const week = Math.ceil(((thursday.getTime() - jan1.getTime()) / 86400000 + 1) / 7);
  return { week, monday, sunday };
}


