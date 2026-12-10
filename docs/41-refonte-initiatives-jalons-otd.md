# 41. Refonte Initiatives, Jalons, OTD : plan et reprise de l'existant

Statut : **réalisé dans la version 5.0.0** (décision : [ADR 0026](adr/0026-initiative-tag-jalon-et-otd-confidentiel.md)). Le plan ci-dessous est gardé tel qu'il a été validé.

## 1. Le modèle cible

```
Initiative (tribe, année)  : tag court unique + titre + description
   └─ Jalon (une squad)    : libellé, trimestre, mois facultatif, EA/GA, statut, dépendances
        └─ OTD (0 ou 1)    : date engagée par le management, figée, confidentielle
```

| Objet | Règles |
|---|---|
| Initiative | Transverse aux squads de la tribe. Vaut pour une année. Le **tag** est unique dans la tribe et l'année : c'est lui qui nomme le couloir de la roadmap. Créée par le tribe leader, ou à la volée depuis la fiche d'un jalon par toute personne qui fait la saisie. Le tribe leader renomme, fusionne, supprime et, depuis la fiche d'une initiative, range un jalon sous une autre initiative de la même année (menu « Initiative » sur la ligne du jalon). Une initiative qui a des jalons ne se supprime pas : on la fusionne. Le bouton « Reconduire en N+1 » copie le tag, le titre et la description, garde un lien vers l'originale et propose d'emmener les jalons non terminés. |
| Jalon | Appartient obligatoirement à une initiative de la même tribe et de la même année. Une squad est responsable, les autres apparaissent en dépendances. Le trimestre est obligatoire, le mois facultatif (cohérent avec le trimestre). Le statut reste saisi par la squad. |
| OTD | Porte sur un seul jalon, et un jalon a au plus un OTD. Posé, modifié ou annulé par le tribe leader ou l'admin, sans plafond par mois. La date engagée est au moins au mois. L'OTD est à risque dès que la date prévue du jalon dépasse la date engagée. **Confidentiel** (§ 2). |

Ce qui disparaît :
- le thème du jalon ;
- les OTD de squad (portée « squad ») ;
- l'OTD qui regroupe plusieurs jalons ;
- le plafond de 2 OTD par mois ;
- le report automatique des OTD au 1er janvier ;
- la squad, le porteur et l'échéance de l'initiative ;
- les objectifs de squad (déjà retirés) ;
- le type de squad ;
- le commentaire par trimestre.

Ce qui reste :
- le % d'avancement par trimestre, déjà calculé à partir des jalons ;
- la case **« non concerné »** d'un trimestre, pour une squad qui démarre en cours d'année.

## 2. L'OTD est confidentiel

L'OTD compte dans le bonus du squad leader. Il n'apparaît donc **que dans le menu OTD**, qui a son propre menu d'export.

| Qui | Ce qu'il voit dans le menu OTD |
|---|---|
| Admin, tribe leader | Tous les OTD de la tribe, le taux OTD de l'année. Il pose, modifie et annule les OTD. |
| Squad leader, co-leaders | Les OTD des squads qu'ils mènent, anciens et nouveaux. Ils déclarent la livraison. |
| Contributeurs, membres, autres | Rien : le menu n'apparaît pas. |

Partout ailleurs, l'OTD est **retiré** :
- roadmap ;
- frise de la squad ;
- exports HTML et PPTX ;
- studio d'export ;
- mails de diffusion et de changement ;
- saisie ;
- page squad ;
- historique des rapports ;
- notifications.

L'API applique la même règle : `/api/otds` ne répond qu'aux rôles ci-dessus, et aucune autre route ne renvoie d'information d'OTD. Aujourd'hui, toute la tribe lit tous les OTD, y compris par l'API : c'est la rupture la plus sensible de la refonte.

Le menu OTD contient :
- la liste, filtrable par squad, année et statut ;
- le détail d'un OTD : son jalon, la date engagée, la date initiale, la date prévue et le statut avec ses raisons ;
- la déclaration de livraison ;
- pour le tribe leader, la création depuis un jalon ;
- un menu **Exporter** (Excel, HTML, PPTX) limité à ce que la personne a le droit de voir.

## 3. Ce que l'existant contient (sauvegarde locale du 05/11/2026)

| Donnée | Volume | Devenir |
|---|---|---|
| Initiatives | 27, aucune n'a de jalon rattaché, aucune n'a de tag | Gardées, tag provisoire, à reprendre (§ 5.2) |
| Thèmes des jalons | 6 thèmes sur 89 jalons | Deviennent des initiatives (tag = nom du thème) |
| Jalons | 89, tous en 2026 | Gardés, rattachés à l'initiative issue de leur thème |
| OTD | 71 (49 management, 22 squad), 56 et 44 liens jalon | **Gardés, figés**, visibles dans le menu OTD (§ 5.4) |
| Objectifs | 0 | Table supprimée |
| Commentaires trimestriels | 1 | Supprimés. Les cases « non concerné » sont gardées |
| Rapports soumis (figés) | 5 | Jamais modifiés, toujours lisibles, sans OTD (§ 6) |
| Gabarits du studio d'export | 18 | Réécrits par la migration (§ 7) |

Il faudra refaire ce comptage sur la sauvegarde la plus récente (`backups/avant-diffusions-2026-11-27.dump`), puis sur la production avant la mise en service.

## 4. Le schéma

Une migration Alembic `0059_initiative_tag_otd_jalon`, en trois temps dans le même fichier : ajouter, reprendre les données, retirer.

| Table | Ajout | Retrait |
|---|---|---|
| `initiatives` | `tag` (String 40, NOT NULL après reprise), `carried_from_id`, `reviewed` (bandeau de reprise), unicité (`tribe_id`, `year`, `tag`) | `squad_id`, `owner`, `deadline`, `owner_user_id` |
| `roadmap_items` | `month` (1 à 12, NULL), `initiative_id` NOT NULL, clé étrangère en RESTRICT | `theme`, `objective_id`, `squad_otd_id`, `otd_id` |
| `otds` | `roadmap_item_id` UNIQUE, NULL pour un OTD figé ; `frozen` (booléen) ; `frozen_snapshot` (JSON : squads, jalons et statut au jour de la migration) ; `squad_id` gardé et rempli pour savoir quel squad leader voit l'OTD | `scope` (sa valeur part dans `frozen_snapshot`), `carried_from_id` |
| `squads` | | `squad_type` |
| `quarter_progress` | | colonne `comment` (la table reste pour `not_applicable`) |
| `objectives` | | table supprimée |

## 5. La reprise des données, étape par étape

La migration tourne seule au démarrage du conteneur (`alembic upgrade head` dans `docker-entrypoint.sh`). En production, il n'y a ni shell ni accès à la base : tout doit être automatique et sûr, et aucune étape ne dépend d'une saisie humaine.

### 5.1 Sauvegarder avant de toucher

1. **Avant de déployer**, l'admin fait une sauvegarde dans Administration > Données (instantané) et la télécharge. C'est le seul retour arrière en production.
2. La migration ne supprime aucune donnée utile sans l'avoir recopiée (OTD dans `frozen_snapshot`, thèmes dans les tags).

### 5.2 Initiatives et thèmes

1. Chaque initiative existante reçoit un **tag provisoire** : les premiers mots de son titre, tronqués à 40 caractères et rendus uniques dans la tribe et l'année (suffixe « 2 », « 3 » en cas de collision). Elle est marquée « à vérifier ».
2. Pour chaque couple (tribe, année, thème) des jalons, une initiative est créée avec le thème comme tag et comme titre, et marquée « à vérifier ». Exception : si une initiative de la même tribe et de la même année porte déjà ce tag (comparaison sans casse ni accents), on la réutilise.
3. Chaque jalon est rattaché à l'initiative de son thème. Un jalon qui avait déjà une initiative la garde.
4. Un jalon sans thème ni initiative (normalement impossible, le thème est obligatoire) est rattaché à une initiative « À classer » de sa tribe et de son année.
5. Après la migration, le tribe leader voit sur la page Initiatives un bandeau « Reprise : N initiatives à vérifier ». Il renomme les tags provisoires et **fusionne** les initiatives issues des thèmes dans les vraies (la fusion déplace les jalons). Le bandeau disparaît quand tout est vérifié.

### 5.3 Jalons

- Le trimestre est gardé tel quel, et `month` reste vide.
- Le statut, la date de fin, les dépendances et les libellés EA/GA ne bougent pas.

### 5.4 OTD existants : gardés et figés

1. Pour chaque OTD, la migration calcule une dernière fois son statut avec l'ancienne règle (jalons multiples). Elle range dans `frozen_snapshot` :
   - la portée ;
   - les squads concernées ;
   - la liste de ses jalons, avec titre, trimestre et statut ;
   - le statut et ses raisons.
2. `squad_id` est renseigné. Pour un OTD de squad, c'est sa squad. Pour un OTD management, c'est la squad qui tient ses jalons. Si ses jalons sont répartis entre plusieurs squads, l'OTD est dupliqué en lecture, une fois par squad concernée, pour que chaque squad leader le voie dans son menu.
3. L'OTD est marqué `frozen`. Son statut ne se recalcule plus. On ne peut plus changer ses jalons ni sa date.
4. **La déclaration de livraison reste possible** (« Livré le … », « Non livré »), par le tribe leader, le squad leader et les co-leaders, pour clôturer 2026. Comme aujourd'hui, la déclaration l'emporte sur le statut figé.
5. Les liens `otd_id` et `squad_otd_id` des jalons sont ensuite supprimés : le jalon ne connaît plus ces OTD, seul `frozen_snapshot` les décrit.

### 5.5 Trimestres, type de squad, objectifs

- Le commentaire trimestriel est supprimé. La case « non concerné » est gardée.
- `squad_type` et `objectives` sont supprimés : plus rien ne les lit.

### 5.6 Lignes de base des mails

Les signatures enregistrées (`report_baselines`) contiennent les OTD. La migration retire la partie `otds` de chaque signature. Sans cela, la première diffusion annoncerait « OTD disparu » pour chaque ligne, et donc ferait fuiter les titres d'OTD.

## 6. Les rapports déjà soumis (données figées)

Les rapports soumis sont du JSON dans `report_snapshots.payload`, et **ils ne sont jamais réécrits**. Le risque est à l'affichage : un rapport « à la date du » ou le PPTX d'une semaine passée reconstruit le détail à partir de ce JSON, puis le passe dans les moteurs de rendu d'aujourd'hui.

| Lecteur | Ce qu'on fait |
|---|---|
| `reportasof._detail_from_payload` | Devient le **seul adaptateur**. Il traduit l'ancien JSON vers la nouvelle forme : le thème devient le tag du couloir, et il **retire tout ce qui concerne les OTD** (liste `otds`, `otd_id`, `squad_otd_id`, portée). Les moteurs de rendu ne connaissent plus qu'une forme. |
| `freeze_report_data` | Les OTD de la tribe disparaissent aussi des rapports datés. Cela corrige au passage un défaut existant : un rapport daté montrait les OTD d'aujourd'hui. |
| Historique et comparaison (`get_snapshot`, `_keyed`, `_diff`) | Le JSON renvoyé à l'écran est filtré : plus de section OTD, plus de champs OTD sur les jalons. Les clés disparues sont ignorées, pour éviter les faux changements entre le dernier rapport ancien et le premier nouveau. |
| `FrozenReport` côté écran | N'affiche plus de section OTD. |
| Nouveaux rapports soumis | Le JSON embarque le tag et le titre de l'initiative en clair, et **aucune** donnée d'OTD. |

Test de non-régression obligatoire : les 5 rapports soumis de la sauvegarde locale doivent produire un HTML et un PPTX sans erreur, et sans aucune trace d'OTD.

## 7. Exports, studio, mails

| Élément | Changement |
|---|---|
| Frise de la squad (HTML, PPTX) | Les boîtes deviennent une par initiative (tag). Plus d'étoile ni de légende d'OTD. |
| Roadmap (écran, HTML, PPTX) | Un couloir par tag, avec en dessous ses jalons (squad, trimestre ou mois, statut, EA/GA). Filtres par squad et par tribe. Aucune information d'OTD. |
| Liste des initiatives (HTML, PPTX) | Colonnes tag, titre, description, nombre de jalons, avancement. Plus de porteur, de squad ni d'échéance. |
| Synthèse | La tuile « OTD en retard » et le bloc « OTD de la tribe » sont retirés. |
| Gabarits du studio enregistrés | La migration réécrit les spécifications : les colonnes `owner`, `squad` et `deadline` deviennent `tag` et `description`, `show_themes` devient l'affichage des couloirs, et `show_otds`, `otd_late` et `tribe_otds` sont retirés proprement. Sans cela, la normalisation supprimerait ces choix sans prévenir. |
| Mails | Le bloc « OTD en retard » et l'événement de changement « otd » sont retirés des diffusions. L'événement « progress » (commentaire trimestriel) disparaît. |
| Export du menu OTD | Nouveau : Excel, HTML et PPTX, limités au périmètre de la personne. |

## 8. Les écrans

| Écran | Changement |
|---|---|
| Menu **OTD** (nouveau) | Voir § 2. Visible du tribe leader, de l'admin, des squad leaders et des co-leaders. |
| Saisie | Étape OTD supprimée. Étape Jalons : sélecteur d'initiative obligatoire avec création à la volée (tag, titre, description), mois facultatif, filtres et tris par initiative. Rien sur l'OTD. Étape Avancement : seule reste la case « non concerné », qui peut rejoindre l'étape Jalons. |
| Mes squads | Étape OTD et bloc « Initiatives de la squad » supprimés. |
| Page squad | Le bloc initiatives montre celles où la squad a des jalons. Pas d'OTD. |
| Initiatives | Tag, titre, description, jalons par squad et par trimestre. Actions : créer, renommer, fusionner, réaffecter un jalon à une autre initiative, reconduire en N+1, supprimer (vide seulement). Les trimestres s'écrivent Q1 à Q4, comme partout dans l'application. Bandeau de reprise (§ 5.2). |
| Roadmap | Couloirs par tag (§ 7). |
| Administration | Import Excel : onglet Initiatives avec une colonne Tag ; l'onglet OTD est retiré, puisqu'un OTD exige un jalon. Module « avancement trimestriel » renommé pour la seule case « non concerné ». Index de recherche à régénérer. |

## 9. Les autres points qu'on ne doit pas oublier

- **Calcul du statut d'OTD** (`status.otd_state`) : réécrit pour un seul jalon. Disparaissent « À cadrer », « reporté donc non livré » et le plafond mensuel. La comparaison se fait au mois quand le mois est connu, au trimestre sinon. Un OTD figé ne passe plus par ce calcul.
- **Report du 1er janvier** (`otdcarry.py` et son appel horaire dans `main.py`) : supprimé, remplacé par la reconduction manuelle des initiatives.
- **Squad qui change de tribe** : ses jalons pointent vers des initiatives de l'ancienne tribe. Règle : on les rattache à l'initiative de même tag dans la nouvelle tribe, créée si besoin. Ses OTD suivent la squad.
- **Changement d'année d'un jalon** : refusé si l'initiative n'existe pas dans l'autre année ; sinon, le jalon est rattaché à la copie reconduite.
- **Suppression d'un jalon qui porte un OTD** : refusée tant que l'OTD existe. Le tribe leader annule ou supprime d'abord l'OTD, pour qu'un engagement lié au bonus ne disparaisse jamais par accident.
- **Remise à zéro des données** (`datareset.py`) : effacer les initiatives implique d'effacer les jalons. Les OTD deviennent un domaine à part. Le domaine « objectifs » disparaît.
- **Restauration d'une sauvegarde d'avant la refonte** : aujourd'hui, aucun contrôle de version n'existe, et l'opération échouerait (initiative obligatoire) ou ramènerait des OTD incohérents. Les instantanés porteront désormais la révision du schéma, et la restauration d'un instantané plus ancien sera refusée avec un message clair. Le dump PostgreSQL reste la voie de retour arrière.
- **API publique et clés d'API** :
  - `/api/otds` change de forme et de droits ;
  - `/api/roadmap-items` exige `initiative_id`, perd `theme` et ne renvoie plus de champ d'OTD.
  
  C'est une rupture : version **5.0.0**, `openapi.json` régénéré et une note dans le CHANGELOG.
- **Fuites possibles à verrouiller par des tests** : routes de squad, tableau de bord, roadmap, rapports, studio, mails, historique, notifications, recherche de l'administration. Un test parcourt toutes les réponses avec un compte contributeur et vérifie qu'aucun titre d'OTD n'y figure.
- **Journal d'audit** : les anciennes actions restent lisibles. Nouvelles actions : `initiative.merge`, `initiative.move_jalons`, `initiative.carry`, et `otd.create` avec `roadmap_item_id`. Le journal reste réservé à l'admin.
- **Licence** : rien à changer.
- **Données de démonstration** (`seed.py`, `seed_fake.py`) : initiatives créées avant les jalons, un OTD par jalon, des noms génériques uniquement.
- **Smoke test** `e2e_test.py` à la racine : il crée des jalons avec un thème, à adapter.

## 10. Les tests

- **Backend** : environ 25 fichiers de tests sont touchés (OTD, initiatives, import, remise à zéro, frise, rapports figés). Les tests tournent sur SQLite avec `create_all` et **ne passent jamais par les migrations**. On ajoute donc un test dédié :
  1. il monte le schéma 0058 ;
  2. il insère un jeu de données représentatif (thèmes, OTD multi-jalons et multi-squads, OTD de squad, rapports soumis, gabarits de studio) ;
  3. il applique 0059 et vérifie le résultat.
- **Confidentialité** : le test de non-fuite décrit au § 9.
- **Répétition sur données réelles** : restauration de la dernière sauvegarde locale dans un PostgreSQL jetable, migration, comptages avant et après, rendu des rapports figés.
- **Frontend** :
  - `i18n.usage.test.ts` et `i18n.parity.test.ts` : les clés mortes doivent partir ;
  - `searchIndex.test.ts` : l'index est à régénérer ;
  - le parcours e2e `pages-health.spec.ts`, plus le nouveau menu OTD.

## 11. Découpage proposé

| Lot | Contenu | Livrable seul ? |
|---|---|---|
| 0. Filets de sécurité | Révision de schéma dans les instantanés, adaptateur unique des rapports figés, test de migration sur base réelle | Oui (4.10.0), sans changement visible |
| 1. Modèle et reprise | Migration 0059, API, droits OTD, statut d'OTD, suppression du report automatique, import Excel, données de démo | Non, avec le lot 2 |
| 2. Écrans et documents | Menu OTD et ses exports, saisie, Mes squads, page squad, Initiatives (fusion, reconduction, bandeau de reprise), roadmap en couloirs, retrait des OTD des exports, du studio et des mails | 5.0.0 avec le lot 1 |
| 3. Documentation | docs 01, 03, 04, 05, 24, 25, 27, 30, 31 et 36 réécrites, ADR 0015 remplacée, guide des menus régénéré, README et DECISIONS | Avec 5.0.0 |

## 12. Décisions prises (08/12/2026)

- **Initiative** : transverse, annuelle, reconductible. Un tag unique par tribe et par année. Obligatoire sur chaque jalon. Créable à la volée par toute personne qui fait la saisie. Pas de priorité, pas de texte par squad.
- **Jalon** : une squad responsable, les autres en dépendances. Trimestre obligatoire, mois facultatif.
- **OTD** : un jalon, posé par le tribe leader, sans plafond, confidentiel, visible seulement dans le menu OTD (avec ses exports), par le squad leader et ses co-leaders, le tribe leader et l'admin.
- **Anciens OTD** : gardés, figés, livraison déclarable.
- **Trimestre** : le commentaire est supprimé, la case « non concerné » est gardée.
