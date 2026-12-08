# 27 - Le parcours de reporting, et les trois listes du tableau de bord

> **Mise a jour 5.0.0 ([41](41-refonte-initiatives-jalons-otd.md), ADR 0026).** La saisie
> n'a plus d'etape OTD ni d'etape Avancement : l'OTD est confidentiel et vit dans son propre
> menu, le commentaire de trimestre est retire. Chaque jalon choisit son initiative (ou la
> cree a la volee) dans sa fenetre, avec un mois facultatif. Le theme d'un jalon et les
> objectifs de squad n'existent plus. Quiconque dirige une squad (meme un tribe leader) en
> fait le reporting, avec ses co-leaders et ses contributeurs. Les passages ci-dessous qui
> parlent d'objectifs annuels, de portee squad ou d'etape OTD decrivent l'etat d'avant et
> sont gardes pour l'historique des decisions.

## 1. Le reporting devient ce qu'il est : un parcours

**Ce que l'ecran disait et ce qu'il faisait ne coincidaient pas.** En tete, une
bande decorative annoncait six temps. En dessous, huit cartes empilees sur une
page qui defile : sans ordre visible, sans indication de ce qui restait a faire,
et sans rapport avec les six temps annonces. Le mode d'emploi decrivait une
demarche que l'ecran ne proposait pas.

La bande devient donc la navigation. C'est le changement, et il tient en une
phrase : **un mode d'emploi qui ne fait pas avancer se lit une fois puis se
saute ; celui-ci est le chemin lui-meme.**

- **Une etape a la fois.** On voit ce qu'on remplit, on sait laquelle c'est, et
  la barre dit ce qui est deja renseigne (✓), ce qui reste, et ce qui est
  facultatif.
- **Numerotee, et flechee.** Chaque etape porte son rang dans une pastille, qui
  devient un ✓ quand elle est remplie, et un chevron separe deux etapes. Des
  cartes posees cote a cote se lisent comme un menu, ou l'on choisit ; une suite
  numerotee et flechee se lit comme un parcours, ou l'on avance. Le rang est
  repete en tete du panneau, pour qu'on puisse dire ou l'on est sans remonter les
  yeux. La pastille portait jusque la une icone par etape, mais deux etapes
  partageaient la meme et aucune ne nommait la sienne : un rang, lui, dit
  quelque chose.
- **Rien n'est bloquant.** Un etat n'est pas une condition de passage : on peut
  sauter une etape, on veut seulement qu'elle le dise. Une squad a le droit de
  n'avoir ni KPI ni action de comite.
- **Les etapes sont construites a partir des services actifs.** Une installation
  sans KPI ni steerco n'affiche pas d'etape vide : une etape qu'on traverse sans
  rien faire apprend a traverser les etapes. C'est pour la meme raison que les
  actions de comite n'en sont pas une : elles se decident en comite et se
  relisent entre deux, pas au rythme du reporting. Elles vivent sur la page de la
  squad, a cote des messages cles et de la comitologie, qui sont le meme sujet.

- **La couleur y dit un etat, pas une etape.** Chaque etape a d'abord eu sa
  teinte, six couleurs en rang dont un violet etranger a la charte. Elles ne
  disaient rien : le moral n'est pas orange et l'envoi n'est pas rouge. L'icone
  est donc monochrome, encre pour l'etape courante, verte pour ce qui est
  renseigne, grise pour le reste. Quand tout est colore, le rouge d'un jalon
  bloque ne se voit plus.
- **Le passage en parcours n'avait rien retire.** C'etaient les memes panneaux,
  dans le meme ordre, avec les memes droits, et seul l'empilement disparaissait.
  Trois d'entre eux en sont partis depuis, pour la raison dite plus bas : une
  etape ou l'on ne peut rien faire n'est pas une etape.

### Une etape ou l'on ne peut rien faire n'est pas une etape

Trois etapes ouvraient sur quelque chose que leur lecteur ne pouvait pas ecrire.

**Les engagements OTD, les initiatives et les objectifs annuels** formaient la
premiere etape du parcours, trois cartes empilees sous un seul titre. Or ces trois
objets se fixent par un tribe leader ou un admin, et **un tribe leader n'a pas
acces a l'ecran de saisie** : la capacite `reporting` n'est pas dans ses droits par
defaut. Le parcours s'ouvrait donc, pour son lecteur reel qui est le squad leader,
sur trois panneaux en lecture seule.

Ils ne sont pas perdus, ils sont rendus a l'ecran ou l'on peut agir : « Mes
squads » pour les ecrire, la page de la squad pour les lire, ou le squad leader
les voit deja avec le reste de ce qui decrit son equipe.

### Et l'etape des engagements est revenue, puis repartie (5.0.0)

*Historique (3.0.0 a 4.x). En 5.0.0, l'etape OTD a quitte la saisie : l'OTD porte
sur un seul jalon, il est pose par le tribe leader et il est confidentiel, donc il
ne se lit que dans le menu OTD ([36](36-statut-des-otd.md)). Il n'y a plus de
portee squad, plus de rattachement d'un jalon a un OTD depuis la saisie, et plus
de ligne « engagement pris par la squad » dans la liste de controle.*

La regle n'a pas change, c'est l'objet qui a change. Quand l'etape est partie,
un engagement se fixait uniquement par le tribe leader : son lecteur n'y pouvait
rien, donc elle n'avait pas lieu d'etre. Depuis, l'engagement a **deux portees**
(voir [ADR-0015](adr/0015-otd-has-two-scopes.md)), et celle de la squad est prise
par son leader, comme ses jalons. C'est une declaration, donc de la saisie, et
elle se prend au moment ou l'on remplit son cycle.

L'etape **OTD** ouvre la saisie, avant les jalons (3.0.0) : on pose d'abord ce a
quoi la squad s'engage, puis les jalons, qui s'y rattachent dans leur propre
fenetre par deux listes deroulantes (OTD management, OTD de la squad). Elle
montre deux choses, dans cet ordre :

1. **ce que le management attend de cette squad**, en lecture ;
2. **les engagements de la squad**, que son leader ecrit, date et raccroche a ses
   jalons.

Un troisieme bloc, **les autres engagements de la tribe** replies et en lecture, a
ete retire : il montrait dans la saisie d'une squad des engagements qui ne la
concernent pas, ce qui brouillait l'etape. Il repondait pourtant a un piege, qui
reste vrai et que l'API couvre toujours. Un engagement management n'etait
visible d'un squad leader que s'il lui etait assigne nommement, ou si un de ses
jalons y etait deja rattache. Or **seul le tribe leader rattache un jalon** :
l'engagement pose sur une squad restait donc invisible a celui qui devait le
tenir tant qu'un autre n'avait pas agi, et rien ne le lui signalait. Un
engagement qu'on ignore ne peut pas etre tenu, ni conteste. Un squad leader lit
maintenant **tous les engagements management de sa tribe**, sans en ecrire aucun ;
la frontiere reste la tribe.

La liste de controle de l'envoi gagne une ligne, « au moins un engagement pris
par la squad », **non bloquante** comme les autres : une squad a le droit de
n'avoir pris aucun engagement propre. Elle compte la seule portee squad, parce
qu'un engagement pose par le management n'est pas un engagement qu'on a pris
(`SquadDetail.otd_count`).

**Un co-leader dirige aussi.** Le serveur le sait depuis toujours
(`deps.leads_this_squad` compte le leader nomme et ses co-leaders), l'ecran ne
lisait que `leader_user_id` : un co-leader avait tous les droits d'ecriture a
l'API et aucun bouton pour les exercer, sur les jalons, les messages cles et
l'engagement de sa squad. `perms.leadsSquad` et `perms.canEditSquad` passent
desormais par la meme regle que le serveur.

**Les deplacer a montre un trou.** Le test de parite entre l'API et l'interface
(`test_api_ui_parity.py`) a refuse le changement : plus aucun ecran n'appelait
`POST /api/objectives`. L'editeur des OTD de l'annee n'existait donc **que** dans
l'ecran de saisie, reserve la aux tribe leaders et aux admins, alors qu'un tribe
leader n'y entre pas : en pratique, seul un admin pouvait creer un OTD, depuis un
ecran cense servir a autre chose. L'editeur est desormais dans « Mes squads », a
l'etape Options, avec les autres choses que la squad suit, ou l'intitule de
l'ecran promettait deja de les porter (« les OTD, definis par vous, le tribe
leader »). Pas a l'etape OTD malgre leur nom : celle-ci montre ce que la frise
exportee montre, et l'objectif annuel n'y figure pas. Il compte ailleurs, dans le
chiffre « objectifs rouges » de la page de synthese.

**Le Steerco** ne regardait que le module global. Une squad qui ne contribue a
aucune plateforme traversait quand meme l'etape, pour y lire « demandez a votre
tribe leader ». Elle ne s'affiche plus que si la squad alimente une plateforme
dont le steerco est actif. Le drapeau qui porte cette reponse existait deja
(`Squad.steerco_enabled`) mais comptait toute plateforme, y compris celles dont le
steerco est coupe : il compte desormais celles ou il y a reellement quelque chose
a saisir.

**Ce qui reste** est ce que le squad leader ecrit lui-meme : les jalons (avec, pour
un trimestre sans jalon, la case « non concerne »), ses KPI s'il en a, les
messages cles, le moral, le budget quand il est suivi, puis l'envoi. Une etape en moins n'est pas une information en moins : c'est un ecran de
moins a traverser pour trouver celui qui attend quelque chose de vous.

### Deux regles qui n'en etaient pas

En passant la saisie au crible, deux choses affirmaient un comportement que
l'application n'avait pas.

**`canSeeSaisie`**, dans `frontend/src/perms.ts`, disait « la saisie est pour les
admins et les squad leaders » et son propre test le jurait. Elle n'etait appelee
par aucun ecran : la vraie porte est la capacite `reporting` d'un persona, reglable
dans l'administration. Une regle testee que l'application n'applique pas donne une
fausse assurance, et un admin qui coche `reporting` pour les tribe leaders la
contredit sans que rien ne bronche. Elle a disparu, et la regle est desormais
verifiee la ou elle decide (`backend/tests/test_personas.py`).

**Le champ « Objectif » du formulaire d'un jalon** posait `objective_id`, que plus
rien ne lisait depuis qu'un jalon designe son initiative directement. Il a disparu,
et la table des objectifs avec lui en 5.0.0.

### La fenetre d'un jalon (5.0.0)

- **L'initiative est obligatoire.** La liste propose les initiatives de la tribe
  pour l'annee du jalon, sous la forme « TAG : titre ». Sa derniere entree ouvre un
  petit formulaire (tag, titre, description) : l'initiative est creee sur place
  et choisie. Toute personne qui fait le reporting d'une squad de la tribe peut le
  faire. Un tag deja pris dans la tribe et l'annee (sans tenir compte de la casse
  ni des accents) est refuse, et le formulaire le dit. Le titre et l'initiative
  sont requis pour enregistrer.
- **Le trimestre est obligatoire, le mois facultatif.** Le mois se choisit parmi
  les trois du trimestre ; le serveur refuse un mois hors du trimestre (422), et
  un jalon deplace dans un autre trimestre perd son mois.
- **Un jalon change d'annee** seulement vers une initiative de cette annee : la
  copie reconduite du meme tag est reprise quand elle existe, sinon la fenetre
  demande un choix.
- **Pas de theme, pas d'OTD.** Le theme libre a ete remplace par le tag de
  l'initiative. Un jalon qui porte un OTD ne se supprime pas (409) : le tribe
  leader retire d'abord l'OTD dans le menu OTD. La saisie ne dit pas lequel, ni
  qu'il en porte un, au-dela de ce refus.
- **La liste des jalons** se filtre et se trie par initiative, et chaque ligne
  montre le tag de son initiative (son titre au survol) et le mois quand il est
  connu.

### Le bandeau : quel reporting, pour qui

Avant le parcours, un bandeau dit en toutes lettres ce qu'on est en train de
remplir : la squad, la semaine ISO avec ses deux bornes, le jour, l'annee, et la
date du dernier envoi.

C'est ce qu'on verifie avant de saisir quoi que ce soit, et rien ne le disait :
ni la date ni la semaine n'apparaissaient nulle part. Quelqu'un qui suit
plusieurs squads n'avait aucun moyen de s'assurer qu'il remplissait la bonne.

La semaine est numerotee en ISO, celle des calendriers d'entreprise : la semaine
commence le lundi, et la semaine 1 est celle qui contient le premier jeudi de
l'annee. Compter autrement donnerait un numero different de celui que porte
l'invitation du comite. Les deux bornes sont affichees parce qu'un numero seul ne
se verifie pas.

### Deux manques que le passage en etape a fait apparaitre

- **Le commentaire du moral** existait en base, partait dans les documents, et
  aucun ecran ne permettait de l'ecrire. Il arrive sur l'etape Moral, la ou la
  question est posee : dans un coin d'entete, un champ de texte n'aurait eu ni la
  place ni le sens. Cette etape vient **apres les messages cles** : on dit d'abord
  ce qui s'est passe, puis comment l'equipe le vit, plutot que de se prononcer
  avant d'avoir relu sa semaine.
- **La liste de controle d'avant-envoi** ne s'affichait que dans la fenetre de
  confirmation, c'est a dire au moment ou il est trop tard pour y faire quelque
  chose. Elle est montree aussi sur la derniere etape, ou l'on peut encore revenir
  en arriere.
- **Apres l'envoi, on quitte la saisie.** Rester sur le formulaire avec un bandeau
  vert de trois secondes donnait l'impression que rien ne s'etait passe. La
  confirmation ouvre maintenant la page de la squad, avec un bandeau « Reporting
  envoye » et un lien vers l'historique, ou figure le nouvel instantane.

### Choisir ce qui existe, ou l'ecrire

Partout ou l'on designe une squad, une tribe ou une personne, le champ est une liste
deroulante de ce qui existe, terminee par « Autre (saisie libre) » quand le champ admet
un texte (composant `PickOrType`). La dependance d'un jalon n'oblige plus a choisir
d'abord un type : squads et tribes sont dans la meme liste. Sont concernes le porteur
d'un jalon, sa dependance, la case et la personne d'une case de l'organigramme, le destinataire d'un export par mail. Les participants d'un
comite et les destinataires des rapports gardent leur saisie libre, avec une liste pour
ajouter une personne existante. Les personnes proposees viennent de `GET
/api/tribes/people` : toutes celles de l'application pour nommer quelqu'un (porteur,
participant, personne de l'organigramme), sa tribe seulement pour un destinataire de
mail. La dependance d'un jalon propose toutes les squads, de toutes les tribes
(`/api/tribes/squad-names`) : un jalon peut dependre d'une squad d'une autre tribe.

Un choix fait dans la liste reste choisi : le composant ne vide plus le texte apres un
choix (dans le formulaire du jalon, « texte » voulait dire « dependance en texte libre »
et annulait la squad ou la tribe choisie). Des tests le fixent
(`frontend/src/components/PickOrType.test.tsx`).

Les champs qui designent un compte ou une squad par son identifiant (leader, co-leaders,
contributeurs, tribe d'un compte, squad d'accueil, personne en conge, squads d'une
plateforme) restent des listes sans saisie libre : un leader doit etre un compte, un
texte ne pourrait rien y rattacher.

### L'equipe, les roles, les trimestres non concernes, les jalons hors produit

- **Equipe.** Chaque squad de « Mes squads » porte un bouton « Equipe (n) » qui
  ouvre directement l'etape equipe. Le role d'un membre se choisit dans une liste
  (Tech lead, Architecte, DevOps... reglable dans Administration > Parametres, un
  role par ligne) ou s'ecrit en « Autre ». Chaque membre a sa part de temps sur la
  squad (100 = plein temps) : la page de la squad dit qui est a plein temps, qui
  est a temps partiel, et la capacite en ETP. Quand un annuaire est configure
  ([34](34-annuaire-et-scim.md)), la recherche remplit la ligne d'ajout ; le titre
  de poste de l'annuaire n'est repris que s'il est un role de la liste.
- **Trimestre non concerne.** Un trimestre sans jalon n'est pas « 0 % ». Dans la
  saisie, sa colonne propose la case « Non concerne » (une squad qui a demarre en
  Q3, par exemple) : il s'affiche N/A a l'ecran et « non concerne » dans les
  exports. Le calcul annuel ignorait deja les trimestres sans jalon, il ne change
  pas. La case n'existe pas sur un trimestre qui a des jalons (l'API refuse avec
  un 409). Depuis la 5.0.0, c'est tout ce qui reste de l'ancienne etape
  Avancement : elle est a l'etape Jalons, et le commentaire de trimestre n'existe
  plus.
- **Jalon hors produit.** Aux phases EA et GA s'ajoutent « Hors produit » (comite
  securite, audit) et « Autre », a nommer. Ni l'une ni l'autre ne fait de tag,
  a l'ecran comme dans les exports.

## 2. Quatre ecrans de liste, une seule facon de les piloter

L'apercu avait une recherche, un tri visible et une vue liste. Le steerco, les
initiatives et la roadmap n'avaient rien. Les trois montrent pourtant la meme chose : une
collection d'objets qu'on parcourt. Trois ecrans qui se ressemblent doivent se
piloter pareil, sinon chacun s'invente sa convention et l'on reapprend a chaque
onglet.

La barre est desormais un composant (`components/listView.tsx`) : une recherche,
un tri en boutons dont le critere actif porte le sens et le retourne au reclic, et
un choix entre cartes et liste. Le tri, son sens et la densite sont retenus d'une
visite a l'autre, par ecran, dans le navigateur de celui qui regarde.

| Ecran | Tri | Vue par defaut |
|---|---|---|
| Apercu | risque, avancement, nom, fraicheur | cartes |
| Steerco | nom, etat, mise a jour | cartes |
| Initiatives | tag, nombre de jalons, avancement | liste (une initiative se lit en colonnes) |
| Roadmap | tribe, nom, avancement | la matrice, qui est deja une vue |

La roadmap ajoute ce qui lui manquait le plus : **le choix des squads affichees**.
A onze squads sur quatre trimestres, la matrice se lit en diagonale et l'on cherche
la sienne du doigt ; on coche desormais celles qu'on veut voir. Rien de coche veut
dire toutes, et le bouton le dit.

### Le steerco se replie

Il affichait d'un coup le document de toutes les plateformes dans un cadre de 1180
pixels : a deux plateformes c'est long, a dix c'est illisible, et la seule facon
d'en regarder une etait de la choisir dans une liste deroulante qui ne disait ni
son etat ni qui la retenait.

Chaque plateforme est maintenant une ligne fermee qui porte ce qu'on veut savoir
avant d'ouvrir : remplie ou non, ses contributrices, et qui manque. On ouvre celle
qu'on veut lire, et **c'est elle que l'export vise** : ce qu'on regarde et ce
qu'on emporte doivent etre la meme chose.

## Ou est le code

| Role | Fichier |
|---|---|
| Le parcours, la barre d'etapes, le bandeau | `frontend/src/pages/EntryPage.tsx` |
| Le commentaire du moral | `frontend/src/components/TeamMood.tsx` |
| La barre de lecture partagee | `frontend/src/components/listView.tsx` |
| Le steerco repliable | `frontend/src/components/SteercoConsolidation.tsx` |
| Les initiatives | `frontend/src/pages/InitiativesPage.tsx` |
