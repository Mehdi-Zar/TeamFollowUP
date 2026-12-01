# 38. Customer Success : corbeille, fichier de sauvegarde et copie dans GCS

Public : responsables Customer Success, administrateurs, équipe infra GCP.
Décision : [ADR 0022](adr/0022-customer-success-backups.md). Module : [37](37-customer-success.md).

Les projets Customer Success sont l'historique d'une relation client : un journal tapé
au fil des mois, qui ne se reconstitue pas. Trois protections s'empilent, de la perte
la plus probable à la moins probable.

| Risque | Protection | Où |
|---|---|---|
| Un projet supprimé par erreur | **Corbeille** de 30 jours, et « Annuler la suppression » juste après | Customer Success, onglet Paramétrage |
| Une mauvaise manipulation sur plusieurs projets, une instance à reconstruire | **Fichier de sauvegarde** JSON, restaurable projet par projet | Customer Success, onglet Paramétrage |
| La base perdue ou abîmée (volume, restauration ratée, remise à zéro) | **Copie automatique dans un bucket GCS**, hors de la base, avec alerte | Administration, Données |

Les instantanés d'Administration > Données et le `pg_dump` nocturne restent en place.
Ils protègent toute l'application, mais vivent sur la même machine ou dans la même
base, et leur restauration remet **tout** à une date donnée. Ici, on ne restaure que
les projets choisis.

## 1. La corbeille

- Supprimer un projet le met à la corbeille avec son journal, ses points et ses
  contributeurs. Un bandeau propose aussitôt **Annuler la suppression**.
- Il disparaît de tous les écrans, des exports et du récap. Ses contributeurs n'y ont
  plus accès.
- Il reste **30 jours** dans Paramétrage > Corbeille : **Restaurer** le remet où il
  était (une étape supprimée entre-temps est remplacée par la première étape),
  **Effacer définitivement** le supprime sans attendre.
- Passé 30 jours, le planificateur horaire l'efface.
- Réservé aux responsables CS de la tribe (et à l'administrateur). Tout est audité :
  `cs.project.delete`, `cs.project.restore`, `cs.project.purge`.

## 2. Le fichier de sauvegarde

### Ce qu'il contient

Un JSON compressé (`.json.gz`), lisible par une personne une fois décompressé :

```json
{
  "format": "teamfollowup.customer-success",
  "schema_version": 2,
  "app_version": "4.4.0",
  "exported_at": "2026-11-30T02:00:00+00:00",
  "counts": {"tribes": 1, "projects": 12, "in_bin": 1, "journal": 240, "items": 35},
  "tribes": [{
    "id": 1, "name": "Cloud Platform",
    "settings": {"stages": [...], "stale_days": 14, "recap_intro": "..."},
    "finance": {"day_rate": 600.0, "margin_target": 15.0, "years": {"2026": {...}}},
    "leaders": [{"email": "...", "excluded": false}],
    "projects": [{
      "uid": "3f0c...", "title": "...", "client": "...", "stage": "build",
      "build_amount": "12000.00", "contributors": ["prenom.nom@..."],
      "journal": [{"date": "2026-10-01", "kind": "decision", "text": "...", "created_by": "..."}],
      "items": [{"kind": "action", "label": "...", "due": "2026-12-01", "done": false}],
      "billing_lines": [{"kind": "build", "amount": "6000.00", "status": "invoiced", "invoiced_on": "2026-10-02"}],
      "expenses": [{"label": "Licence", "amount": "800.00", "spent_on": "2026-09-15"}],
      "days_estimated": "12.00", "days_spent": "9.50",
      "deleted_at": null
    }]
  }],
  "sha256": "..."
}
```

- **Les personnes sont écrites par e-mail**, pas seulement par identifiant : le fichier
  se relit sur une autre instance.
- **Chaque projet a un `uid`** (UUID donné à la création, migration 0056). C'est sur lui
  qu'un projet restauré se retrouve : il se remplace au lieu de revenir en double.
- **`sha256`** est la somme de contrôle du contenu (hors date d'export). À la relecture,
  un fichier modifié à la main est signalé (« le contenu ne correspond plus à sa somme
  de contrôle »), sans être refusé : une correction volontaire reste possible.
- Les montants sont des chaînes (`"12000.00"`) : aucun arrondi au retour.
- La corbeille est incluse, marquée par `deleted_at`.

### Télécharger

- **Responsable CS** : Customer Success > Paramétrage > Sauvegarde et restauration >
  **Télécharger la sauvegarde** (sa tribe). Route `GET /api/cs/backup.json.gz?tribe_id=`.
- **Administrateur** : Administration > Données > Sauvegarde externe > **Télécharger
  tout** (toutes les tribes, le même fichier que celui envoyé au bucket). Route
  `GET /api/admin/cs-backup/download`.

### Restaurer

1. Paramétrage > Sauvegarde et restauration > **Restaurer depuis un fichier**.
2. La fenêtre dit, projet par projet, ce qui serait fait :

   | Action | Sens | Cochée par défaut |
   |---|---|---|
   | Recréer | le projet n'existe plus ici | oui |
   | Sortir de la corbeille | il est à la corbeille ici | oui |
   | Remplacer | il existe ici et diffère du fichier (champs listés) | **non** |
   | Identique | rien à faire | non cochable |
   | Autre tribe | il appartient à une autre tribe | non cochable |

   Remplacer n'est jamais coché d'office : ce serait écraser un travail plus récent.
3. **Restaurer N projet(s)**. Si un projet existant est écrasé, une **copie complète des
   données** est prise juste avant (Administration > Données, « Avant restauration
   Customer Success »), et une confirmation est demandée.

Règles de la restauration :

- Seuls les projets cochés changent. Un projet absent du fichier n'est **jamais**
  supprimé. Le reste de l'application ne bouge pas.
- Un projet restauré retrouve sa fiche, son journal (dates, auteurs et date de saisie,
  donc le marquage « Nouveau » du récap), ses points et ses contributeurs.
- Chaque projet est vérifié en entier avant d'être écrit : une valeur invalide le fait
  sauter avec sa raison, les autres passent.
- Une personne inconnue ici (e-mail absent) est signalée et laissée vide ; un
  contributeur inactif ou hors de la tribe n'est pas repris.
- Une étape utilisée par le fichier et absente ici est reprise des réglages du fichier.
- Les responsables CS ne sont pas restaurés (ils relèvent de l'administration) : ils
  figurent dans le fichier pour mémoire.
- Le fichier est lu dans la tribe choisie : même identifiant et même nom, sinon même
  nom, sinon la seule tribe du fichier.

Routes : `POST /api/cs/backup/preview?tribe_id=` (fichier en multipart, n'écrit rien),
`POST /api/cs/backup/restore?tribe_id=` (fichier, `uids` séparés par des virgules,
`confirm=true`). Audit : `cs.backup.download`, `cs.backup.restore`.

## 3. La copie automatique dans un bucket GCS

### Comment elle marche

- Le planificateur horaire envoie le fichier complet (toutes les tribes, corbeille
  comprise) quand `interval_hours` (24 par défaut) sont passées depuis le dernier
  succès. Le bouton **Envoyer maintenant** force un envoi.
- **Vérifié avant l'envoi** : les octets sont relus (décompression, même somme de
  contrôle, mêmes comptes). Un fichier qui ne se restaurerait pas ne part pas.
- **Vérifié après l'envoi** : le MD5 calculé par Google à la réception doit être le
  nôtre, et la taille aussi. Sinon l'envoi est compté comme un échec.
- **Écriture seule** : chaque envoi crée un nouvel objet
  `<préfixe>/customer-success-AAAAMMJJTHHMMSSZ.json.gz`, avec `ifGenerationMatch=0`
  (refus d'écraser). L'application n'a besoin que de `roles/storage.objectCreator` :
  même compromise, elle ne peut ni lire, ni écraser, ni effacer une sauvegarde.
- **Rien d'inutile** : si rien n'a changé (même somme de contrôle), rien n'est envoyé,
  sauf une fois par semaine pour que l'objet le plus récent ne soit jamais plus vieux
  que la règle de cycle de vie du bucket.
- **Alerte** : si aucun envoi n'a réussi depuis `alert_hours` (48 par défaut, compté
  depuis l'activation si aucun n'a jamais réussi), un mail part aux adresses
  `alert_to`, ou à tous les administrateurs actifs, puis une fois par jour tant que ça
  dure. Le bandeau rouge d'Administration > Données le dit aussi.
- L'identité Google est celle de l'export des journaux (même code, mêmes choix) :
  compte de service attaché (ADC, recommandé), Workload Identity Federation,
  emprunt d'identité, ou une clé JSON en dernier recours.

Routes : `GET/PUT /api/admin/cs-backup/config`, `GET /api/admin/cs-backup/status`,
`POST /api/admin/cs-backup/run`, `GET /api/admin/cs-backup/download`. Lire l'état et
envoyer sont ouverts à qui détient l'onglet Données ; changer la destination et tout
télécharger restent à l'administrateur. Audit : `cs_backup.config`, `cs_backup.run`,
`cs_backup.download`.

### Mettre en place le bucket (équipe infra)

À faire une fois, par quelqu'un qui a les droits sur le projet GCP. Remplacer les
valeurs en tête.

```bash
PROJECT=mon-projet-gcp
PROJECT_NUMBER=$(gcloud projects describe $PROJECT --format='value(projectNumber)')
BUCKET=teamfollowup-cs-backup-$PROJECT      # nom unique au monde
REGION=europe-west9                         # Paris ; garder la région de l'application
NAMESPACE=teamfollowup                      # namespace Kubernetes de l'application
KSA=teamfollowup                            # compte de service Kubernetes du pod

# 1. Le bucket : privé, accès uniforme, jamais public.
gcloud storage buckets create gs://$BUCKET --project=$PROJECT --location=$REGION \
  --uniform-bucket-level-access --public-access-prevention

# 2. Rétention : aucun objet ne peut être effacé ni remplacé avant 90 jours,
#    même par un administrateur du projet.
gcloud storage buckets update gs://$BUCKET --retention-period=90d

# 3. Cycle de vie : stockage moins cher après 30 jours, effacement après un an.
cat > lifecycle.json <<'JSON'
{"rule": [
  {"action": {"type": "SetStorageClass", "storageClass": "NEARLINE"}, "condition": {"age": 30}},
  {"action": {"type": "Delete"}, "condition": {"age": 365}}
]}
JSON
gcloud storage buckets update gs://$BUCKET --lifecycle-file=lifecycle.json

# 4. Le droit d'écrire, et rien d'autre, pour le pod de l'application
#    (Workload Identity Federation for GKE, sans compte de service Google ni clé).
gcloud storage buckets add-iam-policy-binding gs://$BUCKET \
  --role=roles/storage.objectCreator \
  --member="principal://iam.googleapis.com/projects/$PROJECT_NUMBER/locations/global/workloadIdentityPools/$PROJECT.svc.id.goog/subject/ns/$NAMESPACE/sa/$KSA"

# 5. Le droit de lire, pour les personnes qui restaureront (groupe conseillé).
gcloud storage buckets add-iam-policy-binding gs://$BUCKET \
  --role=roles/storage.objectViewer --member="group:equipe-cs-admin@example.com"
```

Variante si le pod utilise déjà un **compte de service Google** (annotation
`iam.gke.io/gcp-service-account` sur le compte Kubernetes, comme souvent pour l'export
des journaux) : donner le rôle à ce compte à la place de l'étape 4.

```bash
SA=teamfollowup-app@$PROJECT.iam.gserviceaccount.com
gcloud storage buckets add-iam-policy-binding gs://$BUCKET \
  --role=roles/storage.objectCreator --member="serviceAccount:$SA"
```

Une fois la rétention vérifiée, elle peut être **verrouillée** : plus personne ne pourra
la raccourcir ni la retirer. C'est **irréversible**, à décider avec la sécurité.

```bash
gcloud storage buckets update gs://$BUCKET --lock-retention-period
```

Cloud souverain : renseigner le domaine d'univers (champ « Univers ») dans le réglage,
comme pour l'export des journaux.

### Activer dans l'application (administrateur)

1. Administration > Données > **Sauvegarde externe Customer Success**.
2. Bucket : `teamfollowup-cs-backup-...` (sans `gs://`, il est retiré s'il est collé).
   Préfixe : laisser `teamfollowup/customer-success`.
3. Authentification : **Compte de service attaché (ADC)**.
4. Fréquence 24 h, alerte après 48 h, destinataires (vide : les administrateurs).
5. Cocher **Envoyer automatiquement**, **Enregistrer**, puis **Envoyer maintenant**.
6. L'état doit passer à « En bon état » avec un « Dernier fichier envoyé ». En cas
   d'échec, « Dernière erreur » donne la réponse de Google :
   - `403` : le rôle de l'étape 4 manque, ou n'est pas donné à la bonne identité ;
   - `404` : nom du bucket faux ;
   - « Aucune identité Google détectée » : le pod n'a pas de compte de service attaché ;
   - `412` : un objet du même nom existe déjà (deux envois dans la même seconde) ;
     le suivant passera.

L'alerte par mail suppose le SMTP réglé (Administration > SMTP).

### Restaurer depuis le bucket

L'application ne lit pas le bucket (c'est voulu). Une personne qui a le rôle
`storage.objectViewer` :

```bash
gcloud storage ls -l gs://$BUCKET/teamfollowup/customer-success/ | tail -5
gcloud storage cp gs://$BUCKET/teamfollowup/customer-success/customer-success-20261130T020000Z.json.gz .
```

ou télécharge l'objet depuis la console Cloud Storage, puis le relit dans Customer
Success > Paramétrage > **Restaurer depuis un fichier** (voir 2).

### Perte complète de la base

1. Remonter la base depuis le dernier `pg_dump` si on l'a ; sinon repartir d'une base
   vide, réimporter l'organisation (docs/14) pour recréer tribes et comptes.
2. Réactiver le module Customer Success et redésigner les responsables CS.
3. Dans chaque tribe, restaurer depuis le dernier fichier du bucket. Les noms de tribe
   doivent correspondre à ceux du fichier ; les personnes sont retrouvées par e-mail.

## 4. Vérifier régulièrement

Une sauvegarde jamais relue n'est qu'un espoir. Une fois par trimestre :

1. Télécharger le dernier objet du bucket.
2. Dans une tribe de test (ou sur l'instance locale), **Restaurer depuis un fichier** :
   la fenêtre doit lister les projets avec « Identique » ou « Recréer », et la somme de
   contrôle ne doit pas être signalée.
