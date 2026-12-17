"""English wording of the error messages the routes raise in French.

Routes write ``HTTPException(detail="...")`` in French, the app's default
language. When the client asks for English (the SPA sends ``Accept-Language``),
the handler in ``errors.py`` looks the detail up here: an exact match in ``EN``
first, then the ``PATTERNS`` for messages built with values (names, numbers,
the text of an underlying error). Anything not found is sent unchanged.

Machine-readable codes such as ``access_pending`` / ``access_disabled`` are not
listed: the SPA reads them as they are.

``tests/test_errmsgs.py`` checks that every literal French detail in ``app/``
has an entry, so a new message cannot be forgotten.
"""
import re

EN: dict[str, str] = {
    # Data snapshots taken on another schema (datasnapshots.SchemaMismatch).
    ("Cette sauvegarde a été prise sur une version antérieure du modèle de "
     "données : elle ne peut plus être restaurée par l'application. Le retour "
     "arrière passe par la sauvegarde de la base (pg_dump)."):
        ("This copy was taken on an earlier version of the data model: the application "
         "can no longer restore it. Rolling back goes through the database backup (pg_dump)."),
    # Licence (licensing.py).
    "Licence invalide : format non reconnu": "Invalid licence: unrecognised format",
    "Licence invalide : signature incorrecte": "Invalid licence: wrong signature",
    "Licence invalide : contenu illisible": "Invalid licence: unreadable content",
    "Licence invalide : nom de tribe manquant": "Invalid licence: tribe name missing",
    "Cette tribe a une licence à son nom : elle ne peut pas être renommée.":
        "This tribe holds a licence in its name: it cannot be renamed.",
    "Aucune licence pour cette tribe": "No licence for this tribe",
    # Customer Success (ADR 0020).
    "Réservé aux responsables Customer Success de cette tribe": "For this tribe's Customer Success leaders",
    "Projet introuvable": "Project not found",
    # Customer Success finances (ADR 0023).
    "Nombre de jours invalide": "Invalid number of days",
    "Type d'échéance inconnu": "Unknown instalment type",
    "Période du run invalide": "Invalid run period",
    "Échéance introuvable": "Instalment not found",
    "La dépense doit avoir un libellé": "The expense needs a label",
    "Dépense introuvable": "Expense not found",
    "Année invalide": "Invalid year",
    "Facturation en plusieurs échéances : changez le statut dans l'échéancier":
        "Billing in several instalments: change the status in the schedule",
    # Customer Success backups (ADR 0022).
    "Projet introuvable dans la corbeille": "Project not found in the bin",
    "Confirmation requise (confirm=true)": "Confirmation required (confirm=true)",
    "Aucun projet choisi": "No project picked",
    "Fichier trop volumineux (20 Mo au plus)": "File too large (20 MB at most)",
    "Archive gzip illisible ou tronquée": "Unreadable or truncated gzip archive",
    "Ce fichier n'est pas une sauvegarde Customer Success": "This file is not a Customer Success backup",
    "Version de format absente": "Format version missing",
    "Ce fichier vient d'une version plus récente de l'application": "This file comes from a newer version of the application",
    "Ce fichier ne contient aucune tribe": "This file holds no tribe",
    "Indiquez le bucket GCS avant d'activer la sauvegarde": "Enter the GCS bucket before turning the backup on",
    "Ce projet ne vous est ouvert qu'en lecture": "This project is open to you read only",
    "Montant invalide": "Invalid amount",
    "Le projet doit avoir un titre": "The project needs a title",
    "Customer Success ne vous est pas ouvert": "Customer Success is not open to you",
    "Seuls l'administrateur, le tribe leader et les responsables Customer Success désignent": "Only the administrator, the tribe leader and the Customer Success leaders designate",
    "Réservé aux responsables et contributeurs Customer Success de cette tribe": "For this tribe's Customer Success leaders and contributors",
    "Désignation inconnue": "Unknown designation",
    "Le tribe leader est déjà responsable Customer Success": "The tribe leader already leads Customer Success",
    "Entrée introuvable": "Entry not found",
    "Point introuvable": "Point not found",
    "Un lien commence par https:// ou http://": "A link starts with https:// or http://",
    "Étape inconnue": "Unknown stage",
    "Statut inconnu": "Unknown status",
    "Facturation inconnue": "Unknown billing status",
    "Type de remise inconnu": "Unknown discount type",
    "Une remise ne dépasse pas 100 %": "A discount cannot exceed 100%",
    "La remise dépasse le prix": "The discount exceeds the price",
    "Il faut au moins une étape": "At least one stage is needed",
    "Cette personne n'appartient pas à la tribe du projet": "This person does not belong to the project's tribe",
    "Type d'entrée inconnu": "Unknown entry type",
    "L'entrée est vide": "The entry is empty",
    "Type de point inconnu": "Unknown point type",
    "Le point doit avoir un libellé": "The point needs a label",
    "Le module Customer Success est désactivé": "The Customer Success module is off",
    "20 dépendances au plus par jalon": "20 dependencies at most per milestone",
    # Studio des exports (docs/35).
    "Archive refusée (trop d'entrées ou trop compressée)": "Archive refused (too many entries or too compressed)",
    "Ce fichier est le masque d'un thème": "This file is the master of a theme",
    "Ce fichier n'est pas un modèle d'export": "This file is not an export template",
    "Ce modèle est d'un autre type de document": "This template is for another kind of document",
    "Comparaison invalide": "Invalid comparison",
    "En mode simple, on règle et on masque, on n'ajoute rien": "In simple mode you adjust and hide, you add nothing",
    "Fichier introuvable": "File not found",
    "Fichier trop volumineux (12 Mo au plus)": "File too large (12 MB at most)",
    "Format refusé : PowerPoint .pptx, PNG, JPEG ou GIF": "Format refused: PowerPoint .pptx, PNG, JPEG or GIF",
    "Importer un modèle est réservé aux tribe leaders": "Importing a template is for tribe leaders",
    "Le modèle Standard ne se modifie pas : dérivez-en un": "The Standard template cannot be changed: derive one",
    "Le modèle source est d'un autre type de document": "The source template is for another kind of document",
    "Les présentations avec macros sont refusées": "Presentations with macros are refused",
    "Les thèmes se gèrent au niveau de la tribe": "Themes are managed at tribe level",
    "Modèle introuvable": "Template not found",
    "Pas de modèle parent": "No parent template",
    "Portée introuvable": "Scope not found",
    "Portée invalide": "Invalid scope",
    "Publiez le modèle avant de l'assigner": "Publish the template before assigning it",
    "Thème introuvable": "Theme not found",
    "Type de document inconnu": "Unknown document type",
    "Un modèle de squad suit toujours son parent": "A squad template always follows its parent",
    "Un thème commun à toute l'organisation est réservé à l'administrateur": "A theme for the whole organisation is for the administrator",
    "Version introuvable": "Version not found",
    "Vous ne pouvez pas modifier les modèles de cette portée": "You cannot change the templates of this scope",
    # Pentest remediation (authorization).
    "Mot de passe trop court : 12 caractères au moins": "Password too short: 12 characters at least",
    "Vous ne pouvez pas modifier les onglets de votre propre persona": "You cannot change the tabs of your own persona",
    "Une clé d'API se rattache à votre tribe, et vous n'en avez pas": "An API key belongs to your tribe, and you have none",
    "Seul un administrateur modifie le persona administrateur": "Only an administrator changes the administrator persona",
    "Vous ne pouvez pas accorder un onglet que vous n'avez pas": "You cannot grant a tab you do not hold",
    "Seul un administrateur peut définir le mot de passe d'un autre compte": "Only an administrator can set another account's password",
    "Ce compte se connecte par SSO : confirmez l'ajout d'un mot de passe local": "This account signs in with SSO: confirm adding a local password",
    "Fichier trop volumineux (50 Mo au plus)": "File too large (50 MB at most)",
    "Fichier trop volumineux une fois décompressé": "File too large once decompressed",
    "Rattachez-vous d'abord à une tribe pour publier": "Join a tribe first to post",
    "Seul le tribe leader peut ajouter cette personne à une squad": "Only the tribe leader can add this person to a squad",
    "Le rapport ne part qu'à votre adresse ou à celle d'une personne de votre tribe": "The report can only go to your address or to someone of your tribe",
    "Vous ne pouvez supprimer que votre tribe": "You can only delete your own tribe",
    # Not found
    "Absence introuvable": "Leave not found",
    "Ce message appartient à un reporting déjà soumis": "This message belongs to a reporting already submitted",
    "Ce trimestre a des jalons : il ne peut pas être « non concerné »": "This quarter has milestones: it cannot be \"not concerned\"",
    "Clé introuvable": "Key not found",
    "Précisez le type du jalon (phase « Autre »)": "Name the milestone's type (stage \"Other\")",
    "Indiquez le motif de l'annulation": "Give the reason for cancelling",
    "Votre compte n'a pas d'adresse mail": "Your account has no email address",
    "Aucun mail à prévisualiser": "No mail to preview",
    "Seules les diffusions de votre tribe vous sont ouvertes": "Only your tribe's mailings are open to you",
    "Diffusion introuvable": "Mailing not found",
    "Réglages manquants": "Settings missing",
    "Personne hors de cette tribe": "Person outside this tribe",
    "Lecture seule : passez en mode « Agir en tant que » pour modifier": "Read only: switch to \"Act as\" to make changes",
    "Mode inconnu": "Unknown mode",
    "Session expirée après une période d'inactivité": "Session expired after a period of inactivity",
    "Aucun annuaire n'est configuré": "No directory is configured",
    "Hôte manquant": "Missing host",
    "Persona inconnu ou non autorisé pour le provisioning": "Unknown persona, or not allowed for provisioning",
    "Source inconnue (attendu : entra, ad, ldap ou google)": "Unknown source (expected: entra, ad, ldap or google)",
    "Tapez au moins 2 caractères": "Type at least 2 characters",
    "Comité introuvable": "Committee not found",
    "Compte administrateur introuvable": "Administrator account not found",
    "Compte introuvable dans cette tribe": "Account not found in this tribe",
    "Demande introuvable": "Request not found",
    "Initiative introuvable": "Initiative not found",
    "Jalon introuvable": "Milestone not found",
    "KPI introuvable": "KPI not found",
    "Membre introuvable": "Member not found",
    "Message introuvable": "Message not found",
    "Notification introuvable": "Notification not found",
    "Nœud introuvable": "Node not found",
    "OTD introuvable": "OTD not found",
    "Plateforme introuvable": "Platform not found",
    "Réponse introuvable": "Reply not found",
    "Sauvegarde introuvable": "Backup not found",
    "Snapshot introuvable": "Snapshot not found",
    "Squad de dépendance introuvable": "Dependency squad not found",
    "Jalon de dépendance introuvable": "Dependency milestone not found",
    "Boucle de dépendances : un des jalons choisis attend déjà celui-ci":
        "Dependency loop: one of the milestones chosen already waits on this one",
    "Squad introuvable": "Squad not found",
    "Tribe de dépendance introuvable": "Dependency tribe not found",
    "Tribe introuvable": "Tribe not found",
    "Type d'absence introuvable": "Leave type not found",
    "Utilisateur (tribe leader) introuvable": "User (tribe leader) not found",
    "Utilisateur introuvable": "User not found",
    "Persona inconnu": "Unknown persona",
    "Porteur inconnu": "Unknown owner",

    # Authentication and sessions
    "Non authentifié": "Not signed in",
    "Session expirée": "Session expired",
    "Votre adresse de messagerie n'est pas vérifiée par le fournisseur d'identité.":
        "Your email address is not verified by the identity provider.",
    "Ce compte ne se connecte pas par SSO.": "This account does not sign in with SSO.",
    "Ce compte est déjà lié à une autre identité SSO.": "This account is already bound to another SSO identity.",
    "Le mot de passe doit faire au moins 12 caractères": "The password must be at least 12 characters long",
    "Requête refusée (origine croisée)": "Request refused (cross-origin)",
    "Session invalide": "Invalid session",
    "Identifiants invalides": "Invalid credentials",
    "Trop de tentatives de connexion. Réessayez plus tard.": "Too many sign-in attempts. Try again later.",
    "Clé d'API invalide, expirée ou révoquée": "API key is invalid, expired or revoked",
    "Authentification SAML refusée": "SAML authentication was refused",
    "OIDC désactivé": "OIDC is disabled",
    "OIDC désactivé ou mal configuré": "OIDC is disabled or misconfigured",
    "SAML désactivé": "SAML is disabled",
    "Réponse OIDC sans identité exploitable": "The OIDC response has no usable identity",
    "Fournisseur inconnu (attendu : oidc ou saml)": "Unknown provider (expected: oidc or saml)",
    "Votre accès à cette application a été révoqué.": "Your access to this application has been revoked.",
    "Votre domaine de messagerie n'est pas autorisé à accéder à cette application.":
        "Your email domain is not allowed to access this application.",

    # Rights and scope
    "Accès en écriture refusé": "Write access denied",
    "Accès non autorisé pour votre rôle": "Your role does not allow this",
    "Accès refusé à cette squad": "Access to this squad is denied",
    "Accès réservé au tribe leader": "Only the tribe leader can do this",
    "Accès réservé aux administrateurs": "Only administrators can do this",
    "Réservé au squad leader de cette squad": "Only this squad's leader can do this",
    "Réservé aux administrateurs et aux tribe leaders.": "Only administrators and tribe leaders can do this.",
    "Champs réservés au tribe leader": "These fields are reserved for the tribe leader",
    "Cet onglet d'administration ne vous est pas ouvert": "This administration tab is not open to you",
    "Hors de votre périmètre": "Outside your scope",
    "Tribe hors périmètre": "Tribe outside your scope",
    "Cette tribe n'est pas dans votre périmètre": "This tribe is not in your scope",
    "Cet utilisateur n'est pas dans votre périmètre": "This user is not in your scope",
    "Ce compte appartient à une autre tribe": "This account belongs to another tribe",
    "Ce compte n'est pas dans votre tribe.": "This account is not in your tribe.",
    "Cette squad n'est pas dans votre tribe.": "This squad is not in your tribe.",
    "Modification non autorisée": "You are not allowed to change this",
    "Suppression non autorisée": "You are not allowed to delete this",
    "L'organigramme est géré par le tribe leader": "The org chart is managed by the tribe leader",
    "Initiatives et OTD sont gérés par le tribe leader de la tribe":
        "Initiatives and OTDs are managed by the tribe's tribe leader",
    "Cet engagement appartient au leader de sa squad": "This commitment belongs to its squad's leader",
    "Cet engagement n'est pas posé sur votre squad": "This commitment is not set on your squad",
    "Seul l'administrateur peut déplacer une squad de tribe": "Only an administrator can move a squad to another tribe",
    "Seul un administrateur rétablit un administrateur.": "Only an administrator can restore an administrator.",
    "Seul un administrateur épingle un message global": "Only an administrator can pin a global message",
    "Seuls les leaders peuvent publier": "Only leaders can post",
    "Seuls un admin ou un tribe leader peuvent refuser un accès.": "Only an admin or a tribe leader can deny access.",
    "Épingler un message est réservé aux leaders": "Only leaders can pin a message",
    "Un tribe leader ne révoque pas un administrateur.": "A tribe leader cannot revoke an administrator.",
    # Steerco, a topic of its own run by Steerco leaders (ADR 0018).
    "Précisez la tribe de la plateforme": "Specify the platform's tribe",
    "Tribe introuvable": "Tribe not found",
    "Une squad concernée n'appartient pas à cette tribe": "A linked squad does not belong to this tribe",
    "Le Steerco ne vous est pas ouvert": "The Steerco is not open to you",
    "Réservé aux Steerco leaders": "Reserved for Steerco leaders",
    "Réservé aux Steerco leaders de cette tribe": "Reserved for this tribe's Steerco leaders",
    "Seuls l'administrateur et le tribe leader désignent les Steerco leaders":
        "Only the administrator and the tribe leader designate Steerco leaders",
    "Cette personne n'appartient pas à votre tribe": "This person does not belong to your tribe",
    "Seul l'administrateur retire au tribe leader sa désignation par défaut":
        "Only the administrator can withdraw the tribe leader's default designation",
    "Ce mois est déjà validé": "This month is already validated",
    "Rien à valider : le mois est vide": "Nothing to validate: the month is empty",
    "Indiquez le motif de la réouverture": "Give the reason for reopening",
    "Ce mois n'est pas validé": "This month is not validated",
    "Aucun destinataire : ajoutez-en dans les réglages d'envoi": "No recipient: add some in the sending settings",
    "Aucune plateforme dans la présentation": "No platform in the presentation",
    "Réservé aux Steerco leaders et aux contributeurs": "Reserved for the Steerco leaders and contributors",
    "Réservé aux Steerco leaders et aux contributeurs de cette plateforme":
        "Reserved for the Steerco leaders and the contributors of this platform",
    "Contributeur introuvable": "Contributor not found",
    "Plateformes invalides": "Invalid platforms",
    "Une plateforme n'appartient pas à cette tribe": "A platform does not belong to this tribe",
    "Vous ne gérez pas le télétravail de cette personne": "You do not manage the remote work of this person",
    "Période trop longue (93 jours au plus)": "Period too long (93 days at most)",
    "Lieu inconnu (remote ou onsite)": "Unknown place (remote or onsite)",
    "Le samedi et le dimanche ne se planifient pas": "Saturday and Sunday cannot be planned",
    "Ce mois a été modifié entre-temps : rechargez avant d'enregistrer":
        "This month was changed in the meantime: reload before saving",
    "Vous ne dirigez pas cette squad": "You do not lead this squad",
    "Vous ne faites pas le reporting de cette squad": "You do not report for this squad",
    "Vous ne gérez pas cette personne": "You do not manage this person",
    "Vous ne pouvez créer des utilisateurs que dans votre tribe": "You can only create users in your own tribe",
    "Vous ne pouvez modifier que votre tribe": "You can only edit your own tribe",
    "Vous ne pouvez pas attribuer ce rôle.": "You cannot assign this role.",
    "Vous ne pouvez pas déplacer un utilisateur hors de votre tribe": "You cannot move a user out of your tribe",
    "Vous ne pouvez pas révoquer votre propre accès.": "You cannot revoke your own access.",
    "Vous ne pouvez pas supprimer votre propre compte": "You cannot delete your own account",
    "Vous ne pouvez saisir que pour votre périmètre": "You can only enter data for your own scope",
    "Vous ne pouvez supprimer que vos messages": "You can only delete your own messages",
    "Vous ne pouvez supprimer que vos réponses": "You can only delete your own replies",
    "Vous ne pouvez valider que pour vos squads.": "You can only approve for your own squads.",
    "Vous ne pouvez éditer que votre squad": "You can only edit your own squad",

    # Accounts
    "Ce compte est déjà actif.": "This account is already active.",
    "Cette demande a déjà été traitée.": "This request has already been handled.",
    "Email déjà utilisé": "Email already in use",
    "Adresse email invalide": "Invalid email address",
    "Il doit rester au moins un administrateur actif.": "At least one active administrator must remain.",
    "Le compte de secours doit rester administrateur": "The break-glass account must stay an administrator",
    "Le compte de secours ne peut pas être désactivé.": "The break-glass account cannot be disabled.",
    "Le compte de secours ne peut pas être supprimé": "The break-glass account cannot be deleted",
    "Le compte de secours ne peut pas être tribe leader": "The break-glass account cannot be a tribe leader",
    "Un administrateur ne peut pas être nommé tribe leader": "An administrator cannot be made tribe leader",
    "Choisissez la squad d'accueil.": "Choose the home squad.",
    "Cette demande n'est pas pour votre tribe.": "This request is not for your tribe.",
    "Cette squad n'est pas dans cette tribe.": "This squad is not in this tribe.",
    "Réservé aux administrateurs.": "Administrators only.",
    "Choisissez la squad dont la personne sera contributrice.": "Choose the squad the person will contribute to.",
    "Au moins un scope est requis": "At least one scope is required",
    "Durée de validité invalide": "Invalid validity period",

    # Org, squads, tribes
    "Ce rattachement créerait une boucle": "This link would create a loop",
    "Nœud parent invalide": "Invalid parent node",
    "Un nœud ne peut pas être placé sous l'un de ses descendants": "A node cannot be placed under one of its descendants",
    "Un nœud ne peut pas être son propre parent": "A node cannot be its own parent",
    "Cette personne est déjà dans l'équipe": "This person is already on the team",
    "Indiquez l'email ou le nom de la personne": "Enter the person's email or name",
    "Le manager doit être un membre de la même squad": "The manager must be a member of the same squad",
    "La squad choisie n'appartient pas à cette tribe": "The chosen squad does not belong to this tribe",
    "Squad hors de cette tribe": "Squad outside this tribe",
    "Squad invalide pour cette tribe": "Invalid squad for this tribe",
    "Nom requis": "Name required",
    "Tribe requise": "Tribe required",
    "Précisez la tribe": "Specify the tribe",
    "Supprimez d'abord les OTD de cette tribe": "Delete this tribe's OTDs first",
    "Supprimez d'abord les initiatives de cette tribe": "Delete this tribe's initiatives first",
    "Supprimez ou déplacez d'abord les squads de cette tribe": "Delete or move this tribe's squads first",
    "Le budget n'est pas activé pour cette squad": "Budget is not enabled for this squad",

    # OTD, initiatives, jalons (docs/41)
    "Seul le tribe leader pose et modifie les OTD": "Only the tribe leader sets and edits OTDs",
    "Ce jalon porte déjà un OTD": "This milestone already carries an OTD",
    "Un OTD figé garde sa date d'engagement": "A frozen OTD keeps its committed date",
    "La date d'engagement est obligatoire": "The committed date is required",
    "Le motif d'annulation est obligatoire": "The cancellation reason is required",
    "Format inconnu": "Unknown format",
    "Ce tag est déjà utilisé par une autre initiative de cette tribe et de cette année":
        "This tag is already used by another initiative of this tribe and year",
    "Vous ne faites le reporting d'aucune squad de cette tribe": "You do not report for any squad of this tribe",
    "Un jalon ne change que pour une initiative de la même tribe et de la même année":
        "A milestone can only move to an initiative of the same tribe and the same year",
    "On ne fusionne que deux initiatives différentes de la même tribe et de la même année":
        "Only two different initiatives of the same tribe and year can be merged",
    "Cette initiative est déjà reconduite sur l'année suivante": "This initiative is already carried over to next year",
    "Cette initiative a des jalons : fusionnez-la dans une autre plutôt que de la supprimer":
        "This initiative has milestones: merge it into another one instead of deleting it",
    "Cette initiative n'est pas de la tribe de la squad": "This initiative is not in the squad's tribe",
    "Cette initiative n'est pas de l'année du jalon": "This initiative is not in the milestone's year",
    "Le mois n'est pas dans le trimestre du jalon": "The month is not in the milestone's quarter",
    "Ce jalon porte un engagement : le tribe leader doit d'abord le retirer":
        "This milestone carries a commitment: the tribe leader must remove it first",

    # Leaves
    "Cette absence a déjà été traitée": "This leave has already been handled",
    "La date de fin précède la date de début": "The end date is before the start date",
    "Plage trop large (max 1 an)": "Range too wide (1 year at most)",
    "Une journée ne peut pas être demi le matin ET l'après-midi":
        "A day cannot be a half day both in the morning AND the afternoon",
    "Une précision est requise pour ce type d'absence": "This leave type needs a detail",

    # Platforms and Steerco
    "La plateforme doit avoir un nom": "The platform needs a name",
    "Une plateforme porte déjà ce nom": "A platform already has this name",
    "Précisez la tribe de la plateforme, ou au moins une squad contributrice":
        "Specify the platform's tribe, or at least one contributing squad",
    "Une squad contributrice n'appartient pas à cette tribe": "A contributing squad does not belong to this tribe",

    # Reports, mail, exports
    "Adresse destinataire requise": "Recipient address required",
    "Aucun template PPTX configuré.": "No PPTX template configured.",
    "Generation PPTX indisponible (python-pptx non installe)": "PPTX export unavailable (python-pptx not installed)",
    "Génération PPTX indisponible (python-pptx non installé)": "PPTX export unavailable (python-pptx not installed)",
    "SMTP désactivé": "SMTP is disabled",
    "La destination a changé : saisissez de nouveau le mot de passe ou le secret.":
        "The destination changed: type the password or the secret again.",
    "La relance ne concerne que le rapport d'une tribe": "The reminder only applies to a tribe's report",
    "L'envoi de l'email a échoué (vérifiez la configuration SMTP)":
        "The email could not be sent (check the SMTP settings)",
    "SMTP non configuré (activez-le dans l'Administration)": "SMTP is not configured (turn it on in Administration)",
    "Export des logs désactivé": "Log export is disabled",
    "since_days : entre 1 et 365 jours": "since_days: between 1 and 365 days",
    "since_days : nombre de jours attendu": "since_days: a number of days is expected",
    "Aucune squad disponible pour le test": "No squad available for the test",
    "Aucune tribe à configurer": "No tribe to configure",

    # Administration, data, ops
    "Aucune simulation en cours": "No impersonation in progress",
    "Service désactivé": "Service disabled",
    "Certificat d'autorité requis (fichier ou texte).": "A certificate authority is required (file or text).",
    "Choisissez au moins un domaine à effacer": "Choose at least one area to erase",
    "Confirmation manquante : cette opération efface des données": "Confirmation missing: this operation erases data",
    "Ce fichier ne contient aucune table de l'application": "This file contains none of the application's tables",
    "Le fichier doit définir une tribe (onglet 'Tribe' rempli).": "The file must define a tribe (fill in the 'Tribe' tab).",

    # Messages raised as ValueError by helpers and passed on as the detail
    "Fichier invalide : ce n'est pas un .pptx exploitable.": "Invalid file: this is not a usable .pptx.",
    "Aucun certificat d'autorité trouvé dans le PEM fourni.": "No certificate authority found in the given PEM.",
    "Autorité de certification introuvable.": "Certificate authority not found.",
    "Format non supporte: fournissez un fichier .xlsx ou .yaml": "Unsupported format: provide a .xlsx or .yaml file",
    "La tribe n'a pas de nom : renseignez la colonne \"Nom de la tribe\" de l'onglet Tribe.":
        "The tribe has no name: fill in the \"Nom de la tribe\" column of the Tribe tab.",
    "Renseignez le nom de la plateforme (onglet 'Infos').": "Enter the platform name ('Infos' tab).",
    "Renseignez le mois du rapport en cours (onglet 'Infos', format AAAA-MM).":
        "Enter the current report month ('Infos' tab, YYYY-MM format).",
    # Backend audit fixes (access, accounts, personas, squads, tribes, initiatives, SCIM).
    "Vous n'êtes rattaché à aucune tribe.": "You are not attached to any tribe.",
    "Seul un administrateur rétablit ce compte.": "Only an administrator can reinstate this account.",
    "Seul un administrateur révoque ce compte.": "Only an administrator can revoke this account.",
    "Vous ne pouvez pas modifier les droits de votre propre persona":
        "You cannot change the rights of your own persona",
    "Seul un administrateur peut définir le mot de passe d'un compte":
        "Only an administrator can set the password of an account",
    "Cette squad porte des OTD : le tribe leader doit d'abord les retirer":
        "This squad has OTDs: the tribe leader must remove them first",
    "Seul un administrateur nomme le tribe leader d'une tribe": "Only an administrator names the tribe leader of a tribe",
    "Le tag ne peut pas être vide": "The tag cannot be empty",
    "Le titre ne peut pas être vide": "The title cannot be empty",
    ("Le statut d'un administrateur ne se change pas par SCIM : "
     "faites-le dans l'application."):
        "An administrator's status cannot be changed through SCIM: do it in the application.",
}

# Field labels used by writeguard in its messages ("Le champ « titre » ...").
_LABELS = {"titre": "title", "nom": "name", "texte": "text", "tag": "tag", "porteur": "owner",
           "unité": "unit", "commentaire": "comment", "fonction": "role", "libellé": "label"}


def _label(m: re.Match) -> dict:
    d = m.groupdict()
    if "label" in d:
        d["label"] = _LABELS.get(d["label"], d["label"])
    return d


# Messages built with values. Named groups are reused in the English template.
PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"^La tribe « (?P<t>.*) » n'a pas de licence active : rien ne peut y être ajouté\.$"),
     "The tribe \"{t}\" has no active licence: nothing can be added to it."),
    (re.compile(r"^Licence invalide : date « (?P<f>.+) » illisible$"), "Invalid licence: unreadable date \"{f}\""),
    (re.compile(r"^JSON illisible : (?P<err>.*)$", re.S), "Unreadable JSON: {err}"),
    (re.compile(r"^Ce fichier ne contient pas la tribe (?P<tribe>.+) \(tribes du fichier : (?P<names>.*)\)$", re.S),
     "This file does not hold the {tribe} tribe (tribes in the file: {names})"),
    (re.compile(r"^Étape encore utilisée par un projet : (?P<names>.*)$", re.S), "Stage still used by a project: {names}"),
    (re.compile(r"^Date invalide \((?P<field>.+)\) : AAAA-MM-JJ attendu$"), "Invalid date ({field}): YYYY-MM-DD expected"),
    (re.compile(r"^Fichier joint refusé \((?P<err>.*)\)$", re.S), "Attached file refused ({err})"),
    (re.compile(r"^Paramètre invalide : (?P<name>.+)$"), "Invalid parameter: {name}"),
    (re.compile(r"^D'autres modèles en dérivent : (?P<names>.*)$", re.S), "Other templates derive from it: {names}"),
    (re.compile(r"^Thème utilisé par : (?P<names>.*)$", re.S), "Theme used by: {names}"),
    (re.compile(r"^(?P<name>.+) n'a pas encore d'accès validé dans une tribe$"),
     "{name} has no validated access in a tribe yet"),
    (re.compile(r"^Le champ « (?P<label>.+?) » dépasse (?P<max>\d+) caractères \((?P<len>\d+)\)\.$"),
     "The \"{label}\" field is longer than {max} characters ({len})."),
    (re.compile(r"^Le champ « (?P<label>.+?) » ne peut pas être vide\.$"),
     "The \"{label}\" field cannot be empty."),
    (re.compile(r"^Le champ (?P<label>\S+) ne peut pas être vide$"),
     "The {label} field cannot be empty"),
    (re.compile(r"^Année invalide : (?P<val>.+)\.$"), "Invalid year: {val}."),
    (re.compile(r"^Cette clé d'API n'a pas le scope « (?P<scope>.+) »$"),
     "This API key does not have the \"{scope}\" scope"),
    (re.compile(r"^Rôle non autorisé \(autorisés : (?P<roles>.*)\)$"),
     "Role not allowed (allowed: {roles})"),
    (re.compile(r"^Ajout d'autorité impossible : (?P<err>.*)$", re.S),
     "Could not add the authority: {err}"),
    (re.compile(r"^Import impossible : (?P<err>.*)$", re.S), "Import failed: {err}"),
    (re.compile(r"^Fichier illisible : (?P<err>.*)$", re.S), "Unreadable file: {err}"),
    (re.compile(r"^(?P<max>\d+) engagements au plus par mois pour une squad : (?P<month>\S+) en compte déjà (?P<n>\d+) pour celle-ci$"),
     "{max} commitments per month at most for a squad: {month} already has {n} for this one"),
    (re.compile(r"^Une squad s'appelle déjà « (?P<name>.+) » dans cette tribe$"),
     "A squad named \"{name}\" already exists in this tribe"),
    (re.compile(r"^(?P<name>.+) n'appartient pas à la tribe de cette squad$"),
     "{name} does not belong to this squad's tribe"),
    (re.compile(r"^(?P<name>.+) est déjà tribe leader d'une autre tribe$"),
     "{name} is already tribe leader of another tribe"),
    (re.compile(r"^Période invalide : (?P<p>.+) \(attendu AAAA-MM\)$"),
     "Invalid period: {p} (expected YYYY-MM)"),
    (re.compile(r"^Le fournisseur d'identité a refusé la connexion \((?P<err>[^)]*)\)\.(?P<rest>.*)$", re.S),
     "The identity provider refused the sign-in ({err}).{rest}"),
    (re.compile(r"^Métadonnées SP invalides: (?P<err>.*)$", re.S), "Invalid SP metadata: {err}"),
    (re.compile(r"^L'envoi de l'email a échoué \(vérifiez la configuration SMTP\) : (?P<err>.*)$", re.S),
     "The email could not be sent (check the SMTP settings): {err}"),
    # Helpers' ValueError messages passed on as the detail.
    (re.compile(r"^Niveau de log invalide: (?P<level>.*)$"), "Invalid log level: {level}"),
    (re.compile(r"^Date de version illisible : (?P<val>.*)$"), "Unreadable version date: {val}"),
    (re.compile(r"^Onglets manquants dans le fichier : (?P<tabs>.*)\.$"), "Tabs missing from the file: {tabs}."),
    (re.compile(r"^Mois du rapport invalide : « (?P<p>.*) »\. Format attendu : AAAA-MM\.$"),
     "Invalid report month: \"{p}\". Expected format: YYYY-MM."),
    (re.compile(r"^Plateforme introuvable : « (?P<name>.*) »\. Vérifiez le nom exact dans l'app\.$"),
     "Platform not found: \"{name}\". Check the exact name in the app."),
    (re.compile(r"^Le mois (?P<p>.+) est validé : rouvrez-le avant de le modifier$"),
     "The month {p} is validated: reopen it before changing it"),
    (re.compile(r"^Ce mois a été modifié entre-temps par (?P<who>.+) : rechargez avant d'enregistrer$"),
     "This month was changed in the meantime by {who}: reload before saving"),
    (re.compile(r"^Envoi impossible : (?P<why>.*)$"), "Sending failed: {why}"),
    (re.compile(r"^Plateformes non validées : (?P<names>.*)$"), "Platforms not validated: {names}"),
    (re.compile(r"^Adresse invalide : (?P<a>.*)$"), "Invalid address: {a}"),
    # Outbound guard (netguard.py).
    (re.compile(r"^URL refusée \(nom introuvable\) : (?P<h>.*)$"), "URL refused (name not found): {h}"),
    (re.compile(r"^URL refusée \(adresse réservée\) : (?P<h>.*)$"), "URL refused (reserved address): {h}"),
    (re.compile(r"^Hôte refusé \(nom introuvable\) : (?P<h>.*)$"), "Host refused (name not found): {h}"),
    (re.compile(r"^Hôte refusé \(adresse réservée\) : (?P<h>.*)$"), "Host refused (reserved address): {h}"),
    (re.compile(r"^Plusieurs plateformes s'appellent « (?P<name>.*) »\. Renommez-en une pour lever l'ambiguïté\.$"),
     "Several platforms are named \"{name}\". Rename one to remove the ambiguity."),
]


def translate(detail: str) -> str:
    """English wording of a French detail, or the detail unchanged when unknown."""
    hit = EN.get(detail)
    if hit is not None:
        return hit
    for rx, tpl in PATTERNS:
        m = rx.match(detail)
        if m:
            return tpl.format(**_label(m))
    return detail
