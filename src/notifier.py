"""
Discord webhook notifier for new grades.
Sends 2 separate webhooks:
  1. ALERT webhook: simple "NOUVELLE NOTE" message
  2. DETAIL webhook: full grade information with embed
"""

import logging
from datetime import datetime

import httpx

logger = logging.getLogger(__name__)


def _post_webhook(url: str, payload: dict) -> bool:
    """Send a POST request to a Discord webhook URL."""
    if not url or "CHANGE_ME" in url:
        logger.warning(f"Webhook URL not configured: {url[:40]}...")
        return False
    try:
        response = httpx.post(url, json=payload, timeout=10)
        if response.status_code in (200, 204):
            return True
        else:
            logger.error(f"Discord webhook error: {response.status_code} - {response.text}")
            return False
    except httpx.HTTPError as e:
        logger.error(f"Failed to send webhook: {e}")
        return False


def send_discord_notification(
    webhook_alert: str,
    webhook_detail: str,
    new_grades: list[dict],
):
    """
    Send notifications for new grades via 2 webhooks:
      - webhook_alert: simple alert per grade
      - webhook_detail: detailed embed per grade
    """
    for grade in new_grades:
        label = grade.get("label", "Matière inconnue")
        grade_value = grade.get("grade", "N/A")
        code = grade.get("code", "")
        session1 = grade.get("session1", "")
        result1 = grade.get("result1", "")
        rank = grade.get("rank", "")

        # ── Webhook 1: Simple alert ──
        alert_payload = {
            "content": f"🚨 **NOUVELLE NOTE** pour la matière **{label}**",
        }
        ok1 = _post_webhook(webhook_alert, alert_payload)
        if ok1:
            logger.info(f"Alert webhook sent for: {label}")

        # ── Webhook 2: Detailed info ──
        fields = [
            {"name": "📝 Note", "value": grade_value or "—", "inline": True},
        ]
        if code:
            fields.append({"name": "🔖 Code", "value": code, "inline": True})
        if result1:
            fields.append({"name": "📊 Résultat", "value": result1, "inline": True})
        if rank:
            fields.append({"name": "🏅 Rang", "value": rank, "inline": True})
        if session1 and session1 != grade_value:
            fields.append({"name": "Session 1", "value": session1, "inline": True})

        detail_payload = {
            "embeds": [{
                "title": f"📋 {label}",
                "color": 0x00B894,
                "fields": fields,
                "footer": {"text": "MDW Notes Monitoring"},
                "timestamp": datetime.utcnow().isoformat(),
            }],
        }
        ok2 = _post_webhook(webhook_detail, detail_payload)
        if ok2:
            logger.info(f"Detail webhook sent for: {label}")

    logger.info(f"Notifications sent for {len(new_grades)} grade(s)")


def send_test_notification(webhook_alert: str, webhook_detail: str) -> bool:
    """Send test notifications to verify both webhooks are working."""
    ok1 = _post_webhook(webhook_alert, {
        "content": "✅ **Notes Monitoring** — Webhook ALERTE connecté !",
    })

    ok2 = _post_webhook(webhook_detail, {
        "embeds": [{
            "title": "🔧 Webhook DÉTAIL connecté",
            "description": "Vous recevrez ici les détails des nouvelles notes.",
            "color": 0x0984E3,
            "timestamp": datetime.utcnow().isoformat(),
        }],
    })

    return ok1 and ok2
