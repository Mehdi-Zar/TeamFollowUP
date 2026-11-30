# 0022. Customer Success : corbeille, fichier restaurable projet par projet, copie GCS en écriture seule

- Statut : Accepted
- Date : 2026-11-30

## Contexte

Le journal d'un projet Customer Success ne se reconstitue pas : c'est des mois de
demandes, de décisions et de relances. Les protections existantes couvrent mal ce cas :

- la suppression d'un projet était définitive, alors que l'erreur de manipulation est la
  cause de perte la plus probable ;
- les instantanés d'Administration > Données vivent **dans la base** qu'ils protègent, et
  leur restauration remet **toute** l'application à une date ;
- le `pg_dump` est optionnel, écrit sur le disque de la même machine, et sa restauration
  demande un shell, absent en production.

## Décision

1. **Corbeille.** `cs_projects.deleted_at` : supprimer met à la corbeille ; tout écran,
   export, récap et droit de contributeur ignore ces projets. Restauration en un clic
   pendant 30 jours, puis purge par le planificateur horaire.
2. **Identité stable.** `cs_projects.uid` (UUID). Un fichier relu retrouve ses projets par
   `uid` : un projet restauré se remplace, il ne se duplique pas.
3. **Un format de fichier à nous**, versionné (`format`, `schema_version`), lisible
   (JSON indenté, gzip), avec les personnes par e-mail, les montants en chaînes, les
   réglages de la tribe et une somme de contrôle `sha256` du contenu. Pas un extrait de
   tables : il doit se relire sur une autre instance et survivre aux migrations.
4. **Restauration projet par projet**, après un aperçu : recréer, sortir de la
   corbeille, remplacer, identique, autre tribe. Ne remplace jamais par défaut, ne
   supprime jamais un projet absent du fichier, prend un instantané complet avant
   d'écraser. Chaque projet est validé par les mêmes règles que l'API avant d'être écrit.
5. **Copie dans GCS en écriture seule.** Le fichier complet part dans un bucket. Le
   compte de service n'a que `roles/storage.objectCreator`, chaque envoi crée un objet
   (`ifGenerationMatch=0`), la conservation est confiée au bucket (rétention, cycle de
   vie). L'intégrité est contrôlée sans droit de lecture : relecture locale avant
   l'envoi, MD5 renvoyé par Google après.
6. **Surveillance.** État visible dans Administration > Données, mail d'alerte quand rien
   n'a réussi depuis `alert_hours`, une fois par jour.
7. L'authentification Google **réutilise** celle de l'export des journaux
   (`logexport.upload_gcs_object`), sans clé par défaut.

## Conséquences

- Un projet à la corbeille compte encore dans la base et dans les sauvegardes 30 jours.
- L'application ne sait pas relire le bucket : restaurer depuis GCS passe par un
  téléchargement humain. C'est le prix de l'écriture seule, choisi volontairement.
- Les responsables CS sont exportés mais pas restaurés : ils relèvent de
  l'administration et des droits.
- Le format pourra évoluer : `schema_version` monte, l'import sait lire les versions
  antérieures et refuse les plus récentes.

## Alternatives écartées

- **Exporter les instantanés existants vers GCS** : restauration tout ou rien, ids
  internes, illisible hors de l'application.
- **Export CSV** : perd la structure (journal, points, contributeurs) et la précision.
- **Donner `storage.objectAdmin` pour relire et faire tourner les copies** : une
  application compromise pourrait effacer ses propres sauvegardes.
