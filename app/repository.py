from __future__ import annotations

import hashlib
import json
from abc import ABC, abstractmethod
from copy import deepcopy
from threading import RLock
from typing import Any

from firebase_admin import firestore as firebase_firestore
from google.cloud.firestore_v1 import Query


class RepositoryError(Exception):
    pass


class ConflictError(RepositoryError):
    pass


class NotFoundError(RepositoryError):
    pass


def _transaction_get(transaction, document_ref):
    result = transaction.get(document_ref)
    if hasattr(result, "exists"):
        return result
    try:
        return next(iter(result))
    except StopIteration as exc:
        raise RepositoryError(
            "Firestore transaction returned no document snapshot"
        ) from exc


class Repository(ABC):
    @abstractmethod
    def ping(self) -> bool: ...

    @abstractmethod
    def add_stock(self, data: dict[str, Any], idempotency_key: str | None = None) -> dict[str, Any]: ...

    @abstractmethod
    def get_stock(self, stock_id: str) -> dict[str, Any] | None: ...

    @abstractmethod
    def get_stock_by_key(self, exchange: str, trading_symbol: str) -> dict[str, Any] | None: ...

    @abstractmethod
    def update_stock(self, stock_id: str, changes: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    def list_stocks(self, enabled_only: bool, limit: int, cursor: str | None) -> tuple[list[dict[str, Any]], str | None]: ...

    @abstractmethod
    def search_stocks(self, query: str, exchange: str | None, enabled_only: bool, limit: int) -> list[dict[str, Any]]: ...

    @abstractmethod
    def save_prediction(self, data: dict[str, Any], idempotency_key: str | None = None) -> dict[str, Any]: ...

    @abstractmethod
    def get_prediction(self, prediction_id: str) -> dict[str, Any] | None: ...
    def delete_prediction(self, prediction_id: str) -> bool: ...

    @abstractmethod
    def list_predictions(
        self,
        stock_id: str | None = None,
        status: str | None = None,
        analysis_date: str | None = None,
        before_timestamp: str | None = None,
        limit: int = 100,
        cursor: str | None = None,
        descending: bool = True,
    ) -> tuple[list[dict[str, Any]], str | None]: ...

    @abstractmethod
    def save_reassessment(self, data: dict[str, Any], idempotency_key: str | None = None) -> dict[str, Any]: ...

    @abstractmethod
    def list_reassessments(
        self, original_prediction_id: str, limit: int, cursor: str | None
    ) -> tuple[list[dict[str, Any]], str | None]: ...

    @abstractmethod
    def save_evaluation(self, data: dict[str, Any], idempotency_key: str | None = None) -> dict[str, Any]: ...

    @abstractmethod
    def get_evaluation_by_prediction(
        self, prediction_id: str
    ) -> dict[str, Any] | None: ...

    @abstractmethod
    def save_evaluation_history(self, data: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    def list_evaluation_history(
        self, prediction_id: str
    ) -> list[dict[str, Any]]: ...

    @abstractmethod
    def list_evaluations(
        self,
        stock_id: str | None = None,
        horizon: str | None = None,
        limit: int = 100,
        cursor: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]: ...

    @abstractmethod
    def save_snapshot(self, data: dict[str, Any], idempotency_key: str | None = None) -> dict[str, Any]: ...

    @abstractmethod
    def list_snapshots(
        self, stock_id: str, limit: int, cursor: str | None
    ) -> tuple[list[dict[str, Any]], str | None]: ...

    @abstractmethod
    def save_daily_report(self, data: dict[str, Any]) -> dict[str, Any]: ...

    @abstractmethod
    def get_daily_report(self, analysis_date: str) -> dict[str, Any] | None: ...


_SERVER_FIELDS = {
    "stock_id",
    "prediction_id",
    "reassessment_id",
    "evaluation_id",
    "snapshot_id",
    "added_at",
    "updated_at",
    "created_at",
    "deleted_at",
}


def _payload_hash(data: dict[str, Any]) -> str:
    payload = {key: value for key, value in data.items() if key not in _SERVER_FIELDS}
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str, separators=(",", ":")).encode()
    ).hexdigest()


def _key_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


class MemoryRepository(Repository):
    def __init__(self) -> None:
        self._lock = RLock()
        self._data: dict[str, dict[str, dict[str, Any]]] = {
            "stocks": {},
            "stock_keys": {},
            "predictions": {},
            "reassessments": {},
            "evaluations": {},
            "evaluation_history": {},
            "market_snapshots": {},
            "daily_reports": {},
            "idempotency_keys": {},
        }

    def ping(self) -> bool:
        return True

    def _idempotent(
        self, collection: str, doc_id: str, data: dict[str, Any], idempotency_key: str | None
    ) -> dict[str, Any]:
        with self._lock:
            if idempotency_key:
                key = _key_hash(idempotency_key)
                existing = self._data["idempotency_keys"].get(key)
                payload_hash = _payload_hash(data)
                if existing:
                    if existing["payload_hash"] != payload_hash or existing["collection"] != collection:
                        raise ConflictError("Idempotency key was reused with different content")
                    return deepcopy(self._data[collection][existing["doc_id"]])
                self._data["idempotency_keys"][key] = {
                    "payload_hash": payload_hash,
                    "collection": collection,
                    "doc_id": doc_id,
                }
            self._data[collection][doc_id] = deepcopy(data)
            return deepcopy(data)

    def add_stock(self, data: dict[str, Any], idempotency_key: str | None = None) -> dict[str, Any]:
        with self._lock:
            if idempotency_key:
                key = _key_hash(idempotency_key)
                existing = self._data["idempotency_keys"].get(key)
                if existing:
                    if existing["payload_hash"] != _payload_hash(data):
                        raise ConflictError("Idempotency key was reused with different content")
                    return deepcopy(self._data["stocks"][existing["doc_id"]])
            key = f"{data['exchange']}:{data['trading_symbol']}"
            if key in self._data["stock_keys"]:
                raise ConflictError("A stock already exists for this exchange and trading symbol")
            stock = self._idempotent("stocks", data["stock_id"], data, idempotency_key)
            self._data["stock_keys"][key] = data["stock_id"]
            return stock

    def get_stock(self, stock_id: str) -> dict[str, Any] | None:
        with self._lock:
            value = self._data["stocks"].get(stock_id)
            return deepcopy(value) if value else None

    def get_stock_by_key(self, exchange: str, trading_symbol: str) -> dict[str, Any] | None:
        with self._lock:
            stock_id = self._data["stock_keys"].get(f"{exchange}:{trading_symbol}")
            value = self._data["stocks"].get(stock_id) if stock_id else None
            return deepcopy(value) if value else None

    def update_stock(self, stock_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if stock_id not in self._data["stocks"]:
                raise NotFoundError("Stock not found")
            self._data["stocks"][stock_id].update(deepcopy(changes))
            return deepcopy(self._data["stocks"][stock_id])

    def list_stocks(
        self, enabled_only: bool, limit: int, cursor: str | None
    ) -> tuple[list[dict[str, Any]], str | None]:
        with self._lock:
            values = list(self._data["stocks"].values())
            values = [v for v in values if not enabled_only or v.get("enabled")]
            values.sort(key=lambda v: v.get("updated_at", ""), reverse=True)
            offset = int(cursor) if cursor else 0
            page = values[offset : offset + limit]
            next_cursor = str(offset + limit) if offset + limit < len(values) else None
            return deepcopy(page), next_cursor

    def search_stocks(
        self, query: str, exchange: str | None, enabled_only: bool, limit: int
    ) -> list[dict[str, Any]]:
        q = query.casefold()
        with self._lock:
            values = list(self._data["stocks"].values())
            return deepcopy(
                [
                    v
                    for v in values
                    if (not enabled_only or v.get("enabled"))
                    and (not exchange or v.get("exchange") == exchange)
                    and (
                        q in v.get("trading_symbol", "").casefold()
                        or q in v.get("company_name", "").casefold()
                        or q in v.get("sector", "").casefold()
                    )
                ][0:limit]
            )

    def save_prediction(
        self, data: dict[str, Any], idempotency_key: str | None = None
    ) -> dict[str, Any]:
        return self._idempotent("predictions", data["prediction_id"], data, idempotency_key)

    def get_prediction(self, prediction_id: str) -> dict[str, Any] | None:
        with self._lock:
            value = self._data["predictions"].get(prediction_id)
            return deepcopy(value) if value else None

    def delete_prediction(self, prediction_id: str) -> bool:
        with self._lock:
            if prediction_id not in self._data["predictions"]:
                return False
            del self._data["predictions"][prediction_id]
            eval_ids = [
                eid
                for eid, ev in self._data["evaluations"].items()
                if ev.get("prediction_id") == prediction_id
            ]
            for eid in eval_ids:
                del self._data["evaluations"][eid]
            return True

    def list_predictions(
        self,
        stock_id: str | None = None,
        status: str | None = None,
        analysis_date: str | None = None,
        before_timestamp: str | None = None,
        limit: int = 100,
        cursor: str | None = None,
        descending: bool = True,
    ) -> tuple[list[dict[str, Any]], str | None]:
        with self._lock:
            values = list(self._data["predictions"].values())
            values = [
                v
                for v in values
                if (not stock_id or v.get("stock_id") == stock_id)
                and (not status or v.get("status") == status)
                and (not analysis_date or v.get("analysis_date") == analysis_date)
                and (
                    not before_timestamp
                    or v.get("analysis_timestamp", "") < before_timestamp
                )
            ]
            values.sort(key=lambda v: v.get("analysis_timestamp", ""), reverse=descending)
            offset = int(cursor) if cursor else 0
            page = values[offset : offset + limit]
            next_cursor = str(offset + limit) if offset + limit < len(values) else None
            return deepcopy(page), next_cursor

    def save_reassessment(
        self, data: dict[str, Any], idempotency_key: str | None = None
    ) -> dict[str, Any]:
        return self._idempotent("reassessments", data["reassessment_id"], data, idempotency_key)

    def list_reassessments(
        self, original_prediction_id: str, limit: int, cursor: str | None
    ) -> tuple[list[dict[str, Any]], str | None]:
        with self._lock:
            values = [
                v
                for v in self._data["reassessments"].values()
                if v.get("original_prediction_id") == original_prediction_id
            ]
            values.sort(key=lambda v: v.get("reassessment_timestamp", ""), reverse=True)
            offset = int(cursor) if cursor else 0
            page = values[offset : offset + limit]
            next_cursor = str(offset + limit) if offset + limit < len(values) else None
            return deepcopy(page), next_cursor

    def save_evaluation(
        self, data: dict[str, Any], idempotency_key: str | None = None
    ) -> dict[str, Any]:
        return self._idempotent("evaluations", data["evaluation_id"], data, idempotency_key)

    def get_evaluation_by_prediction(
        self, prediction_id: str
    ) -> dict[str, Any] | None:
        with self._lock:
            values = [
                v for v in self._data["evaluations"].values()
                if v.get("prediction_id") == prediction_id
            ]
            if not values:
                return None
            return deepcopy(max(values, key=lambda v: v.get("updated_at", "")))

    def save_evaluation_history(self, data: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._data["evaluation_history"][data["history_id"]] = deepcopy(data)
            return deepcopy(data)

    def list_evaluation_history(
        self, prediction_id: str
    ) -> list[dict[str, Any]]:
        with self._lock:
            values = [
                v for v in self._data["evaluation_history"].values()
                if v.get("prediction_id") == prediction_id
            ]
            values.sort(key=lambda v: v.get("created_at", ""))
            return deepcopy(values)

    def list_evaluations(
        self,
        stock_id: str | None = None,
        horizon: str | None = None,
        limit: int = 100,
        cursor: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        with self._lock:
            values = [
                v
                for v in self._data["evaluations"].values()
                if (not stock_id or v.get("stock_id") == stock_id)
                and (not horizon or v.get("prediction_horizon") == horizon)
            ]
            values.sort(key=lambda v: v.get("actual_timestamp", ""), reverse=True)
            offset = int(cursor) if cursor else 0
            page = values[offset : offset + limit]
            next_cursor = str(offset + limit) if offset + limit < len(values) else None
            return deepcopy(page), next_cursor

    def save_snapshot(
        self, data: dict[str, Any], idempotency_key: str | None = None
    ) -> dict[str, Any]:
        return self._idempotent("market_snapshots", data["snapshot_id"], data, idempotency_key)

    def list_snapshots(
        self, stock_id: str, limit: int, cursor: str | None
    ) -> tuple[list[dict[str, Any]], str | None]:
        with self._lock:
            values = [
                v for v in self._data["market_snapshots"].values() if v.get("stock_id") == stock_id
            ]
            values.sort(key=lambda v: v.get("timestamp", ""), reverse=True)
            offset = int(cursor) if cursor else 0
            page = values[offset : offset + limit]
            next_cursor = str(offset + limit) if offset + limit < len(values) else None
            return deepcopy(page), next_cursor

    def save_daily_report(self, data: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._data["daily_reports"][data["analysis_date"]] = deepcopy(data)
            return deepcopy(data)

    def get_daily_report(self, analysis_date: str) -> dict[str, Any] | None:
        with self._lock:
            value = self._data["daily_reports"].get(analysis_date)
            return deepcopy(value) if value else None


class FirestoreRepository(Repository):
    def __init__(self) -> None:
        import firebase_admin
        from firebase_admin import firestore

        try:
            app = firebase_admin.get_app()
        except ValueError as exc:
            raise RepositoryError(
                "Firebase Admin SDK is not initialized"
            ) from exc
        self._db = firestore.client(app=app)

    def ping(self) -> bool:
        self._db.collection("system_config").document("_health").get()
        return True

    def _write_idempotent(
        self, collection: str, doc_id: str, data: dict[str, Any], idempotency_key: str | None
    ) -> dict[str, Any]:
        if not idempotency_key:
            self._db.collection(collection).document(doc_id).set(data)
            return data

        key_ref = self._db.collection("idempotency_keys").document(_key_hash(idempotency_key))
        target_ref = self._db.collection(collection).document(doc_id)
        payload_hash = _payload_hash(data)
        transaction = self._db.transaction()

        @firebase_firestore.transactional
        def write(tx):
            existing_key = _transaction_get(tx, key_ref)
            if existing_key.exists:
                existing = existing_key.to_dict()
                if (
                    existing["payload_hash"] != payload_hash
                    or existing["collection"] != collection
                ):
                    raise ConflictError("Idempotency key was reused with different content")
                existing_ref = self._db.collection(collection).document(
                    existing["doc_id"]
                )
                target = _transaction_get(tx, existing_ref)
                if not target.exists:
                    raise RepositoryError("Idempotency record points to missing document")
                return target.to_dict()
            tx.set(
                key_ref,
                {
                    "payload_hash": payload_hash,
                    "collection": collection,
                    "doc_id": doc_id,
                },
            )
            tx.set(target_ref, data)
            return data

        return write(transaction)

    def add_stock(self, data: dict[str, Any], idempotency_key: str | None = None) -> dict[str, Any]:
        key = f"{data['exchange']}:{data['trading_symbol']}"
        key_ref = self._db.collection("stock_keys").document(_key_hash(key))
        stock_ref = self._db.collection("stocks").document(data["stock_id"])
        idempotency_ref = (
            self._db.collection("idempotency_keys").document(_key_hash(idempotency_key))
            if idempotency_key
            else None
        )
        transaction = self._db.transaction()

        @firebase_firestore.transactional
        def write(tx):
            if idempotency_ref:
                existing_key = _transaction_get(tx, idempotency_ref)
                if existing_key.exists:
                    existing = existing_key.to_dict()
                    if (
                        existing["payload_hash"] != _payload_hash(data)
                        or existing["collection"] != "stocks"
                    ):
                        raise ConflictError(
                            "Idempotency key was reused with different content"
                        )
                    existing_ref = self._db.collection("stocks").document(
                        existing["doc_id"]
                    )
                    target = _transaction_get(tx, existing_ref)
                    if not target.exists:
                        raise RepositoryError("Idempotency record points to missing document")
                    return target.to_dict()

            existing = _transaction_get(tx, key_ref)
            if existing.exists:
                raise ConflictError("A stock already exists for this exchange and trading symbol")
            if idempotency_ref:
                tx.set(
                    idempotency_ref,
                    {
                        "payload_hash": _payload_hash(data),
                        "collection": "stocks",
                        "doc_id": data["stock_id"],
                    },
                )
            tx.set(key_ref, {"stock_id": data["stock_id"]})
            tx.set(stock_ref, data)
            return data

        return write(transaction)

    def get_stock(self, stock_id: str) -> dict[str, Any] | None:
        snapshot = self._db.collection("stocks").document(stock_id).get()
        return snapshot.to_dict() if snapshot.exists else None

    def get_stock_by_key(self, exchange: str, trading_symbol: str) -> dict[str, Any] | None:
        key = _key_hash(f"{exchange}:{trading_symbol}")
        snapshot = self._db.collection("stock_keys").document(key).get()
        if not snapshot.exists:
            return None
        return self.get_stock(snapshot.to_dict()["stock_id"])

    def update_stock(self, stock_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        ref = self._db.collection("stocks").document(stock_id)
        snapshot = ref.get()
        if not snapshot.exists:
            raise NotFoundError("Stock not found")
        ref.update(changes)
        updated = snapshot.to_dict()
        updated.update(changes)
        return updated

    def _list(
        self,
        collection: str,
        filters: list[tuple[str, str, Any]],
        order_by: str,
        limit: int,
        cursor: str | None,
        descending: bool = True,
    ) -> tuple[list[dict[str, Any]], str | None]:
        from google.cloud.firestore_v1.base_query import FieldFilter

        query = self._db.collection(collection)
        for field, op, value in filters:
            query = query.where(filter=FieldFilter(field, op, value))
        direction = Query.DESCENDING if descending else Query.ASCENDING
        query = query.order_by(order_by, direction=direction).limit(limit)
        if cursor:
            cursor_snapshot = self._db.collection(collection).document(cursor).get()
            if cursor_snapshot.exists:
                query = query.start_after(cursor_snapshot)
        documents = list(query.stream())
        next_cursor = documents[-1].id if len(documents) == limit else None
        return [doc.to_dict() for doc in documents], next_cursor

    def list_stocks(
        self, enabled_only: bool, limit: int, cursor: str | None
    ) -> tuple[list[dict[str, Any]], str | None]:
        filters = [("enabled", "==", True)] if enabled_only else []
        return self._list("stocks", filters, "updated_at", limit, cursor)

    def search_stocks(
        self, query: str, exchange: str | None, enabled_only: bool, limit: int
    ) -> list[dict[str, Any]]:
        filters: list[tuple[str, str, Any]] = []
        if exchange:
            filters.append(("exchange", "==", exchange))
        if enabled_only:
            filters.append(("enabled", "==", True))
        documents, _ = self._list("stocks", filters, "updated_at", limit * 5, None)
        q = query.casefold()
        return [
            item
            for item in documents
            if q in item.get("trading_symbol", "").casefold()
            or q in item.get("company_name", "").casefold()
            or q in item.get("sector", "").casefold()
        ][0:limit]

    def save_prediction(
        self, data: dict[str, Any], idempotency_key: str | None = None
    ) -> dict[str, Any]:
        return self._write_idempotent(
            "predictions", data["prediction_id"], data, idempotency_key
        )

    def get_prediction(self, prediction_id: str) -> dict[str, Any] | None:
        snapshot = self._db.collection("predictions").document(prediction_id).get()
        return snapshot.to_dict() if snapshot.exists else None

    def delete_prediction(self, prediction_id: str) -> bool:
        doc_ref = self._db.collection("predictions").document(prediction_id)
        if not doc_ref.get().exists:
            return False
        doc_ref.delete()
        eval_docs = (
            self._db.collection("evaluations")
            .where("prediction_id", "==", prediction_id)
            .stream()
        )
        for ev_doc in eval_docs:
            ev_doc.reference.delete()
        return True

    def list_predictions(
        self,
        stock_id: str | None = None,
        status: str | None = None,
        analysis_date: str | None = None,
        before_timestamp: str | None = None,
        limit: int = 100,
        cursor: str | None = None,
        descending: bool = True,
    ) -> tuple[list[dict[str, Any]], str | None]:
        filters = []
        if stock_id:
            filters.append(("stock_id", "==", stock_id))
        if status:
            filters.append(("status", "==", status))
        if analysis_date:
            filters.append(("analysis_date", "==", analysis_date))
        if before_timestamp:
            filters.append(("analysis_timestamp", "<", before_timestamp))
        return self._list(
            "predictions", filters, "analysis_timestamp", limit, cursor, descending
        )

    def save_reassessment(
        self, data: dict[str, Any], idempotency_key: str | None = None
    ) -> dict[str, Any]:
        return self._write_idempotent(
            "reassessments", data["reassessment_id"], data, idempotency_key
        )

    def list_reassessments(
        self, original_prediction_id: str, limit: int, cursor: str | None
    ) -> tuple[list[dict[str, Any]], str | None]:
        return self._list(
            "reassessments",
            [("original_prediction_id", "==", original_prediction_id)],
            "reassessment_timestamp",
            limit,
            cursor,
        )

    def save_evaluation(
        self, data: dict[str, Any], idempotency_key: str | None = None
    ) -> dict[str, Any]:
        return self._write_idempotent(
            "evaluations", data["evaluation_id"], data, idempotency_key
        )

    def get_evaluation_by_prediction(
        self, prediction_id: str
    ) -> dict[str, Any] | None:
        documents = (
            self._db.collection("evaluations")
            .where("prediction_id", "==", prediction_id)
            .limit(1)
            .stream()
        )
        first = next(iter(documents), None)
        return first.to_dict() if first else None

    def save_evaluation_history(self, data: dict[str, Any]) -> dict[str, Any]:
        self._db.collection("evaluation_history").document(
            data["history_id"]
        ).set(data)
        return data

    def list_evaluation_history(
        self, prediction_id: str
    ) -> list[dict[str, Any]]:
        documents = (
            self._db.collection("evaluation_history")
            .where("prediction_id", "==", prediction_id)
            .order_by("created_at")
            .stream()
        )
        return [document.to_dict() for document in documents]

    def list_evaluations(
        self,
        stock_id: str | None = None,
        horizon: str | None = None,
        limit: int = 100,
        cursor: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        filters = []
        if stock_id:
            filters.append(("stock_id", "==", stock_id))
        if horizon:
            filters.append(("prediction_horizon", "==", horizon))
        return self._list("evaluations", filters, "actual_timestamp", limit, cursor)

    def save_snapshot(
        self, data: dict[str, Any], idempotency_key: str | None = None
    ) -> dict[str, Any]:
        return self._write_idempotent(
            "market_snapshots", data["snapshot_id"], data, idempotency_key
        )

    def list_snapshots(
        self, stock_id: str, limit: int, cursor: str | None
    ) -> tuple[list[dict[str, Any]], str | None]:
        return self._list(
            "market_snapshots",
            [("stock_id", "==", stock_id)],
            "timestamp",
            limit,
            cursor,
        )

    def save_daily_report(self, data: dict[str, Any]) -> dict[str, Any]:
        self._db.collection("daily_reports").document(data["analysis_date"]).set(data)
        return data

    def get_daily_report(self, analysis_date: str) -> dict[str, Any] | None:
        snapshot = self._db.collection("daily_reports").document(analysis_date).get()
        return snapshot.to_dict() if snapshot.exists else None
