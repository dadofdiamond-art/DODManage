"""SQLite database layer for Dad Of Diamond order management."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator

from pg_compat import borrow_pg_connection, return_pg_connection, schema_for_db_path, use_supabase
from redis_cache import cache_get, cache_set, invalidate_db_cache

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "orders.db")
_INITIALIZED_DBS: set[str] = set()


def get_db_path(db_path: str | None = None) -> str:
    """Resolve the active SQLite database path."""
    if db_path:
        return db_path
    return os.environ.get("DOD_DB_PATH", DEFAULT_DB_PATH)


@contextmanager
def get_connection(db_path: str | None = None) -> Iterator[Any]:
    """Yield a Supabase Postgres or configured SQLite connection."""
    resolved = get_db_path(db_path)
    if use_supabase():
        schema = schema_for_db_path(resolved)
        raw_conn, wrapper = borrow_pg_connection(schema=schema)
        try:
            yield wrapper
            wrapper.commit()
        except Exception:
            wrapper.rollback()
            raise
        finally:
            return_pg_connection(raw_conn)
        return

    conn = sqlite3.connect(resolved, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA temp_store = MEMORY;")
    conn.execute("PRAGMA cache_size = -16000;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ensure_columns(conn: Any, table_name: str, columns: dict[str, str]) -> None:
    """Safely add missing columns to an existing SQLite or Postgres table."""
    if use_supabase():
        for col_name, col_type in columns.items():
            conn.execute(f"ALTER TABLE {table_name} ADD COLUMN IF NOT EXISTS {col_name} {col_type}")
        return
    existing = {
        row["name"] for row in conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    }
    for col_name, col_type in columns.items():
        if col_name not in existing:
            conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_type}")


def init_db(db_path: str | None = None) -> str:
    """Initialize orders tables and indexes in Supabase Postgres or SQLite."""
    resolved_path = get_db_path(db_path)
    is_pg = use_supabase()
    init_key = f"pg:{schema_for_db_path(resolved_path)}" if is_pg else resolved_path
    if init_key in _INITIALIZED_DBS and (is_pg or os.path.isfile(resolved_path)):
        return resolved_path
    if not is_pg:
        parent = os.path.dirname(resolved_path)
        if parent:
            os.makedirs(parent, exist_ok=True)

    pk_col = "id SERIAL PRIMARY KEY" if is_pg else "id INTEGER PRIMARY KEY AUTOINCREMENT"
    schema_prefix = f"CREATE SCHEMA IF NOT EXISTS {schema_for_db_path(resolved_path)};" if is_pg else ""

    with get_connection(resolved_path) as conn:
        conn.executescript(
            f"""
            {schema_prefix}
            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY CHECK(length(order_id) <= 15),
                customer_name TEXT NOT NULL,
                mobile_number TEXT,
                email TEXT,
                living_address TEXT,
                dispatch_date DATE,
                order_placing_date DATE,
                factory_receiving_date DATE,
                factory_name TEXT,
                person_name TEXT,
                drive_folder_link TEXT,
                shipping_status TEXT,
                shipping_drive_folder_link TEXT,
                last_edited_by TEXT,
                last_edited_at TEXT,
                cad_reminder_sent_at TEXT,
                dispatch_reminder_sent_at TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS order_items (
                {pk_col},
                order_id TEXT NOT NULL,
                product_type TEXT NOT NULL,
                product_sku TEXT NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 1,
                metal_option TEXT NOT NULL,
                metal_tone TEXT NOT NULL,
                band_tone TEXT,
                prong_tone TEXT,
                basket_tone TEXT,
                cad_image_no TEXT,
                size_or_closure TEXT NOT NULL,
                engraving TEXT,
                side_engraving TEXT,
                special_requirements TEXT,
                stone_details_json TEXT,
                FOREIGN KEY (order_id) REFERENCES orders(order_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS order_media (
                {pk_col},
                order_id TEXT NOT NULL,
                media_type TEXT NOT NULL CHECK(media_type IN ('image', 'video')),
                local_temp_path TEXT,
                drive_file_id TEXT,
                drive_view_link TEXT,
                FOREIGN KEY (order_id) REFERENCES orders(order_id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON order_items(order_id);
            CREATE INDEX IF NOT EXISTS idx_order_items_sku ON order_items(product_sku);
            CREATE INDEX IF NOT EXISTS idx_order_media_order_id ON order_media(order_id);
            CREATE INDEX IF NOT EXISTS idx_order_media_type_order ON order_media(media_type, order_id);
            CREATE INDEX IF NOT EXISTS idx_orders_customer_name ON orders(customer_name);
            CREATE INDEX IF NOT EXISTS idx_orders_created_at ON orders(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_orders_dispatch_date ON orders(dispatch_date);
            """
        )
        _ensure_columns(
            conn,
            "orders",
            {
                "order_placing_date": "DATE",
                "factory_receiving_date": "DATE",
                "factory_name": "TEXT",
                "person_name": "TEXT",
                "drive_folder_link": "TEXT",
                "shipping_status": "TEXT",
                "shipping_drive_folder_link": "TEXT",
                "last_edited_by": "TEXT",
                "last_edited_at": "TEXT",
                "cad_reminder_sent_at": "TEXT",
                "dispatch_reminder_sent_at": "TEXT",
            },
        )
        _ensure_columns(
            conn,
            "order_items",
            {
                "band_tone": "TEXT",
                "prong_tone": "TEXT",
                "basket_tone": "TEXT",
                "cad_image_no": "TEXT",
                "side_engraving": "TEXT",
            },
        )
    _INITIALIZED_DBS.add(init_key)
    return resolved_path


def order_exists(order_id: str, db_path: str | None = None) -> bool:
    """Return True if an order with the given Order ID (case-insensitive) exists."""
    cleaned = (order_id or "").strip()
    if not cleaned:
        return False
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT 1 FROM orders WHERE LOWER(order_id) = LOWER(?) LIMIT 1",
            (cleaned,),
        ).fetchone()
        return row is not None


def save_order(
    order_data: dict[str, Any],
    item_data: dict[str, Any],
    media_list: list[dict[str, Any]] | None = None,
    db_path: str | None = None,
) -> dict[str, Any]:
    """Save a complete order, its item specs, and its media records atomically."""
    init_db(db_path)
    media_list = media_list or []

    stones = item_data.get("stone_details", [])
    if isinstance(stones, str):
        stone_details_json = stones
    else:
        stone_details_json = json.dumps(stones, ensure_ascii=False)

    order_id = str(order_data["order_id"]).strip()

    with get_connection(db_path) as conn:
        conn.execute(
            """
            INSERT INTO orders (
                order_id, customer_name, mobile_number, email, living_address,
                dispatch_date, order_placing_date, factory_receiving_date,
                factory_name, person_name, drive_folder_link,
                last_edited_by, last_edited_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                order_id,
                str(order_data["customer_name"]).strip(),
                (order_data.get("mobile_number") or "").strip() or None,
                (order_data.get("email") or "").strip() or None,
                (order_data.get("living_address") or "").strip() or None,
                (order_data.get("dispatch_date") or "").strip() or None,
                (order_data.get("order_placing_date") or "").strip() or None,
                (order_data.get("factory_receiving_date") or "").strip() or None,
                (order_data.get("factory_name") or "").strip() or None,
                (order_data.get("person_name") or "").strip() or None,
                (order_data.get("drive_folder_link") or "").strip() or None,
                (order_data.get("last_edited_by") or "").strip() or None,
                (order_data.get("last_edited_at") or "").strip() or None,
            ),
        )

        conn.execute(
            """
            INSERT INTO order_items (
                order_id, product_type, product_sku, quantity,
                metal_option, metal_tone, band_tone, prong_tone, basket_tone, cad_image_no,
                size_or_closure, engraving, side_engraving, special_requirements, stone_details_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                order_id,
                str(item_data["product_type"]).strip(),
                str(item_data["product_sku"]).strip(),
                int(item_data.get("quantity", 1)),
                str(item_data["metal_option"]).strip(),
                str(item_data["metal_tone"]).strip(),
                (item_data.get("band_tone") or "").strip() or None,
                (item_data.get("prong_tone") or "").strip() or None,
                (item_data.get("basket_tone") or "").strip() or None,
                (item_data.get("cad_image_no") or "").strip() or None,
                str(item_data["size_or_closure"]).strip(),
                (item_data.get("engraving") or "").strip() or None,
                (item_data.get("side_engraving") or "").strip() or None,
                (item_data.get("special_requirements") or "").strip() or None,
                stone_details_json,
            ),
        )

        for media in media_list:
            conn.execute(
                """
                INSERT INTO order_media (
                    order_id, media_type, local_temp_path, drive_file_id, drive_view_link
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    order_id,
                    media["media_type"],
                    media.get("local_temp_path"),
                    media.get("drive_file_id"),
                    media.get("drive_view_link"),
                ),
            )

    invalidate_db_cache(get_db_path(db_path))
    saved = get_order_by_id(order_id, db_path=db_path)
    if saved is None:
        raise RuntimeError(f"Failed to retrieve newly saved order '{order_id}'.")
    return saved


def _parse_stones(raw_json: str | None) -> list[dict[str, Any]]:
    """Safely parse stone_details_json into a list of stone dictionaries."""
    if not raw_json:
        return []
    try:
        parsed = json.loads(raw_json)
        return parsed if isinstance(parsed, list) else []
    except json.JSONDecodeError:
        return []


def _parse_shipping_statuses(raw_val: str | None) -> list[str]:
    """Parse stored comma-separated shipping statuses into a deduplicated list."""
    if not raw_val:
        return []
    seen: list[str] = []
    for part in str(raw_val).split(","):
        cleaned = part.strip()
        if cleaned and cleaned not in seen:
            seen.append(cleaned)
    return seen


def get_order_by_id(order_id: str, db_path: str | None = None) -> dict[str, Any] | None:
    """Retrieve full order record (including local customer details, items, and media)."""
    cleaned = (order_id or "").strip()
    if not cleaned:
        return None
    resolved = get_db_path(db_path)
    cached = cache_get(resolved, f"order:{cleaned.lower()}")
    if cached is not None:
        return cached

    with get_connection(db_path) as conn:
        order_row = conn.execute(
            """
            SELECT order_id, customer_name, mobile_number, email, living_address,
                   dispatch_date, order_placing_date, factory_receiving_date,
                   factory_name, person_name, drive_folder_link,
                   shipping_status, shipping_drive_folder_link,
                   last_edited_by, last_edited_at,
                   cad_reminder_sent_at, dispatch_reminder_sent_at, created_at
            FROM orders
            WHERE LOWER(order_id) = LOWER(?)
            LIMIT 1
            """,
            (cleaned,),
        ).fetchone()
        if order_row is None:
            return None

        canonical_id = order_row["order_id"]

        item_rows = conn.execute(
            """
            SELECT id, order_id, product_type, product_sku, quantity,
                   metal_option, metal_tone, band_tone, prong_tone, basket_tone, cad_image_no,
                   size_or_closure, engraving, side_engraving, special_requirements, stone_details_json
            FROM order_items
            WHERE order_id = ?
            ORDER BY id ASC
            """,
            (canonical_id,),
        ).fetchall()

        media_rows = conn.execute(
            """
            SELECT id, order_id, media_type, local_temp_path, drive_file_id, drive_view_link
            FROM order_media
            WHERE order_id = ?
            ORDER BY id ASC
            """,
            (canonical_id,),
        ).fetchall()

    items: list[dict[str, Any]] = []
    for row in item_rows:
        item_dict = dict(row)
        item_dict["stone_details"] = _parse_stones(item_dict.get("stone_details_json"))
        items.append(item_dict)

    media = [dict(row) for row in media_rows]
    images = [m for m in media if m["media_type"] == "image"]
    videos = [m for m in media if m["media_type"] == "video"]

    result = dict(order_row)
    result["created_at"] = str(result["created_at"]) if result.get("created_at") else None
    result["dispatch_date"] = str(result["dispatch_date"]) if result.get("dispatch_date") else None
    result["order_placing_date"] = (
        str(result["order_placing_date"]) if result.get("order_placing_date") else None
    )
    result["factory_receiving_date"] = (
        str(result["factory_receiving_date"]) if result.get("factory_receiving_date") else None
    )
    result["shipping_statuses"] = _parse_shipping_statuses(result.get("shipping_status"))
    result["items"] = items
    result["item"] = items[0] if items else None
    result["media"] = media
    result["images"] = images
    result["videos"] = videos
    cache_set(resolved, f"order:{cleaned.lower()}", result)
    return result


def get_workshop_order_by_id(order_id: str, db_path: str | None = None) -> dict[str, Any] | None:
    """Return strictly non-PII order fields for workshop/karigar PDF generation."""
    full_order = get_order_by_id(order_id, db_path=db_path)
    if full_order is None:
        return None

    return {
        "order_id": full_order["order_id"],
        "customer_name": full_order["customer_name"],
        "dispatch_date": full_order["dispatch_date"],
        "order_placing_date": full_order["order_placing_date"],
        "factory_receiving_date": full_order["factory_receiving_date"],
        "factory_name": full_order.get("factory_name"),
        "person_name": full_order.get("person_name"),
        "drive_folder_link": full_order.get("drive_folder_link"),
        "product_sku": full_order["item"].get("product_sku", ""),
        "created_at": full_order["created_at"],
        "items": full_order["items"],
        "item": full_order["item"],
        "media": full_order["media"],
        "images": full_order["images"],
        "videos": full_order["videos"],
    }


def update_order(
    order_id: str,
    order_data: dict[str, Any],
    item_data: dict[str, Any],
    edited_by: str | None = None,
    edited_at: str | None = None,
    db_path: str | None = None,
) -> dict[str, Any] | None:
    """Update an existing order and its primary item specification atomically."""
    existing = get_order_by_id(order_id, db_path=db_path)
    if existing is None:
        return None

    canonical_id = existing["order_id"]
    stones = item_data.get("stone_details", [])
    if isinstance(stones, str):
        stone_details_json = stones
    else:
        stone_details_json = json.dumps(stones, ensure_ascii=False)

    with get_connection(db_path) as conn:
        conn.execute(
            """
            UPDATE orders
            SET customer_name = ?,
                mobile_number = ?,
                email = ?,
                living_address = ?,
                dispatch_date = ?,
                order_placing_date = ?,
                factory_receiving_date = ?,
                factory_name = ?,
                person_name = ?,
                drive_folder_link = COALESCE(?, drive_folder_link),
                last_edited_by = COALESCE(?, last_edited_by),
                last_edited_at = COALESCE(?, last_edited_at)
            WHERE order_id = ?
            """,
            (
                str(order_data["customer_name"]).strip(),
                (order_data.get("mobile_number") or "").strip() or None,
                (order_data.get("email") or "").strip() or None,
                (order_data.get("living_address") or "").strip() or None,
                (order_data.get("dispatch_date") or "").strip() or None,
                (order_data.get("order_placing_date") or "").strip() or None,
                (order_data.get("factory_receiving_date") or "").strip() or None,
                (order_data.get("factory_name") or "").strip() or None,
                (order_data.get("person_name") or "").strip() or None,
                (order_data.get("drive_folder_link") or "").strip() or None,
                (edited_by or "").strip() or None,
                (edited_at or "").strip() or None,
                canonical_id,
            ),
        )

        conn.execute(
            """
            UPDATE order_items
            SET product_type = ?,
                product_sku = ?,
                quantity = ?,
                metal_option = ?,
                metal_tone = ?,
                band_tone = ?,
                prong_tone = ?,
                basket_tone = ?,
                cad_image_no = ?,
                size_or_closure = ?,
                engraving = ?,
                side_engraving = ?,
                special_requirements = ?,
                stone_details_json = ?
            WHERE order_id = ?
            """,
            (
                str(item_data["product_type"]).strip(),
                str(item_data["product_sku"]).strip(),
                int(item_data.get("quantity", 1)),
                str(item_data["metal_option"]).strip(),
                str(item_data["metal_tone"]).strip(),
                (item_data.get("band_tone") or "").strip() or None,
                (item_data.get("prong_tone") or "").strip() or None,
                (item_data.get("basket_tone") or "").strip() or None,
                (item_data.get("cad_image_no") or "").strip() or None,
                str(item_data["size_or_closure"]).strip(),
                (item_data.get("engraving") or "").strip() or None,
                (item_data.get("side_engraving") or "").strip() or None,
                (item_data.get("special_requirements") or "").strip() or None,
                stone_details_json,
                canonical_id,
            ),
        )

    invalidate_db_cache(get_db_path(db_path))
    return get_order_by_id(canonical_id, db_path=db_path)


def add_order_media(
    order_id: str,
    media_list: list[dict[str, Any]],
    db_path: str | None = None,
) -> list[dict[str, Any]]:
    """Insert additional media rows for an existing order."""
    if not media_list:
        return []
    with get_connection(db_path) as conn:
        for media in media_list:
            conn.execute(
                """
                INSERT INTO order_media (
                    order_id, media_type, local_temp_path, drive_file_id, drive_view_link
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    order_id,
                    media["media_type"],
                    media.get("local_temp_path"),
                    media.get("drive_file_id"),
                    media.get("drive_view_link"),
                ),
            )
    invalidate_db_cache(get_db_path(db_path))
    updated = get_order_by_id(order_id, db_path=db_path)
    return updated["media"] if updated else []


def delete_order_media_by_ids(
    order_id: str,
    media_ids: list[int],
    db_path: str | None = None,
) -> list[dict[str, Any]]:
    """Delete specific order_media rows by ID for an order and return the deleted rows."""
    clean_ids = [int(mid) for mid in media_ids if str(mid).isdigit()]
    if not clean_ids:
        return []
    placeholders = ",".join("?" for _ in clean_ids)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"SELECT id, order_id, media_type, local_temp_path, drive_file_id, drive_view_link "
            f"FROM order_media WHERE order_id = ? AND id IN ({placeholders})",
            (order_id, *clean_ids),
        ).fetchall()
        deleted = [dict(r) for r in rows]
        if deleted:
            conn.execute(
                f"DELETE FROM order_media WHERE order_id = ? AND id IN ({placeholders})",
                (order_id, *clean_ids),
            )
    if deleted:
        invalidate_db_cache(get_db_path(db_path))
    return deleted


def list_all_orders(search_query: str | None = None, db_path: str | None = None) -> list[dict[str, Any]]:
    """List orders for the history dashboard, optionally filtering by Order ID, SKU, or Customer Name."""
    resolved = init_db(db_path)
    query = (search_query or "").strip()
    cache_key = f"orders:{query.lower()}"
    cached = cache_get(resolved, cache_key)
    if cached is not None:
        return cached

    base_sql = """
        SELECT
            o.order_id,
            o.customer_name,
            o.mobile_number,
            o.email,
            o.living_address,
            o.dispatch_date,
            o.order_placing_date,
            o.factory_receiving_date,
            o.drive_folder_link,
            o.shipping_status,
            o.shipping_drive_folder_link,
            o.last_edited_by,
            o.last_edited_at,
            o.cad_reminder_sent_at,
            o.dispatch_reminder_sent_at,
            o.created_at,
            oi.product_type,
            oi.product_sku,
            oi.quantity,
            oi.metal_option,
            oi.metal_tone,
            oi.band_tone,
            oi.prong_tone,
            oi.basket_tone,
            oi.cad_image_no,
            oi.size_or_closure,
            oi.engraving,
            oi.side_engraving,
            oi.special_requirements,
            oi.stone_details_json,
            COALESCE(mc.image_count, 0) AS image_count,
            COALESCE(mc.video_count, 0) AS video_count
        FROM orders o
        LEFT JOIN order_items oi ON oi.order_id = o.order_id
        LEFT JOIN (
            SELECT
                order_id,
                SUM(CASE WHEN media_type = 'image' THEN 1 ELSE 0 END) AS image_count,
                SUM(CASE WHEN media_type = 'video' THEN 1 ELSE 0 END) AS video_count
            FROM order_media
            GROUP BY order_id
        ) mc ON mc.order_id = o.order_id
    """

    params: tuple[Any, ...] = ()
    if query:
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like_term = f"%{escaped}%"
        base_sql += """
            WHERE (
                LOWER(o.order_id) LIKE LOWER(?) ESCAPE '\\'
                OR LOWER(o.customer_name) LIKE LOWER(?) ESCAPE '\\'
                OR LOWER(COALESCE(oi.product_sku, '')) LIKE LOWER(?) ESCAPE '\\'
            )
        """
        params = (like_term, like_term, like_term)

    base_sql += """
        ORDER BY o.created_at DESC, o.order_id DESC
    """

    with get_connection(db_path) as conn:
        rows = conn.execute(base_sql, params).fetchall()
        media_rows = []
        if rows:
            order_ids = [r["order_id"] for r in rows]
            placeholders = ",".join("?" for _ in order_ids)
            media_rows = conn.execute(
                f"""
                SELECT order_id, local_temp_path, drive_view_link
                FROM order_media
                WHERE media_type = 'image' AND order_id IN ({placeholders})
                ORDER BY id ASC
                """,
                order_ids,
            ).fetchall()

    images_by_order: dict[str, list[dict[str, Any]]] = {}
    for m in media_rows:
        images_by_order.setdefault(m["order_id"], []).append(dict(m))

    results: list[dict[str, Any]] = []
    for row in rows:
        record = dict(row)
        record["created_at"] = str(record["created_at"]) if record.get("created_at") else None
        record["dispatch_date"] = str(record["dispatch_date"]) if record.get("dispatch_date") else None
        record["order_placing_date"] = (
            str(record["order_placing_date"]) if record.get("order_placing_date") else None
        )
        record["factory_receiving_date"] = (
            str(record["factory_receiving_date"]) if record.get("factory_receiving_date") else None
        )
        record["shipping_statuses"] = _parse_shipping_statuses(record.get("shipping_status"))
        record["stone_details"] = _parse_stones(record.get("stone_details_json"))

        def _safe_basename(path: str | None) -> str:
            return (path or "").replace("\\", "/").rsplit("/", 1)[-1]

        order_imgs = images_by_order.get(record["order_id"], [])
        has_explicit_slots = any(
            _safe_basename(img.get("local_temp_path")).startswith(("main_", "extra_"))
            for img in order_imgs
        )
        chosen_img = None
        if has_explicit_slots:
            for img in order_imgs:
                if _safe_basename(img.get("local_temp_path")).startswith("main_"):
                    chosen_img = img
                    break
        elif order_imgs:
            chosen_img = order_imgs[0]

        main_image_url = None
        if chosen_img:
            local_path = chosen_img.get("local_temp_path") or ""
            base_name = _safe_basename(local_path)
            if local_path and os.path.isfile(local_path):
                main_image_url = f"/uploads/{record['order_id']}/{base_name}"
            elif chosen_img.get("drive_file_id"):
                main_image_url = f"/api/drive-image/{chosen_img['drive_file_id']}"
            elif local_path:
                main_image_url = f"/uploads/{record['order_id']}/{base_name}"
            elif chosen_img.get("drive_view_link"):
                main_image_url = chosen_img["drive_view_link"]
        record["main_image_url"] = main_image_url

        results.append(record)
    cache_set(resolved, cache_key, results)
    return results


def update_shipping_details(
    order_id: str,
    shipping_status: str | None = None,
    cad_image_no: str | None = None,
    shipping_drive_folder_link: str | None = None,
    edited_by: str | None = None,
    edited_at: str | None = None,
    db_path: str | None = None,
) -> dict[str, Any] | None:
    """Update shipping status, CAD number, and/or shipping Drive folder link for an order."""
    existing = get_order_by_id(order_id, db_path=db_path)
    if existing is None:
        return None
    canonical_id = existing["order_id"]

    with get_connection(db_path) as conn:
        if shipping_status is not None:
            conn.execute(
                "UPDATE orders SET shipping_status = ? WHERE order_id = ?",
                (shipping_status.strip() or None, canonical_id),
            )
        if shipping_drive_folder_link is not None:
            conn.execute(
                "UPDATE orders SET shipping_drive_folder_link = ? WHERE order_id = ?",
                (shipping_drive_folder_link.strip() or None, canonical_id),
            )
        if cad_image_no is not None:
            conn.execute(
                "UPDATE order_items SET cad_image_no = ? WHERE order_id = ?",
                (cad_image_no.strip() or None, canonical_id),
            )
        if edited_by or edited_at:
            conn.execute(
                "UPDATE orders SET last_edited_by = COALESCE(?, last_edited_by), last_edited_at = COALESCE(?, last_edited_at) WHERE order_id = ?",
                ((edited_by or "").strip() or None, (edited_at or "").strip() or None, canonical_id),
            )

    invalidate_db_cache(get_db_path(db_path))
    return get_order_by_id(canonical_id, db_path=db_path)


def mark_reminder_sent(
    order_id: str,
    reminder_type: str,
    sent_at: str,
    db_path: str | None = None,
) -> None:
    """Record that a CAD or dispatch WhatsApp reminder has been sent for an order."""
    col = "cad_reminder_sent_at" if reminder_type == "cad" else "dispatch_reminder_sent_at"
    with get_connection(db_path) as conn:
        conn.execute(
            f"UPDATE orders SET {col} = ? WHERE LOWER(order_id) = LOWER(?)",
            (sent_at, order_id),
        )
    invalidate_db_cache(get_db_path(db_path))


def delete_order(order_id: str, db_path: str | None = None) -> dict[str, Any] | None:
    """Delete an order (and cascading items/media) by Order ID; return deleted record or None."""
    existing = get_order_by_id(order_id, db_path=db_path)
    if existing is None:
        return None

    with get_connection(db_path) as conn:
        conn.execute(
            "DELETE FROM orders WHERE order_id = ?",
            (existing["order_id"],),
        )
    invalidate_db_cache(get_db_path(db_path))
    return existing
