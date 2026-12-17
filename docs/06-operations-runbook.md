# 06 - Operations Runbook

## Topology

One **app** container (Uvicorn, serves API + SPA) + one **Postgres** container with a named volume
`db_data`, both `restart: unless-stopped`. The app is exposed on a **single port**, plain
**HTTP** `:8000` (host side `${APP_HTTP_PORT:-8000}`): TLS is terminated by the
infrastructure in front of it, GKE Gateway API + ALB in the documented model, and so is
HTTP→HTTPS redirection (ADR 0013). The app trusts `X-Forwarded-Proto` (`proxy_headers`),
so it still builds https URLs and secure cookies.

**Listen port ≠ public URL.** The port above is what the container binds. The address
users type is `PUBLIC_BASE_URL` (or the **URL publique** field in Admin →
Authentification), and every OIDC/SAML callback URL is derived from it: with the
recommended model the pod listens on plain `:8000` while the public URL is
`https://…` on 443. Left empty, it is deduced per request from `X-Forwarded-Proto` /
`X-Forwarded-Host`. Changing it takes effect immediately, no restart. See `docs/12` §2.1.

## Deploy / upgrade

```bash
# from repo root
docker compose up -d --build app      # rebuild image (SPA + backend) and restart
docker compose ps                     # check health
docker compose logs -f app            # follow logs
```

On startup, `docker-entrypoint.sh` runs:
1. wait for Postgres (60 attempts, 2 s apart),
2. `alembic upgrade head` (idempotent migrations),
3. `python -m app.init_db` (break-glass admin + demo seed if `SEED_DEMO=true`; the default is
   `false`),
4. `python -m app.server` (plain HTTP on `HTTP_PORT`, 8000 by default). Since 5.5.0 it exits at
   once, with a `SECURITY: SECRET_KEY is the default or shorter than 32 characters` line, when
   `SECRET_KEY` is the old repository default or shorter than 32 characters.

### Variables d'environnement à connaître (5.5.0)

| Variable | Défaut | Rôle |
|---|---|---|
| `SECRET_KEY` | aucun (obligatoire) | signe les sessions. 32 caractères aléatoires au moins (`openssl rand -hex 32`). L'application refuse de démarrer sur l'ancienne valeur par défaut ou une clé plus courte ; `docker-compose.yml` refuse de démarrer sans elle. |
| `POSTGRES_PASSWORD` | aucun (obligatoire avec compose) | `docker-compose.yml` n'a plus de valeur `tribe` par défaut. |
| `SEED_DEMO` | `false` | `true` crée le jeu de démonstration au premier démarrage. |
| `SEED_DEMO_PASSWORD` | vide | mot de passe des comptes de démonstration ; vide = un mot de passe aléatoire écrit une fois dans le journal (plus de mot de passe `demo`). |
| `TRUSTED_PROXY_HOPS` | `1` | nombre de proxys devant l'application qui ajoutent leur entrée à `X-Forwarded-For`. L'adresse retenue pour limiter les connexions est l'entrée juste avant les leurs. 1 = un load balancer GCP ; à augmenter s'il y a plusieurs proxys. |
| `COOKIE_SECURE` | suit `PUBLIC_BASE_URL` | non renseigné : `true` si `PUBLIC_BASE_URL` commence par `https://`, `false` sinon. Une valeur explicite l'emporte. |
| `METRICS_TOKEN` | vide | vide : `/metrics` n'est servi qu'à un client d'adresse interne (boucle locale, réseau privé) sans en-tête de proxy. Renseigné : jeton `Bearer` exigé. |
| `BREAKGLASS_EMAIL` | `admin@local` | à remplacer en production par une adresse que personne ne devine (signalé sur l'écran Ops et au démarrage tant que `PUBLIC_BASE_URL` est renseigné). |
| `IMPORT_DEFAULT_PASSWORD` | vide | vide : les comptes créés par l'import d'organisation n'ont pas de mot de passe local (connexion SSO, ou un administrateur leur en pose un). |
| `ALLOW_FAKE_SEED` | vide | `1` obligatoire pour lancer `python -m app.seed_fake`, qui efface les données métier. |
| `FAKE_SEED_PASSWORD` | vide | mot de passe des comptes de `seed_fake` ; vide = aléatoire, écrit une fois dans le journal. |

A container restart is safe and idempotent. Health: `docker compose ps` shows `healthy`
(healthcheck curls `/api/health`).

## Database migrations

```bash
docker compose exec app alembic upgrade head           # apply
docker compose exec app alembic downgrade -1           # roll back one
docker compose exec app alembic revision -m "msg"      # author new (then edit)
docker compose exec app alembic current                # show version
```
Migration chain: `0001 → … → 0027_steerco_entries` (see `backend/alembic/versions/` for the current head).
**Always** add a migration for any model change (tests use `create_all`, prod uses Alembic - do not
rely on `create_all`).

## Backup & restore (Postgres)

```bash
# Backup
docker compose exec -T db pg_dump -U tribe tribe > backup_$(date +%F).sql
# Restore (DANGER: overwrites)
docker compose exec -T db psql -U tribe -d tribe < backup_YYYY-MM-DD.sql
# Volume snapshot alternative: back up the db_data volume.
```
> No automated backup is configured - **add a scheduled `pg_dump`** (cron/sidecar) before production.

## Scheduled jobs (in-process)

The weekly-report scheduler runs **inside the app process** (async loop, just after every full hour, HH:00:30, whenever the app started). It is **safe only
with a single app replica**. If scaling horizontally, externalize it (see [ADR-0009](adr/0009-in-process-scheduler.md)
and roadmap). Manual trigger: `POST /api/admin/progress/run-weekly` (admin).

## Configuration

Runtime config lives in DB (`app_settings`) and is editable from **Admin** (modules, personas,
settings, SMTP, report, auth). Bootstrap/infra config is environment variables - see
[`backend/.env.example`](../backend/.env.example).

## Admin → Ops (in-app operations panel)

Admin-only, for operators who cannot (or should not) shell into the container. Every action is
audited (`ops.*`).

| What | Endpoint | Notes |
|---|---|---|
| Runtime diagnostics | `GET /api/admin/runtime` | version, git sha, hostname (pod/container), pid, uptime, detected orchestrator, and the shipped defaults still in use (`insecure_defaults`) |
| **Restart** | `POST /api/admin/restart` | sends `SIGTERM` to our own pid after the response is flushed; uvicorn drains and exits, the supervisor re-creates the container with the new config. Reports `auto_restart: false` when no supervisor is detected (bare `python -m app.server`), where exiting would **not** come back. Set `OPS_DISABLE_RESTART=1` to make it a no-op |
| Recent logs | `GET /api/admin/logs?limit=&level=` | last 2000 records from an in-memory ring buffer fed by the root **and** uvicorn loggers |
| Download logs | `GET /api/admin/logs/download?fmt=txt\|json` | text or NDJSON attachment |
| Live log level | `POST /api/admin/log-level` | `{"level","persist"}`; with `persist` the level is stored in `app_settings.log_level` and re-applied at the next boot |
| Clear the buffer | `POST /api/admin/logs/clear` | clear, reproduce the issue, then read/download |

> The ring buffer is **in memory and per process**: it is emptied by a restart and is not a
> substitute for log shipping. Use it to diagnose live, not to retain.

## Shipped defaults still in use

**Administration > Ops** lists every setting that is still the one the application
ships with: `SECRET_KEY`, `POSTGRES_PASSWORD`, `BREAKGLASS_PASSWORD`,
`BREAKGLASS_EMAIL` still `admin@local` (5.5.0), an unmarked session cookie, an open
`/metrics`. Each line says what the consequence is. A weak `SECRET_KEY` no longer reaches
this screen: the app does not start with one.

The severity depends on whether this looks like a deployment, and
`PUBLIC_BASE_URL` is the signal used: nobody fills it in on a laptop. With it set,
these become **critical**; without it, warnings. The same facts are logged once at
startup - the screen exists because a log line is read by whoever deployed and
never again.

An empty list is the answer you want. Check it after every first deploy.

## Monitoring & logging

- **Metrics**: Prometheus exposition on `/metrics` - traffic, error rate, latency histogram,
  in-flight requests, DB pool saturation, scheduler health, login outcomes. Ready-to-run
  scrape config, seven alert rules and a local Prometheus + Grafana stack live in
  [`ops/`](../ops). Full walkthrough, PromQL included: **[17](17-observabilite.md)**.
  Protect the endpoint in production (`METRICS_TOKEN`, or keep `/metrics` off the public
  route) - the app warns at boot if neither is done. Without a token, `/metrics` answers 404
  to a client that is not on an internal address or that came through a proxy.
- **Logs**: stdout (Uvicorn + `logging`), captured by Docker. `LOG_FORMAT=json` emits the
  structured entries GCP Cloud Logging parses natively. The last 2000 records are also
  readable/downloadable in-app (Admin → Ops, above).
- **Audit**: `audit_log` table (admin-visible at `/api/admin → Audit`), shippable to
  syslog / GCS / BigQuery from Admin → Logs.
- **Remaining gap**: no probe from *outside* the platform. Every metric above is produced by
  the app itself, so a dead app produces none - which is what `TeamFollowUPDown` alerts on,
  but an external uptime check (Cloud Monitoring, Uptime Kuma) still adds the DNS and
  certificate path. Tracked in [10](10-tech-debt-and-risk-register.md).

## Incident playbooks

| Symptom | First checks | Action |
|---------|--------------|--------|
| App unhealthy / 502 | `docker compose logs app`; DB healthy? | restart `app`; verify `alembic upgrade` succeeded |
| App exits at once, `SECURITY: SECRET_KEY is the default or shorter than 32 characters` | `SECRET_KEY` of the deployment | set a random value of 32 characters or more (`openssl rand -hex 32`), restart; everyone signs in again |
| `docker compose up` refuses: `set SECRET_KEY in .env` or `set POSTGRES_PASSWORD in .env` | `.env` | fill both values; keep the existing `POSTGRES_PASSWORD` of an existing volume |
| Reports refused with `Identifiant SMTP refusé sans chiffrement` | Admin → SMTP | turn on TLS or SSL: since 5.5.0 a username is never sent in clear |
| Saving SMTP or log export says `La destination a changé` | host, port, user or destination changed with the secret left masked | type the password or the key again |
| An administrator is refused at Entra / OIDC login (`Ce compte ne se connecte pas par SSO`) | the IdP does not send `email_verified: true` and the account is not linked yet | sign in once locally (or break-glass), or link it by its IdP subject |
| Login throttled for everyone at once | more than one proxy in front? | set `TRUSTED_PROXY_HOPS` to the number of proxies that append to `X-Forwarded-For` |
| Database lost or corrupted | the last valid backup, then [19](19-plan-de-reprise.md) | take a dump of the broken state FIRST, verify the backup in a side database, then restore |
| Everything is slow | `teamfollowup_db_pool_overflow` > 0? then the pool is exhausted; else the p95 per route ([17](17-observabilite.md) §4) | widen the pool, or fix the query holding connections |
| Weekly reports not sent | `teamfollowup_scheduler_last_success_timestamp_seconds`; logs for `weekly scheduler error` | check the Postgres advisory lock is not held by a dead replica |
| Image build fails at `npm install` / `pip install`, `unable to get local issuer certificate` | is the workstation behind Zscaler or an HTTPS-inspecting proxy? | put the proxy root CA (PEM) in `build-certs/*.crt`, rebuild ([07](07-developer-guide.md), `build-certs/README.md`) |
| Migrations failed on boot | entrypoint logs (alembic) | fix migration, `docker compose up -d --build app`; if partial, `alembic current` + manual repair |
| Login broken (all users) | check `SECRET_KEY` changed? (invalidates sessions) | if rotated intentionally, users re-login; else restore previous secret |
| Locked out of admin | break-glass admin (`BREAKGLASS_EMAIL`, `admin@local` by default) | reset its password via DB or `BREAKGLASS_PASSWORD` + restart |
| Emails not sending | Admin → SMTP "test"; `smtp.enabled` | fix SMTP config; check app logs for send failures |
| Weekly report not sent | scheduler single-replica? `weekly_report` enabled? SMTP on? | `POST /api/admin/progress/run-weekly`; verify `last_sent_week` |
| Some report mails refused by the mail server | the diffusion history | nothing to do: since 5.5.0 only the refused mails are retried, once an hour, the same day (`retry_day`, `retry_done`) |
| SSO fails with `self signed certificate in certificate chain` | is the IdP issued by an internal authority? Admin → SSO "test the connection" | import the authority in Admin → Autorités de certification; applies at once, no restart ([05](05-security.md)) |
| SMTP or SAML metadata unreachable, certificate error in the logs | the endpoint is issued by an internal authority | import that authority in Admin → Autorités de certification; do not look for a switch to disable the check, there is none |
| An environment variable was changed and nothing happened | env config is read at boot | restart (Admin → Ops → Restart, or redeploy) |
| Need to debug without shell access | Admin → Ops → logs | set the level to DEBUG (persist off), clear the buffer, reproduce, download, then set it back |

## Rollback

Code rollback = redeploy previous image tag. **Migrations are not auto-reverted** - if a release
added a migration, roll it back explicitly (`alembic downgrade`) *before* deploying older code that
doesn't expect the new schema. Prefer additive, backward-compatible migrations.
</content>
