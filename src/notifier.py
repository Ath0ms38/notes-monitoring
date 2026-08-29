"""
Notifications Discord via webhook.

Un message = un embed contenant l'expéditeur, le sujet, la date, les
destinataires, les pièces jointes et un extrait du corps du mail.
"""

import logging
import re
import time
from datetime import datetime, timezone

import httpx

from src.config import Config

logger = logging.getLogger(__name__)

EMBED_COLOR = 0xE91E8C  # rose Télécom Nancy
EMBED_COLOR_TEST = 0x5865F2

# Limites imposées par l'API Discord
MAX_TITLE = 256
MAX_DESCRIPTION = 4096
MAX_FIELD_VALUE = 1024
MAX_CONTENT = 2000

WHITESPACE_RE = re.compile(r"[ \t\r\f\v]+")
BLANK_LINES_RE = re.compile(r"\n{3,}")


def _truncate(text: str, limit: int) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _clean_body(text: str, limit: int) -> str:
    """Compacte le corps du mail pour en faire un extrait lisible."""
    if not text or limit <= 0:
        return ""
    text = WHITESPACE_RE.sub(" ", text)
    text = BLANK_LINES_RE.sub("\n\n", text)
    return _truncate(text, min(limit, MAX_DESCRIPTION))


def _post(url: str, payload: dict, *, retries: int = 3) -> bool:
    """POST vers le webhook, avec gestion du rate limit Discord (429)."""
    for attempt in range(1, retries + 1):
        try:
            response = httpx.post(url, json=payload, timeout=15)
        except httpx.HTTPError as exc:
            logger.error("Webhook injoignable (tentative %s/%s) : %s", attempt, retries, exc)
            time.sleep(2 * attempt)
            continue

        if response.status_code in (200, 204):
            return True

        if response.status_code == 429:
            retry_after = 1.0
            try:
                retry_after = float(response.json().get("retry_after", 1))
            except (ValueError, KeyError, TypeError):
                pass
            logger.warning("Rate limit Discord, nouvelle tentative dans %.1fs", retry_after)
            time.sleep(retry_after + 0.5)
            continue

        logger.error("Erreur webhook Discord %s : %s", response.status_code, response.text[:300])
        if 400 <= response.status_code < 500:
            return False  # payload invalide : inutile de réessayer
        time.sleep(2 * attempt)

    return False


def _sender(message) -> str:
    name = (message.from_values.name if message.from_values else "") or ""
    address = message.from_ or "expéditeur inconnu"
    return f"{name} <{address}>" if name else address


def _date(message) -> str:
    if not message.date:
        return message.date_str or "—"
    return message.date.strftime("%d/%m/%Y à %H:%M")


def build_embed(message, config: Config) -> dict:
    """Construit l'embed Discord décrivant un mail."""
    subject = message.subject or "(sans objet)"

    fields = [
        {"name": "👤 De", "value": _truncate(_sender(message), MAX_FIELD_VALUE), "inline": False},
        {"name": "🕒 Reçu le", "value": _date(message), "inline": True},
    ]

    recipients = ", ".join(message.to) if message.to else ""
    if recipients:
        fields.append({"name": "📬 À", "value": _truncate(recipients, MAX_FIELD_VALUE), "inline": True})

    if message.attachments:
        listing = "\n".join(
            f"• {att.filename or 'sans-nom'} ({att.size / 1024:.0f} Ko)" for att in message.attachments
        )
        fields.append({
            "name": f"📎 Pièces jointes ({len(message.attachments)})",
            "value": _truncate(listing, MAX_FIELD_VALUE),
            "inline": False,
        })

    embed = {
        "title": _truncate(f"📨 {subject}", MAX_TITLE),
        "color": EMBED_COLOR,
        "fields": fields,
        "footer": {"text": f"{config.imap_user}@{config.imap_host} • {config.imap_folder}"},
        "timestamp": (message.date or datetime.now(timezone.utc)).isoformat(),
    }

    preview = _clean_body(message.text or "", config.preview_chars)
    if preview:
        embed["description"] = preview

    return embed


def notify_new_mail(config: Config, messages: list) -> int:
    """Envoie une notification par mail reçu. Retourne le nombre d'envois réussis."""
    sent = 0
    for message in messages:
        payload = {"embeds": [build_embed(message, config)]}
        if config.webhook_username:
            payload["username"] = config.webhook_username
        if config.mention:
            payload["content"] = _truncate(
                f"{config.mention} 📬 Nouveau mail : **{message.subject or '(sans objet)'}**",
                MAX_CONTENT,
            )

        if _post(config.webhook_url, payload):
            sent += 1
            logger.info("Notification envoyée : %s", message.subject or "(sans objet)")
        else:
            logger.error("Échec de la notification pour l'UID %s", message.uid)

    return sent


def notify_skipped(config: Config, count: int) -> None:
    """Prévient qu'un lot de mails a été tronqué (MAX_NOTIFY_PER_CYCLE)."""
    payload = {
        "username": config.webhook_username or None,
        "embeds": [{
            "title": "ℹ️ Notifications tronquées",
            "description": (
                f"{count} autre(s) mail(s) sont arrivés dans le même lot et n'ont pas été "
                f"détaillés ici. Consultez le webmail : https://roundcube.telecomnancy.eu/"
            ),
            "color": 0xF1C40F,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }],
    }
    _post(config.webhook_url, {k: v for k, v in payload.items() if v is not None})


def send_test_notification(config: Config) -> bool:
    """Vérifie que le webhook est valide et joignable."""
    payload = {
        "embeds": [{
            "title": "✅ Webhook connecté",
            "description": (
                f"La surveillance de **{config.imap_user}@{config.imap_host}** "
                f"(dossier `{config.imap_folder}`) enverra ses notifications ici."
            ),
            "color": EMBED_COLOR_TEST,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }],
    }
    if config.webhook_username:
        payload["username"] = config.webhook_username
    return _post(config.webhook_url, payload)
