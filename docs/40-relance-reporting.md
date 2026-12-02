# Relance du reporting

Depuis la 4.9.0, le rapport programmé d'une tribe peut **relancer** le matin les squads
qui n'ont pas mis à jour leur reporting, avant que le mail parte le soir. Le soir, le
rapport nomme les squads restées sans mise à jour.

## Où la régler

Menu Rapports par mail, dans la diffusion de la tribe, étape « Quand » : case
« Relancer les squads pas à jour avant l'envoi ». La relance n'existe que pour le
rapport d'une tribe (pas pour la Direction ni pour le récapitulatif Customer Success).

| Réglage | Par défaut |
|---|---|
| Relance | désactivée |
| Jour et heure (heure de Paris) | jeudi 8h00 |
| Contributeurs relancés aussi | non |
| Phrase d'ouverture | aucune |

La relance ne part que si la diffusion elle-même est active.

## Qui est relancé

Une squad est **pas à jour** quand aucun reporting n'a été soumis depuis le dernier
envoi réel du rapport (programmé ou « Envoyer maintenant », pas un test). Si le rapport
n'est jamais parti, la fenêtre est de 7 jours.

- Le squad leader et les co-leaders de chaque squad pas à jour, et les contributeurs si
  la case est cochée.
- **Un seul mail par personne**, qui liste toutes ses squads en retard avec la date de
  leur dernière mise à jour (ou « jamais mise à jour »).
- Le tribe leader n'est **pas** relancé : il l'apprend par le rapport du soir.
- Une squad sans personne joignable (pas de leader actif avec une adresse) est notée
  dans l'historique de la diffusion.

Le mail donne l'heure d'envoi du rapport (« part aujourd'hui à 18h00 ») et un bouton
vers l'écran de saisie.

## Dans le rapport du soir

Si une relance est partie depuis le dernier envoi, chaque mail du rapport commence par
un encadré « Non mises à jour malgré la relance : Squad B, Squad C. ». Le mail d'une
squad ne parle que de cette squad. Pas de relance dans le cycle, pas d'encadré.

## Fonctionnement

- Le planificateur regarde toutes les 5 minutes, et passe les relances **avant** les
  rapports : le même jour à la même heure, la relance part d'abord.
- Une relance par jour au plus (`last_reminder_day`). Un serveur arrêté à 8h00 relance
  au tick suivant, mais plus une fois le rapport du jour parti.
- Si le serveur de mail refuse tout, la relance est retentée au tick suivant.
- Chaque relance apparaît dans l'historique de la diffusion (« relance »).

Sur la carte de la diffusion, la ligne « Relance » donne son jour et son heure ; le lien **Qui serait relancé ?** montre qui serait relancé maintenant,
et permet de **Relancer maintenant** (journalisé `report.reminder_now`). Une relance à la
main compte pour celle du jour.

## API

| Route | Rôle |
|---|---|
| `GET /api/admin/diffusions/{id}/reminder` | Qui serait relancé maintenant, et depuis quand. |
| `POST /api/admin/diffusions/{id}/reminder/send-now` | Relancer maintenant. 400 si SMTP désactivé. |

Code : `backend/app/reportreminder.py`. Tests : `backend/tests/test_report_reminder.py`.
