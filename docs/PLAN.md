# Plan d'implémentation — wazo-dialplan-switch

> **État (2026-12-31)** : phases 1 à 4 implémentées, 81 tests verts (dont 16 contre le code réel de
> wazo-confd / xivo-dao 26.10). Phases 0 (V1–V6, V10, V11) et 5 : à faire sur la stack du demandeur,
> voir « Checks on a real stack » dans le README. Écarts avec ce plan : `features_context` et
> `check_tenant` sont configurables ; le préfixe par défaut est `*79` ; le stockage garde
> `action/actionarg1/actionarg2` (colonnes `dialaction`) plutôt que le JSON de l'API.

Plugin `wazo-confd` + dialplan Asterisk fourni par le plugin. Aucune modification du cœur de la stack.
Version Wazo minimale visée : **26.10** (comme `wazo-schedule-holidays`). Licence GPL-3.0+.

## 1. Objectif et périmètre

Un **switch** est une ressource à 3 positions. Chaque position est une destination d'appel (n'importe
quel type de destination confd). Un switch est la destination d'une ou plusieurs SDA (incalls).
N'importe quel poste qui compose le code `exten` du switch passe à la position suivante
(1 → 2 → 3 → 1). La LED d'une touche BLF reflète la position.

| Position | Usage typique | LED visée |
|---|---|---|
| 1 | Normal / jour | éteinte (état `NOT_INUSE`) |
| 2 | Nuit | fixe (état `INUSE`) |
| 3 | Fermeture exceptionnelle | clignotante (état `RINGING`) |

Décisions du demandeur (conversation du 2026-12-31) :

- Le switch est **exclusif** : si la SDA a un schedule, le schedule est évalué avant. Schedule fermé =
  destination « fermé » native ; schedule ouvert = le switch s'applique. Pas de mode « auto ».
- Cycle sur une seule touche. N'importe quel poste peut basculer (pas de PIN).
- N'importe quel type de destination pour les 3 positions.
- API REST uniquement. Intégration Portal : plus tard. Pas d'écran dans wazo-ui.
- Groupes appelés par leur numéro interne : **v2**.
- Les destinations des positions ne sont visibles que dans l'API du plugin (pas dans l'UI native de la SDA).

Hors périmètre v1 : lecture/écriture de la position par l'API (voir §9), groupes par numéro interne,
PIN, UI, mode auto.

## 2. Faits vérifiés (code wazo-platform, branche master consultée le 2026-12-31)

| # | Fait | Source |
|---|---|---|
| F1 | Dialplan SDA : `check_schedule` (AGI) puis, si `closed`, destination « fermé », sinon destination normale via `Gosub(forward,s,1(action,arg1,arg2))` puis `Hangup()`. | `wazo-asterisk-config/dialplan/extensions_lib_did.conf` |
| F2 | Le contexte `forward` fait `Goto(${action},1)`. L'action `extension` fait `Goto(arg2=contexte, arg1=exten, 1)`. L'action `custom` fait `Exec(commande)` puis `Hangup`. | `extensions_lib_subr.conf:80-88,171-182` |
| F3 | Type de destination `extension` : `exten` (`^[0-9*#]{1,255}$`) et `context` (`^[a-zA-Z0-9_-]{1,79}$`). Accepté pour les incalls (validateur `'extension': []`). **`exten` ne peut pas contenir de lettre** (donc pas de `s`). | `wazo-confd/helpers/destination.py` |
| F4 | Schéma de destination confd réutilisable : `DestinationField` + `DestinationValidator` (qui lit `destination.action`, `actionarg1`). Un destination « fermé » du schedule et celle des incalls utilisent ce mécanisme. | idem |
| F5 | Table `dialaction` : colonnes `action`, `actionarg1`, `actionarg2`. | `xivo-dao/alchemy/dialaction.py` |
| F6 | Une touche de fonction `custom` (champ `exten`) génère le hint `exten = <exten>,hint,Custom:<exten>`. Une touche `custom` avec `blf` donne le type `blf` au téléphone, sinon `speeddial`. | `confgend/hints/adaptor.py`, `confd/plugins/device/funckey.py` |
| F7 | **La requête des hints `custom` joint sur le template privé de l'utilisateur** (`func_key_private_template_id`). | `xivo-dao/resources/func_key/hint_dao.py:142-165` |
| F8 | Wazo pilote déjà des LED par `Set(DEVICE_STATE(Custom:<exten>)=INUSE|NOT_INUSE)` (bsfilter). | `extensions_lib_features.conf` |
| F9 | `extensions.d/01-wazo.conf` contient `#include extensions_extra.d/*`. | `wazo-asterisk-config` |
| F10 | Les notifiers confd déclenchent le rechargement du dialplan avec `send_sysconfd_handlers(['dialplan reload'])`. | `confd/plugins/func_key/notifier.py`, etc. |
| F11 | confd s'exécute en `www-data` ; un plugin confd s'installe avec `wazo/rules` + `plugin.yml`. | `wazo-schedule-holidays/docs/PLAN.md`, `wazo/rules` |
| F13 | Les incalls chargent la destination avec `IncallSchema` (`DestinationField`), puis `Dialaction(**form['destination'])`, validée par `DestinationValidator().validate(incall.destination)`. `Dialaction` expose `type`/`subtype` (setters qui fabriquent `action`), `actionarg1`, `actionarg2` et **`gosub_args`** = `"action,arg1,arg2"`, la chaîne passée à `Gosub(forward,…)`. | `confd/plugins/incall/{middleware,validator}.py`, `xivo-dao/alchemy/dialaction.py` |
| F14 | La validation d'une destination d'incall ne contrôle **pas** le tenant de la cible : `GetResource('actionarg1', dao.get, …)` appelle `dao.get(id)` sans `tenant_uuids`. | `helpers/destination.py` (`DestinationValidator`) |
| F15 | Unicité d'une extension : par couple `(exten, context)` seulement (`ExtenAvailableOnCreateValidator`). Pas de contrôle global ni contre les motifs de `feature_extension`. | `confd/plugins/extension/validator.py` |
| F16 | Codes de fonction par défaut (`feature_extension`) : `*9`, `*10`, `_*11.`, `*20`, `_*21.`–`_*23.`, `*25`–`*27`, `_*30.`–`_*32.`, `*36`, `_*37.`, `_*41.`, `*48378`, `_*50.`–`_*52.`, **`_*735.`**, `_*8.`, `*90`–`*93`, `_*9x.`, `*98`, `_*99.`. Le préfixe `*79` n'est couvert par aucun motif par défaut. Ces codes sont modifiables par l'admin. | `xivo-manage-db/populate/populate.sql` |
| F12 | Provd Yealink ne gère que `speeddial`, `blf`, `park`. | `wazo-provd-plugins/plugins/wazo_yealink/common/common.py:159-170` |

## 3. À vérifier sur une vraie stack (phase 0, bloquant)

Pas de sandbox : ces vérifications se font sur la stack du demandeur, hors production.

| # | À vérifier | Si non |
|---|---|---|
| V1 | Le contexte `xivo-features` (ou un autre contexte) est inclus par les contextes des utilisateurs, et une extension ajoutée dans `extensions_extra.d` à ce contexte est composable depuis un poste (`dialplan show`). | Choisir un autre contexte d'accueil ; sinon revoir l'option (le contexte d'un tenant n'est pas connu du plugin). |
| V2 | Une touche `custom` + `blf` dans le template **privé** d'un utilisateur génère le hint `Custom:<exten>` ; avec un template **partagé**, le hint est-il généré ? (F7) | Documenter « affecter la touche par utilisateur ». |
| V3 | `DEVICE_STATE(Custom:...)` avec `NOT_INUSE` / `INUSE` / `RINGING` produit bien repos / fixe / clignotant sur Yealink, Snom, Fanvil (voir §8). | Revoir la table de positions (ex. ne garder que 2 états visibles). |
| V4 | L'état `Custom:` survit à un redémarrage d'Asterisk. | Resynchroniser les états au démarrage (script d'install / unit systemd) — à concevoir seulement si V4 échoue. |
| V5 | `WAZO_TENANT_UUID` est posée sur un canal poste, au moment où il compose le code. | Isolation inter-tenant autrement (voir §6.4). |
| V6 | `www-data` peut écrire un fichier lu par Asterisk. Choix retenu : fichier dans `/var/lib/wazo-dialplan-switch/` (propriétaire `www-data`, mode 644) + lien symbolique dans `extensions_extra.d`, créé par `rules install` (root). Vérifier qu'Asterisk suit le lien. | Autre emplacement, ou copie par un hook root. |
| V7 | **Résolu par lecture (F13).** Le schéma charge la destination en dict ; `Dialaction(**dict)` construit l'objet, `DestinationValidator` le valide, `gosub_args` donne les arguments du `Gosub`. Le JSON stocké est celui de l'API confd, rechargé de la même façon. | — |
| V8 | **Résolu par lecture (F14).** confd ne contrôle pas le tenant de la cible d'une destination d'incall. Décision demandée au §12 (parité avec confd, ou contrôle renforcé). | — |
| V9 | **Résolu par lecture (F15, F16).** Préfixe par défaut `*79`. Les codes de fonction étant modifiables, le plugin contrôle à la création que `exten` ne correspond à aucun `feature_extension` (littéral ou motif `_…`) ni à une extension existante, quel que soit le contexte. Nécessite un petit comparateur de motifs Asterisk (`X Z N [..] .`) dans le cœur, avec tests. | — |
| V11 | Virgules dans les arguments : `gosub_args` ne les échappe pas, or notre dialplan est statique alors qu'agid passe les valeurs par variables. Tester une destination `custom` ou `sound` dont l'argument contient `,` ou `;`. | Échapper (`\,`) ou passer par `Set(__VAR=…)` ; sinon refuser ces valeurs en v1. |
| V10 | Une destination supprimée (utilisateur effacé) : comportement de `forward` si la cible n'existe plus. | Documenter. |

## 4. Architecture

```
wazo-dialplan-switch/
  wazo/plugin.yml          namespace mwolff44, min_wazo_version 26.10
  wazo/rules               build/package/install/uninstall (modèle schedule-holidays)
  setup.py                 entry point wazo_confd.plugins
  etc/wazo-confd/conf.d/dialplan-switch.yml
  wazo_dialplan_switch/
    storage.py             JSON : 1 fichier par switch      (sans import Wazo)
    dialplan.py            génération du fichier .conf       (sans import Wazo)
    service.py             règles métier, verrou, reload     (dépendances injectées)
    schema.py              marshmallow + DestinationField    (Wazo)
    resources.py           ressources Flask-RESTful          (Wazo)
    plugin.py              enregistrement des routes         (Wazo)
    api.yml                spec OpenAPI du plugin
  tests/                   unitaires (cœur) + contrat (HTTP)
```

Principe repris de `wazo-schedule-holidays` : le cœur (`storage`, `dialplan`, `service`) n'importe rien de
Wazo ; seuls `plugin`, `resources`, `schema` touchent `wazo_confd` / `xivo_dao`.

## 5. Modèle de données

Un fichier `/var/lib/wazo-dialplan-switch/<id>.json` par switch :

```json
{
  "version": 1,
  "id": 1,
  "tenant_uuid": "…",
  "label": "Standard",
  "exten": "*7001",
  "positions": [
    {"type": "user", "user_id": 12},
    {"type": "voicemail", "voicemail_id": 3},
    {"type": "sound", "filename": "fermeture"}
  ]
}
```

- `id` : entier **global** (tous tenants confondus, car le dialplan Asterisk est global), plus petit
  libre. Il sert de clé AstDB et d'`exten` de routage.
- `exten` : **généré** par le plugin = `exten_prefix` + `id` (jamais fourni par l'appelant). Un id global
  unique garantit un code unique entre tenants. `exten_prefix` est dans
  `etc/wazo-confd/conf.d/dialplan-switch.yml` ; valeur par défaut `*79` (V9, F16). Elle doit
  commencer par `*` pour ne pas heurter les numéros internes.
- `positions` : exactement 3 destinations, au format JSON de l'API confd. Elles sont rechargées par
  `DestinationField` pour obtenir `action/actionarg1/actionarg2`.
- Écriture atomique (fichier temporaire + `rename`) sous verrou, comme `wazo-schedule-holidays`.

## 6. Dialplan généré

Fichier unique `/var/lib/wazo-dialplan-switch/dialplan.conf` (lien dans `extensions_extra.d`),
régénéré en entier à chaque écriture, puis `dialplan reload` (F10).

### 6.1 Routage (destination de la SDA)

La SDA pointe sur `{"type":"extension","exten":"<id>","context":"wazo-switch"}` (F3 : `exten` numérique).

```
[wazo-switch]
exten = <id>,1,Set(WAZO_SWITCH_POS=${DB(wazo-switch/<id>)})
same  =      n,GotoIf($["${WAZO_SWITCH_POS}" = "2"]?pos2)
same  =      n,GotoIf($["${WAZO_SWITCH_POS}" = "3"]?pos3)
same  =      n,Gosub(forward,s,1(<action1>,<arg1_1>,<arg2_1>))
same  =      n,Hangup()
same  =      n(pos2),Gosub(forward,s,1(<action2>,…))
same  =      n,Hangup()
same  =      n(pos3),Gosub(forward,s,1(<action3>,…))
same  =      n,Hangup()
```

Une valeur absente ou inconnue en AstDB = position 1. Les arguments sont échappés pour le dialplan
(virgules, `;`, `)`).

### 6.2 Bascule (code composé par le poste)

Dans le contexte retenu en V1 :

```
exten = <exten>,1,<contrôle de tenant si V5>
same  =        n,Set(WAZO_SWITCH_POS=${DB(wazo-switch/<id>)})
same  =        n,Set(WAZO_SWITCH_POS=$[${IF($["${WAZO_SWITCH_POS}" = ""]?1:${WAZO_SWITCH_POS})} % 3 + 1])
same  =        n,Set(DB(wazo-switch/<id>)=${WAZO_SWITCH_POS})
same  =        n,GotoIf($["${WAZO_SWITCH_POS}" = "2"]?inuse)
same  =        n,GotoIf($["${WAZO_SWITCH_POS}" = "3"]?ring)
same  =        n,Set(DEVICE_STATE(Custom:<exten>)=NOT_INUSE)
same  =        n,Goto(end)
same  =        n(inuse),Set(DEVICE_STATE(Custom:<exten>)=INUSE)
same  =        n,Goto(end)
same  =        n(ring),Set(DEVICE_STATE(Custom:<exten>)=RINGING)
same  =        n(end),Answer()
same  =        n,Playback(beep)
same  =        n,Hangup()
```

L'état LED et la position sont écrits au même endroit : pas d'écart possible hors redémarrage (V4).

### 6.3 Hint

Le hint `Custom:<exten>` est produit par la stack (F6) quand l'admin affecte la touche `custom`+`blf`
à l'utilisateur. Le plugin **n'écrit aucun hint**. Le code de la touche est celui du switch.

### 6.4 Isolation inter-tenant

Le dialplan est global à Asterisk : un poste d'un autre tenant pourrait composer le code. Contrôle dans
la bascule : comparer `${WAZO_TENANT_UUID}` au `tenant_uuid` du switch, sinon `Hangup()` (V5).
Même contrôle au routage n'est pas utile (seule la SDA du tenant y mène).

## 7. API REST

Préfixe `/api/confd/1.1`. En-tête `Wazo-Tenant` géré comme les autres ressources confd.

| Route | ACL |
|---|---|
| `GET /dialplan-switches` | `confd.dialplan_switches.read` |
| `POST /dialplan-switches` | `confd.dialplan_switches.create` |
| `GET /dialplan-switches/{id}` | `confd.dialplan_switches.{id}.read` |
| `PUT /dialplan-switches/{id}` | `confd.dialplan_switches.{id}.update` |
| `DELETE /dialplan-switches/{id}` | `confd.dialplan_switches.{id}.delete` |

Corps : `label`, `positions` (liste de 3 destinations confd). `exten` n'est **pas** accepté en entrée.
Réponses : tout ce qui est stocké + `id`, `tenant_uuid`, `exten` (en lecture seule) + `routing` (la destination à donner à la SDA : `{"type":"extension",…}`),
pour que l'appelant n'ait pas à la reconstruire.

Validations :

1. `positions` : exactement 3 ; chaque destination via `DestinationField` + `DestinationValidator` (F4).
2. `exten` généré : à la création, vérifier qu'il ne correspond à aucun `feature_extension` (littéral ou
   motif) ni à aucune extension existante, tous contextes confondus (V9). S'il est pris, l'id suivant est essayé.
3. Accès au switch limité au tenant (récursif comme `schedule`, cf. PLAN de `wazo-schedule-holidays` §0.3).
4. Tenant des ressources référencées : même comportement que les incalls de confd (F14), sauf décision contraire (§12).
5. `DELETE` : refus si une SDA utilise encore le switch ? **Non vérifiable simplement** (la destination
   est dans `dialaction`) → v1 : pas de contrôle, documenté. À revoir si besoin.

`api.yml` est exposé avec l'API du plugin (`GET /api/confd/1.1/api/api.yml`).

## 8. Matériel

LED selon l'état du hint, côté téléphone (§ réponse du 2026-12-31 : sources tierces, non officielles) :
repos = vert fixe ou éteint, en ligne = rouge fixe, sonnerie = rouge clignotant. Protocole de test V3 :
1 modèle haut de gamme de chaque marque ; noter par position : couleur, fixe/clignotant, délai de
rafraîchissement ; essayer `features.blf_led_mode` (Yealink) et le réglage `DssKey LED Setting` (Fanvil X).
Le résultat modifie la table du §1 si une marque ne distingue pas 2 des 3 états.

## 9. Observabilité en console Asterisk

Commandes standard d'Asterisk (à confirmer sur la stack en phase 5) :

| Commande | Ce qu'elle montre |
|---|---|
| `database show wazo-switch` | Position de chaque switch (`/wazo-switch/<id> : 1\|2\|3`) |
| `database put wazo-switch <id> 2` | Forcer une position (dépannage) |
| `devstate list` / `core show hints` | État du hint `Custom:<exten>` = ce que voit la LED |
| `dialplan show wazo-switch` | Routage généré (3 destinations par switch) |

Un écart entre la position AstDB et l'état du hint ne peut venir que d'un redémarrage (V4) ou d'une
modification manuelle.

## 10. Limites assumées de la v1

- La position n'est pas lisible/écrivable par l'API (écrire l'AstDB depuis confd n'est pas vérifié ;
  la bascule se fait par le poste). À étudier en v1.1 (AMI ou `wazo-calld`).
- Les destinations disparues (utilisateur supprimé…) ne sont pas détectées (V10).
- Le switch n'apparaît pas dans l'UI native de la SDA.
- Groupes par numéro interne : v2.

## 11. Phases

| Phase | Contenu | Critère de fin |
|---|---|---|
| 0 | V1 à V10 (lecture de code pour V7–V9 ; stack de test pour V1–V6, V10) | Tableau §3 rempli, plan ajusté |
| 1 | Squelette : `plugin.yml`, `rules`, `setup.py`, conf confd, package vide chargé par confd | Installation par `wazo-plugind-cli` sans erreur, routes vides |
| 2 | Cœur : `storage`, `dialplan` + tests unitaires (golden file du `.conf`, échappement, 3 positions, cas limites) | Tests verts, aucun import Wazo |
| 3 | `service` : verrou, écriture atomique, génération, notification reload ; validation des destinations | Tests unitaires avec dépendances factices |
| 4 | `schema`, `resources`, `plugin`, `api.yml`, ACL ; tests de contrat HTTP | CRUD complet, erreurs 400/404/409 correctes |
| 5 | Validation bout en bout sur stack : SDA avec/sans schedule, bascule par un poste, LED sur 3 marques, redémarrage Asterisk, 2 tenants | Check-list signée |
| 6 | README (installation, exemple `curl` incluant l'affectation de la touche `custom`+`blf`), CHANGELOG, tag | Installable depuis le dépôt git |

## 12. Questions restantes

1. **Tenant des destinations (F14)** : parité avec les incalls de confd (aucun contrôle), ou contrôle
   renforcé ? Le contrôle renforcé exige un appel DAO par type de destination avec `tenant_uuids` ;
   je n'ai pas vérifié que tous les DAO l'acceptent. Proposition : parité en v1, documentée.

## 13. Décisions du demandeur (2026-12-31)

1. `exten` **généré** (préfixe + id global), jamais saisi : exigence multitenant.
2. Bip de confirmation après la bascule : accepté.
3. Nom `wazo-dialplan-switch`, namespace `mwolff44`, route `/dialplan-switches` : accepté.
4. Position non exposée par l'API en v1 ; consultable en console Asterisk (§9).
