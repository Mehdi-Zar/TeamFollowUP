# Licence

Depuis la 4.7.0, une installation de TeamFollowUP tourne sous licence. La licence compte
les **tribes** : c'est la seule unité facturée. Les utilisateurs, les squads et les
modules ne sont pas limités.

## Ce que fait la licence

| Situation | Effet |
|---|---|
| Aucune licence installée | 1 tribe. Les tribes déjà créées continuent de fonctionner ; aucune nouvelle ne peut être ajoutée. |
| Licence active | Autant de tribes que la licence en compte. Au-delà, la création d'une tribe (écran Tribes ou import de l'organisation) est refusée. |
| Plus de tribes que la licence n'en couvre | Rien n'est bloqué, aucune tribe ne peut être ajoutée. L'administrateur voit un bandeau. |
| Fin dans 30 jours ou moins | Bandeau pour l'administrateur. |
| Date de fin passée, en période de grâce (30 jours par défaut) | Tout fonctionne. Bandeau pour l'administrateur. |
| Période de grâce passée | **Lecture seule** pour tous sauf l'administrateur. Consultation et exports restent ouverts ; un bandeau l'explique à chacun. L'administrateur peut toujours installer une nouvelle licence. |

Une mise à jour d'une installation antérieure aux licences ne coupe rien : sans licence,
seule la création d'une tribe supplémentaire est refusée.

## Installer une licence (administrateur du client)

Administration > Maintenance > section **Licence** : coller la licence reçue (un texte
qui commence par `TFU1.`) puis **Installer**. L'écran montre le client, les tribes
utilisées sur le nombre couvert, la date de fin et l'état. L'installation est tracée
dans le journal d'audit (`licence.install`). Seul un administrateur voit cette section
et ses routes (`GET` et `PUT /api/admin/licence`), aucun persona ne peut l'ouvrir.

## Émettre une licence (éditeur)

La licence est un JSON signé avec une clé privée Ed25519 que seul l'éditeur détient.
L'application la vérifie hors ligne avec la clé publique intégrée au code
(`backend/app/licensing.py`, `PUBLIC_KEYS`) : aucun appel vers l'extérieur.

### Application Windows

`Licences TeamFollowUP.exe` fait la même chose sans ligne de commande. C'est un projet à
part, hors de ce dépôt (`C:\Claude\licence-toolkit`, Electron + React, même interface
que Certificate Toolkit), car il ne sert qu'à l'éditeur :

- **Tableau de bord** : les licences émises (`~/.tfu-licence/historique.csv`), avec leur
  état du jour (active, bientôt échue, en grâce, expirée), à recopier ou à
  **renouveler** (un renouvellement anticipé repart de l'ancienne date de fin).
- **Nouvelle licence** : client, nombre de tribes, grâce, durée (1, 2 ou 3 ans, jusqu'à
  une date, ou sans fin), avec à côté le contenu exact qui sera signé. **Générer** copie
  la licence dans le presse-papiers ; elle peut aussi être enregistrée en `.txt` avec la
  marche à suivre pour le client.
- **Vérifier une licence** : relit une licence collée et dit si elle est signée par la clé.
- **Réglages** : la clé utilisée, **Choisir la clé** (depuis une sauvegarde),
  **Sauvegarder**, et la clé publique.

Elle signe avec Node (`crypto`, Ed25519), au même format que `licence_tool.py`.
Reconstruire : `npm run dist` dans `C:\Claude\licence-toolkit` (derrière le proxy,
`NODE_EXTRA_CA_CERTS` pointant sur le certificat racine de `build-certs/`).

### En ligne de commande

```
cd backend
python scripts/licence_tool.py keygen          # une fois : crée ~/.tfu-licence/private.pem
python scripts/licence_tool.py sign --customer "Client" --tribes 4 --expires 2027-12-31
python scripts/licence_tool.py sign --customer "Client" --tribes 4 --no-expiry
python scripts/licence_tool.py show TFU1....    # relire le contenu d'une licence
```

Options de `sign` : `--grace` (jours de grâce, 30 par défaut), `--id` (référence, générée
sinon), `--key` (chemin de la clé privée).

La clé privée ne doit **jamais** entrer dans le dépôt et doit être sauvegardée : sa
perte empêche d'émettre de nouvelles licences pour les installations existantes. Pour
changer de clé, ajouter la nouvelle clé publique en tête de `PUBLIC_KEYS` en gardant
l'ancienne tant que des licences signées avec elle sont en service.

## Format

`TFU1.<base64url(JSON)>.<base64url(signature)>`, la signature portant sur les octets du
JSON :

```json
{"id": "L-20261201-CLIENT", "customer": "Client", "tribes": 4,
 "issued": "2026-12-01", "expires": "2027-12-31", "grace_days": 30}
```

`expires` peut valoir `null` (licence sans fin). La licence est rangée dans
`app_settings` (clé `licence`) : pas de migration.

## Limites

Le client héberge l'application : un administrateur déterminé pourrait contourner la
vérification. La protection réelle est le contrat ; le code garde chacun dans ses
termes. Voir l'[ADR 0024](adr/0024-licence-par-tribe.md).
