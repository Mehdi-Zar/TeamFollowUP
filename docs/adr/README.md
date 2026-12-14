# Architecture Decision Records (ADR)

Reconstructed (retroactive) records of the significant decisions embodied in the codebase.
Format per ADR: **Status, Context, Options Considered, Decision, Rationale, Consequences,
Risks, Future Evolution**.

## Registry

| ADR | Title | Status |
|-----|-------|--------|
| [0001](0001-monolith-serves-spa.md) | Monolith serves the SPA (single deployable) | Accepted |
| [0002](0002-postgresql-datastore.md) | PostgreSQL as the system of record | Accepted |
| [0003](0003-session-cookie-auth.md) | Session-cookie auth with OIDC/SAML/break-glass | Accepted |
| [0004](0004-app-settings-json-config.md) | Runtime config as JSON in `app_settings` | Accepted |
| [0005](0005-persona-capability-model.md) | Persona → capability authorization model | Accepted |
| [0006](0006-module-feature-flags.md) | Module on/off flags (404 on disabled) | Accepted |
| [0007](0007-derived-objective-status.md) | Objective RAG status is derived, not entered | Accepted |
| [0008](0008-server-side-report-rendering.md) | Server-side report/roadmap rendering (HTML + PPTX) | Accepted |
| [0009](0009-in-process-scheduler.md) | In-process background scheduler | Accepted (revisit at scale) |
| [0010](0010-alembic-migrations.md) | Alembic migrations as schema source of truth | Accepted |
| [0011](0011-api-keys-and-scopes.md) | API keys & scopes (read-only machine access) | Accepted |
| [0012](0012-gcp-auth-keyless.md) | GCP auth for log export: keyless by default (ADC/WIF/impersonation, key last) | Accepted |
| [0013](0013-tls-terminated-by-the-infrastructure.md) | TLS terminated by the infrastructure, never by the app | Accepted |
| [0014](0014-platform-is-the-steerco-reporting-unit.md) | La plateforme est l'unite de reporting du Steerco | Accepted, propriete par element remplacee par 0018 |
| [0015](0015-otd-has-two-scopes.md) | Un engagement OTD a deux portees, et deux liens vers les jalons | Superseded by 0026 |
| [0016](0016-a-version-is-a-day-replayed-from-frozen-submissions.md) | Une version est une journee, rejouee depuis les saisies figees | Accepted |
| [0017](0017-templates-drive-the-renderers-and-the-preview-reads-the-deck.md) | Les modeles pilotent les renderers, et l'apercu lit le deck | Accepted |
| [0018](0018-steerco-is-a-topic-of-its-own.md) | Le Steerco est un sujet a part, mene par des Steerco leaders | Accepted |
| [0019](0019-steerco-contributors.md) | Des contributeurs Steerco, plateforme par plateforme | Accepted |
| [0020](0020-customer-success-module.md) | Customer Success, un module à part pour suivre les projets livrés | Accepted |
| [0021](0021-remote-work-is-not-an-absence.md) | Le télétravail n'est pas une absence : une vue « Sur site / À distance » | Accepted |
| [0022](0022-customer-success-backups.md) | Customer Success : corbeille, fichier restaurable projet par projet, copie GCS en écriture seule | Accepted |
| [0023](0023-customer-success-finances.md) | Customer Success : des finances pour piloter, pas une comptabilité | Accepted |
| [0024](0024-licence-par-tribe.md) | Licence par tribe, vérifiée hors ligne | Superseded by 0025 |
| [0025](0025-licence-au-nom-de-la-tribe.md) | Une licence par tribe, au nom de la tribe | Accepted |
| [0026](0026-initiative-tag-jalon-et-otd-confidentiel.md) | Une initiative nommee par un tag, un OTD par jalon, confidentiel | Accepted |
| [0027](0027-nature-du-jalon-et-dependance-jalon.md) | Un jalon est technique ou fonctionnel, et peut attendre d'autres jalons | Accepted |

## Dependency map

```mermaid
flowchart TB
  0001 --> 0008
  0002 --> 0004
  0002 --> 0010
  0003 --> 0005
  0005 --> 0006
  0004 --> 0005
  0004 --> 0006
  0009 -.revisit.-> SCALE[Horizontal scale]
```

## Future ADR candidates
- Observability stack choice, Scheduler externalization, Multi-tenancy strategy, Frontend test
  stack, CD/environment promotion, Design-token system.
</content>
