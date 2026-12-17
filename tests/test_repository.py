import json
from pathlib import Path

import pytest

from app.repository import RepositoryError, _transaction_get


class Snapshot:
    exists = True


def test_transaction_get_unwraps_firestore_generator() -> None:
    transaction = type(
        "Transaction",
        (),
        {"get": lambda self, ref: iter([Snapshot()])},
    )()
    assert isinstance(_transaction_get(transaction, object()), Snapshot)


def test_transaction_get_supports_snapshot_result() -> None:
    snapshot = Snapshot()
    transaction = type(
        "Transaction",
        (),
        {"get": lambda self, ref: snapshot},
    )()
    assert _transaction_get(transaction, object()) is snapshot


def test_transaction_get_reports_empty_generator() -> None:
    transaction = type(
        "Transaction",
        (),
        {"get": lambda self, ref: iter([])},
    )()
    with pytest.raises(RepositoryError, match="no document snapshot"):
        _transaction_get(transaction, object())


def test_firestore_indexes_cover_dashboard_and_search_queries() -> None:
    index_path = Path(__file__).parents[1] / "firestore.indexes.json"
    indexes = json.loads(index_path.read_text())["indexes"]
    field_sets = {
        tuple(field["fieldPath"] for field in index["fields"])
        for index in indexes
        if index["collectionGroup"] == "stocks"
    }
    assert ("enabled", "updated_at") in field_sets
    assert ("exchange", "updated_at") in field_sets
    assert ("enabled", "exchange", "updated_at") in field_sets


def test_firebase_cli_references_firestore_indexes() -> None:
    root = Path(__file__).parents[1]
    firebase_config = json.loads((root / "firebase.json").read_text())
    assert firebase_config["firestore"]["indexes"] == "firestore.indexes.json"
