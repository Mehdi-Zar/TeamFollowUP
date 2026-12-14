# 04 - API Reference

All endpoints are under `/api`. Humans authenticate with a **signed session cookie** (sent
automatically by the SPA with `credentials: include`). Machines authenticate with an **API key**
(`Authorization: Bearer trt_…`) on the read-only routes that opted in - see *Machine access* below.
The live, always-accurate contract is the FastAPI-generated **OpenAPI** at `/openapi.json` and
Swagger UI at `/docs` (linked from **Administration → API**, with a step-by-step guide). Swagger
exposes an **Authorize** button (`ApiKeyAuth`): paste an API key and it is sent as
`Authorization: Bearer …` on every "Try it out" call; a logged-in admin's session cookie is also
sent automatically (same origin). This page is a curated map.

## Conventions / guards

| Guard | Meaning |
|-------|---------|
| `get_current_user` | 401 if no valid session (**cookie only** - an API key is refused) |
| `require_admin` | role == admin |
| `require_tribe_or_admin` | admin or tribe_leader |
| `require_writer` | admin / tribe_leader / squad_leader |
| `require_module(m[,feature])` | 404 if the module/feature is disabled |
| `require_capability(cap)` | 403 if the caller's persona lacks the section capability |
| `caller(scope, capability)` | cookie **or** API key: a human is gated by `capability`, a key by `scope` |
| `assert_can_edit_squad` | admin/tribe, or the squad's leader |
| `assert_tribe_scope` | resource must be within the caller's tribe (non-admin) |

## Machine access (API keys)

Keys are minted in **Administration → API** (ADR-0011). They are **read-only**: a key can never
write, and can never reach `/api/admin/*`. A route is reachable by a key only if it declares
`caller(...)` - every other route stays cookie-only, so key auth is opt-in per route, never global.

```bash
curl -H "Authorization: Bearer trt_ab12cd34_<secret>" \
     "https://tribe.example/api/reports/dashboard.pptx?since_days=7" -o dashboard.pptx
```

| Scope | Opens |
|---|---|
| `dashboard:read` | `GET /api/reports/dashboard.{html,pptx}` |
| `roadmap:read` | `GET /api/reports/roadmap.{html,pptx}`, `GET /api/reports/dependencies.{html,pptx}` |
| `reports:read` | `GET /api/reports/weekly.{html,pptx}` |
| `org:read` | reserved for the org exports |
| `budget:read` | **modifier, not a route**: without it, budget figures are stripped from every document served to the key |

A key also carries a **tribe scope** (or "all tribes"). Out-of-scope data is `404`, not `403` - it
is invisible, not merely forbidden.

Responses: `401` unknown/expired/revoked key (or no credential at all), `403` valid key without the
required scope.

## Endpoint map (by router)

### auth (`/api/auth`)
`GET /config`; `POST /login`; `POST /logout`; `GET /me`; `GET /me/permissions` (role, admin tabs,
assignable roles, **capabilities**, impersonation); OIDC: `GET /oidc/login`,`GET /oidc/callback`;
SAML: `GET /saml/metadata`,`GET /saml/login`,`POST /saml/acs`; `POST /impersonate`; `POST /stop-impersonation`

### tribes (`/api/tribes`)
`GET ""`; `GET /org-overview`; `GET /people`; `POST ""` (admin); `PUT /{id}`; `DELETE /{id}` (admin)

`GET /people` lists the active accounts one may name in a field. `scope=tribe` (default,
mail recipients): everyone for an admin, one's own tribe for anyone else. `scope=all`
(owners, committee participants, people of the org chart): every active account; the
email of someone outside one's tribe is left out unless the caller is an admin.
`GET /squad-names` lists every squad of the application (id, name, tribe), for the
pickers that may name any squad (a milestone's dependency). Both feed the pick-or-type
fields.

### squads (`/api/squads`)
`GET ""`; `GET /{id}` (detail); `GET /{id}/dependents`; `GET /{id}/roadmap.pptx`; `GET /{id}/roadmap.html`;
`POST ""`; `PUT /{id}`; `DELETE /{id}`; `PUT /{id}/quarter-progress`.

`PUT /{id}/quarter-progress` (`{year, quarter, not_applicable}`) only says whether a
quarter concerns the squad ("non concerne", shown N/A rather than 0 %). 409 on a quarter
that has milestones. The percentage is derived from that quarter's milestones
(`status.year_progress`) and is never typed; the quarter comment is gone since 5.0.
Whoever reports for the squad. `co_leader_user_ids` on `PUT /{id}` replaces the squad's co-leaders
(structural: tribe leader or admin).

### dashboard (`/api/dashboard`)
`GET ""` - consolidated cards + summary. Gated by module `dashboard` + capability `dashboard`.

### roadmapview (`/api/roadmap`)
`GET /matrix` - in-app global roadmap matrix. Gated by `squad_content.roadmap` module + `roadmap` capability.

### org (`/api/org`)  - module `org` + capability `org`
`GET ""`; `POST ""`; `PUT /{id}`; `DELETE /{id}` (edit = tribe/admin)

### initiatives (`/api/initiatives`)
`GET ""?tribe_id=&year=` - les initiatives de l'annee (tag, titre, description), chacune
avec ses jalons, ses squads, son avancement et `needs_review` (reprise 0059); un admin
choisit la tribe, les autres lisent la leur.
`POST ""` - une nouvelle initiative (`tribe_id`, `year`, `tag` de 40 caracteres au plus,
`title`, `description`) : le tribe leader, l'admin, ou toute personne qui fait le reporting
d'une squad de la tribe (creation a la volee depuis la fenetre d'un jalon), 403 sinon.
Le tag est unique dans la tribe et l'annee, sans tenir compte de la casse ni des accents
(409).
`PUT /{id}` - renommer, decrire; enregistrer leve `needs_review`.
`POST /{id}/merge` (`{into_id}`) - deplace tous les jalons dans une autre initiative de la
meme tribe et de la meme annee, puis supprime celle-ci.
`POST /{id}/jalons` (`{jalon_ids}`) - rattache ces jalons a cette initiative, un par un
depuis la fiche d'une initiative. Chaque jalon doit deja etre sous une initiative de la meme
tribe et de la meme annee (400 sinon, 404 pour un jalon inconnu).
`POST /{id}/carry` (`{copy_open_jalons}`) - reconduit l'initiative sur l'annee suivante
(tag, titre, description, lien `carried_from_id`); avec `copy_open_jalons`, chaque jalon
non termine est copie au Q1 de l'annee suivante, l'original restant dans son annee. 409 si
elle est deja reconduite ou si le tag est pris.
`DELETE /{id}` - seulement une initiative sans jalon (409 sinon : on la fusionne).
`GET /report.html`, `GET /report.pptx` - la liste des initiatives en document.
Renommer, fusionner, reaffecter un jalon, reconduire et supprimer : tribe leader ou admin.
Tout est audite (`initiative.create|update|merge|move_jalons|carry|delete`). La personne qui
fait la saisie rattache aussi un jalon a son initiative sur le jalon (`initiative_id`,
ci-dessous).

### otds (`/api/otds`) - confidentiel
L'OTD est l'engagement du management sur la date d'**un** jalon. Il compte dans le bonus
du squad leader : ce routeur est le **seul** qui en dise quelque chose, et aucune autre
route (squads, roadmap, rapports, studio, saisies figees, mails, notifications) ne renvoie
d'information d'OTD. Voir [36](36-statut-des-otd.md) et ADR 0026.

`GET ""?year=&squad_id=&tribe_id=` - les OTD que l'appelant peut voir, avec leur jalon,
leur statut derive et ses raisons, et le taux OTD (`rate`); `can_create` dit si le bouton
de creation s'affiche. Liste vide pour qui ne voit aucun OTD.
`GET /access` - `{visible, manage}` : le menu OTD existe-t-il pour l'appelant.
`GET /candidate-jalons?year=&tribe_id=` - les jalons sans OTD sur lesquels en poser un
(tribe leader de sa tribe, admin).
`GET /export.{xlsx|html|pptx}?year=&squad_id=&lang=` - l'export du menu OTD, limite a ce
que la liste montre a l'appelant (`app/otdexport.py`).
`GET /{id}` - un OTD.
`POST ""` (`{roadmap_item_id, committed_date, description, budget_ref}`) - pose un OTD sur
un jalon : tribe leader de la tribe du jalon ou admin. 409 si le jalon en porte deja un.
`PUT /{id}` - deplacer la date (la date initiale est gardee), decrire, annuler avec un
motif (`cancelled`, `cancel_reason`) ou retablir : tribe leader ou admin. 409 sur la date
d'un OTD fige.
`PUT /{id}/delivery` (`{delivered_on}` ou `{not_delivered}`, `note`; ni l'un ni l'autre
revient au statut calcule) - declarer la livraison : leader et co-leaders de la squad de
l'OTD, tribe leader, admin; OTD figes compris.
`DELETE /{id}` - retire l'OTD, le jalon reste : tribe leader ou admin.

Qui voit : l'admin tout, le tribe leader sa tribe, le squad leader et les co-leaders les
OTD des squads qu'ils menent. Pour tout autre, `GET /{id}`, `PUT` et `DELETE` repondent
**404**, pas 403, pour ne pas confirmer qu'un OTD existe. Toutes les ecritures sont
auditees (`otd.create|update|delivery|delete`).

Les OTD d'avant 5.0 sont `frozen` : pas de jalon, leur portee, leurs squads, leurs jalons
et leur statut du jour de la migration dans `frozen_snapshot`. Leur date ne se modifie
plus; la livraison se declare toujours.

Disparues en 5.0 : `PUT /api/otds/{id}/jalons`, `PUT /api/initiatives/{id}/jalons`,
`GET /api/initiatives/candidate-jalons`, `GET /api/roadmap-items/themes`, la portee
(`scope`) et le report automatique d'une annee sur l'autre.

### roadmap (`/api/roadmap-items`) - module `squad_content.roadmap`
`POST ""`; `PUT /{id}`; `DELETE /{id}` (writer + can-edit-squad). Normalizes EA/GA + dependency.

`initiative_id` est **obligatoire** : une initiative de la tribe de la squad et de l'annee du jalon (400 sinon). Changer l'annee d'un jalon demande une initiative de cette annee. `month` (1 a 12) est facultatif et doit tomber dans le trimestre (422); un jalon change de trimestre perd un mois qui n'y tombe plus. Le champ `theme` n'existe plus. La reponse porte `initiative_tag` et `initiative_title`, et **aucun** champ d'OTD. `DELETE` repond 409 tant que le jalon porte un OTD : le tribe leader le retire d'abord.

`dependency_list` (`[{kind: squad|tribe|text, squad_id, tribe_id, text}]`) donne toutes les dependances d'un jalon (20 au plus, doublons et la squad elle-meme ignores); quand il est envoye, il remplace les champs `dependency_*`, qui gardent la premiere. Sans lui, les champs `dependency_*` d'un ancien client donnent une liste d'une entree. La reponse porte `dependency_list` avec un `label` par entree, et `dependency_label` les joint.

Depuis 5.2 (docs/42) : `nature` (`tech`\|`func`) est **obligatoire** a la creation (422 sinon) et facultatif a la modification; la reponse la rend `null` pour un jalon d'avant 5.2 (« a qualifier »). `dependency_list` accepte `{kind: "jalon", jalon_id}` : un jalon de toute tribu (400 s'il n'existe pas, 422 si le lien ferme une boucle, ignore s'il vise le jalon lui-meme). Une entree de type jalon revient avec `jalon_title`, `jalon_squad`, `jalon_year`, `jalon_quarter`, `jalon_month`, `jalon_status`, `jalon_nature` et `late` (le jalon attendu est prevu plus tard, a risque ou bloque). La reponse porte aussi `dependents_count`. `GET /pickable?year=&exclude_id=` (writer) liste les jalons que l'on peut attendre, sur l'annee et les deux voisines; `GET /{id}/dependents` liste les jalons qui attendent celui-ci, chacun avec `late`. `DELETE` d'un jalon attendu passe ces dependances en texte.

### exports (`/api/exports`) - Studio des exports, voir [35](35-studio-des-exports.md)
`GET /catalog`; `GET|POST /templates`; `GET|PUT|DELETE /templates/{id}`; `POST /templates/{id}/publish|detach|restore`; `GET /templates/{id}/compare?a=&b=`; `GET /templates/{id}/file`; `POST /templates/import`; `GET|PUT /assignments`; `GET /effective`; `GET|POST /themes`, `PUT|DELETE /themes/{id}`; `GET|POST /assets`, `GET /assets/{id}/raw|slides`, `DELETE /assets/{id}`; `POST /preview`; `POST /render?fmt=pptx|html`; `GET /document.html`.

Toutes ces routes demandent la capacite `exports` (Administration > Personas), sauf `/document.html`. Concevoir suit ensuite `exportstore.can_design`. Apercu et rendu passent par les memes gates que l'export du document. Les routes d'export PPTX existantes acceptent `template_id`.

### kpis (`/api/kpis`) - module `squad_content.kpis`
`POST ""`; `PUT /{id}`; `DELETE /{id}`

### members (`/api/members`)
`POST ""`; `PUT /{id}`; `DELETE /{id}`

### snapshots (`/api/squads/{id}/snapshots`) - module `reporting`
`POST ""` (submit cycle); `GET ""`; `GET /{snapId}`; `GET /{snapId}/compare`
La saisie figee porte ce que les documents relisent: jalons (avec le tag et le titre de
leur initiative), avancement, KPI, initiatives, messages cles, moral et statut de la squad.
**Pas le budget**: la saisie se lit par tout utilisateur qui voit la squad, ses chiffres de
budget non. **Pas d'OTD** non plus, pour la meme raison : `GET /{snapId}` et `/compare`
passent par `app/frozen.py`, qui retire aussi les OTD, les objectifs et le commentaire de
trimestre des saisies de 4.x.

### progress (`/api`) - module `review`
`GET /squads/{id}/progress`; `POST /squads/{id}/progress` (review note, module `review.notes`);
`GET /progress/review` (**capability `review`**, tribe-scoped); `POST /admin/progress/run-weekly` (admin)

### feed (`/api/feed`) - module `feed` + capability `feed`
`GET ""`; `POST ""`; `DELETE /{id}`; `PUT /{id}/pin` (feature `pin`); `POST /{id}/replies` (feature
`replies`); `DELETE /replies/{id}`; `POST /{id}/reactions` (feature `reactions`)
Feature `kinds` gates no route of its own, it gates a field: with it off, `POST ""` stores
`info` whatever kind was sent and the `?kind=` filter on `GET ""` is ignored, so the switch
removes the taxonomy instead of only hiding its selector.

### notifications (`/api/notifications`) - module `notifications.inapp`
`GET ""`; `POST /{id}/read`; `POST /read-all`; `GET /me/preferences`; `PUT /me/preferences`

### reports (`/api/reports`) - module `review.weekly_report`
`GET /weekly.html`; `GET /weekly.pptx`; `GET /roadmap.html`; `GET /roadmap.pptx` (supports `squad_ids`, and `natures=any|func|tech` on both);
`GET /dependencies.html`; `GET /dependencies.pptx` (milestone dependencies grouped by the entity waited on; `mode=all` **par defaut**, `mode=cross_tribe` ne garde que celles qui pointent hors de la tribu de la squad source et le document le dit alors en sous-titre. Le defaut valait `cross_tribe`, et une installation d'une seule tribu n'en a aucune: l'export s'ouvrait sur « Aucune dependance » alors que les jalons en portaient. Supporte `tribe_id`/`squad_ids`/`year`; module `squad_content.roadmap`);
`POST /weekly/email`;
`GET /versions` (les journees ou une squad du perimetre a fige sa saisie, avec le nombre de
squads concernees; capability `dashboard` **ou** `roadmap`, module `reporting`, puisque c'est
lui qui produit les saisies figees)

**Versions.** `weekly.{html,pptx}`, `dashboard.{html,pptx}`, `roadmap.{html,pptx}` et
`POST /weekly/email` acceptent `as_of` (`AAAA-MM-JJ`, pris en fin de journee, ou un
horodatage ISO): le document est alors rejoue depuis la derniere saisie figee de chaque
squad anterieure a cette date, et il porte la mention `version du ...`. Une squad sans
saisie a cette date sort du document et son nom est compte. Une valeur illisible rend
**422**, jamais le document du jour. Le perimetre de lecture reste celui d'aujourd'hui.
Voir [29 - Les versions d'un document](29-versions-des-documents.md) et
[ADR 0016](adr/0016-a-version-is-a-day-replayed-from-frozen-submissions.md).

### leaves CSV export
`GET /api/leaves/export.csv` - absences export (scoped to the caller's tribe); part of the `leaves` module.

### leaves (`/api/leaves`) - module `leaves` + capability `leaves`
Types: `GET /types` (`?include_inactive`); `POST /types`; `PUT /types/{id}`; `DELETE /types/{id}` (admin);
Config (per tribe): `GET /config`; `PUT /config` (tribe_leader/admin); People picker: `GET /people`;
Leaves: `GET ""` (filters `from/to/user_id/squad_id/status/mine`); `POST ""`; `PUT /{id}`;
`POST /{id}/decision` (approve/reject, leaders); `DELETE /{id}`; `GET /overlaps` (`from/to`, module
`leaves.overlap_alert`, and with that feature off the SPA does not call it at all, so the banner
simply never appears); `GET /export.csv`. Visibility is tribe-scoped (admins: all); the motif is
returned only to the person, their leader and admins.

### presence (`/api/presence`) - module `leaves.remote` + capability `leaves` (ADR 0021)
`GET ""` (`from`, `to`, at most 93 days; `squad_id`; `tribe_id` for an admin): the people of the
tribe with their squads, `can_edit`, their usual week (`weekdays`, 0 = Monday) and the status of
each day (`onsite`, `remote`, `leave`, `off`), plus the changes and the absences of the period.
`PUT /week/{user_id}` (`{"weekdays": [0, 4]}`) sets the usual remote days; `PUT /day/{user_id}`
(`{"day", "location": "remote"|"onsite"|null}`) changes one working day, null goes back to the
usual week. Writes: the person, or whoever manages their absences; audited.

### steerco (`/api/steerco`) - module `steerco` (off by default)
A topic of its own since 4.0 ([ADR 0018](adr/0018-steerco-is-a-topic-of-its-own.md), [15](15-steerco.md)).
**RUNNER** = a Steerco leader of the tribe (tribe leader by default, designated user, admin);
**READER** = a runner, or a persona holding the `steerco` capability (its own tribe).
Leaders: `GET /leaders?tribe_id=`; `POST /leaders` (`{tribe_id, user_id}`) and
`DELETE /leaders/{user_id}?tribe_id=` (admin, or the tribe leader of that tribe; only the admin
withdraws a tribe leader's default); `GET /leaders/badges` (who leads, for Administration > Users).
Platforms: `GET /platforms?tribe_id=` (READER); `POST /platforms`, `PUT /platforms/{id}`
(`squad_ids`: the squads concerned, optional), `PUT /platforms/{id}/display`,
`POST /platforms/{id}/apply-model`, `DELETE /platforms/{id}`, `GET/PUT /model?tribe_id=` (RUNNER).
Months: `GET /board?year=&tribe_id=` (RUNNER: platforms x months with each state);
`GET /entries?period=&tribe_id=` (READER); `GET /platform/{id}?period=` (READER: data, template, state);
`PUT /platform/{id}?period=` (RUNNER, body `{data, version}`: `409` on a stale version or a validated
month); `POST /platform/{id}/validate?period=`, `POST /validate?period=&tribe_id=`,
`POST /platform/{id}/reopen?period=` (`{reason}`, required) (RUNNER);
`GET /platform/{id}/history?period=` (READER, with `previous`, the month before January);
`PUT /platform/{id}/history` (RUNNER, validated months skipped); `GET /platform/{id}/messages?period=`
(RUNNER); `POST /platform/{id}/preview.html?period=` (RUNNER, renders the **unsaved** body, persists
nothing). Excel: `GET /import/template?platform_id=`, `POST /import` (RUNNER, validated months skipped).
Documents (READER): `GET /onepager.html?platform_id=&period=`; `GET /document.html?period=&tribe_id=`;
`GET /document.pptx?period=&tribe_id=` (`501` without `python-pptx`). Mails (RUNNER):
`GET/PUT /mail?tribe_id=` (reminder day, recipients), `POST /send?period=&tribe_id=` (`409` while a
platform of the pack is not validated).
All documents accept `lang=fr|en` (default English). `period` is `YYYY-MM`; every window (charts,
history, SLA average) is the report's calendar year, January to December, so the charts always start
in January. See [15](15-steerco.md).

### cs (`/api/cs`) - module `customer_success` (off by default)
See [37](37-customer-success.md). Bin and backups ([38](38-sauvegarde-customer-success.md),
[ADR 0022](adr/0022-customer-success-backups.md)), CS leaders of the tribe only:
`DELETE /projects/{id}` moves the project to the bin; `GET /trash?tribe_id=`;
`POST /trash/{id}/restore`; `DELETE /trash/{id}` (erase for good).
`GET /backup.json.gz?tribe_id=` (the tribe's backup file, bin included);
`POST /backup/preview?tribe_id=` (multipart `file`: what an import would do, writes nothing);
`POST /backup/restore?tribe_id=` (multipart `file`, `uids` comma-separated, `confirm=true`; a data
snapshot is taken first when a project is overwritten). All audited.
CS contributors of the tribe (designation `kind: "editor"`) also create, update and delete
projects and list and restore the bin. `POST /leaders` takes `kind` (`leader` default, or
`editor`) and is open to the administrator, the tribe leader and the CS leaders.
The recap mail is a diffusion (`content: "cs"`, see admin below); `GET /recap.html` and
`POST /recap/mark` are removed.
Finances (CS leaders only, every change audited, ADR 0023): `GET/PUT /projects/{id}/finance`
(schedule, expenses, days, cost and margin; PUT takes `days_estimated`, `days_spent`),
`POST /projects/{id}/lines` (an instalment: `kind` build/run, `label`, `amount`, `planned_on`,
`status`, `invoice_ref`), `POST /projects/{id}/lines/run` (`amount`, `start` YYYY-MM, `months`),
`PUT/DELETE /lines/{id}`, `POST /projects/{id}/expenses`, `PUT/DELETE /expenses/{id}`,
`GET /finance?tribe_id=&year=` (the year: figures, to invoice, unpaid, months, projects),
`PUT /finance/settings?tribe_id=` (`day_rate`, `margin_target`, `year`, `revenue_target`,
`expense_budget`), `GET /finance.xlsx?tribe_id=&year=&lang=`. A project carries `lines_count`;
with more than one instalment its `billing` follows the schedule and `PUT /projects/{id}`
refuses another one (400).

### admin cs-backup (`/api/admin/cs-backup`) - tab `data`
The Customer Success copy to a GCS bucket ([38](38-sauvegarde-customer-success.md)).
`GET /config` (secrets masked), `PUT /config` (administrator only); `GET /status` (last runs, late
or not, what the file holds now); `POST /run` (send now); `GET /download` (every tribe,
administrator only). Audited.

### admin (`/api/admin`) - `require_admin` (users also tribe_leader)
Users: `GET/POST /users`, `PUT/DELETE /users/{id}`; Settings: `GET/PUT /settings`; Auth config:
`GET/PUT /auth-config`, `POST /auth-config/test` (probe the IdP: body `{provider: "oidc"|"saml",
config?: {...}}`; `config` layers unsaved form values over the stored ones so a change can be checked
before it is committed, returns `{ok, checks[], hint}`, read-only);
Modules: `GET/PUT /modules-config`; **Personas: `GET/PUT /personas`**;
SMTP: `GET/PUT /smtp-config`, `POST /smtp-config/test`; Diffusions (admin, ou tribe leader pour sa tribe):
`GET/POST /diffusions` (a tribe's diffusion takes `content`: `report` or `cs`, the Customer
Success recap, with `cs_leaders`, `cs_stages`, `cs_intro`), `GET /diffusions/choices` (with `cs`:
the recap's stages, default stages, CS leaders and opening text, null when the module is off),
`POST /diffusions/plan` et `/diffusions/preview` (sur les
reglages en cours, sans ecrire), `GET/PUT/DELETE /diffusions/{id}`, `GET /diffusions/{id}/history`,
`POST /diffusions/{id}/test` et `/send-now` ([30](30-rapports-notifications-et-droits.md));
`POST /report-config/send-squad-leaders`; Log export: `GET/PUT /log-export-config`,
`POST /log-export-config/test`, `POST /log-export-config/flush` (syslog / GCS / BigQuery; GCP auth is
keyless by default - ADC/WIF/impersonation, JSON key last - see [ADR-0012](adr/0012-gcp-auth-keyless.md));
Imports: `GET /import-org/template`, `POST /import-org` ([14](14-import-organisation.md))
(the Steerco workbook moved to `/api/steerco/import` in 4.0); API keys:
`GET/POST /api-keys`, `POST /api-keys/{id}/revoke`, `DELETE /api-keys/{id}`;
Ops: `GET /runtime`, `POST /restart`, `GET /logs`,
`GET /logs/download`, `POST /logs/clear`, `POST /log-level`;
PPTX export template: `GET /pptx-template` (status), `POST /pptx-template` (upload a `.pptx`),
`GET /pptx-template/download`, `DELETE /pptx-template` - when set, every PPTX export is built on it
(masters/theme/branding); see `app/pptxtpl.py`

**Trusted certificate authorities** (`/api/admin/trust-store`, admin only, every mutation audited
as `trust_store.*`). These are the authorities the app verifies its **outbound** calls against:
OIDC, SAML, SMTP, log export.
`GET ""` lists the store, split into `roots` and `intermediates`, without the PEM bodies.
`POST /ca` (multipart: `ca` file or `ca_pem` text, optional `name`) imports one or more
authorities; a PEM that holds several certificates adds them all, and duplicates are ignored.
`DELETE /ca/{id}` removes one, `GET /ca/{id}/download` returns its PEM as an attachment.
Add and remove are effective on the next outbound call, without a restart
([05](05-security.md)).

### audit (`/api/audit-log`) - admin
`GET ""` - one page, newest first: `?limit` (1..500, default 50) `&offset` `&action` (case-insensitive
substring) `&entity` (exact) `&user_id` `&since` `&until` (ISO timestamps). Returns
`{items, total, limit, offset}`, where **`total` counts the filtered set, not the page**. Each item
carries the acting user's `user_email` / `user_name`, resolved server-side and null when that
account has since been deleted.

## Generate a static OpenAPI file

```bash
python backend/scripts/dump_openapi.py            # rewrite docs/openapi.json (no server needed)
python backend/scripts/dump_openapi.py --check    # fail if the snapshot is stale (what CI runs)
```

> The snapshot is checked on every push: the **Backend** CI job runs `dump_openapi.py --check`
> and fails when the committed file no longer matches the routes, so an unintended
> contract change shows up in the pull request instead of reaching a client.
</content>
