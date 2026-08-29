"""Tests des briques pures : filtres, construction d'embed, état persistant."""

import re
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from src.config import Config
from src.monitor import _keep
from src.notifier import _clean_body, _truncate, build_embed
from src.storage import State


def make_message(uid="42", subject="Sujet", sender="prof@telecomnancy.eu", name="Prof X", text="Bonjour"):
    return SimpleNamespace(
        uid=uid,
        subject=subject,
        from_=sender,
        from_values=SimpleNamespace(name=name, email=sender),
        to=("etudiant@telecomnancy.eu",),
        date=datetime(2026, 8, 29, 9, 41, tzinfo=timezone.utc),
        date_str="Sat, 29 Aug 2026 09:41:00 +0000",
        text=text,
        html="",
        attachments=[],
    )


@pytest.fixture
def config():
    return Config(imap_user="e1786u", webhook_url="https://discord.com/api/webhooks/x/y")


# ── Filtres ──────────────────────────────────────────────────────────────

def test_no_filter_keeps_everything(config):
    assert _keep(make_message(), config) is True


def test_filter_from_keeps_matching_sender(config):
    config.filter_from = re.compile(r"telecomnancy\.eu", re.I)
    assert _keep(make_message(sender="scolarite@telecomnancy.eu"), config) is True
    assert _keep(make_message(sender="spam@ailleurs.com"), config) is False


def test_filter_subject(config):
    config.filter_subject = re.compile(r"notes?", re.I)
    assert _keep(make_message(subject="Vos NOTES du semestre"), config) is True
    assert _keep(make_message(subject="Repas de rentrée"), config) is False


def test_ignore_from_wins_over_filter_from(config):
    config.filter_from = re.compile(r".*")
    config.ignore_from = re.compile(r"noreply@")
    assert _keep(make_message(sender="noreply@telecomnancy.eu"), config) is False


def test_filters_tolerate_missing_fields(config):
    config.filter_from = re.compile(r"telecomnancy")
    assert _keep(make_message(sender=None, subject=None), config) is False


# ── Mise en forme ────────────────────────────────────────────────────────

def test_truncate_adds_ellipsis():
    assert _truncate("abcdef", 4) == "abc…"
    assert _truncate("abc", 10) == "abc"


def test_clean_body_collapses_whitespace_and_respects_limit():
    body = "Bonjour   \t  tout\n\n\n\nle monde"
    assert _clean_body(body, 100) == "Bonjour tout\n\nle monde"
    assert len(_clean_body("x" * 500, 50)) == 50


def test_build_embed_contains_sender_and_subject(config):
    embed = build_embed(make_message(subject="Soutenance"), config)
    assert embed["title"] == "📨 Soutenance"
    assert embed["description"] == "Bonjour"
    assert embed["fields"][0]["value"] == "Prof X <prof@telecomnancy.eu>"
    assert "e1786u@imap.telecomnancy.eu" in embed["footer"]["text"]


def test_build_embed_without_subject_or_body(config):
    embed = build_embed(make_message(subject="", text=""), config)
    assert embed["title"] == "📨 (sans objet)"
    assert "description" not in embed


def test_build_embed_respects_discord_limits(config):
    message = make_message(subject="S" * 400, text="B" * 9000)
    config.preview_chars = 8000
    embed = build_embed(message, config)
    assert len(embed["title"]) <= 256
    assert len(embed["description"]) <= 4096


def test_build_embed_lists_attachments(config):
    message = make_message()
    message.attachments = [SimpleNamespace(filename="sujet.pdf", size=2048)]
    embed = build_embed(message, config)
    attachment_field = [f for f in embed["fields"] if "Pièces jointes" in f["name"]][0]
    assert "sujet.pdf" in attachment_field["value"]


# ── État persistant ──────────────────────────────────────────────────────

def test_state_roundtrip(tmp_path):
    path = tmp_path / "state.json"
    state = State(path)
    assert state.get("compte") == (None, None)

    state.set("compte", 12, 4021)
    assert State(path).get("compte") == (12, 4021)


def test_state_recovers_from_corrupted_file(tmp_path):
    path = tmp_path / "state.json"
    path.write_text("{ pas du json", encoding="utf-8")
    assert State(path).get("compte") == (None, None)


def test_account_key_is_unique_per_folder():
    base = dict(imap_host="imap.telecomnancy.eu", imap_user="e1786u")
    assert Config(**base, imap_folder="INBOX").account_key != Config(**base, imap_folder="Sent").account_key


def test_preview_chars_zero_removes_body(config):
    config.preview_chars = 0
    embed = build_embed(make_message(text="Bonjour"), config)
    assert "description" not in embed


def test_idle_timeout_is_clamped_to_rfc2177(monkeypatch, tmp_path):
    from src import config as config_module

    monkeypatch.setattr(config_module, "load_dotenv", lambda *a, **k: None)
    for key, value in (
        ("IMAP_USER", "e1786u"),
        ("IMAP_PASSWORD", "x"),
        ("DISCORD_WEBHOOK_URL", "https://discord.com/api/webhooks/x/y"),
        ("IDLE_TIMEOUT_SECONDS", "3600"),
    ):
        monkeypatch.setenv(key, value)

    assert config_module.load_config().idle_timeout == config_module.MAX_IDLE_TIMEOUT
