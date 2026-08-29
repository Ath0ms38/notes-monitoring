# Mail Monitoring → Discord

Surveillance d'une boîte mail **IMAP** (Mail TNCY / Mail UL) qui envoie une
**notification Discord via webhook** dès qu'un nouveau message arrive.

- Détection quasi instantanée grâce à **IMAP IDLE** (repli automatique en polling)
- Suivi par **UID IMAP** : lire un mail depuis le webmail ou le téléphone ne crée
  ni doublon ni notification manquée
- Notification riche : expéditeur, objet, date, destinataires, pièces jointes,
  extrait du corps du message
- Filtres optionnels par expéditeur / objet
- Image Docker publiée automatiquement sur GHCR à chaque push

## Configuration du compte

Paramètres issus de la fiche de rentrée Télécom Nancy :

| | Mail TNCY (défaut) | Mail UL |
|---|---|---|
| Webmail | https://roundcube.telecomnancy.eu/ | https://mail.univ-lorraine.fr |
| IMAP | `imap.telecomnancy.eu` — SSL/TLS, port 993 | `imap.etu.univ-lorraine.fr` — SSL/TLS, port 993 |
| Identifiant | `<loginUL>` | `<loginUL>@etu.univ-lorraine.fr` |
| Adresse | `prenom.nom@telecomnancy.eu` | `prenom.nom@etu.univ-lorraine.fr` |

Le mot de passe est celui de l'ENT (mot de passe UL).

## Démarrage rapide

```bash
cp .env.example .env
$EDITOR .env            # IMAP_USER, IMAP_PASSWORD, DISCORD_WEBHOOK_URL

uv sync
uv run python -m src.monitor --test-webhook   # vérifie le webhook Discord
uv run python -m src.monitor --once           # une seule vérification
uv run python -m src.monitor                  # surveillance continue
```

Au tout premier lancement, les mails déjà présents servent uniquement de
référence : aucune notification n'est envoyée pour l'historique (sauf si
`NOTIFY_ON_FIRST_RUN=true`).

## Docker

```bash
# Image publiée par la CI
docker compose up -d

# ou en local
docker build -t mail-monitoring .
docker run -d --name mail-monitoring --restart unless-stopped \
  --env-file .env -v mail-data:/app/data mail-monitoring
```

Le fichier `data/state.json` (dernier UID notifié) doit être conservé dans un
volume, sinon le conteneur repart d'une nouvelle référence à chaque
redémarrage.

## Variables d'environnement

| Variable | Défaut | Rôle |
|---|---|---|
| `IMAP_HOST` | `imap.telecomnancy.eu` | Serveur IMAP |
| `IMAP_PORT` | `993` | Port IMAP |
| `IMAP_SSL` | `true` | SSL/TLS implicite |
| `IMAP_USER` | — | **Requis** — login UL |
| `IMAP_PASSWORD` | — | **Requis** — mot de passe UL |
| `IMAP_FOLDER` | `INBOX` | Dossier surveillé |
| `IMAP_TIMEOUT` | `30` | Timeout socket (s) |
| `DISCORD_WEBHOOK_URL` | — | **Requis** — URL du webhook |
| `DISCORD_USERNAME` | `Mail TNCY` | Nom affiché par le bot |
| `DISCORD_MENTION` | — | Mention ajoutée avant l'embed, ex. `<@123>` |
| `USE_IDLE` | `true` | IMAP IDLE plutôt que du polling |
| `IDLE_TIMEOUT_SECONDS` | `300` | Réveil périodique en mode IDLE |
| `CHECK_INTERVAL_SECONDS` | `60` | Intervalle en mode polling |
| `NOTIFY_ON_FIRST_RUN` | `false` | Notifier l'historique au 1er lancement |
| `MAX_NOTIFY_PER_CYCLE` | `10` | Anti-spam en cas d'arrivée massive |
| `PREVIEW_CHARS` | `500` | Longueur de l'extrait du corps |
| `MARK_SEEN` | `false` | Marquer les mails comme lus après notification |
| `FILTER_FROM` | — | Regex : ne notifier que ces expéditeurs |
| `FILTER_SUBJECT` | — | Regex : ne notifier que ces objets |
| `IGNORE_FROM` | — | Regex : ignorer ces expéditeurs |
| `STATE_FILE` | `data/state.json` | Fichier d'état |
| `LOG_LEVEL` | `INFO` | Verbosité des logs |

Exemple de filtre — ne notifier que la scolarité et les enseignants :

```env
FILTER_FROM=@telecomnancy\.eu$
IGNORE_FROM=^(noreply|no-reply)@
```

## Structure

```
src/
  config.py          chargement/validation des variables d'environnement
  mailbox_client.py  connexion IMAP, listage des UID, IDLE
  storage.py         état persistant (UIDVALIDITY + dernier UID notifié)
  notifier.py        construction et envoi des embeds Discord
  monitor.py         boucle principale, filtres, reconnexion
tests/               tests unitaires (pytest)
```

## Tests

```bash
uv run pytest -q
```

## CI

`.github/workflows/docker-publish.yml` exécute les tests puis construit et
pousse l'image sur `ghcr.io/ath0ms38/notes-monitoring` à chaque push sur `main`
et sur la branche `claude/mail-monitoring-discord-bm09oj` (tag `mail-monitoring`).

## Sécurité

Le mot de passe UL ne doit jamais être committé : il est lu depuis `.env`
(ignoré par git) ou depuis les variables d'environnement du conteneur.
