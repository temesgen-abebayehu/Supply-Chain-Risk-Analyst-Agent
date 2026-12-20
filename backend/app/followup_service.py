from datetime import datetime, timezone

from .repository import MongoRepository
from .workspace import check_supplier_reply, create_renudge_draft


def process_due_followups(repository: MongoRepository, settings) -> tuple[int, list[str]]:
    """Check approved supplier messages that have been waiting for 48 hours."""
    cutoff = datetime.now(timezone.utc).timestamp() - (48 * 60 * 60)
    checked = 0
    warnings: list[str] = []
    query = {"type": "plan_decision", "decision": "Approved", "status": "completed", "follow_up": {"$exists": False}}
    for action in repository.actions.find(query):
        emails = action.get("emails") or []
        sent_at = emails[0].get("sent_at") if emails else (action.get("email") or {}).get("sent_at")
        if not sent_at or datetime.fromisoformat(sent_at.replace("Z", "+00:00")).timestamp() > cutoff:
            continue
        order = repository.get(repository.orders, action["order_id"])
        supplier = repository.get(repository.suppliers, order["supplier_id"]) if order else None
        if not order or not supplier:
            warnings.append(f"Follow-up skipped for {action['id']}: order or supplier no longer exists")
            continue
        try:
            replied = check_supplier_reply(supplier, sent_at, settings.google_credentials_file, settings.google_token_file)
            follow_up = {"checked_at": datetime.now(timezone.utc).isoformat(), "reply_found": replied}
            if not replied:
                follow_up["draft"] = create_renudge_draft(supplier, order, settings.google_credentials_file, settings.google_token_file)
                repository.replace(repository.orders, order["id"], {**order, "workflow_status": "sent", "supplier_confirmation_status": "requested"})
            else:
                repository.replace(repository.orders, order["id"], {**order, "workflow_status": "acknowledged", "supplier_confirmation_status": "acknowledged"})
            repository.update_action(action["id"], {"follow_up": follow_up})
            checked += 1
        except Exception as error:
            warnings.append(f"Follow-up check failed for {action['id']}: {error}")
    return checked, warnings
