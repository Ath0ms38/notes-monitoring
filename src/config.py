"""
Chargement et validation de la configuration (variables d'environnement / .env).
"""

import logging
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

# Valeurs par défaut : Mail TNCY (cf. fiche de rentrée Télécom Nancy)
DEFAULT_IMAP_HOST = "imap.telecomnancy.eu"
DEFAULT_IMAP_PORT = 993

# rfc2177 : une session IDLE doit être relancée au moins toutes les 29 minutes
MAX_IDLE_TIMEOUT = 1500


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "y", "on", "oui")


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw.strip())
    except ValueError:
        logger.warning("%s='%s' n'est pas un entier, utilisation de %s", name, raw, default)
        return default


def _env_regex(name: str) -> re.Pattern | None:
    raw = os.getenv(name, "").strip()
    if not raw:
        return None
    try:
        return re.compile(raw, re.IGNORECASE)
    except re.error as exc:
        logger.error("%s : expression régulière invalide (%s), filtre ignoré", name, exc)
        return None


@dataclass
class Config:
    # ── IMAP ──
    imap_host: str = DEFAULT_IMAP_HOST
    imap_port: int = DEFAULT_IMAP_PORT
    imap_user: str = ""
    imap_password: str = ""
    imap_folder: str = "INBOX"
    imap_ssl: bool = True
    imap_timeout: int = 30

    # ── Discord ──
    webhook_url: str = ""
    webhook_username: str = "Mail TNCY"
    mention: str = ""

    # ── Comportement ──
    use_idle: bool = True
    idle_timeout: int = 300
    check_interval: int = 60
    notify_on_first_run: bool = False
    max_notify_per_cycle: int = 10
    preview_chars: int = 500
    mark_seen: bool = False

    # ── Filtres optionnels ──
    filter_from: re.Pattern | None = None
    filter_subject: re.Pattern | None = None
    ignore_from: re.Pattern | None = None

    # ── Divers ──
    state_file: Path = field(default_factory=lambda: Path("data") / "state.json")

    @property
    def account_key(self) -> str:
        """Identifiant unique du couple compte/dossier, pour l'état persistant."""
        return f"{self.imap_host}|{self.imap_user}|{self.imap_folder}"


def load_config() -> Config:
    """Construit la configuration depuis l'environnement, et valide le minimum vital."""
    load_dotenv()

    config = Config(
        imap_host=os.getenv("IMAP_HOST", DEFAULT_IMAP_HOST).strip(),
        imap_port=_env_int("IMAP_PORT", DEFAULT_IMAP_PORT),
        imap_user=os.getenv("IMAP_USER", "").strip(),
        imap_password=os.getenv("IMAP_PASSWORD", ""),
        imap_folder=os.getenv("IMAP_FOLDER", "INBOX").strip() or "INBOX",
        imap_ssl=_env_bool("IMAP_SSL", True),
        imap_timeout=_env_int("IMAP_TIMEOUT", 30),
        webhook_url=os.getenv("DISCORD_WEBHOOK_URL", "").strip(),
        webhook_username=os.getenv("DISCORD_USERNAME", "Mail TNCY").strip(),
        mention=os.getenv("DISCORD_MENTION", "").strip(),
        use_idle=_env_bool("USE_IDLE", True),
        # rfc2177 : la session IDLE doit être relancée avant 29 minutes
        idle_timeout=min(_env_int("IDLE_TIMEOUT_SECONDS", 300), MAX_IDLE_TIMEOUT),
        check_interval=_env_int("CHECK_INTERVAL_SECONDS", 60),
        notify_on_first_run=_env_bool("NOTIFY_ON_FIRST_RUN", False),
        max_notify_per_cycle=_env_int("MAX_NOTIFY_PER_CYCLE", 10),
        preview_chars=_env_int("PREVIEW_CHARS", 500),
        mark_seen=_env_bool("MARK_SEEN", False),
        filter_from=_env_regex("FILTER_FROM"),
        filter_subject=_env_regex("FILTER_SUBJECT"),
        ignore_from=_env_regex("IGNORE_FROM"),
        state_file=Path(os.getenv("STATE_FILE", "data/state.json")),
    )

    missing = [
        name
        for name, value in (
            ("IMAP_USER", config.imap_user),
            ("IMAP_PASSWORD", config.imap_password),
            ("DISCORD_WEBHOOK_URL", config.webhook_url),
        )
        if not value
    ]
    if missing:
        logger.error("Variables d'environnement manquantes : %s", ", ".join(missing))
        logger.error("Copiez .env.example vers .env et renseignez-les.")
        sys.exit(1)

    # Le serveur TNCY n'accepte que le login UL (sans domaine) ; on tolère les deux.
    logger.info(
        "Compte surveillé : %s@%s:%s (dossier %s)",
        config.imap_user,
        config.imap_host,
        config.imap_port,
        config.imap_folder,
    )
    return config


def setup_logging() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
