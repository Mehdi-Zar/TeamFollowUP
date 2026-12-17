# 25 - Les acces, et les ecrans qui gerent une squad

Six corrections tirees d'un meme constat : plusieurs ecrans savaient poser une
question mais pas revenir sur la reponse.

## 1. Un acces se reprend, et se rend

L'ecran des acces ne montrait que la file d'attente. Une fois la demande traitee
le compte en sortait, et plus rien ne permettait d'y revenir : cote serveur,
valider refusait tout ce qui n'etait pas « en attente », si bien qu'un compte
revoque restait revoque pour toujours. Un droit d'acces qui ne se defait pas
n'est pas un droit.

Trois changements :

- **« Acces en place »**, sous la file d'attente : les comptes deja decides, avec
  leur etat, de quoi chercher, et les deux gestes qui vont avec. Cette liste
  repond a « qui a acces », qui est la question du lendemain, alors que la file
  ne repond qu'a « que reste-t-il a faire ».
- **Retablir** un acces revoque emprunte le formulaire de validation, parce que
  c'est la meme decision : un role, une tribu, une squad. Le journal distingue
  les deux (`from: disabled`), car « valide » et « retabli » ne racontent pas la
  meme histoire.
- **Revoquer** devient un geste ordinaire, donc encadre : on ne se revoque pas
  soi-meme, on ne revoque pas le dernier administrateur actif, un tribe leader
  ne revoque ni un administrateur ni quelqu'un d'une autre tribu. Ce dernier
  point etait un trou : l'ecran ne le proposait pas, l'API l'acceptait.

**Ce qu'un tribe leader revoque et retablit (5.5.0).** Les comptes qu'il gere deja
dans Comptes, et rien de plus : squad leaders, contributeurs et membres de sa tribu.
Un autre tribe leader de la meme tribu, ou un compte qui porte un persona
personnalise, se revoque et se retablit par un administrateur ; la liste « Acces
en place » d'un tribe leader ne montre d'ailleurs que ces comptes, plus sa propre
ligne (jamais revocable). Un tribe leader rattache a aucune tribu ne traite
aucune demande : sans tribu, il aurait vu toutes les demandes sans tribu.
Retablir un compte propose sa propre tribu, et non plus la premiere de la liste.

**Mots de passe (5.5.0).** Seul un administrateur pose un mot de passe local, a la
creation d'un compte comme ensuite : le champ et le bouton n'apparaissent que pour
lui (chacun garde le sien pour son propre compte). Le mot de passe se saisit dans
la ligne du compte, plus dans une fenetre du navigateur. Un compte SSO peut
recevoir un mot de passe local : le bouton le dit, et l'enregistrement le
confirme au serveur (`allow_local_password`).

**Onglets SMTP et Journaux (5.5.0).** Ils sont reserves a l'administrateur, comme
SSO, Annuaire et Autorites de certification : leurs ecrans gardent un secret (mot
de passe SMTP, cle d'export) et choisissent ou il part. La matrice des personas les
affiche verrouilles ; un persona qui les avait les perd.

**Qui relit les acces.** Admin et tribe leader, et eux seuls. Un squad leader
validait autrefois un compte dans une de ses squads sans pouvoir ni le revoquer
ni le retablir : une file ou l'on ne peut qu'ajouter. Accorder l'entree dans
l'application n'est pas composer une equipe.

Le compte de secours n'apparait pas dans la liste et ne se revoque pas : c'est la
porte qui reste ouverte quand les autres se referment. Il compte en revanche
comme administrateur actif, sinon revoquer un administrateur compromis serait
impossible dans une installation qui n'en a qu'un, ce qui est exactement la
situation ou il faut pouvoir le faire.

## 2. Tout ce qui concerne une squad, au meme endroit

Les reglages d'une squad se decidaient a trois endroits : « Mes squads »
pour son identite et son budget, Administration > Squads pour ses KPI et ses
objectifs annuels, et nulle part pour son rattachement steerco, qu'il fallait
aller chercher dans l'ecran des plateformes.

Le menu d'une squad (Mes squads) tient maintenant en quatre etapes, qui repondent
chacune a une question. Mise a jour de la 5.0.0 ([41](41-refonte-initiatives-jalons-otd.md)) :
l'etape OTD et le bloc « Initiatives de la squad » ont quitte Mes squads. L'OTD a
son propre menu, les initiatives leur page.

| Etape | La question |
|---|---|
| Infos | qui est cette squad (nom, tribe, squad leader, co-leaders, contributeurs, description, ordre, produits, materiel) |
| Options | ce qu'elle suit (KPI, budget) |
| Budget | l'enveloppe de l'annee, quand le suivi est actif |
| Comites | ses comites recurrents, quand le module est actif |

L'equipe a sa propre fenetre, ouverte par le bouton « Equipe » de la carte. Le
consomme et l'atterrissage du budget se renseignent dans le reporting (etape Budget),
par le squad leader et ses co-leaders. Les contributeurs ne voient ni ne gerent le
budget : l'etape ne leur est pas proposee.

Un squad leader ouvre la meme fenetre sur les squads qu'il dirige, sans Options, ni
choix du squad leader, ni budget : fiche, contributeurs, comites.

Le panneau « Parametres » d'Administration > Squads a disparu : il proposait
l'interrupteur KPI et les objectifs annuels (retires depuis). Deux
endroits pour le meme reglage, c'est un endroit de trop : celui qu'on ne pense pas
a ouvrir finit par afficher l'ancien etat.

Les **OTD** ne s'ecrivent plus dans Mes squads ni dans la saisie : ils vivent dans
le menu OTD (section 2 bis). Les « objectifs annuels » qui vivaient a l'etape
Options ont ete retires, et la tuile « OTD en retard » de la synthese l'a ete en
5.0.0 avec le reste des OTD des documents.

Le **type de squad** n'existe plus (5.0.0) : il annoncait un style de reporting que
rien ne lisait. La colonne a ete supprimee, et l'onglet Squads du classeur
d'import n'a plus de colonne Type (voir [14](14-import-organisation.md)).

**Le Steerco n'est plus dans Mes squads** (4.0, ADR 0018). Une squad peut etre une
« squad concernee » par une plateforme : c'est facultatif, cela se regle dans
Steerco > Parametrage > Les plateformes, et Mes squads comme la page de la squad
l'affichent seulement, en lecture. Il n'y a plus d'interrupteur Steerco par squad.

**Les initiatives** ne se rattachent plus depuis la squad. Chaque jalon choisit
la sienne dans sa fenetre de saisie (voir [27](27-parcours-de-reporting-et-listes.md)),
et la page de la squad montre, en lecture, les initiatives ou la squad a des
jalons. La page de la squad ne montre aucun OTD.

**Les cartes de la page d'une squad se plient**, toutes, du meme geste que
l'equipe et l'historique qui le faisaient deja : on clique l'en-tete, le chevron
tourne. Une page de squad empile une dizaine de cartes, et on n'en regarde que
deux a la fois. Elles s'ouvrent par defaut, a la difference de l'equipe et de
l'historique : une page dont toutes les cartes seraient fermees ne montrerait plus
rien de ce qu'on vient y voir. Pliee, chaque carte garde son titre et un compte de
ce qu'elle contient, pour qu'on sache s'il vaut la peine de l'ouvrir.

**Les co-leaders** passent de cases a cocher a une liste deroulante. Une
rangee de cases tenait sur trois personnes et se deformait a dix : elle
s'enroulait sur plusieurs lignes de hauteur variable, et le champ ne s'alignait
plus sur ceux du dessus. Une liste a la hauteur d'un champ et ne grandit pas avec
le nombre de comptes.

## 2 bis. Les ecrans de la 5.0.0 : Initiatives et OTD

**La page Initiatives** (onglet du tableau de bord) liste les initiatives de
l'annee de la tribe : le tag, le titre, la description, les jalons de chaque squad
et l'avancement. Tout le monde dans la tribe la lit. Une initiative se cree ici
par le tribe leader ou l'admin, ou a la volee depuis la fenetre d'un jalon par
toute personne qui fait le reporting d'une squad de la tribe. Le tribe leader et
l'admin ont en plus, dans la fenetre d'une initiative :

| Action | Ce qu'elle fait |
|---|---|
| Modifier | renomme le tag (unique dans la tribe et l'annee, sans tenir compte de la casse ni des accents), change le titre, la description |
| Fusionner | deplace tous les jalons dans une autre initiative de la meme tribe et de la meme annee, puis supprime celle-ci |
| Reconduire en N+1 | cree la meme initiative (tag, titre, description) sur l'annee suivante, avec un lien vers l'originale ; en option, copie les jalons non termines au T1 de N+1. Une seule reconduction par initiative |
| Supprimer | seulement une initiative sans jalon (409 sinon : on la fusionne) |

Apres la migration vers la 5.0.0, les initiatives issues des anciens themes et des
anciennes initiatives sont marquees « a verifier ». Un bandeau le dit au tribe
leader sur la page Initiatives, et chacune porte la mention tant qu'elle n'a pas
ete enregistree une fois (renommee, decrite ou laissee telle quelle). La fusion est
le geste prevu pour rassembler un theme et l'initiative qu'il doublait.

**Le menu OTD** (route `/otd`) est le seul endroit de l'application ou un OTD se
lit. Il n'apparait dans la navigation que pour qui a le droit d'y entrer
(`GET /api/otds/access`) :

| Qui | Ce qu'il voit | Ce qu'il fait |
|---|---|---|
| Admin | tous les OTD | pose, modifie, annule, supprime, declare la livraison |
| Tribe leader | les OTD de sa tribe | pose (depuis un jalon sans OTD), modifie, annule, supprime, declare la livraison |
| Squad leader, co-leaders | les OTD des squads qu'ils menent, anciens et nouveaux | declarent la livraison |
| Contributeurs, membres, autres | rien : le menu n'apparait pas, et l'API repond 404 sur un OTD | |

La liste est un tableau, par annee et filtrable par squad, avec recherche, tri et
le taux OTD de l'annee. Une ligne ouvre la fenetre de l'OTD : son jalon et son initiative, la date
engagee, la date initiale, la date prevue du jalon, le statut et ses raisons. Le
menu **Exporter** donne la liste en Excel, HTML ou PPTX, limitee a ce que la
personne voit (`/api/otds/export.{xlsx,html,pptx}`). Les regles de statut sont
dans [36](36-statut-des-otd.md).

## 3. Le moral se declare la ou l'on rend compte

Il etait saisissable sur la seule page de la squad, qui est un ecran de lecture.
Celui qui le connait est celui qui remplit son reporting : la question se pose
donc dans l'ecran de saisie, juste apres les messages cles, parce qu'elle prend une
seconde et qu'elle explique souvent tout le reste. Elle reste visible sur la page
de la squad et sur les cartes du tableau de bord, et part dans les exports
(voir [24](24-exports-frise-annuelle-et-moral.md)).

## 4. Le tableau de bord se trie

Le tri existait, cache dans la quatrieme liste deroulante d'une rangee de cinq :
personne ne le trouvait. Il devient une rangee de boutons, risque, avancement,
nom, fraicheur. Le critere actif porte une fleche et la retourne quand on le
reclique, ce que tout tableau apprend a faire.

A cote, une **vue liste** : une grille de cartes se lit bien a dix squads et se
parcourt mal a quarante, ou la question devient « ou est la mienne ». Les
colonnes sont celles sur lesquelles on trie, pour qu'un tri se voie.

Le tri, son sens et la densite sont retenus d'une visite a l'autre, dans le
navigateur de celui qui regarde : ce sont ses preferences de lecture, elles ne
concernent que lui. Un bouton « reinitialiser » apparait des qu'un filtre est
pose.

## 5. Un organigramme vide qui ne dit pas pourquoi

Une tribu avec onze squads affichait un organigramme vide et s'arretait la : rien
n'indiquait que les squads existaient deja ailleurs, ni comment les y faire
entrer, et la seule porte etait « ajouter un noeud », qui demande de retaper une
a une des donnees que l'application connait.

L'etat vide compte donc ce qui manque et propose de le poser : **« Partir de mes
squads »** cree une racine au nom de la tribu et une boite par squad. C'est le
point de depart que tout le monde recree a la main, en moins bien.

## 6. L'avancement trimestriel, derive des jalons

L'avancement d'un trimestre se calcule a partir de ses jalons, il ne se saisit
pas. Le commentaire de trimestre a ete retire en 5.0.0, et avec lui l'interrupteur
de module `squad_content.quarter_progress` (une valeur encore stockee est ignoree).
Ne reste que la case **« non concerne »**, pour une squad qui demarre en cours
d'annee : le trimestre s'affiche alors « N/A » et non 0 %. Elle se coche dans la
saisie, par qui fait le reporting de la squad
(`PUT /api/squads/{id}/quarter-progress`), et elle est refusee (409) sur un
trimestre qui a des jalons.

## 7. L'equipe se gere la ou on la voit

La fiche squad disait « Ajoutez-les depuis le reporting », alors que le reporting
n'a jamais porte les membres. Un seul editeur d'equipe (`TeamEditor`) s'ouvre
desormais depuis trois endroits : la carte Equipe de la page squad, le bouton
« Modifier l'equipe » de chaque squad dans l'organigramme (arbre et liste) et
« Mes squads ». Le bouton n'apparait que
pour ceux que le serveur autorise (`deps.can_edit_squad`) : admin, tribe leader
de la tribu, leader et co-leaders. « Mes squads » ne listait que les squads dont
on est le leader nomme : un co-leader n'y voyait pas la sienne.

Le serveur verifie aussi le rattachement : le manager d'un membre appartient a la
meme squad et la chaine ne boucle pas (422 sinon). Supprimer un manager detache
ceux qui lui etaient rattaches, au lieu d'echouer sur la cle etrangere.

Le nom d'un membre et celui d'une squad sont obligatoires (1 a 255 caracteres) :
un champ vide renvoie 422, et un `null` explicite sur une colonne obligatoire de
la squad (nom, ordre, interrupteurs KPI ou budget) aussi, au lieu d'un 500 au
moment de l'ecriture en base.

**Un membre est relie a son compte par son email.** Le lien `members.user_id`
existait, mais aucun ecran ne le posait : un membre ajoute n'etait qu'un nom, alors
que ce lien decide qui valide ses conges et qui recoit les rapports de la squad.
On ajoute desormais quelqu'un par son email, prenom et nom facultatifs (a defaut,
le nom du compte, sinon celui qu'on lit dans l'email). Les comptes actifs de la
tribu sont proposes pendant la saisie (`GET /api/members/candidates`). Si un compte
de la tribu porte cet email, le lien est fait tout de suite ; sinon il se fait seul
des que le compte apparait : a la connexion, a sa creation par un admin, a la
validation de sa demande d'acces (`app/memberlink.py`). Chaque ligne de l'equipe
dit ou elle en est : compte relie, pas encore de compte, ou sans email.

Le lien ne traverse jamais une tribu : etre membre d'une squad donne a son leader
la main sur ses conges, et relier le compte d'une autre tribu le permettrait a qui
connait une adresse. L'email d'un compte d'une autre tribu est refuse (409), et un
compte qui change de tribu perd les liens qu'il avait dans l'ancienne. Une meme
personne n'apparait qu'une fois par squad (409).

## Ou est le code

| Role | Fichier |
|---|---|
| Revoquer, retablir, lister les comptes geres | `backend/app/access.py`, `backend/app/routers/access.py` |
| L'ecran des acces | `frontend/src/pages/AccessRequestsPage.tsx` |
| Le menu d'une squad, en quatre etapes | `frontend/src/pages/MySquadsPage.tsx` |
| La page Initiatives | `frontend/src/pages/InitiativesPage.tsx`, `backend/app/routers/initiatives.py` |
| Le menu OTD et ses exports | `frontend/src/pages/OtdPage.tsx`, `backend/app/routers/otds.py`, `backend/app/otdexport.py` |
| Le tri et la vue liste du tableau de bord | `frontend/src/pages/DashboardPage.tsx` |
| L'etat vide de l'organigramme | `frontend/src/pages/OrgPage.tsx` |
| La case « non concerne » d'un trimestre | `backend/app/routers/squads.py` (`set_quarter_progress`) |
| L'editeur d'equipe partage | `frontend/src/components/TeamModal.tsx`, `backend/app/routers/members.py` |
| Le lien membre et compte | `backend/app/memberlink.py`, migration `0036_member_email` |
| Tests | `backend/tests/test_members.py`, `backend/tests/test_access_revoke.py`, `backend/tests/test_api_ui_parity.py`, `backend/tests/test_initiatives.py`, `backend/tests/test_otd_confidential.py` |
