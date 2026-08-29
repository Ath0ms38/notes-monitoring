"""Tests du cycle de vérification (détection des nouveaux UID)."""

import pytest

from src import monitor
from src.config import Config
from src.storage import State
from tests.test_monitor import make_message


@pytest.fixture
def config(tmp_path):
    return Config(
        imap_user="e1786u",
        webhook_url="https://discord.com/api/webhooks/x/y",
        state_file=tmp_path / "state.json",
    )


@pytest.fixture
def fake_server(monkeypatch):
    """Simule le serveur IMAP : liste d'UID + capture des notifications envoyées."""
    server = {"uidvalidity": 12, "uids": [], "notified": [], "skipped": 0}

    monkeypatch.setattr(monitor, "get_uidvalidity", lambda mailbox, folder: server["uidvalidity"])
    monkeypatch.setattr(
        monitor,
        "list_uids",
        lambda mailbox, since: [u for u in server["uids"] if since is None or u > since],
    )
    monkeypatch.setattr(
        monitor,
        "fetch_messages",
        lambda mailbox, uids, mark_seen: [make_message(uid=str(u), subject=f"Mail {u}") for u in uids],
    )

    def fake_notify(cfg, messages):
        server["notified"].extend(int(m.uid) for m in messages)
        return len(messages)

    monkeypatch.setattr(monitor, "notify_new_mail", fake_notify)
    monkeypatch.setattr(monitor, "notify_skipped", lambda cfg, count: server.__setitem__("skipped", count))
    return server


def test_first_run_sets_baseline_without_notifying(config, fake_server):
    fake_server["uids"] = [1, 2, 3]
    state = State(config.state_file)

    assert monitor.check_once(None, config, state) == 0
    assert fake_server["notified"] == []
    assert state.get(config.account_key) == (12, 3)


def test_first_run_can_notify_when_asked(config, fake_server):
    config.notify_on_first_run = True
    fake_server["uids"] = [1, 2, 3]

    assert monitor.check_once(None, config, State(config.state_file)) == 3
    assert fake_server["notified"] == [1, 2, 3]


def test_new_mails_are_notified_once(config, fake_server):
    fake_server["uids"] = [1, 2]
    state = State(config.state_file)
    monitor.check_once(None, config, state)  # référence initiale

    fake_server["uids"] = [1, 2, 3, 4]
    assert monitor.check_once(None, config, state) == 2
    assert fake_server["notified"] == [3, 4]

    # Un second cycle sans nouveau mail ne renotifie rien
    assert monitor.check_once(None, config, state) == 0
    assert fake_server["notified"] == [3, 4]


def test_burst_is_capped_and_reported(config, fake_server):
    config.max_notify_per_cycle = 2
    fake_server["uids"] = [1]
    state = State(config.state_file)
    monitor.check_once(None, config, state)

    fake_server["uids"] = [1, 2, 3, 4, 5]
    assert monitor.check_once(None, config, state) == 2
    assert fake_server["notified"] == [4, 5]  # les plus récents
    assert fake_server["skipped"] == 2
    assert state.get(config.account_key) == (12, 5)


def test_uidvalidity_change_rebuilds_baseline_silently(config, fake_server):
    fake_server["uids"] = [1, 2, 3]
    state = State(config.state_file)
    monitor.check_once(None, config, state)

    # Le serveur renumérote la boîte : les anciens UID ne veulent plus rien dire
    fake_server["uidvalidity"] = 99
    fake_server["uids"] = [1, 2]
    assert monitor.check_once(None, config, state) == 0
    assert fake_server["notified"] == []
    assert state.get(config.account_key) == (99, 2)


def test_filtered_out_mails_still_advance_state(config, fake_server):
    import re

    config.ignore_from = re.compile(r"prof@")
    fake_server["uids"] = [1]
    state = State(config.state_file)
    monitor.check_once(None, config, state)

    fake_server["uids"] = [1, 2, 3]
    assert monitor.check_once(None, config, state) == 0
    assert fake_server["notified"] == []
    assert state.get(config.account_key) == (12, 3)


def test_empty_mailbox_first_run(config, fake_server):
    state = State(config.state_file)
    assert monitor.check_once(None, config, state) == 0
    assert state.get(config.account_key) == (12, 0)
