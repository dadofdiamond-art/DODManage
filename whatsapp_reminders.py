"""Automatic WhatsApp reminder evaluator, sender, and configuration store."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from typing import Any, Callable

from database import list_all_orders, mark_reminder_sent
from pg_compat import borrow_pg_connection, return_pg_connection, use_supabase

SHIPPED_OR_DONE_STATUSES = {"Shipped", "Delivered", "Review"}


def _pg_get_setting(key: str) -> Any | None:
    if not use_supabase():
        return None
    raw, pg = borrow_pg_connection(schema="public")
    try:
        pg.execute(
            """
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        row = pg.execute("SELECT value_json FROM app_settings WHERE key = ?", (key,)).fetchone()
        pg.commit()
        if row and row.get("value_json"):
            return json.loads(row["value_json"])
    except Exception:
        pg.rollback()
    finally:
        return_pg_connection(raw)
    return None


def _pg_set_setting(key: str, value: Any) -> bool:
    if not use_supabase():
        return False
    raw, pg = borrow_pg_connection(schema="public")
    try:
        pg.execute(
            """
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value_json TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        pg.execute(
            """
            INSERT INTO app_settings (key, value_json, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT (key) DO UPDATE SET value_json = EXCLUDED.value_json, updated_at = CURRENT_TIMESTAMP
            """,
            (key, json.dumps(value, ensure_ascii=False)),
        )
        pg.commit()
        return True
    except Exception:
        pg.rollback()
        return False
    finally:
        return_pg_connection(raw)


def _parse_created_at(raw_val: str | None) -> datetime | None:
    if not raw_val:
        return None
    text = str(raw_val).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    return None


def load_whatsapp_config(config_path: str) -> dict[str, Any]:
    """Load WhatsApp reminder settings from JSON config with environment fallbacks."""
    defaults: dict[str, Any] = {
        "enabled": True,
        "provider": os.environ.get("WHATSAPP_PROVIDER", "webhook"),
        "api_url": os.environ.get("WHATSAPP_API_URL", ""),
        "api_token": os.environ.get("WHATSAPP_API_TOKEN", ""),
        "group_id": os.environ.get("WHATSAPP_GROUP_ID", ""),
        "dispatch_hour": int(os.environ.get("WHATSAPP_DISPATCH_HOUR", "17")),
    }
    if use_supabase():
        pg_saved = _pg_get_setting("whatsapp_config")
        if isinstance(pg_saved, dict):
            defaults.update(pg_saved)
            return defaults
    if config_path and os.path.isfile(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as fh:
                saved = json.load(fh)
            if isinstance(saved, dict):
                defaults.update(saved)
        except (OSError, json.JSONDecodeError):
            pass
    return defaults


def save_whatsapp_config(data: dict[str, Any], config_path: str) -> dict[str, Any]:
    """Persist WhatsApp reminder settings to JSON config."""
    current = load_whatsapp_config(config_path)
    for key in ("enabled", "provider", "api_url", "api_token", "group_id", "dispatch_hour"):
        if key in data and data[key] is not None:
            if key == "enabled":
                current[key] = bool(data[key])
            elif key == "dispatch_hour":
                try:
                    current[key] = max(0, min(23, int(data[key])))
                except (TypeError, ValueError):
                    pass
            else:
                current[key] = str(data[key]).strip()

    if use_supabase():
        _pg_set_setting("whatsapp_config", current)
    if config_path:
        try:
            os.makedirs(os.path.dirname(os.path.abspath(config_path)), exist_ok=True)
            with open(config_path, "w", encoding="utf-8") as fh:
                json.dump(current, fh, indent=2)
        except OSError:
            pass
    return current


def load_reminder_logs(log_path: str) -> list[dict[str, Any]]:
    if use_supabase():
        pg_logs = _pg_get_setting("whatsapp_logs")
        if isinstance(pg_logs, list):
            return pg_logs
    if not log_path or not os.path.isfile(log_path):
        return []
    try:
        with open(log_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def append_reminder_logs(entries: list[dict[str, Any]], log_path: str) -> None:
    if not entries:
        return
    existing = load_reminder_logs(log_path)
    combined = (entries + existing)[:100]
    if use_supabase():
        _pg_set_setting("whatsapp_logs", combined)
    if log_path:
        try:
            os.makedirs(os.path.dirname(os.path.abspath(log_path)), exist_ok=True)
            with open(log_path, "w", encoding="utf-8") as fh:
                json.dump(combined, fh, indent=2)
        except OSError:
            pass


def build_cad_reminder_message(store_name: str, customer_name: str, order_id: str) -> str:
    return (
        f"*24h CAD Reminder*\n"
        f"Store: {store_name}\n"
        f"Customer: {customer_name}\n"
        f"Order ID: {order_id}\n"
        f"Issue: No CAD Image"
    )


def build_dispatch_reminder_message(
    store_name: str,
    customer_name: str,
    order_id: str,
    dispatch_date: str,
) -> str:
    return (
        f"*Dispatch Tomorrow Reminder (5 PM)*\n"
        f"Store: {store_name}\n"
        f"Customer: {customer_name}\n"
        f"Order ID: {order_id}\n"
        f"Dispatch Date: {dispatch_date}\n"
        f"Issue: Dispatch Tomorrow - Not Shipped Yet"
    )


def evaluate_due_reminders(
    orders: list[dict[str, Any]],
    store_name: str,
    now: datetime | None = None,
    dispatch_hour: int = 17,
) -> list[dict[str, Any]]:
    """Return due 24h CAD overdue and 1-day-before-dispatch (5 PM) reminders for a store."""
    current = now or datetime.now()
    tomorrow_str = (current.date() + timedelta(days=1)).isoformat()
    due: list[dict[str, Any]] = []

    for order in orders:
        order_id = order.get("order_id") or ""
        customer_name = order.get("customer_name") or "Customer"
        cad_no = (order.get("cad_image_no") or "").strip()

        # 1. 24-hour CAD overdue reminder
        if not cad_no and not order.get("cad_reminder_sent_at"):
            created_dt = _parse_created_at(order.get("created_at"))
            if created_dt is not None and current >= created_dt + timedelta(hours=24):
                msg = build_cad_reminder_message(store_name, customer_name, order_id)
                due.append(
                    {
                        "store_name": store_name,
                        "order_id": order_id,
                        "customer_name": customer_name,
                        "reminder_type": "cad",
                        "issue": "No CAD Image",
                        "dispatch_date": order.get("dispatch_date") or "",
                        "message": msg,
                        "wa_link": f"https://wa.me/?text={urllib.parse.quote(msg)}",
                    }
                )

        # 2. 1-day before dispatch at 5:00 PM (17:00) reminder if not shipped yet
        dispatch_date = (order.get("dispatch_date") or "").strip()
        statuses = set(order.get("shipping_statuses") or [])
        is_shipped = bool(statuses & SHIPPED_OR_DONE_STATUSES)
        if (
            dispatch_date == tomorrow_str
            and current.hour >= dispatch_hour
            and not is_shipped
            and not order.get("dispatch_reminder_sent_at")
        ):
            msg = build_dispatch_reminder_message(store_name, customer_name, order_id, dispatch_date)
            due.append(
                {
                    "store_name": store_name,
                    "order_id": order_id,
                    "customer_name": customer_name,
                    "reminder_type": "dispatch",
                    "issue": "Dispatch Tomorrow - Not Shipped Yet",
                    "dispatch_date": dispatch_date,
                    "message": msg,
                    "wa_link": f"https://wa.me/?text={urllib.parse.quote(msg)}",
                }
            )

    return due


def send_whatsapp_message(message: str, config: dict[str, Any]) -> tuple[bool, str]:
    """Send a WhatsApp message to the configured group/webhook endpoint."""
    api_url = (config.get("api_url") or "").strip()
    if not api_url:
        return False, "No WhatsApp API/Webhook URL configured."

    provider = (config.get("provider") or "webhook").strip().lower()
    group_id = (config.get("group_id") or "").strip()
    api_token = (config.get("api_token") or "").strip()

    if provider == "greenapi":
        body_dict: dict[str, Any] = {"chatId": group_id, "message": message}
    elif provider == "ultramsg":
        body_dict = {"token": api_token, "to": group_id, "body": message}
    else:
        body_dict = {
            "group_id": group_id,
            "chatId": group_id,
            "message": message,
            "text": message,
        }

    headers = {"Content-Type": "application/json"}
    if api_token and provider not in ("greenapi", "ultramsg"):
        headers["Authorization"] = f"Bearer {api_token}"

    req = urllib.request.Request(
        api_url,
        data=json.dumps(body_dict).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            if 200 <= resp.status < 300:
                return True, f"Sent (HTTP {resp.status})"
            return False, f"HTTP {resp.status}"
    except urllib.error.URLError as exc:
        return False, str(exc)


def process_store_reminders(
    stores_with_db: list[tuple[str, str]],
    config_path: str,
    log_path: str,
    now: datetime | None = None,
    sender_fn: Callable[[str, dict[str, Any]], tuple[bool, str]] | None = None,
) -> dict[str, Any]:
    """Check all stores for due WhatsApp reminders, send if configured, and log results."""
    config = load_whatsapp_config(config_path)
    if not config.get("enabled", True):
        return {"due": [], "sent": [], "errors": []}

    current = now or datetime.now()
    dispatch_hour = int(config.get("dispatch_hour", 17))
    send_fn = sender_fn or send_whatsapp_message
    has_endpoint = bool((config.get("api_url") or "").strip()) or sender_fn is not None

    all_due: list[dict[str, Any]] = []
    sent_items: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    log_entries: list[dict[str, Any]] = []
    now_str = current.strftime("%Y-%m-%d %I:%M %p")

    for store_name, db_path in stores_with_db:
        orders = list_all_orders(db_path=db_path)
        due_items = evaluate_due_reminders(orders, store_name, now=current, dispatch_hour=dispatch_hour)
        for item in due_items:
            all_due.append(item)
            if has_endpoint:
                ok, detail = send_fn(item["message"], config)
                if ok:
                    mark_reminder_sent(item["order_id"], item["reminder_type"], now_str, db_path=db_path)
                    item["status"] = "sent"
                    item["sent_at"] = now_str
                    sent_items.append(item)
                    log_entries.append({**item, "status": "sent", "timestamp": now_str, "detail": detail})
                else:
                    item["status"] = "failed"
                    item["detail"] = detail
                    errors.append(item)
                    log_entries.append({**item, "status": "failed", "timestamp": now_str, "detail": detail})
            else:
                item["status"] = "pending_config"

    if log_entries:
        append_reminder_logs(log_entries, log_path)

    return {"due": all_due, "sent": sent_items, "errors": errors}
