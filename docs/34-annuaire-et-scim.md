# 34 - Annuaire d'entreprise et provisioning SCIM

> Public : administrateurs. Ce document décrit comment brancher l'application sur
> l'annuaire de l'entreprise, pour **chercher une personne** au moment de l'ajouter,
> et comment laisser le fournisseur d'identité **créer et désactiver les comptes**
> lui-même (SCIM 2.0).

## 1. Ce que l'annuaire apporte

Sans annuaire, on ajoute un membre d'équipe ou un compte en tapant son email et son
nom. Avec un annuaire configuré, un champ **« Rechercher dans l'annuaire »** apparaît :

| Écran | Ce que le choix remplit |
|---|---|
| Mes squads > Équipe (ajout d'un membre) | email, prénom, nom, et la fonction si le rôle est vide |
| Administration > Utilisateurs > Nouvel utilisateur | nom affiché, email |

Un compte s'affiche toujours par son nom, jamais par son adresse. Quand le SSO
(OIDC, SAML), SCIM ou l'import n'envoient pas de nom, il est tiré de l'email
(« jean.dupont@… » donne « Jean Dupont ») ; le vrai nom le remplace dès que le
fournisseur l'envoie, à la connexion suivante. Le nom se corrige aussi à la main
dans Administration > Utilisateurs. Avant la 3.2.2, l'adresse était enregistrée
comme nom, et les écrans montraient les uns par leur nom, les autres par leur
mail.

La recherche part dès deux caractères, après une courte pause de frappe. Chaque
personne trouvée indique sa fonction, son service, et « a un compte » quand un
compte existe déjà pour son email. Sans annuaire configuré, rien ne change à l'écran.

Quand une source ne répond pas, un non-administrateur lit seulement « annuaire
indisponible pour le moment » (depuis 5.5.0). Le message d'origine (hôte, port,
réponse du serveur) reste réservé aux administrateurs et au journal de
l'application : il décrivait l'infrastructure à n'importe quel utilisateur.

## 2. Les sources prises en charge

Plusieurs sources peuvent être actives en même temps. Elles sont interrogées en
parallèle (6 s par source, 8 s au total) et leurs réponses sont **fusionnées par
email** : la première source qui nomme une personne l'emporte, les autres complètent
les champs vides (une fonction lue dans l'AD complète une fiche Entra). Une source qui
échoue n'empêche pas les autres de répondre : l'écran dit laquelle n'a pas répondu.

Toutes les connexions vérifient le certificat du serveur avec les autorités de
**Administration > Autorités de certification** (un annuaire émis par une autorité
interne s'y importe). Aucun réglage ne désactive cette vérification.

### Microsoft Entra ID (Microsoft Graph)

1. Dans Entra ID : *Inscriptions d'applications > Nouvelle inscription*.
2. *Autorisations d'API > Microsoft Graph > Autorisations d'application* :
   `User.Read.All`, puis *Accorder le consentement administrateur*.
3. *Certificats et secrets* : créer un secret client.
4. Dans l'application : **Administration > Annuaire > Microsoft Entra ID**, saisir
   l'ID du tenant, l'ID client et le secret, activer, **Tester**.

La recherche porte sur `displayName`, `mail` et `userPrincipalName`, comptes actifs
seulement (`$search` avec `ConsistencyLevel: eventual`). Les hôtes Graph et
d'authentification se changent pour les clouds nationaux (US Gov, Chine).

### Active Directory

Un connecteur à part, parce qu'AD ne parle pas le même dialecte LDAP que les autres
annuaires : authentification par UPN, `sAMAccountName`, comptes désactivés marqués
dans `userAccountControl`. Ses réglages partent donc de valeurs AD et restent
distincts de ceux du connecteur LDAP : les deux peuvent être actifs à la fois.

| Champ | Exemple, ou valeur par défaut |
|---|---|
| URL | `ldaps://dc.corp.example:636` (`3269` pour le catalogue global, toute la forêt) |
| Compte de service | `svc-teamfollowup@corp.example` ou `CN=svc-teamfollowup,OU=Services,DC=corp,DC=example` |
| Base DN | `DC=corp,DC=example` |
| Filtre des utilisateurs | `(&(objectCategory=person)(objectClass=user)(mail=*)(!(userAccountControl:1.2.840.113556.1.4.803:=2)))` : personnes avec un email, comptes désactivés exclus |
| Attributs où chercher | `displayName,mail,userPrincipalName,sAMAccountName,givenName,sn` |

Quand AD refuse l'authentification, le test traduit le sous-code qu'il renvoie
(`data 52e` mot de passe incorrect, `775` compte verrouillé, `532` mot de passe expiré,
`533` compte désactivé, `525` compte introuvable...).

### LDAP (OpenLDAP, FreeIPA, 389 Directory Server...)

| Champ | Exemple |
|---|---|
| URL | `ldaps://ldap.corp.example:636` (ou `ldap://...:389` avec StartTLS) |
| Compte de service | `cn=svc,ou=services,dc=corp,dc=example` ; vide pour une connexion anonyme |
| Base DN | `ou=people,dc=corp,dc=example` |
| Filtre des utilisateurs | `(&(objectClass=person)(mail=*))` |
| Attributs où chercher | `displayName,cn,mail,givenName,sn,uid` |

Pour les deux connecteurs, la correspondance des attributs (nom, email, prénom, nom,
fonction, service) se règle pour les annuaires qui n'utilisent pas les noms usuels :
le test affiche une entrée brute avec tous ses attributs pour la remplir. Le texte
tapé est échappé avant d'entrer dans le filtre LDAP. Le mot de passe du compte de
service n'est jamais envoyé sur une connexion en clair : sans LDAPS ni StartTLS, la
recherche est refusée.

### Google Workspace

1. Dans Google Cloud : créer un compte de service et une clé JSON.
2. Dans la console d'administration Workspace : *Sécurité > Contrôle des accès et des
   données > Commandes des API > Délégation au niveau du domaine*, ajouter l'ID client
   du compte de service avec le scope
   `https://www.googleapis.com/auth/admin.directory.user.readonly`.
3. Dans l'application : coller la clé JSON, indiquer l'email d'un administrateur
   Workspace à emprunter, activer, **Tester**.

Les comptes suspendus ou archivés ne sont pas proposés.

## 3. L'écran Administration > Annuaire

La page est une liste en deux groupes : **Recherche de personnes** (Microsoft Entra ID,
Active Directory, LDAP, Google Workspace) et **Provisioning des comptes** (SCIM 2.0).
Chaque ligne donne le protocole, le point de connexion configuré et l'état (activé,
configuré mais désactivé, non configuré), avec un bouton **Configurer**.

**Configurer** ouvre une fenêtre construite comme celle du reporting Steerco : les
étapes à gauche, avec ce qui est déjà fait, l'étape courante à droite, puis Précédent,
Suivant et **Enregistrer**. Fermer sans enregistrer remet les réglages enregistrés.

| Connecteur | Étapes |
|---|---|
| Entra ID, Google Workspace | Prérequis, Connexion, Test, Activation |
| Active Directory, LDAP | Prérequis, Connexion, Recherche (base, filtre, correspondance des attributs), Test, Activation |
| Provisioning SCIM | Prérequis (par fournisseur : Entra ID, Okta, PingFederate, autre), URL, Comptes créés, Jeton, Activation, Test |

L'étape **URL** du SCIM montre et modifie l'**URL publique de l'application**, le
même réglage que les rappels OIDC et SAML (Administration > Authentification) :
l'URL SCIM en découle (`<URL publique>/scim/v2`), avec un bouton Copier.

### Le test d'une source de recherche

Trois tests : **Chercher un utilisateur** (la recherche des écrans), **Chercher un
groupe** (Graph `/groups`, groupes AD et LDAP, API Groups de Google, avec la permission
qu'il demande) et **Test personnalisé** (filtre, base, portée et attributs LDAP ; chemin
Graph ou Admin SDK), en lecture seule et sur le serveur configuré uniquement, réponse
affichée brute. Chacun détaille ses étapes, avec son résultat (OK,
avertissement, échec, ignorée), sa durée et ce qu'il faut corriger :

| Source | Étapes |
|---|---|
| Entra ID | configuration, jeton (avec les permissions qu'il porte réellement : un jeton sans `User.Read.All` est signalé avant que Graph ne réponde 403), recherche |
| Active Directory, LDAP | configuration, connexion et TLS, authentification, base de recherche, recherche (filtre exact envoyé, entrées sans email signalées), attributs (correspondances absentes de l'entrée signalées) |
| Google Workspace | clé du compte de service, administrateur, jeton, recherche |

Le test s'arrête à la première étape en échec. Il affiche ensuite les personnes
trouvées et, pour AD et LDAP, l'**entrée brute** de l'annuaire. **Copier le
diagnostic** met le résultat complet (JSON) dans le presse-papiers, pour un ticket.

### Le test du provisioning SCIM

Le fournisseur d'identité appelle l'application, et non l'inverse : le test vérifie
donc ce qu'il rencontrera. Activation, jeton (collez celui saisi chez le fournisseur :
le test dit s'il correspond au jeton en place), URL publique (HTTPS exigé par Entra et
Okta), persona et tribe des comptes créés. Il liste surtout les **derniers appels
reçus**, acceptés ou refusés avec la raison (provisioning désactivé, pas de jeton,
mauvais jeton), et les dernières modifications faites par SCIM. Un appel refusé ne
laisse aucune autre trace ; sans appel du tout, le fournisseur n'atteint pas l'URL
(pare-feu, proxy, DNS). Ces appels sont gardés en mémoire, par processus, depuis le
dernier démarrage.

## 4. Provisioning SCIM 2.0

Avec SCIM, c'est le fournisseur d'identité qui tient les comptes à jour : il crée le
compte quand on assigne l'application à quelqu'un, le met à jour quand l'annuaire
change, et le **désactive** quand la personne part ou n'est plus assignée. Ses
sessions ouvertes se terminent aussitôt.

### Mise en place

1. **Administration > Annuaire > Provisioning SCIM 2.0** : activer, choisir le
   persona et la tribe des comptes créés, **Générer le jeton**. Le jeton ne s'affiche
   qu'une fois ; seule son empreinte est conservée. En générer un nouveau révoque
   l'ancien.
2. Donner au fournisseur d'identité l'**URL du serveur SCIM** affichée
   (`https://<application>/scim/v2`) et le jeton.

**Entra ID** : *Applications d'entreprise > Nouvelle application > Créer votre propre
application* (hors galerie), puis *Provisionnement > Automatique* : URL du locataire =
l'URL SCIM, jeton secret = le jeton. Les correspondances par défaut conviennent
(`userPrincipalName` vers `userName`, `objectId` vers `externalId`).

**Okta** : application *SCIM 2.0 Test App (Header Auth)* ou intégration SCIM d'une
application maison, *Base URL* = l'URL SCIM, *Authorization* = `Bearer <jeton>`,
identifiant unique = `email`. Activer *Create Users*, *Update User Attributes* et
*Deactivate Users*.

**PingFederate** : connecteur SCIM de PingFederate (*SCIM Connector*). *Applications >
SP Connections > Create Connection*, type *Outbound Provisioning*, *SCIM Connector*.
Cible : *SCIM URL* = l'URL SCIM, *SCIM Version* 2.0, *Authentication Method* = *OAuth 2
Bearer Token* avec le jeton. Identifiant unique `userName` (ou email), *Remove User
Action* = *Disable*. Le canal lit la source (LDAP ou AD) et associe `userName`,
`emails`, `name.givenName`, `name.familyName`, `displayName`, `active`.

OneLogin, JumpCloud, PingOne et les autres connecteurs SCIM 2.0 se règlent de la même
façon.

### Ce que SCIM fait et ne fait pas

| Opération | Effet dans l'application |
|---|---|
| Créer (`POST /Users`) | Compte actif avec le persona et la tribe choisis ; les membres d'équipe déjà saisis avec cet email lui sont rattachés |
| Chercher (`GET /Users?filter=...`) | `userName`, `externalId`, `emails.value`, `id` avec `eq` |
| Mettre à jour (`PUT`, `PATCH`) | Nom, email, `externalId`, actif ou non (voir les règles ci-dessous) |
| `active: false` | Compte désactivé, sessions terminées (sauf un administrateur) |
| `active: true` | Rétablit un compte que SCIM avait désactivé ; laisse en attente un compte qui attend sa validation ; ne rétablit pas un compte révoqué dans l'application |
| Supprimer (`DELETE /Users`) | Compte **désactivé**, pas effacé : son historique reste |
| Groupes | Les tribes, en lecture seule ; les écritures sont refusées |

SCIM **ne change jamais le persona** d'un compte et ne peut pas créer
d'administrateur : un jeton volé ne donne pas l'administration.

**Le statut, depuis 5.5.0.** L'application garde le dernier mot :

- le statut d'un **administrateur** ne change jamais par SCIM (refus 403,
  « faites-le dans l'application ») : un jeton de provisioning ne peut pas mettre
  les administrateurs dehors ;
- une **révocation décidée dans l'application** (menu Accès) n'est pas défaite par
  un annuaire qui liste encore la personne comme active. SCIM ne rétablit qu'un
  compte qu'il a lui-même désactivé (lu dans le journal d'audit ; si le journal a
  été purgé, la décision de l'application est retenue) ;
- un compte **en attente de validation** n'entre pas par `active: true` tant que
  les réglages SSO exigent une validation (`require_approval`) : la demande reste
  dans le menu Accès. Le compte de secours
(break-glass) lui est invisible. Le persona et la tribe se règlent ensuite dans
**Administration > Utilisateurs**, comme pour tout compte.

Toutes les opérations SCIM sont tracées dans le journal d'audit (`scim.user_create`,
`scim.user_update`, `scim.user_status`, `scim.user_delete`).

## 5. Référence technique

| Élément | Où |
|---|---|
| Configuration (une entrée `app_settings['directory']`) | `backend/app/directoryconfig.py` |
| Connecteurs Entra, Active Directory, LDAP, Google et leur diagnostic | `backend/app/directory.py` |
| Recherche et écran d'administration | `backend/app/routers/directory.py` (`/api/directory/*`, `/api/admin/directory-config`, `.../test`, `.../scim-test`) |
| Serveur SCIM | `backend/app/routers/scim.py` (`/scim/v2`) |
| Identifiant SCIM du compte | colonne `users.scim_external_id` (migration `0042`) |
| Composant de recherche | `frontend/src/components/DirectorySearch.tsx` |
| Écran d'administration | `frontend/src/pages/admin/directory.tsx` |
| Tests | `backend/tests/test_directory.py`, `backend/tests/test_scim.py`, `frontend/src/components/DirectorySearch.test.tsx` |
