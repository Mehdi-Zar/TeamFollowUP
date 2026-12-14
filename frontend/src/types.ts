/**
 * Shared domain types mirroring the backend API contract (FastAPI/Pydantic
 * schemas). One place for the shapes exchanged over HTTP, so pages, hooks and
 * the API client stay type-safe and in sync with the server.
 */

// Built-in roles plus any admin-created custom persona key.
// `(string & {})` keeps the literal autocomplete while still allowing any string.
export type Role = "admin" | "tribe_leader" | "squad_leader" | "contributor" | "member" | (string & {});

/** Section-level access flags (persona capabilities) gating the main nav areas. */
export type Capability = "dashboard" | "roadmap" | "org" | "feed" | "reporting" | "mysquads" | "leaves" | "exports" | "steerco" | "customer_success";

/** One milestone (jalon) rendered inside a roadmap matrix cell. */
export interface RoadmapCellItem {
  title: string;
  status: RoadmapStatus;
  owner?: string | null;
  stage?: string | null;
  /** 1..12 when the jalon names its month inside the quarter. */
  month?: number | null;
  initiative_id?: number | null;
  /** The tag of its initiative: the roadmap shows one lane per tag. */
  initiative_tag?: string | null;
  initiative_title?: string | null;
  dependency?: string | null;
  id?: number;
  /** docs/42: 'tech' | 'func', null when written before 5.2 (to qualify). */
  nature?: JalonNature | null;
  /** The jalons this one waits on, with late when one does not hold. */
  waits?: JalonWait[];
}
export type JalonNature = "tech" | "func";
/** A jalon waited on, short (roadmap matrix). */
export interface JalonWait {
  id: number; title: string; squad: string; year: number; quarter: number;
  month?: number | null; status: RoadmapStatus; nature?: JalonNature | null; late: boolean;
}
/** A jalon seen from another one: to pick as a dependency, or waiting on it. */
export interface JalonRef {
  id: number; title: string; squad_id: number; squad_name?: string | null; tribe_name?: string | null;
  initiative_tag?: string | null; year: number; quarter: number; month?: number | null;
  status: RoadmapStatus; nature?: JalonNature | null; late: boolean;
}
/** A quarter column of the roadmap matrix: completion % plus its milestones. */
export interface RoadmapMatrixQuarter { q: number; pct: number; na?: boolean; items: RoadmapCellItem[]; }
/** A squad row of the roadmap matrix: annual % and the four quarter columns. */
export interface RoadmapMatrixSquad { squad_id: number; name: string; annual_pct: number; quarters: RoadmapMatrixQuarter[]; }
/** A tribe grouping of squad rows in the roadmap matrix. */
export interface RoadmapMatrixTribe { tribe_id: number | null; tribe_name: string; squads: RoadmapMatrixSquad[]; }
/** Top-level roadmap matrix payload for a given year and scope (tribe/all). */
export interface RoadmapMatrix { year: number; scope_name: string; tribes: RoadmapMatrixTribe[]; }

/** A persona (built-in role or custom) and the section capabilities it grants. */
export interface Persona {
  key: string;
  label: string;
  builtin: boolean;
  caps: Record<string, boolean>;
  /** Administration tabs handed to this persona (tribe leader only). */
  admin_tabs?: string[];
}

/** Resolved permissions for the current user: what admin surfaces they may open,
 *  which roles they can assign, and their section capabilities. */
export interface Permissions {
  role: Role;
  tribe_id: number | null;
  can_access_admin: boolean;
  admin_tabs: string[];
  assignable_roles: Role[];
  can_create_tribe: boolean;
  can_manage_users: boolean;
  can_review_access?: boolean;
  pending_access_count?: number;
  capabilities?: Record<string, boolean>;
}
/** Red/Amber/Green health used by the traffic-light UI. */
export type Rag = "green" | "amber" | "red";
/** Lifecycle status of a roadmap milestone (jalon). */
export type RoadmapStatus = "not_started" | "on_track" | "at_risk" | "blocked" | "done";
/** Aggregated health of a squad within a quarter (no "done" state). */
export type QuarterHealth = "on_track" | "at_risk" | "blocked";
/** KPI trend against target. */
export type Trend = "on_target" | "under_pressure" | "missed";
/** How a milestone dependency is expressed: free text, on a squad, or a tribe. */
export type DependencyKind = "text" | "squad" | "tribe" | "jalon";
/** Release stage of a milestone: Early Access or General Availability. */
/** EA / GA: a product release, drawn as a tag. NP: not a product release (a
 *  security committee, an audit). OT: other, named in release_stage_other. */
export type ReleaseStage = "EA" | "GA" | "NP" | "OT";
/** The tag a stage draws: EA and GA only. */
export const stageTag = (s?: string | null) => (s === "EA" || s === "GA" ? s : null);
/** Delivery status of an OTD commitment. */
export type OtdStatus = "on_track" | "at_risk" | "late" | "delivered" | "delivered_late"
  | "not_delivered" | "cancelled" | "unscoped";
/** A status declared by hand, for an OTD whose story happened before the tool. */
export type OtdDeclared = "delivered" | "delivered_late" | "not_delivered";

/** A jalon as listed under its initiative. */
export interface InitiativeJalon {
  id: number; title: string; squad_id: number; squad_name: string;
  year: number; quarter: number; month?: number | null;
  status: RoadmapStatus; release_stage: ReleaseStage;
}

/** An initiative (docs/41): a subject of the year of a tribe, named by a short
 *  tag (unique in the tribe and the year), across squads. Every jalon belongs to one. */
export interface Initiative {
  id: number;
  tribe_id: number;
  year: number;
  tag: string;
  title: string;
  description?: string | null;
  display_order: number;
  is_active: boolean;
  /** Created by the 5.0 migration from a former theme or initiative: to review. */
  needs_review?: boolean;
  carried_from_id?: number | null;
  carried_to_id?: number | null;
  jalon_count?: number;
  progress?: number;
  squads?: string[];
  jalons?: InitiativeJalon[];
}

/** The jalon an OTD is posed on, as the OTD menu shows it. */
export interface OtdJalon {
  id: number; title: string; year: number; quarter: number; month?: number | null;
  status: RoadmapStatus; release_stage?: string | null;
  planned_end: string; done_at?: string | null;
  initiative_tag?: string | null; initiative_title?: string | null;
}

/** What an OTD of the former model kept on the day of the migration (frozen). */
export interface OtdFrozenSnapshot {
  scope?: "management" | "squad";
  status?: OtdStatus;
  reasons?: string[];
  frozen_on?: string;
  owner?: string | null;
  squads?: string[];
  jalons?: { id?: number; title: string; year: number; quarter: number; status?: string; squad?: string }[];
}

/** An OTD (docs/41): the management's commitment on the date of ONE jalon.
 *  Confidential: only /api/otds returns it, to the admin, the tribe leader and
 *  the leader and co-leaders of its squad. */
export interface Otd {
  id: number;
  tribe_id: number;
  year: number;
  label: string;
  description?: string | null;
  budget_ref?: string | null;
  squad_id?: number | null;
  squad_name?: string | null;
  committed_date?: string | null;
  /** The first committed date, when it moved since. */
  initial_committed_date?: string | null;
  shift_days: number;
  status: OtdStatus;
  /** Why it has this status (keys of otd.reason.*). */
  reasons: string[];
  declared_status?: OtdDeclared | null;
  declared_on?: string | null;
  declared_note?: string | null;
  cancelled_at?: string | null;
  cancel_reason?: string | null;
  frozen: boolean;
  frozen_snapshot?: OtdFrozenSnapshot | null;
  jalon?: OtdJalon | null;
  can_edit?: boolean;
  can_declare?: boolean;
}

/** GET /api/otds: the OTDs the caller may see, with the OTD rate. */
export interface OtdList {
  year: number;
  items: Otd[];
  rate: { due: number; on_time: number; pct: number | null };
  can_create: boolean;
}

/** A jalon an OTD can be posed on (it has none yet). */
export interface OtdCandidate {
  id: number; title: string; squad_id: number; squad_name: string;
  year: number; quarter: number; month?: number | null; status: RoadmapStatus;
  initiative_tag?: string | null;
}

/** Account lifecycle for SSO-provisioned users: awaiting approval, active, or revoked. */
export type AccessStatus = "pending" | "active" | "disabled";

/** An application user / account. */
export interface User {
  id: number;
  email: string;
  display_name: string;
  role: Role;
  status?: AccessStatus;
  tribe_id?: number | null;
  is_break_glass: boolean;
  last_login_at?: string | null;
  created_at?: string | null;
  /** "Don't show the getting-started guide at startup", kept on the account. */
  hide_getting_started?: boolean;
  /** GET /api/auth/me only: no licence opens this account's tribe (licensing.py). */
  licence_blocked?: boolean;
}

/** A pending SSO access request awaiting a manager's approval. */
export interface AccessRequest {
  id: number;
  email: string;
  display_name: string;
  role: Role;
  auth_subject?: string | null;
  created_at?: string | null;
  last_login_at?: string | null;
  /** The tribe the request belongs to (docs/05) and where that comes from:
   *  the account, the organisation (a team line with the e-mail), or what the
   *  person declared while waiting. Null: nobody knows yet, administrators only. */
  request_tribe_id?: number | null;
  request_tribe?: string | null;
  request_squad_id?: number | null;
  request_squad?: string | null;
  request_source?: "account" | "org" | "declared" | null;
}

/** One line of the access history: an SSO arrival, or the decision taken on it.
 *  Read from the audit trail, which is the only place that records who decided. */
export interface AccessHistoryEntry {
  id: number;
  action: "access.approve" | "access.deny" | "user.provisioned.oidc" | "user.provisioned.saml";
  at: string;
  actor?: string | null;
  /** The person the entry is about, by name (the address only when unnamed). */
  name?: string | null;
  email?: string | null;
  role?: Role | null;
  tribe?: string | null;
  squad?: string | null;
  status?: string | null;
}

/** Data backing the access-review screen: pending requests plus the choices
 *  (roles, squads, tribes) available to the reviewer within their scope. */
/** Un compte deja decide, tel que l'ecran des acces le reprend: son etat, et de
 *  quoi decider a nouveau. `is_self` empeche de se revoquer soi-meme. */
export interface ManagedAccount {
  id: number;
  email: string;
  display_name: string;
  role: Role;
  status: AccessStatus;
  tribe_id?: number | null;
  tribe?: string | null;
  last_login_at?: string | null;
  is_self: boolean;
}

export interface AccessOptions {
  requests: AccessRequest[];
  roles: Role[];
  can_deny: boolean;
  tribe_locked: boolean;
  squads: { id: number; name: string; tribe_id: number }[];
  tribes: { id: number; name: string }[];
}

/** A tribe: the top organizational unit grouping squads. */
export interface Tribe {
  id: number;
  name: string;
  description?: string | null;
  display_order: number;
}

/** Minimal identity of a squad/tribe leader for display. */
export interface LeaderInfo {
  id?: number | null;
  display_name?: string | null;
  email?: string | null;
}

/** How recently a squad submitted its reporting, and whether it's now stale
 *  (older than the configured threshold). Drives the "data perimée" badge. */
export interface Freshness {
  last_submitted_at: string | null;
  age_days: number | null;
  is_stale: boolean;
  threshold_days: number;
  never_submitted: boolean;
}

/** Roll-up tallies of a squad's objectives (by RAG) and milestones (by status). */
export interface Counts {
  roadmap_total: number;
  roadmap_done: number;
  roadmap_blocked: number;
  roadmap_at_risk: number;
  roadmap_on_track: number;
}

/** A roadmap milestone (jalon): a quarterly deliverable with status, ownership,
 *  dependencies and links up to an objective/OTD. The main reporting unit. */
export interface RoadmapItem {
  id: number;
  squad_id: number;
  year: number;
  quarter: number;
  title: string;
  /** 1..12, inside the quarter, when known. */
  month?: number | null;
  release_stage: ReleaseStage;
  release_stage_other?: string | null;
  /** docs/42: mandatory at creation; null on older jalons (to qualify). */
  nature?: JalonNature | null;
  /** How many jalons wait on this one. */
  dependents_count?: number;
  description?: string | null;
  success_criteria?: string | null;
  user_benefit?: string | null;
  dependencies?: string | null;
  dependency_kind?: DependencyKind | null;
  dependency_squad_id?: number | null;
  dependency_tribe_id?: number | null;
  dependency_label?: string | null;
  /** Every dependency (several squads, tribes, free texts); the first is mirrored above. */
  dependency_list?: Dependency[];
  risks?: string | null;
  owner?: string | null;
  status: RoadmapStatus;
  display_order: number;
  /** Mandatory since 5.0: every jalon belongs to an initiative of its tribe and year. */
  initiative_id: number;
  initiative_tag?: string | null;
  initiative_title?: string | null;
}

/** One dependency of a milestone: a squad, a tribe, or free text. */
export interface Dependency {
  kind: "squad" | "tribe" | "jalon" | "text";
  squad_id?: number | null;
  tribe_id?: number | null;
  jalon_id?: number | null;
  text?: string | null;
  label?: string | null;
  jalon_title?: string | null;
  jalon_squad?: string | null;
  jalon_year?: number | null;
  jalon_quarter?: number | null;
  jalon_month?: number | null;
  jalon_status?: RoadmapStatus | null;
  jalon_nature?: JalonNature | null;
  late?: boolean;
}

/** An incoming dependency: a milestone in another squad that relies on this one. */
export interface DependentItem {
  squad_id: number;
  squad_name: string;
  tribe_name?: string | null;
  year: number;
  quarter: number;
  title: string;
  status: RoadmapStatus;
  via: DependencyKind;
  /** via 'jalon' (docs/42): which of this squad's jalons is waited on, and whether it holds. */
  jalon_title?: string | null;
  late?: boolean;
}

/** A squad KPI with target/current values and a trend status. */
export interface Kpi {
  id: number;
  squad_id: number;
  name: string;
  unit?: string | null;
  target_value?: number | null;
  current_value?: number | null;
  trend_status: Trend;
  comment?: string | null;
}

/** A person on a squad's team; `manager_id` builds the reporting hierarchy. */
export interface Member {
  id: number;
  squad_id: number;
  full_name: string;
  role_title?: string | null;
  /** Key to the login account: the link (user_id) is made from it. */
  email?: string | null;
  user_id?: number | null;
  manager_id?: number | null;
  display_order: number;
  /** Share of the person's time on this squad (100 = full time). */
  allocation_pct?: number;
}

/** A squad: the delivery unit within a tribe, with its leader and feature flags. */
export interface Squad {
  id: number;
  tribe_id: number;
  name: string;
  description?: string | null;
  leader_user_id?: number | null;
  /** Same rights as the leader over this squad, without being its named leader. */
  co_leader_user_ids?: number[];
  /** Who fills in the reporting beside the leadership. */
  contributor_user_ids?: number[];
  /** Moral declare par l'equipe: good | mixed | bad, avec sa date. */
  mood?: "good" | "mixed" | "bad" | null;
  mood_at?: string | null;
  mood_comment?: string | null;
  display_order: number;
  kpis_enabled: boolean;
  /** The Steerco platforms (in the pack) this squad is linked to, by name. */
  steerco_platforms?: string[];
  budget_enabled?: boolean;
  products?: string[];
  hardware?: string[];
}

/** Category of a hand-curated key message shown on a squad. */
export type KeyMessageKind = "success" | "alert" | "risk";

/** A short, manually curated highlight/alert/risk on a squad for a given year. */
export interface KeyMessage {
  id: number;
  squad_id: number;
  year: number;
  kind: KeyMessageKind;
  text: string;
  display_order: number;
  created_at: string;
  /** The submission that carried it; null while its reporting is open. */
  snapshot_id?: number | null;
}

/** How often a committee meets (`other` = free text in `frequency_other`). */
export type CommitteeFrequency =
  | "daily" | "weekly" | "biweekly" | "per_sprint" | "monthly" | "quarterly" | "yearly" | "on_demand" | "other";
export type Weekday = "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun";

/** A recurring committee/ceremony owned by a squad (cadence, day, participants). */
export interface Committee {
  id: number;
  squad_id: number;
  name: string;
  objective?: string | null;
  frequency: CommitteeFrequency;
  frequency_other?: string | null;
  day_of_week?: Weekday | null;
  time_of_day?: string | null;
  duration_minutes?: number | null;
  participants?: string | null;
  is_active: boolean;
  display_order: number;
}

/** Budget health derived from spend/forecast vs. the total envelope. */
export type BudgetStatus = "on_track" | "at_risk" | "over";

/** A squad's budget: envelope, spend-to-date, forecast and derived overrun.
 *  The `*_pct`/overrun fields are computed server-side for display. */
export interface Budget {
  total?: number | null;
  spent?: number | null;
  forecast?: number | null;
  comment?: string | null;
  status: BudgetStatus;
  spent_pct?: number | null;
  forecast_pct?: number | null;
  overrun: number;
  overrun_pct: number;
  updated_at?: string | null;
}

/** Per-quarter progress cell: the percentage derived from the jalons. */
export interface QuarterCell {
  progress_pct: number;
  /** The squad is not concerned by this quarter (no jalons): N/A, not 0 %. */
  not_applicable?: boolean;
}

/** Full squad payload for the detail page: base squad plus all its nested
 *  content (objectives, roadmap, KPIs, members, messages, committees, budget). */
export interface SquadDetail extends Squad {
  leader?: LeaderInfo | null;
  /** Identities of the co-leaders, for display next to the leader. */
  co_leaders?: LeaderInfo[];
  /** Identities of the contributors (they do the squad's reporting). */
  contributors?: LeaderInfo[];
  year: number;
  annual_progress: number;
  freshness: Freshness;
  counts: Counts;
  quarter_progress: Record<string, QuarterCell>;
  roadmap_items: RoadmapItem[];
  kpis: Kpi[];
  members: Member[];
  key_messages: KeyMessage[];
  committees: Committee[];
  budget?: Budget | null;
}

/** Milestone counts by status for a quarter, used in dashboard breakdowns. */
export interface Breakdown {
  total: number;
  on_track: number;
  at_risk: number;
  blocked: number;
  done: number;
}

/** Compact squad summary shown as a card on the dashboard, with risk ranking
 *  (worst-first ordering) and per-quarter progress. */
export interface SquadCard {
  squad_id: number;
  name: string;
  /** Moral declare par l'equipe, affiche en tete de carte. */
  mood?: "good" | "mixed" | "bad" | null;
  mood_at?: string | null;
  tribe_id: number;
  tribe_name?: string | null;
  leader?: LeaderInfo | null;
  annual_progress: number;
  risk_rank: number;
  focus_quarter?: number | null;
  quarter_progress: Record<string, number>;
  /** Quarters the squad is not concerned by (shown N/A). */
  quarter_na?: number[];
  quarter_breakdowns: Record<string, Breakdown>;
  blocked_count: number;
  at_risk_count: number;
  late_dep_count?: number;
  counts: Counts;
  members_count: number;
  freshness: Freshness;
}

/** The enable/disable map for every feature module and its sub-features,
 *  toggled by admins to show/hide UI and gate routes. */
export interface ModulesConfig {
  dashboard: { enabled: boolean };
  org: { enabled: boolean };
  reporting: { enabled: boolean };
  feed: { enabled: boolean; reactions: boolean; replies: boolean; pin: boolean; kinds: boolean };
  review: { enabled: boolean; weekly_report: boolean };
  squad_content: { enabled: boolean; roadmap: boolean; kpis: boolean };
  committees: { enabled: boolean };
  steerco: { enabled: boolean };
  customer_success: { enabled: boolean };
  notifications: { enabled: boolean; inapp: boolean; email: boolean };
  getting_started: { enabled: boolean };
  leaves: { enabled: boolean; overlap_alert: boolean; remote: boolean };
}

/** Any valid top-level module name (keys of {@link ModulesConfig}). */
export type ModuleKey = keyof ModulesConfig;

// ---- Leaves / absences ----
/** Approval lifecycle of a leave request. */
export type LeaveStatus = "pending" | "approved" | "rejected" | "cancelled";

/** A configurable leave/absence type (label, colour, whether detail is required). */
export interface LeaveType {
  id: number;
  label: string;
  color: string;
  display_order: number;
  is_active: boolean;
  requires_detail: boolean;
}

/** A single leave/absence entry, including half-day flags, computed `days`,
 *  and decision metadata plus per-viewer `can_edit`/`can_decide` permissions. */
export interface Leave {
  id: number;
  user_id: number;
  user_name: string;
  tribe_id?: number | null;
  type_id: number;
  type_label: string;
  type_color: string;
  type_requires_detail?: boolean;
  detail?: string | null;
  start_date: string;  // ISO date
  end_date: string;    // ISO date
  start_half: boolean;
  end_half: boolean;
  days: number;
  status: LeaveStatus;
  comment?: string | null;
  created_at?: string | null;
  decided_by_name?: string | null;
  decided_at?: string | null;
  decision_comment?: string | null;
  can_edit: boolean;
  can_decide: boolean;
}

/** Per-tribe leave settings: whether approval is required and the overlap
 *  alert threshold (max people off the same day before warning). */
export interface LeaveConfig {
  tribe_id: number;
  tribe_name: string;
  require_approval: boolean;
  overlap_threshold: number;
}

/** A day flagged by the overlap alert: who is off and how many, per squad. */
export interface LeaveOverlapDay {
  squad_id: number;
  squad_name: string;
  day: string;
  count: number;
  names: string[];
}


/** Public (unauthenticated-safe) app configuration: branding, defaults, feed
 *  rules and the module map. Fetched into the config context. */
export interface PublicConfig {
  /** The release number (backend/VERSION), shown on the login page and in the sidebar. */
  version?: string;
  app_name: string;
  app_subtitle: string;
  default_lang: "fr" | "en";
  /** May everyone pick their own language? Off: the instance reads in default_lang. */
  lang_switch?: boolean;
  default_year: number;
  feed_post_scope: "leaders" | "everyone";
  /** The org chart's views in their order (Admin > Settings); the first opens by default. */
  org_views?: ("tree" | "list")[];
  /** The roles a squad member is given from (Admin > Settings), plus "other" typed in. */
  member_roles?: string[];
  smtp_enabled: boolean;
  modules: ModulesConfig;
  /** Couleurs, logos, typographie et densite (voir app/branding.py). */
  branding?: Branding;
}

/** One tribe's licence (app/licensing.py). */
export type LicenceState = "none" | "valid" | "expiring" | "grace" | "expired";
export interface Licence {
  id: string | null;
  customer: string | null;
  tribe: string;
  issued: string | null;
  expires: string | null;
  grace_days: number;
  grace_until: string | null;
  days_left: number | null;
  state: LicenceState;
}

/** GET /api/admin/licence: every tribe and its licence, plus the licences no
 *  tribe carries the name of. */
export interface LicenceStatus {
  tribes: { id: number; name: string; state: LicenceState; open: boolean; licence: Licence | null }[];
  unmatched: Licence[];
  open_count: number;
  alert: boolean;
}

/** A single in-app notification (new feed post or a reply to the user). */
export interface Notif {
  id: number;
  kind: "tweet" | "reply";
  actor_name?: string | null;
  excerpt?: string | null;
  link?: string | null;
  is_read: boolean;
  created_at: string;
}

/** The notifications feed plus the unread badge count. */
export interface NotificationsResponse {
  unread_count: number;
  items: Notif[];
}

/** The current user's notification/subscription preferences. */
export interface Preferences {
  notify_tweets: boolean;
  notify_replies: boolean;
  email_notifications: boolean;
}

/** Top-line dashboard KPIs across the visible scope. */
export interface DashboardSummary {
  squads_total: number;
  blocked_jalons: number;
  at_risk_jalons: number;
  /** docs/42: jalons waiting on a jalon that does not hold. */
  late_dep_jalons?: number;
  squads_stale: number;
  avg_progress: number;
}

/** Full dashboard payload: summary KPIs plus one card per squad, for `year`. */
export interface DashboardOut {
  year: number;
  current_year: number;
  current_quarter: number;
  summary: DashboardSummary;
  cards: SquadCard[];
}

/** Metadata of an immutable reporting snapshot created on submission. */
export interface SnapshotMeta {
  id: number;
  squad_id: number;
  submitted_by_user_id?: number | null;
  submitted_by_name?: string | null;
  submitted_at: string;
  cycle_label: string;
}

/** A node in the org chart tree: a squad or a person/role, with children. */
export interface OrgNode {
  id: number;
  parent_id?: number | null;
  title: string;
  person_name?: string | null;
  squad_id?: number | null;
  squad_status?: QuarterHealth | null;
  display_order: number;
  children: OrgNode[];
}

/** A tribe's org chart: metadata plus the root-level nodes of its tree. */
export interface TribeOrg {
  tribe_id: number;
  tribe_name: string;
  squads_count: number;
  tree: OrgNode[];
}

/** One audit-log entry (who did what to which entity, when).
 *  user_email / user_name are resolved server-side and stay null when the acting
 *  account has since been deleted: the trail outlives its authors on purpose. */
export interface AuditEntry {
  id: number;
  user_id?: number | null;
  user_email?: string | null;
  user_name?: string | null;
  action: string;
  entity?: string | null;
  entity_id?: string | null;
  timestamp: string;
  detail?: any;
}

/** One page of audit entries. `total` counts the filtered set, not the page, so
 *  the screen can say how much it is not showing. */
export interface AuditPage {
  items: AuditEntry[];
  total: number;
  limit: number;
  offset: number;
}

/** L'apparence choisie par le deploiement, telle que la page l'applique.
 *  `css` porte les variables CSS deja validees cote serveur (une couleur part
 *  dans une feuille de style, elle ne peut pas etre une chaine libre). */
export interface Branding {
  css: Record<string, string>;
  logo?: string;
  favicon?: string;
  login_background?: string;
  density?: "comfortable" | "compact";
}

/** One way in, as the sign-in page should present it. */
export interface LoginMethod {
  key: "oidc" | "saml" | "password";
  enabled: boolean;
  label?: string;
  hint?: string;
  logo?: string;
  primary?: boolean;
}

/** What the sign-in page needs to draw itself. The two `*_enabled` flags stay for
 *  the screens that only ask "is SSO on"; `methods` is what the page renders, in
 *  order, with the wording and logo the deployment chose. */
export interface AuthConfig {
  oidc_enabled: boolean;
  saml_enabled: boolean;
  intro?: string;
  methods?: LoginMethod[];
  /** visible | collapsed (behind a link) | secret (only with the secret link). */
  password_mode?: "visible" | "collapsed" | "secret";
}

// ---- Feed (tweet zone) ----
/** Category of a feed post. */
export type FeedKind = "incident" | "info" | "success";
/** The reactions a user can leave on a feed post. */
export type ReactionKind = "like" | "ack";

/** Minimal author identity attached to feed posts and replies. */
export interface AuthorInfo {
  id?: number | null;
  display_name?: string | null;
  role?: string | null;
}

/** A reply under a feed post. */
export interface FeedReply {
  id: number;
  content: string;
  created_at: string;
  author: AuthorInfo;
}

/** A feed (tweet zone) post: content, optional squad tag, replies, and reaction
 *  counts plus the current user's own reactions (`my_reactions`). */
export interface FeedPost {
  id: number;
  content: string;
  kind: FeedKind;
  squad_id?: number | null;
  squad_name?: string | null;
  is_pinned: boolean;
  created_at: string;
  author: AuthorInfo;
  replies: FeedReply[];
  reactions: Record<string, number>;
  my_reactions: string[];
  can_delete?: boolean;
  can_pin?: boolean;
}

