# 03 - Data Model & Dictionary

PostgreSQL, SQLAlchemy 2 ORM (`backend/app/models.py`), migrations in `backend/alembic/versions`.
28 tables. Configuration is **not** in dedicated tables - it lives as JSON blobs in `app_settings`
(see [ADR-0004](adr/0004-app-settings-json-config.md)).

## Entity-Relationship Diagram

```mermaid
erDiagram
  TRIBES ||--o{ SQUADS : has
  TRIBES ||--o{ USERS : "home tribe"
  TRIBES ||--o{ ORG_NODES : "org chart"
  TRIBES ||--o{ FEED_POSTS : scopes
  TRIBES ||--o{ INITIATIVES : "strategic initiatives"
  TRIBES ||--o{ OTDS : "budget commitments"
  SQUADS ||--o{ OBJECTIVES : has
  SQUADS ||--o{ ROADMAP_ITEMS : has
  SQUADS ||--o{ QUARTER_PROGRESS : has
  SQUADS ||--o{ KPIS : has
  SQUADS ||--o{ MEMBERS : has
  SQUADS ||--o{ REPORT_SNAPSHOTS : has
  SQUADS ||--o{ REVIEW_ACTIONS : has
  SQUADS ||--o{ SQUAD_BUDGETS : "budget/year"
  SQUADS ||--o{ KEY_MESSAGES : "exec messages"
  SQUADS ||--o{ COMMITTEES : "comitologie"
  PLATFORMS ||--o{ STEERCO_ENTRIES : "monthly steerco snapshot"
  TRIBES ||--o{ STEERCO_LEADERS : "designated steerco leaders"
  TRIBES ||--o{ CS_PROJECTS : "customer success projects"
  CS_PROJECTS ||--o{ CS_JOURNAL : "dated journal"
  CS_PROJECTS ||--o{ CS_ITEMS : "points to follow"
  INITIATIVES ||--o{ OBJECTIVES : "contributes to"
  OBJECTIVES ||--o{ ROADMAP_ITEMS : "jalons"
  OTDS ||--o{ ROADMAP_ITEMS : groups
  USERS  ||--o{ SQUADS : leads
  USERS  ||--o{ MEMBERS : "linked account"
  MEMBERS ||--o{ MEMBERS : "reports to"
  ROADMAP_ITEMS }o--o| SQUADS : "depends on (squad)"
  ROADMAP_ITEMS }o--o| TRIBES : "depends on (tribe)"
  FEED_POSTS ||--o{ FEED_REPLIES : has
  FEED_POSTS ||--o{ FEED_REACTIONS : has
  USERS ||--o{ NOTIFICATIONS : receives
  USERS ||--o{ REPORT_SUBSCRIPTIONS : owns
  USERS ||--o{ AUDIT_LOG : performs
  API_KEYS }o--o| TRIBES : "scoped to (opt.)"
```

## Data dictionary (key columns)

| Table | Key columns | Notes |
|-------|-------------|-------|
| **tribes** | id, name, description, display_order, created_at, **leaves_require_approval**, **leaves_overlap_threshold** | tenant-ish scope unit; last two configure the leave workflow per tribe |
| **users** | id, email (uniq), display_name, **role** (str), **status** (pending/active/disabled), tribe_id→tribes, auth_subject, is_break_glass, password_hash, notify_tweets/replies, email_notifications, subscribe_weekly_report, report_interval_days, report_last_sent_at, last_login_at | `role` = built-in or **custom persona key** (free string); only `active` accounts may log in |
| **squads** | id, tribe_id→tribes, name, description, leader_user_id→users, display_order, **kpis_enabled**, **budget_enabled**, **squad_type** (product/transverse), **products (JSON)**, **hardware (JSON)** | `squad_type` est **inerte**: il annonce un style de reporting (roadmap pour `product`, initiatives et OTD pour `transverse`) qu'aucun ecran ne lit. Il a quitte le formulaire de « Mes squads » pour ne plus passer pour un reglage actif, la colonne restant en base et l'import continuant de la remplir. La colonne `steerco_enabled` a disparu en 4.0 : l'API expose `steerco_platforms`, les plateformes du pack dont la squad est une squad concernee (voir [15](15-steerco.md)) |
| **squad_coleaders** | squad_id→squads, user_id→users (both ON DELETE CASCADE), pk(squad, user) | co-leaders of a squad: the same rights as `leader_user_id` over that squad, without being its named leader. One helper (`deps.leads_this_squad`) is the single definition, so a right cannot be opened in one screen and forgotten in another |
| **members** | id, squad_id→squads, full_name, role_title, user_id→users, manager_id→members (self), display_order, **allocation_pct** (0-100, 100 = plein temps) | org chart of a squad; `role_title` se choisit dans `general.member_roles` (Administration > Parametres) ou se saisit en « Autre » |
| **org_nodes** | id, tribe_id→tribes, parent_id→self, title, person_name, squad_id→squads, display_order | editable tribe org chart |
| **initiatives** | id, tribe_id→tribes, year, title, description, squad_id→squads (assigned), owner (free text), deadline, display_order, is_active | strategic initiative set by the tribe leader; read-only below |
| **otds** | id, tribe_id→tribes, year, title, description, **budget_ref**, **committed_date**, owner_user_id→users, display_order, **scope** (management\|squad), **squad_id→squads**, **initial_committed_date**, **declared_status** / declared_on / declared_note, **cancelled_at** / cancel_reason, **carried_from_id→otds**, created_at | engagement date. `scope` dit qui le possede: `management` est fixe par le tribe leader (comportement historique, valeur des lignes existantes), `squad` est pris par le squad leader sur une squad qu'il dirige. La portee est fixee a la creation et ne se modifie pas: un squad leader qui pourrait basculer son engagement en `management` s'attribuerait un droit d'ecriture sur un objet du tribe leader. Chaque portee a son propre lien vers les jalons (`otd_id` contre `squad_otd_id`); le statut reste derive, sauf trois faits ecrits sur l'OTD (annulation, livraison declaree avec sa date par le reporting de la squad, report sur l'annee suivante) : voir [36](36-statut-des-otd.md) |
| **objectives** | id, squad_id→squads, year, title, description, **target_date** (deadline), rag_status (stored default; **derived on read**), weight, is_active, **initiative_id→initiatives** | status computed, not authoritative in column |
| **roadmap_items** | id, squad_id→squads, year, quarter (1-4), title, **theme** (lane), **release_stage** (EA\|GA\|NP\|OT, NP = hors produit, OT = autre nomme dans **release_stage_other**; seuls EA et GA font un tag), description, success_criteria, user_benefit, dependencies (text), **dependency_kind** (text/squad/tribe), dependency_squad_id→squads, dependency_tribe_id→tribes, risks, owner, status (on_track/at_risk/blocked/done), **done_at** (pose au passage a « done »), display_order, **objective_id→objectives**, **initiative_id→initiatives**, **otd_id→otds**, **squad_otd_id→otds** | le "jalon". `initiative_id` dit quelle initiative il sert, et c'est ce que la frise des exports suit. Le chemin passait par `objective_id`, dont aucun ecran ne posait le maillon suivant: toute frise montrait des lignes d'initiative vides. `objective_id` reste, il dit a quel objectif le jalon repond, ce qui n'est pas la meme question. Les deux liens d'engagement sont distincts parce qu'un jalon sert en general les deux a la fois: avec un lien unique, le dernier qui rattache defaisait le travail de l'autre sans le lui dire. Depuis 3.0.0 ils se choisissent aussi depuis le jalon (deux listes deroulantes): c'est la meme colonne, vue de l'autre cote |
| **quarter_progress** | id, squad_id→squads, year, quarter, progress_pct, comment, **not_applicable**, **uniq(squad,year,quarter)** | annual % = mean of the quarters that have milestones (`status.annual_mean`); `not_applicable` = trimestre sans jalon qui ne concerne pas la squad, affiche N/A (`status.quarter_na`) |
| **kpis** | id, squad_id→squads, name, unit, target_value, current_value, trend_status (on_target/under_pressure/missed), comment | |
| **report_snapshots** | id, squad_id→squads, submitted_by_user_id→users, submitted_at, **payload (JSON)**, cycle_label | immutable submission snapshots. Le payload porte de quoi comparer deux soumissions **et** rejouer un document date (objectifs, jalons avec leurs rattachements d'engagement, avancement, KPI, engagements OTD, initiatives, messages cles, moral, statut). Pas le budget: la saisie se lit par tout utilisateur qui voit la squad, ses chiffres non. Voir [29](29-versions-des-documents.md) |
| **squad_budgets** | id, squad_id→squads, year, **total / spent / forecast** (Numeric), comment, updated_at, **uniq(squad,year)** | opt-in per squad (`budget_enabled`); visible to admin + tribe leader + own squad leader; on-track/overrun derived |
| **key_messages** | id, squad_id→squads, year, **kind** (success/alert/risk), text, display_order, created_at, created_by_user_id→users | curated executive messages under the roadmap |
| **committees** | id, squad_id→squads, name, objective, **frequency** (+frequency_other), day_of_week, time_of_day, duration_minutes, participants, is_active, display_order | recurring governance meetings ("comitologie"); standing, not year-scoped |
| **platforms** | id, tribe_id→tribes (ON DELETE CASCADE), name, description, display_order, steerco_enabled, **template (JSON)**, **uniq(tribe,name)** | what the steering committee looks at: one platform, one slide. `template` lists the slide's KPI cards (with sub-metrics), SLA columns and display choice; since 4.0 the items have no owner. See [15](15-steerco.md) |
| **platform_contributors** | platform_id→platforms, squad_id→squads (both ON DELETE CASCADE), pk(platform, squad) | the squads concerned by a platform (optional since 4.0: their key messages feed the events step, the platform shows on their page). Many-to-many: a squad may serve several platforms |
| **steerco_entries** | id, platform_id→platforms (ON DELETE CASCADE), **period** ("YYYY-MM"), **data (JSON)**, updated_at, updated_by_user_id→users, **status** (draft\|validated), **version**, validated_at, validated_by_user_id→users, revised_at, **uniq(platform,period)** | one monthly steering-committee snapshot (KPI counts, the month's SLA per COTS, incident count, events), positional against the platform's template. Raw values only: variations, SLA colours and the calendar-year charts (January to December) are derived at render time. See [15](15-steerco.md) |
| **steerco_leaders** | id, user_id→users (ON DELETE CASCADE), tribe_id→tribes (ON DELETE CASCADE), **excluded**, created_at, created_by_user_id→users (SET NULL), **uniq(user,tribe)** | the designated Steerco leaders of a tribe (ADR 0018). The tribe leader has no row: they are one by default, and an `excluded` row (admin only) withdraws it |
| **cs_leaders** | id, user_id→users (ON DELETE CASCADE), tribe_id→tribes (ON DELETE CASCADE), **excluded**, **kind** (`leader` or `editor`, migration 0057: a CS leader, or a CS contributor who creates, updates and deletes the tribe's projects), created_at, created_by_user_id→users (SET NULL), **uniq(user,tribe)** | who runs a tribe's Customer Success projects (ADR 0020), same shape as `steerco_leaders`: the tribe leader holds it by default without a row, `excluded` takes it away. See [37](37-customer-success.md) |
| **cs_projects** | id, tribe_id→tribes (ON DELETE CASCADE), title, client, requesters, **stage**, health (green/amber/red: a status, the colour follows), planned_delivery, actual_delivery, build_amount (the price), discount_value + discount_kind (pct/amount: a discount on the price; the net price is computed, and the billing figures and exports count it), billing (todo/invoiced/paid: where the billing of the price stands; follows the schedule once there is one, see `cs_billing_lines`), cost_code, **days_estimated**, **days_spent** (migration 0058: the team's time, valued at the tribe's internal day rate), **links (JSON)**, notes, created_at, updated_at, created_by_user_id→users (SET NULL), **uid** (UUID, unique: the identity a backup file is matched on), **deleted_at** + deleted_by_user_id→users (SET NULL) (the bin: set on delete, purged after 30 days, see [38](38-sauvegarde-customer-success.md)) | a project the CS team delivers. A project with `deleted_at` is left out of every screen, export, recap and contributor right. Flat: client and people are free text. `stage` is a key of the tribe's stage list (`app_settings['cs:<tribe_id>']`, see `app/csconfig.py`). The blocker, next action, last contact and badges are computed, never stored |
| **cs_contributors** | id, user_id→users (ON DELETE CASCADE), project_id→cs_projects (ON DELETE CASCADE), created_at, **uniq(user,project)** | who fills in one project without running the topic |
| **cs_journal** | id, project_id→cs_projects (ON DELETE CASCADE), **entry_date**, kind (request/decision/proposal/delivery/reminder/blocker/note), people, text, **links (JSON)**, **in_recap**, created_at, created_by_user_id→users (SET NULL) | one dated event; `entry_date` is typed (past dates rebuild the history), `in_recap` puts it in the recap mail |
| **cs_items** | id, project_id→cs_projects (ON DELETE CASCADE), kind (action/risk/blocker), label, owner, due, opened_on, **done**, done_on, created_at | a point to follow: an open blocker makes the project "Blocked", the open action due first is its next action |
| **cs_billing_lines** | id, project_id→cs_projects (ON DELETE CASCADE), **kind** (build/run), label, **amount** (excl. VAT), planned_on, **status** (todo/invoiced/paid), invoiced_on, paid_on, invoice_ref, created_at | one instalment of a project's billing schedule (migration 0058, ADR 0023). A price gets a default build instalment; a run is one instalment a month. Read by the CS leaders only, see [37](37-customer-success.md) section 6 |
| **cs_expenses** | id, project_id→cs_projects (ON DELETE CASCADE), label, **amount** (excl. VAT), spent_on, created_at | an external expense of a project (licence, subcontracting, hardware), part of its cost and margin. The tribe's day rate, margin target and yearly targets are in `app_settings['csfin:<tribe_id>']` |
| **report_baselines** | **scope_key (PK)** (global/tribe:id/sub:id), **signature (JSON)**, updated_at | last-emailed report state, diffed to compute "what changed" per recipient |
| **api_keys** | id, name, **prefix** (uniq, public handle), **key_hash** (argon2), **scopes (JSON)**, tribe_id→tribes (NULL = all), created_by_user_id, created_at, expires_at, last_used_at, revoked_at | machine credentials for the read-only API (Admin → API); secret shown once |
| **feed_posts** | id, tribe_id→tribes, author_user_id→users, content, kind (incident/info/success), squad_id→squads, is_pinned, created_at | |
| **feed_replies** | id, post_id→feed_posts, author_user_id→users, content, created_at | |
| **feed_reactions** | id, post_id→feed_posts, user_id→users, kind (like/ack), **uniq(post,user,kind)** | |
| **notifications** | id, user_id→users, kind (tweet/reply), actor_name, excerpt, link, is_read, created_at | in-app bell |
| **report_subscriptions** | id, user_id→users, squad_id→squads (nullable=dashboard scope), interval_days, last_sent_at, **uniq(user,squad)** | retiree : les anciens abonnements personnels, conserves en base mais plus lus (les envois se reglent par l'admin, voir [30](30-rapports-notifications-et-droits.md)) |
| **leave_types** | id, label, color, display_order, is_active, **requires_detail** | configurable absence categories (admin); `requires_detail` prompts a free-text precision (default "Autre") |
| **leaves** | id, user_id→users, tribe_id→tribes (denormalised at creation), type_id→leave_types, start_date, end_date, **start_half/end_half**, **detail** (public precision), comment (private motif), **status** (pending/approved/rejected/cancelled), created_by_user_id, decided_by_user_id, decided_at, decision_comment | one declared absence; type public, motif private |
| **remote_patterns** | id, user_id→users (unique, cascade), **weekdays** (JSON, 0 = Monday), updated_at, updated_by_user_id | usual remote week of a person (ADR 0021); no row = always on site |
| **remote_days** | id, user_id→users (cascade), **day**, **location** (remote/onsite), created_at, created_by_user_id; unique (user_id, day) | change to the usual week for one day (ADR 0021) |
| **app_settings** | **key (PK)**, value (Text/JSON) | config store (see below) |
| **audit_log** | id, user_id→users, action, entity, entity_id, timestamp, **detail (JSON)** | append-only audit trail |

### Dependances d'un jalon (migration 0044)

| Table | Key columns | Notes |
|---|---|---|
| **roadmap_dependencies** | id, item_id→roadmap_items (cascade), position, kind (squad\|tribe\|text), squad_id→squads, tribe_id→tribes, text | toutes les dependances d'un jalon, dans l'ordre; plusieurs tribes, squads et textes. Les colonnes `dependency_*` de `roadmap_items` gardent la premiere, pour les saisies figees et les clients qui n'en lisent qu'une. La suppression d'une squad ou d'une tribe garde la dependance en texte, sous son nom |

### Studio des exports (migration 0043, voir [35](35-studio-des-exports.md))

| Table | Key columns | Notes |
|---|---|---|
| **export_assets** | id, kind (pptx\|image), filename, mime, size, sha256, data, tribe_id→tribes (null = organisation), created_by_user_id→users | masques, images, slides a importer; verifies par leur contenu |
| **export_themes** | id, name, config (JSON: palette, font, font_scale), master_asset_id→export_assets, tribe_id→tribes | habillage d'un document |
| **export_templates** | id, doc_kind, name, scope_type (global\|tribe\|squad\|platform), scope_id, parent_id→export_templates, mode (root\|derived\|detached), system, shared, draft (JSON), draft_locks (JSON), published_version_id | un modele derive stocke un patch par identifiants de sections et de blocs, jamais par position; `system` = Standard, non modifiable |
| **export_template_versions** | id, template_id→export_templates, number, spec, locks, comment, created_by_user_id | chaque publication; comparer et restaurer |
| **export_assignments** | id, doc_kind, scope_key (global, tribe:N, squad:N, platform:N), template_id | unique (doc_kind, scope_key); la portee la plus proche l'emporte |

## `app_settings` configuration keys

| Key | Owner module | Contents |
|-----|--------------|----------|
| `general` | `generalconfig.py` | app_name, app_subtitle, default_lang, default_year, staleness_threshold_days, feed_post_scope, feed_retention_days |
| `modules` | `modulesconfig.py` | module on/off + sub-feature flags |
| `personas` | `personasconfig.py` | persona → capability matrix (+ custom personas) |
| `smtp` | `smtpconfig.py` | SMTP host/port/credentials/enabled |
| `weekly_report` | `reportconfig.py` | enabled, recipients, weekday, hour, since_days, last_sent_week |
| `auth_config` | `authconfig.py` | OIDC/SAML runtime toggles |
| `trust` | `trustconfig.py` | the trusted-authority store, roots and intermediates, merged with the public roots into the outbound trust bundle under `CERT_DIR` |
| `log_export` | `logexportconfig.py` | audit-log export configuration |
| `change_notify` / `change_notify_state` | `changeconfig.py` | change-notification config + send state |
| `log_level` | `logbuffer.py` | runtime log level set in Admin → Ops with "persist", re-applied at boot (single value, not JSON) |
| `pptx_template` | `pptxtpl.py` | optional uploaded `.pptx` (base64 + filename/size/when/who); when set, every PPTX export is built on it so decks carry the org's master slides, theme and branding |
| `staleness_threshold_days` | `deps.py` | legacy single-value key (also editable in Admin) |

## Data lifecycle notes

- **Snapshots** (`report_snapshots`) are write-once on cycle submission; never mutated → reliable history.
- **Derived, not stored**: `objectives.rag_status` is overridden on read by `status.objective_status()`;
  OTD on-time status and budget on-track/overrun are likewise derived on read.
- **Steerco one-pagers are never persisted**: the document is rebuilt from the report year's
  `steerco_entries` on every render, so the cards, the annual SLA average and the charts (which always
  start in January) cannot drift apart. Anything a client stores by hand in `data` (a trend, an SLA
  colour) is recomputed and ignored.
- **Cascade deletes**: a squad cascades to its objectives/roadmap/quarter_progress/kpis/members/
  snapshots/budgets/key_messages/committees (ORM `cascade="all, delete-orphan"`). Org nodes & feed posts
  referencing a deleted squad are detached (FK set null), not deleted. `steerco_entries` cascades at
  the **database** level (`ON DELETE CASCADE`), not via an ORM relationship.
- **Leaves**: an absence is visible to everyone in the person's tribe (admins: all) - the *type* and
  *detail* are public, the *comment* (motif) only to the person, their squad/tribe leader and admins.
  Approval is required or not per tribe (`tribes.leaves_require_approval`); a manager filing for self or
  others auto-approves. Day count = calendar days adjusted for half-days (weekends/holidays not excluded).
- **Retention**: feed posts can be auto-pruned by `feed_retention_days` (0 = keep all); audit_log by
  `AUDIT_RETENTION_DAYS` (0 = keep forever).

## Integrity gaps (tracked)

- `users.role` is a free string (custom personas). There is **no FK** to a personas table (personas
  live in `app_settings`), so an orphaned role is possible if config is edited out-of-band; the admin
  PUT reassigns orphans to `member`. See [10](10-tech-debt-and-risk-register.md) TD-DATA-1.
- `objectives.rag_status` column is retained but unauthoritative - potential confusion (TD-DATA-2).
</content>
