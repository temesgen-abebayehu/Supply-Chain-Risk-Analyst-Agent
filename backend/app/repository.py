from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pymongo import ASCENDING, MongoClient, ReturnDocument
from pymongo.collection import Collection
from bson import ObjectId


class MongoRepository:
    """MongoDB Atlas repository for suppliers, products, orders and audit data."""

    def __init__(self, uri: str, database: str):
        if not uri:
            raise RuntimeError("MONGODB_URI is required. Copy backend/.env.example to .env and configure MongoDB Atlas.")
        self.client = MongoClient(uri, serverSelectionTimeoutMS=5000)
        self.db = self.client[database]
        self.client.admin.command("ping")
        self._ensure_indexes()

    def _ensure_indexes(self) -> None:
        self.users.create_index([("id", ASCENDING)], unique=True)
        self.users.create_index([("email", ASCENDING)], unique=True)
        self.suppliers.create_index([("id", ASCENDING)], unique=True)
        self.products.create_index([("id", ASCENDING)], unique=True)
        self.orders.create_index([("id", ASCENDING)], unique=True)
        self.plans.create_index([("id", ASCENDING)], unique=True)
        self.plans.create_index([("order_id", ASCENDING), ("created_at", ASCENDING)])
        self.trade_cache.create_index([("id", ASCENDING)], unique=True)
        self.trade_cache.create_index([("source", ASCENDING), ("hs_code", ASCENDING), ("origin_country", ASCENDING)])
        self.trade_cache.create_index([("expires_at", ASCENDING)])
        self.sourcing.create_index([("id", ASCENDING)], unique=True)
        self.sourcing.create_index([("product_id", ASCENDING), ("created_at", ASCENDING)])
        self.signals.create_index([("order_id", ASCENDING), ("observed_at", ASCENDING)])
        self.signals.create_index([("order_id", ASCENDING), ("active", ASCENDING)])
        self.actions.create_index([("created_at", ASCENDING)])
        self.actions.create_index([("type", ASCENDING), ("order_id", ASCENDING), ("decision", ASCENDING)])

    @property
    def users(self) -> Collection:
        return self.db["users"]

    @property
    def suppliers(self) -> Collection:
        return self.db["suppliers"]

    @property
    def products(self) -> Collection:
        return self.db["products"]

    @property
    def orders(self) -> Collection:
        return self.db["orders"]

    @property
    def signals(self) -> Collection:
        return self.db["signals"]

    @property
    def risks(self) -> Collection:
        return self.db["risks"]

    @property
    def actions(self) -> Collection:
        return self.db["actions"]

    @property
    def settings(self) -> Collection:
        return self.db["settings"]

    @property
    def plans(self) -> Collection:
        return self.db["plans"]

    @property
    def trade_cache(self) -> Collection:
        return self.db["trade_cache"]

    @property
    def sourcing(self) -> Collection:
        return self.db["sourcing"]

    @staticmethod
    def clean(document: dict | None) -> dict | None:
        if document is None:
            return None
        def sanitize(value):
            if isinstance(value, ObjectId):
                return str(value)
            if isinstance(value, dict):
                return {key: sanitize(item) for key, item in value.items() if key != "_id"}
            if isinstance(value, list):
                return [sanitize(item) for item in value]
            return value
        return sanitize(document)

    def list(self, collection: Collection) -> list[dict]:
        return [self.clean(item) for item in collection.find({})]

    def get(self, collection: Collection, item_id: str) -> dict | None:
        return self.clean(collection.find_one({"id": item_id}))

    def insert(self, collection: Collection, document: dict) -> dict:
        collection.insert_one(document)
        return self.clean(document)

    def replace(self, collection: Collection, item_id: str, document: dict) -> dict | None:
        result = collection.replace_one({"id": item_id}, document)
        return self.clean(document) if result.matched_count else None

    def delete(self, collection: Collection, item_id: str) -> bool:
        return collection.delete_one({"id": item_id}).deleted_count == 1

    def get_settings(self, owner_id: str | None = None) -> dict:
        query = {"key": "risk_rules"}
        if owner_id:
            query["owner_id"] = owner_id
        return self.clean(self.settings.find_one(query)) or {}

    def save_settings(self, document: dict, owner_id: str | None = None) -> dict:
        query = {"key": "risk_rules", **({"owner_id": owner_id} if owner_id else {})}
        self.settings.replace_one(query, {"key": "risk_rules", **({"owner_id": owner_id} if owner_id else {}), **document}, upsert=True)
        return document

    def add_action(self, document: dict) -> dict:
        return self.insert(self.actions, document)

    def update_action(self, action_id: str, updates: dict) -> dict | None:
        result = self.actions.find_one_and_update({"id": action_id}, {"$set": updates}, return_document=ReturnDocument.AFTER)
        return self.clean(result)

    def find_action(self, query: dict) -> dict | None:
        return self.clean(self.actions.find_one(query))

    def add_signals(self, order_id: str, signals: list[dict]) -> None:
        self.signals.update_many({"order_id": order_id, "active": True}, {"$set": {"active": False}})
        if signals:
            self.signals.insert_many([{**signal, "order_id": order_id, "active": True} for signal in signals])

    def list_signals(self, order_id: str) -> list[dict]:
        return [{key: value for key, value in item.items() if key not in {"order_id", "active"}} for item in self.signals.find({"order_id": order_id, "active": True}, {"_id": 0})]

    def save_risk(self, risk: dict) -> None:
        self.risks.replace_one({"id": risk["id"]}, risk, upsert=True)

    def latest_run(self) -> dict | None:
        return self.clean(self.actions.find_one({"type": "risk_check"}, sort=[("created_at", -1)]))

    def get_trade_cache(self, key: str) -> dict | None:
        return self.clean(self.trade_cache.find_one({"id": key}))

    def save_trade_cache(self, document: dict) -> dict:
        self.trade_cache.replace_one({"id": document["id"]}, document, upsert=True)
        return document
