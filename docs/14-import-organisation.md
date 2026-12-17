# 14 - Import de l'organisation (tribu, squads, initiatives, plateformes)

Peupler un environnement (local ou production) avec votre organisation reelle
a partir d'un **fichier Excel a remplir**, **sans reconstruire l'image**. Vous
deposez le fichier dans l'application qui tourne deja, elle l'importe directement.

## 1. Le principe

L'import se fait **par upload** vers l'application en marche (UI admin ou API).
Le fichier est lu **en memoire** et importe : aucun `docker build`, aucun
redeploiement. La meme methode marche a l'identique en local et en prod.

L'import est **idempotent** : relançable sans creer de doublons (met a jour
l'existant, matche par cle naturelle : nom de tribu, email, nom de squad, tag
d'initiative dans la tribu et l'annee, nom de plateforme).

## 2. Depuis l'application (recommande)

**Administration -> Import** :

1. **Telecharger le modele** Excel (bouton dans la page).
2. Remplir les **4 onglets** puis enregistrer le fichier.
3. **Deposer** le fichier et cliquer **Importer**. Un resume s'affiche (tribu,
   nombre de squads / initiatives / plateformes, elements crees, et les
   avertissements : tout ce que le fichier demandait et que l'import n'a pas pu
   faire tel quel).

Reserve aux administrateurs et aux personas a qui l'onglet Import est delegue.
Fonctionne pareil sur l'environnement de prod (via le meme ecran, a travers la
gateway).

**Limites d'un delegue (5.5.0).** Un delegue qui n'est pas administrateur importe
comme le tribe leader de sa propre tribu :

- le nom de la tribu du fichier doit etre celui de sa tribu, sinon l'import
  s'arrete sans rien ecrire ;
- le tribe leader du fichier est ignore (seul un administrateur nomme un tribe
  leader), avec un avertissement ;
- un compte existant qu'il ne pourrait pas gerer dans Comptes (un autre tribe
  leader, un administrateur, un compte d'une autre tribu) est rattache tel quel,
  sans changer son nom, son role ni sa tribu, avec un avertissement.

Avant 5.5.0, l'onglet permettait de nommer n'importe qui, soi-meme compris, tribe
leader de n'importe quelle tribu.

## 3. Remplir le fichier Excel

Les 4 onglets (Tribe, Squads, Initiatives, Plateformes), colonnes lues **par position** (l'ordre compte, pas le libelle) ;
les lignes vides sont ignorees :

- **Tribe** (« Tribu » dans les fichiers plus anciens) : Annee, Nom de la tribu, Description, Tribe leader (nom + email).
  Une seule ligne. C'est le **nom de la tribu** qui identifie la ligne, pas
  l'annee : laisser l'annee vide est permis (l'annee en cours est prise), et cela
  n'escamote plus la ligne. Le nom, lui, est obligatoire ; sans lui l'import
  s'arrete avec un message qui le dit.
- **Squads** : Nom, Squad leader (nom + email), Produits, Materiel, KPIs
  (oui/non), Budget (oui/non). Une ligne par squad. Le type de squad n'existe plus
  depuis 5.0.0 ; un fichier plus ancien qui a encore la colonne Type en deuxieme
  position est toujours lu, la colonne est ignoree.
- **Initiatives** : Tag (40 caracteres au plus), Titre, Description. Une
  initiative vaut pour la tribu et l'annee de l'onglet Tribe ; le tag est unique
  dans cette tribu et cette annee, et deux lignes du meme tag n'en font qu'une
  (la derniere l'emporte, avec un avertissement). Un tag trop long arrete l'import
  avant toute ecriture. Un fichier plus ancien (Titre, Squad, Owner, Echeance,
  Description) est encore lu : le titre sert de tag, la squad, l'owner et
  l'echeance sont ignores.
- **Plateformes** : Nom, Squads contributrices (separees par virgule),
  Description.

Il n'y a plus d'onglet **OTD** : un OTD se pose sur un jalon, dans le menu OTD,
par le tribe leader (voir [36](36-statut-des-otd.md)). Un fichier qui a encore cet
onglet s'importe, et le resume l'indique par un avertissement.

Les leaders sont crees **actifs** et **compatibles SSO** (reconnus par email au
1er login IdP, ils heritent de ce compte/role). Depuis 5.5.0 ils n'ont **pas de
mot de passe local** : ils se connectent par SSO, ou un administrateur leur en
pose un. `IMPORT_DEFAULT_PASSWORD` permet encore d'en imposer un a la creation.
Avant, tous recevaient `changeme`, accepte par la connexion locale : n'importe qui
connaissant l'email d'un leader pouvait se connecter a sa place. La migration
`0062_import_default_password` retire ce mot de passe des comptes non
administrateurs qui l'avaient encore (et ferme leurs sessions) ; les comptes
administrateurs ne sont pas touches.

> Le format **YAML** est aussi accepte a l'upload (`.yaml`, voir
> `org.example.yaml`). Le lecteur reconnait `.xlsx` ou `.yaml`.

## 4. Alternative : API directe (curl / CI)

Memes deux operations, sans l'UI (utile pour un pipeline). Authentifie en admin.

```bash
# 1) recuperer le modele
curl -sk -b cookies.txt https://<host>/api/admin/import-org/template -o org.xlsx

# 2) importer le fichier rempli
curl -sk -b cookies.txt -F "file=@org.xlsx" https://<host>/api/admin/import-org
```

En local, `<host>` = `localhost:8000` en HTTP simple (le defaut compose). En prod,
l'hote de votre gateway. Le `-k` de curl ne sert qu'avec un certificat auto-signe.

## 5. Alternative : CLI (hors ligne)

Un point d'entree CLI reste disponible pour un import sans passer par l'API
(le fichier doit etre accessible dans le conteneur) :

```bash
python -m app.import_org --template          # (re)generer data/org.template.xlsx
python -m app.import_org data/org.xlsx       # importer un fichier
```

## 6. Notes

- **Idempotent** : relancer apres modification du fichier met a jour l'existant
  (matche par nom / email / tag) et cree les nouveaux. Renommer = nouvel element.
- **Reimport d'une squad existante (5.5.0)** : seul ce que le fichier dit change.
  Produits et materiel sont repris du fichier ; la description, l'ordre, le squad
  leader, les KPIs et le budget ne changent que si le fichier les renseigne. Une
  cellule vide (leader, budget) veut dire « pas dit », pas « a retirer ».
  Avant, le reimport effacait la description et l'ordre poses dans l'application.
- **Tribe leader nomme dans le fichier d'une autre tribu** : un tribe leader ou un
  administrateur deja rattache a une tribu garde sa tribu (avertissement). Avant,
  il etait deplace et perdait la tribu qu'il menait.
- Les jalons ne s'importent pas : ils se saisissent dans le reporting, chacun
  rattache a une initiative de sa tribu et de son annee.
- **Repartir de zero** avant un import : detruire les donnees puis reimporter.
  En local : `docker compose down -v && docker compose up -d --build` (base vide
  avec `SEED_DEMO=false`), puis importer. En prod, videz selon votre politique.
- `org.xlsx` peut contenir des noms/emails reels : il est **gitignore** (seuls
  `org.template.xlsx` et `org.example.yaml` sont suivis).
