"""
Boucle principale : surveille une boîte IMAP et notifie Discord à chaque nouveau mail.

Deux modes :
  * IDLE (défaut) : le serveur prévient dès l'arrivée d'un mail → notification quasi instantanée.
  * Polling : vérification toutes les CHECK_INTERVAL_SECONDS secondes (repli automatique
    si le serveur ne supporte pas IDLE).
"""

import argparse
import logging
import signal
import sys
import time

from src.config import Config, load_config, setup_logging
from src.mailbox_client import (
    fetch_messages,
    get_uidvalidity,
    list_uids,
    open_mailbox,
    wait_for_activity,
)
from src.notifier import notify_new_mail, notify_skipped, send_test_notification
from src.storage import State

logger = logging.getLogger(__name__)

RECONNECT_DELAY_MIN = 5
RECONNECT_DELAY_MAX = 300

_running = True


def _handle_stop(signum, _frame):
    global _running
    logger.info("Signal %s reçu, arrêt en cours...", signal.Signals(signum).name)
    _running = False


def _keep(message, config: Config) -> bool:
    """Applique les filtres optionnels FILTER_FROM / FILTER_SUBJECT / IGNORE_FROM."""
    sender = message.from_ or ""
    subject = message.subject or ""

    if config.ignore_from and config.ignore_from.search(sender):
        logger.info("Mail ignoré (IGNORE_FROM) : %s", sender)
        return False
    if config.filter_from and not config.filter_from.search(sender):
        logger.debug("Mail filtré (FILTER_FROM) : %s", sender)
        return False
    if config.filter_subject and not config.filter_subject.search(subject):
        logger.debug("Mail filtré (FILTER_SUBJECT) : %s", subject)
        return False
    return True


def check_once(mailbox, config: Config, state: State) -> int:
    """
    Un cycle de vérification : détecte les nouveaux UID, notifie, met à jour l'état.
    Retourne le nombre de notifications envoyées.
    """
    key = config.account_key
    uidvalidity = get_uidvalidity(mailbox, config.imap_folder)
    stored_validity, last_uid = state.get(key)

    if stored_validity is not None and stored_validity != uidvalidity:
        logger.warning(
            "UIDVALIDITY modifiée (%s → %s) : les UID connus sont périmés, "
            "reconstitution d'une référence sans notification",
            stored_validity,
            uidvalidity,
        )
        last_uid = None

    # ── Premier démarrage : on note la référence sans spammer l'historique ──
    if last_uid is None:
        existing = list_uids(mailbox, None)
        baseline = max(existing) if existing else 0
        if config.notify_on_first_run and existing:
            new_uids = existing[-config.max_notify_per_cycle :]
            logger.info("Premier démarrage : notification des %s derniers mails", len(new_uids))
        else:
            state.set(key, uidvalidity, baseline)
            logger.info(
                "Référence initiale posée (%s mail(s) déjà présents, dernier UID %s) — "
                "aucune notification pour l'historique",
                len(existing),
                baseline,
            )
            return 0
    else:
        new_uids = list_uids(mailbox, last_uid)
        if not new_uids:
            logger.debug("Aucun nouveau mail (dernier UID connu : %s)", last_uid)
            return 0
        logger.info("%s nouveau(x) mail(s) détecté(s)", len(new_uids))

    highest_uid = max(new_uids)
    skipped = 0
    if len(new_uids) > config.max_notify_per_cycle:
        skipped = len(new_uids) - config.max_notify_per_cycle
        new_uids = new_uids[-config.max_notify_per_cycle :]

    messages = fetch_messages(mailbox, new_uids, config.mark_seen)
    to_notify = [message for message in messages if _keep(message, config)]

    sent = notify_new_mail(config, to_notify) if to_notify else 0
    if skipped:
        notify_skipped(config, skipped)

    # L'état avance même si un envoi a échoué : mieux vaut une notification
    # perdue (tracée dans les logs) qu'une boucle de doublons.
    state.set(key, uidvalidity, highest_uid)
    return sent


def run_loop(config: Config, state: State) -> None:
    """Boucle de surveillance résiliente : reconnexion automatique avec backoff."""
    delay = RECONNECT_DELAY_MIN
    idle_supported = config.use_idle

    while _running:
        try:
            with open_mailbox(config) as mailbox:
                delay = RECONNECT_DELAY_MIN  # connexion réussie
                if idle_supported:
                    logger.info("Mode IDLE actif (réveil au plus tard toutes les %ss)", config.idle_timeout)
                else:
                    logger.info("Mode polling actif (toutes les %ss)", config.check_interval)

                while _running:
                    check_once(mailbox, config, state)
                    if not _running:
                        break

                    if idle_supported:
                        try:
                            wait_for_activity(mailbox, config.idle_timeout)
                            continue
                        except Exception as exc:  # noqa: BLE001 - IDLE non supporté ou coupé
                            logger.warning("IDLE indisponible (%s), bascule en polling", exc)
                            idle_supported = False
                            raise  # on repart sur une connexion propre

                    time.sleep(config.check_interval)

        except KeyboardInterrupt:
            logger.info("Arrêt demandé par l'utilisateur")
            break
        except Exception as exc:  # noqa: BLE001 - toute erreur réseau/IMAP doit être rattrapée
            if not _running:
                break
            logger.error("Erreur de surveillance : %s", exc, exc_info=logger.isEnabledFor(logging.DEBUG))
            logger.info("Reconnexion dans %ss...", delay)
            slept = 0
            while slept < delay and _running:
                time.sleep(1)
                slept += 1
            delay = min(delay * 2, RECONNECT_DELAY_MAX)

    logger.info("Surveillance arrêtée")


def main() -> None:
    setup_logging()

    parser = argparse.ArgumentParser(description="Surveillance de boîte mail IMAP → webhook Discord")
    parser.add_argument("--once", action="store_true", help="Effectue une seule vérification puis quitte")
    parser.add_argument("--test-webhook", action="store_true", help="Envoie un message de test au webhook Discord")
    args = parser.parse_args()

    config = load_config()

    if args.test_webhook:
        if send_test_notification(config):
            logger.info("✅ Message de test envoyé sur Discord")
        else:
            logger.error("❌ Échec de l'envoi du message de test")
            sys.exit(1)
        return

    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)

    state = State(config.state_file)

    if args.once:
        try:
            with open_mailbox(config) as mailbox:
                sent = check_once(mailbox, config, state)
            logger.info("Vérification terminée (%s notification(s) envoyée(s))", sent)
        except Exception as exc:  # noqa: BLE001
            logger.error("Vérification échouée : %s", exc, exc_info=True)
            sys.exit(1)
        return

    run_loop(config, state)


if __name__ == "__main__":
    main()
