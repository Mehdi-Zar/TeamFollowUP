# 05 - Security Model

## Authentication

| Method | Mechanism |
|--------|-----------|
| Local password | Argon2 hash (`argon2-cffi`); `POST /api/auth/login` sets a signed session cookie |
| OIDC | Authlib authorization-code + PKCE (`/api/auth/oidc/*`); user matched/created by `auth_subject`/email |
| SAML | `python3-saml` (`/api/auth/saml/*`) |
| Break-glass admin | Bootstrapped on first boot (`bootstrap.ensure_breakglass`); password from `BREAKGLASS_PASSWORD` or random (logged once) |

Session = a signed JWT (HS256, `SECRET_KEY`) in the `trt_session` cookie, `same_site=lax`,
`max_age = session_max_age_seconds` (12h). Since 5.5.0 the token carries the audience
`tfu-session` and must hold `exp`, `iat` and `sub` (`security._decode`); tokens issued before
5.5.0 have no audience, so everyone signs in once after the upgrade. Starlette's
`SessionMiddleware` only carries an OIDC login in progress (10 minutes) and is signed with a key
derived from `SECRET_KEY` (`security.derived_key("starlette-session")`, HMAC-SHA256), never the
session key itself. **The app refuses to start** (`server.main`) when `SECRET_KEY` is the old
default written in the repository or shorter than 32 characters. **Sign-out on inactivity**: Administration > General
settings, `idle_timeout_minutes` (0 = never, max 1440). The session token carries the last activity
(`act`); `deps._check_idle` refuses a session idle for longer than the setting (plus a 150 s grace)
and marks an active request for renewal, and the `_renew_session` middleware rewrites the cookie with
a fresh `act` at most once a minute, keeping `iat` and `exp` (activity never extends the 12h maximum).
The page's automatic refreshes send `X-Background: 1` and are not activity. The page itself
(`components/IdleLogout.tsx`) follows mouse and keyboard across tabs, warns a minute before, and
signs out to `/login?idle=<minutes>`. Impersonation is admin-only and stamps the
session with `impersonator_id`. Two modes: **read only** ("Voir en tant que", claim `ro`), where
the server refuses every write of the session (`deps._read_only_allowed` lists the few POSTs that
only compute a preview, plus leaving or switching the simulation), and **act as** ("Agir en tant
que"), where writes go through under the person's name, each audited with the real admin
(`detail.impersonator_id`). The screen starts read only; the mode is in the `impersonate.start`
audit row and can be switched from the banner without leaving the simulation.

## Public URL and SSO callback URLs

Everything an IdP needs to know about this app is `<public base URL> + <fixed path>`:

| What the IdP asks for | Value |
|-----------------------|-------|
| OIDC redirect URI | `<public base URL>/api/auth/oidc/callback` |
| SAML SP entity ID | `<public base URL>/api/auth/saml/metadata` |
| SAML ACS URL | `<public base URL>/api/auth/saml/acs` |

So only the base URL is ever configured (`authconfig.derive_sso_urls`). It is the
address a **browser** uses, not the port the container listens on: behind a Gateway
the pod speaks HTTP on `:8000` while the public URL is HTTPS on `:443`. Sources, most
specific first: the `public_base_url` saved in **Admin → Authentication**, then the
`PUBLIC_BASE_URL` environment variable, then the incoming request (uvicorn runs with
`proxy_headers=True`, so `X-Forwarded-Proto` / `-Host` are honoured), which is correct
for local dev and any single-hostname deployment.

Each URL can still be pinned individually when an IdP registration mandates a specific
value; a "pin" that merely restates the derivation is collapsed back to empty on save,
so it keeps following the base URL rather than freezing a hostname that will change.

The same effective base URL is fed to `python3-saml` when rebuilding the request
(`saml._prepare_request`), because strict mode validates the assertion's `Destination`
against it: the internal pod URL would fail that check behind a TLS-terminating proxy.

## Transport security (TLS termination)

**The app serves plain HTTP on `HTTP_PORT` (default 8000) and never terminates
TLS.** A load balancer, a GKE Gateway, an ALB or any reverse proxy does it in
front of the container, HTTP→HTTPS redirection included. The reasoning is in
[ADR-0013](adr/0013-tls-terminated-by-the-infrastructure.md).

`app/server.py` binds that single listener with `proxy_headers=True` and
`forwarded_allow_ips="*"`, so `X-Forwarded-Proto` / `-Host` give the app the
original scheme and host: redirects, SSO callback URLs and the `Secure` cookie
decision all follow the public URL, not the container port. The flip side is that
the port must be reachable **through the proxy only**; a client that could reach
it directly could forge those headers.

Session cookies are `Secure` as soon as the site is reachable over HTTPS. Since
5.5.0, when `COOKIE_SECURE` is not set, it follows `PUBLIC_BASE_URL`: `true` for an
`https://` URL, `false` otherwise (`config._secure_behind_https`). Setting
`COOKIE_SECURE` explicitly still wins. It must stay `false` for a plain-HTTP local
run: a browser will not send a `Secure` cookie over `http://localhost`, and login
would silently fail.

### Outbound TLS trust (the certificates the app *accepts*)

Serving TLS and trusting TLS are different problems, and the app only has the
second one. Whoever terminates the inbound connection, the app still **calls** an
OIDC/SAML IdP, an SMTP relay and a log sink, and on an internal network those are
routinely issued by a private authority no public trust store knows about.
Without that authority the very first OIDC call, the discovery fetch, fails with
`self signed certificate in certificate chain`, and SSO simply cannot work.

**Administration → Autorités de certification** is the supported answer, and the
only certificate screen the app has.

- Imported roots and intermediates are merged with the public roots into
  `CERT_DIR/trust_bundle.pem` (`app/trust.py`).
- Every call site we build verifies against it: OIDC discovery / JWKS / token
  exchange (`app/oidc.py`), SAML metadata (`app/saml.py`), SMTP STARTTLS and
  implicit TLS (`app/mail.py`), the SSO connectivity test (`app/ssotest.py`).
- `SSL_CERT_FILE` and `REQUESTS_CA_BUNDLE` point at the same bundle for clients we
  do not construct ourselves (google-auth in `app/logexport.py`).
- Add and remove take effect on the **next outbound call, without a restart**, and
  are audited (`trust_store.add_ca`, `trust_store.remove_ca`). Endpoints:
  `GET /api/admin/trust-store`, `POST /api/admin/trust-store/ca`,
  `DELETE /api/admin/trust-store/ca/{id}`,
  `GET /api/admin/trust-store/ca/{id}/download`.

The public roots are always kept: replacing them would make the internal IdP
reachable and break every public endpoint in the same move. A bundle supplied at
deploy time (`SSL_CERT_FILE` baked into the image, as the Kubernetes bench does)
is used as the base, so it composes with the store instead of being replaced.

**There is no "skip verification" switch, by design.** Every outbound call gets an
explicit verifying context, including the two that are easy to get wrong: SAML
metadata is fetched verified, and SMTP `starttls()` is handed a context rather
than letting smtplib fall back to `ssl._create_stdlib_context()`, which means
`check_hostname=False` and `verify_mode=CERT_NONE`, that is the SMTP credentials
handed to whatever answered on that host and port. **The consequence to plan for:**
an internal SMTP relay or metadata URL with a privately issued certificate is
unreachable until its authority is imported above. That is the supported path.

## SSO provisioning & access approval

**SSO authenticates *who* you are; the app authorizes *whether* you may enter.** An
IdP login is necessary but not sufficient - identity ≠ access.

- **Account lifecycle** (`users.status`): `pending → active → disabled`. Only
  `active` accounts may use the app. Locally-created and break-glass accounts are
  `active`; SSO-provisioned ones start `pending`.
- **Two gates at the SSO callback** (`_provision` + `authconfig`):
  1. **Email-domain allowlist** (`allowed_email_domains`, optional) - outside the
     allowed domains, no account is even created.
  2. **Manual approval** (`require_approval`, default on) - new accounts are
     `pending` and gain nothing until a manager validates them.
- **Authorization gate** (`deps.get_current_user`) - every protected endpoint
  requires `status == "active"`; otherwise `403 access_pending|access_disabled`.
  Only `/api/auth/me` + `/me/permissions` resolve any-status (so the SPA can show
  the "pending / revoked" screen). A `disabled` account also fails local login.
- **Delegated, scoped validation** (`app/access.py`, `POST /api/access-requests/*`):
  admins validate anyone (any role/tribe); tribe leaders validate into **their
  tribe** (squad_leader/member); squad leaders validate into **their own squad**
  (member). **Deny** (disable) is reserved to admin / tribe leaders. Every decision
  is audited (`access.approve|deny`).
- **Whose request it is** (5.4, `access.request_scope`, migration
  `0061_access_request_tribe`). A pending request belongs to a tribe, taken in this
  order: the account's own tribe (when provisioning gave one), else the
  organisation (team lines already carrying the person's e-mail, all in one tribe),
  else what the person declared on the waiting screen (`GET|PUT
  /api/access-requests/mine`, `users.requested_tribe_id|requested_squad_id`), or
  where an administrator routed it (`POST /api/access-requests/{id}/route`). A
  tribe leader only **sees, approves and denies** the requests of their tribe
  (`access.pending_for`, 403 otherwise); a request whose tribe nobody knows goes to
  the administrators alone, in the queue and in the notifications. Before 5.4 every
  tribe leader saw every request and could let anyone into their own tribe.
  `/mine` is open to a pending account (`get_current_user_any_status`) and lists
  the tribe and squad names only, so the person can say where they belong.
  Validating a **contributor** requires a squad: the person is named contributor of
  it (the role alone opens no reporting).
- **Decision history** (`GET /api/access-requests/history`, `access.decision_history`):
  the review screen shows what has already been handled, not only what is queued.
  It is read from the **audit trail**, the only place that records *who decided*:
  once validated, an account is indistinguishable from any other. Entries cover the
  SSO arrivals (`user.provisioned.oidc|saml`) and the decisions taken on them
  (`access.approve|deny`), newest first. Scope mirrors the delegation model:
  gatekeepers (admin, tribe leader) see every decision, a squad leader sees the ones
  they took themselves.
- Reviewers are notified (in-app + best-effort email) of new requests; the user is
  notified on approval.
- **SCIM 2.0 provisioning** (`/scim/v2`, [34](34-annuaire-et-scim.md)): the identity
  provider creates, updates and deactivates accounts itself; a person who leaves is
  disabled at once and their sessions end. The bearer token is generated in
  Administration → Annuaire, shown once and stored as a SHA-256 hash only. SCIM never
  sets a persona: created accounts get the persona and tribe chosen by the admin,
  never `admin`; the break-glass account is invisible to it; a `DELETE` disables the
  account instead of erasing its history. The tab is admin-only (`ADMIN_ONLY_TABS`):
  a token creates accounts. Since 5.5.0 SCIM never changes an administrator's
  status (403), never brings back an account revoked in the app, and lets a
  pending account in only when the SSO settings require no approval.
- **Directory search** (Entra ID, LDAP / AD, Google Workspace) is read-only, open to
  writers, verifies certificates against the admin trust store, refuses an LDAP bind
  password over a clear connection, escapes LDAP filter input
  (`escape_filter_chars`) and never returns the directory's secrets. A source that
  fails is reported to a non-administrator as « annuaire indisponible pour le
  moment »; the raw error (host, port, server message) stays for administrators
  and the logs.

## Checking an IdP before rolling it out

**Administration → Authentification** carries a *Tester la connexion à l'IdP* button
per protocol (`POST /api/admin/auth-config/test`, `app/ssotest.py`). It answers the
question an administrator has before enabling SSO, without asking a real user to
attempt a login, and returns an ordered list of checks so a failure names the field
to fix instead of reporting "connection error".

- It probes **what is on screen**, saved or not, so a change can be validated before
  it is committed. It is read-only and signs nobody in.
- **OIDC**: discovery document reachable, announced issuer consistent with the
  configured one, authorization/token/JWKS endpoints present, signing keys
  retrieved, PKCE S256 advertised (a warning, not a failure, since some IdPs support
  it silently), and the client credentials. The credential probe is an
  `authorization_code` request carrying a bogus code: client authentication is
  evaluated *before* the grant, so `invalid_client` means wrong id/secret while
  `invalid_grant` means the credentials were accepted. A `client_credentials` probe
  cannot be used, as Keycloak checks whether the grant is enabled first and answers
  `unauthorized_client` even for a wrong secret.
- **SAML**: native stack present, metadata source reachable and parsed, IdP entity ID
  and SSO endpoint, signing-certificate expiry (a classic silent breakage), and
  finally the **SP settings assembled and validated by python3-saml** exactly as the
  login path would. That last step turns a settings defect into a red line on a
  button instead of a 500 during someone's first login.

Outbound calls go to URLs the administrator supplied, which is the trust level the
login path already has (only an admin sets an issuer or a metadata URL, and the app
fetches both during a real login). Timeouts are short so a wrong host fails fast.

## Authorization (defense in depth)

Three independent layers, all enforced **server-side** (the SPA only hides UI):

1. **Role tiers** - `admin > tribe_leader > squad_leader > member` (+ custom persona keys).
   Coarse guards: `require_admin`, `require_tribe_or_admin`, `require_writer`.
2. **Persona → capability matrix** (`personasconfig`) - section access (`dashboard, roadmap, org,
   feed, reporting, mysquads, leaves, exports`) per persona, admin-configurable in
   **Admin → Personas**. See [ADR-0005](adr/0005-persona-capability-model.md).
   Seven of the eight are enforced by `require_capability(cap)` on the router that serves the
   section: `dashboard` (dashboard + `/api/reports/*`), `roadmap`, `org` (org + org export),
   `feed`, `reporting` (snapshots), `leaves`, `exports` (every Studio route of `/api/exports`;
   the slides of a document, `/api/exports/document.html`, follow the gates of that document).
   Une exception nommee: `GET /api/reports/versions`, l'index des versions, accepte
   `dashboard` **ou** `roadmap`, parce qu'il sert les deux documents; ce qu'il liste reste
   borne aux squads que l'appelant voit aujourd'hui.
   **`mysquads` is a navigation capability only, and deliberately so.** The screen it opens
   drives routes that other sections also drive (`PUT /api/squads/{id}` carries the budget
   toggle on the squad page), so gating that route on
   the capability would break unrelated features for a persona that merely has the menu entry
   hidden. What protects the actions themselves is layer 1 plus ownership:
   `require_tribe_or_admin` on squad create and delete, and on update a tribe-scope check with
   the structural fields (leader, ordering, KPI/budget toggles) reserved to tribe leaders and
   admins. Turning `mysquads` off removes the entry point, not the permission: a squad leader
   who reaches the API directly can still edit their own squad, which is what their role says
   they may do.
3. **Module on/off** (`modulesconfig`) - `require_module(module[,feature])` returns 404 when a feature
   is disabled (a disabled service is indistinguishable from a missing one).

Plus **tribe scoping** (`assert_tribe_scope`, `visible_tribe_id`) and **ownership**
(`assert_can_edit_squad`) for data-level isolation. Every privileged mutation writes to `audit_log`.

**L'OTD est confidentiel (5.0, ADR 0026).** Un OTD est l'engagement du management
sur la date d'un jalon, et il compte dans le bonus du squad leader. Il n'est lu que
par `/api/otds` (le menu OTD et son export), et seulement par :
- l'admin, partout;
- le tribe leader, dans sa tribe : il pose, deplace, annule et supprime les OTD;
- le squad leader et les co-leaders de la squad de l'OTD (`deps.leads_this_squad`) :
  ils le voient et declarent sa livraison, rien de plus.

Pour tout autre, un OTD n'existe pas : la liste est vide, le menu n'apparait pas
(`GET /api/otds/access`), et `GET`, `PUT` ou `DELETE` sur un identifiant repond
**404**, pas 403, pour ne pas confirmer qu'il existe. L'export (`/api/otds/export.{fmt}`)
reprend exactement la liste de l'appelant. Aucune autre route ne transporte d'OTD :
la reponse d'un jalon, la page squad, la roadmap, le tableau de bord, les rapports HTML
et PPTX, le studio, les saisies figees et leurs versions (relues par `app/frozen.py`),
les mails de diffusion et de changement, les notifications. La suppression d'un jalon
qui porte un OTD est refusee (409) sans nommer l'OTD. Le test
`backend/tests/test_otd_confidential.py` parcourt ces reponses avec un compte qui ne
voit pas l'OTD et verifie qu'aucune trace n'y figure. La portee « squad », le
rattachement de jalons depuis l'OTD ou depuis le jalon et le report automatique au
1er janvier ont disparu avec la refonte.

**Steerco (4.0, ADR 0018).** Le Steerco ne passe ni par la capacite `dashboard` ni par les droits de squad: il a ses propres gardes (`app/steercoaccess.py`). Ecrire (plateformes, saisie, validation, reouverture, import, envoi) est reserve aux Steerco leaders de la tribe: son tribe leader par defaut, les utilisateurs designes (table `steerco_leaders`), l'admin. Lire la consolidation et les documents demande la capacite `steerco`, fermee par defaut, ou d'etre Steerco leader. Designer est reserve a l'admin et au tribe leader de la tribe, et seul l'admin retire au tribe leader sa designation par defaut: une tribe ne peut pas perdre d'un clic toute personne capable de mener son Steerco. Un mois valide refuse toute ecriture (409), une reouverture exige un motif, et validations, reouvertures, designations et envois sont audites.

**Customer Success (4.2, ADR 0020).** Meme modele que le Steerco, avec ses propres gardes (`app/csaccess.py`). Creer et supprimer un projet, nommer ses contributeurs, regler les etapes et marquer le recap envoye est reserve aux responsables CS de la tribe (le tribe leader par defaut, les utilisateurs designes dans `cs_leaders`, l'admin). Un contributeur CS (`cs_contributors`) remplit la fiche, le journal et les points a suivre de ses projets, et ne voit que ceux-la. Lire demande la capacite `customer_success`, fermee par defaut. Les liens d'un projet n'acceptent que `http://` et `https://`, et le recap HTML echappe tout texte saisi. Aucun fichier n'est stocke.

**Studio des exports.** Concevoir un modele: l'admin partout; un tribe leader sur sa tribe, ses squads et ses plateformes (avec la capacite `exports`); un Steerco leader sur les plateformes des tribes qu'il mene, meme sans cette capacite; un squad leader sur une squad qu'il dirige, en mode simple (le serveur refuse un ajout de section, 403). Un modele ne decide que de la mise en page: l'apercu et le rendu passent par les gates de module, de capacite et de perimetre de l'export du document, et le budget reste filtre. Les specifications sont validees par forme (types connus, bornes, couleurs `#rrggbb`, polices d'une liste fermee, aucun HTML), les fichiers par leur contenu (PNG, JPEG, GIF, `.pptx` sans macros, archive controlee avant ouverture, 12 Mo). Un fichier d'une autre tribe n'est ni lu ni reference. Tout est audite.

**Initiatives.** Toute personne qui fait le reporting d'une squad de la tribe peut creer une initiative (depuis la fenetre d'un jalon); renommer, fusionner, reconduire et supprimer sont reserves au tribe leader et a l'admin. Un jalon n'accepte qu'une initiative de la tribe de sa squad et de son annee (400), et une initiative qui a des jalons ne se supprime pas (409). Tout est audite.

**Co-leaders.** A squad has one named leader (`leader_user_id`) and any number of **co-leaders** (`squad_coleaders`) holding exactly the
same rights over that squad. Every squad-level check goes through a single helper,
`deps.leads_this_squad(squad, user)` (and `deps.led_squad_ids` on the query side), so
naming a co-leader opens every door the leader has and not one more. Naming them is
**structural**: reserved to the tribe leader and the admin, like assigning the leader,
and a co-leader from another tribe is refused because it would open that squad through
the door tribe scope closes. Naming a plain member promotes them to `squad_leader`,
otherwise the account would be listed as a leader and refused by every check.

**Leaves** add a dedicated guard `can_manage_leave(viewer, target)` (admin, the target's tribe leader, or
a squad leader of a squad the target belongs to): it gates approve/edit/cancel-for-others and the
visibility of the private motif. Absences are otherwise readable by anyone in the same tribe; the leave
type and detail are public.

## OWASP Top 10 (2021) - quick assessment

| # | Risk | Status |
|---|------|--------|
| A01 Broken Access Control | **Mitigated** - layered server-side guards + tribe scoping + tests (`test_rbac*`, `test_personas`, `test_review_access`). |
| A02 Cryptographic Failures | **Mitigated** - Argon2 for passwords; the app refuses to start on a default or short `SECRET_KEY`; the session cookie is `Secure` behind an `https` public URL. Outbound TLS verifies against the admin-managed trust store (`app/trust.py`), SMTP and SAML metadata included, with no way to switch verification off. |
| A03 Injection | **Mitigated** - SQLAlchemy ORM/parameterized queries; Pydantic validation; SPA escapes; report HTML uses `html.escape`. |
| A04 Insecure Design | **Mitigated** - explicit RBAC, derived statuses, immutable snapshots. |
| A05 Security Misconfiguration | **Mitigated** - `docker-compose.yml` requires `SECRET_KEY` and `POSTGRES_PASSWORD`; `SEED_DEMO` is off by default; remaining defaults (`BREAKGLASS_EMAIL`, `METRICS_TOKEN`...) are listed in Admin > Ops. See `.env.example`. |
| A06 Vulnerable Components | **Partial** - `pip-audit` and `npm audit` clean at 5.5.0 (run by hand); not yet blocking in CI. |
| A07 Auth Failures | **Mitigated** - Argon2, session expiry, break-glass guarded, login throttled per IP and per account. |
| A08 Integrity Failures | **Mitigated** - audit log; immutable snapshots; signed cookie. |
| A09 Logging & Monitoring | **Partial** - `audit_log` + app logs; **no centralized monitoring/alerting** (tracked). |
| A10 SSRF | **Low** - outbound only to the configured SMTP relay, IdP, directory and log sink, all admin-set, all certificate-verified against the trust store; `app/netguard.py` refuses the cloud metadata range (IPv4-mapped IPv6 included) and names that do not resolve. |

## Risk matrix

| ID | Risk | Likelihood | Impact | Priority | Mitigation |
|----|------|-----------|--------|----------|------------|
| SEC-1 | Default `secret_key` / Postgres password used in prod | Low | High | Closed (5.5.0) | The app refuses to start on a weak key; compose requires both values |
| SEC-2 | Cookie `https_only=False` (cookie theft over HTTP) | Low | High | Closed (5.5.0) | `COOKIE_SECURE` follows an `https` `PUBLIC_BASE_URL`; HSTS |
| SEC-3 | No rate limiting / lockout on `/login` | Low | Med | Closed | Per-IP and per-account throttle; client IP read with `TRUSTED_PROXY_HOPS` |
| SEC-4 | CSRF on cookie-auth mutations (SameSite=Lax partial) | Low | Med | P1 | Add CSRF token or `SameSite=Strict` for mutations |
| SEC-5 | No dependency vulnerability scanning | Med | Med | P1 | Dependabot + `pip-audit`/`npm audit` in CI |
| SEC-6 | Cross-tribe name disclosure via milestone dependency label | Low | Low | P2 | Accepted (inter-team dependency by design) |
| SEC-7 | No audit-log retention/rotation | Low | Low | P2 | Define retention + archival |

## Secrets management

Configuration comes from environment variables (Pydantic Settings, `backend/app/config.py`).
**Defaults are dev-only.** See [`.env.example`](../.env.example) for the full list.
Production must inject: `SECRET_KEY`, `POSTGRES_PASSWORD`, `BREAKGLASS_PASSWORD`, OIDC/SAML and SMTP
credentials - via the orchestrator's secret store (never committed).

## Durcissement 5.5.0 (audit du 17/12/2026)

Le détail de l'audit est dans [33](33-securite-et-pentest.md). Ce qui change dans le modèle :

- **Mot de passe des comptes importés.** L'import d'organisation ne pose plus de mot
  de passe local (avant : `changeme`), sauf si `IMPORT_DEFAULT_PASSWORD` est fixé. La
  migration `0062_import_default_password` retire ce mot de passe des comptes non
  administrateurs qui l'avaient encore et ferme leurs sessions.
- **Délégations.** Un délégué de l'onglet Import n'importe que sa tribu et ne nomme
  pas de tribe leader ; un délégué de l'onglet Tribus ne nomme pas de tribe leader ;
  un délégué de l'onglet Personas ne change pas les capacités de son propre persona.
  Les onglets `smtp` et `logs` rejoignent `auth`, `directory` et `trust` dans
  `ADMIN_ONLY_TABS`.
- **Comptes.** Seul un administrateur pose un mot de passe à la création d'un compte.
  Un tribe leader ne révoque et ne rétablit que les comptes qu'il gère (squad
  leader, contributeur, membre de sa tribu), jamais un autre tribe leader ni un
  persona personnalisé ; un tribe leader sans tribu ne traite aucune demande.
- **OIDC.** Un compte administrateur existant n'est lié par son email que si l'IdP
  envoie `email_verified: true`. Entra omet souvent ce champ : l'administrateur se
  connecte alors une fois en local, ou la liaison se fait par l'identifiant IdP.
- **SAML.** `saml/login` pose le cookie `trt_saml_req` (identifiant de la demande,
  10 minutes, `SameSite=None`, chemin `/api/auth/saml`) ; l'ACS exige qu'il
  corresponde à la réponse. La règle s'applique en HTTPS (`COOKIE_SECURE`, ou requête
  en https) ; en HTTP simple le cookie ne peut pas voyager et le contrôle est sauté.
- **Groupes SSO.** Le rôle contributeur est classé : admin > tribe_leader >
  squad_leader > contributor > member.
- **Clés d'API.** Une clé agit avec le rôle `apikey`, jamais `admin` : elle lit, n'a
  aucun droit d'administrateur, suit les licences (une clé d'une tribu fermée est
  refusée) et n'ouvre pas un modèle d'export privé. Une clé sans tribu lit toujours
  toutes les tribus (`deps.reads_all_tribes`).
- **CSRF.** Seul un en-tête `Authorization: Bearer trt_...` exempte du contrôle.
- **Limitation des connexions.** L'adresse du client est l'entrée de
  `X-Forwarded-For` juste avant les `TRUSTED_PROXY_HOPS` entrées (défaut 1) que nos
  proxys ajoutent ; sans en-tête assez long, l'adresse du pair TCP.
- **`/metrics` sans jeton.** Servi seulement à un client d'adresse interne
  (boucle locale, réseau privé, lien local) qui ne passe pas par un proxy.
- **Secrets masqués.** Un secret stocké n'est réutilisé que si sa destination ne
  change pas (SMTP : hôte, port, identifiant, TLS, SSL ; test OIDC : émetteur et
  client ; export des journaux avec une clé : destination, bucket, table,
  compte impersonné). Sinon 422 : il faut le saisir de nouveau.
- **SMTP.** Un identifiant n'est jamais envoyé sans TLS ou SSL ; les hôtes SMTP et
  syslog passent par `netguard` comme les URL de l'IdP et l'annuaire LDAP.
- **Données de test.** `seed_fake` refuse de tourner sans `ALLOW_FAKE_SEED=1` ; ses
  comptes prennent `FAKE_SEED_PASSWORD`, sinon un mot de passe aléatoire écrit une
  fois dans le journal. Même règle pour le jeu de démonstration (`SEED_DEMO`,
  `SEED_DEMO_PASSWORD`).

### GCP authentication for audit-log export (keyless by default)

The audit-log export to **GCS / BigQuery** (Admin → Logs) authenticates through
Google's recommended ladder, **keyless first** ([ADR-0012](adr/0012-gcp-auth-keyless.md)):

- **`adc` (default)** - Application Default Credentials: the **attached service
  account** (Workload Identity Federation for GKE, or the Cloud Run/GCE identity).
  **No secret stored** in the app or DB.
- **`wif`** - Workload Identity Federation via an `external_account` config file
  (not a key) for workloads running **off** Google Cloud.
- **`impersonation`** - an ADC base identity impersonating a target service account.
- **`key`** - a downloaded JSON key. **Discouraged** (long-lived secret; Google
  advises `iam.disableServiceAccountKeyCreation`). Kept for compatibility, stored
  masked in `app_settings`, shown behind a warning in the UI.

Prefer keyless in production so no Google credential ever lives in the database.
On GKE this requires binding the pod's Kubernetes ServiceAccount to a Google
service account - see the deployment guide's IAM section.
</content>
