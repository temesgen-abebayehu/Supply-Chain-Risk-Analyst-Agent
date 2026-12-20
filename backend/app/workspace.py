from datetime import datetime, timedelta, timezone
from pathlib import Path


SCOPES = ["https://www.googleapis.com/auth/gmail.send", "https://www.googleapis.com/auth/calendar"]


class WorkspaceError(RuntimeError):
    pass


def credentials(credentials_file: str, token_file: str):
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow

        token = Path(token_file)
        creds = Credentials.from_authorized_user_file(str(token), SCOPES) if token.exists() else None
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        if not creds or not creds.valid:
            if not Path(credentials_file).exists():
                raise WorkspaceError(f"Google OAuth credentials file not found: {credentials_file}")
            creds = InstalledAppFlow.from_client_secrets_file(credentials_file, SCOPES).run_local_server(port=0)
            token.write_text(creds.to_json(), encoding="utf-8")
        return creds
    except WorkspaceError:
        raise
    except Exception as error:
        raise WorkspaceError(str(error)) from error


def send_supplier_email(supplier: dict, order: dict, risk: dict, credentials_file: str, token_file: str) -> dict:
    if not supplier.get("email"):
        raise WorkspaceError("Supplier has no email address")
    from base64 import urlsafe_b64encode
    from email.mime.text import MIMEText
    from googleapiclient.discovery import build

    message = MIMEText(f"Hello,\n\nPlease confirm the status and revised delivery date for {order['product']} ({order['route']}).\n\nRegards")
    message["to"] = supplier["email"]
    message["subject"] = f"Delivery update requested: {order['product']}"
    raw = urlsafe_b64encode(message.as_bytes()).decode()
    sent = build("gmail", "v1", credentials=credentials(credentials_file, token_file)).users().messages().send(userId="me", body={"raw": raw}).execute()
    return {"provider": "Gmail", "message_id": sent.get("id"), "sent_at": datetime.now(timezone.utc).isoformat()}


def send_plan_email(supplier: dict, order: dict, plan: dict, credentials_file: str, token_file: str, importer_email: str | None = None) -> dict:
    if not supplier.get("email"):
        raise WorkspaceError("Supplier has no email address")
    from base64 import urlsafe_b64encode
    from email.mime.text import MIMEText
    from googleapiclient.discovery import build

    lines = "\n".join(f"- Week {item['week']}: {item['quantity']} units by {item['shipping_mode']}" for item in plan.get("order_lines", []) if item["supplier_id"] == supplier["id"])
    message = MIMEText(f"Hello,\n\nPlease confirm the following order plan for {order['product']}:\n{lines}\n\nPlease reply with the earliest confirmed delivery date.\n\nRegards")
    message["to"] = supplier["email"]
    if importer_email:
        message["cc"] = importer_email
    message["subject"] = f"Order plan confirmation: {order['product']}"
    raw = urlsafe_b64encode(message.as_bytes()).decode()
    sent = build("gmail", "v1", credentials=credentials(credentials_file, token_file)).users().messages().send(userId="me", body={"raw": raw}).execute()
    return {"provider": "Gmail", "message_id": sent.get("id"), "sent_at": datetime.now(timezone.utc).isoformat()}


def create_calendar_reminder(order: dict, risk: dict, credentials_file: str, token_file: str) -> dict:
    from googleapiclient.discovery import build

    start = datetime.now(timezone.utc) + timedelta(days=2)
    event = {"summary": f"Follow up: {order['product']} supplier", "description": f"Check supplier response for {order['route']}. Expected stockout: {risk['stockout_date']}", "start": {"dateTime": start.isoformat()}, "end": {"dateTime": (start + timedelta(minutes=30)).isoformat()}}
    created = build("calendar", "v3", credentials=credentials(credentials_file, token_file)).events().insert(calendarId="primary", body=event).execute()
    return {"provider": "Google Calendar", "event_id": created.get("id"), "created_at": datetime.now(timezone.utc).isoformat(), "scheduled_for": start.isoformat()}


def check_supplier_reply(supplier: dict, sent_at: str, credentials_file: str, token_file: str) -> bool:
    from googleapiclient.discovery import build

    sent = datetime.fromisoformat(sent_at.replace("Z", "+00:00"))
    query = f"from:{supplier['email']} after:{int(sent.timestamp())}"
    service = build("gmail", "v1", credentials=credentials(credentials_file, token_file))
    response = service.users().messages().list(userId="me", q=query, maxResults=1).execute()
    return bool(response.get("messages"))


def create_renudge_draft(supplier: dict, order: dict, credentials_file: str, token_file: str) -> dict:
    from base64 import urlsafe_b64encode
    from email.mime.text import MIMEText
    from googleapiclient.discovery import build

    message = MIMEText(f"Hello,\n\nFollowing up on our delivery-status request for {order['product']} ({order['route']}). Please confirm the current delivery date.\n\nRegards")
    message["to"] = supplier["email"]
    message["subject"] = f"Follow-up: delivery update for {order['product']}"
    raw = urlsafe_b64encode(message.as_bytes()).decode()
    draft = build("gmail", "v1", credentials=credentials(credentials_file, token_file)).users().drafts().create(userId="me", body={"message": {"raw": raw}}).execute()
    return {"provider": "Gmail", "draft_id": draft.get("id"), "created_at": datetime.now(timezone.utc).isoformat()}
