"""
État persistant : dernier UID notifié et UIDVALIDITY, par compte/dossier.

Le fichier est volontairement minimal et lisible à la main :

    {
      "imap.telecomnancy.eu|e1786u|INBOX": {"uidvalidity": 12, "last_uid": 4021}
    }
"""

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


class State:
    """Petit wrapper autour d'un fichier JSON d'état."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._data: dict[str, dict] = self._load()

    def _load(self) -> dict[str, dict]:
        if not self.path.exists():
            logger.info("Aucun état précédent (%s), premier démarrage", self.path)
            return {}
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            if not isinstance(data, dict):
                raise ValueError("format inattendu")
            return data
        except (json.JSONDecodeError, OSError, ValueError) as exc:
            logger.error("État illisible (%s) : %s — repart de zéro", self.path, exc)
            return {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(self._data, handle, ensure_ascii=False, indent=2)
        tmp.replace(self.path)

    def get(self, key: str) -> tuple[int | None, int | None]:
        """Retourne (uidvalidity, last_uid) pour ce compte, (None, None) si inconnu."""
        entry = self._data.get(key) or {}
        return entry.get("uidvalidity"), entry.get("last_uid")

    def set(self, key: str, uidvalidity: int, last_uid: int) -> None:
        current = self._data.get(key, {})
        if current.get("uidvalidity") == uidvalidity and current.get("last_uid") == last_uid:
            return
        self._data[key] = {"uidvalidity": uidvalidity, "last_uid": last_uid}
        self._save()
        logger.debug("État sauvegardé : %s → uid %s", key, last_uid)
