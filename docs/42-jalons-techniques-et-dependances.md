# 42. Jalons techniques, jalons fonctionnels et dépendances entre jalons

Statut : **réalisé dans la version 5.2.0** (décision : [ADR 0027](adr/0027-nature-du-jalon-et-dependance-jalon.md)).

## 1. Le besoin

Certains jalons sont des **prérequis techniques** (un socle, une nouvelle version
de plateforme) dont dépendent d'autres jalons qui, eux, apportent une **valeur
visible par l'utilisateur**. Jusqu'en 5.1 :

- à la saisie, rien ne disait quel jalon était de quelle sorte ;
- une dépendance visait une squad, une tribu ou un texte, jamais un autre jalon :
  on ne pouvait pas écrire « ce jalon attend tel jalon » ;
- la roadmap montrait tous les jalons au même niveau, la dépendance n'apparaissait
  que dans l'infobulle.

## 2. Les décisions

| Sujet | Décision |
|---|---|
| Nature du jalon | Champ `nature`, **Technique** ou **Fonctionnel** (EN : Technical, Functional), choisi dès la création et obligatoire. Indépendant de la phase EA/GA : un jalon technique peut avoir sa propre EA. |
| Dépendance vers un jalon | Nouveau type de dépendance **Jalon**, à côté de Squad, Tribu et Texte. Un jalon peut en avoir **plusieurs** (20 dépendances au plus, tous types confondus). |
| Périmètre | N'importe quel jalon de l'application, de toute nature, de toute tribu, de l'année du jalon ou d'une autre. Un jalon ne dépend pas de lui-même, et une boucle (A attend B qui attend A, directement ou par une chaîne) est refusée. |
| Incohérence | **Alerte sans blocage** : un jalon dont une dépendance est prévue plus tard que lui, ou est à risque ou bloquée, est signalé (saisie, roadmap, exports, dashboard). Son propre statut n'est jamais modifié. |
| Côté de la squad qui livre | Elle voit sur son jalon « Débloque : n jalons » et, si elle le décale à un trimestre plus tardif ou le passe à risque ou bloqué, la fenêtre lui liste les jalons concernés. Aucun mail. |
| Jalon attendu supprimé | La dépendance devient du texte « Jalon supprimé : titre (squad) », comme pour une squad supprimée. Reporté sur l'année suivante, le jalon garde ses liens. |
| Jalons existants | Sans nature, affichés **« À qualifier »**. La fenêtre du jalon impose de choisir avant d'enregistrer, et la saisie compte les jalons à qualifier. Rien n'est deviné. |
| Indicateurs | Le % d'avancement du trimestre compte toujours tous les jalons. Le dashboard gagne un signal « jalons qui attendent une dépendance en retard ou à risque ». |

### Définitions

Validées avec le métier, affichées sous les cartes de l'étape Nature et en info-bulle
partout où la nature apparaît (liste de saisie, roadmap, légende, filtres, export).

- **Fonctionnel** : visible par l'utilisateur ou le client (un service ouvert, une
  offre, une fonctionnalité).
- **Technique** : prérequis invisible pour le client, dont d'autres jalons dépendent
  (socle, montée de version, migration, réseau, sécurité).

## 3. Les écrans

### Saisie (fenêtre d'un jalon)

- **Une fenêtre en quatre étapes**, comme celle d'un projet Customer Success :
  les étapes à gauche, chacune avec ce qu'elle contient déjà, Précédent / Suivant
  en bas.
  1. **Nature** : deux cartes, Fonctionnel (une valeur visible par l'utilisateur ou
     le client) et Technique (un prérequis dont d'autres jalons ont besoin), chacune
     avec un exemple. Un clic passe à l'étape suivante.
  2. **L'essentiel** : titre, initiative, trimestre, année, mois, stade, statut,
     owner.
  3. **Dépendances** : « Ce jalon attend » et « Débloque ».
  4. **Détails**, facultatifs : description, critères de succès, bénéfice
     utilisateur, risques.

  « Créer le jalon » (ou « Enregistrer ») reste en bas à chaque étape, actif dès que
  la nature, le titre et l'initiative sont remplis ; à défaut, le pied de la fenêtre
  dit ce qui manque. Un jalon existant s'ouvre sur l'essentiel, ou sur la nature tant
  qu'il est à qualifier.
- **Étape Dépendances, en trois blocs.**
  - En haut, **« Ce jalon attend (n) »** : une ligne par dépendance, qui dit ce
    qu'elle est (Technique, Jalon, Squad, Tribu, Externe), où elle en est (squad,
    trimestre, statut) et, en rouge, qu'elle ne tient pas. Un bouton « Retirer ».
  - Au milieu, **le tableau des jalons choisissables**, avec une case à cocher par
    ligne (titre et initiative, squad, trimestre, statut), pour qui ne connaît pas
    le titre exact. Au-dessus, une recherche sur tout et quatre filtres : Tribu (la
    sienne par défaut), Squad, Initiative (celle du jalon par défaut, si elle a des
    jalons à proposer) et Nature. Le tri met les jalons livrés en dernier et, pour
    un jalon fonctionnel, les techniques en tête. Défilement vertical seulement.
  - En bas, **« Ou une squad, une tribu, un acteur hors de l'outil »** : un champ
    qui propose les squads et les tribus et, en dernière ligne, « Ajouter « … »
    comme dépendance externe ».
- « Débloque » : les jalons qui attendent celui-ci, en lecture seule.
- **Initiative.** Un bouton « + Nouvelle initiative » à droite du libellé ouvre la
  création dans une seconde fenêtre, par-dessus celle du jalon ; la nouvelle
  initiative est choisie dès sa création. Échap ne ferme que la fenêtre du dessus.
- **Dépendances hors jalons.** Deux boutons en tête de l'étape, « + Squad ou tribu »
  et « + Dépendance externe », ouvrent chacun une petite fenêtre.
- **Un nouveau jalon se crée dans l'ordre.** « Suivant » mène d'étape en étape, et
  « Créer le jalon » n'apparaît qu'à la dernière. Un jalon existant s'enregistre
  depuis n'importe quelle étape.
- **Dupliquer.** Dans la fenêtre d'un jalon existant, « Dupliquer » ouvre l'assistant
  d'un nouveau jalon prérempli (nature, titre suivi de « (copie) », initiative, stade,
  owner, textes, dépendances), statut « Pas démarré ». Rien n'est créé avant
  « Créer le jalon ». Le bouton attend que les changements en cours soient
  enregistrés ou annulés.
- **Nouveau jalon ou copie** (5.4.1). « + Ajouter un jalon » ouvre d'abord deux
  choix : « Nouveau jalon » (l'assistant, vide) ou « Copier un jalon » (la liste des
  jalons de la squad, avec une recherche, plus récents d'abord). Un clic reprend tout
  comme « Dupliquer », au trimestre où le jalon est ajouté, statut « Pas démarré ».
  Sans aucun jalon dans la squad, l'assistant s'ouvre directement.
- **Statut « Pas démarré »** (`not_started`), gris, en plus de Dans les temps, À risque,
  Bloqué et Livré. C'est le statut d'un nouveau jalon dans la saisie. Il ne compte pas
  comme livré, n'alerte pas, et s'affiche en gris (anneau vide sur la frise).

### Roadmap

- **Vue de l'année** (5.6.0), sur toute la largeur de la fenêtre, avec deux
  découpages. **Trimestres** (par défaut) : une case par trimestre, chaque jalon
  qui a un mois l'affiche devant son titre, les jalons rangés par mois. **Mois**
  (`?vue=mois`) : les quatre trimestres en colonnes, chacun coupé en
  ses trois mois. Un jalon qui a un mois est dans la case de ce mois ; un jalon sans
  mois est sur un bandeau qui couvre tout son trimestre (« Dans le trimestre » quand
  d'autres jalons du trimestre ont un mois). Les cases de mois ne s'affichent que si
  un jalon du trimestre a un mois, ou si le trimestre est vide. Pas de défilement
  horizontal : les titres passent à la ligne.
- **Roadmap technique interne** (5.6.0) : l'écran s'ouvre sur les jalons
  **techniques**. Le filtre « Jalons montrés » affiche aussi les fonctionnels.
- Filtre **Tous / Fonctionnel / Technique**.
- Un jalon technique se lit à son pictogramme d'engrenage et à son texte plus
  discret. Pas de pastille ni de liseré.
- Sous un jalon qui attend d'autres jalons : « Attend : titre (squad, T3) ».
- Un clic sur un jalon allume ses dépendances et les jalons qu'il débloque, et
  atténue le reste. Un second clic, ou Échap, rend la vue normale.

## 4. Les exports

| Export | Ce qui change |
|---|---|
| Roadmap tribu (HTML, PPTX) | Un engrenage devant chaque jalon technique. En HTML, la ligne « Attend : titre (squad, T3) » sous le jalon, en rouge quand la dépendance ne tient pas. En PPTX, où une cellule n'a pas la place d'une ligne de plus, la mention rouge « (dép. en retard) » après le jalon : le détail est dans le deck des dépendances. Choix « Jalons montrés » (tous, fonctionnels, techniques) dans la fenêtre d'export de la roadmap, et réglage du même nom dans le Studio. |
| Frise d'une squad (HTML, JPG, PPTX) | Même engrenage et même mention rouge. La ligne « Dép. » du HTML nomme le jalon attendu. Réglage « Jalons montrés » sur le bloc frise. |
| Deck initiatives (HTML, PPTX) | Colonne « Fonct. / Tech. » : « 3 / 2 », suivie de « , 1 à qualifier » s'il en reste. Colonne réglable dans le Studio comme les autres. |
| Deck dépendances (HTML, PPTX) | Nouveau groupe **par jalon attendu** (titre, squad, trimestre, statut), les incohérences en tête. Une slide **Chaînes** par initiative : les jalons techniques à gauche, les jalons fonctionnels à droite, sur l'axe des trimestres, le lien en rouge quand la date ou le statut ne tient pas. |

Le réglage **« Jalons montrés »** (`natures` : tous, fonctionnels seulement,
techniques seulement) vaut par défaut « Tous les jalons ». Il règle la section
roadmap et le bloc frise de la slide de squad. Un jalon à qualifier n'apparaît
que sous « Tous les jalons ». La slide des chaînes se coupe avec `show_chains`
sur la section dépendances. Comme les autres réglages du Studio, l'admin peut les
verrouiller. Les exports HTML, qui ne passent pas par le Studio, montrent toujours
tous les jalons.

### La slide des chaînes

Une slide par initiative (plusieurs si elle ne tient pas), après le tableau :
les quatre trimestres de l'année en colonnes, les jalons attendus dans la bande
du haut, les jalons qui les attendent dans celle du bas, chacun dans la colonne
de sa date (un jalon d'une autre année se range au bord et dit son année). Un
trait relie chaque paire : gris quand la dépendance tient, rouge et plus épais
sinon, avec la règle rappelée en bas de slide.

## 5. Modèle et API

```
roadmap_items.nature          varchar(4) null   'tech' | 'func' (null = à qualifier)
roadmap_dependencies.kind     + 'jalon'
roadmap_dependencies.jalon_id int null, FK roadmap_items.id ON DELETE SET NULL
```

- `DependencyIn` accepte `{kind: "jalon", jalon_id}`.
- `RoadmapItemOut` expose `nature`, et chaque entrée de `dependency_list` de type
  jalon porte le titre, la squad, l'année, le trimestre, le mois, le statut et la
  nature du jalon attendu, plus `late` (vrai si la dépendance est prévue après le
  jalon ou n'est pas dans les temps).
- `GET /api/roadmap-items/{id}/dependents` : les jalons qui attendent celui-ci.
- `GET /api/roadmap-items/pickable?year=&exclude_id=` : les jalons que l'on peut
  choisir comme dépendance (toutes tribus, l'année demandée, la précédente et la
  suivante). Réservé à qui peut écrire.
- `GET /api/squads/{id}/dependents` renvoie aussi, avec `via: "jalon"`, les jalons
  d'autres squads qui attendent l'un des jalons de la squad.
- `GET /api/dashboard` : `late_dep_count` par squad, `late_dep_jalons` au total.
- « Reconduire en N+1 » (initiatives) copie la nature et les dépendances ; un jalon
  ouvert qui attendait un jalon reconduit attend désormais sa copie.
- La suppression d'un jalon attendu passe la dépendance en texte avant de
  supprimer la ligne : la clé étrangère `SET NULL` n'est qu'un filet.

Migration : `0060_jalon_nature_dep`. Aucun jalon n'est requalifié par la migration.
