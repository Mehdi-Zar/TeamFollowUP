# Changelog

## 5.6.0 (2026-12-21)

- **La Roadmap devient la roadmap technique interne, en vue de l'année.** Deux
  découpages, au choix en haut de l'écran : **Trimestres** (par défaut, le plus
  lisible), où un jalon qui a un mois l'affiche devant son titre et où les jalons
  sont rangés par mois ; **Mois**, où chaque trimestre est coupé en ses trois mois,
  un jalon daté dans son mois et les autres sur un bandeau qui couvre le trimestre.
  Le choix est gardé dans l'adresse (`?vue=mois`). L'écran s'ouvre sur les jalons
  techniques ; le filtre « Jalons montrés » affiche aussi les fonctionnels.
- **La Roadmap prend toute la largeur de la fenêtre**, au lieu des 1180 px d'une page
  de lecture, et n'a plus de défilement horizontal. Les exports ne changent pas.
  Voir docs/42.

## 5.5.1 (2026-12-17)

- **Le build de l'image repasse derrière un dépôt d'artefacts qui refuse les paquets
  trop récents.** La 5.5.0 tirait vite 8.4.4, rolldown 1.5.1 et react-router 7.18.8,
  publiés depuis moins de 10 jours : un dépôt Artifactory avec une règle de
  « curation » les bloque (erreur 403 pendant `npm install`). Le lockfile du frontend
  ne contient plus que des versions publiées avant le 5 décembre 2026 (vite 8.4.1,
  react-router 7.18.7). `npm audit` ne signale toujours aucune faille. Aucun
  changement fonctionnel.

## 5.5.0 (2026-12-17)

Migration `0062_import_default_password`.

Version issue d'un audit complet (revue du code, valeurs par défaut dangereuses,
pièges de configuration, dépendances) : voir docs/33.

### Sécurité

- **Les comptes importés n'ont plus le mot de passe « changeme ».** L'import
  d'organisation créait les leaders actifs avec ce mot de passe, accepté par la
  connexion locale : connaître l'email d'un leader suffisait pour entrer à sa place.
  Ils n'ont plus de mot de passe local (connexion SSO, ou un administrateur leur en
  pose un). La migration le retire des comptes non administrateurs qui l'avaient
  encore. `IMPORT_DEFAULT_PASSWORD` reste possible pour en imposer un.
- **Les délégués des onglets Import et Tribus ne nomment plus de tribe leader.** Ils
  pouvaient nommer n'importe qui, eux compris, tribe leader de n'importe quelle
  tribu. Un délégué qui n'est pas administrateur n'importe plus que sa propre tribu.
- **Seul un administrateur pose un mot de passe à la création d'un compte.** Un tribe
  leader ne révoque et ne rétablit plus un autre tribe leader, seulement les comptes
  qu'il gère. Un tribe leader rattaché à aucune tribu ne traite aucune demande.
- **SCIM laisse le dernier mot à l'application.** Il ne change jamais le statut d'un
  administrateur, ne défait pas une révocation décidée dans le menu Accès, et
  n'active pas un compte qui attend sa validation.
- **SAML : la réponse doit revenir au navigateur qui a lancé la connexion** (cookie
  `trt_saml_req`). Le contrôle s'applique en HTTPS.
- **Clé de session obligatoire.** L'application refuse de démarrer avec l'ancienne
  clé par défaut ou une clé de moins de 32 caractères, et `docker-compose.yml` exige
  `SECRET_KEY` et `POSTGRES_PASSWORD`.
- **Données de démonstration désactivées par défaut** (`SEED_DEMO=false`). Leurs
  comptes prennent `SEED_DEMO_PASSWORD`, sinon un mot de passe aléatoire écrit une
  fois dans le journal (plus de mot de passe « demo »).
- **Cookie de session sécurisé sans réglage.** Sans `COOKIE_SECURE`, il suit
  `PUBLIC_BASE_URL` : sécurisé dès que l'adresse est en https.
- **`/metrics` sans jeton n'est servi qu'aux clients internes** (boucle locale,
  réseau privé). Les erreurs de l'annuaire sont résumées pour les
  non-administrateurs (« annuaire indisponible pour le moment »).
- **Limite de connexion par adresse.** L'adresse du client se lit avec
  `TRUSTED_PROXY_HOPS` (défaut 1, un load balancer) : une adresse inventée par le
  client ne remet plus le compteur à zéro.
- **Compte de secours.** `BREAKGLASS_EMAIL` encore à `admin@local` est signalé dans
  Administration > Ops et au démarrage d'un déploiement.
- **Secrets masqués.** Le mot de passe SMTP, la clé d'export des journaux et le
  secret OIDC du bouton de test doivent être saisis de nouveau quand leur
  destination change (hôte, port, identifiant, émetteur, bucket...).
- **SMTP : pas d'identifiant sans TLS ou SSL.** Le mot de passe ne traverse plus le
  réseau en clair.
- **Onglets SMTP et Journaux réservés à l'administrateur**, comme SSO et Annuaire.
  Un délégué de l'onglet Personas ne change plus les droits de son propre persona.
- **Clés d'API.** Elles n'agissent plus en administrateur, respectent les licences
  et ne peuvent plus utiliser un modèle d'export privé par `template_id`.
- **OIDC.** Un compte administrateur existant n'est lié par son email que si l'IdP
  confirme l'adresse (`email_verified` vrai).
- **Autres durcissements.** `seed_fake` ne tourne qu'avec `ALLOW_FAKE_SEED=1` ; le
  rôle contributeur est classé dans les groupes SSO ; les requêtes sortantes
  refusent aussi les adresses IPv6 qui cachent une IPv4 interdite et les noms
  introuvables, et les hôtes SMTP et syslog sont contrôlés ; les jetons de session
  portent une audience et exigent `exp`, `iat` et `sub` ; le cookie de connexion en
  cours a sa propre clé, dérivée ; seule une clé d'API (`Bearer trt_...`) échappe
  au contrôle CSRF.

### Corrections

**Rapports et mails**

- **Exports Excel sans formule.** Un texte saisi qui commence par « = » reste du
  texte dans le classeur financier Customer Success et l'export des OTD.
- **Les documents datés (« à la date du ») gardent les KPIs, la nature des jalons et
  leurs dépendances,** et la moyenne d'avancement suit la même règle que le rapport
  du jour.
- **Mails refusés renvoyés une fois par heure, seulement ceux-là.** Quand le serveur
  de mail refuse une partie des mails d'une diffusion ou d'une relance, les autres
  ne repartent pas, et l'historique n'est plus effacé.
- **Le planificateur ne fige plus l'application** pendant qu'il prépare les
  documents, et n'écrase plus une modification faite par un administrateur pendant
  ce temps.
- **Une adresse mal formée n'arrête plus les autres diffusions.**
- **Un tribe leader ne met plus en copie d'un rapport une adresse extérieure** à sa
  tribu.
- **Les absences d'un rapport se limitent à ses squads.**
- **« Quoi de neuf » suit les jalons par leur identifiant :** deux jalons du même
  titre ne se confondent plus.
- **Les notifications du fil ne partent qu'aux comptes actifs.**

**Écrans**

- **L'owner d'un jalon reste sélectionné** quand on le modifie (il passait dans
  « Autre »).
- **L'initiative choisie reste** après une erreur de chargement, et revient quand on
  change d'année.
- **Supprimer une squad qui porte des OTD est refusé.**
- **Un réimport garde la description, l'ordre, le leader et le budget d'une squad**
  quand le fichier ne les renseigne pas, et ne déplace plus un tribe leader dans une
  autre tribu.
- **Un nom de squad reste unique** quand on la déplace dans une autre tribu.
- **Un tag ou un titre d'initiative fait d'espaces est refusé.**
- **Les leaders d'une squad d'une autre tribu voient les initiatives de cette
  tribu.**
- **Steerco : la grille du premier rapport garde les événements et les valeurs des
  sous-indicateurs.**
- **Les champs en liste acceptent virgules et retours à la ligne** (sous-indicateurs,
  domaines autorisés).
- **La saisie n'est plus perdue** pendant l'enregistrement automatique d'une fiche
  Customer Success ni à la fermeture de la fenêtre. Le détail d'une absence reste à
  la modification.
- **Changer vite de tribu ou d'année n'affiche plus les données d'avant**
  (organigramme, initiatives, réglages Steerco et Customer Success, audit, rapports
  par mail).
- **Un double clic ne crée plus de doublon** (messages clés, comités).
- **La fenêtre d'un comité ne se ferme plus** par Échap ou un clic à côté une fois
  quelque chose saisi.
- **Le champ « % de temps » se modifie de nouveau.**
- **Rétablir un compte garde sa tribu.**
- **Le bouton mot de passe n'apparaît que là où il est permis,** et un compte SSO
  peut recevoir un mot de passe local.
- **Les lignes des types d'absence gardent les modifications pas encore
  enregistrées.**
- **L'écran d'audit garde ses filtres après une erreur,** avec un bouton
  « Réessayer ».
- **Les aperçus Steerco s'affichent dans un cadre isolé.**

### Dépendances

- **FastAPI 0.168.2 et Starlette 1.10.0** (le démarrage passe par un `lifespan`),
  PyJWT 2.15.1, authlib 1.9.12, cryptography 51.0.1, pytest 9.0.3, react-router
  7.18.8 et les outils de développement du frontend. `pip-audit` et `npm audit` ne
  signalent plus aucune vulnérabilité connue.

### À savoir avant de déployer

- **Tout le monde se reconnecte une fois** (les anciennes sessions n'ont pas
  d'audience).
- **SMTP avec identifiant : activez TLS ou SSL,** sinon les mails ne partent plus.
- **`SECRET_KEY` de 32 caractères aléatoires au moins est obligatoire.** Une clé déjà
  conforme se garde.
- **Un administrateur qui se connecte par Entra sans compte déjà lié est refusé**
  (Entra n'envoie souvent pas `email_verified`) : il se connecte une fois en local.
- **Les personas perdent les onglets SMTP et Journaux.**
- **Plus d'un proxy devant l'application : renseignez `TRUSTED_PROXY_HOPS`.**
- **Choisissez un `BREAKGLASS_EMAIL` que personne ne devine.**

## 5.4.1 (2026-12-15)

- **Nouveau jalon : on choisit d'abord comment commencer.** La fenêtre s'ouvre sur
  deux choix, « Nouveau jalon » (vide) ou « Copier un jalon ». Copier affiche la
  liste des jalons de la squad dans la même fenêtre ; un clic ouvre la copie dans
  l'assistant. Le bouton placé sous Technique / Fonctionnel et sa fenêtre à part
  disparaissent. Textes plus simples, en français comme en anglais.

## 5.4.0 (2026-12-14)

Migration `0061_access_request_tribe`.

- **Une demande d'accès va à la bonne tribu.** Un nouvel utilisateur n'avait pas de
  tribu : tous les tribe leaders voyaient sa demande et pouvaient le faire entrer dans
  la leur. La tribu vient maintenant de l'organisation (une équipe qui porte déjà son
  e-mail), sinon de ce que la personne indique sur l'écran d'attente (tribu, et squad
  si elle la connaît). Seuls les tribe leaders de cette tribu voient, valident ou
  refusent la demande ; une demande sans tribu connue ne va qu'aux administrateurs,
  qui peuvent l'envoyer à une tribu. La page Accès dit d'où vient la tribu.
- **Partir d'un jalon existant.** Sur la première étape d'un nouveau jalon, un bouton
  ouvre la liste des jalons de la squad : un clic reprend tout dans le nouveau, au
  trimestre où on l'ajoute, statut « Pas démarré ».

## 5.3.0 (2026-12-14)

- **Statut « Pas démarré ».** Un cinquième statut de jalon, gris, pour ce qui n'a pas
  encore commencé. C'est le statut d'un nouveau jalon dans la saisie ; il ne compte
  pas comme livré, n'alerte pas, et s'affiche en gris dans la roadmap et les exports
  (anneau vide sur la frise). Les jalons existants gardent leur statut.
- **Dupliquer un jalon.** Dans la fenêtre d'un jalon, « Dupliquer » ouvre l'assistant
  d'un nouveau jalon prérempli (nature, titre « (copie) », initiative, stade, owner,
  textes, dépendances), statut « Pas démarré ». Rien n'est créé avant « Créer le jalon ».
- **Assistant du jalon.** Un nouveau jalon se crée étape par étape : « Suivant » mène
  de l'une à l'autre, « Créer le jalon » n'apparaît qu'à la dernière.
- **Boutons en tête.** « + Nouvelle initiative » à côté du choix de l'initiative ouvre
  sa propre fenêtre par-dessus celle du jalon. « + Squad ou tribu » et
  « + Dépendance externe » en tête de l'étape Dépendances. Échap ne ferme plus que la
  fenêtre du dessus quand deux fenêtres sont ouvertes.
- **Correction : un compte validé « Contributeur » l'est vraiment.** Dans Accès, valider
  une demande avec le rôle Contributeur donnait le rôle sans nommer la personne
  contributrice de sa squad : elle ne pouvait remplir aucun reporting. Elle est
  désormais nommée contributrice de la squad choisie, et la squad est obligatoire
  pour ce rôle.

## 5.2.1 (2026-12-14)

- **Dépendances d'un jalon : un tableau à cocher.** Plus besoin de connaître le titre
  d'un jalon pour l'attendre. L'étape Dépendances montre en haut ce que le jalon attend,
  au milieu tous les jalons choisissables dans un tableau (titre et initiative, squad,
  trimestre, statut), filtrable par tribu (la sienne par défaut), squad, initiative
  (celle du jalon si elle a des jalons à proposer) et nature, avec une recherche
  globale, et en bas une ligne pour une squad, une tribu ou un acteur hors de l'outil.

## 5.2.0 (2026-12-14)

Jalons techniques, jalons fonctionnels et dépendances entre jalons (docs/42, ADR 0027).
Migration `0060_jalon_nature_dep`.

- **Un jalon est technique ou fonctionnel.** La fenêtre d'un jalon se remplit en quatre
  étapes (Nature, L'essentiel, Dépendances, Détails), comme celle de Customer Success ;
  la première présente deux cartes Fonctionnel / Technique, avec leur définition,
  reprise en info-bulle partout où la nature apparaît. Pas de
  valeur par défaut, et l'API la rend obligatoire. Les jalons existants s'affichent
  « À qualifier » : la saisie les compte et un clic les filtre, la fenêtre d'un jalon
  demande la nature avant d'enregistrer. Un filtre « Nature » s'ajoute à la liste.
- **Un jalon peut attendre d'autres jalons.** Nouveau type de dépendance « Jalon »,
  plusieurs par jalon, de toute tribu, de l'année du jalon ou de celles d'à côté, choisi
  dans un seul champ « Ce jalon attend », toujours ouvert, qui cherche aussi les squads
  et les tribus et ajoute un nom externe en dernière ligne. Une boucle est refusée. Si le jalon attendu est prévu plus
  tard, à risque ou bloqué, la fenêtre le dit, sans bloquer et sans toucher au statut.
- **Débloque.** La fenêtre d'un jalon liste ceux qui l'attendent, et prévient quand un
  décalage ou un statut à risque les touche. La page de la squad les compte parmi ce que
  les autres squads attendent d'elle. Aucun mail.
- **Roadmap.** Filtre Tous / Fonctionnel / Technique, engrenage devant les jalons
  techniques, ligne « Attend : … » sous un jalon qui en attend d'autres, en rouge quand
  l'un ne tient pas. Un clic sur un jalon allume ce qu'il attend et ce qu'il débloque.
- **Export de la roadmap.** La fenêtre d'export propose « Jalons montrés » (tous,
  fonctionnels, techniques), paramètre `natures` des routes `/api/reports/roadmap.*`.
- **Tableau de bord.** Une tuile compte les jalons dont une dépendance ne tient pas.
- **Exports.** Roadmap, frise, initiatives (colonne « Fonct. / Tech. ») et dépendances
  portent la nature et les liens. Le deck des dépendances groupe aussi par jalon attendu,
  les incohérences en tête, et ajoute une slide « Chaînes » par initiative. Studio :
  réglages « Jalons montrés » (roadmap, frise) et « Slide des chaînes ».
- **Suppression.** Un jalon attendu qui est supprimé laisse aux jalons qui l'attendaient
  une dépendance en texte ; « Reconduire en N+1 » fait suivre les liens à la copie.

## 5.1.0 (2026-12-10)

- **Réaffecter un jalon depuis le menu Initiatives.** Dans la fiche d'une initiative, le
  tribe leader (ou l'admin) voit sur chaque ligne un menu « Initiative » : choisir une autre
  initiative de la même année y range le jalon, sans passer par la squad. La fiche reste
  ouverte pour ranger les suivants. Audité (`initiative.move_jalons`).
- **Trimestres en Q.** La fiche d'une initiative, le menu OTD et son export écrivaient
  « T1 » à « T4 » : ils écrivent Q1 à Q4, comme le reste de l'application.

## 5.0.1 (2026-12-10)

- **Une fenêtre ne se ferme plus toute seule.** Sélectionner à la souris le texte d'un champ
  et relâcher le bouton juste à côté de la fenêtre la fermait, et ce qui avait été tapé était
  perdu (c'était le cas en modifiant une initiative). Désormais, seul un clic commencé et
  terminé à côté de la fenêtre la ferme. La fenêtre d'une initiative garde aussi la saisie :
  une fois un champ modifié, ni un clic à côté ni Échap ne la ferment, seuls ses boutons.

## 5.0.0 (2026-12-08)

Refonte Initiatives, Jalons, OTD (docs/41, ADR 0026). Version majeure : l'API change.
Avant de déployer, prendre une sauvegarde dans Administration > Données.

- **L'initiative est le sujet de l'année d'une tribe, nommé par un tag.** Transverse aux
  squads, elle a un tag court (unique dans la tribe et l'année), un titre et une
  description. Le porteur, la squad et l'échéance disparaissent. Onglet Initiatives du
  tableau de bord : liste par tag avec les squads, les jalons et l'avancement ; le tribe
  leader renomme, fusionne deux initiatives, reconduit une initiative sur l'année
  suivante (avec, au choix, ses jalons non terminés copiés au premier trimestre) et
  supprime celles qui n'ont plus de jalon.
- **Chaque jalon appartient à une initiative.** Le choix est obligatoire dans la fenêtre
  du jalon, et une personne qui fait le reporting d'une squad crée l'initiative si elle
  n'existe pas. Le thème en texte libre disparaît. Un mois facultatif, dans le trimestre,
  précise la date. La roadmap et la frise font une ligne par tag, ses jalons dessous.
- **L'OTD devient confidentiel, dans un menu OTD à part.** Un OTD est l'engagement du
  management sur la date d'un seul jalon, posé par le tribe leader. Il est à risque dès
  que la fin prévue du jalon dépasse la date engagée. Le squad leader et ses co-leaders
  voient les OTD de leurs squads et déclarent la livraison ; le tribe leader voit sa
  tribe ; personne d'autre. Le menu a son propre export (Excel, HTML, PowerPoint). L'OTD
  ne figure plus dans aucun autre écran, rapport, mail, version ou instantané.
- **Plus de plafond mensuel, de portée squad, d'OTD sur plusieurs jalons ni de report
  automatique au 1er janvier.**
- **Avancement du trimestre calculé.** Il vient des jalons ; le commentaire de trimestre
  disparaît, seul « non concerné » reste.
- **Retirés** : thèmes, objectifs, type de squad, bloc « Engagements en retard » des
  mails, blocs OTD du studio d'export, interrupteur du module « Avancement
  trimestriel ».
- **Migration des données (0059).** Chaque thème et chaque ancienne initiative devient
  une initiative à tag, signalée « à revoir » au tribe leader ; un jalon qui n'avait rien
  reçoit une initiative de reprise. Les OTD existants sont gardés et figés (date non
  modifiable, livraison déclarable) ; un OTD qui couvrait plusieurs squads est dupliqué,
  un par squad. Les saisies soumises avant la version 5 restent lisibles, sans leurs OTD.
- **Import Excel.** Feuille Initiatives en [Tag, Titre, Description], plus de colonne
  Type ni de feuille OTD. Un ancien classeur s'importe encore : ses OTD sont ignorés avec
  un avertissement.

## 4.10.0 (2026-12-08)

Filets de sécurité avant la refonte Initiatives, Jalons, OTD (docs/41), sans changement
visible dans les écrans de saisie.

- **Les sauvegardes portent la version du modèle de données.** Administration > Données :
  une sauvegarde prise sur une autre version du modèle ne se restaure plus (bouton grisé,
  refus 409 côté serveur), elle reste téléchargeable. Les copies prises avant cette
  version comptent comme prises sur le modèle actuel et restent restaurables jusqu'à la
  prochaine évolution du modèle.
- **Les migrations sont testées sur PostgreSQL.** La CI démarre un PostgreSQL et vérifie
  que les migrations construisent exactement le schéma des modèles
  (`tests/test_migrations.py`, variable `TEST_PG_URL`). `alembic -x url=...` vise une
  autre base.
- **Les saisies déjà soumises restent lisibles.** Un test garde la forme exacte des
  saisies figées en production et vérifie qu'elles s'ouvrent dans l'historique, se
  comparent et se rendent dans chaque document « à la date du » (HTML et PPTX).
- **Répétition de migration.** `backend/scripts/rehearse_migration.py` joue la migration
  sur une copie jetable des données réelles, compare les comptages et rouvre chaque saisie
  soumise.

## 4.9.1 (2026-12-02)

- **Corrections d'affichage.** Un interrupteur suivi d'un long libellé (la relance du
  reporting) n'est plus écrasé : les petites formes de taille fixe (interrupteurs,
  pastilles, cases, boutons de l'heure) ne rétrécissent plus. Une case à cocher étirée
  sur quatre écrans d'administration redevient carrée. Sur la carte d'une diffusion,
  la relance s'ouvre par le lien « Qui serait relancé ? » et les boutons tiennent sur
  une ligne.

## 4.9.0 (2026-12-02)

- **Relance du reporting.** (docs/40) Le rapport d'une tribe peut relancer, un matin
  choisi (jeudi 8h00 par défaut), le squad leader et les co-leaders des squads sans mise à
  jour depuis le dernier envoi : un mail par personne, avec ses squads en retard et l'heure
  d'envoi du soir. Contributeurs en option. Le tribe leader n'est pas relancé : le rapport
  du soir commence par « Non mises à jour malgré la relance : ... ». Bouton Relance sur la
  carte de la diffusion (qui serait relancé, relancer maintenant), historique et audit.
- **Recherche dans l'administration.** Un champ en haut du menu cherche dans les titres
  des écrans et dans leur contenu (libellés, aides, colonnes) ; le résultat ouvre l'écran
  et y surligne le texte trouvé.

## 4.8.0 (2026-12-02)

- **Une licence par tribe, au nom de la tribe.** (docs/39, ADR 0025, remplace l'ADR 0024)
  L'administrateur declare autant de tribes qu'il veut ; une tribe s'ouvre avec la
  licence qui porte son nom. Sans licence, une tribe n'est plus qu'un nom : elle reste
  citable en dependance, son contenu (squads, OTD, initiatives, organigramme, et tout ce
  qui depend de ses squads) est masque pour tous et rien ne peut y etre ajoute ; ses
  membres voient l'ecran « Votre tribe n'a pas de licence ». Sans aucune tribe ouverte,
  seul l'administrateur travaille, mise a jour comprise : livrer les licences avec la
  4.8.0. Rien n'est supprime, la licence rend le contenu. Une tribe sous licence ne
  peut pas etre renommee.
- Nouvel ecran Administration > Licences, sous Tribes : un tableau des tribes avec l'etat
  de leur licence, l'ajout d'une licence et les licences sans tribe. La section Licence
  quitte Maintenance. Nouvelle route `DELETE /api/admin/licence`.
- Format `TFU2` (nom de tribe au lieu d'un nombre) dans `licence_tool.py`
  (`--tribe`) et dans l'application Windows (champ Tribe, « Autre tribe du meme
  client »). Les licences `TFU1` ne sont plus lues.
- Plus de liseré coloré sur le bord gauche des bandeaux, cartes et encadrés (application,
  mails, rapports) : le ton passe par la couleur du bandeau. Regle dans CLAUDE.md, garde-fou
  `test_accent_stripe.py`.

## 4.7.0 (2026-12-01)

- **Licence par tribe.** (docs/39, ADR 0024) Une licence signee fixe le nombre de tribes
  et une date de fin, verifiee hors ligne. Au-dela du nombre, la creation d'une tribe
  (ecran ou import) est refusee ; rien d'existant n'est coupe. A l'echeance, 30 jours de
  grace, puis lecture seule pour tous sauf l'administrateur (lecture et exports restent
  ouverts). Sans licence : une tribe. Administration > Maintenance > Licence pour
  l'installer ; bandeau pour l'administrateur quand elle demande son action. Outil
  d'emission cote editeur : `backend/scripts/licence_tool.py`. Nouvelles routes
  `GET` et `PUT /api/admin/licence`. Application Windows `Licences TeamFollowUP.exe`
  (projet a part, hors du depot) pour emettre, verifier et renouveler les licences.

## 4.6.0 (2026-12-01)

- **Steerco : un seul endroit pour les acces.** (docs/15, ADR 0019) Parametrage >
  Acces au Steerco remplace Les Steerco leaders et Les lecteurs : un tableau, une ligne
  par personne (role Steerco, plateformes). Les Steerco leaders ont toutes les
  plateformes ; les contributeurs ont les leurs, cochees dans leur ligne. L'administrateur
  et le tribe leader designent les leaders ; les Steerco leaders nomment les
  contributeurs. Les personas qui lisent sont rappelees dessous, avec le lien. La fiche
  d'une plateforme ne nomme plus les contributeurs, elle les montre. Nouvelle route
  `PUT /api/steerco/contributors/{user_id}`.
  - Corrige : un contributeur pouvait etre une personne d'une autre tribe ou un compte
    desactive.

## 4.5.0 (2026-12-01)

- **Customer Success : les finances.** (docs/37 section 6, ADR 0023) Nouvel onglet
  Finances, reserve aux responsables CS. Clients internes : montants HT, sans TVA.
  - **Echeancier par projet** (etape Facturation) : le prix net reparti en echeances
    Build, chacune a facturer, facturee ou payee, avec sa date et sa reference de
    facture. Un prix cree une echeance par defaut qui le suit tant qu'elle n'est pas
    decoupee. **Run mensuel** : une echeance par mois sur la duree choisie. Le statut de
    facturation du projet suit l'echeancier.
  - **Cout et marge** : jours prevus et passes au taux journalier interne de la tribe,
    plus les depenses externes ; marge en orange sous l'objectif, en rouge sous zero.
  - **L'annee** : atterrissage face a l'objectif de chiffre d'affaires, facture,
    encaisse, marge ; a facturer ce mois-ci et factures non payees depuis plus de 30
    jours, marques en un clic ; mois par mois avec le budget de depenses ; projets.
    Objectifs et taux par tribe.
  - **Export Excel** pour la compta (echeancier, depenses, projets, mois).
  - Recap par mail : case Ajouter les chiffres de l'annee, decochee par defaut.
  - Le fichier de sauvegarde passe au format 2 (echeancier, depenses, jours, reglages)
    et relit le format 1.
  - Migration 0058 : `cs_billing_lines`, `cs_expenses`, `cs_projects.days_estimated` et
    `days_spent` ; chaque prix existant devient une echeance avec son statut.
## 4.4.0 (2026-11-30)

- **Customer Success : ne plus perdre de donnees.** (docs/38, ADR 0022)
  - **Corbeille.** Supprimer un projet le met a la corbeille avec son journal, ses points
    et ses contributeurs. Un bandeau propose aussitot d'annuler. Il reste 30 jours dans
    Parametrage > Corbeille (Restaurer, Effacer definitivement), puis il est efface.
  - **Fichier de sauvegarde.** Parametrage > Sauvegarde et restauration : Telecharger la
    sauvegarde donne un JSON compresse de tous les projets de la tribe (corbeille
    comprise, personnes par e-mail, somme de controle). Restaurer depuis un fichier
    montre, projet par projet, ce qui serait fait (recreer, sortir de la corbeille,
    remplacer, identique) et ne restaure que les projets coches. Rien d'autre ne bouge,
    et une copie complete est prise avant d'ecraser un projet.
  - **Copie automatique dans un bucket GCS.** Administration > Donnees > Sauvegarde
    externe Customer Success : envoi planifie (24 h par defaut), fichier relu avant
    l'envoi, MD5 controle apres, ecriture seule (role Storage Object Creator), rien de
    renvoye si rien n'a change, alerte par mail apres 48 h sans succes. Authentification
    Google sans cle par defaut, comme l'export des journaux.
  - L'onglet Responsables redevient Parametrage : il tient aussi la corbeille et la
    sauvegarde.
  - Migration 0056 : `cs_projects.uid`, `deleted_at`, `deleted_by_user_id`.
- **Customer Success : contributeurs de la tribe.** Un responsable CS designe d'autres
  responsables CS ou des **contributeurs CS** (Parametrage > Responsables et
  contributeurs, colonne Role CS). Un contributeur CS cree, modifie et supprime tous les
  projets de la tribe et les restaure depuis la corbeille ; les etapes, les
  designations, la sauvegarde et l'effacement definitif restent aux responsables.
  Migration 0057 : `cs_leaders.kind`.
- **Customer Success : la facturation n'est plus demandee a la creation.** Nouveau projet
  propose un encart Renseigner la facturation, desactive par defaut ; active, il ouvre
  le prix, la remise et l'etat de la facturation.
- **Le recap Customer Success devient une diffusion.** Le bouton Recap a envoyer de
  l'onglet Projets est retire. Administration > Rapports par mail : une diffusion de
  tribe envoie au choix le rapport hebdomadaire ou le Recap Customer Success (responsables
  CS en destinataires, autres destinataires en copie, texte d'introduction, etapes des
  projets repris), avec le meme calendrier, apercu, test, envoi immediat et historique.
  « Nouveau » marque ce qui est arrive depuis le dernier envoi planifie. Routes
  `/api/cs/recap.html` et `/api/cs/recap/mark` retirees.
- **OTD : la livraison se declare avec sa date.** (docs/36)
  - Chaque ligne d'OTD (saisie et Mes squads) a un bouton Livraison : Livre le JJ/MM/AAAA,
    Non livre, ou rien (statut calcule a partir des jalons), avec un commentaire. La date
    decide du statut au jour pres : au plus tard a la date d'engagement, Livre ; apres,
    Livre en retard. Le statut suit si la date d'engagement bouge. Un OTD sans jalon se
    livre aussi. Quand tous les jalons lies sont termines, la date du dernier est proposee.
  - Le bloc Statut declare (presente comme une reprise d'historique) devient ce bloc
    Livraison. Les anciennes declarations datees sont recalculees a partir de leur date.
  - OTD management : les personnes qui font le reporting d'une squad concernee (leader,
    co-leaders, contributeurs) declarent sa livraison, et choisissent les jalons de leur
    squad qui le tiennent quand il est pose sur elle. Titre, date d'engagement et
    annulation restent au tribe leader. Nouvelle route `PUT /api/otds/{id}/delivery` ;
    `PUT /api/otds/{id}/jalons` accepte `squad_id` pour ne remplacer que la part de cette
    squad.
  - Corrige : enregistrer la fenetre d'un OTD management depuis une squad detachait les
    jalons des autres squads.

## 4.3.0 (2026-11-27)

- **Customer Success, plus simple et plus propre.**
  - Creer et mettre a jour un projet sont deux fenetres distinctes. Nouveau projet ne
    demande que ce que dit la demande (titre, client, demandeurs, description, et s'ils
    sont connus le prix et la livraison souhaitee) puis revient au tableau, avec la
    ligne marquee et un bouton Completer maintenant. Le bouton Mettre a jour, au bout de
    chaque ligne, ouvre la mise a jour, guidee comme une squad : Le projet, Avancement,
    Facturation, Suivi. Le Suivi tient en deux tableaux : A faire (type, quoi, qui,
    echeance, case a cocher) puis Historique (date, type, ce qui s'est passe, recap).
    Chacun a sa ligne d'ajout en haut, et chaque ligne se modifie sur place.
    A faire accepte aussi une Note (ni action ni blocage), et l'Historique propose tous
    les types qu'il affiche.
    L'etape Contributeurs est retiree. La fiche s'enregistre a chaque changement d'etape
    et a la fermeture.
  - Une remise sur le prix, en % ou en euros, a la creation comme dans l'etape
    Facturation. Le prix net s'affiche dessous, et c'est lui que comptent le tableau, les
    chiffres A facturer, Facture et Paye, le recap et l'export (migration 0055).
  - Livraison reelle devient Date de livraison. La fin d'acces disparait (champ, colonne,
    chiffre et ligne du recap), retiree par la migration 0055.
  - Des mots plus simples pour la facturation en anglais : Not invoiced yet, Awaiting
    payment, Paid (au lieu de To invoice, Invoiced). En francais, le chiffre dit "en attente
    de paiement".
  - L'onglet Parametrage devient Responsables : il ne sert plus qu'a designer les
    responsables CS. Les etapes et les seuils des alertes gardent leurs valeurs par defaut.
  - Un menu Exporter, comme sur le Dashboard et la Roadmap : HTML, JPG et PPTX. Le
    PowerPoint passe par le Studio (document Customer Success), avec le gabarit, le
    masque et le theme de la tribe.
  - Le tableau de bord est plus lisible : une bande de chiffres a la place des tuiles,
    une ligne par projet (texte coupe, entier au survol), le client dans sa colonne et
    un filtre par client. Les colonnes se reordonnent par glisser-deposer, sur leur en-tete
    ou dans Personnaliser.
  - Le journal et les points a suivre s'ajoutent en une ligne ; les points regles sont
    masques par defaut.
  - La facturation se resume au prix, au code d'imputation et a un statut : A facturer,
    Facture (en attente de paiement), Paye. Les chiffres separent le prix a facturer
    de celui qui attend son paiement.
  - Le statut d'un projet se choisit (En bonne voie, A surveiller, En difficulte) et la
    couleur en decoule. Les etapes par defaut s'affichent dans la langue de l'ecran.
  - Champs retires de la fiche et de la base (migration `0054_cs_simplify`) : offre,
    etiquettes, autres interlocuteurs, jalons par etape, modeles, classification, duree
    maximale, mode de livraison, projet GCP, nombre d'utilisateurs, refacturation des
    consommations. Le devis signe devient le statut Paye, un montant sans devis signe devient
    Facture, le reste A facturer : a corriger a la main si besoin.
  - Les projets s'affichent dans un tableau triable a la place des cartes, sans jamais de
    defilement horizontal, avec une recherche et des filtres (etape, meteo, livres et clos).
  - Les indicateurs du haut filtrent le tableau d'un clic, et Personnaliser permet a chacun
    de choisir ses indicateurs et ses colonnes.
  - Plus de pastilles : l'etape et le statut s'ecrivent en toutes lettres (le statut dans
    sa couleur), le reste n'est colore que pour une alerte. Les etapes n'ont plus de couleur
    a regler.
- **Sur site / A distance** (ADR 0021) : une nouvelle vue du menu Conges, a part des
  absences. Chacun indique sa semaine habituelle de teletravail et change un jour d'un
  clic ; un leader le fait pour son equipe. Un recapitulatif montre, pour la semaine ou le
  mois, combien sont sur site, a distance ou absents, qui est ou chaque jour, et la part sur
  site de chaque squad. Une absence declaree compte toujours en premier. Option
  `leaves.remote` du module Conges, allumee par defaut.

## 4.2.0 (2026-11-27)

- **Customer Success** (ADR 0020, doc 37) : un nouveau menu, desactive par defaut
  (Administration > Modules), pour suivre les projets qu'une equipe Customer Success livre,
  a la place de OneNote et des mails. Chaque projet a sa fiche (offre et livraison,
  financier, perimetre technique, jalons prevus et reels, liens), un journal date (une
  date passee est acceptee pour reprendre l'historique) et des points a suivre (action,
  risque, blocage). Le blocage ouvert, la prochaine action et le dernier contact se
  deduisent seuls.
- **Tableau de bord** : projets ouverts, bloques, livres dans l'annee, montants des builds,
  et trois badges qui filtrent les cartes (point en retard, fin d'acces proche, sans
  nouvelles). Aucune alerte ni aucun mail.
- **Recap a envoyer** : le mail recapitulatif construit a partir des projets (introduction,
  tableau « En resume », puis le detail de chaque projet avec les entrees du journal
  cochees « Dans le recap »), en francais ou en anglais, a copier dans Outlook. « Marquer
  comme envoye » fait porter la mention « Nouveau » a ce qui arrive ensuite.
- **Droits** : des responsables Customer Success par tribe (le tribe leader par defaut,
  d'autres designes par l'administrateur ou le tribe leader), des contributeurs nommes
  projet par projet, et la capacite de persona « Customer Success (lecture) », fermee par
  defaut. Les etapes, les offres et les seuils se reglent dans le Parametrage.

## 4.1.0 (2026-11-27)

- **Cases a cocher redessinees, partout** : un reglage oui/non est un interrupteur ; un
  choix parmi plusieurs (squads, KPI, demi-journees, blocs) devient une pastille qui
  s'allume avec une coche ronde ; les cases des tableaux et du Studio sont dessinees
  (coins arrondis, coche nette) au lieu de la case du navigateur.
- **Contributeurs Steerco** (ADR 0019) : un Steerco leader confie la saisie d'une
  plateforme a une ou plusieurs personnes, dans la fiche de la plateforme. Elles
  remplissent le mois de leurs plateformes (a l'ecran ou par Excel) et recoivent le
  rappel pour elles ; un Steerco leader valide et envoie toujours la presentation.

## 4.0.0 (2026-11-27)

Version majeure : le Steerco devient un sujet a part, et les rapports par mail sont refaits. Des routes sont
retirees ou deplacees (voir plus bas).

- **Steerco, un menu a lui** (ADR 0018) : il sort de la Saisie hebdomadaire, du tableau de bord, d'Initiatives, de
  Mes squads et d'Administration > Plateformes. Le menu **Steerco** a deux onglets : **Reporting du mois** (le
  travail du mois en trois etapes : remplir les chiffres, les valider, envoyer la presentation) et
  **Parametrage** (tous les reglages au meme endroit, avec une liste de mise en place qui dit ce qui reste a faire).
- **Steerco leaders** : un role qui se cumule avec n'importe quel autre (un squad leader peut l'etre). Le tribe
  leader l'est par defaut ; l'administrateur et le tribe leader en designent d'autres. Eux seuls remplissent,
  valident et envoient. Un badge les signale dans Administration > Utilisateurs. Les responsables par ligne
  disparaissent.
- **Remplir a l'ecran ou depuis Excel** : chaque plateforme a son bouton Remplir, qui ouvre l'assistant en cinq
  ecrans, avec « Copier les chiffres du mois precedent ». L'import Excel reste possible, en trois etapes simples.
  Une vue annuelle montre l'etat de chaque plateforme mois par mois.
- **Valider, rouvrir** : un mois valide est fige, c'est la version que voit le comite. Il se rouvre avec un motif,
  et le document exporte porte alors sa date de revision. L'import ne touche pas un mois valide. Deux personnes qui
  modifient le meme mois en meme temps ne s'ecrasent plus : la seconde est prevenue.
- **Mails Steerco** : un rappel mensuel aux Steerco leaders (jour reglable, le 5 par defaut, seulement s'il reste
  des plateformes non validees), et l'envoi de la presentation a une liste de destinataires, a la main, quand tout
  est valide.
- **Lecture seule** : la capacite de persona « Steerco (lecture) », fermee par defaut, ouvre le Reporting du mois
  sans rien pouvoir modifier.
- **Squads concernees** (facultatif) : une plateforme peut etre reliee a des squads ; leurs messages cles se
  copient dans les evenements, et la plateforme apparait sur leur page.
- **Mise en page** : le type de graphique KPI se regle dans la fiche de la plateforme ; la mise en page de la
  diapositive reste dans le Studio, ouvert aux Steerco leaders pour leurs plateformes, meme sans la capacite
  Exports.
- **Textes plus clairs**, en francais comme en anglais : « presentation » au lieu de « pack », « diapositive » au
  lieu de « one-pager », et un anglais simple, sans expressions idiomatiques.
- **Bascule automatique** : chaque tribe leader devient Steerco leader de sa tribe, les squads contributrices
  deviennent les squads concernees, tous les mois existants passent en brouillon. Routes : `/api/admin/import-steerco*`
  devient `/api/steerco/import*` ; `steerco_enabled` n'est plus expose sur les squads.
- **Rapports par mail, refaits** : chaque envoi programme est une **diffusion**, montree sur une carte (a qui, quoi,
  quand, prochain envoi, dernier envoi) avec ses boutons Apercu, M'envoyer un test, Envoyer maintenant, Historique,
  et un interrupteur Active / En pause. Plusieurs diffusions par tribe sont possibles (les leaders le lundi, un
  comite le vendredi). Une diffusion s'edite dans une fenetre en quatre etapes (nom, quand, qui recoit, pieces
  jointes), avec a droite qui recoit quoi et l'apercu du mail, recalcules a chaque clic avant d'enregistrer.
- **Contenu du mail au choix** : une etape « Contenu du mail » liste les blocs a cocher a la main, dans l'ordre
  du mail : nouveautes, chiffres cles, tableau des squads, messages cles, engagements en retard, KPI a surveiller,
  jalons bloques ou a risque. Le recap
  d'une tribe peut maintenant lister les points d'attention de toutes ses squads. Le « mail de la tribe » s'appelle
  desormais « recap de la tribe ».
- **Heure et minutes** : l'heure d'envoi se regle avec des boutons - et +, heures et minutes (par 5 minutes).
  Le planificateur passe toutes les 5 minutes pour les rapports par mail ; apres un refus du serveur de mails, il
  ne reessaie qu'une fois par heure.
- **Destinataires plus simples** : le tribe leader recoit le mail de la tribe, un mail par squad, ou les deux ; les
  gens des squads se cochent par role ; tous les autres (personne, persona ou adresse) s'ajoutent dans un seul champ
  avec recherche.
- **Historique des envois** : programme, a la main ou test, nombre de mails et de destinataires, mails refuses et
  la raison donnee par le serveur de mails.
- **Le tribe leader regle les diffusions de sa tribe** : l'onglet Rapports par mail peut etre donne a une persona
  (coche par defaut pour le tribe leader). La Direction et les alertes de modification restent a l'admin.
- Les reglages existants sont repris automatiquement en diffusions, avec leur calendrier, leurs destinataires, le
  jour du dernier envoi et les nouveautes de la semaine. Routes `/api/admin/diffusions` (les anciennes
  `/api/admin/report-config` disparaissent, sauf l'envoi aux squad leaders).

## 3.2.2 (2026-11-27)

Corrections.

- **Messages cles** : apres une soumission, ils ne se modifiaient et ne se supprimaient plus, et en ajouter un
  faisait disparaitre tous les autres. La soumission les fige maintenant dans son historique et les recopie dans le
  reporting suivant, ou ils restent modifiables et supprimables. Les squads qui sont aujourd'hui entre deux
  reportings retrouvent leurs messages, modifiables.
- **Personnes toujours affichees par leur nom** : quand le SSO (OIDC, SAML), SCIM ou l'import n'envoyaient pas de
  nom, l'adresse mail etait enregistree a sa place, et les ecrans montraient tantot un nom, tantot un mail. Le nom
  est maintenant pris du fournisseur (nom complet, sinon prenom et nom), sinon tire de l'email (« jean.dupont@… »
  donne « Jean Dupont »), et le vrai nom le remplace a la connexion suivante. Les comptes existants sont corriges a
  la mise a jour. Le nom se corrige aussi a la main dans Administration > Utilisateurs. L'historique des demandes
  d'acces, les destinataires des avis de modification, les copies des rapports, l'auteur du modele PPTX et l'ecran
  d'attente d'acces montrent le nom au lieu de l'adresse.
- **Mails programmes a l'heure** : le planificateur passait une heure apres le demarrage de l'application, si bien
  qu'un mail regle sur 8 h pouvait partir a 8 h 40. Il passe maintenant juste apres chaque heure pleine.

## 3.2.1 (2026-10-22)

- **Steerco** : le mois se choisit dans un calendrier (annee avec fleches, puis grille des douze mois, bouton
  « Ce mois-ci ») au lieu d'une longue liste deroulante, dans l'onglet Steerco du tableau de bord comme dans
  l'assistant de saisie.

## 3.2.0 (2026-10-22)

- **Deconnexion pour inactivite**, reglable dans Administration > Reglages generaux (minutes, 0 = jamais) :
  avertissement une minute avant avec « Rester connecte », activite partagee entre les onglets, message sur la
  page de connexion. Le serveur refuse aussi une session inactive ; les rafraichissements automatiques
  (notifications, fil, journaux) ne comptent pas comme de l'activite, et l'activite ne prolonge jamais la duree
  maximale de session.
- **Mode sombre** : bouton soleil / lune dans la barre du haut, et choix Clair, Sombre ou Suivre le systeme dans
  les Preferences (retenu par navigateur, applique avant le premier affichage). Les couleurs de la marque restent ;
  les apercus de documents restent clairs.
- **Simulation en deux modes** (admin) : « Lecture seule », par defaut, voit l'application exactement comme la
  personne, et le serveur refuse toute modification ; « Agir en tant que » modifie a sa place, trace dans
  l'audit avec l'admin reel. Le mode se choisit a cote de « Voir en tant que » et se change depuis le bandeau.
- **Steerco** : la periode se choisit dans une liste de mois au lieu d'etre tapee ; une plateforme passe
  Dans le pack / Hors pack d'un clic depuis Administration > Plateformes ; l'etape evenements peut
  **reprendre les messages cles du reporting** (liste filtrable par type, a cocher, deja repris signales).
- **Export PowerPoint sans limite de saisie** : une squad saisit autant de jalons et de messages cles qu'elle
  veut (le plafond de 4 messages par reporting est retire). La slide de la squad garde son dessin et un texte
  lisible (plus de corps minuscule ni de jalons coupes a une ligne), chaque trimestre garde ce qu'il peut tenir,
  et ce qui ne tient pas part sur une **slide de detail** juste apres, en tableau (jalons par engagement avec
  statut, messages en entier), sur autant de pages qu'il faut. Desactivable dans le Studio.
- **Tous les exports PowerPoint restent lisibles quel que soit le volume** : un export leger ne change pas ;
  au-dela, l'export ajoute des slides au lieu de rapetisser le texte ou de compter en « +N ». Roadmap paginee
  (corps fixe, chaque squad a sa hauteur, suites equilibrees), points d'attention continues, initiatives sur
  deux lignes, Steerco avec slides de detail (KPI, SLA, evenements en entier) et SLA en liste quand il est large,
  organigramme en vue d'ensemble puis par branche.
- **Statut des OTD** : « Livre en retard » se juge au trimestre, plus au jour. Un jalon se planifie par trimestre
  et se coche souvent quelques jours apres les faits : coche dans le trimestre de la date d'engagement, il est
  a l'heure.
- Correction : « Ne plus afficher au demarrage » du guide de prise en main est retenu **sur le compte** et non
  plus dans le navigateur, qui pouvait l'effacer a la fermeture (le guide revenait a chaque connexion). Une
  coche deja faite dans le navigateur est reprise automatiquement.
- Correction : en mode clair, le fond des cartes et des champs (dont la page de connexion) et les bordures
  avaient disparu apres l'ajout du mode sombre.

## 3.1.0 (2026-10-09)

- **Rapports par mail**, menu refondu et **reserve a l'admin** (Administration), en trois onglets : Tribes,
  Direction, A chaque modification. Pour une tribe, le **tribe leader est le destinataire** (document de la tribe ou
  un mail par squad) ; les responsables de squad (leader, co-leaders, contributeurs) sont **en copie du meme mail**,
  jamais dans un second ; on ajoute aussi des personas, des personnes ou des adresses, chacun avec ce qu'il recoit.
  **Pieces jointes au choix par sorte de mail** : rapport hebdomadaire, tableau de bord, roadmap, dependances (ou
  le resume seul). La liste des destinataires et l'apercu suivent les reglages en direct, avant d'enregistrer ;
  test et envoi immediat par ligne. « Seulement s'il y a du nouveau » se decide mail par mail. Les anciens reglages
  sont convertis.
- Les **abonnements personnels** sont retires (bouton « S'abonner au rapport » du tableau de bord, de la page
  d'une squad et des preferences) : les envois se reglent par l'admin seul.
- **Statut des OTD**, regles completees (voir docs/36) : nouveaux statuts « Livre en retard » (le dernier jalon
  termine apres la date), « A cadrer » (aucun jalon), « Non livre » et « Annule » (motif obligatoire) ;
  « A risque » des 15 jours avant la date ou quand un jalon est prevu apres la date ; « En retard » des le
  lendemain de la date. Le statut s'affiche en couleur avec ses raisons, et la fenetre de l'OTD explique le calcul.
- Demarrage en cours d'annee : un OTD peut recevoir un **statut declare** (livre, livre en retard, non livre, avec
  date et commentaire), qui l'emporte sur les jalons tant qu'il existe.
- Replanification : la date initiale est conservee, l'ecart est affiche.
- Un jalon qui glisse sur l'annee suivante **reste rattache** a son OTD, signale comme glisse.
- **Report automatique au 1er janvier** : un OTD pas livre passe « Non livre » et une copie est creee sur l'annee
  suivante avec ses jalons non termines ; le tribe leader ou le squad leader est notifie.
- OTD de la tribe tenu par plusieurs squads : la page d'une squad montre sa part (termines, en retard).

- Favicon par defaut (barres montantes sur fond bleu nuit) ; le reglage d'Apparence s'appelle « Favicon (icone
  d'onglet) », dit les formats acceptes, et supprimer un favicon televerse revient a celui par defaut.
- Liste des jalons : etiquette pour les phases « Autre » (le libelle saisi) et « Hors produit ».
- Barres de filtre et de tri harmonisees : champs de meme largeur sur une ligne, filtre actif mis en evidence,
  compteur a gauche, tri (liste + sens) a droite ; meme rendu pour les jalons et Mes squads, recherche des
  tableaux alignee. Correction : la pastille d'etape survolee du reporting devenait illisible.
- Saisie, etape Jalons : recherche, filtres (statut, theme, phase, porteur, OTD) et tri (ordre de saisie, statut,
  titre, theme, porteur, phase) ; l'avancement d'un trimestre reste calcule sur tous ses jalons.
- Tri et recherche partout : un clic sur un en-tete de colonne trie (un second clic inverse le sens) et un champ
  recherche filtre, sur les tableaux des OTD, des conges de l'equipe, des squads et des utilisateurs
  (administration), des comites, des initiatives, des plateformes et du journal d'audit ; Mes squads gagne
  recherche et tri. Le tri choisi est retenu par tableau dans le navigateur.
- Toutes les fenetres (jalon, OTD, exports, administration...) se deplacent en les attrapant par leur barre de
  titre ; elles ne sortent jamais assez de l'ecran pour perdre cette barre.
- Libelles : « Engagement management » et « Engagement de la squad » deviennent **« OTD de la tribe »** et
  **« OTD de la squad »** (ecrans, fenetre du jalon, legendes des exports, historique, notifications).

## 3.0.0 (2026-10-07)

### Studio des exports
- Nouveau menu **Studio des exports** : chaque document PowerPoint (tableau de bord, rapport hebdo, roadmap,
  dependances, initiatives, steerco, organigramme) se met en page par un **modele** : sections dans l'ordre voulu,
  blocs masques ou regles, page de garde, texte libre, mise en page libre en grille, slide PowerPoint importee,
  pied de page et numeros de slide.
- Modeles par portee (organisation, tribe, squad, plateforme), la plus proche l'emporte ; un modele suit son
  parent (seuls ses ecarts sont gardes) ou en est une copie ; verrous ; brouillon, publication, versions,
  comparaison et restauration ; import et export d'un modele en fichier.
- Apercu en direct sur les vraies donnees, lu depuis le deck lui-meme, avec des controles : texte sous 8 pt,
  debordement, contraste faible, caracteres proscrits.
- Themes (masque PowerPoint, couleurs, police et taille) et bibliotheque de fichiers.
- Menu Exporter : **Slides** (le PowerPoint affiche dans l'application, tel que son modele le met en page).
- Nouvelle capacite **Studio des exports** dans Administration > Personas (cochee par defaut pour l'admin et les
  tribe leaders, a cocher pour les squad leaders) : elle ouvre le menu et les routes du Studio.
- Sans modele assigne, chaque document sort a l'identique d'avant (modele Standard, verifie par test). Les envois
  planifies et les notifications utilisent le modele de leur portee.
- Droits : admin partout, tribe leader sur sa tribe, squad leader sur sa squad en mode simple.

### Jalons et OTD
- La fenetre d'un jalon propose deux listes deroulantes, **OTD management** et **OTD de la squad**, pour le rattacher
  depuis le jalon. C'est le meme lien que celui de la fenetre de l'OTD. Le squad leader peut rattacher ses jalons a
  l'OTD management fixe sur sa squad ou qui lui est assigne ; un engagement de toute la tribe reste au tribe leader.
- Studio simplifie : accueil « Mes documents » (une carte par document, bouton Modifier), editeur simple
  (liste des slides, cases a cocher, fleches, reglages sous chaque slide) et un seul bouton « Enregistrer et
  appliquer » ; la gestion des modeles, themes, fichiers et versions passe sous « Gestion avancee ».
- Jalons : **plusieurs dependances** par jalon (plusieurs tribes, plusieurs squads, des textes libres), en
  etiquettes qu'on ajoute et retire ; le document des dependances liste le jalon sous chacune, et chaque squad
  visee le voit dans ses dependances entrantes. Les dependances existantes sont reprises (migration 0044).
- Saisie : l'etape **OTD** (ex-« Engagements ») passe en premier, les jalons en second.
- Menu Exporter elargi pour ses nouveaux boutons.

## 2.6.0 (2026-10-02)

### Annuaire et provisioning SCIM
- Administration > Annuaire refait : une liste (recherche de personnes, provisioning
  des comptes) avec protocole, point de connexion et etat ; « Configurer » ouvre une
  fenetre a etapes (prerequis, connexion, recherche, test, activation).
- Active Directory devient un connecteur distinct de LDAP, avec ses propres reglages
  et la traduction des codes de refus AD (52e, 775, 532...).
- Test detaille, etape par etape (duree, cause, correction) : « Chercher un
  utilisateur », « Chercher un groupe » (avec la permission qu'il demande) et
  « Test personnalise » (filtre LDAP, chemin Graph ou Admin SDK), en lecture seule et
  sur le serveur configure uniquement ; entree brute LDAP, copie du diagnostic.
- SCIM : PingFederate documente a cote d'Entra ID et Okta ; l'URL SCIM suit l'URL
  publique de l'application (celle d'OIDC et SAML) ; test du jeton, de l'URL et des
  derniers appels recus, acceptes ou refuses avec la raison.
- Correction : la connexion LDAP echouait toujours (« serveur injoignable ») face a un
  vrai serveur, `open()` de ldap3 ne renvoyant rien en cas de succes.

### Reporting
- Etape Jalons : un trimestre par ligne sur toute la largeur, jalons en colonnes
  alignees (statut, theme, titre entier, etape, porteur, statut) ; trimestre en cours
  mis en avant.
- Etape Budget : consomme, atterrissage et commentaire, pour le squad leader et ses
  co-leaders (jamais les contributeurs) ; l'enveloppe reste au tribe leader dans Mes
  squads.
- La case « Non concerne » d'un trimestre est aussi dans le tableau d'avancement.
- La ligne « Equipe de la squad renseignee » quitte la liste d'envoi : l'equipe n'est
  pas du reporting.
- Titre d'OTD limite a 30 caracteres (API, import Excel/YAML, compteur a la saisie).

### Fenetres et Mes squads
- Fenetres a etapes communes (composant StepLayout) : menu d'etapes a gauche avec ce
  qui est deja fait, l'etape a droite, en blocs titres. Reglage d'une squad et
  assistant Steerco ; fenetres plus grandes.
- Mes squads : l'equipe a sa propre fenetre (bouton « Equipe ») ; l'ajout d'un membre
  libelle sa part de temps (« Temps sur la squad »).

### Administration
- Chaque ecran a un en-tete (nom et usage), des blocs harmonises et la pleine largeur ;
  plus aucun defilement horizontal, quelle que soit la largeur.
- Services actifs en une seule liste ; Squads lisible.
- Personas et droits : acces a l'application et administration nettement separes,
  familles d'administration repliables (« 3/7 » par persona).
- Le lien Administration est en bas de la barre laterale, a part.

### Corrections
- Tableau de bord : passer d'Initiatives a Steerco faisait disparaitre les onglets.
- Dans une fenetre, l'en-tete d'un tableau ne flotte plus au milieu des lignes.

## 2.5.0 (2026-10-01)

### Annuaire d'entreprise et provisioning SCIM
- Recherche de personnes dans Microsoft Entra ID (Graph), LDAP / Active Directory et
  Google Workspace, depuis l'ajout d'un membre et la creation d'un compte. Les sources
  sont interrogees en parallele et fusionnees par email.
- Serveur SCIM 2.0 (`/scim/v2`) pour Entra et Okta : creation, mise a jour et
  desactivation automatique des comptes. Administration > Annuaire (doc 34),
  migration `0042`.

### Equipe, roles, trimestres, jalons
- Mes squads : bouton « Equipe (n) » sur chaque squad, qui ouvre directement l'equipe.
- Role des membres en liste (reglable dans Administration > Parametres) ou « Autre ».
- Part de temps de chaque membre (100 = plein temps) ; la page de la squad montre
  plein temps, temps partiel et capacite en ETP.
- Trimestre sans jalon : case « Non concerne » dans la saisie, affiche N/A (et non
  0 %) a l'ecran et « non concerne » dans les exports.
- Jalon : phases « Hors produit » (comite, audit) et « Autre » (nommee), sans tag.
- Migration `0041`.

## 2.4.0 (2026-10-01)

### Messages cles : 4 par reporting, chaque reporting repart de zero
- Une squad saisit au plus 4 messages cles par reporting (l'API refuse le cinquieme
  avec un 409, l'ecran de saisie masque alors le bouton d'ajout).
- La soumission ferme les messages du reporting (migration `0040`, colonne
  `key_messages.snapshot_id`) : le reporting suivant repart sans message. Entre les
  deux, les documents montrent ceux du dernier reporting soumis, en lecture seule ;
  les nouveaux les remplacent des le premier saisi.
- La diapositive d'une squad affichait deux messages au plus : elle montre les quatre,
  en corps reduit au-dela de deux pour tenir dans la carte.

## 2.3.2 (2026-09-29)
- CI : l'instantane `docs/openapi.json` n'etait plus a jour depuis la 2.2.0 (nouvelles
  routes), la CI echouait ; `aiosmtpd`, utilise par le test de bout en bout des mails,
  est declare dans `requirements.txt`.

## 2.3.1 (2026-09-29)

### Reporting, exports et mails : verification de bout en bout
- Nouveau test de bout en bout, de la saisie au mail recu (vraie connexion SMTP), sur
  tous les exports et tous les mails.
- Steerco : le premier mois d'une plateforme dessinait des graphiques vides (une
  courbe a un seul point) ; le dernier mois est marque d'un point. Une colonne SLA non
  remplie affiche « - ».
- Les KPI de squad, saisis dans le reporting, n'apparaissaient dans aucun document : ils
  sont dans le rapport (HTML), sur la diapositive de la squad et dans le mail.
- Le mail d'une squad cite ses engagements en retard et ses KPI hors cible.
- Roadmap d'une squad : « Squad A » et non « Squad Squad A ». Mail : plus de « il y a
  -1 j ».

### Correctifs : listes deroulantes et selecteurs (revue complete)
- Un choix fait dans une liste avec saisie libre etait aussitot annule (dependance d'un
  jalon vers une squad ou une tribe, porteur, theme...). Le texte tape qui correspond a un
  element existant ne referme plus le champ en cours de frappe. Chaque valeur n'est
  proposee qu'une fois.
- Porteur d'un jalon, d'une initiative, personne de l'organigramme, participants d'un
  comite : toutes les personnes de l'application (`/api/tribes/people?scope=all`, emails
  hors de sa tribe masques). Dependance : toutes les squads, de toutes les tribes
  (`/api/tribes/squad-names`). Les listes de personnes se rafraichissent apres la creation
  ou la validation d'un compte.
- Changer de tribe ne peut plus enregistrer les reglages de conges ou le modele Steerco
  d'une tribe dans une autre, ni rattacher une case d'organigramme a l'autre tribe, ni
  garder un leader cache a la creation d'une squad, ni la selection de squads de la
  roadmap.
- Demandes d'acces : le role propose par defaut est celui demande ; les squads suivent la
  tribe choisie.
- Co-leaders et contributeurs deja choisis restent visibles et retirables meme s'ils ne
  sont plus proposes. Initiative : les squads de sa tribe seulement.
- Conges : un type retire depuis reste affiche ; le type par defaut arrive avec la liste.
- OTD et initiatives : des jalons non charges ne sont plus enregistres comme « aucun »
  (ce qui detachait tous les jalons lies).
- Mises a jour d'etat fonctionnelles dans les formulaires d'administration et l'assistant
  Steerco (une modification pouvait en effacer une autre).

## 2.3.0 (2026-09-29)

### Ergonomie
- Organigramme : s'ouvre sur l'arbre, puis la liste ; l'ordre des vues se regle dans
  Administration > Parametres > Organigramme.
- Steerco : rendu du graphique KPI au choix (automatique, courbes, un petit graphique par KPI,
  tableau mois par mois) et choix des KPI affiches, avec apercu immediat dans l'onglet
  Steerco et export PPTX du rendu a l'ecran. Au-dela de 5 KPI, les cartes passent en grille
  compacte, puis en liste au-dela de 10, et tous les KPI figurent sur la diapositive (elle
  n'en gardait que 5). Rien ne deborde d'un cadre jusqu'a 30 KPI (teste).
- Correctif : la traduction anglaise du message « 2 engagements au plus par mois pour une
  squad » manquait depuis la 2.2.0.
- Steerco PPTX : la legende du graphe KPI ne recouvre plus la courbe. Elle est dessinee sous le
  graphe, groupee par axe (gauche, droite), comme dans l'export HTML.
- Champs a choisir : liste deroulante de ce qui existe (squads, tribes, personnes, themes)
  plus « Autre (saisie libre) ». Dependance d'un jalon en une seule liste, personne d'une
  case de l'organigramme, porteur d'initiative, destinataires. Nouvelle route
  `GET /api/tribes/people`.
- OTD : le plafond de deux engagements par mois s'applique a chaque squad (les siens et
  ceux que le management lui assigne), et non plus a toute la tribe.
- Version 2.2.0. Le numero de version (fichier `backend/VERSION`) s'affiche sur la page de
  connexion et en bas du menu.
- Rapport hebdomadaire : le bouton Tester envoie ce que la planification enverrait, donc un
  mail par squad quand l'option est cochee (il n'envoyait que le document complet).
- Validation d'un acces avec une squad d'accueil : la personne apparait dans l'equipe de la
  squad (organigramme), en reprenant la ligne ajoutee par email si elle existait.
- Envoi du reporting : on arrive sur la page de la squad avec une confirmation claire.
- Organigramme : plus de lien vers la page de la squad, une squad se deplie pour voir ses
  membres, « Modifier l'equipe » reste disponible.
- Menu : icones distinctes pour Roadmap (calendrier), Conges (parasol) et Acces (cle).
- Le bandeau rouge SECRET_KEY n'est plus affiche dans l'interface (journal et ecran Ops
  le signalent toujours).

### Security (pentest du 26/09/2026)
- **Critique corrigee** : lecture de fichiers arbitraires sans authentification par le
  repli de la SPA (`//etc/passwd`, `..%2f`). Faire tourner SECRET_KEY et les mots de passe.
- Prise de compte par un tribe leader (mot de passe d'un autre compte), elevation par les
  onglets delegues (personas, data, api, auth, trust, tribes), restauration forgee : fermees.
- SECRET_KEY par defaut signalee aux administrateurs (sans bloquer le demarrage), sessions revocables (deconnexion, mot de
  passe, role), simulation bornee et tracee, force brute par compte, SSO sans email non
  verifie, SAML sans rejeu, defense CSRF, en-tetes de securite, `/docs` et `/metrics`
  proteges, secrets masques, formules de tableur neutralisees, SSRF bloque, conteneur non
  root. Voir [33 - Securite](docs/33-securite-et-pentest.md).

### Passes de qualite (10 passes experience et technique, 3 passes mails et PPTX)
- **Mails lisibles partout** : un resume en tableaux (Outlook, Gmail, telephone), un bouton
  vers l'application, une ligne « pourquoi vous recevez ce mail » ; le PPTX joint, le HTML
  complet seulement sans lien vers l'application. Voir
  [32 - Mails et documents envoyes](docs/32-mails-et-documents-envoyes.md).
- **Avis de modification** : declenches par la soumission du reporting (par defaut),
  regroupes, jamais envoyes a leur auteur, avec ce qui a change ; remis en file si le
  serveur de mails refuse.
- **Rapport programme** : heure de Paris, une adresse recoit un document une seule fois,
  rien n'est perdu quand le serveur de mails est en panne.
- **Acces** : la personne validee ou refusee est prevenue par mail.
- **PPTX** : synthese paginee et triee par gravite, derniere saisie, slides datees, versions
  passees signalees, aucun texte sous 8 pt, slide « Points d'attention », roadmap avec
  statuts, organigramme lisible, Steerco filtre par plateforme.
- **Saisie et tableau de bord coherents** : une squad perimee demande une confirmation dans
  la saisie ; « Soumis il y a N jours » ; bandeau « Ouvrir mon reporting » ; qui a soumis
  dans l'historique ; retour a la page demandee apres une connexion SSO.
- **Erreurs** : messages lisibles (reseau coupe, delai, redemarrage, validation nommant le
  champ, reference d'erreur) ; session expiree sans perdre la saisie ; ecran de secours au
  lieu d'une page blanche.
- **Accessibilite et petits ecrans** : focus visible, fenetres annoncees, contrastes, tableaux
  et panneaux qui tiennent sur un telephone.
- **Schema** : migration 0038 (index et contraintes manquants en production) et
  `scripts/check_schema_drift.py`.

### Added
- **Le contributeur.** Un persona qui fait le reporting d'une squad sans la diriger :
  nomme par squad (par le tribe leader ou par le leader), il remplit et soumet la
  saisie, et ne touche pas a la fiche, a l'equipe ni au budget.
- **Mes squads pour le squad leader** : ses squads et elles seules, gerees en entier
  (fiche, OTD, equipe, budget, comites, contributeurs). Co-leaders et contributeurs
  visibles sur les cartes et dans le tableau Administration > Squads, ou ils
  s'ajoutent aussi.
- **E-mail a chaque modification, refait** : ses propres destinataires, le tribe leader
  et les squad leaders ajoutes par un bouton, et la regle resumee en une phrase.
- **Reglages generaux : le choix de la langue s'active ou non.** Coupe, le selecteur FR/EN
  disparait et toute l'instance s'affiche dans la langue par defaut, qui reste reglable au
  meme endroit. Les reglages s'appliquent des l'enregistrement, sans recharger la page.
- **Plateformes et Steerco : un seul menu.** Le tribe leader y impose le modele de Steerco
  de sa tribu (KPI, sous-indicateurs, SLA), declare ses plateformes (une plateforme, un
  Steerco), choisit les squads concernees, ajuste le squelette plateforme par plateforme
  et importe l'Excel. La saisie reste dans Reporting ; l'onglet Steerco du tableau de bord
  s'ouvre a toute la tribu. Les chiffres suivent desormais leur libelle quand le squelette
  change. Voir [15 - Steerco](docs/15-steerco.md).
- **Personas et droits : un seul tableau, et tout se choisit.** Une ligne par section de
  l'application et par onglet d'administration, groupees comme les menus, une colonne par
  persona. Tous les onglets, y compris ceux reserves jusqu'ici a l'administrateur (SMTP,
  SSO, sauvegardes, journaux...), se cochent pour n'importe quel persona, et le serveur
  suit (`app/tabaccess.py`). Seule la colonne de l'administrateur reste verrouillee, et
  « Voir en tant que » reste le sien. Le menu Administration apparait des qu'un persona a
  un onglet.
- **La prise en main s'ouvre au demarrage, dans une fenetre**, avec les etapes du role en
  tuiles cliquables et une case « Ne plus afficher au demarrage ». Elle quitte le menu
  lateral et se rouvre a tout moment par le bouton ? de la barre du haut.
- **Rapport planifie a la carte, par tribu.** Le tribe leader regle le rapport de sa
  tribu dans l'administration, l'admin garde le planning global. Chaque planning choisit
  ce que recoivent ses destinataires : le document complet, un mail par squad (avec les
  squads choisies), et le document de sa squad pour chaque squad leader. Un bouton envoie
  tout de suite a chaque squad leader le document de sa seule squad, et la page d'une
  squad a son bouton « Envoyer au squad leader ». Voir
  [30 - Rapports, notifications et droits](docs/30-rapports-notifications-et-droits.md).
- **Le mail de modification dit qui a modifie quoi**, en tete du message, et part
  aussi sur les engagements de squad, les KPI, les comites, l'equipe et le moral. Le
  tribe leader et les squad leaders peuvent le recevoir d'une case.
- **Personas et droits : les onglets d'administration du tribe leader se choisissent**,
  et un onglet decoche est aussi ferme cote serveur.
- **Deux engagements OTD au plus par mois** (par tribu pour le management, par squad
  pour une squad).
- **Un membre d'equipe est relie a son compte, par son email.** Rien ne posait ce lien :
  un membre ajoute depuis un ecran n'etait qu'un nom, et ses conges ne remontaient pas a
  son squad leader. On l'ajoute maintenant par son email, avec prenom et nom facultatifs ;
  les comptes de la tribu sont proposes pendant la saisie. Un compte existant est relie tout
  de suite, sinon a sa premiere connexion (ou a sa creation, ou a la validation de son
  acces). Jamais d'une tribu a l'autre. Migration `0036_member_email`.
- **Une version d'un document : le dashboard, la roadmap ou le rapport tels qu'ils etaient a
  une date passee.** Une squad fige sa saisie a chaque soumission de cycle, et cette photo ne
  se lisait que d'un seul endroit, l'historique de la page d'une squad, une soumission a la
  fois. La question posee apres coup n'est pas celle-la : c'est « montre-moi le dashboard tel
  qu'il etait le 12 septembre », et le seul recours etait de restaurer une sauvegarde de la
  base entiere, c'est a dire de faire reculer l'application pour tout le monde. Le menu
  Exporter propose desormais une **version**, qui est une journee et non une soumission : les
  jours ou une squad du perimetre a soumis, avec le nombre de squads concernees, parce que
  c'est ce chiffre qui dit si la version est complete. Le choix vaut pour les trois formats et
  pour l'envoi par courriel (`as_of` sur `weekly`, `dashboard`, `roadmap` ; `GET
  /api/reports/versions` pour la liste). Le document rejoue ne recalcule rien : il reprend
  pour chaque squad sa derniere saisie anterieure a la date, et **recompte ses jalons bloques
  sur les jalons figes** - un jalon debloque depuis aurait fait etat de zero bloqueur dans une
  version qui en comptait trois. Une squad qui n'avait rien soumis sort du document et son nom
  est compte, plutot que d'etre remplacee par son etat du jour : un document complet en
  apparence et faux en un point est le pire des deux. La mention `version du ...` voyage a
  cote de l'heure de generation. Le budget, lui, reste celui du jour et n'entre pas dans la
  saisie figee : celle-ci se lit par tout utilisateur qui voit la squad, ses chiffres de
  budget non. Voir [29 - Les versions d'un document](docs/29-versions-des-documents.md) et
  [ADR-0016](docs/adr/0016-a-version-is-a-day-replayed-from-frozen-submissions.md).

- **La saisie figee porte ce que les documents relisent.** Elle gardait les objectifs, les
  jalons, l'avancement et les KPI, ce qui suffit a comparer deux soumissions mais pas a
  rejouer un document : sans les engagements OTD, sans les rattachements `otd_id` /
  `squad_otd_id` des jalons, sans les messages cles, les initiatives, le moral ni l'avancement
  annuel, une version passee se serait reconstruite avec les liens et les dates d'aujourd'hui.
  Les saisies anterieures restent lisibles : ce qu'elles n'ont pas sort vide, jamais rempli
  avec la donnee du jour.

### Changed
- **Saisie et reporting : un seul endroit pour modifier chaque donnee.** La saisie
  montre ce qui a change depuis la derniere soumission, etape par etape, et seul le
  leader de la squad soumet ; la page de squad lit (moral, messages, OTD, KPI visibles
  par toute la tribu) avec un lien vers la saisie ; une seule fenetre de rapports pour
  tout le monde. Voir [31 - Coherence de la saisie](docs/31-coherence-saisie-et-reporting.md).
- **Les courbes du graphe KPI Steerco ne se confondent plus.** Deux des six couleurs de
  series tenaient du meme bleu marine, a 5,5 d'ecart sur 100 : deux courbes de la meme
  plateforme etaient litteralement de la meme couleur, et la legende restait le seul moyen
  de les separer. Un gris-bleu pale et un ambre clair passaient par ailleurs sous les 3 pour
  1 de contraste sur fond blanc, donc s'effacaient au videoprojecteur. Les six nouvelles sont
  choisies par calcul : 25,9 entre voisines, 17,7 une fois simulee une protanopie ou une
  deuteranopie, 13,8 entre les deux plus proches quelles qu'elles soient, et toutes
  au-dessus du contraste minimal. Elles restent a distance du vert, de l'ambre et du rouge,
  qui sur cette page disent la sante d'un SLA et les incidents : une courbe ne doit pas avoir
  l'air de le dire aussi. Un test mesure ces ecarts au lieu d'en juger a la relecture.
- **Un squad leader voit ses engagements, et les prend dans son cycle de reporting.** Il
  pouvait deja le faire : l'API acceptait son engagement de squad et le lui renvoyait. Mais le
  seul ecran qui le proposait etait la page de sa squad, atteinte par un clic dans une liste,
  et « Mes squads » comme le Reporting n'en disaient rien. En pratique, personne ne trouvait
  le bouton. L'etape **Engagements** suit desormais celle des jalons, la ou on rattache ceux
  qu'on vient d'ecrire : ce que le management attend de la squad en lecture, les engagements
  de la squad en ecriture, et la liste de controle de l'envoi gagne une ligne non bloquante.
  Elle avait ete retiree du parcours quand personne ne pouvait l'y ecrire ; la portee squad a
  change cela, et c'est pour elle qu'elle revient. Voir
  [27 - Le parcours de reporting](docs/27-parcours-de-reporting-et-listes.md).
- **Un engagement management se lit par tous les squad leaders de sa tribu.** Il n'etait
  visible que de la personne a qui il etait assigne nommement, ou une fois un jalon rattache.
  Or seul le tribe leader rattache un jalon : l'engagement pose sur une squad restait donc
  invisible a celui qui devait le tenir tant qu'un autre n'avait pas agi, et rien ne le lui
  signalait. Un engagement qu'on ignore ne peut etre ni tenu ni conteste, et celui qui change
  de titulaire restait visible du seul ancien. La lecture s'arrete a la tribe, et l'ecriture
  n'a pas bouge d'un pouce : le squad leader lit, il n'ecrit que le sien.
- **Un co-leader dirige aussi, a l'ecran comme au serveur.** `deps.leads_this_squad` compte le
  leader nomme et ses co-leaders depuis toujours ; l'interface ne lisait que `leader_user_id`.
  Un co-leader avait donc tous les droits d'ecriture a l'API et aucun bouton pour les exercer,
  sur les jalons, les messages cles et l'engagement de sa squad. Une co-direction que l'ecran
  ignore n'est pas une co-direction.
- **Le graphe KPI du one-pager Steerco : une seconde echelle a droite pour les courbes hors
  d'echelle.** Une Software Factory qui compte ses builds par milliers ecrasait le reste de la
  plateforme : DBaaS a 12 instances et K8aaS a 30 se confondaient avec l'axe, sur un graphe
  dont le seul objet est de montrer leur evolution. Quatre courbes sur cinq etaient illisibles
  au profit de la seule qui n'avait pas besoin du graphe pour se voir. Les series sont
  desormais triees par valeur maximale et coupees au plus grand ecart d'ordre de grandeur :
  passe un facteur 5, le groupe du haut se lit sur une echelle propre, graduee a droite, et la
  legende dit quelle courbe se lit de quel cote : sur la page en deux groupes nommes (« axe
  gauche », « axe droit »), donc une fois par echelle et non une fois par courbe ; sur la
  diapositive derriere chaque nom de serie, la legende etant celle de PowerPoint, ou l'on ne
  range rien. Sous ce facteur, le graphe
  garde un seul axe, puisqu'un second ne serait qu'une colonne de nombres de plus a lire. La
  coupe se deduit des chiffres du mois, il n'y a rien a parametrer, et elle vaut pour les deux
  rendus : le HTML consulte dans l'application et la diapositive PPTX emportee au comite, ou
  l'axe secondaire est ecrit directement dans la partie graphique, python-pptx ne l'exposant
  pas. Voir [15 - Steerco](docs/15-steerco.md).
- **Les diapositives exportees se lisent de plus loin : le texte est agrandi d'un cran.**
  Les corps etaient cales sur une lecture a l'ecran, a 40 cm; un deck se lit projete au fond
  d'une salle, et le rapport comme le one-pager Steerco y passaient trop petits. Un facteur
  unique les agrandit (`pptxtpl.FONT_SCALE`), applique au seul endroit ou un nombre devient
  une taille de police, et ce qui se deduit d'un corps (hauteur de ligne, caracteres par
  ligne, largeur d'une pastille) passe par le meme facteur : sinon le texte grossirait dans
  des boites restees a l'ancienne mesure. La ou une mise en page choisit son corps en
  descendant une echelle jusqu'a ce que tout tienne, elle part de plus haut et retombe
  d'elle-meme sur l'ancien corps quand la place manque, donc **agrandir ne fait disparaitre
  aucune boite**. Trois endroits restent hors du facteur parce que leur taille est dictee par
  la place et non par le confort : le nom d'une squad couche dans sa bande, le texte d'une
  carte d'organigramme, et la legende du bas de slide, qui prend le corps commun tant que sa
  rangee tient dans la largeur et redescend sinon. Voir
  [24 - Les exports d'une squad](docs/24-exports-frise-annuelle-et-moral.md).
- **Le titre d'un trimestre ne s'ecrit plus sur sa barre d'avancement.** La barre etait
  posee a une distance fixe du haut de sa carte, calee sur un corps de 13 points. Le texte
  ayant grandi, sa ligne descendait plus bas que cette distance et « Q4  50 % » se retrouvait
  ecrit par-dessus. La hauteur de la carte et la position de la barre se deduisent desormais
  du corps reel, et un test mesure la ligne au lieu de faire confiance au chiffre.
- **Les cartes de l'organigramme ne se chevauchent plus, et les noms tiennent dedans.** La
  largeur d'une carte avait un plancher d'1,1 pouce ; a quatorze squads, un emplacement n'en
  fait plus que 0,9, et chaque carte mordait sur sa voisine. Elle ne depasse plus son
  emplacement. Et comme PowerPoint passe un titre a la ligne mais ne coupe pas un mot,
  « Management » sortait de sa carte des deux cotes : le corps descend maintenant jusqu'a ce
  que le mot le plus long rentre, et le mot est coupe en dernier ressort.
- **Le bloc Budget d'une slide de squad tient enfin dans son cadre.** « Prevision » sortait
  par le bas et se lisait a moitie : la carte etait plus courte que son titre et ses trois
  lignes, ce qu'aucun test ne disait. Elle a desormais la hauteur qu'il lui faut, prise sur
  la frise qui en avait de reste, et un test mesure le texte contre le cadre plutot que de
  faire confiance a des coordonnees.
- **L'axe de la frise est decoupe par trimestre, dans les deux bandes a la fois.** La carte
  d'un trimestre prenait toute sa gouttiere a droite : elle etait plus courte que ses trois
  mois et Q1 s'arretait avant la fin de mars. Et la bande des mois etait d'un seul tenant
  sous des cartes separees, donc rien n'y disait ou un trimestre finissait : mars semblait
  deborder de Q1. Un trimestre et ses trois mois forment desormais **un bloc**, janvier,
  fevrier et mars ensemble sous Q1, et la meme gouttiere separe deux blocs en haut comme en
  bas. Tout ce qui se pose sur un mois (l'etoile d'un engagement, le trait d'une boite, la
  largeur d'une case) suit la meme grille, donc rien ne se decale. Un test mesure la coupure
  dans les deux bandes plutot que de faire confiance aux coordonnees.
- **Le bouton « Exporter la roadmap » quitte la page Reporting.** Il doublait le menu
  Exporter de la barre de page, sur la seule page qui sert a saisir et non a lire, et il
  n'offrait qu'un format et qu'une portee la ou le menu les offre tous. Les documents se
  prennent a un seul endroit.
- **La frise des exports : les engagements dans leur case de mois, les jalons dans des boites
  reliees a leur date.** Trois regles tiennent desormais la mise en page, et chacune repond a
  une facon dont les versions precedentes se sont defaites.

  **Un engagement tient dans la largeur d'une case de mois**, son titre passant a la ligne.
  Ecrit a cote de son etoile, il courait sur trois ou quatre mois: on ne savait plus a quelle
  colonne il repondait, et il fallait trois bandes superposees la ou une suffit. Deux
  engagements du meme mois se suivent dans la meme colonne, l'un sous l'autre.

  **Une boite de jalons ne sort jamais du trimestre de sa date**: elle peut commencer un mois
  plus tot pour y tenir, mais pas deborder sur le suivant, ou elle se lisait sous le mauvais.
  Les boites d'un meme trimestre **s'empilent sur une seule colonne**, larges de tout le
  trimestre; on n'en ouvre une deuxieme que lorsque la pile ne tient plus dans la hauteur, ce
  qui est rare, la frise ayant de la hauteur et peu de largeur. Seule la tete de chaque pile
  recoit son trait, les suivantes portant leur mois devant leur titre. Le corps du texte suit
  la charge, de onze points et demi a six et demi, plutot que de renoncer a une boite: un jalon
  ecrit petit se lit encore, un jalon absent ne dit plus rien. Une boite porte un titre (l'engagement que ses jalons tiennent, ou leur theme a
  defaut) et une seule date, ce qui est la condition pour qu'un trait suffise a dire quand ses
  jalons sont attendus.

  **Le trait remonte droit jusqu'au mois, en pointille et d'une encre claire**: il relie, il ne
  cloisonne pas. Pour passer, il longe le bord de la case du mois, qui est inseree de chaque
  cote pour lui laisser un couloir libre sur toute la hauteur de la bande. Les versions
  precedentes faisaient passer ces traits au milieu des titres, puis derriere eux, puis dans les
  couloirs libres entre eux, puis en coudes dans une gouttiere.

  **Chaque jalon porte une coche, a droite de son titre**, et elle dit ses trois etats par le
  dessin autant que par la couleur: pastille pleine et cochee quand il est livre, anneau avec
  un point au centre quand il avance (en cours, a risque, bloque), anneau vide quand il n'a pas
  commence. Deux anneaux identiques ne distinguaient pas ce qui avance de ce qui dort, et une
  couleur seule ne se lit pas une fois la slide projetee. Elle mesure un millimetre et demi de
  plus qu'avant: a deux millimetres elle passait pour absente. A gauche, elle decalait chaque
  titre de sa largeur, et un oeil qui descend une liste lit des titres alignes. Sa legende,
  au bas de la slide, passe en 9 pt et **ne revient plus a la ligne**: en 7 pt sur une largeur
  estimee trop courte, le libelle se coupait et sa seconde ligne tombait hors de la slide, ce
  qui donnait une frise sans legende sur les modeles dont la police est large.

  **Le moral tient en trois mots et un nuage**: « Team » au-dessus, « Mood » en dessous, le
  nuage a droite. Ce nuage est desormais **le meme dessin sur les deux supports**: son contour,
  ses yeux et ses trois bouches sont decrits une seule fois, l'ecran et le HTML les rendent en
  arcs SVG, la slide en polygones echantillonnes sur ces memes arcs. Le deck prenait jusqu'ici
  la forme « nuage » de PowerPoint, qui a ses propres bosses: le document montrait donc une
  autre icone que l'application, ce qu'un logo ne peut pas se permettre. Le niveau n'est plus ecrit a cote, il se lit sur le visage et sur la couleur,
  et l'ecrire revenait a le dire deux fois dans deux centimetres. Le nuage est desormais plein
  et non pastel: pose en haut d'une slide a cote d'un bandeau navy, une teinte claire cernee
  d'un filet fin disparaissait.

  Sept invariants sont tenus par des tests sur le jeu de donnees dense, sur les treize slides:
  aucun texte n'en recouvre un autre, aucun titre n'est coupe, aucune forme ne sort de la
  slide, aucun engagement ne deborde de sa case, aucun trait ne touche un engagement, deux
  engagements du meme mois sont empiles, et chaque jalon a sa coche. Le HTML suit le meme
  dessin; sa page s'elargit avec le nombre de boites, pour que le JPG les montre toutes.

### Removed
- **Objectifs de squad.** L'OTD est le seul engagement : la route `/api/objectives` et
  l'interrupteur `squad_content.objectives` disparaissent, la tuile « objectifs rouges »
  devient « OTD en retard ». Les pages `/print/*` sont aussi retirees.
- **In-app TLS termination, and with it the private key that lived in the database.** The
  app shipped two serving modes: plain HTTP on :8000 with the Gateway/ALB doing TLS, which
  is what every real deployment ran, and HTTPS on :8443 with a certificate an administrator
  generated or imported from Admin. The second one was the default in code and the path
  nobody used, and it cost: the unencrypted server key sat in the `tls` settings row, so it
  followed every `pg_dump` into the backups; the toggle could not apply itself, since the
  listener is bound at boot, which is where the "pending restart" banner and the
  `restart_pending` field came from; flipping it on a Gateway-fronted deployment moved the
  pod to 8443 in front of a Gateway still expecting 8000; and the cookie policy had to track
  a mode changeable from a web page. A load balancer does TLS better and one is already
  there. So the app now serves plain HTTP only, `proxy_headers` giving it the original
  scheme and host, and HTTP→HTTPS redirection stays where it always belonged.
  `TLS_ENABLED`, `HTTPS_PORT`, `APP_HTTPS_PORT`, the Admin toggle, self-signed generation,
  PEM/PFX import and the served-chain assembly are gone, along with `tls.py` and
  `tlsconfig.py`, replaced by `certinfo.py` (reading certificates) and `trustconfig.py` (the
  store). Migration `0028_trust_store` rewrites the settings row keeping only the
  authorities: **the certificate and its key are dropped, which is the point.** Export a
  certificate you only kept in the app before upgrading. See
  [ADR-0013](docs/adr/0013-tls-terminated-by-the-infrastructure.md).

- **142 dead translation keys, and a test so they do not come back.** 1165 keys, 1023 of them
  actually reachable: the rest were leftovers from an OTD screen, an older dashboard, a
  reporting and subscription UI and an export menu that had each been redesigned. Dead labels
  are not free. They get read as an inventory of what the product does, they get translated,
  and they bury the live ones. Removing them safely needed the reachability question answered
  properly, not guessed: a key counts as used when it is named anywhere in the source, or when
  a template literal can build it (`` t(`leaves.status.${s}`) ``). Both were resolved from the
  code, every candidate was cross-checked against every dynamic prefix, and the families that
  looked alive but were not (`brand`, `dash.filter.all` next to a live `dash.filter.all_f`)
  were confirmed one at a time. `i18n.usage.test.ts` now holds both directions: no key the code
  asks for may be missing, since `t()` falls back to printing the raw key on screen, and no key
  in the dictionary may be unreachable. It discovers the dynamic prefixes from the source
  rather than from a list, so a new family is protected without anyone remembering, and both
  halves were checked against a planted violation.

### Changed
- **Admin → HTTPS / Certificats becomes Admin → Autorités de certification**, and manages one
  thing: the authorities the app verifies its own outbound calls against (OIDC, SAML, SMTP,
  log export). That was always the half of the screen that had nothing to do with who
  terminates the inbound TLS, and importing an internal root is still what makes a privately
  issued IdP reachable without ever disabling verification. The API moves from
  `/api/admin/tls-config` to `/api/admin/trust-store`, the audit actions from `tls_config.*`
  to `trust_store.*`.

### Fixed
- **Cinq passes d'audit de la saisie et du reporting**, chacune corrigée et testée (voir
  [31](docs/31-coherence-saisie-et-reporting.md)) : le contributeur voit sa squad en écriture,
  rattache ses jalons et a ses liens ; un leader d'une squad d'une autre tribe la lit, la saisit
  et l'exporte, sans en régler la structure ; une clé d'API liée à une tribe ne voit plus les
  squads sans leader des autres tribes ; supprimer une squad ne supprime plus l'OTD du
  management posé sur elle ; les exports suivent l'année et la langue de l'écran et nomment
  co-leaders et contributeurs ; les envois automatiques suivent l'année de référence ; erreurs
  affichées au lieu d'être avalées ; « tribe », « Porteur », « Fil » partout ; textes d'aide,
  guide des menus et documentation remis à jour.
- **Ce qui se lit ou s'ecrit par identifiant reste dans la tribu de l'appelant.** Les
  listes filtraient par tribu, les routes d'un seul element non. Un compte non-admin sans
  tribu (cree sans, ou laisse par la suppression de sa tribu) etait traite comme un admin
  et voyait toutes les tribus : il ne voit plus rien. Les saisies figees d'une squad d'une
  autre tribu ne se lisent plus, un message du fil d'une autre tribu ne se supprime,
  n'epingle, ne commente ni ne se like plus, et un tribe leader ne modere que les messages
  de sa tribu (un message global reste a l'admin). Le fil envoie `can_delete` et `can_pin`
  par message, pour que l'ecran ne propose plus un bouton refuse. Un tribe leader ne
  retablit plus un compte revoque d'une autre tribu, ni un ancien administrateur.
- **Un `null` ou un nom vide envoye en modification renvoie 422, plus un 500.** Un seul
  garde-fou (`deps.update_data`) sert tous les PUT : `null` sur une colonne obligatoire,
  nom ou titre vide. Les schemas de creation refusent aussi un nom vide.
- **Les references sont verifiees avant la cle etrangere.** Initiative d'un objectif
  (existante et de la meme tribu), squad ou tribu d'une dependance de jalon, squad d'une
  boite de l'organigramme (de la meme tribu), tribu d'un compte ou d'une cle d'API,
  proprietaire d'un OTD de squad (un de ses leaders, a la creation comme a la
  modification). L'organigramme refuse aussi de placer une boite sous l'une de ses
  descendantes : la branche disparaissait.
- **Supprimer une squad ou une tribu n'echoue plus sur une cle etrangere.** Les jalons des
  autres squads gardent leur dependance, en texte libre au nom de la cible. Les abonnements
  a la squad partent avec elle. Une tribu se supprime une fois ses squads, initiatives et OTD
  partis ; ses messages du fil et ses cles d'API sont supprimes (sans tribu, ils seraient
  devenus globaux).
- **La remise a zero et la restauration des donnees sont atomiques.** Lancees par un admin
  autre que le compte de secours, elles finissaient en 500 apres avoir deja efface : un
  commit au milieu, puis une ligne d'audit vers le compte qu'elles venaient de supprimer.
- **Export PPTX du dashboard : la legende remonte**, avec une marge sous elle. L'entete
  et la frise remontent pour lui faire place, sans rien retirer a la hauteur des jalons.
- **Le squad leader arrive directement sur sa squad dans la saisie**, sans selecteur
  quand il n'en dirige qu'une.
- **L'avancement annuel ne compte que les trimestres qui ont des jalons.** Un trimestre sans
  rien de prevu comptait pour 0 : une squad dont tout le travail, termine, tenait en T1 et T2
  plafonnait a 50 % et ses objectifs passaient au rouge a l'automne.
- **Le reporting ne montre plus « les autres engagements de la tribu »**, qui repetait sous
  chaque squad des engagements qui ne la concernent pas.
- **Conges** : la case « precision obligatoire » d'un type est enfin enregistree, une
  absence deja decidee ne se decide plus (409), et l'alerte de chevauchement compte des
  personnes, pas des absences.
- **Divers** : la periode Steerco doit etre un mois `AAAA-MM` (422 sinon, au lieu d'un 500) ;
  enregistrer la config du rapport ne relance plus un envoi deja fait le jour meme ; les
  abonnements ne partent plus vers un compte revoque ; un admin arrete une simulation meme
  sur un compte en attente.
- **Ecrans** : les erreurs d'enregistrement s'affichent la ou l'on travaille (fenetres de
  jalon, de comite, d'OTD, de squad, d'equipe ; KPI, messages cles, moral, fil) au lieu
  d'etre avalees ou cachees derriere la fenetre. L'organigramme n'efface plus le nom de la
  personne d'une boite modifiee et une erreur n'y remplace plus toute la page. La saisie ne
  propose plus au tribe leader les jalons et messages cles que le serveur lui refuse. Un OTD
  sans proprietaire ne se rattache plus a une squad sans leader. Les membres peuvent publier
  dans le fil quand l'admin l'a ouvert a tous. Les jours d'abonnement ne s'affichent plus en
  cle brute, et l'envoi par courriel suit l'annee et la version choisies.
- **Deleting a user returned 500 for anyone who had ever logged in.** Nineteen columns
  reference `users.id`, every one with `NO ACTION`, and `DELETE /api/admin/users/{id}` detached
  none of them: the first audit row the person produced, which logging in writes, was enough to
  block the delete. So the right to erasure was not exercisable from the application, and
  docs/20 pointed at the very screen that failed. The policy was never in doubt, it was written
  in three places (the `AuditLog` model docstring, docs/20 section 5, and `prune_users.py`) and
  the endpoint was the only thing not applying it. New `app/userpurge.py` applies it: the
  person's own records go with them, deleted through the ORM so the declared cascades run, and
  every other reference is detached so somebody else's work and the audit trail survive. The
  detach set is derived from the schema, so a table added later needs no one to remember; a new
  **non-nullable** reference raises instead, because "is this personal data" is a decision.
  `prune_users.py` now uses the same code, where it previously covered two of the nineteen
  columns and would have failed on a user with a notification. Verified against PostgreSQL on
  accounts that really were blocked: the audit trail went from 562 rows to 563 (the deletion
  entry) with the person's rows anonymised rather than destroyed.
- **The test database did not enforce foreign keys, which is why nothing caught the above.**
  SQLite ignores them unless asked; production runs PostgreSQL, which does not. A
  `PRAGMA foreign_keys=ON` listener is now installed on the test engine. It broke no existing
  test, so the gap was purely in what the suite was able to see.
- **The end-to-end suite left a user behind on every run.** Its cleanup deleted the member it
  created but never asserted the result, so it had been silently receiving that same 500 since
  the suite was written. Unasserted cleanup is cleanup that does not happen: the delete is now
  asserted to return 204.

### Added
- **Four end-to-end tests for the two changes that only unit tests were holding.** The suite now
  runs 34. `admin-https.spec.ts` opens the HTTPS section on the compose stack, where the
  infrastructure terminates TLS, and asserts what the regression got wrong: the
  served-certificate panel is hidden and says why, while the trusted authorities are present
  with enabled controls. `language.spec.ts` asserts that a profile which has never chosen a
  language gets the instance default and stores nothing, then that a choice survives a reload.
  It is the one spec importing `test` from `@playwright/test` rather than from `./helpers`,
  because the shared fixture pins the language and here its absence is the case under test.

### Changed
- **The typography rule now covers the whole repository, with no allowlist.** It was scoped to
  "anything a user reads", and that boundary was the problem: it needed adjudicating on every
  edit and nobody did it, which is how the weekly report ended up shipping the middot as its
  separator. 185 em dashes and 153 middots are gone. The em dashes were mostly route
  docstrings, `GET /api/x` followed by a dash and a summary, now a colon; those are not
  internal prose, FastAPI publishes them as endpoint descriptions into Swagger UI and into the
  committed OpenAPI snapshot. The middots were list separators: 92 in the API reference (now
  semicolons, which a comma could not do without colliding with the commas already inside the
  items), plus ADR headers, deployment titles, the definition-of-done checklist and the
  CHANGELOG's own prose. `CLAUDE.md` names the two characters by code point and the guards
  write them as escapes, so the rule file and its tests pass their own rule and nothing needs
  exempting. `backend/tests/test_typography.py` is now a flat repository-wide scan, checked
  against a planted violation, with a second test asserting it really looks at something (an
  over-tight filter would leave it permanently green).

### Fixed
- **`leaves > overlap_alert` was the last feature flag with no effect on screen.** The
  calendar called `GET /api/leaves/overlaps` unconditionally and swallowed the refusal in a
  `.catch`. The behaviour was right, the banner never appeared, but it meant a request the app
  already knew would be refused on every month change, in the network panel and the access
  logs. The page now asks the module map first. And a new test asserts that **every** declared
  feature flag is enforced server-side, in one of the two legitimate shapes: `require_module`
  on the route when the feature owns endpoints, or `is_active` where it acts when it governs a
  field or a side effect. That is the guard that would have caught `feed > kinds`.
- **The instance's default language never reached the interface.** `default_lang` (Administration
  > Settings, French out of the box) drove the weekly report and the notification emails
  correctly, but never the SPA: `I18nProvider` wrote `trt_lang` from a mount effect, stamping
  `en` into localStorage before `/api/config` had answered, and `ConfigProvider` then read that
  stored value as "the viewer has chosen a language" and declined to override it. So a French
  instance greeted every new visitor in English while emailing them in French, and the setting
  did nothing. `trt_lang` is now written only when someone actually picks a language, which is
  what its presence was always meant to mean, and the "chosen or not" test lives in `i18n.tsx`
  beside the key it depends on (`storedLang`, `applyServerDefault`). The default is applied
  without being persisted, so changing it in Administration reaches everyone who has not chosen,
  not only first-time visitors. Four tests pin the four cases.
  The Playwright suite was relying on this bug: it names English labels and got English for
  free. It now pins the language itself, in the `test` fixture exported by `tests/helpers.ts`,
  before the first navigation, so it no longer depends on a setting an administrator may change.

### Added
- **The rendered documents are now tested, not just the code that builds them.** Coverage
  exposed something worse than the typography defect it was there to check: most separator
  sites in the weekly report were never executed by the suite, and the single-squad deck
  builder (`squad_page_slide`, 130 lines) was reached by nothing at all. The shared fixtures
  carry no budget, no deadlines, no dependencies and no key messages, and the budget is
  withheld unless a viewer is passed, so the richest half of the flagship deliverable shipped
  unexercised. `test_report_typography.py` fills a squad with all of it, renders all eight
  documents for a real viewer, and reads the output: the banned characters must be absent, and
  the replacements must still carry their information. `reportpptx.py` goes from 64.7% to
  95.9% covered, `report.py` from 81.5% to 87.1%, the suite from 77.3% to 80.1%, and the
  coverage ratchet moves 76 to 79.

### Fixed
- **The security documentation claimed a guard that does not exist.** docs/05 stated that all
  seven persona capabilities are enforced server-side by `require_capability`. Six are
  (`dashboard`, `roadmap`, `org`, `feed`, `reporting`, `leaves`); `mysquads` is navigation only.
  That is the right design, not a hole: the screen it opens drives `PUT /api/squads/{id}`,
  which also carries the budget toggle on the squad page and the Steerco toggle on the entry
  page, so gating that route on the capability would break unrelated features for a persona
  that merely has a menu entry hidden. The actions are guarded by role and ownership instead
  (`require_tribe_or_admin` on create and delete, tribe scope plus reserved structural fields
  on update). The claim is now precise in docs/05 and docs/01, and a test asserts which
  capabilities carry a guard, so the documentation cannot drift from the code again.
- `BACKUP_RETRY_SECONDS` was read by the backup sidecar but missing from `.env.example`, where
  its two siblings were documented.
- **One feed feature flag was a suggestion, and one setting did nothing at all.** Both found
  while auditing for the same defect class as the trusted-authority store: something that
  exists in the model and the API surface without being wired to an effect.
  `feed > kinds` hid the kind selector in the SPA but gated no route, unlike its three
  siblings (`reactions`, `replies`, `pin`), which each carry `require_module`. A client could
  still post an `incident` and still filter on it with the switch off, so an admin decision
  about the data was enforced only by the screen. The API now coerces the kind to `info` when
  the feature is off and ignores the `kind` filter, with two tests pinning both directions.
  `feed_kinds` in the general settings was worse: stored, validated, published on the
  unauthenticated `/api/config` and typed in the SPA, but read by nothing. The kinds are
  structural (a Pydantic `Literal`, a TS union, a translation key and a colour each), so it
  could not be made configurable by wiring alone and was removed rather than left as a promise.
- **CI carried two implementations of the i18n parity rule.** A 14-line inline node script
  duplicated `i18n.parity.test.ts`, which `npm test` already runs in the same job. The script
  is gone; the test is the single implementation, and it runs locally too.
- **The report and the PPTX shipped the one character the project bans.** `CLAUDE.md` forbids
  the em dash and the middot in anything a user reads, generated HTML and PPTX documents
  included, because they read as machine-written. The weekly report used the middot as its
  separator throughout: the squad headings, where it stood between the name and the progress
  percentage, the document header, budget lines, deadlines, dependencies, and the squad/tribe
  column of the dependency table. So did the
  PPTX export, the API-key label shown in the audit log, and the subject of every
  change-notification email. Each separator was replaced by what actually fits its sentence:
  parentheses for a supplementary figure (`Squad A (72%)`, `(Tribe)`), a comma inside a list of
  equal-weight items, a hyphen in deck titles where the other titles already used one, and
  `by`/`par <author>` in the email subject, where a name has to read as a name. Two guards keep
  it from coming back and run with the normal suites: `backend/tests/test_typography.py`
  inspects every non-docstring string literal under `backend/app`, so developer prose stays
  free, and `frontend/src/typography.test.ts` scans the frontend outside comment lines.
- **The trusted-authority store was locked behind an unrelated toggle, and did nothing for
  outbound calls anyway.** Connecting to an internal IdP over OIDC failed with
  `self signed certificate in certificate chain`, and the admin screen offered no way out:
  the whole CA section was rendered only when *the application terminates TLS itself*, so on
  the recommended deployment (infrastructure terminates TLS, `TLS_ENABLED=false`) an
  administrator was told to enable in-app TLS, which rebinds the listener from 8000 to 8443
  at the next restart, in front of a Gateway that expects 8000. Two unrelated concerns had
  been merged into one switch. Even after flipping it, the import would not have helped:
  imported authorities only ever fed the chain *served* to browsers, never the verification
  of the calls the app *makes*. The store is now managed in both serving modes, and it is
  merged with the public roots into an outbound trust bundle (`app/trust.py`) that every
  outbound call verifies against: OIDC discovery/JWKS/token exchange, SAML metadata, SMTP, the
  log export, and the SSO connectivity test, so a green test now means the login will really
  connect. `SSL_CERT_FILE` points at the same bundle as a net for anything whose client we do
  not construct. The public roots are always kept, and a bundle already supplied at deploy time
  is used as the base rather than replaced. Adding or removing an authority applies on the next
  outbound call, with no restart.
- **SAML metadata and SMTP were not verifying certificates at all.** The two workarounds that
  the missing trust store had made necessary: `parse_remote(..., validate_cert=False)` for the
  IdP metadata, and `starttls()` with no context, which makes smtplib fall back to
  `ssl._create_stdlib_context()` (`check_hostname=False`, `verify_mode=CERT_NONE`) and hand
  the SMTP credentials to whatever answered. Both now verify against the same store.
  **Behaviour change:** an internal SMTP relay or metadata URL with a privately issued
  certificate stops working until its authority is imported. That is the point, it was never
  verified before. There is deliberately no switch to turn verification off.
- **The deployment guide handed you a mutable image tag, and that breaks Alembic.** The GKE
  manifests pinned `teamfollowup:1.0`, a tag anyone naturally re-pushes on the next build.
  Kubernetes defaults `imagePullPolicy` to `IfNotPresent` for every tag but `:latest`, so a
  node that already cached it keeps serving the old image - and the symptom is not "the old
  version is running", it is the pod dying on
  `Can't locate revision identified by '0027_steerco_entries'`, because the database has been
  migrated past what that stale image contains. The manifests now use the version as an
  immutable tag, the build step says never to re-push one, and §11 gains the failure with the
  three commands that settle it (what the database believes, what the image carries, and which
  image is really running **by digest**, since the tag lies). It also says plainly not to
  reach for `alembic stamp`: stamping backwards leaves the tables that migration created in
  place but unrecorded, so the next deployment tries to create them again. The same warning is
  in the maintenance guide, where upgrades actually happen.

## 2.1 - Observability, end-to-end tests, and the promises that were not kept (2026-08-27)

> **One behaviour change to know about before upgrading.** "Message retention" now
> really deletes feed posts past its window, where it used to only hide them. An
> instance with a non-zero value starts deleting on the next scheduler tick. That is
> what the setting always claimed to do; pinned posts are exempt. See *Fixed*.

### Added
- **Observability: the app finally measures itself.** The only operational signals were the
  logs and the audit trail, which say what happened but never whether it is happening more
  than usual. New `/metrics` endpoint in the Prometheus format (`app/metrics.py`), fed by a
  pure-ASGI middleware placed outside everything else, so the latency it records is the one
  the client experienced. Exposed: traffic, error rate and latency **per route template**,
  in-flight requests, connection-pool saturation, weekly-scheduler health, login outcomes
  (success, failure, throttled) and the deployed version.
  The route label carries the template (`/api/squads/{squad_id}`) and never the real path;
  two tests lock that property down, because a mislabelled counter is the easiest way to
  take the monitoring down, weeks later and with no visible link to the offending commit.
  A scrape queries no database. The endpoint can be protected with `METRICS_TOKEN` (bearer)
  and switched off with `METRICS_ENABLED=false`; the app warns at boot when it is left open
  while `PUBLIC_BASE_URL` is set, that is, when this is clearly not somebody's laptop.
  New dependency: `prometheus-client`.
- **A ready-to-run observability stack** in [`ops/`](ops): the scrape config, **seven alert
  rules** each commented one by one (down, error rate, latency excluding exports, exports too
  slow, pool exhausted, scheduler wedged, login-failure spike), a pre-declared Grafana
  datasource, and a `docker-compose.observability.yml` kept separate from the product's own.
  One command and you have graphs.
- **[17 - Observabilité](docs/17-observabilite.md)**: what each metric measures, the
  cardinality rule and why it is not negotiable, the six PromQL queries worth knowing taken
  apart piece by piece, how to build the dashboard, what each alert means and what to do when
  it fires, how to protect `/metrics`, and the transposition to Kubernetes (`ServiceMonitor`)
  and to GKE (`PodMonitoring`).

### Added
- **[20 - Données personnelles et rétention](docs/20-donnees-personnelles-et-retention.md).**
  The application describes an organisation: people, their roles, and their **absences**. That
  is personal-data processing whether or not anyone called it that. The document lists what is
  stored and why, how long each kind is kept, who can see it, and the exact queries to answer
  an access request or an erasure request - including the decisions erasure actually requires:
  leaves and feed posts are deleted, but audit entries are **detached** (`user_id = NULL`)
  rather than destroyed, because the trail answers a separate legitimate interest and the
  schema was built nullable for exactly that. It also names the two things that deserve
  attention rather than burying them: `org_members` can describe someone who never opened the
  application, and the free-text leave reason is a field where somebody can write a medical
  reason.
- **[19 - Plan de reprise](docs/19-plan-de-reprise.md): the restore procedure, as executed.**
  The roadmap has wanted a DR runbook since the first audit. This one states the RPO and RTO
  the shipped configuration actually gives (24 h and about 15 minutes) and what to change to
  move them, and its procedure was **run** rather than imagined: a witness record created,
  backed up, deleted from the live database, and found again in a database restored from that
  backup. It also gives the drill that verifies a backup **without touching production** - the
  restore goes into a throwaway database beside the real one - and states the residual
  weaknesses plainly: the backups live on the same host as the database, they are not
  encrypted, and nothing alerts when several fail in a row.
- **`app/import_org.py` went from 0% to 83% covered** (`tests/test_import_org.py`, 30 tests).
  It was the largest hole the new coverage measurement named, and it is the module that parses
  a file an administrator uploads: columns read **by position**, booleans written as words in
  two languages, an import that promises to be safe to re-run against a populated environment.
  Every one of those is a promise the code made and nothing was checking. The tests now hold it
  to all of them, including the round trip nobody had tied together: the blank template the app
  hands out must be readable by the parser that receives it back. They immediately found the
  `Tribu` bug above.
- **End-to-end tests, in a browser, against the real deployment** (`e2e/`, twelve tests,
  [18](docs/18-tests-e2e.md)). They drive the Docker image serving the built SPA and its API in
  front of a real PostgreSQL, not `vite dev` with a stubbed backend, because the bugs that
  justify an end-to-end suite are the ones that only exist once the pieces are assembled: a
  route guard that lets a member open Administration (the API returns 403, but the screen was
  shown), a build shipping a stale chunk, a session cookie the browser refuses to send, a
  dependency upgrade that passes typecheck and build then breaks at runtime. That last one is
  not hypothetical: this suite was written right after the move to React 19 and Vite 8, and it
  is what confirmed the app actually works rather than merely compiles.
  Covered: the login screen and its refusal to say which half of the credentials was wrong,
  logout really invalidating the session server-side, the route guard on a URL typed by hand,
  a tribe created and deleted through the running app, the audit trail recording it and the
  filter finding it, pagination that neither repeats nor skips a row, and a member being
  refused Administration by the navigation, by the URL and by the API.
  A new CI job starts the stack with `docker compose up -d --build`, waits for `/api/health`
  and runs them, publishing the logs and the HTML report as artefacts when it fails.

### Security
- **The shipped defaults are now visible in the product, not only in a log line.** The startup
  guard has warned about a default `SECRET_KEY` or database password since the first hardening
  pass, and that warning is read once, by whoever happened to deploy, and never again.
  **Administration > Ops** now lists every default still in use with the consequence spelled
  out (a default `SECRET_KEY` means anyone can forge a session cookie), and adds three the
  guard never covered: the example break-glass password, a session cookie left unmarked while
  a public URL is configured, and an open `/metrics`. Severity is raised to **critical** when
  `PUBLIC_BASE_URL` is set, which is the honest signal that this is not somebody's laptop -
  a security notice that fires on every developer machine is one everybody learns to ignore.
  Nine tests in `tests/test_insecure_defaults.py`, including the one that matters: a properly
  configured deployment reports nothing at all.
- **`react-router-dom` was vulnerable to an open redirect leading to XSS**
  ([GHSA-jjmj-jmhj-qwj2](https://github.com/advisories/GHSA-jjmj-jmhj-qwj2), plus
  [GHSA-wrjc-x8rr-h8h6](https://github.com/advisories/GHSA-wrjc-x8rr-h8h6): a backslash in a
  `<Link>` target or a `useNavigate` call escaping the app's origin). The whole 6.x line is
  affected and the fix only exists in 7.x, so the router moved to 7.18.2. Nothing in the app
  had to change: it uses `BrowserRouter` / `Routes` / `Link` / `NavLink` / `Navigate` /
  `Outlet` / `useLocation` / `useNavigate` / `useParams` / `useSearchParams`, all unchanged in
  v7. `npm audit` now reports **0 vulnerabilities**, production and development alike.
  Dependabot had not opened a pull request for this one.

### Fixed
- **"Message retention" retained everything.** The setting, offered in Administration >
  Settings as *Message retention (days, 0 = keep all)*, only ever **hid** older posts from the
  listing endpoint. They stayed in the database and in every backup, forever. An administrator
  who set it to satisfy a retention policy had satisfied nothing, and had no way of knowing.
  The hourly purge now really deletes feed posts past the window, along with their replies and
  reactions, through the ORM so the declared cascade runs (the foreign keys have no
  `ON DELETE CASCADE`, so a bulk delete would have failed). **Pinned posts are exempt**:
  pinning is somebody deciding this one stays, which is also how the listing already treated
  them. The admin screen now says plainly that the messages are permanently deleted.
  **Behaviour change**: an instance that already has a non-zero value will start deleting on
  the next scheduler tick. That is what the setting always claimed to do. Eight regression
  tests in `tests/test_retention.py`, where the module had two.
- **The backup sidecar was leaving zero-byte files that counted as backups.** It wrote
  `pg_dump` straight into the final filename, so a failed dump left an empty
  `tribe_AAAAMMJJ_HHMMSS.sql` behind: indistinguishable from a real backup, counted by the
  rotation, and therefore **pushing genuine backups out of the retention window**. Five of them
  were sitting in a running instance. The dump now goes to a temporary file and is published
  only once `pg_dump` has exited 0, the file is non-empty, and it ends with the marker
  PostgreSQL writes at the end of a complete dump; rotation runs only after a success, and only
  over files that really are backups. The success line reports the size, so a glance at the log
  says whether the backup is real.
- **A failed dump skipped the whole day.** The loop slept the full interval after a failure, so
  the usual cause - the database still coming up after a restart, which fixes itself in
  seconds - cost 24 hours of backups, silently. It now retries after `BACKUP_RETRY_SECONDS`
  (5 minutes) and prints the `pg_dump` error.
- **A blank "Annee" cell silently discarded the whole tribe.** The Excel reader dropped any row
  whose **first** cell was empty, which is right for the sheets where the first column is the
  name, and wrong for the `Tribu` sheet where the first column is the year. An administrator
  who left the year blank, a cell the importer is documented to default, got
  `400 : le fichier ne contient pas de tribu` about a file that plainly contained one. The
  `Tribu` sheet is now keyed on the tribe name. And a missing name raises a sentence naming the
  column to fill instead of reaching the database and coming back as an `IntegrityError` on
  `tribes.name`. Found by writing the tests below, which is the whole argument for writing them.
- **The SMTP admin panel was French-only.** Six labels (host, port, username, password, sender
  address, sender name) were hard-coded French strings, so an administrator running the app in
  English read them in French. The CI parity check cannot catch this: it compares the FR and EN
  key sets, and a string that never became a key is in neither. Now translated. A scan of the
  whole frontend found no other case.
- **Every form control in Administration has an accessible name.** Screen-reader users heard
  nothing on most of them: the visible `<label>` was a sibling of its field, never associated
  with it, and the inline editors in the tables have no visible label at all (the column header
  plays that role, which a screen reader reading a single cell never sees). All of them now
  carry the label, taken from the same i18n key so the two can never drift apart. Partial fix,
  and recorded as such in [10](docs/10-tech-debt-and-risk-register.md): the other pages are
  untouched, and clicking a label still does not focus its field, which needs `htmlFor`/`id`.

### Changed
- **`report.py` split: 2440 lines down to 1400.** The four PowerPoint decks moved to
  `reportpptx.py` (890 lines of python-pptx machinery that reads nothing like the HTML
  templating beside it), and the eleven declarations both formats share moved to
  `reportcommon.py`. The dependency runs one way only, `reportpptx` importing `reportcommon`
  and never `report`, and `report` re-exports the deck renderers so no caller had to change.
  Same discipline as below: a seventeen-test surface smoke test was written and run green
  first, and it earned its place immediately by catching two things the plan had missed - the
  roadmap HTML also uses the month labels, and two tests patch the slide cap, which now has to
  be patched on the module that reads it rather than on a re-exported name. Verified further by
  fetching all eight export endpoints from the running container and checking each returns a
  real document.
- **`AdminPage.tsx` split: 3085 lines down to a 152-line shell.** It was one file holding the
  navigation, the permission logic and twenty-five panels covering everything from TLS
  certificates to leave types. The panels now live in `src/pages/admin/`, one module per
  navigation group (`organisation`, `imports`, `configuration`, `authentication`, `oversight`,
  plus `shared` for the two hooks more than one panel needs), and `AdminPage.tsx` keeps only
  what it is: the shell that resolves which tabs a role may open and mounts the active one.
  The refactor was done **after** building the net that catches it, not before: a new
  end-to-end test opens all eighteen sections and asserts each renders without an error banner,
  an empty panel or a console error. It was green before the move and green after, which is the
  only reason a mechanical 3000-line move is defensible. That test stays.
- **Every pending dependency update applied and verified**, closing the thirteen Dependabot
  pull requests that had piled up. Backend: authlib 1.4 to 1.7.2, google-auth 2.38 to 2.56.3,
  PyJWT 2.10.1 to 2.13.0, argon2-cffi 23.1 to 25.1, psycopg2-binary 2.9.12. Frontend: React 18
  to 19.2, react-router-dom 7.18.2 (see above), and a coordinated build-toolchain upgrade -
  vite 5 to 8, vitest 2 to 4 and `@vitejs/plugin-react` 4 to 6 **have to move together**,
  which is exactly why the three separate pull requests could not be merged one by one. Also
  jsdom 25 to 30, `@types/node` 22 to 26, and the GitHub Actions to checkout v7 / setup-node v7
  / setup-python v7.
  React 19 removed the global `JSX` namespace from `@types/react`; three files now import the
  type from the module instead. Two consequences worth knowing: the initial bundle grew from
  317 to 382 KB (117 KB gzipped) between React 19 and router 7, and the production build got
  about three times faster.
  New guard: `tests/test_oidc_client.py` pins the Authlib surface the login actually calls.
  The real OIDC exchange is covered by the Kubernetes bench, which needs a cluster; a rename
  in a future Authlib release would otherwise go unnoticed until somebody clicks "Sign in".
- **Coverage is measured and enforced.** `pytest-cov` with a `fail_under` floor in
  `backend/.coveragerc`, run by the CI backend job. The floor is deliberately a **ratchet**
  set just under what the suite actually reaches (74% of `app/`), not an aspiration: a floor
  above reality fails the build on day one and gets deleted by the first person in a hurry.
  Entry points and one-shot data loaders are excluded, because counting code that is
  exercised by running the app rather than by tests lets real gaps hide behind a comfortable
  percentage. Coverage stays out of `addopts` so a local `pytest` does not pay for it.
  The measurement immediately named the largest genuine hole: `app/import_org.py`, 188
  statements at 0%, which parses an administrator-supplied Excel file. Recorded in
  [08](docs/08-testing-strategy.md). No frontend gate: with eleven unit tests the floor would
  sit at a number that protects nothing, and the real gap there is end-to-end coverage.
- **The audit log is paginated and filterable, and says who acted.** The screen rendered "the
  last 200 entries", which on an instance that has been running for a year answers no question
  at all: what an administrator needs is *who disabled this account* or *what happened on the
  12th*. `GET /api/audit-log` now takes `limit` / `offset` and filters on action (substring,
  case-insensitive), entity, acting user and a date range, and returns
  `{items, total, limit, offset}` - `total` counting the filtered set, so the screen can say
  how much it is not showing. The acting user is resolved server-side into `user_email` /
  `user_name` instead of the bare numeric id the table used to print; it stays null when the
  account has since been deleted, which the nullable foreign key allows on purpose. The admin
  screen gained the matching filter bar, a page size and pagination, with the action box
  debounced so typing does not fire a request per keystroke. **Breaking for any direct API
  consumer**: the response is now an object, not a bare list. Ten regression tests in
  `tests/test_audit_api.py`, where there were none.
- **Doc 16 now teaches the bench instead of listing it.** It assumed minikube, kubectl,
  OpenSSL and Docker were already installed, the scripts already understood, and the purpose
  of each command guessable. Rewritten so nothing is magic: why the bench exists at all (in
  production the app never speaks TLS, so testing SSO on `localhost:8000` proves nothing),
  installation of all five tools per operating system with the command that proves it worked,
  an inventory of the folder before any command is run, `make-pki.sh` explained flag by flag
  so it can be replayed by hand, what `run-tests.py` actually does in seven steps (it was not
  obvious at all that the driver configures the SSO itself through the admin API and resets it
  afterwards), the non-obvious parts of the manifests with the reason each is there, and a
  diagnosis section. The negative control is now three clicks in the admin screen instead of
  an opaque script.

## 2.0 - SSO driven by one public URL, single-port container (2026-08-27)

### Added
- **The Kubernetes/Keycloak bench is now part of the repository** (`bench/k8s-sso/`) with a
  step-by-step tutorial, [16 - Banc Kubernetes de bout en bout](docs/16-banc-kubernetes-sso.md).
  Four manifests, the Keycloak realm, the 18-check driver (`run-tests.py`) and an optional
  access-history seeder reproduce, on any machine, the exact chain the SSO work was validated
  against: app on a single plain-HTTP port behind an Envoy gateway that terminates TLS with an
  internal CA, two public names on one certificate, then a full OIDC login and a full SAML login
  against a real IdP. `make-pki.sh` generates the throwaway PKI, which stays gitignored. The
  app deployment is deliberately the one prescribed by §6.9 of the deployment guide, so running
  the bench also tests the documentation.
- **`backend/scripts/dump_openapi.py`** writes `docs/openapi.json` from the app's routes without
  starting a server, and `--check` fails when the committed snapshot is stale. The CI **Backend**
  job now runs that check on every push, so an unintended contract change surfaces in the pull
  request. The snapshot was already two endpoints behind (`/api/admin/auth-config/test` and
  `/api/access-requests/history`); it is now regenerated and accurate (140 paths). Closes TD-API-1.
- **"Test the connection to the IdP" button**, one per protocol, in Administration →
  Authentification (`POST /api/admin/auth-config/test`, `app/ssotest.py`). Returns an
  ordered list of checks so a failure names the field to fix rather than reporting a
  bare connection error: OIDC discovery, issuer consistency, endpoints, signing keys,
  PKCE, and the client credentials; for SAML, metadata retrieval, IdP entity ID and
  SSO endpoint, signing-certificate expiry, and the SP settings assembled and
  validated by python3-saml exactly as the login path does. It probes what is on
  screen, saved or not, so a change can be checked before it is committed, and it
  signs nobody in. Verified against a live Keycloak, including the failure paths
  (wrong secret, wrong client id, unreachable issuer, unreadable metadata).
- **Access history.** The review screen now shows what has already been handled, not
  only the pending queue (`GET /api/access-requests/history`): SSO arrivals and the
  approve/deny decisions taken on them, newest first, with who decided and where the
  person was placed. Read from the audit trail, the only place recording the author
  of a decision. Gatekeepers see everything; a squad leader sees their own decisions.
- **Milestone-dependency deck (PPTX/HTML).** New export listing every jalon that
  depends on another team, grouped by the entity it waits on. Each line shows the
  jalon, its source squad and tribe, the quarter, the owner and the status. By default
  it keeps only **cross-tribe** dependencies (`mode=cross_tribe`, the real
  coordination points); `mode=all` includes same-tribe and free-text actors. The
  table paginates across slides so no dependency is ever dropped. Available from
  the Export menu ("Dépendances") and via `GET /api/reports/dependencies.pptx`
  (and `.html`), scoped like the other exports (`tribe_id` / `squad_ids` / `year`).

### Changed
- **Version 2.0.0, and the first tagged release.** The project documented its own release
  procedure (bump `backend/app/main.py`, tag `vX.Y.Z`, build the image under that tag,
  `docs/13`) but had never applied it: the version stayed at `1.0.0` while this section grew,
  and the repository had no tag at all, so nothing linked a running container back to a
  commit. The major number reflects the breaking changes below (single-port container, the
  `:8080` redirect listener and `PUT /api/admin/tls-config` removed). `app/ops.py`'s
  `APP_VERSION` default, shown in Admin > Ops, follows, and `docs/openapi.json` was
  regenerated so the published contract announces the same version.
- **One name for the application: TeamFollowUP.** Three coexisted - "Tribe Run Tracker" in the
  README and `package.json`, "Tribe Cockpit" in the backend default `app_name`, the i18n `brand`
  key, the SPA `<title>`, the SMTP sender, the print header, the generated certificates and most
  of the documentation, and "TeamFollowUP" in the repository and the deployment guide. Everything
  now says TeamFollowUP. Existing instances are unaffected: `app_name` is an `AppSetting`, so only
  fresh installs pick up the new default.
- **Documentation figures refreshed against the code**: 289 backend tests over 32 modules (the
  testing strategy still claimed 131 over 13), 11 frontend tests, FR/EN parity on 1132 keys (not
  540), ~17k/~15k lines back/front. The deployment guide's opening summary still said the pod
  "serves HTTPS on :8443, its only port", contradicting §6.9 since the single-port change; it now
  states the port is chosen by `TLS_ENABLED`.
- **SSO configuration is now driven by one public URL.** The OIDC redirect URI and
  the SAML SP entity ID / ACS URL are no longer three absolute URLs to keep in sync
  by hand: they are derived from the app's **public base URL** plus a fixed path
  (`authconfig.derive_sso_urls`). The base URL comes from the new **URL publique**
  field in Administration → Authentification, else `PUBLIC_BASE_URL`, else the
  incoming request (`X-Forwarded-Proto` / `X-Forwarded-Host` are honoured), so a
  local run and any single-hostname deployment need no SSO URL configuration at all.
  Administration → Authentification displays the three resolved URLs ready to copy
  into the IdP; per-URL pinning moved under "Avancé". A pinned URL that merely
  restates the derivation is stored empty, so it keeps following the public URL
  instead of freezing a hostname. `OIDC_REDIRECT_URI`, `SAML_SP_ENTITY_ID` and
  `SAML_ACS_URL` now default to empty (they were `https://localhost:8443/…`, which
  leaked into every fresh install and every `.env` copied from the example).
- **SAML strict-mode validation uses the public URL.** `saml._prepare_request` now
  rebuilds the request from the effective base URL, so the assertion `Destination`
  check compares against the address the browser used and not the pod's internal
  one when a proxy terminates TLS.
- **Documentation and samples realigned on the plain-HTTP model.** `README`, `docs/02`,
  `docs/04`, `docs/06`, `docs/07`, `docs/12`, `docs/13`, `docs/14`, both `.env.example`
  files and `e2e_test.py` referred to `https://localhost:8443` as *the* address; they
  now describe the compose default (plain HTTP `:8000`, TLS terminated upstream) with
  `TLS_ENABLED=true` documented as the standalone alternative. The shipped `.env` also
  had `COOKIE_SECURE=true` against a plain-HTTP listener, which prevents the session
  cookie from being sent at all.

### Fixed
- **`e2e_test.py` asserted the shipped application name.** The check read
  `app_name == "Tribe Cockpit"`, so it broke on the rename and, more importantly, on any
  instance whose administrator had renamed the app, which the setting exists for. It now
  asserts the public config serves a name at all.
- **`LOG_FORMAT` and `LOG_LEVEL` were undocumented**, in neither `.env.example` nor the
  deployment guide's variable table, although `LOG_FORMAT=json` is what makes the logs
  parseable by GCP Cloud Logging and the manifests already set it. Both are now in the two
  `.env.example` files and in the guide's variable table, and `LOG_LEVEL` is passed through
  `docker-compose.yml` like every other knob (only `LOG_FORMAT` was).
- **Saving the auth page froze `PUBLIC_BASE_URL` into the database.** Every save
  of Admin → Authentication persisted the whole config, environment-derived values
  included, so the deployment's `PUBLIC_BASE_URL` became a stored override. After
  any single save, changing it in the manifest or `.env` had no effect and every
  SSO callback URL kept pointing at the previous hostname. The value is now
  persisted only when it actually differs from the environment, so the env var
  stays authoritative until an administrator really types something else. Found
  by moving a running Kubernetes bench from one hostname to another; regression
  tests in `tests/test_authconfig_urls.py`.
- **SAML login was impossible against any IdP that advertises a NameIDFormat**
  (Keycloak, PingFederate). `OneLogin_Saml2_IdPMetadataParser` returns an `sp`
  hint and a `security` block alongside `idp`, and `saml.build_settings` merged
  the whole thing with a flat `dict.update`, replacing our SP section with the
  one-key hint. python3-saml then rejected the settings with
  `sp_entityId_not_found,sp_acs_not_found` and every SAML endpoint answered 500.
  The merge now preserves the values we set and treats the parsed ones as
  suggestions. An IdP asking for signed AuthnRequests is honoured only when an SP
  key pair is configured, instead of making the settings unbuildable. Found by
  driving a real Keycloak from a Kubernetes bench; regression tests in
  `tests/test_saml_settings.py`.
- **Dead setting removed: `PROGRESS_RETENTION_DAYS`.** It referred to the
  `progress_updates` table dropped in migration 0017 and had no effect; removed
  from `config.py`, compose and the `.env` examples. Docs (02/03/07/08/10/11)
  no longer reference `progress.py` / `progress_updates`, and the data-model
  reference now covers all 27 tables (initiatives, OTD, budgets, key messages,
  committees, report baselines, API keys).
- **Dashboard PPTX export no longer silently drops squads.** Multi-squad decks
  were capped at 40 detail slides, so a large selection (e.g. a full org of 130+
  squads) lost every squad past the 40th - the deck came back missing squads like
  "Catalog 12" with no error. The cap is raised well above any realistic squad
  count, and if it is ever exceeded the deck ends with a visible "+N autres
  squads" notice instead of dropping them without a trace. Covered by new
  regression tests plus a randomized loop-mode fuzz harness
  (`backend/tests/fuzz_export_loop.py`).

### Security
- **OTD owner assignment is validated against the tribe (cross-tribe disclosure fix).**
  `POST/PUT /api/otds` accepted an arbitrary `owner_user_id`; a tribe leader could
  assign a squad leader of **another tribe**, who would then see that tribe's OTD
  (title, committed date, budget ref, milestones) through the owner-based
  visibility rule. The owner is now required to be a **squad leader of the OTD's
  own tribe** (`otds._validate_owner`, fail-closed 400 otherwise). Regression test
  in `tests/test_otds.py`.
- **Security review (this branch): no other exploitable issue found.** The keyless
  GCP auth (ADC/WIF/impersonation) keeps TLS verification on (httpx default), the
  `assert_leads_squad` guard is fail-closed, and export responses build their
  `Content-Disposition` filename from integers only. The WIF `external_account`
  config can point its `credential_source` at an admin-chosen URL/file, but that
  endpoint is `require_admin` (same trust level that already controls
  `universe_domain`/`syslog_host`), and executable sources stay disabled unless
  `GOOGLE_EXTERNAL_ACCOUNT_ALLOW_EXECUTABLES=1` - no lower-privilege attack path.
- **Keyless GCP authentication for audit-log export (GCS / BigQuery).** The export
  no longer assumes a service-account **JSON key** (a long-lived secret Google
  ranks last and recommends disabling org-wide). A new **auth method** selector in
  **Admin → Logs** offers, keyless-first: **`adc`** (attached service account /
  Workload Identity for GKE - the new default, no secret stored), **`wif`**
  (Workload Identity Federation via an `external_account` config file, for off-GCP
  workloads), **`impersonation`** (base ADC + IAM `generateAccessToken`), and
  **`key`** (the legacy JSON key, kept behind an in-UI warning). Token acquisition
  goes through `google-auth`; the data-plane calls stay on httpx via a small
  transport adapter, so no `requests` dependency is added. A sovereign GCP universe is
  honoured for the STS/IAM endpoints too. Existing key users are unaffected (their
  method stays `key`). New dependency: `google-auth`. See
  [ADR-0012](docs/adr/0012-gcp-auth-keyless.md); infra binding in the deployment
  guide §6.10.a.

### Breaking changes
- **Single-port container, no HTTP→HTTPS redirect listener.** The plain-HTTP :8080
  listener (301 → HTTPS) is removed, along with its admin toggle ("Rediriger HTTP
  vers HTTPS"), the `PUT /api/admin/tls-config` endpoint and the
  `PUBLIC_HTTPS_PORT` variable. Redirection is now exclusively an infrastructure
  concern (e.g. the GKE Gateway API redirect route, `docs/12` §6.9.2); nothing may
  target :8080 anymore.

  The container binds exactly one port, chosen by `TLS_ENABLED`: plain **HTTP
  :8000** (`false`, the recommended model, what compose and the manifests set,
  variables `HTTP_PORT` / `APP_HTTP_PORT`) or **HTTPS :8443** (`true`, the app
  terminating TLS itself, variable `APP_HTTPS_PORT`). Match K8s `containerPort`,
  probe `scheme` and Service `targetPort` to the mode you run (`docs/12` §6.9/§6.10).

## 1.0 - V1 (production-ready)

First delivered version. Built on the initial tribe-steering tool, with the
following additions and a finalization pass.

### Squad content
- **Products & hardware** per squad: one or more product names, plus optional
  hardware names, set on squad **create/edit** (tribe leader / admin, and the
  squad leader for their own squad). Shown at the top of the squad page with the
  squad leader.
- **OTD** - the squad's committed annual objectives are surfaced at the top of the
  squad page (label "OTD"), above the detailed roadmap.
- **Key messages** - curated success / alert / risk notes per squad, timestamped
  (date & time), shown below the roadmap.
- **Governance / comitologie** - optional section (module `committees`, off by
  default) where the squad leader declares the squad's recurring committees
  (name, objective, frequency, day, time, duration, participants, active flag),
  shown as a clean table with a modal editor. Standing (not year-scoped); on the
  squad page and readable by the tribe leader for oversight. Admin toggles it
  from *Services*.
- **Budget tracking** - the tribe leader sets the **total** envelope; the squad
  leader reports **spent** (to date) and **forecast** (projected landing) + a
  comment. Status is derived from forecast (else spent) vs total:
  **on track** (< 90%), **at risk** (90-100%), **over** (> 100%, with overrun
  amount & %). **Visible only** to the admin, the tribe leader, and the squad's
  own leader (enforced server-side; a squad leader never sees another squad's
  budget, and cannot change the total).

### Exports
- Single-squad **HTML export** rendered with the application's own stylesheet and
  component markup, mirroring the squad page exactly (Initiatives → OTD →
  Roadmap → Key messages → Budget), without the global report scaffolding.
- Single-squad **PPTX export** restyled to match (navy header, white rounded
  cards, RAG badges, progress bars), same section order. Budget figures are
  gated to authorized viewers in both formats.

### Administration
- **Redesigned admin navigation**: a grouped left sidebar (Organisation,
  Configuration, Authentification & Email, Modération & Journaux) replacing the
  flat tab bar. Sober, text-only, role-aware (empty groups hidden).

### Security / Transport (HTTPS)
- **Native HTTPS** - the app now terminates TLS itself: HTTPS on **:8443** and an
  HTTP **:8080** listener that 301-redirects to HTTPS (`app/server.py`). No reverse
  proxy required to be secure.
- **Self-signed by default** - a certificate is generated on first boot so the site
  is HTTPS out of the box.
- **Certificate management UI** (Administration → *HTTPS / Certificats*, admin-only):
  import **PEM + key** or **PFX/PKCS#12**, manage **root & intermediate CAs**,
  regenerate self-signed (CN/SAN), toggle HTTP→HTTPS redirect. Changes apply
  **hot** (live `SSLContext` reload) without restarting the container. The DB is the
  source of truth (`AppSetting` key `tls`); the private key is never exposed and all
  changes are audited. Compose now defaults `COOKIE_SECURE=true`.

### Data & operations
- Example organization loaded (Cloud Platform Tribe + product/transverse squads
  with products & hardware). One-shot scripts under `backend/scripts/`
  (`seed_real_org.py`, `prune_users.py`).
- Static `index.html` is served with `Cache-Control: no-cache` so a new build is
  always picked up (no stale SPA after deploy).

### Docs & housekeeping
- New **[Deployment Guide](docs/12-deployment-guide.md)** (VMware, GCP, Sovereign cloud,
  AWS, Azure).
- Untracked compiled artifacts (`__pycache__`/`*.pyc`), removed Office temp lock
  files, hardened `.gitignore`, organized one-shot scripts.

### Migrations
- `0013` squad budget + key messages, `0014` budget forecast,
  `0015` squad products & hardware.
