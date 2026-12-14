# ADR 0027 - Un jalon est technique ou fonctionnel, et peut attendre d'autres jalons

Statut : accepte (version 5.2.0). Complete l'ADR 0026. Le plan et les ecrans sont
dans [42](../42-jalons-techniques-et-dependances.md).

## Contexte

Une partie des jalons sont des prerequis techniques dont dependent d'autres
jalons, porteurs de valeur pour l'utilisateur. Le modele ne savait pas le dire :
pas de nature sur le jalon, et une dependance ne visait qu'une squad, une tribu
ou un texte. La roadmap mettait tout au meme niveau et ne montrait pas les
chaines.

## Decision

- Un champ `nature` sur le jalon, `tech` ou `func`, obligatoire a la creation.
  Il ne remplace pas la phase EA/GA (`release_stage`), qui dit autre chose : un
  jalon technique peut etre livre en EA. Les jalons anterieurs restent a `null`,
  lu « a qualifier » : la nature se choisit a leur prochaine modification. La
  migration ne devine rien, une valeur devinee se lirait comme une valeur saisie.
- Un type de dependance `jalon` dans `roadmap_dependencies`, avec `jalon_id`. Un
  jalon peut attendre n'importe quel jalon, de toute tribu et de toute annee, et
  plusieurs a la fois. Les boucles sont refusees a l'enregistrement.
- L'incoherence (dependance prevue apres le jalon, ou a risque, ou bloquee) est
  signalee partout mais ne bloque rien et ne modifie aucun statut : la squad reste
  seule a dire ou en est son jalon.
- Un jalon attendu qui est supprime laisse une dependance en texte, comme une
  squad ou une tribu supprimee.

## Consequences

- La squad qui livre voit ce que son jalon debloque, et est prevenue a l'ecran
  quand elle le decale. Aucun mail : c'est un signal de pilotage, pas un circuit.
- Les exports roadmap, frise, initiatives et dependances portent la nature et les
  liens; le Studio gagne un reglage « Jalons montres ».
- Les titres de jalons d'autres tribus deviennent lisibles a qui saisit une
  dependance, comme ils l'etaient deja dans l'export des dependances.
- Rien ne touche a l'OTD, qui reste confidentiel (ADR 0026).
