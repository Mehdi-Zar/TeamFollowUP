# 01 - Product Overview

## Vision

**TeamFollowUP** gives a tribe (a group of squads in a scaled-Agile organization) a single,
trustworthy place to consolidate and steer delivery: where each squad stands on its dated
initiatives and quarterly roadmap, what is blocked or at risk, and what was decided in the last
review (COPIL). It replaces scattered spreadsheets and slide decks with a live, role-aware product.

## Value proposition

- **One source of truth** for squad health, initiatives and roadmap across the whole tribe, plus a
  confidential OTD menu for the dated commitments that weigh on the squad leaders' bonus.
- **Low-friction reporting** for squad leaders (guided entry, auto-captured progress timeline).
- **Decision support** for tribe leaders / management: dashboard, attention list, weekly review,
  COPIL presentation mode, and one-click HTML/PPTX exports (incl. a "Global Roadmap" swimlane deck).
  An admin can upload a **PowerPoint template** (Admin > Appearance) that every PPTX export is then built
  on, so decks inherit the organisation's master slides, theme and branding.
- **Configurable governance**: turn modules on/off, and control which persona can access which section.

## Personas

| Persona (role) | Goals | Primary surfaces |
|----------------|-------|------------------|
| **Admin** | Configure the whole platform, manage tribes/users/personas, audit | Admin, all sections |
| **Tribe leader** | Steer the tribe, manage initiatives, set the OTD, run COPIL, manage squads | Dashboard (incl. Initiatives tab), Review, My squads, Roadmap, OTD |
| **Squad leader** | Report squad roadmap/progress/KPIs weekly, set up their squads (team, budget, committees, contributors), declare the delivery of their squads' OTD | Reporting (Saisie), My squads, OTD |
| **Contributor** | Fill in and submit the reporting of the squads they are named on | Reporting (Saisie) |
| **Member** | Stay informed (dashboard, roadmap, org, feed) | Dashboard, Roadmap, Org, Feed |
| *Custom persona* | Admin-defined, capability-scoped (e.g. "Auditor", "Stakeholder") | Per granted capabilities |

## Scope

In scope: tribe/squad org modelling, yearly initiatives (one short tag per subject, transverse to the
squads), quarterly roadmap (milestones/jalons with EA/GA stage and dependencies), confidential dated
commitments (OTD), KPIs, progress-review timeline, COPIL review + action items, feed,
org chart, notifications, weekly report scheduling and exports (HTML/PPTX; CSV for absences),
monthly steering-committee reporting (Steerco one-pager), i18n (FR/EN).

Out of scope (today): real-time collaboration, external ticketing sync (Jira/ADO), per-tenant data
isolation beyond tribe scoping, mobile native apps.

## Capability / feature matrix

| Feature | Module flag | Capability gate | Notes |
|---------|-------------|-----------------|-------|
| Dashboard | `dashboard` | `dashboard` | tribe-scoped for non-admins |
| Roadmap (matrix view) | `squad_content.roadmap` | `roadmap` | in-app swimlane, one lane per initiative tag + export |
| Initiatives (dashboard tab) | `dashboard` | `dashboard` | yearly subjects of the tribe named by a tag; created on the fly by whoever reports for a squad, renamed, merged, take milestones moved from another initiative, carried over to N+1 and deleted (empty only) by the tribe leader, see [41](41-refonte-initiatives-jalons-otd.md) |
| Org chart | `org` | `org` | view all tribes; edit = tribe/admin |
| Feed | `feed` (+reactions/replies/pin/kinds) | `feed` | post scope = leaders/everyone |
| Reporting (Saisie) | `reporting` | `reporting` | the squad's leader, co-leaders and contributors fill it in; leading a squad opens it whatever the persona |
| OTD (dated commitments) | - | role only: admin, tribe leader, squad leader and co-leaders | confidential menu `/otd` with its own export (Excel, HTML, PPTX); one OTD per jalon, set by the tribe leader, delivery declared by the squad's leaders; in no report, mail, snapshot or dashboard, see [36](36-statut-des-otd.md) |
| KPIs | `squad_content.kpis` | via reporting | per-squad on/off |
| Review (COPIL) | `review` (+notes/weekly_report) | `review` | timeline + actions + presentation mode |
| Comitologie (committees) | `committees` (off by default) | via reporting | squad leaders declare recurring governance meetings; tribe-leader oversight |
| Steerco (steering committee) | `steerco` (off by default) | Steerco leaders (tribe leader by default, designated users, admin); read with `steerco` (closed by default) | a menu of its own: one slide per **platform**, monthly snapshots entered by the Steerco leaders on a platforms x months board, validated then sent as a pack; auto-built KPI one-pager (HTML/PPTX), see [15](15-steerco.md) |
| Customer Success | `customer_success` (off by default) | CS leaders (tribe leader by default, designated users, admin), CS contributors of the tribe (full project CRUD) and per project; read with `customer_success` (closed by default) | the projects a CS team delivers: card, dated journal, points to follow, dashboard, finances (billing schedule, run, cost and margin, yearly budget, Excel export, CS leaders only), recap mail sent as a diffusion of Reports by email, see [37](37-customer-success.md); a 30-day bin, a backup file restorable project by project and an automatic copy to a GCS bucket, see [38](38-sauvegarde-customer-success.md) |
| My squads | - | `mysquads` (navigation only, see [05](05-security.md)) | management for tribe/squad leaders; the actions are guarded by role and ownership, not by the capability |
| Exports (HTML/PPTX) | via section modules | via section gates | dashboard, weekly, roadmap & dependencies decks (`/api/reports/*`); each deck laid out by its scope's template |
| Studio des exports | - | `exports` (on by default for admin and tribe leader) | templates per scope (organisation, tribe, squad, platform) with live preview, versions, locks, themes and files; what one changes follows the role (squad leader: simple mode), see [35](35-studio-des-exports.md) |
| Weekly report (HTML/PPTX/email) | `review.weekly_report` | - | scheduled + on-demand |
| Notifications | `notifications` (inapp/email) | - | bell + preferences |
| Leave / absences | `leaves` (+overlap_alert, +remote) | `leaves` | team calendar, per-tribe approval, CSV; visible to all (tribe-scoped). "On site / Remote" view: usual remote week, one-day changes, recap per day and per squad (ADR 0021) |
| Getting started | `getting_started` | - | onboarding |

Modules are toggled in **Admin > Modules**; capabilities per persona in **Admin > Personas**.

## Key business rules (explicit)

- **OTD status is derived, not entered**: on track, at risk, late or delivered, from the one milestone
  it commits on and its committed date (a declared delivery wins; OTDs from before 5.0 are frozen).
  The OTD is confidential: only its own menu shows it. Squad objectives were retired (see
  [31](31-coherence-saisie-et-reporting.md)); [ADR-0007](adr/0007-derived-objective-status.md) is kept for history.
- **Squad health is quarter-scoped**: a squad's status (`blocked`/`at_risk`/`on_track`) is computed
  from its roadmap items in a quarter - there is no ambiguous all-time status.
- **Milestone (jalon) belongs to one initiative** of its squad's tribe and year, has a mandatory quarter
  and an optional month inside it, a mandatory EA/GA release stage and optional dependencies that can
  target a squad, a tribe, or be free text; cross-squad dependencies surface on the target squad.
- **Quarter progress is derived from the milestones**; a squad only flags a quarter as "not concerned"
  (N/A) when it started later in the year.
- **Progress timeline is auto-captured** on meaningful edits (coalesced), weekly, and on review notes.
- **Admin persona always retains access**; deleting a custom persona reassigns its users to `member`.
</content>
