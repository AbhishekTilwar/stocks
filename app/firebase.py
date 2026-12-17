from __future__ import annotations

import base64
import binascii
import json
from typing import Any

import firebase_admin
from firebase_admin import credentials

from app.config import Settings


class FirebaseConfigurationError(RuntimeError):
    pass


def _decode_base64_service_account(value: str) -> dict[str, Any]:
    try:
        decoded = base64.b64decode(value, validate=True).decode("utf-8")
        service_account = json.loads(decoded)
    except (
        binascii.Error,
        UnicodeDecodeError,
        json.JSONDecodeError,
    ):
        raise FirebaseConfigurationError(
            "FIREBASE_SERVICE_ACCOUNT_BASE64 is invalid; "
            "expected Base64-encoded service account JSON."
        ) from None

    if not isinstance(service_account, dict):
        raise FirebaseConfigurationError(
            "FIREBASE_SERVICE_ACCOUNT_BASE64 must decode to a JSON object."
        )
    return service_account


def _load_local_service_account(path: str) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as service_account_file:
            service_account = json.load(service_account_file)
    except (OSError, json.JSONDecodeError):
        raise FirebaseConfigurationError(
            "FIREBASE_SERVICE_ACCOUNT_FILE is missing or invalid."
        ) from None

    if not isinstance(service_account, dict):
        raise FirebaseConfigurationError(
            "FIREBASE_SERVICE_ACCOUNT_FILE must contain a JSON object."
        )
    return service_account


def initialize_firebase(settings: Settings):
    try:
        return firebase_admin.get_app()
    except ValueError:
        pass

    if settings.firebase_service_account_base64:
        service_account = _decode_base64_service_account(
            settings.firebase_service_account_base64
        )
    elif settings.firebase_service_account_file:
        service_account = _load_local_service_account(
            settings.firebase_service_account_file
        )
    else:
        raise FirebaseConfigurationError(
            "Firebase credentials are missing. Set "
            "FIREBASE_SERVICE_ACCOUNT_BASE64 for Render or "
            "FIREBASE_SERVICE_ACCOUNT_FILE for local development."
        )

    try:
        credential = credentials.Certificate(service_account)
    except (TypeError, ValueError):
        raise FirebaseConfigurationError(
            "Firebase service account credentials are invalid."
        ) from None

    options = (
        {"projectId": settings.firebase_project_id}
        if settings.firebase_project_id
        else None
    )
    try:
        return firebase_admin.initialize_app(credential, options=options)
    except (TypeError, ValueError):
        raise FirebaseConfigurationError(
            "Firebase Admin SDK initialization failed."
        ) from None
