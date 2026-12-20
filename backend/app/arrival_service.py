from datetime import date, datetime, timezone

from .repository import MongoRepository


def due_arrival_prompts(repository: MongoRepository) -> list[dict]:
    today = date.today().isoformat()
    prompts = []
    for order in repository.orders.find({"due_date": {"$lte": today}, "arrival_status": {"$in": [None, "pending"]}}):
        prompts.append({"order_id": order["id"], "product": order["product"], "due_date": order.get("due_date"), "status": "awaiting_user_confirmation"})
    return prompts
