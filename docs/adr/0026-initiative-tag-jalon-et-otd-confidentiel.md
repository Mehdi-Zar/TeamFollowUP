# ADR 0026 - Une initiative nommee par un tag, un OTD par jalon, confidentiel

Statut : accepte (version 5.0.0). Remplace l'ADR 0015. Le plan complet, la
migration et les ecrans sont dans [41](../41-refonte-initiatives-jalons-otd.md).

## Contexte

Trois objets se chevauchaient. L'initiative etait portee par une squad, avec un
porteur et une echeance. Le jalon avait un theme en texte libre, que la frise
lisait comme un regroupement mais que personne ne gerait. L'OTD pouvait couvrir
plusieurs jalons, avoir deux portees (management ou squad, ADR 0015), etait
reporte automatiquement d'une annee sur l'autre et s'affichait dans tous les
documents. Les memes sujets se retrouvaient sous trois noms differents, et un
engagement qui pese sur le bonus d'un squad leader circulait dans des mails
envoyes a toute la tribe.

## Decision

- **Initiative** : un sujet de l'annee pour une tribe, transverse aux squads,
  nomme par un `tag` court (40 caracteres au plus, unique dans la tribe et l'annee
  sans tenir compte de la casse ni des accents). Elle a un titre et une
  description, rien d'autre. La roadmap fait une ligne par tag, ses jalons dessous.
  Toute personne qui fait le reporting d'une squad peut en creer une; le tribe
  leader renomme, fusionne, reconduit sur l'annee suivante et supprime celles qui
  n'ont plus de jalon.
- **Jalon** : une squad, des dependances, une initiative obligatoire de la meme
  tribe et de la meme annee, un trimestre obligatoire et un mois facultatif qui
  tombe dans ce trimestre. Le theme disparait.
- **OTD** : l'engagement du management sur la date d'un seul jalon. Le tribe
  leader (ou un admin) le pose; il est a risque des que la fin prevue du jalon
  depasse la date engagee. Plus de plafond mensuel, plus de portee squad, plus de
  report automatique.
- **Confidentialite** : l'OTD n'apparait que dans un menu OTD a part, avec son
  propre export. Le squad leader et ses co-leaders voient ceux de leurs squads et
  declarent la livraison; le tribe leader voit sa tribe; l'admin voit tout. Pour
  les autres, l'API repond 404. Aucun rapport, mail, instantane, version ou
  tableau de bord ne le contient.
- **Avancement du trimestre** : derive des jalons. Le commentaire disparait, seul
  le drapeau « non concerne » reste.

## Options ecartees

- Garder le theme a cote de l'initiative : deux regroupements pour la meme frise,
  donc deux verites.
- Un OTD sur plusieurs jalons : impossible de dire lequel tient la date, donc un
  statut qui ne se laisse pas expliquer au squad leader dont le bonus en depend.
- Masquer l'OTD dans l'interface seulement : les exports, les mails et les
  instantanes l'auraient encore transporte. La regle est appliquee par l'API et
  verifiee par un test de fuite (`tests/test_otd_confidential.py`).

## Consequences

- Migration `0059` (Postgres) : chaque theme et chaque ancienne initiative devient
  une initiative a tag, marquee « a revoir »; les jalons sans rien recoivent une
  initiative de reprise. Les OTD existants sont figes (date non modifiable,
  livraison toujours declarable) et un OTD sur plusieurs squads est duplique, un
  par squad. Aucune ligne n'est perdue (`test_0059_moves_the_former_model_without_losing_anything`).
- Les instantanes et versions anterieurs sont relus par `app/frozen.py`, qui en
  retire les OTD, les objectifs et le commentaire de trimestre.
- Rupture d'API : version majeure 5.0.0.
