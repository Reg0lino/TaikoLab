from __future__ import annotations

import sys
import types
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from taikolab import metadata
from taikolab.ui import server
from taikolab.ui.server import create_app


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _client(monkeypatch, tmp_path: Path) -> TestClient:
    cfg = SimpleNamespace(
        root_dir=tmp_path,
        song_dir=lambda song: tmp_path / "workspace" / song,
        settings=SimpleNamespace(opentaiko_songs_dir="", workspace_dir=str(tmp_path / "workspace")),
    )
    monkeypatch.setattr(server, "load_config", lambda *args, **kwargs: cfg)
    monkeypatch.setattr(server, "load_wizard_preferences", lambda _root: {})
    return TestClient(create_app())


def test_wizard_state_reports_saved_key_without_exposing_secret(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    monkeypatch.setattr(metadata, "get_saved_audiometa_api_key", lambda: "never-return-this-secret")

    response = client.get("/api/wizard/state")

    assert response.status_code == 200
    assert response.json()["audiometa_key_saved"] is True
    assert "never-return-this-secret" not in response.text


def test_save_api_key_endpoint_replaces_existing_credential(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    saved_values = []
    monkeypatch.setattr(metadata, "save_audiometa_api_key", lambda value: saved_values.append(value))

    first = client.post("/api/wizard/save-api-key", json={"key": "first-key"})
    replacement = client.post("/api/wizard/save-api-key", json={"key": "replacement-key"})

    assert first.status_code == 200
    assert replacement.status_code == 200
    assert saved_values == ["first-key", "replacement-key"]
    assert "replacement-key" not in replacement.text


def test_save_api_key_endpoint_rejects_blank_key(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    response = client.post("/api/wizard/save-api-key", json={"key": "  "})
    assert response.status_code == 422


def test_metadata_keyring_write_replaces_existing_value(monkeypatch):
    stored = {}
    keyring_errors = types.ModuleType("keyring.errors")

    class KeyringError(Exception):
        pass

    keyring_errors.KeyringError = KeyringError
    keyring = types.ModuleType("keyring")
    keyring.__path__ = []
    keyring.get_keyring = lambda: SimpleNamespace(priority=1)
    keyring.set_password = lambda service, username, value: stored.__setitem__((service, username), value)
    monkeypatch.setitem(sys.modules, "keyring", keyring)
    monkeypatch.setitem(sys.modules, "keyring.errors", keyring_errors)

    metadata.save_audiometa_api_key("first-key")
    metadata.save_audiometa_api_key("replacement-key")

    credential_id = (metadata.AUDIOMETA_API_KEYRING_SERVICE, metadata.AUDIOMETA_API_KEYRING_USER)
    assert stored[credential_id] == "replacement-key"


def test_metadata_search_uses_saved_key_when_browser_input_is_empty(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    received = []
    monkeypatch.setattr(metadata, "get_saved_audiometa_api_key", lambda: "stored-secret")
    monkeypatch.setattr(
        metadata,
        "search_audiometa_tracks",
        lambda artist, title, key: (received.append((artist, title, key)) or [SimpleNamespace(title="Example")]),
    )

    response = client.post(
        "/api/wizard/search-metadata",
        json={"artist": "Example Artist", "title": "Example Track", "key": ""},
    )

    assert response.status_code == 200
    assert received == [("Example Artist", "Example Track", "stored-secret")]


def test_browser_api_key_field_uses_masked_placeholder_not_secret_value():
    wizard_js = (PROJECT_ROOT / "src" / "taikolab" / "ui" / "static" / "wizard.js").read_text(encoding="utf-8")
    assert 'data.audiometa_key_saved === true' in wizard_js
    assert 'apiKeyInput.value = "";' in wizard_js
    assert '\\u2022\\u2022\\u2022\\u2022\\u2022\\u2022\\u2022\\u2022\\u2022\\u2022\\u2022\\u2022 (saved; enter a new key to replace)' in wizard_js
    assert 'input.dataset.savedKey = "true";' in wizard_js