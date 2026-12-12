# djib-alertes

Bot qui surveille des sites d'offres d'emploi et d'appels d'offres concernant
**Djibouti** et envoie une notification **Telegram** dès qu'une **nouvelle**
offre correspond à vos mots-clés. Il tourne gratuitement sur GitHub Actions
toutes les 30 minutes.

```
🆕 [EMPLOI] Analyste Data Marketing
🏢 BCIMR
📍 Source : GoAfricaOnline
📅 Publiée : 12/12/2026 · ⏳ Limite : 31/12/2026
🔗 https://...
```

---

## 1. Installation sous Windows (PowerShell)

Prérequis : [Python 3.11+](https://www.python.org/downloads/windows/) (cochez
« Add python.exe to PATH ») et Git.

```powershell
cd "C:\Users\<vous>\Documents\bot Emploi\djib-alertes"

# Environnement virtuel
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

> Si PowerShell refuse d'exécuter `Activate.ps1` (« l'exécution de scripts est
> désactivée »), lancez une seule fois :
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`
> (ou utilisez directement `.\.venv\Scripts\python.exe` sans activer le venv).

```powershell
pip install -r requirements.txt

# Fichier de secrets local
Copy-Item .env.example .env
notepad .env
```

Vérifier que tout fonctionne :

```powershell
python -m pytest -q
python main.py --dry-run --all --source demo
```

---

## 2. Créer le bot Telegram

### 2.1 Obtenir le token avec @BotFather

1. Dans Telegram, ouvrez une discussion avec **@BotFather** (compte officiel,
   coche bleue).
2. Envoyez `/newbot`.
3. Donnez un **nom** affiché (ex. `Alertes Emploi Djibouti`), puis un
   **identifiant** qui doit finir par `bot` (ex. `djib_alertes_bot`).
4. BotFather répond avec un token du type
   `1234567890:AAH...xyz`. Copiez-le dans `.env` :
   ```
   TELEGRAM_BOT_TOKEN=1234567890:AAH...xyz
   ```
   ⚠️ Ce token donne le contrôle total du bot : ne le partagez jamais, ne le
   commitez jamais. En cas de fuite : `/revoke` auprès de BotFather.

### 2.2 Récupérer votre TELEGRAM_CHAT_ID

Un bot ne peut pas écrire à quelqu'un qui ne lui a jamais parlé :

1. Dans Telegram, cherchez votre bot (`@djib_alertes_bot`) et envoyez-lui
   **`/start`** (ou n'importe quel message).
2. Puis, au choix :

   **a) Avec le bot (le plus simple)**
   ```powershell
   python main.py --get-chat-id
   ```
   Affiche par exemple `TELEGRAM_CHAT_ID=987654321   (private — Votre Nom)`.

   **b) À la main avec `getUpdates`**
   ouvrez dans le navigateur (en remplaçant `<TOKEN>`) :
   ```
   https://api.telegram.org/bot<TOKEN>/getUpdates
   ```
   Dans le JSON, repérez `"chat":{"id":987654321, ...}`.
   Si la réponse est `{"ok":true,"result":[]}`, renvoyez un message au bot et
   rechargez la page.

3. Complétez `.env` :
   ```
   TELEGRAM_CHAT_ID=987654321
   ```

> Pour recevoir les alertes dans un **groupe** : ajoutez le bot au groupe,
> écrivez-y un message, relancez `--get-chat-id` (l'id d'un groupe est négatif,
> ex. `-1001234567890`). Pour un **canal** : ajoutez le bot comme
> administrateur.

### 2.3 Tester

```powershell
python main.py --test-telegram
```

Vous devez recevoir : « ✅ Test djib-alertes — Le bot @... fonctionne ».

### 2.4 (Optionnel) Alertes LinkedIn par e-mail – source `email_alerts`

Le bot ne se connecte **jamais** à LinkedIn. Il lit, en **lecture seule**, les
e-mails d'alerte que LinkedIn envoie à votre Gmail (aucun message n'est marqué
comme lu, déplacé ni supprimé) et en extrait les offres.

**a) Créer l'alerte sur LinkedIn** : faites une recherche d'emploi (ex. « data »,
lieu « Djibouti »), puis activez « Créer une alerte » / « Set alert ».

**b) Créer un mot de passe d'application Gmail** (Google refuse le mot de
passe normal pour IMAP) :

1. Allez sur https://myaccount.google.com/security
2. Activez la **Validation en deux étapes** si ce n'est pas déjà fait
   (obligatoire pour les mots de passe d'application).
3. Ouvrez https://myaccount.google.com/apppasswords (ou cherchez
   « Mots de passe des applications » dans la barre de recherche du compte).
4. Nom de l'application : `djib-alertes`, puis **Créer**.
5. Google affiche un code de 16 lettres (`abcd efgh ijkl mnop`) : copiez-le,
   il ne sera plus jamais réaffiché.
6. Dans `.env` :
   ```
   GMAIL_ADDRESS=vous@gmail.com
   GMAIL_APP_PASSWORD=abcd efgh ijkl mnop
   ```
   (les espaces sont acceptés). Ce mot de passe donne accès à toute la boîte :
   ne le partagez pas. Pour le révoquer : même page, icône corbeille.

**c) Vérifier qu'IMAP est actif** : Gmail → ⚙️ → *Voir tous les paramètres*
→ *Transfert et POP/IMAP* → *Accès IMAP* : activé (c'est le cas par défaut
sur les comptes récents).

**d) Activer la source** dans `config.yaml` (`email_alerts: enabled: true`) et
tester :
```powershell
python main.py --dry-run --all --source email_alerts
```

Les expéditeurs se règlent dans `config.yaml` (`senders`) : adresse, motif du
lien d'offre (expression régulière avec l'identifiant entre parenthèses) et
modèle d'URL propre. Par défaut : `jobalerts-noreply@linkedin.com` et
`jobs-noreply@linkedin.com`. Avec `skip_keywords: true`, les alertes (déjà
ciblées par vos critères LinkedIn) ne passent que par la liste `exclude`.

---

## 3. Utilisation

| Commande | Effet |
|---|---|
| `python main.py` | exécution normale : notifie les nouvelles offres correspondant aux mots-clés |
| `python main.py --seed` | enregistre toutes les offres actuelles comme vues, **sans notification** (premier lancement) |
| `python main.py --dry-run` | affiche ce qui serait envoyé ; n'envoie rien et n'écrit rien en base |
| `python main.py --dry-run --all` | comme si toutes les offres étaient nouvelles : pour tester le filtre et le format |
| `python main.py --source reliefweb` | n'exécute que cette source (même si elle est désactivée) ; répétable |
| `python main.py --preview 10` | affiche les 10 premières offres extraites par source (5 par défaut en dry-run) |
| `python main.py --test-telegram` | envoie un message de test |
| `python main.py --get-chat-id` | affiche les chat_id ayant écrit au bot |
| `python main.py --stats` | état des sources (offres vues, échecs, dernier succès) |
| `python main.py --summary-now` | envoie immédiatement le résumé quotidien (test) |
| `python main.py -v` | logs détaillés (raison de chaque offre retenue ou ignorée) |

### Fonctionnement

- **Identifiant unique** : hash de (source + URL normalisée — sans `utm_*`,
  `#fragment`, `www.`...), ou de (source + titre + date) quand l'URL n'est pas
  fiable. Mémorisé dans `data/seen.db` (SQLite).
- **Seed automatique** : une source exécutée pour la première fois enregistre
  ses offres existantes sans notifier. Ajouter une source ne provoque donc
  jamais une avalanche de messages.
- **Filtre** (`config.yaml`) : au moins un mot-clé de la catégorie dans le
  titre ou le résumé, et aucun mot de `exclude`.
  - insensible à la casse et aux accents : « données » = « donnees » ;
  - mots entiers : « port » ne déclenche pas sur « rapport » ou « transport » ;
  - pluriel en -s/-x accepté : « développeur » trouve « développeurs » ;
  - joker en fin de mot-clé : `enseign*` trouve enseignant, enseignante,
    enseignement… mais pas « renseignement » (le mot doit commencer là) ;
  - les **sigles en majuscules** de la config (`IT`, `BI`, `CCNA`) respectent
    la casse, sinon `IT` trouverait le mot anglais « it » partout ;
  - `{keyword: banque, title_only: true}` : mot-clé cherché dans le titre
    seulement (les autres regardent titre + résumé) ;
  - `match_all: true` dans une catégorie = tout recevoir.
- **Robustesse** : chaque source est isolée (une panne n'affecte pas les
  autres). Après 3 échecs consécutifs : **une seule** alerte
  « ⚠️ Source X en panne », puis « ✅ Source X rétablie » quand elle refonctionne.
- **Telegram** : ~1 message/seconde, reprise automatique en cas de limitation
  (429), messages trop longs découpés, HTML échappé dans tout ce qui vient des
  sites (titre, organisation, URL…). Au-delà de 20 offres dans une
  exécution : 19 messages individuels + 1 récapitulatif groupé. Une offre dont
  l'envoi échoue n'est pas marquée « vue » : elle est retentée au passage
  suivant, puis abandonnée (et loguée) après 3 échecs (`send_attempts`).
- **Politesse réseau** : User-Agent explicite, timeout 20 s, 2 tentatives max,
  1 à 2 s de pause entre deux requêtes vers un même site, respect de robots.txt.

### Ajouter une source

1. Créer `bot/sources/<nom>.py` avec une classe héritant de `Source`, décorée
   par `@register`, qui implémente `fetch() -> list[Offer]` (utiliser
   `self.http.get_json()` / `get_soup()` pour bénéficier de la politesse réseau).
2. Sauvegarder une page réelle dans `tests/fixtures/` et écrire
   `tests/test_<nom>.py`.
3. L'activer dans `config.yaml` → `sources: <nom>: {enabled: true}`.

---

## 4. Commandes Telegram et résumé quotidien

Le bot n'a pas de serveur permanent : les messages que vous lui envoyez sont lus
**à chaque exécution** (toutes les 30 min) via `getUpdates`. La réponse arrive
donc au plus tard ~30 min après (ou tout de suite : Actions → Run workflow).

| Commande | Effet |
|---|---|
| `/aide` | liste des commandes |
| `/stats` | offres vues, notifiées, écartées (aujourd'hui / 7 jours / total) |
| `/sources` | état de chaque source : dernier succès, échecs consécutifs, panne |
| `/recentes` | les 10 dernières offres notifiées, avec leur lien |
| `/motscles` | mots-clés actifs par catégorie (`(titre)` = cherché dans le titre seulement) |
| `/pause` | suspend les notifications d'offres ; les offres sont quand même mémorisées (rien n'est renvoyé à la reprise) et le résumé quotidien continue (« ⏸️ en pause ») |
| `/reprendre` | réactive les notifications |

Les commandes apparaissent dans le menu du bot (déclarées via `setMyCommands`).
Toute commande inconnue (ou tout texte) reçoit la réponse de `/aide`.

**Sécurité** : le bot est public, n'importe qui peut lui écrire. Seuls les
messages venant de `TELEGRAM_CHAT_ID` sont traités ; les autres sont ignorés
sans réponse et sans que leur contenu soit journalisé. Le dernier `update_id`
traité est mémorisé dans `seen.db` (jamais deux fois la même commande) et les
commandes de plus de 24 h sont ignorées.

**Résumé quotidien** (`daily_summary` dans `config.yaml`, 8 h par défaut) :
à chaque exécution, si l'heure de Djibouti est ≥ 8 h et que le résumé du jour
n'est pas encore parti, il est envoyé — un passage retardé ou sauté par GitHub
ne fait que décaler l'envoi. Contenu : offres notifiées sur 24 h par catégorie
(15 listées au maximum), offres écartées par le filtre, état des sources
(✅ / ⚠️ en panne depuis…). Test immédiat : `python main.py --summary-now`.

---

## 5. Structure

```
djib-alertes/
├── config.yaml          # catégories, mots-clés, sources activées, réglages
├── main.py              # point d'entrée (CLI)
├── bot/
│   ├── models.py        # Offer + calcul de l'uid
│   ├── storage.py       # SQLite (offres vues, état des sources)
│   ├── filters.py       # filtre mots-clés
│   ├── notifier.py      # Telegram
│   ├── runner.py        # orchestration d'une exécution
│   ├── commands.py      # commandes Telegram (/aide, /stats, /pause...)
│   ├── summary.py       # résumé quotidien
│   ├── logsafe.py       # logs masqués + heure de Djibouti
│   ├── timeutil.py      # fuseau UTC+3
│   ├── config.py        # lecture config.yaml / .env
│   └── sources/         # une source par fichier (+ base.py, registre)
├── tests/               # pytest (+ fixtures/ : pages réelles sauvegardées)
└── data/seen.db         # créé au premier lancement
```

---

## 6. Sources

État au 12/12/2026. Toutes respectent robots.txt (lecteur avec jokers `*`/`$`).

| Source | Catégorie | Méthode | Détail |
|---|---|---|---|
| ReliefWeb (`reliefweb`) | emploi | HTML (API si `RELIEFWEB_APPNAME`) | `reliefweb.int/jobs?advanced-search=(C77)` ; l'API v2 exige un appname approuvé |
| Michael Page Africa (`michaelpage`) | emploi | HTML | seules les offres situées à Djibouti sont gardées |
| BCIMR (`bcimr`) | emploi | HTML | section « Offre d'emploi » de `bcimr.dj/actualites` |
| LesOpportunités (`lesopportunites`) | emploi + appel d'offres | RSS | `lesopportunites.com/pays/djibouti/feed/`, type lu dans l'URL |
| Banque mondiale (`worldbank`) | appel d'offres | API JSON | `search.worldbank.org/api/v2/procnotices`, hors « Contract Award » |
| Banque Islamique de Développement (`isdb`) | appel d'offres | HTML | `isdb.org/project-procurement/tenders?loc=DJ`, avis non clos |
| Alertes e-mail (`email_alerts`) | emploi | IMAP Gmail (lecture seule) | alertes LinkedIn reçues par e-mail ; désactivée tant que Gmail n'est pas configuré |

Un parser qui ne reconnaît plus la page lève `SourceParseError` (compté comme
une panne → alerte ⚠️ après 3 échecs) au lieu de renvoyer 0 offre en silence.

### Sources écartées

| Source | Raison |
|---|---|
| GoAfricaOnline | **désactivée** (`enabled: false`) : bloquée depuis GitHub Actions (HTTP 403 sur les serveurs de GitHub), fonctionne seulement en local. Le code reste disponible : `python main.py --dry-run --source goafricaonline` |
| UNjobs | robots.txt interdit tous les robots non listés (`User-agent: *` / `Disallow: /`) + challenge Cloudflare (403) |
| UNGM | robots.txt et pages répondent 403 (accès automatisé refusé) |
| PNUD Djibouti – Acquisitions | page d'information statique, sans liste d'avis ; les avis sont sur `procurement-notices.undp.org`, interdit par robots.txt (`Disallow: /`) |
| Banque Africaine de Développement | challenge Cloudflare (403), robots.txt inaccessible |
| Journal officiel (journalofficiel.dj) | rubrique BOAMP « Section en construction » depuis 2023, flux RSS vide ; le reste = textes juridiques |
| CAC International Bank | protection anti-bot Sucuri (challenge JavaScript) : nécessiterait Playwright |
| Banque Centrale de Djibouti | répond 406 « Not Acceptable » à notre User-Agent |
| EDD (Électricité de Djibouti) | certificat SSL invalide |
| DPFZA / Port de Djibouti / SGTD (sgtd-terminal.com) | aucune page carrières ou recrutement trouvée |
| Djibouti Telecom | aucune page carrières (`/recrutement/` → 404) |
| Université de Djibouti | aucune page recrutement trouvée, pas de flux RSS |
| École de Management de Djibouti | aucun site officiel trouvé (emd.dj inexistant) |
| ANE / ANEFIP | anefip.dj = « Index of / » (site vide) ; aucun site ANE trouvé |
| La Nation | flux RSS = actualités uniquement, pas de rubrique annonces |

---

## 7. Déploiement GitHub Actions

Le workflow `.github/workflows/check.yml` lance `python main.py` toutes les
30 minutes (GitHub peut décaler de quelques minutes) et à la demande.

- **Python 3.11** avec cache pip ; `concurrency` empêche deux exécutions simultanées.
- **Persistance** : après chaque exécution, `data/seen.db` est commité **seulement
  s'il a changé**, avec `[skip ci]` dans le message.
- **Heure de Djibouti** (UTC+3) dans les logs, les messages et les commits.
- **Logs publics** : chaque ligne de log passe par un filtre qui remplace par
  `***` le token Telegram (et tout ce qui y ressemble), le chat_id, l'adresse et
  le mot de passe Gmail — en plus du masquage automatique de GitHub.

### Secrets

*Settings → Secrets and variables → Actions → New repository secret* :

| Nom | Obligatoire | Valeur |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | oui | token donné par @BotFather |
| `TELEGRAM_CHAT_ID` | oui | votre chat_id (`python main.py --get-chat-id`) |
| `GMAIL_ADDRESS` | non | adresse Gmail (source `email_alerts`) |
| `GMAIL_APP_PASSWORD` | non | mot de passe d'application (§2.4) |
| `RELIEFWEB_APPNAME` | non | appname ReliefWeb approuvé (mode API) |

Un secret optionnel absent = la source correspondante est ignorée sans erreur.

### Anti-désactivation (60 jours)

GitHub désactive les workflows planifiés d'un dépôt public après 60 jours sans
activité. Le workflow s'en protège lui-même : si le dernier commit date de
**25 jours ou plus**, il met à jour `data/keepalive.txt` et le commite.
Comme chaque nouvelle offre provoque déjà un commit de `seen.db`, ce commit de
maintenance n'apparaît que lors des périodes creuses (au plus ~1 par mois), et
la marge de 35 jours couvre largement une panne passagère.

### Voir, lancer, mettre en pause

- **Voir les exécutions** : onglet **Actions** du dépôt → « Veille emploi
  Djibouti » → cliquer une exécution → job `check` → étape « Lancer le bot »
  pour lire le log (sources, offres trouvées, envois).
- **Lancer manuellement** : Actions → « Veille emploi Djibouti » → bouton
  **Run workflow** (cochez « Simulation » pour un essai sans envoi, ou
  « message de test Telegram » pour vérifier les secrets).
- **Mettre en pause** : Actions → « Veille emploi Djibouti » → menu **⋯** en
  haut à droite → **Disable workflow**. Pour reprendre : même menu → **Enable
  workflow**. (Une source précise : `enabled: false` dans `config.yaml`.)

### Vérifier qu'aucun secret n'est publié

```powershell
git check-ignore -v .env      # doit afficher : .gitignore:2:.env  .env
git ls-files                  # liste exacte des fichiers publiés
```
