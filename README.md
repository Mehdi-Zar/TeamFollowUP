# TeamFollowUP

Outil interne de pilotage d'une tribe organisée en **squads** (un cloud provider,
un service, un domaine data…). Chaque squad a un **responsable (leader)** qui saisit
sa **roadmap trimestrielle** (jalons par quarter, chacun rattaché à une **initiative**
de la tribe, avancement calculé à partir des jalons). L'outil consolide tout dans un **dashboard de cartes** conçu pour faire
remonter ce qui dérape (le pire en haut), avec **historisation** et **suivi de la
fraîcheur** des données.

Charte graphique maison : `theme.css` à tokens (thème navy `#1E2761`, accent `#175CD3`).

## Documentation complète

La documentation produit/technique/ops **à jour et faisant foi** se trouve dans **[`docs/`](docs/README.md)** :
architecture (diagrammes Mermaid), [modèle de données + ERD](docs/03-data-model.md),
[référence API](docs/04-api-reference.md) (+ `docs/openapi.json`), [sécurité](docs/05-security.md),
[runbook d'exploitation](docs/06-operations-runbook.md), [guide développeur](docs/07-developer-guide.md),
[stratégie de tests](docs/08-testing-strategy.md), [rapport d'audit](docs/09-audit-report.md),
[dette & risques](docs/10-tech-debt-and-risk-register.md),
[roadmap & enterprise-readiness](docs/11-roadmap-and-enterprise-readiness.md),
le **[guide de déploiement (VMware, GCP, cloud souverain, AWS, Azure)](docs/12-deployment-guide.md)**, le
[banc Kubernetes de bout en bout avec Keycloak (OIDC et SAML)](docs/16-banc-kubernetes-sso.md)
et les [ADR](docs/adr/README.md).

> **Déploiement en production** (cloud ou on-prem) : voir le
> **[guide de déploiement](docs/12-deployment-guide.md)**. En prod, mettez
> `PUBLIC_BASE_URL` = l'adresse que les utilisateurs tapent (elle sert de base à
> toutes les URL de rappel SSO ; en `https://`, le cookie de session devient
> `Secure`), et un `SECRET_KEY` / mot de passe DB issus d'un coffre de secrets.

> Note : certaines sections ci-dessous décrivent le produit initial ; en cas de divergence,
> **`docs/` fait référence** (ex. depuis la version 5.0.0, les objectifs de squad et les thèmes
> de jalon n'existent plus, les jalons se rangent par **initiative** et l'OTD est **confidentiel**,
> voir [41](docs/41-refonte-initiatives-jalons-otd.md) ; l'accès aux sections est piloté par la matrice **Personas → capacités**).

## Démarrage en une commande

Prérequis : Docker + Docker Compose.

```bash
cp .env.example .env
# Renseignez SECRET_KEY (openssl rand -hex 32) et POSTGRES_PASSWORD dans .env :
# sans eux, docker compose refuse de démarrer. Pour les données de démo :
# SEED_DEMO=true et, au choix, SEED_DEMO_PASSWORD.
docker compose up -d --build
```

Puis ouvrez **http://localhost:8000**. L'app sert l'UI et l'API sur ce **port
unique**, en **HTTP simple**. Le **TLS est assuré par l'infrastructure** en amont
(Gateway API sur GKE, ALB, reverse proxy), redirection HTTP→HTTPS comprise
([ADR-0013](docs/adr/0013-tls-terminated-by-the-infrastructure.md)).

> **Une seule URL à connaître.** Dès que l'application est déployée derrière une
> vraie adresse, renseignez `PUBLIC_BASE_URL` (ou le champ **URL publique** dans
> Administration → Authentification) : toutes les URL de rappel OIDC et SAML en
> sont dérivées. Voir « Brancher OIDC » plus bas.

Au premier démarrage, le conteneur `app` attend PostgreSQL, applique les migrations
Alembic, crée le **compte de secours** (breaking-glass) et applique le **seed de
démonstration** (9 squads, roadmaps trimestrielles, dont 2 squads à donnée périmée)
si `SEED_DEMO=true`. Par défaut (`SEED_DEMO=false`), la base démarre vide.

### Se connecter

| Persona | Identifiant | Mot de passe |
|---------|-------------|--------------|
| Compte de secours (admin) | `BREAKGLASS_EMAIL` (`admin@local` par défaut) | `BREAKGLASS_PASSWORD` de `.env` |
| Administrateur (démo) | `marie.tribe@local` | mot de passe de démo |
| Tribe leader | `nadia.n1@local` | mot de passe de démo |
| Squad leader | ex. `sara.gcp@local`, `ana.paiements@local` | mot de passe de démo |
| Membre (lecture seule) | `hugo.member@local` | mot de passe de démo |

> En tant qu'**administrateur**, utilisez le sélecteur « Voir en tant que » dans l'en-tête
> pour prévisualiser l'application telle que la voit chaque persona (aperçu en lecture seule).

> Si `BREAKGLASS_PASSWORD` est vide dans `.env`, un mot de passe aléatoire est
> généré et imprimé dans les logs : `docker compose logs app | grep -i secours`.

Tous les comptes de démonstration partagent le mot de passe `SEED_DEMO_PASSWORD` de
`.env`. S'il est vide, un mot de passe aléatoire est écrit une fois dans les logs :
`docker compose logs app | grep -i "démonstration"`.

## Modèle

- **Squad** : liste plate, chaque squad a un **responsable** (squad leader), une **équipe**
  (membres : fiches personnes, optionnellement reliées à un compte), un ou plusieurs
  **produits** et, en option, du **hardware**.
- **Initiatives** : les sujets de l'année de la tribe, transverses aux squads, nommés par un
  **tag** court (unique dans la tribe et l'année) avec un titre et une description. Créées à la
  volée depuis un jalon par toute personne qui fait le reporting ; le tribe leader les renomme,
  les fusionne, les reconduit sur l'année suivante et supprime celles qui sont vides.
- **Roadmap** : des **jalons** rattachés à une initiative et à un **quarter** (`année` +
  `Q1..Q4`, mois facultatif), avec un statut (dans les temps / à risque / bloqué / terminé).
  L'avancement d'un quarter est **calculé** à partir de ses jalons ; la squad peut seulement
  déclarer un quarter « non concerné ». La roadmap montre un couloir par tag d'initiative.
- **OTD** : l'engagement du management sur la date d'un jalon, posé par le tribe leader.
  **Confidentiel** (il compte dans le bonus du squad leader) : il n'apparaît que dans le menu
  **OTD**, pour le squad leader et ses co-leaders (leurs squads), le tribe leader et l'admin.
- En détail : **KPIs** chiffrés, **équipe / organigramme de la squad**, **historique** des
  soumissions + comparaison, **exports**.
- **Comitologie** (optionnelle, module *Comitologie* désactivé par défaut) : le squad leader
  déclare les **comités récurrents** de sa squad (nom, objectif, fréquence, jour, heure, durée,
  participants), présentés en **tableau** avec édition en modale ; le tribe leader en a la
  **visibilité**. Activable depuis Administration → Services.

## Fonctionnalités

- **Dashboard (accueil)** : compteurs globaux + **grille de grandes cartes par squad**, chaque
  carte affichant la pastille de statut, les **4 mini-barres Q1→Q4**, les jalons terminés/bloqués/à risque, le nombre de membres et la fraîcheur. Sélecteur
  d'**année**, filtres **statut / fraîcheur**. Clic → détail.
- **Détail squad** : en-tête avec **produits & hardware** de la squad + le squad leader ;
  **initiatives** où la squad a des jalons, **roadmap détaillée** par quarter, **messages clés**
  (succès / alerte / risque, horodatés), **budget** (total / consommé / prévision + statut
  RAG, visible uniquement par l'admin, le tribe leader et le squad leader concerné), KPIs,
  **équipe (organigramme)**, historique + comparaison, **exports HTML & PPTX** au rendu
  fidèle à l'écran.
- **Saisie (guidée)** : page unique avec bandeau explicatif et **checklist de complétion** ;
  édition de la roadmap (jalons, chacun dans une initiative, et case « non concerné » par
  quarter), des KPIs et de l'**équipe** ; bouton **« Soumettre »** → instantané immuable + fraîcheur.
- **Organigramme global** : arbre éditable de la tribe (un nœud peut être relié à une squad
  pour afficher son statut), **modifiable par le tribe leader** ; clic sur un nœud relié → détail.
- **Aperçu persona** : l'admin peut voir l'app « en tant que » chaque rôle (lecture seule).
- **Administration** (admin) : **navigation latérale groupée** (Organisation, Configuration,
  Authentification & Email, Modération & Journaux) ; CRUD squads (nom, responsable, ordre,
  **produits & hardware**), CRUD utilisateurs & rôles, modules, personas, réglages, journal
  d'audit. Gestion des squads aussi via **« Manage my squads »** (produits/hardware, budget,
  activation des KPIs).
- **Exports** : rapport imprimable / PDF (dashboard et par squad, format unifié, via
  l'impression du navigateur) et export CSV.
- **Autorités de certification** : depuis **Administration → Autorités de
  certification**, import des **CA racines et intermédiaires** internes. Elles servent
  à vérifier les appels sortants de l'app (IdP OIDC ou SAML, SMTP, export de journaux),
  ce qui permet de joindre un point d'accès émis par une autorité privée sans jamais
  désactiver la vérification.
- **API REST documentée** : Swagger sur **/docs** (`http://localhost:8000/docs` en local).

## Statut d'une squad (calculé côté serveur)

- **rouge / bloqué** si ≥1 jalon du **quarter courant** est bloqué ;
- sinon **orange / sous tension** si ≥1 jalon du quarter courant est à risque ;
- sinon **vert / tenu**.

La donnée est **périmée** si la dernière soumission dépasse le seuil (défaut 7 jours,
`STALENESS_THRESHOLD_DAYS`, modifiable dans Administration), indépendamment du statut.

## Personas / rôles

- **admin** : accès total ; seul à voir l'Administration et les Réglages. Peut prévisualiser
  l'application « en tant que » n'importe quelle persona (aperçu lecture seule).
- **tribe_leader** : crée et gère les squads, gère les membres, **gère les initiatives**
  (renommer, fusionner, reconduire), **pose les OTD** des jalons de sa tribe, construit et modifie l'**organigramme global** de la tribe.
- **squad_leader** : gère **sa** squad - roadmap (jalons), KPIs, membres ; soumet
  les cycles. Voit les OTD de ses squads dans le menu OTD et en **déclare la livraison**.
- **member** : lecture seule de ce que voit un squad leader (dashboard, détail, organigramme).

## Variables d'environnement

Toutes les variables ont un défaut fonctionnel (voir `.env.example`).

| Variable | Défaut | Rôle |
|----------|--------|------|
| `APP_HTTP_PORT` | `8000` | Port hôte (port unique de l'app, en HTTP simple). |
| `PUBLIC_BASE_URL` | *(vide → déduit de la requête)* | URL publique de l'app (`https://teamfollowup.exemple.com`). Base de toutes les URL de rappel SSO. |
| `COOKIE_SECURE` | *(suit `PUBLIC_BASE_URL`)* | Non renseigné : `true` si `PUBLIC_BASE_URL` est en `https://`, `false` sinon. Une valeur explicite l'emporte. |
| `POSTGRES_DB` / `POSTGRES_USER` | `tribe` | Base PostgreSQL (interne). |
| `POSTGRES_PASSWORD` | *(obligatoire)* | Mot de passe de la base ; compose refuse de démarrer sans lui. |
| `SECRET_KEY` | *(obligatoire)* | Clé de signature des sessions, 32 caractères aléatoires au moins. L'app refuse de démarrer avec une clé plus courte ou l'ancienne valeur par défaut. |
| `STALENESS_THRESHOLD_DAYS` | `7` | Seuil de péremption (jours). |
| `SEED_DEMO` | `false` | Seed de démonstration au premier démarrage. |
| `SEED_DEMO_PASSWORD` | *(vide → aléatoire)* | Mot de passe des comptes de démonstration. |
| `BREAKGLASS_EMAIL` | `admin@local` | Email du compte de secours. En production, une adresse que personne ne devine. |
| `TRUSTED_PROXY_HOPS` | `1` | Nombre de proxys devant l'app qui ajoutent leur entrée à `X-Forwarded-For`. |
| `BREAKGLASS_PASSWORD` | *(vide → aléatoire)* | Mot de passe du compte de secours. |
| `OIDC_ENABLED` + `OIDC_*` | `false` | Login OIDC (Authorization Code + PKCE). |
| `SAML_ENABLED` + `SAML_*` | `false` | Login SAML 2.0 (cible PingFederate). |

## L'URL publique, base de toute la configuration SSO

Les trois URL qu'un fournisseur d'identité réclame ne sont jamais à écrire à la
main : ce sont toujours l'**URL publique de l'application** suivie d'un chemin fixe.

| Ce que l'IdP demande | Valeur |
|----------------------|--------|
| URL de redirection OIDC | `<URL publique>/api/auth/oidc/callback` |
| Entity ID SAML (SP) | `<URL publique>/api/auth/saml/metadata` |
| ACS URL SAML | `<URL publique>/api/auth/saml/acs` |

L'URL publique est **l'adresse que vos utilisateurs saisissent dans leur navigateur**,
et non le port d'écoute du conteneur : derrière une Gateway, le pod parle HTTP sur
`:8000` alors que l'URL publique est `https://teamfollowup.exemple.com` sur le port 443.

Elle se définit à deux endroits, au choix :

- **Administration → Authentification**, champ « URL publique » (à chaud, sans
  redémarrage). L'écran affiche ensuite les trois URL ci-dessus **prêtes à copier**
  chez l'IdP, avec un bouton de copie.
- la variable `PUBLIC_BASE_URL` dans `.env` (utile pour un déploiement scripté).

Laissée **vide**, l'app déduit l'URL de chaque requête reçue, en tenant compte de
`X-Forwarded-Proto` / `X-Forwarded-Host` : c'est déjà correct en local et pour tout
déploiement joignable par une seule adresse. Renseignez-la dès que ce n'est plus le cas.

## Brancher OIDC

1. Renseignez l'**URL publique** (voir ci-dessus).
2. Déclarez une application cliente chez votre fournisseur d'identité, en y copiant
   l'URL de redirection affichée dans Administration → Authentification. Elle doit
   correspondre **à l'identique** : le moindre écart de host, de port ou de slash
   final fait échouer la connexion.
3. Dans `.env` : `OIDC_ENABLED=true`, `OIDC_ISSUER_URL`, `OIDC_CLIENT_ID`,
   `OIDC_CLIENT_SECRET`, `OIDC_SCOPES` (ou les mêmes champs dans l'écran d'administration).
   `OIDC_REDIRECT_URI` reste **vide** : il est dérivé de l'URL publique. Ne le
   renseignez que pour forcer une URL imposée par un enregistrement IdP existant.
4. `docker compose up -d`. Un bouton « Se connecter via OIDC » apparaît ; le compte
   est créé à la volée **en attente**, puis validé depuis le menu « Accès ».

## Brancher SAML / PingFederate

1. Renseignez l'**URL publique** (voir ci-dessus).
2. Côté PingFederate, créez une connexion SP avec l'**Entity ID** et l'**ACS URL**
   (binding HTTP-POST) affichés dans Administration → Authentification, ou importez
   directement les métadonnées SP publiées sur `<URL publique>/api/auth/saml/metadata`.
   **NameID** : e-mail ; **attributs** : `email`, `displayName`.
3. Dans `.env` : `SAML_ENABLED=true`, `SAML_IDP_METADATA_URL` (ou `_PATH`), et
   `SAML_SP_CERT` / `SAML_SP_KEY` si la signature est requise. `SAML_SP_ENTITY_ID`
   et `SAML_ACS_URL` restent **vides** (dérivés de l'URL publique).

Avec OIDC et SAML à `false`, l'application reste pleinement fonctionnelle via le compte de secours.

## Tests

```bash
docker compose run --rm app pytest
```

Couvrent : statut dominant (roadmap du quarter), fraîcheur, avancement par
quarter, snapshot immuable + comparaison, et contrôle d'accès par rôle.

## Structure du dépôt

```
.
├── docker-compose.yml          # services app + db, volume persistant
├── Dockerfile                  # multi-stage : build React → runtime FastAPI
├── .env.example                # toutes les variables, commentées
├── README.md / DECISIONS.md
├── docs/                       # doc produit/tech/ops (faisant foi) + guide de déploiement (12)
├── backend/
│   ├── app/                    # FastAPI : models, routers, auth, seed, status, report
│   ├── alembic/                # migrations (appliquées au démarrage)
│   ├── scripts/                # scripts ponctuels (seed de l'org réel, prune users)
│   └── tests/                  # pytest
└── frontend/                   # React + Vite + TS (charte navy, sans Tailwind)
```

## Arrêt / réinitialisation

```bash
docker compose down            # arrête (données conservées)
docker compose down -v         # arrête et SUPPRIME les données (volume db)
```
