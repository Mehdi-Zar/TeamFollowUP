# TeamFollowUP - Documentation

> Outil de pilotage de tribe (organisation Agile à l'échelle) : consolidation de l'avancement
> des squads, roadmap, engagements (OTD), KPIs, revue (COPIL), fil d'actualité, organigramme et exports.

This documentation set is designed so that a new engineer, CTO, auditor, operator or client can
understand, run, operate and extend the product **without further explanation**.

## Index

| # | Document | Audience |
|---|----------|----------|
| 01 | [Product Overview](01-product-overview.md) | Everyone / Exec / PM |
| 02 | [Architecture](02-architecture.md) | Engineers / Architects |
| 03 | [Data Model & Dictionary](03-data-model.md) | Engineers / DBA |
| 04 | [API Reference](04-api-reference.md) | Engineers / Integrators |
| 05 | [Security Model](05-security.md) | Security / Engineers |
| 06 | [Operations Runbook](06-operations-runbook.md) | Ops / SRE |
| 07 | [Developer Guide](07-developer-guide.md) | Engineers |
| 08 | [Testing Strategy](08-testing-strategy.md) | QA / Engineers |
| 09 | [Audit Report (consolidated)](09-audit-report.md) | Exec / Tech leads |
| 10 | [Technical Debt & Risk Register](10-tech-debt-and-risk-register.md) | Tech leads |
| 11 | [Roadmap & Enterprise Readiness](11-roadmap-and-enterprise-readiness.md) | Exec / Architects |
| 12 | [Deployment Guide (VMware, GCP, Sovereign cloud, AWS, Azure)](12-deployment-guide.md) | Ops / Architects |
| 13 | [Maintenance & Updates (ship new versions, keep data)](13-maintenance-and-updates.md) | Ops / Architects |
| 14 | [Import de l'organisation (Excel)](14-import-organisation.md) | Ops / Admins |
| 15 | [Steerco (saisie mensuelle & one-pager)](15-steerco.md) | PM / Admins / Engineers |
| 16 | [Banc Kubernetes de bout en bout (OIDC + SAML)](16-banc-kubernetes-sso.md) | Ops / Engineers |
| 17 | [Observabilité (métriques, tableaux de bord, alertes)](17-observabilite.md) | Ops / SRE |
| 18 | [Tests de bout en bout (Playwright)](18-tests-e2e.md) | QA / Engineers |
| 19 | [Plan de reprise (sauvegardes, restauration, exercices)](19-plan-de-reprise.md) | Ops / SRE |
| 20 | [Données personnelles et rétention (RGPD)](20-donnees-personnelles-et-retention.md) | DPO / Ops / Exec |
| 21 | [Donnees : remise a zero et sauvegardes](21-donnees-remise-a-zero-et-sauvegardes.md) | Admins |
| 22 | [Ecran de connexion (ordre, libelles, lien de secours)](22-ecran-de-connexion.md) | Admins |
| 23 | [Personnalisation (couleurs, logos, densite)](23-personnalisation.md) | Admins |
| 24 | [Exports d'une squad : la frise de l'annee et le moral](24-exports-frise-annuelle-et-moral.md) | Squad leaders / Tribe leaders |
| 25 | [Acces, et les ecrans qui gerent une squad](25-acces-et-ecrans-de-gestion.md) | Admins / Tribe leaders |
| 26 | [Ranger les ecrans : menus, valeurs par defaut, mode d'emploi](26-ranger-les-ecrans.md) | Admins |
| 27 | [Le parcours de reporting, et les trois listes du tableau de bord](27-parcours-de-reporting-et-listes.md) | Squad leaders / Tribe leaders |
| 28 | [Socle applicatif reutilisable (demarrer une autre application)](28-socle-applicatif-reutilisable.md) | Engineers / Architects |
| 29 | [Les versions d'un document : relire le dashboard d'une date passee](29-versions-des-documents.md) | Squad leaders / Tribe leaders |
| 30 | [Rapports planifies, mails de modification et droits d'administration](30-rapports-notifications-et-droits.md) | Admins / Tribe leaders |
| 31 | [Coherence de la saisie et du reporting](31-coherence-saisie-et-reporting.md) | Squad leaders / Tribe leaders |
| 32 | [Mails et documents envoyes](32-mails-et-documents-envoyes.md) | Admins / Tribe leaders |
| 33 | [Sécurité : pentest et durcissement](33-securite-et-pentest.md) | Admins / Ops |
| 34 | [Annuaire d'entreprise et provisioning SCIM](34-annuaire-et-scim.md) | Admins |
| 35 | [Studio des exports : mettre en page les documents](35-studio-des-exports.md) | Tribe leaders, squad leaders, admins |
| 36 | [Statut des OTD : règles, confidentialité et cas particuliers](36-statut-des-otd.md) | Tribe leaders, squad leaders |
| 37 | [Customer Success : suivre les projets livrés](37-customer-success.md) | Équipe CS, tribe leaders, admins |
| 38 | [Customer Success : corbeille, sauvegarde et copie GCS](38-sauvegarde-customer-success.md) | Équipe CS, admins, infra GCP |
| 39 | [Licence](39-licence.md) | Éditeur, admins |
| 40 | [Relance du reporting](40-relance-reporting.md) | Tribe leaders, admins |
| 41 | [Refonte Initiatives, Jalons, OTD (5.0.0) : modèle, reprise de l'existant](41-refonte-initiatives-jalons-otd.md) | Tribe leaders, admins, engineers |
| 42 | [Jalons techniques, fonctionnels et dépendances entre jalons (5.2.0)](42-jalons-techniques-et-dependances.md) | Tribe leaders, squads, engineers |
| - | [Guide des menus (captures, regenerable)](Guide-des-menus.html) | Tout le monde |
| - | [Architecture Decision Records (ADR)](adr/README.md) | Engineers / Architects |

## At a glance

- **Stack**: FastAPI (Python 3.12) + SQLAlchemy 2 + PostgreSQL 16, React 18 + TypeScript + Vite (SPA).
- **Packaging**: single Docker image (multi-stage) - the API also serves the built SPA. `docker compose` adds Postgres.
- **Auth**: signed session cookie, local password (Argon2), OIDC (Authlib), SAML (python3-saml), break-glass admin.
- **Authorization**: role tiers + a configurable **persona → capability** matrix + per-module on/off switches.
- **Per squad**: products & hardware, detailed roadmap (jalons grouped by tribe initiative tags), curated key messages, and **budget tracking** (total / spent / forecast → on-track / at-risk / over), visible only to admin, the tribe leader and the squad's leader and co-leaders.
- **OTD**: one dated management commitment per jalon, confidential: only the OTD menu (and its own export) shows it, to the squad's leader and co-leaders, the tribe leader and the admin ([36](36-statut-des-otd.md)).
- **Size**: ~18k LOC backend, ~16k LOC frontend, 25 API routers, 32 tables, 32 migrations.
- **Tests**: 52 backend modules (**523 tests**, 77% covered, gated in CI) + 6 frontend modules (Vitest, **23 tests**) + **48 Playwright** end-to-end against the real Docker stack (every page opened and checked for render errors, failed calls and untranslated labels) + an 18-check Kubernetes/Keycloak SSO bench.
- **Observability**: Prometheus `/metrics`, seven alert rules, a ready-to-run Grafana stack (`ops/`).

See [01-product-overview](01-product-overview.md) for the full picture.
</content>
