# 0023. Customer Success : des finances pour piloter, pas une comptabilité

- Statut : Accepted
- Date : 2026-12-01

## Contexte

L'équipe Customer Success vend ses prestations à des clients internes, refacturés sur un
code d'imputation. Jusqu'à la 4.4.0, un projet portait un prix, une remise et un statut
de facturation unique : on savait ce qui était vendu, pas ce que cela coûtait, ni
facturer en plusieurs fois, ni où l'année allait atterrir. Les tableurs à côté de
l'application se désynchronisaient.

## Décision

1. **Un échéancier par projet** (`cs_billing_lines`) plutôt qu'un statut unique. Le prix
   crée une échéance par défaut qui le suit tant que personne ne l'a découpée ; le run
   est une échéance par mois. Le statut de facturation du projet se déduit des
   échéances.
2. **Facturé et prévu, pas de pourcentage d'avancement.** Une échéance compte dans le
   mois où elle est facturée (prévue tant qu'elle ne l'est pas) : simple à tenir, juste
   pour des prestations au forfait découpées en étapes. L'avancement en coûts engagés
   demanderait une réestimation mensuelle que personne ne ferait.
3. **Le coût en jours** valorisés à un taux journalier interne par tribe, plus les
   dépenses externes. Pas de feuille de temps : deux nombres par projet (prévu, passé).
4. **Quatre chiffres et deux listes d'action** sur l'onglet de l'année, pas un tableau
   de bord de quinze indicateurs : atterrissage face à l'objectif, facturé, encaissé,
   marge ; à facturer ce mois-ci, facturé non payé depuis plus de 30 jours.
5. **HT, sans TVA, sans écriture ni facture produite** : les clients sont internes et
   l'ERP reste la référence comptable. L'export Excel sert à la compta.
6. **Réservé aux responsables CS** (`csaccess.runs`), comme le budget des squads l'est au
   squad leader et à son tribe leader. Les contributeurs gardent la fiche telle qu'elle
   était.

## Conséquences

- Migration 0058 : chaque projet qui avait un prix reçoit une échéance du prix net avec
  son statut ; rien n'est perdu, rien n'est à ressaisir.
- Le fichier de sauvegarde passe au format 2 et relit le format 1.
- Avec plusieurs échéances, le statut ne se change plus sur la fiche : un contributeur
  qui essaie reçoit une erreur claire.
- Pas de multi-devise ni de TVA : à reprendre si l'équipe facture un jour à l'extérieur.
