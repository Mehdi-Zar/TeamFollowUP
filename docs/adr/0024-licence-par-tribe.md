# 0024. Licence par tribe, vérifiée hors ligne

- Statut : Superseded by [0025](0025-licence-au-nom-de-la-tribe.md)
- Date : 2026-12-01

## Contexte

L'application est adoptée chez un client et doit passer sous licence. Elle tourne sur
l'infrastructure du client, sans accès de l'éditeur et sans sortie possible vers
Internet. Plusieurs unités de facturation étaient possibles : forfait, utilisateur,
rôle, module, tribe.

## Décision

1. **La tribe est la seule unité comptée.** C'est le découpage budgétaire du client et
   le tenant du modèle de données ; une nouvelle tribe vaut un avenant. Les lecteurs et
   les utilisateurs ne sont pas limités, pour ne pas freiner la diffusion.
2. **Un jeton signé Ed25519, vérifié hors ligne** avec une clé publique intégrée au
   code. Pas de serveur de licences, pas d'appel sortant.
3. **Application souple.** Le quota bloque seulement la création d'une tribe ; rien
   d'existant n'est coupé. À l'échéance, une période de grâce, puis la lecture seule
   pour tous sauf l'administrateur. Les données ne sont jamais verrouillées : lecture et
   export restent ouverts.
4. **Sans licence, une tribe.** Une installation neuve fonctionne, et la mise à jour
   d'une installation antérieure ne casse rien.

## Conséquences

- La licence vit dans `app_settings` : pas de migration.
- La suite de tests désactive l'application (`licensing.ENFORCED`) sauf dans
  `test_licence.py`, pour que les fixtures créent leurs tribes librement.
- Le contournement reste possible pour qui contrôle les serveurs : la clause d'audit du
  contrat fait foi, le code n'est pas obfusqué.
