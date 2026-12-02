# Licence

Depuis la 4.8.0, chaque tribe a sa licence. Une licence porte le **nom d'une tribe** et
une date de fin ; elle ouvre la tribe qui porte ce nom. Les utilisateurs, les squads et
les modules ne sont pas comptés.

## Ce que fait la licence

L'administrateur déclare autant de tribes qu'il veut (Administration > Tribes, ou
l'import de l'organisation). Une tribe est **ouverte** quand une licence porte son nom
(les majuscules et les espaces ne comptent pas) et n'est pas finie au-delà de sa période
de grâce.

| Situation | Effet |
|---|---|
| Tribe ouverte | Elle fonctionne normalement. |
| Fin dans 30 jours ou moins | La tribe reste ouverte. Bandeau pour l'administrateur. |
| Date de fin passée, en période de grâce (30 jours par défaut) | La tribe reste ouverte. Bandeau pour l'administrateur. |
| Tribe sans licence, ou période de grâce passée | La tribe n'est plus qu'un **nom**, détaillé ci-dessous. |
| Aucune tribe ouverte | Seul l'administrateur peut travailler. Bandeau rouge pour lui. |

Une tribe sans licence :

- reste dans les listes, si bien qu'un jalon d'une autre tribe peut toujours en dépendre ;
- a son contenu masqué pour tout le monde, administrateur compris : squads, OTD,
  initiatives, organigramme, publications, Customer Success, plateformes Steerco, et
  tout ce qui dépend de ses squads (jalons, KPI, objectifs, messages clés, budget,
  membres, rapports) ;
- refuse tout ajout (création d'une squad, déplacement d'une squad vers elle, import de
  squads, d'OTD ou d'initiatives) avec le message « La tribe « X » n'a pas de licence
  active » ;
- ne laisse pas travailler ses membres : à la connexion, ils voient l'écran « Votre
  tribe n'a pas de licence ».

Rien n'est supprimé : installer la licence rend tout le contenu tel qu'il était.

Une tribe qui a une licence ne peut pas être renommée, car la licence est liée à son
nom.

**Mise à jour d'une installation existante.** En passant à la 4.8.0 sans licence, plus
personne d'autre que l'administrateur ne peut travailler. Livrer donc les licences de
chaque tribe avec la mise à jour.

## Installer une licence (administrateur du client)

Administration > **Licences**, juste sous Tribes. Le tableau donne, pour chaque tribe,
l'état de sa licence, sa date de fin et sa référence. Coller une licence reçue (un texte
qui commence par `TFU2.`) dans « Ajouter une licence », puis **Installer** : la tribe qui
porte ce nom s'ouvre. Si cette tribe avait déjà une licence, la nouvelle la remplace
(c'est ainsi qu'on renouvelle).

Une licence dont aucune tribe ne porte le nom apparaît sous « Licences sans tribe ». Il
faut alors créer la tribe sous ce nom exact, ou retirer la licence.

L'installation et le retrait sont tracés dans le journal d'audit (`licence.install`,
`licence.remove`). Seul un administrateur voit cet écran et ses routes (`GET`, `PUT` et
`DELETE /api/admin/licence`) : aucun persona ne peut l'ouvrir.

## Émettre une licence (éditeur)

La licence est un JSON signé avec une clé privée Ed25519 que seul l'éditeur détient.
L'application la vérifie hors ligne avec la clé publique intégrée au code
(`backend/app/licensing.py`, `PUBLIC_KEYS`) : aucun appel vers l'extérieur.

### Application Windows

`Licences TeamFollowUP.exe` fait la même chose sans ligne de commande. C'est un projet à
part, hors de ce dépôt (`C:\Claude\licence-toolkit`, Electron + React, même interface
que Certificate Toolkit), car il ne sert qu'à l'éditeur :

- **Tableau de bord** : les licences émises (`~/.tfu-licence/historique.csv`), une par
  tribe, avec leur état du jour (active, bientôt échue, en grâce, expirée), à recopier
  ou à **renouveler** (un renouvellement anticipé repart de l'ancienne date de fin).
- **Nouvelle licence** : client, nom de la tribe, grâce, durée (1, 2 ou 3 ans, jusqu'à
  une date, ou sans fin), avec à côté le contenu exact qui sera signé. **Générer** copie
  la licence dans le presse-papiers ; elle peut aussi être enregistrée en `.txt` avec la
  marche à suivre pour le client. **Autre tribe du même client** enchaîne la suivante.
- **Vérifier une licence** : relit une licence collée et dit si elle est signée par la clé.
- **Réglages** : la clé utilisée, **Choisir la clé** (depuis une sauvegarde),
  **Sauvegarder**, et la clé publique.

Elle signe avec Node (`crypto`, Ed25519), au même format que `licence_tool.py`.
Reconstruire : `npm run dist` dans `C:\Claude\licence-toolkit` (derrière le proxy,
`NODE_EXTRA_CA_CERTS` pointant sur le certificat racine de `build-certs/`). Un
historique de l'ancien format (licences au nombre de tribes) est renommé
`historique-ancien-format.csv` au premier lancement.

### En ligne de commande

```
cd backend
python scripts/licence_tool.py keygen          # une fois : crée ~/.tfu-licence/private.pem
python scripts/licence_tool.py sign --customer "Client" --tribe "Paiement" --expires 2027-12-31
python scripts/licence_tool.py sign --customer "Client" --tribe "Paiement" --no-expiry
python scripts/licence_tool.py show TFU2....    # relire le contenu d'une licence
```

Options de `sign` : `--grace` (jours de grâce, 30 par défaut), `--id` (référence, générée
sinon), `--key` (chemin de la clé privée).

La clé privée ne doit **jamais** entrer dans le dépôt et doit être sauvegardée : sa
perte empêche d'émettre de nouvelles licences pour les installations existantes. Pour
changer de clé, ajouter la nouvelle clé publique en tête de `PUBLIC_KEYS` en gardant
l'ancienne tant que des licences signées avec elle sont en service.

## Format

`TFU2.<base64url(JSON)>.<base64url(signature)>`, la signature portant sur les octets du
JSON :

```json
{"id": "L-20261202-PAIEMENT", "customer": "Client", "tribe": "Paiement",
 "issued": "2026-12-02", "expires": "2027-12-31", "grace_days": 30}
```

`expires` peut valoir `null` (licence sans fin). Les licences sont rangées dans
`app_settings` (clé `licences`, un objet `{nom de tribe normalisé: licence}`) : pas de
migration. Les licences `TFU1` de la 4.7.0 (au nombre de tribes) ne sont plus lues.

## Comment le contenu est masqué

À chaque requête authentifiée, `licensing.scope_session` calcule les tribes fermées et
leurs squads, puis deux écouteurs de session SQLAlchemy agissent :

- `do_orm_execute` ajoute à chaque `SELECT` un critère (`with_loader_criteria`) qui écarte
  les lignes de ces tribes (`tribe_id`) et de ces squads (`squad_id`). Les personnes,
  congés, clés d'API, leaders et thèmes d'export ne sont pas concernés : l'administrateur
  les gère. Une requête peut s'en affranchir avec
  `execution_options(all_tribes=True)` (la suppression d'une tribe s'en sert pour voir
  ce qu'elle contient encore) ;
- `before_flush` refuse (403) toute écriture d'une de ces lignes vers une tribe fermée.

Rien ne passe par chaque route : une route ajoutée plus tard est couverte d'office.

## Limites

Le client héberge l'application : un administrateur déterminé pourrait contourner la
vérification. La protection réelle est le contrat ; le code garde chacun dans ses
termes. Voir l'[ADR 0025](adr/0025-licence-au-nom-de-la-tribe.md).

## Tests de bout en bout

La suite Playwright crée ses tribes et doit donc les licencier. Le job CI génère une
clé Ed25519 jetable, en passe la moitié publique à la construction de l'image
(argument `LICENCE_TEST_PUBLIC_KEY`, écrit dans `app/licence_test_key.txt`) et signe
avec l'autre. Une image construite sans cet argument ne connaît que `PUBLIC_KEYS`.
Voir `e2e/README.md`.
