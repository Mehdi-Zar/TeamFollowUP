# 0025. Une licence par tribe, au nom de la tribe

- Statut : Accepted
- Date : 2026-12-02
- Remplace : [0024](0024-licence-par-tribe.md)

## Contexte

La 4.7.0 comptait les tribes : une licence donnait un nombre, et sans licence une
installation gardait une tribe. À l'usage, l'éditeur veut savoir **quelles** tribes il
licencie, pouvoir arrêter ou renouveler l'une sans toucher aux autres, et qu'une
installation sans licence ne serve à rien. Le client, lui, a besoin de nommer des tribes
qu'il ne paie pas, pour qu'un jalon puisse en dépendre.

## Décision

1. **Une licence par tribe, liée à son nom** (majuscules et espaces mis à part). Chaque
   licence a sa date de fin et sa grâce. Format `TFU2`.
2. **Déclarer une tribe est libre ; la remplir demande sa licence.** Une tribe sans
   licence reste un nom, présent dans les listes et utilisable comme dépendance. Son
   contenu est masqué pour tous, administrateur compris, et rien ne peut y être ajouté.
   Ses membres ne peuvent pas travailler.
3. **Sans aucune tribe ouverte, seul l'administrateur travaille**, y compris pour une
   installation mise à jour depuis une version sans licence (pas de délai).
4. **Le masquage est central** : deux écouteurs de session SQLAlchemy (`do_orm_execute`
   avec `with_loader_criteria`, `before_flush`), activés par requête. Aucune route n'a à
   y penser.
5. **Rien n'est supprimé** : la licence rend le contenu tel qu'il était.
6. Une tribe sous licence ne peut pas être renommée.

## Conséquences

- La règle du nom impose au client de créer ses tribes sous le nom exact de la licence ;
  l'écran Licences montre à part les licences sans tribe.
- La suite de tests désactive l'application (`licensing.ENFORCED`) sauf dans
  `test_licence.py`.
- Une lecture qui doit tout voir (suppression d'une tribe) passe
  `execution_options(all_tribes=True)`.
- Le contournement reste possible pour qui contrôle les serveurs : le contrat fait foi.
