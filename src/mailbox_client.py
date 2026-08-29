"""
Client IMAP : connexion, détection des nouveaux messages, attente IDLE.

La détection repose sur les UID IMAP (croissants et stables tant que
l'UIDVALIDITY du dossier ne change pas), et non sur le flag \\Seen : ainsi
lire un mail depuis le webmail ou le téléphone ne provoque pas de doublon,
et un mail déjà lu ailleurs n'est pas raté.
"""

import logging
from contextlib import contextmanager
from typing import Iterator

from imap_tools import MailBox, MailBoxUnencrypted, MailMessage

from src.config import Config

logger = logging.getLogger(__name__)


@contextmanager
def open_mailbox(config: Config) -> Iterator[MailBox]:
    """Ouvre une session IMAP authentifiée sur le dossier surveillé."""
    box_cls = MailBox if config.imap_ssl else MailBoxUnencrypted
    mailbox = box_cls(config.imap_host, port=config.imap_port, timeout=config.imap_timeout)
    mailbox.login(config.imap_user, config.imap_password, initial_folder=None)
    # readonly : on ne modifie aucun flag sauf si MARK_SEEN est demandé.
    mailbox.folder.set(config.imap_folder, readonly=not config.mark_seen)
    logger.info("Connecté à %s (dossier %s)", config.imap_host, config.imap_folder)
    try:
        yield mailbox
    finally:
        try:
            mailbox.logout()
        except Exception as exc:  # noqa: BLE001 - la déconnexion ne doit jamais faire échouer le cycle
            logger.debug("Erreur à la déconnexion IMAP : %s", exc)


def get_uidvalidity(mailbox: MailBox, folder: str) -> int:
    """UIDVALIDITY du dossier : s'il change, tous les UID connus sont périmés."""
    status = mailbox.folder.status(folder, ["UIDVALIDITY"])
    return int(status.get("UIDVALIDITY", 0))


def list_uids(mailbox: MailBox, since_uid: int | None) -> list[int]:
    """
    UID des messages du dossier, triés croissants.
    Si since_uid est fourni, ne renvoie que les UID strictement supérieurs.
    """
    if since_uid is None:
        criteria = "ALL"
    else:
        # La plage `N:*` est évaluée côté serveur ; elle renvoie toujours au
        # moins le dernier message, d'où le filtrage numérique ci-dessous.
        criteria = f"UID {since_uid + 1}:*"

    try:
        raw_uids = mailbox.uids(criteria)
    except Exception as exc:  # noqa: BLE001 - certains serveurs refusent la plage, on retombe sur ALL
        logger.warning("Recherche '%s' refusée (%s), repli sur ALL", criteria, exc)
        raw_uids = mailbox.uids("ALL")

    uids = sorted(int(uid) for uid in raw_uids if str(uid).isdigit())
    if since_uid is not None:
        uids = [uid for uid in uids if uid > since_uid]
    return uids


def fetch_messages(mailbox: MailBox, uids: list[int], mark_seen: bool) -> list[MailMessage]:
    """Récupère les messages correspondant aux UID donnés, dans l'ordre croissant."""
    if not uids:
        return []
    messages = list(
        mailbox.fetch(
            uid_list=[str(uid) for uid in uids],
            mark_seen=mark_seen,
            bulk=True,
        )
    )
    messages.sort(key=lambda msg: int(msg.uid) if msg.uid and msg.uid.isdigit() else 0)
    return messages


def wait_for_activity(mailbox: MailBox, timeout: int) -> bool:
    """
    Attend une notification IMAP IDLE (nouveau mail, flag modifié...).
    Retourne True si le serveur a signalé quelque chose, False si timeout.
    """
    responses = mailbox.idle.wait(timeout=timeout)
    if responses:
        logger.debug("IDLE : %s", responses)
    return bool(responses)
