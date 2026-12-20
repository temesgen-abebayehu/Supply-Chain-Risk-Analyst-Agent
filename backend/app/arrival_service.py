from datetime import date, datetime, timezone

from .repository import MongoRepository


def due_arrival_prompts(repository: MongoRepository) -> list[dict]:
    today = date.today().isoformat()
    prompts = []
    for order in repository.orders.find({"due_date": {"$exists": True, "$ne": None}, "arrival_status": {"$in": [None, "pending"]}}):
        due_date = order.get("due_date")
        is_due = due_date <= today
        prompts.append({"order_id": order["id"], "product": order["product"], "due_date": due_date, "status": "awaiting_user_confirmation" if is_due else "upcoming_confirmation", "is_due": is_due})
    return prompts
