import base64
import json

import pytest

from app.config import Settings
from app.firebase import (
    FirebaseConfigurationError,
    initialize_firebase,
)


def _base64_account() -> str:
    return base64.b64encode(
        json.dumps(
            {
                "type": "service_account",
                "project_id": "test-project",
                "private_key": "test-key",
                "client_email": "firebase@test-project.iam.gserviceaccount.com",
            }
        ).encode()
    ).decode()


def test_missing_credentials_has_clear_error() -> None:
    with pytest.raises(FirebaseConfigurationError, match="credentials are missing"):
        initialize_firebase(Settings())


def test_invalid_base64_has_clear_error() -> None:
    settings = Settings(firebase_service_account_base64="not-base64!")
    with pytest.raises(FirebaseConfigurationError, match="is invalid"):
        initialize_firebase(settings)


def test_invalid_certificate_has_clear_error(monkeypatch) -> None:
    from app import firebase

    monkeypatch.setattr(
        firebase.firebase_admin,
        "get_app",
        lambda: (_ for _ in ()).throw(ValueError()),
    )

    def invalid_certificate(_):
        raise ValueError("invalid credential")

    monkeypatch.setattr(firebase.credentials, "Certificate", invalid_certificate)
    settings = Settings(firebase_service_account_base64=_base64_account())
    with pytest.raises(FirebaseConfigurationError, match="credentials are invalid"):
        initialize_firebase(settings)


def test_base64_initialization_happens_once(monkeypatch) -> None:
    from app import firebase

    app = object()
    get_app_calls = 0
    init_calls = []

    def get_app():
        nonlocal get_app_calls
        get_app_calls += 1
        if get_app_calls == 1:
            raise ValueError()
        return app

    monkeypatch.setattr(firebase.firebase_admin, "get_app", get_app)
    monkeypatch.setattr(
        firebase.credentials,
        "Certificate",
        lambda account: account,
    )

    def initialize_app(credential, options=None):
        init_calls.append((credential, options))
        return app

    monkeypatch.setattr(firebase.firebase_admin, "initialize_app", initialize_app)
    settings = Settings(
        firebase_service_account_base64=_base64_account(),
        firebase_project_id="test-project",
    )

    assert initialize_firebase(settings) is app
    assert initialize_firebase(settings) is app
    assert get_app_calls == 2
    assert len(init_calls) == 1
    assert init_calls[0][1] == {"projectId": "test-project"}


def test_local_service_account_file_is_supported(monkeypatch, tmp_path) -> None:
    from app import firebase

    monkeypatch.setattr(
        firebase.firebase_admin,
        "get_app",
        lambda: (_ for _ in ()).throw(ValueError()),
    )
    captured = {}
    monkeypatch.setattr(
        firebase.credentials,
        "Certificate",
        lambda account: captured.setdefault("account", account),
    )
    monkeypatch.setattr(
        firebase.firebase_admin,
        "initialize_app",
        lambda credential, options=None: object(),
    )
    path = tmp_path / "service-account.json"
    path.write_text(json.dumps({"type": "service_account"}), encoding="utf-8")

    initialize_firebase(
        Settings(firebase_service_account_file=str(path))
    )
    assert captured["account"] == {"type": "service_account"}
