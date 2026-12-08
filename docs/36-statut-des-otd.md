# 36. Statut des OTD : règles et cas particuliers

Depuis la version 5.0.0, un OTD est l'engagement du management sur la date d'**un
seul jalon** : le tribe leader (ou l'admin) le pose, et un jalon en porte au plus un.
Son statut n'est jamais saisi tel quel : il se recalcule à chaque lecture par une
seule fonction (`status.otd_state`, dans `backend/app/status.py`). Ce document fixe
les règles, dit qui voit quoi, et traite les OTD d'avant la refonte. Le modèle
complet et la reprise des données sont dans [41](41-refonte-initiatives-jalons-otd.md),
la décision dans l'[ADR 0026](adr/0026-initiative-tag-jalon-et-otd-confidentiel.md).

## Un OTD est confidentiel

L'OTD compte dans le bonus du squad leader. Il n'apparaît donc que dans le menu
**OTD** (route `/otd`), qui a son propre export. Aucun autre écran, document, mail,
notification, rapport soumis, version ou bloc du studio ne le contient.

| Qui | Ce qu'il voit dans le menu OTD | Ce qu'il fait |
|---|---|---|
| Admin | tous les OTD | pose, modifie, annule, supprime, déclare la livraison |
| Tribe leader | les OTD de sa tribe, avec le taux OTD de l'année | pose, modifie, annule, supprime, déclare la livraison |
| Squad leader, co-leaders | les OTD des squads qu'ils mènent, anciens et nouveaux | déclarent la livraison |
| Contributeurs, membres, autres | rien : le menu n'apparaît pas | |

L'API applique la même règle. `GET /api/otds/access` dit à l'écran s'il affiche le
menu. `GET /api/otds` ne rend que les OTD que la personne peut voir (une liste vide
pour les autres), et un OTD hors de son périmètre répond **404**, pas 403 : une 403
confirmerait qu'il existe. Le test `tests/test_otd_confidential.py` parcourt les
réponses avec un compte contributeur et vérifie qu'aucun titre d'OTD n'y figure.

## Les statuts

| Statut | Couleur | Sens |
|---|---|---|
| Dans les temps | bleu | rien ne menace la date |
| À risque | orange | la date est menacée (voir les raisons ci-dessous) |
| En retard | rouge | la date engagée est dépassée et le jalon n'est pas terminé |
| Livré | vert | livré au plus tard à la date engagée (déclaré), ou jalon terminé au plus tard dans le mois de la date |
| Livré en retard | orange | livré après la date engagée (déclaré), ou jalon terminé dans un mois postérieur à celui de la date |
| Non livré | rouge | déclaré non livré |
| Annulé | gris | abandonné ou déscopé, avec un motif |
| À cadrer | gris | ne survit que sur un OTD figé qui n'avait aucun jalon le jour de la migration |

## L'ordre des règles

La première règle qui s'applique donne le statut.

1. **Annulé** : l'OTD a été annulé (le motif est obligatoire).
2. **Livraison déclarée** : « Livré le JJ/MM/AAAA » ou « Non livré ». Elle
   l'emporte sur le jalon tant qu'elle existe ; la retirer revient au calcul. Pour
   une livraison datée, la date décide du statut, **au jour près** : au plus tard à
   la date engagée, « Livré » ; après, « Livré en retard » (`status.delivery_status`).
   Si la date engagée bouge ensuite, le statut suit.
3. **OTD figé** : un OTD d'avant la refonte garde le statut qu'il avait le jour de
   la migration (voir plus bas).
4. **Jalon terminé** : « Livré », ou « Livré en retard » si le jalon a été terminé
   dans un mois postérieur à celui de la date engagée. La comparaison se fait au
   mois, pas au jour : la date de fin d'un jalon est le jour où quelqu'un l'a coché,
   souvent quelques jours après les faits. Un OTD engagé au 15 mai dont le jalon est
   coché le 28 mai est livré ; coché le 3 juin, il est livré en retard.
5. **Date dépassée** : « En retard », dès le lendemain de la date engagée (aucune
   tolérance).
6. **À risque** si au moins une de ces raisons est vraie :
   - le jalon est bloqué ;
   - le jalon est à risque ;
   - la date engagée est dans moins de 15 jours (`OTD_DUE_SOON_DAYS`) ;
   - le jalon est prévu après la date engagée : sa fin prévue (la fin de son mois
     quand il en a un, la fin de son trimestre sinon) tombe après la fin du mois de
     la date engagée.
7. Sinon : **Dans les temps**.

L'API rend le statut et ses raisons (`reasons`), que le menu OTD montre dans le
détail de l'OTD. Il n'y a plus de plafond d'OTD par mois, plus d'OTD sans jalon et
plus de report automatique.

## Ce qu'on retient pour juger

- **La date de fin d'un jalon** (`roadmap_items.done_at`) est posée quand il passe
  à « Terminé », et effacée s'il en sort.
- **La date prévue d'un jalon** est la fin de son mois s'il en a un, sinon la fin de
  son trimestre (`status.planned_end`).
- **La date engagée** se saisit au moins au mois.
- **La date initiale** (`otds.initial_committed_date`) est figée à la création.
  Déplacer la date est une replanification : l'OTD est jugé sur la date actuelle, et
  le menu affiche la date initiale avec l'écart en jours.

## Poser, modifier, annuler

Le tribe leader pose un OTD depuis le menu OTD (« Nouvel OTD ») en choisissant un
jalon de sa tribe qui n'en porte pas encore (`GET /api/otds/candidate-jalons`), puis
la date engagée, et au besoin une description et une référence budgétaire
(`POST /api/otds`). Un second OTD sur le même jalon est refusé (409).

Il déplace la date, l'annule avec un motif obligatoire (l'OTD reste visible, daté,
avec le motif, et sort du taux OTD), annule l'annulation ou supprime l'OTD
(`PUT` et `DELETE /api/otds/{id}`). Supprimer l'OTD laisse le jalon en place.

Côté jalon, la règle est inverse : un jalon qui porte un OTD **ne se supprime pas**
(409). Le tribe leader retire d'abord l'OTD, pour qu'un engagement lié au bonus ne
disparaisse jamais par accident.

## Déclarer une livraison

Dans le menu OTD, le détail d'un OTD a un bloc **Livraison** : « Livré » avec sa
date, « Non livré », ou rien (statut calculé), et un commentaire
(`PUT /api/otds/{id}/delivery`).

Peuvent déclarer : le squad leader et les co-leaders de la squad de l'OTD, le tribe
leader et l'admin. Les contributeurs ne le peuvent plus : ils ne voient pas l'OTD.

## Les cas particuliers

### Les OTD d'avant la refonte (figés)

La migration `0059` a gardé tous les OTD existants et les a **figés** (`frozen`) :

- ils gardent dans `frozen_snapshot` leur portée d'origine, leurs squads, leurs
  jalons (titre, trimestre, statut) et le statut calculé le jour de la migration ;
- leur statut ne se recalcule plus, et leur date d'engagement ne se modifie plus
  (409) ;
- **la livraison reste déclarable**, pour clôturer l'année, et l'emporte sur le
  statut figé ;
- l'annulation reste possible par le tribe leader ;
- un OTD qui couvrait des jalons de plusieurs squads a été **dupliqué**, une fois par
  squad, pour que chaque squad leader le voie dans son menu.

Le menu OTD les signale (« OTD d'avant la refonte, figé ») et montre les jalons tels
qu'ils étaient le jour de la migration.

### Démarrer l'outil en cours d'année

Pour une promesse dont l'histoire précède l'outil, le tribe leader pose l'OTD sur le
jalon, puis on **déclare sa livraison** (livré à une date, ou non livré), avec un
commentaire. La déclaration l'emporte sur le calcul.

### Un jalon qui glisse

Si la date prévue du jalon passe après la date engagée (changement de trimestre ou
de mois), l'OTD passe « À risque », puis « En retard » une fois la date dépassée.
Le tribe leader décide de déplacer la date engagée ou non.

### Un OTD pas livré au 31 décembre

Rien n'est fait automatiquement : le report du 1er janvier (`otdcarry`) a été
supprimé en 5.0.0. L'OTD reste dans son année, avec son statut. Pour continuer un
sujet l'année suivante, le tribe leader **reconduit l'initiative** sur N+1 (avec, au
choix, la copie des jalons non terminés au T1) et pose au besoin un nouvel OTD sur
le jalon copié.

## Le taux OTD et l'export

Le taux OTD compte les OTD échus (livrés, livrés en retard, non livrés, en retard) et
rapporte ceux livrés à l'heure. Les OTD annulés n'y entrent pas, ceux qui ne sont pas
encore échus non plus (`status.otd_rate`).

Le menu OTD a son propre bouton **Exporter** : Excel, HTML ou PowerPoint
(`GET /api/otds/export.xlsx`, `.html`, `.pptx`, module `app/otdexport.py`). Le
fichier contient exactement ce que la liste montre à la personne qui le demande, et
porte la mention « Document confidentiel ». C'est la seule façon de sortir des OTD
de l'application.
