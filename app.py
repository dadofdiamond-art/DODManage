"""Flask web application for Dad Of Diamond Order & Workshop Sheet Management."""

from __future__ import annotations

import gzip
import json
import os
import re
import shutil
import threading
import time
import urllib.parse
from datetime import date, datetime, timedelta
from typing import Any

from dotenv import load_dotenv
from flask import Flask, flash, jsonify, redirect, render_template, request, send_file, session, url_for
from werkzeug.utils import secure_filename

from auth_setup import (
    admin_required,
    create_standard_user,
    delete_user,
    init_auth_tables,
    list_users,
    login_required,
    update_user,
    verify_user,
)
from database import (
    add_order_media,
    delete_order,
    delete_order_media_by_ids,
    get_order_by_id,
    get_workshop_order_by_id,
    init_db,
    list_all_orders,
    order_exists,
    save_order,
    update_order,
    update_shipping_details,
)
from drive_uploader import (
    create_resumable_upload_session,
    download_drive_file,
    get_drive_status,
    upload_order_media,
    upload_pdf_files,
    upload_shipping_photos,
)
from pdf_generator import generate_both_order_pdfs, generate_bulk_workpdf, generate_order_pdf, get_pdf_filename
from whatsapp_reminders import (
    evaluate_due_reminders,
    load_reminder_logs,
    load_whatsapp_config,
    process_store_reminders,
    save_whatsapp_config,
    send_whatsapp_message,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mov"}
MAX_IMAGES = 10
MAX_VIDEOS = 2
DEFAULT_MAX_VIDEO_MB = 200

ORDER_ID_PATTERN = re.compile(r"^[A-Za-z0-9]{1,15}$")
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]{2,}$")
PHONE_PATTERN = re.compile(r"^\+?[0-9\s\-()]{7,20}$")
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
IGI_PATTERN = re.compile(r"^[A-Za-z0-9\- ]{3,40}$")

STORES: dict[str, dict[str, Any]] = {
    "dod": {
        "key": "dod",
        "name": "Dad Of Diamond",
        "mark": "DOD",
        "subtitle": "Order Entry",
        "theme_class": "theme-dod",
        "pdf_primary": "#3F070C",
        "pdf_tint": "#fdf6f6",
        "has_fixed_engraving": True,
        "require_fields": True,
        "engraving_prefix": "DOD",
        "side_engraving_map": {
            "925 Sterling Silver": "DOD 925S",
            "10K Solid Gold": "DOD 10KT",
            "14K Solid Gold": "DOD 14KT",
            "18K Solid Gold": "DOD 18KT",
            "950 Platinum": "DOD 950P",
        },
        "drive_folder_name": "DOD_Order_Media",
    },
    "moren": {
        "key": "moren",
        "name": "Moren Studio",
        "mark": "MS",
        "subtitle": "Order Entry",
        "theme_class": "theme-moren",
        "pdf_primary": "#111111",
        "pdf_tint": "#f3f4f6",
        "has_fixed_engraving": True,
        "require_fields": True,
        "engraving_prefix": "MOREN",
        "side_engraving_map": {
            "925 Sterling Silver": "MOREN 925S",
            "10K Solid Gold": "MOREN 10KT",
            "14K Solid Gold": "MOREN 14KT",
            "18K Solid Gold": "MOREN 18KT",
            "950 Platinum": "MOREN 950P",
        },
        "drive_folder_name": "Moren_Studio_Order_Media",
    },
    "prideaux": {
        "key": "prideaux",
        "name": "Prideaux",
        "mark": "PX",
        "subtitle": "Order Entry",
        "theme_class": "theme-prideaux",
        "pdf_primary": "#1e293b",
        "pdf_tint": "#f1f5f9",
        "has_fixed_engraving": False,
        "require_fields": False,
        "engraving_prefix": "",
        "side_engraving_map": {},
        "drive_folder_name": "Prideaux_Order_Media",
    },
}

METAL_OPTIONS = [
    "925 Sterling Silver",
    "Vermeil",
    "10K Solid Gold",
    "14K Solid Gold",
    "18K Solid Gold",
    "950 Platinum",
    "Custom Metal",
]

SIDE_ENGRAVING_MAP = {
    "925 Sterling Silver": "DOD 925S",
    "10K Solid Gold": "DOD 10KT",
    "14K Solid Gold": "DOD 14KT",
    "18K Solid Gold": "DOD 18KT",
    "950 Platinum": "DOD 950P",
}


def resolve_side_engraving(
    metal_option: str,
    explicit_value: str | None = None,
    store_config: dict[str, Any] | None = None,
) -> str | None:
    """Return the fixed store hallmark + metal side engraving, or explicit/None if store has no fixed engraving."""
    cleaned = (explicit_value or "").strip()
    store_cfg = store_config or STORES["dod"]
    if not store_cfg.get("has_fixed_engraving", True):
        return cleaned or None
    if cleaned:
        return cleaned
    engraving_map = store_cfg.get("side_engraving_map") or SIDE_ENGRAVING_MAP
    prefix = str(store_cfg.get("engraving_prefix") or "DOD")
    return engraving_map.get((metal_option or "").strip(), prefix)


def _is_valid_iso_date(val: str) -> bool:
    if not DATE_PATTERN.match(val):
        return False
    try:
        parsed = date.fromisoformat(val)
        return 1900 <= parsed.year <= 2100
    except ValueError:
        return False


def validate_order_fields(
    *,
    customer_name: str,
    mobile_number: str | None,
    email: str | None,
    living_address: str | None,
    dispatch_date: str | None,
    order_placing_date: str | None,
    factory_receiving_date: str | None,
    factory_name: str | None = None,
    person_name: str | None = None,
    product_type: str,
    product_sku: str,
    quantity_raw: Any,
    metal_option: str,
    metal_tone: str,
    cad_image_no: str | None,
    size_or_closure: str,
    engraving: str | None,
    special_requirements: str | None,
    stones: list[dict[str, str]],
    require_fields: bool = True,
) -> tuple[list[str], int]:
    """Validate all order, customer, specification, and stone fields."""
    errors: list[str] = []

    if require_fields:
        if not customer_name or len(customer_name) < 2:
            errors.append("Customer Name is required (minimum 2 characters).")
        elif len(customer_name) > 120:
            errors.append("Customer Name must be at most 120 characters.")
    elif customer_name and len(customer_name) > 120:
        errors.append("Customer Name must be at most 120 characters.")

    if mobile_number:
        digit_count = sum(ch.isdigit() for ch in mobile_number)
        if not PHONE_PATTERN.match(mobile_number) or digit_count < 7:
            errors.append("Mobile Number must be a valid phone number (7–20 digits).")

    if email and not EMAIL_PATTERN.match(email):
        errors.append("Email Address must be a valid email (e.g. name@example.com).")

    if living_address and len(living_address) > 300:
        errors.append("Living / Shipping Address must be at most 300 characters.")

    for label, dval in (
        ("Dispatch Date", dispatch_date),
        ("Order Placing Date", order_placing_date),
        ("Factory Receiving Date", factory_receiving_date),
    ):
        if dval and not _is_valid_iso_date(dval):
            errors.append(f"{label} must be a valid date (YYYY-MM-DD).")

    if require_fields and not product_type:
        errors.append("Product Type is required.")
    elif product_type and len(product_type) > 100:
        errors.append("Product Type must be at most 100 characters.")

    if require_fields and not product_sku:
        errors.append("Product SKU is required.")
    elif product_sku and len(product_sku) > 60:
        errors.append("Product SKU must be at most 60 characters.")

    if require_fields and not metal_option:
        errors.append("Metal Option is required.")
    elif metal_option and len(metal_option) > 80:
        errors.append("Metal Option must be at most 80 characters.")

    if require_fields and not metal_tone:
        errors.append("Metal Tone is required.")

    if cad_image_no and len(cad_image_no) > 60:
        errors.append("CAD Image No. must be at most 60 characters.")

    if require_fields and not size_or_closure:
        errors.append("Size / Closure is required.")
    elif size_or_closure and len(size_or_closure) > 80:
        errors.append("Size / Closure must be at most 80 characters.")

    if engraving and len(engraving) > 120:
        errors.append("Center Engraving must be at most 120 characters.")

    if special_requirements and len(special_requirements) > 2000:
        errors.append("Special Requirements must be at most 2000 characters.")

    if factory_name and len(factory_name) > 120:
        errors.append("Factory Name must be at most 120 characters.")

    if person_name and len(person_name) > 120:
        errors.append("Person Name must be at most 120 characters.")

    qty_text = str(quantity_raw if quantity_raw is not None else "").strip()
    if not qty_text and not require_fields:
        quantity = 1
    else:
        try:
            quantity = int(qty_text)
            if quantity < 1 or quantity > 10000:
                errors.append("Quantity must be between 1 and 10,000.")
        except (TypeError, ValueError):
            quantity = 1
            errors.append("Quantity must be a valid integer.")

    for idx, stone in enumerate(stones, start=1):
        qty_str = (stone.get("quantity") or "").strip()
        if qty_str:
            if not qty_str.isdigit() or int(qty_str) < 1:
                errors.append(f"Stone #{idx}: Quantity must be a positive whole number.")
        carat_str = (stone.get("carat_weight") or "").strip()
        if carat_str:
            m = re.search(r"\d+(?:\.\d+)?", carat_str)
            if not m or float(m.group(0)) <= 0:
                errors.append(f"Stone #{idx}: Carat Weight must contain a positive number.")
        igi_str = (stone.get("igi_certificate") or "").strip()
        if igi_str and not IGI_PATTERN.match(igi_str):
            errors.append(f"Stone #{idx}: IGI Certificate No. must be 3–40 alphanumeric/hyphen characters.")

    return errors, quantity


def clean_stones_payload(stones: list[Any]) -> list[dict[str, str]]:
    """Normalize stone detail entries including category, clarity, IGI cert, and remarks."""
    cleaned: list[dict[str, str]] = []
    fields = (
        "stone_category",
        "stone_type",
        "shape",
        "size_mm",
        "carat_weight",
        "color",
        "clarity",
        "igi_certificate",
        "quantity",
        "other_remark",
    )
    for s in stones:
        if not isinstance(s, dict):
            continue
        if not any(str(s.get(k) or "").strip() for k in fields[1:]):
            continue
        category = str(s.get("stone_category") or "Center Stone").strip()
        if category not in ("Center Stone", "Side Stone"):
            category = "Center Stone"
        entry = {k: str(s.get(k) or "").strip() for k in fields}
        entry["stone_category"] = category
        cleaned.append(entry)
    return cleaned

METAL_TONES = ["White", "Yellow", "Rose", "Two-Tone"]

PRODUCT_TYPES = [
    "Engagement Ring",
    "Wedding Band",
    "Bracelet",
    "Pendant / Necklace",
    "Earrings",
    "Other (Brooch, Nose Pin, etc.)",
]

STONE_TYPES = ["Lab Diamond", "Moissanite", "Natural", "Gemstone", "Colored Stone"]

STONE_SHAPES = [
    "Marquise",
    "Round",
    "Pear",
    "Oval",
    "Emerald",
    "Radiant",
    "Heart",
    "Asscher",
    "Cushion",
    "E. Cushion",
    "Princess",
    "Baguette",
    "Triangle",
    "Trillion",
    "Tapper",
    "Custom shape",
]


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__)
    app.config["SECRET_KEY"] = (
        os.environ.get("SECRET_KEY")
        or os.environ.get("FLASK_SECRET_KEY")
        or "dod-local-workshop-secret"
    )
    is_vercel = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))
    writable_base = "/tmp/dodmanage" if is_vercel else BASE_DIR
    if is_vercel:
        os.makedirs(writable_base, exist_ok=True)

    app.config["DB_PATH"] = os.environ.get("DOD_DB_PATH", os.path.join(writable_base, "orders.db"))
    app.config["UPLOAD_DIR"] = os.environ.get("DOD_UPLOAD_DIR", os.path.join(writable_base, "uploads"))
    app.config["PDF_DIR"] = (
        os.environ.get("DOD_PDF_DIR")
        or os.path.join(writable_base, "generated_pdfs")
    )
    app.config["MAX_VIDEO_SIZE_MB"] = int(os.environ.get("MAX_VIDEO_SIZE_MB", DEFAULT_MAX_VIDEO_MB))
    app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 3600

    if test_config:
        app.config.update(test_config)

    dod_db = app.config["DB_PATH"]
    dod_upload = app.config["UPLOAD_DIR"]
    dod_pdf = app.config["PDF_DIR"]
    app.config.setdefault(
        "MOREN_DB_PATH",
        os.environ.get("MOREN_DB_PATH")
        or os.path.join(os.path.dirname(dod_db), f"moren_{os.path.basename(dod_db)}"),
    )
    app.config.setdefault(
        "MOREN_UPLOAD_DIR",
        os.environ.get("MOREN_UPLOAD_DIR")
        or os.path.join(os.path.dirname(dod_upload), f"moren_{os.path.basename(dod_upload)}"),
    )
    app.config.setdefault(
        "MOREN_PDF_DIR",
        os.environ.get("MOREN_PDF_DIR")
        or os.path.join(os.path.dirname(dod_pdf), f"moren_{os.path.basename(dod_pdf)}"),
    )
    app.config.setdefault(
        "PRIDEAUX_DB_PATH",
        os.environ.get("PRIDEAUX_DB_PATH")
        or os.path.join(os.path.dirname(dod_db), f"prideaux_{os.path.basename(dod_db)}"),
    )
    app.config.setdefault(
        "PRIDEAUX_UPLOAD_DIR",
        os.environ.get("PRIDEAUX_UPLOAD_DIR")
        or os.path.join(os.path.dirname(dod_upload), f"prideaux_{os.path.basename(dod_upload)}"),
    )
    app.config.setdefault(
        "PRIDEAUX_PDF_DIR",
        os.environ.get("PRIDEAUX_PDF_DIR")
        or os.path.join(os.path.dirname(dod_pdf), f"prideaux_{os.path.basename(dod_pdf)}"),
    )
    app.config.setdefault(
        "WHATSAPP_CONFIG_PATH",
        os.path.join(os.path.dirname(dod_db), "whatsapp_config.json"),
    )
    app.config.setdefault(
        "WHATSAPP_LOG_PATH",
        os.path.join(os.path.dirname(dod_db), "whatsapp_logs.json"),
    )

    os.makedirs(app.config["UPLOAD_DIR"], exist_ok=True)
    os.makedirs(app.config["PDF_DIR"], exist_ok=True)
    os.makedirs(app.config["MOREN_UPLOAD_DIR"], exist_ok=True)
    os.makedirs(app.config["MOREN_PDF_DIR"], exist_ok=True)
    os.makedirs(app.config["PRIDEAUX_UPLOAD_DIR"], exist_ok=True)
    os.makedirs(app.config["PRIDEAUX_PDF_DIR"], exist_ok=True)
    if not (is_vercel and os.environ.get("SUPABASE_DB_URL")):
        try:
            init_db(app.config["DB_PATH"])
            init_db(app.config["MOREN_DB_PATH"])
            init_db(app.config["PRIDEAUX_DB_PATH"])
            init_auth_tables(app.config["DB_PATH"])
        except Exception as exc:  # noqa: BLE001
            if app.config.get("TESTING"):
                raise
            app.logger.error("Database initialization deferred due to startup error: %s", exc)

    def _get_active_store() -> tuple[dict[str, Any], str, str, str]:
        store_key = str(session.get("store") or "dod").strip().lower()
        if store_key not in STORES:
            store_key = "dod"
        store_cfg = STORES[store_key]
        if store_key == "moren":
            return (
                store_cfg,
                app.config["MOREN_DB_PATH"],
                app.config["MOREN_UPLOAD_DIR"],
                app.config["MOREN_PDF_DIR"],
            )
        if store_key == "prideaux":
            return (
                store_cfg,
                app.config["PRIDEAUX_DB_PATH"],
                app.config["PRIDEAUX_UPLOAD_DIR"],
                app.config["PRIDEAUX_PDF_DIR"],
            )
        return (
            store_cfg,
            app.config["DB_PATH"],
            app.config["UPLOAD_DIR"],
            app.config["PDF_DIR"],
        )

    def _upload_to_store_drive(
        store_cfg: dict[str, Any],
        order_id: str,
        local_entries: list[dict[str, str]],
    ) -> tuple[list[dict[str, Any]], bool, str | None]:
        drive_status = get_drive_status()
        if not drive_status.get("configured"):
            records = [
                {
                    "media_type": e["media_type"],
                    "local_temp_path": e["local_temp_path"],
                    "drive_file_id": None,
                    "drive_view_link": None,
                }
                for e in local_entries
            ]
            return records, False, "Google Drive credentials are not configured yet; media saved locally."

        try:
            if store_cfg["key"] == "moren":
                records = upload_order_media(
                    order_id,
                    local_entries,
                    root_folder_id=os.environ.get("MOREN_DRIVE_ROOT_FOLDER_ID") or None,
                    root_folder_name=store_cfg["drive_folder_name"],
                )
            elif store_cfg["key"] == "prideaux":
                records = upload_order_media(
                    order_id,
                    local_entries,
                    root_folder_id=os.environ.get("PRIDEAUX_DRIVE_ROOT_FOLDER_ID") or None,
                    root_folder_name=store_cfg["drive_folder_name"],
                )
            else:
                records = upload_order_media(order_id, local_entries)
            return records, True, None
        except Exception as exc:  # noqa: BLE001
            records = [
                {
                    "media_type": e["media_type"],
                    "local_temp_path": e["local_temp_path"],
                    "drive_file_id": None,
                    "drive_view_link": None,
                }
                for e in local_entries
            ]
            return records, False, f"Google Drive upload failed ({exc}); media saved locally."

    def _upload_pdfs_to_store_drive(
        store_cfg: dict[str, Any],
        pdf_paths: list[str],
    ) -> list[dict[str, str]]:
        if not get_drive_status().get("configured"):
            return []
        try:
            if store_cfg["key"] == "moren":
                return upload_pdf_files(
                    pdf_paths,
                    root_folder_id=os.environ.get("MOREN_DRIVE_ROOT_FOLDER_ID") or None,
                    root_folder_name=store_cfg["drive_folder_name"],
                    pdf_folder_name="PDF",
                )
            if store_cfg["key"] == "prideaux":
                return upload_pdf_files(
                    pdf_paths,
                    root_folder_id=os.environ.get("PRIDEAUX_DRIVE_ROOT_FOLDER_ID") or None,
                    root_folder_name=store_cfg["drive_folder_name"],
                    pdf_folder_name="PDF",
                )
            return upload_pdf_files(pdf_paths, pdf_folder_name="PDF")
        except Exception as exc:  # noqa: BLE001
            app.logger.warning("Google Drive PDF upload failed: %s", exc)
            return []

    @app.context_processor
    def inject_store_context():
        store_cfg, _db, _up, _pdf = _get_active_store()
        return {
            "active_store": store_cfg,
            "all_stores": STORES,
            "drive_status": get_drive_status(),
            "current_username": session.get("username"),
            "current_role": session.get("role"),
        }

    @app.route("/switch-store", methods=["POST"])
    @login_required
    def switch_store():
        target = (request.form.get("store") or "").strip().lower()
        if target in STORES:
            session["store"] = target
        next_url = (request.form.get("next") or "").strip()
        if next_url.startswith("/") and not next_url.startswith("//"):
            return redirect(next_url)
        return redirect(url_for("index"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            username = request.form.get("username", "")
            password = request.form.get("password", "")
            try:
                user = verify_user(username, password, db_path=app.config["DB_PATH"])
            except Exception as exc:  # noqa: BLE001
                app.logger.exception("Login database error: %s", exc)
                flash(f"Database connection error: {type(exc).__name__}. Please check Supabase settings.", "error")
                return render_template("login.html"), 503
            if user:
                active_store_key = session.get("store", "dod")
                session.clear()
                session["user_id"] = user["id"]
                session["username"] = user["username"]
                session["role"] = user["role"]
                session["store"] = active_store_key if active_store_key in STORES else "dod"
                return redirect(url_for("index"))
            flash("Invalid username or password.", "error")
        return render_template("login.html")

    @app.route("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.route("/admin/users", methods=["GET", "POST"])
    @admin_required
    def admin_users():
        if request.method == "POST":
            new_username = request.form.get("username", "")
            new_password = request.form.get("password", "")
            ok, message = create_standard_user(
                new_username, new_password, db_path=app.config["DB_PATH"]
            )
            flash(message, "success" if ok else "error")
            return redirect(url_for("admin_users"))

        users = list_users(db_path=app.config["DB_PATH"])
        return render_template(
            "admin_users.html",
            users=users,
            current_user=session.get("username"),
            current_user_id=session.get("user_id"),
        )

    @app.route("/admin/users/<int:user_id>/edit", methods=["POST"])
    @admin_required
    def admin_edit_user(user_id: int):
        new_username = request.form.get("username", "")
        new_password = request.form.get("password", "")
        ok, message = update_user(
            user_id, new_username, new_password, db_path=app.config["DB_PATH"]
        )
        if ok and user_id == session.get("user_id"):
            session["username"] = new_username.strip()
        flash(message, "success" if ok else "error")
        return redirect(url_for("admin_users"))

    @app.route("/admin/users/<int:user_id>/delete", methods=["POST"])
    @admin_required
    def admin_delete_user(user_id: int):
        ok, message = delete_user(
            user_id,
            acting_user_id=session.get("user_id"),
            db_path=app.config["DB_PATH"],
        )
        flash(message, "success" if ok else "error")
        return redirect(url_for("admin_users"))

    @app.route("/", methods=["GET"])
    @login_required
    def index():
        store_cfg, _db_path, _upload_dir, _pdf_dir = _get_active_store()
        return render_template(
            "index.html",
            drive_status=get_drive_status(),
            metal_options=METAL_OPTIONS,
            metal_tones=METAL_TONES,
            product_types=PRODUCT_TYPES,
            stone_types=STONE_TYPES,
            stone_shapes=STONE_SHAPES,
            max_images=MAX_IMAGES,
            max_videos=MAX_VIDEOS,
            max_video_mb=app.config["MAX_VIDEO_SIZE_MB"],
            side_engraving_map=store_cfg["side_engraving_map"],
            engraving_prefix=store_cfg["engraving_prefix"],
        )

    def _parse_order_date(order: dict[str, Any]) -> date | None:
        raw = (order.get("order_placing_date") or "").strip()
        if not raw and order.get("created_at"):
            raw = str(order["created_at"]).strip()[:10]
        if not raw:
            return None
        try:
            return date.fromisoformat(raw[:10])
        except ValueError:
            return None

    def _filter_orders(
        orders: list[dict[str, Any]],
        date_range: str = "",
        date_from: str = "",
        date_to: str = "",
        stone_type: str = "",
    ) -> list[dict[str, Any]]:
        today = date.today()
        d_from: date | None = None
        d_to: date | None = None

        if date_range == "today":
            d_from = d_to = today
        elif date_range == "yesterday":
            d_from = d_to = today - timedelta(days=1)
        elif date_range == "last_3_days":
            d_from = today - timedelta(days=2)
            d_to = today
        elif date_range == "last_7_days":
            d_from = today - timedelta(days=6)
            d_to = today
        elif date_range == "this_month":
            d_from = today.replace(day=1)
            d_to = today
        elif date_range == "this_year":
            d_from = today.replace(month=1, day=1)
            d_to = today
        elif date_range == "custom":
            if date_from:
                try:
                    d_from = date.fromisoformat(date_from)
                except ValueError:
                    d_from = None
            if date_to:
                try:
                    d_to = date.fromisoformat(date_to)
                except ValueError:
                    d_to = None

        filtered: list[dict[str, Any]] = []
        stone_filter = stone_type.strip().lower()
        for o in orders:
            if d_from or d_to:
                o_date = _parse_order_date(o)
                if o_date is None:
                    continue
                if d_from and o_date < d_from:
                    continue
                if d_to and o_date > d_to:
                    continue

            if stone_filter:
                stones = o.get("stone_details") or []
                has_center_match = any(
                    (s.get("stone_category") or "Center Stone") != "Side Stone"
                    and str(s.get("stone_type") or "").strip().lower() == stone_filter
                    for s in stones
                )
                if not has_center_match:
                    continue

            filtered.append(o)
        return filtered

    @app.route("/orders", methods=["GET"])
    @login_required
    def orders_page():
        _store_cfg, db_path, _upload_dir, _pdf_dir = _get_active_store()
        query = request.args.get("q", "").strip()
        date_range = request.args.get("date_range", "").strip()
        date_from = request.args.get("date_from", "").strip()
        date_to = request.args.get("date_to", "").strip()
        stone_type = request.args.get("stone_type", "").strip()

        orders = list_all_orders(search_query=query, db_path=db_path)
        orders = _filter_orders(orders, date_range, date_from, date_to, stone_type)
        return render_template(
            "orders.html",
            orders=orders,
            search_query=query,
            date_range=date_range,
            date_from=date_from,
            date_to=date_to,
            stone_type=stone_type,
            stone_types=STONE_TYPES,
            drive_status=get_drive_status(),
        )

    @app.route("/diamond-calculator", methods=["GET"])
    @login_required
    def diamond_calculator():
        return render_template(
            "diamond_calculator.html",
            stone_types=STONE_TYPES,
            stone_shapes=STONE_SHAPES,
        )

    @app.route("/price-calculator", methods=["GET"])
    @login_required
    def price_calculator():
        return render_template("price_calculator.html")

    SHIPPING_STATUSES = [
        "CAD",
        "Production",
        "Received from Production",
        "Shipped",
        "Fake Tracking",
        "Delivered",
        "Review",
    ]

    @app.route("/shipping", methods=["GET"])
    @login_required
    def shipping_page():
        return render_template(
            "shipping.html",
            shipping_statuses=SHIPPING_STATUSES,
        )

    def _all_store_dbs() -> list[tuple[str, str]]:
        return [
            (STORES["dod"]["name"], app.config["DB_PATH"]),
            (STORES["moren"]["name"], app.config["MOREN_DB_PATH"]),
            (STORES["prideaux"]["name"], app.config["PRIDEAUX_DB_PATH"]),
        ]

    @app.route("/api/whatsapp-reminders/config", methods=["GET", "POST"])
    @login_required
    def api_whatsapp_reminders_config():
        cfg_path = app.config["WHATSAPP_CONFIG_PATH"]
        log_path = app.config["WHATSAPP_LOG_PATH"]
        if request.method == "POST":
            payload = request.get_json(silent=True) or {}
            saved = save_whatsapp_config(payload, cfg_path)
            return jsonify({"success": True, "config": saved})

        cfg = load_whatsapp_config(cfg_path)
        logs = load_reminder_logs(log_path)
        due: list[dict[str, Any]] = []
        dispatch_hour = int(cfg.get("dispatch_hour", 17))
        store_cfg, store_db, _up, _pdf = _get_active_store()
        due.extend(
            evaluate_due_reminders(
                list_all_orders(db_path=store_db),
                store_cfg["name"],
                dispatch_hour=dispatch_hour,
            )
        )
        return jsonify({"config": cfg, "due": due, "logs": logs})

    @app.route("/api/whatsapp-reminders/run", methods=["POST"])
    @login_required
    def api_whatsapp_reminders_run():
        cfg_path = app.config["WHATSAPP_CONFIG_PATH"]
        log_path = app.config["WHATSAPP_LOG_PATH"]
        result = process_store_reminders(_all_store_dbs(), cfg_path, log_path)
        logs = load_reminder_logs(log_path)
        return jsonify({"success": True, **result, "logs": logs})

    @app.route("/api/whatsapp-reminders/test", methods=["POST"])
    @login_required
    def api_whatsapp_reminders_test():
        cfg = load_whatsapp_config(app.config["WHATSAPP_CONFIG_PATH"])
        store_cfg, _db, _up, _pdf = _get_active_store()
        sample_msg = (
            f"*WhatsApp Reminder Test*\n"
            f"Store: {store_cfg['name']}\n"
            f"Status: Connected and ready for 24h CAD & 5 PM Dispatch reminders."
        )
        ok, detail = send_whatsapp_message(sample_msg, cfg)
        wa_link = f"https://wa.me/?text={urllib.parse.quote(sample_msg)}"
        return jsonify({"success": ok, "detail": detail, "message": sample_msg, "wa_link": wa_link})

    @app.route("/api/cron/whatsapp-reminders", methods=["GET", "POST"])
    def api_cron_whatsapp_reminders():
        cron_secret = (os.environ.get("CRON_SECRET") or "").strip()
        if cron_secret:
            auth_header = request.headers.get("Authorization", "")
            if auth_header != f"Bearer {cron_secret}":
                return jsonify({"error": "Unauthorized"}), 401
        result = process_store_reminders(
            _all_store_dbs(),
            app.config["WHATSAPP_CONFIG_PATH"],
            app.config["WHATSAPP_LOG_PATH"],
        )
        return jsonify({"success": True, **result})

    if not is_vercel and not app.config.get("TESTING") and not app.config.get("DISABLE_REMINDER_THREAD"):
        def _reminder_loop() -> None:
            while True:
                try:
                    process_store_reminders(
                        _all_store_dbs(),
                        app.config["WHATSAPP_CONFIG_PATH"],
                        app.config["WHATSAPP_LOG_PATH"],
                    )
                except Exception as exc:  # noqa: BLE001
                    app.logger.warning("WhatsApp reminder loop error: %s", exc)
                time.sleep(60)

        t = threading.Thread(target=_reminder_loop, name="whatsapp-reminder-loop", daemon=True)
        t.start()

    @app.route("/api/orders/<order_id>/shipping", methods=["PATCH", "POST"])
    @login_required
    def api_update_shipping(order_id: str):
        store_cfg, db_path, _upload_dir, pdf_dir = _get_active_store()
        existing = get_order_by_id(order_id, db_path=db_path)
        if existing is None:
            return jsonify({"error": f"Order '{order_id}' not found."}), 404

        payload = request.get_json(silent=True) or {}
        shipping_statuses_raw = payload.get("shipping_statuses")
        shipping_status = payload.get("shipping_status")
        cad_image_no = payload.get("cad_image_no")

        def _normalize_status(val: str) -> str:
            s = val.strip()
            return "Fake Tracking" if s == "Fake Shipping" else s

        if shipping_statuses_raw is not None:
            if not isinstance(shipping_statuses_raw, list):
                return jsonify({"error": "shipping_statuses must be a list."}), 400
            cleaned_list: list[str] = []
            for st in shipping_statuses_raw:
                cleaned = _normalize_status(str(st))
                if not cleaned:
                    continue
                if cleaned not in SHIPPING_STATUSES:
                    return jsonify({"error": f"Invalid shipping status '{cleaned}'."}), 400
                if cleaned not in cleaned_list:
                    cleaned_list.append(cleaned)
            shipping_status = ", ".join(cleaned_list)
        elif shipping_status is not None:
            cleaned_list = []
            for part in str(shipping_status).split(","):
                cleaned = _normalize_status(part)
                if not cleaned:
                    continue
                if cleaned not in SHIPPING_STATUSES:
                    return jsonify({"error": f"Invalid shipping status '{cleaned}'."}), 400
                if cleaned not in cleaned_list:
                    cleaned_list.append(cleaned)
            shipping_status = ", ".join(cleaned_list)

        if cad_image_no is not None:
            cad_image_no = str(cad_image_no).strip()

        prev_cad = (existing.get("item") or {}).get("cad_image_no") or ""
        editor_name = session.get("username") or "User"
        edited_at_str = datetime.now().strftime("%Y-%m-%d %I:%M %p")
        updated = update_shipping_details(
            existing["order_id"],
            shipping_status=shipping_status,
            cad_image_no=cad_image_no,
            edited_by=editor_name,
            edited_at=edited_at_str,
            db_path=db_path,
        )

        # Regenerate PDFs if CAD No. was updated
        if cad_image_no is not None and cad_image_no != prev_cad:
            try:
                reg_pdfs = generate_both_order_pdfs(
                    updated,
                    output_dir=pdf_dir,
                    store_config=store_cfg,
                )
                _upload_pdfs_to_store_drive(store_cfg, [reg_pdfs["workpdf_path"], reg_pdfs["ourpdf_path"]])
            except Exception as exc:  # noqa: BLE001
                app.logger.warning("PDF regeneration after CAD update failed: %s", exc)

        return jsonify({"success": True, "order": updated})

    @app.route("/api/orders/<order_id>/shipping-photos", methods=["POST"])
    @login_required
    def api_upload_shipping_photos(order_id: str):
        store_cfg, db_path, upload_dir, _pdf_dir = _get_active_store()
        existing = get_order_by_id(order_id, db_path=db_path)
        if existing is None:
            return jsonify({"error": f"Order '{order_id}' not found."}), 404

        files = [f for f in (request.files.getlist("photos") or request.files.getlist("files")) if f and f.filename]
        if not files:
            return jsonify({"error": "Please select at least one product photo to upload."}), 400

        status = get_drive_status()
        if not status.get("configured"):
            return jsonify({"error": "Google Drive credentials are not configured yet."}), 400

        safe_order_dir = os.path.join(upload_dir, secure_filename(existing["order_id"]), "shipping_tmp")
        os.makedirs(safe_order_dir, exist_ok=True)
        temp_entries: list[dict[str, str]] = []
        try:
            for idx, f in enumerate(files, start=1):
                ext = os.path.splitext(f.filename)[1].lower()
                if ext not in ALLOWED_IMAGE_EXTENSIONS:
                    return jsonify({"error": f"Unsupported image file '{f.filename}'. Allowed: jpg, jpeg, png, webp."}), 400
                safe_name = secure_filename(f.filename) or f"shipping_{idx}{ext}"
                local_path = os.path.join(safe_order_dir, f"{idx:02d}_{safe_name}")
                f.save(local_path)
                temp_entries.append({"local_temp_path": local_path, "filename": safe_name})

            customer_folder_name = (existing.get("customer_name") or "").strip() or existing["order_id"]
            if store_cfg["key"] == "moren":
                upload_res = upload_shipping_photos(
                    customer_folder_name,
                    temp_entries,
                    root_folder_id=os.environ.get("MOREN_DRIVE_ROOT_FOLDER_ID") or None,
                    root_folder_name=store_cfg["drive_folder_name"],
                )
            elif store_cfg["key"] == "prideaux":
                upload_res = upload_shipping_photos(
                    customer_folder_name,
                    temp_entries,
                    root_folder_id=os.environ.get("PRIDEAUX_DRIVE_ROOT_FOLDER_ID") or None,
                    root_folder_name=store_cfg["drive_folder_name"],
                )
            else:
                upload_res = upload_shipping_photos(customer_folder_name, temp_entries)

            updated = update_shipping_details(
                existing["order_id"],
                shipping_drive_folder_link=upload_res["drive_folder_link"],
                edited_by=session.get("username") or "User",
                edited_at=datetime.now().strftime("%Y-%m-%d %I:%M %p"),
                db_path=db_path,
            )
            return jsonify(
                {
                    "success": True,
                    "drive_folder_link": upload_res["drive_folder_link"],
                    "uploaded_files": upload_res["uploaded_files"],
                    "order": updated,
                }
            )
        except Exception as exc:  # noqa: BLE001
            return jsonify({"error": f"Google Drive upload failed: {exc}"}), 500
        finally:
            for entry in temp_entries:
                try:
                    if os.path.isfile(entry["local_temp_path"]):
                        os.remove(entry["local_temp_path"])
                except OSError:
                    pass

    @app.route("/api/health", methods=["GET"])
    def api_health():
        payload = {
            "ok": True,
            "vercel": is_vercel,
            "supabase_configured": bool(os.environ.get("SUPABASE_DB_URL") or os.environ.get("DATABASE_URL")),
            "redis_configured": bool(os.environ.get("REDIS_URL")),
            "drive_configured": get_drive_status().get("configured", False),
        }
        if request.args.get("db") == "1":
            try:
                from database import get_connection
                with get_connection(app.config["DB_PATH"]) as conn:
                    row = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
                payload["db_ok"] = True
                payload["user_count"] = int(row["cnt"]) if row else 0
            except Exception as exc:  # noqa: BLE001
                payload["db_ok"] = False
                payload["db_error"] = f"{type(exc).__name__}: {exc}"
        return jsonify(payload)

    @app.route("/api/drive-status", methods=["GET"])
    @login_required
    def api_drive_status():
        return jsonify(get_drive_status())

    @app.route("/api/drive-upload-session", methods=["POST"])
    @login_required
    def api_drive_upload_session():
        if not get_drive_status().get("configured"):
            return jsonify({"ok": False, "error": "Google Drive is not configured."}), 400
        store_cfg, db_path, _upload_dir, _pdf_dir = _get_active_store()
        payload = request.get_json(silent=True) or {}
        order_id = str(payload.get("order_id") or "").strip()
        filename = secure_filename(str(payload.get("filename") or "").strip()) or "upload.bin"
        mime_type = str(payload.get("mime_type") or "application/octet-stream").strip()
        if not order_id:
            return jsonify({"ok": False, "error": "Order ID is required."}), 400
        origin = request.headers.get("Origin") or None
        root_id = None
        if store_cfg["key"] == "moren":
            root_id = os.environ.get("MOREN_DRIVE_ROOT_FOLDER_ID") or None
        elif store_cfg["key"] == "prideaux":
            root_id = os.environ.get("PRIDEAUX_DRIVE_ROOT_FOLDER_ID") or None
        else:
            root_id = os.environ.get("GOOGLE_DRIVE_ROOT_FOLDER_ID") or None
        try:
            session_info = create_resumable_upload_session(
                order_id=order_id,
                filename=filename,
                mime_type=mime_type,
                origin=origin,
                root_folder_id=root_id,
                root_folder_name=store_cfg["drive_folder_name"],
            )
            return jsonify({"ok": True, **session_info})
        except Exception as exc:  # noqa: BLE001
            app.logger.warning("Failed to create Drive upload session: %s", exc)
            return jsonify({"ok": False, "error": str(exc)}), 500

    @app.route("/api/check-order-id/<order_id>", methods=["GET"])
    @login_required
    def api_check_order_id(order_id: str):
        _store_cfg, db_path, _upload_dir, _pdf_dir = _get_active_store()
        cleaned = (order_id or "").strip()
        valid_format = bool(ORDER_ID_PATTERN.match(cleaned))
        exists = order_exists(cleaned, db_path=db_path) if valid_format else False
        return jsonify(
            {
                "order_id": cleaned,
                "valid_format": valid_format,
                "exists": exists,
                "available": valid_format and not exists,
            }
        )

    @app.route("/api/orders", methods=["GET"])
    @login_required
    def api_list_orders():
        _store_cfg, db_path, _upload_dir, _pdf_dir = _get_active_store()
        query = request.args.get("q", "").strip()
        date_range = request.args.get("date_range", "").strip()
        date_from = request.args.get("date_from", "").strip()
        date_to = request.args.get("date_to", "").strip()
        stone_type = request.args.get("stone_type", "").strip()

        orders = list_all_orders(search_query=query, db_path=db_path)
        orders = _filter_orders(orders, date_range, date_from, date_to, stone_type)
        return jsonify({"orders": orders, "count": len(orders)})

    @app.route("/api/orders/<order_id>", methods=["GET"])
    @login_required
    def api_get_order(order_id: str):
        _store_cfg, db_path, _upload_dir, _pdf_dir = _get_active_store()
        order = get_order_by_id(order_id, db_path=db_path)
        if order is None:
            return jsonify({"error": f"Order '{order_id}' not found."}), 404
        return jsonify({"order": order})

    @app.route("/api/orders/<order_id>", methods=["PUT"])
    @login_required
    def api_update_order(order_id: str):
        store_cfg, db_path, upload_dir, pdf_dir = _get_active_store()
        existing = get_order_by_id(order_id, db_path=db_path)
        if existing is None:
            return jsonify({"ok": False, "error": f"Order '{order_id}' not found."}), 404

        is_multipart = (request.content_type or "").startswith("multipart/form-data")
        if is_multipart:
            payload = request.form
        else:
            payload = request.get_json(silent=True) or {}

        customer_name = str(payload.get("customer_name") or "").strip()
        mobile_number = str(payload.get("mobile_number") or "").strip() or None
        email = str(payload.get("email") or "").strip() or None
        living_address = str(payload.get("living_address") or "").strip() or None
        dispatch_date = str(payload.get("dispatch_date") or "").strip() or None
        order_placing_date = str(payload.get("order_placing_date") or "").strip() or None
        factory_receiving_date = str(payload.get("factory_receiving_date") or "").strip() or None
        factory_name = str(payload.get("factory_name") or "").strip() or None
        person_name = str(payload.get("person_name") or "").strip() or None
        product_type = str(payload.get("product_type") or "").strip()
        product_sku = str(payload.get("product_sku") or "").strip()
        metal_option = str(payload.get("metal_option") or "").strip()
        metal_tone = str(payload.get("metal_tone") or "").strip()
        cad_image_no = str(payload.get("cad_image_no") or "").strip() or None
        size_or_closure = str(payload.get("size_or_closure") or "").strip()
        engraving = str(payload.get("engraving") or "").strip() or None
        special_requirements = str(payload.get("special_requirements") or "").strip() or None

        errors: list[str] = []

        if is_multipart:
            raw_stones_str = payload.get("stone_details_json")
            if raw_stones_str is not None:
                try:
                    raw_stones = json.loads(raw_stones_str)
                except json.JSONDecodeError:
                    raw_stones = []
                    errors.append("Invalid stone_details_json payload.")
            else:
                raw_stones = (existing.get("item") or {}).get("stone_details") or []
        else:
            raw_stones = payload.get("stone_details")
            if raw_stones is None:
                raw_stones = (existing.get("item") or {}).get("stone_details") or []
        if not isinstance(raw_stones, list):
            errors.append("Invalid stone_details payload.")
            raw_stones = []

        cleaned_stones = clean_stones_payload(raw_stones)
        field_errors, quantity = validate_order_fields(
            customer_name=customer_name,
            mobile_number=mobile_number,
            email=email,
            living_address=living_address,
            dispatch_date=dispatch_date,
            order_placing_date=order_placing_date,
            factory_receiving_date=factory_receiving_date,
            factory_name=factory_name,
            person_name=person_name,
            product_type=product_type,
            product_sku=product_sku,
            quantity_raw=payload.get("quantity", 1),
            metal_option=metal_option,
            metal_tone=metal_tone,
            cad_image_no=cad_image_no,
            size_or_closure=size_or_closure,
            engraving=engraving,
            special_requirements=special_requirements,
            stones=cleaned_stones,
            require_fields=store_cfg.get("require_fields", True),
        )
        errors.extend(field_errors)

        # Handle media removals & additions
        remove_media_ids: list[int] = []
        raw_remove = payload.get("remove_media_ids")
        if raw_remove:
            if isinstance(raw_remove, str):
                try:
                    parsed_rm = json.loads(raw_remove)
                    if isinstance(parsed_rm, list):
                        remove_media_ids = [int(x) for x in parsed_rm if str(x).isdigit()]
                except json.JSONDecodeError:
                    pass
            elif isinstance(raw_remove, list):
                remove_media_ids = [int(x) for x in raw_remove if str(x).isdigit()]

        new_images = [f for f in request.files.getlist("images") if f and f.filename] if is_multipart else []
        new_videos = [f for f in request.files.getlist("videos") if f and f.filename] if is_multipart else []

        kept_images = [
            m for m in existing.get("images", []) if m["id"] not in remove_media_ids
        ]
        kept_videos = [
            m for m in existing.get("videos", []) if m["id"] not in remove_media_ids
        ]
        if len(kept_images) + len(new_images) > MAX_IMAGES:
            errors.append(f"Maximum {MAX_IMAGES} images allowed.")
        if len(kept_videos) + len(new_videos) > MAX_VIDEOS:
            errors.append(f"Maximum {MAX_VIDEOS} videos allowed.")

        for img in new_images:
            ext = os.path.splitext(img.filename)[1].lower()
            if ext not in ALLOWED_IMAGE_EXTENSIONS:
                errors.append(f"Unsupported image format for '{img.filename}'.")

        max_video_bytes = app.config["MAX_VIDEO_SIZE_MB"] * 1024 * 1024
        for vid in new_videos:
            ext = os.path.splitext(vid.filename)[1].lower()
            if ext not in ALLOWED_VIDEO_EXTENSIONS:
                errors.append(f"Unsupported video format for '{vid.filename}'.")
            vid.stream.seek(0, os.SEEK_END)
            size_bytes = vid.stream.tell()
            vid.stream.seek(0)
            if size_bytes > max_video_bytes:
                errors.append(f"Video '{vid.filename}' exceeds the {app.config['MAX_VIDEO_SIZE_MB']} MB limit.")

        if errors:
            return jsonify({"ok": False, "errors": errors}), 400

        canonical_id = existing["order_id"]
        if remove_media_ids:
            deleted_rows = delete_order_media_by_ids(
                canonical_id, remove_media_ids, db_path=db_path
            )
            for row in deleted_rows:
                local_path = row.get("local_temp_path")
                if local_path and os.path.isfile(local_path):
                    try:
                        os.remove(local_path)
                    except OSError:
                        pass

        new_drive_folder_link: str | None = None
        if new_images or new_videos:
            order_upload_dir = os.path.join(upload_dir, canonical_id)
            os.makedirs(order_upload_dir, exist_ok=True)
            local_entries: list[dict[str, str]] = []
            img_offset = len(existing.get("images", []))
            for idx, img in enumerate(new_images, start=img_offset + 1):
                safe_name = secure_filename(img.filename) or f"image_{idx}.jpg"
                dest_name = f"img_{idx:02d}_{safe_name}"
                dest_path = os.path.join(order_upload_dir, dest_name)
                img.save(dest_path)
                local_entries.append(
                    {"media_type": "image", "local_temp_path": dest_path, "filename": dest_name}
                )
            vid_offset = len(existing.get("videos", []))
            for idx, vid in enumerate(new_videos, start=vid_offset + 1):
                safe_name = secure_filename(vid.filename) or f"video_{idx}.mp4"
                dest_name = f"vid_{idx:02d}_{safe_name}"
                dest_path = os.path.join(order_upload_dir, dest_name)
                vid.save(dest_path)
                local_entries.append(
                    {"media_type": "video", "local_temp_path": dest_path, "filename": dest_name}
                )

            new_media_records, _uploaded, _warn = _upload_to_store_drive(
                store_cfg, canonical_id, local_entries
            )
            if new_media_records:
                new_drive_folder_link = new_media_records[0].get("drive_folder_link")
            add_order_media(canonical_id, new_media_records, db_path=db_path)

        updated = update_order(
            order_id,
            order_data={
                "customer_name": customer_name,
                "mobile_number": mobile_number,
                "email": email,
                "living_address": living_address,
                "dispatch_date": dispatch_date,
                "order_placing_date": order_placing_date,
                "factory_receiving_date": factory_receiving_date,
                "factory_name": factory_name,
                "person_name": person_name,
                "drive_folder_link": new_drive_folder_link,
            },
            item_data={
                "product_type": product_type,
                "product_sku": product_sku,
                "quantity": quantity,
                "metal_option": metal_option,
                "metal_tone": metal_tone,
                "band_tone": payload.get("band_tone"),
                "prong_tone": payload.get("prong_tone"),
                "basket_tone": payload.get("basket_tone"),
                "cad_image_no": cad_image_no,
                "size_or_closure": size_or_closure,
                "engraving": engraving,
                "side_engraving": resolve_side_engraving(
                    metal_option, payload.get("side_engraving"), store_config=store_cfg
                ),
                "special_requirements": special_requirements,
                "stone_details": cleaned_stones,
            },
            edited_by=session.get("username") or "User",
            edited_at=datetime.now().strftime("%Y-%m-%d %I:%M %p"),
            db_path=db_path,
        )

        if updated is not None:
            reg_pdfs = generate_both_order_pdfs(updated, output_dir=pdf_dir, store_config=store_cfg)
            _upload_pdfs_to_store_drive(store_cfg, [reg_pdfs["workpdf_path"], reg_pdfs["ourpdf_path"]])

        return jsonify(
            {
                "ok": True,
                "order": updated,
                "workpdf_url": f"/orders/{order_id}/workpdf",
                "ourpdf_url": f"/orders/{order_id}/ourpdf",
            }
        )

    def _delete_order_and_files(order_id: str) -> str | None:
        _store_cfg, db_path, upload_dir, pdf_dir = _get_active_store()
        deleted = delete_order(order_id, db_path=db_path)
        if deleted is None:
            return None

        canonical_id = deleted["order_id"]
        safe_order_id = "".join(c for c in canonical_id if c.isalnum() or c in ("-", "_"))

        upload_subdir = os.path.join(upload_dir, canonical_id)
        if os.path.isdir(upload_subdir):
            shutil.rmtree(upload_subdir, ignore_errors=True)

        for fname in (
            get_pdf_filename(canonical_id, "work"),
            get_pdf_filename(canonical_id, "our"),
            f"{safe_order_id}DOD.pdf",
        ):
            pdf_file = os.path.join(pdf_dir, fname)
            if os.path.isfile(pdf_file):
                try:
                    os.remove(pdf_file)
                except OSError:
                    pass
        return canonical_id

    @app.route("/api/orders/<order_id>", methods=["DELETE"])
    @login_required
    def api_delete_order(order_id: str):
        canonical_id = _delete_order_and_files(order_id)
        if canonical_id is None:
            return jsonify({"ok": False, "error": f"Order '{order_id}' not found."}), 404
        return jsonify({"ok": True, "deleted_order_id": canonical_id})

    @app.route("/api/orders/bulk-delete", methods=["POST"])
    @login_required
    def api_bulk_delete_orders():
        payload = request.get_json(silent=True) or {}
        raw_ids = payload.get("order_ids") or []
        if not isinstance(raw_ids, list) or not raw_ids:
            return jsonify({"ok": False, "error": "Select at least one order to delete."}), 400

        deleted_ids: list[str] = []
        for oid in raw_ids:
            canonical_id = _delete_order_and_files(str(oid))
            if canonical_id:
                deleted_ids.append(canonical_id)

        return jsonify({"ok": True, "deleted_order_ids": deleted_ids, "count": len(deleted_ids)})

    @app.route("/api/orders/bulk-workpdf", methods=["POST"])
    @login_required
    def api_bulk_workpdf():
        store_cfg, db_path, _upload_dir, pdf_dir = _get_active_store()
        payload = request.get_json(silent=True) or {}
        raw_ids = payload.get("order_ids") or []
        if not isinstance(raw_ids, list) or not raw_ids:
            return jsonify({"ok": False, "error": "Select at least one order to download."}), 400

        orders_list: list[dict[str, Any]] = []
        for oid in raw_ids:
            order = get_order_by_id(str(oid), db_path=db_path)
            if order is not None:
                orders_list.append(order)

        if not orders_list:
            return jsonify({"ok": False, "error": "No matching orders found."}), 404

        bulk_path = os.path.join(pdf_dir, "selected_orders_workpdf.pdf")
        generate_bulk_workpdf(orders_list, output_path=bulk_path, store_config=store_cfg)
        _upload_pdfs_to_store_drive(store_cfg, [bulk_path])

        return send_file(
            bulk_path,
            mimetype="application/pdf",
            as_attachment=True,
            download_name="selected_orders_workpdf.pdf",
        )

    @app.route("/api/orders", methods=["POST"])
    @login_required
    def api_create_order():
        store_cfg, db_path, upload_dir, pdf_dir = _get_active_store()
        form = request.form

        order_id = (form.get("order_id") or "").strip()
        customer_name = (form.get("customer_name") or "").strip()
        mobile_number = (form.get("mobile_number") or "").strip() or None
        email = (form.get("email") or "").strip() or None
        living_address = (form.get("living_address") or "").strip() or None
        dispatch_date = (form.get("dispatch_date") or "").strip() or None
        order_placing_date = (form.get("order_placing_date") or "").strip() or None
        factory_receiving_date = (form.get("factory_receiving_date") or "").strip() or None
        factory_name = (form.get("factory_name") or "").strip() or None
        person_name = (form.get("person_name") or "").strip() or None

        product_type = (form.get("product_type") or "").strip()
        product_sku = (form.get("product_sku") or "").strip()
        quantity_raw = (form.get("quantity") or "1").strip()
        metal_option = (form.get("metal_option") or "").strip()
        metal_tone = (form.get("metal_tone") or "").strip()
        band_tone = (form.get("band_tone") or "").strip() or None
        prong_tone = (form.get("prong_tone") or "").strip() or None
        basket_tone = (form.get("basket_tone") or "").strip() or None
        cad_image_no = (form.get("cad_image_no") or "").strip() or None
        size_or_closure = (form.get("size_or_closure") or "").strip()
        engraving = (form.get("engraving") or "").strip() or None
        side_engraving = resolve_side_engraving(
            metal_option, form.get("side_engraving"), store_config=store_cfg
        )
        special_requirements = (form.get("special_requirements") or "").strip() or None
        stones_raw = form.get("stone_details_json") or "[]"

        require_fields = store_cfg.get("require_fields", True)
        errors: list[str] = []
        if not order_id and not require_fields:
            import time
            candidate = f"PX{int(time.time() * 1000) % 10000000000}"
            while order_exists(candidate, db_path=db_path):
                candidate = f"PX{(int(time.time() * 1000) + 1) % 10000000000}"
            order_id = candidate
        elif not ORDER_ID_PATTERN.match(order_id):
            errors.append("Order ID is required, must be alphanumeric, and at most 15 characters.")
        elif order_exists(order_id, db_path=db_path):
            errors.append(f"Order ID '{order_id}' already exists. Please enter a unique Order ID.")

        try:
            stones = json.loads(stones_raw)
            if not isinstance(stones, list):
                raise ValueError("stone_details_json must be a list")
        except (json.JSONDecodeError, ValueError):
            stones = []
            errors.append("Invalid stone details payload.")

        clean_stones = clean_stones_payload(stones)
        field_errors, quantity = validate_order_fields(
            customer_name=customer_name,
            mobile_number=mobile_number,
            email=email,
            living_address=living_address,
            dispatch_date=dispatch_date,
            order_placing_date=order_placing_date,
            factory_receiving_date=factory_receiving_date,
            factory_name=factory_name,
            person_name=person_name,
            product_type=product_type,
            product_sku=product_sku,
            quantity_raw=quantity_raw,
            metal_option=metal_option,
            metal_tone=metal_tone,
            cad_image_no=cad_image_no,
            size_or_closure=size_or_closure,
            engraving=engraving,
            special_requirements=special_requirements,
            stones=clean_stones,
            require_fields=require_fields,
        )
        errors.extend(field_errors)

        # Validate uploaded files
        main_image_files = [f for f in request.files.getlist("main_image") if f and f.filename]
        extra_image_files = [f for f in request.files.getlist("extra_images") if f and f.filename]
        legacy_image_files = [f for f in request.files.getlist("images") if f and f.filename]
        video_files = [f for f in request.files.getlist("videos") if f and f.filename]

        if len(main_image_files) > 1:
            errors.append(f"First Image only allows 1 image (received {len(main_image_files)}).")

        total_images = len(main_image_files) + len(extra_image_files) + len(legacy_image_files)
        if total_images > MAX_IMAGES:
            errors.append(f"Maximum {MAX_IMAGES} images allowed (received {total_images}).")
        if len(video_files) > MAX_VIDEOS:
            errors.append(f"Maximum {MAX_VIDEOS} videos allowed (received {len(video_files)}).")

        for img in [*main_image_files, *extra_image_files, *legacy_image_files]:
            ext = os.path.splitext(img.filename)[1].lower()
            if ext not in ALLOWED_IMAGE_EXTENSIONS:
                errors.append(f"Unsupported image format for '{img.filename}'. Allowed: .jpg, .jpeg, .png, .webp.")

        max_video_bytes = app.config["MAX_VIDEO_SIZE_MB"] * 1024 * 1024
        for vid in video_files:
            ext = os.path.splitext(vid.filename)[1].lower()
            if ext not in ALLOWED_VIDEO_EXTENSIONS:
                errors.append(f"Unsupported video format for '{vid.filename}'. Allowed: .mp4, .mov.")
            vid.stream.seek(0, os.SEEK_END)
            size_bytes = vid.stream.tell()
            vid.stream.seek(0)
            if size_bytes > max_video_bytes:
                errors.append(
                    f"Video '{vid.filename}' exceeds the {app.config['MAX_VIDEO_SIZE_MB']} MB limit."
                )

        if errors:
            return jsonify({"ok": False, "errors": errors}), 400

        # Persist media locally first so PDF generation always has crisp local images
        order_upload_dir = os.path.join(upload_dir, order_id)
        os.makedirs(order_upload_dir, exist_ok=True)

        local_entries: list[dict[str, str]] = []
        for prefix, files in (
            ("main", main_image_files),
            ("extra", extra_image_files),
            ("img", legacy_image_files),
        ):
            for idx, img in enumerate(files, start=1):
                safe_name = secure_filename(img.filename) or f"{prefix}_{idx}.jpg"
                dest_name = f"{prefix}_{idx:02d}_{safe_name}"
                dest_path = os.path.join(order_upload_dir, dest_name)
                img.save(dest_path)
                local_entries.append(
                    {
                        "media_type": "image",
                        "local_temp_path": dest_path,
                        "filename": dest_name,
                    }
                )

        for idx, vid in enumerate(video_files, start=1):
            safe_name = secure_filename(vid.filename) or f"video_{idx}.mp4"
            dest_name = f"vid_{idx:02d}_{safe_name}"
            dest_path = os.path.join(order_upload_dir, dest_name)
            vid.save(dest_path)
            local_entries.append(
                {
                    "media_type": "video",
                    "local_temp_path": dest_path,
                    "filename": dest_name,
                }
            )

        warnings: list[str] = []
        drive_uploaded = False
        media_records: list[dict[str, Any]] = []
        drive_folder_link: str | None = None

        preuploaded_raw = form.get("preuploaded_media_json") or "[]"
        try:
            preuploaded_media = json.loads(preuploaded_raw)
            if not isinstance(preuploaded_media, list):
                preuploaded_media = []
        except (json.JSONDecodeError, ValueError):
            preuploaded_media = []

        if local_entries:
            media_records, drive_uploaded, drive_warn = _upload_to_store_drive(
                store_cfg, order_id, local_entries
            )
            if drive_warn:
                warnings.append(drive_warn)
            if media_records:
                drive_folder_link = media_records[0].get("drive_folder_link")

        for pm in preuploaded_media:
            if not isinstance(pm, dict) or not pm.get("drive_file_id"):
                continue
            fid = str(pm["drive_file_id"]).strip()
            media_records.append(
                {
                    "media_type": "video" if pm.get("media_type") == "video" else "image",
                    "local_temp_path": secure_filename(str(pm.get("filename") or "")) or None,
                    "drive_file_id": fid,
                    "drive_view_link": str(pm.get("drive_view_link") or f"https://drive.google.com/file/d/{fid}/view"),
                    "drive_folder_id": pm.get("drive_folder_id"),
                    "drive_folder_link": pm.get("drive_folder_link"),
                }
            )
            if not drive_folder_link and pm.get("drive_folder_link"):
                drive_folder_link = str(pm["drive_folder_link"])
            drive_uploaded = True

        save_order(
            order_data={
                "order_id": order_id,
                "customer_name": customer_name,
                "mobile_number": mobile_number,
                "email": email,
                "living_address": living_address,
                "dispatch_date": dispatch_date,
                "order_placing_date": order_placing_date,
                "factory_receiving_date": factory_receiving_date,
                "factory_name": factory_name,
                "person_name": person_name,
                "drive_folder_link": drive_folder_link,
                "last_edited_by": session.get("username") or "User",
                "last_edited_at": datetime.now().strftime("%Y-%m-%d %I:%M %p"),
            },
            item_data={
                "product_type": product_type,
                "product_sku": product_sku,
                "quantity": quantity,
                "metal_option": metal_option,
                "metal_tone": metal_tone,
                "band_tone": band_tone,
                "prong_tone": prong_tone,
                "basket_tone": basket_tone,
                "cad_image_no": cad_image_no,
                "size_or_closure": size_or_closure,
                "engraving": engraving,
                "side_engraving": side_engraving,
                "special_requirements": special_requirements,
                "stone_details": clean_stones,
            },
            media_list=media_records,
            db_path=db_path,
        )

        saved_order = get_order_by_id(order_id, db_path=db_path)
        if saved_order is None:
            return jsonify({"ok": False, "errors": ["Failed to load order for PDF generation."]}), 500

        pdfs = generate_both_order_pdfs(saved_order, output_dir=pdf_dir, store_config=store_cfg)
        pdf_drive_links = _upload_pdfs_to_store_drive(store_cfg, [pdfs["workpdf_path"], pdfs["ourpdf_path"]])

        return jsonify(
            {
                "ok": True,
                "order_id": order_id,
                "pdf_url": f"/orders/{order_id}/workpdf",
                "pdf_filename": os.path.basename(pdfs["workpdf_path"]),
                "workpdf_url": f"/orders/{order_id}/workpdf",
                "workpdf_filename": os.path.basename(pdfs["workpdf_path"]),
                "ourpdf_url": f"/orders/{order_id}/ourpdf",
                "ourpdf_filename": os.path.basename(pdfs["ourpdf_path"]),
                "drive_uploaded": drive_uploaded,
                "pdf_drive_links": pdf_drive_links,
                "warnings": warnings,
            }
        ), 201

    def _serve_order_pdf(order_id: str, pdf_type: str):
        store_cfg, db_path, _upload_dir, pdf_dir = _get_active_store()
        full_order = get_order_by_id(order_id, db_path=db_path)
        if full_order is None:
            return jsonify({"error": f"Order '{order_id}' not found."}), 404

        canonical_id = full_order["order_id"]
        filename = get_pdf_filename(canonical_id, pdf_type=pdf_type)
        expected_pdf = os.path.join(pdf_dir, filename)
        force_regen = request.args.get("regenerate") == "1"

        if force_regen or not os.path.isfile(expected_pdf):
            expected_pdf = generate_order_pdf(
                full_order, output_dir=pdf_dir, pdf_type=pdf_type, store_config=store_cfg
            )

        return send_file(
            expected_pdf,
            mimetype="application/pdf",
            as_attachment=True,
            download_name=filename,
        )

    @app.route("/orders/<order_id>/workpdf", methods=["GET"])
    @login_required
    def download_work_pdf(order_id: str):
        return _serve_order_pdf(order_id, "work")

    @app.route("/orders/<order_id>/ourpdf", methods=["GET"])
    @login_required
    def download_our_pdf(order_id: str):
        return _serve_order_pdf(order_id, "our")

    @app.route("/orders/<order_id>/pdf", methods=["GET"])
    @login_required
    def download_order_pdf(order_id: str):
        pdf_type = "our" if request.args.get("type") == "our" else "work"
        return _serve_order_pdf(order_id, pdf_type)

    def _serve_local_or_thumb(file_path: str, thumb_raw: str, cache_dir: str, cache_key: str):
        if thumb_raw.isdigit():
            thumb_size = max(48, min(400, int(thumb_raw)))
            ext = os.path.splitext(file_path)[1].lower()
            if ext in ALLOWED_IMAGE_EXTENSIONS or ext in (".bin", ""):
                thumb_path = os.path.join(cache_dir, f"{thumb_size}_{cache_key}.jpg")
                try:
                    if not os.path.isfile(thumb_path) or os.path.getmtime(thumb_path) < os.path.getmtime(file_path):
                        from PIL import Image, ImageOps

                        os.makedirs(cache_dir, exist_ok=True)
                        with Image.open(file_path) as im:
                            im = ImageOps.exif_transpose(im).convert("RGB")
                            im.thumbnail((thumb_size, thumb_size), Image.Resampling.LANCZOS)
                            im.save(thumb_path, format="JPEG", quality=82, optimize=True)
                    return send_file(thumb_path, mimetype="image/jpeg", max_age=86400, conditional=True)
                except Exception:
                    pass
        return send_file(file_path, max_age=86400, conditional=True)

    def _serve_drive_image_by_id(file_id: str, upload_dir: str, thumb_raw: str = ""):
        safe_fid = secure_filename(file_id)
        if not safe_fid:
            return jsonify({"error": "Invalid file id."}), 400
        drive_cache_dir = os.path.join(upload_dir, "_drive_cache")
        os.makedirs(drive_cache_dir, exist_ok=True)
        cached_raw = None
        for entry in os.listdir(drive_cache_dir):
            if entry.startswith(f"{safe_fid}__"):
                cached_raw = os.path.join(drive_cache_dir, entry)
                break
        if not cached_raw or not os.path.isfile(cached_raw):
            try:
                data, _mime, fname = download_drive_file(file_id)
            except Exception as exc:  # noqa: BLE001
                app.logger.warning("Drive image proxy failed for %s: %s", file_id, exc)
                return jsonify({"error": "Unable to load image from Drive."}), 404
            ext = os.path.splitext(secure_filename(fname))[1].lower() or ".jpg"
            cached_raw = os.path.join(drive_cache_dir, f"{safe_fid}__{ext.lstrip('.')}.{ext.lstrip('.')}")
            with open(cached_raw, "wb") as f:
                f.write(data)
        return _serve_local_or_thumb(cached_raw, thumb_raw, os.path.join(drive_cache_dir, "_thumbs"), safe_fid)

    @app.route("/api/drive-image/<file_id>", methods=["GET"])
    @login_required
    def serve_drive_image(file_id: str):
        _store_cfg, _db_path, upload_dir, _pdf_dir = _get_active_store()
        return _serve_drive_image_by_id(file_id, upload_dir, request.args.get("thumb", "").strip())

    @app.route("/uploads/<order_id>/<filename>", methods=["GET"])
    @login_required
    def serve_local_upload(order_id: str, filename: str):
        _store_cfg, _db_path, upload_dir, _pdf_dir = _get_active_store()
        safe_id = secure_filename(order_id)
        safe_name = secure_filename(filename)
        file_path = os.path.join(upload_dir, safe_id, safe_name)
        thumb_raw = request.args.get("thumb", "").strip()
        if not os.path.isfile(file_path):
            order = get_order_by_id(order_id, db_path=_db_path)
            if order:
                for media in order.get("media", []):
                    local_name = (media.get("local_temp_path") or "").replace("\\", "/").rsplit("/", 1)[-1]
                    if local_name == safe_name or (not local_name and media.get("drive_file_id")):
                        fid = media.get("drive_file_id")
                        if fid:
                            return _serve_drive_image_by_id(fid, upload_dir, thumb_raw)
                        if media.get("drive_view_link"):
                            return redirect(media["drive_view_link"])
            return jsonify({"error": "File not found."}), 404

        return _serve_local_or_thumb(
            file_path,
            thumb_raw,
            os.path.join(upload_dir, safe_id, "_thumbs"),
            safe_name,
        )

    @app.after_request
    def compress_response(response):
        if (
            response.status_code < 200
            or response.status_code >= 300
            or response.direct_passthrough
            or "Content-Encoding" in response.headers
        ):
            return response
        accept_encoding = request.headers.get("Accept-Encoding", "")
        if "gzip" not in accept_encoding.lower():
            return response
        mimetype = (response.mimetype or "").lower()
        if not (
            mimetype.startswith("text/")
            or mimetype in ("application/json", "application/javascript")
        ):
            return response
        data = response.get_data()
        if len(data) < 1024:
            return response
        compressed = gzip.compress(data, compresslevel=5)
        response.set_data(compressed)
        response.headers["Content-Encoding"] = "gzip"
        response.headers["Content-Length"] = str(len(compressed))
        vary = response.headers.get("Vary")
        if not vary:
            response.headers["Vary"] = "Accept-Encoding"
        elif "accept-encoding" not in vary.lower():
            response.headers["Vary"] = f"{vary}, Accept-Encoding"
        return response

    class _VercelRewriteMiddleware:
        """Restore original PATH_INFO when Vercel rewrites requests to /api/index."""

        def __init__(self, wsgi_app):
            self.wsgi_app = wsgi_app

        def __call__(self, environ, start_response):
            from urllib.parse import parse_qsl, urlencode

            path_info = environ.get("PATH_INFO", "")
            if path_info in ("/api/index", "/api/index.py"):
                raw_qs = environ.get("QUERY_STRING", "")
                pairs = parse_qsl(raw_qs, keep_blank_values=True)
                restored_path = None
                filtered_pairs = []
                for key, value in pairs:
                    if key == "__vercel_path" and restored_path is None:
                        restored_path = (value or "/").strip()
                    else:
                        filtered_pairs.append((key, value))
                if restored_path is not None and restored_path != "/$1":
                    if not restored_path.startswith("/"):
                        restored_path = "/" + restored_path
                    environ["PATH_INFO"] = restored_path
                    environ["QUERY_STRING"] = urlencode(filtered_pairs)
                else:
                    orig = (
                        environ.get("HTTP_X_VERCEL_ORIGINAL_URL")
                        or environ.get("HTTP_X_ORIGINAL_URL")
                        or environ.get("HTTP_X_REWRITE_URL")
                        or environ.get("HTTP_X_FORWARDED_URI")
                        or environ.get("REQUEST_URI")
                        or ""
                    )
                    if orig and not orig.startswith("/api/index"):
                        environ["PATH_INFO"] = orig.split("?", 1)[0] or "/"

            return self.wsgi_app(environ, start_response)

    if os.environ.get("VERCEL"):
        app.wsgi_app = _VercelRewriteMiddleware(app.wsgi_app)

    return app


app = create_app()


if __name__ == "__main__":
    host = os.environ.get("FLASK_HOST", "127.0.0.1")
    port = int(os.environ.get("FLASK_PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(host=host, port=port, debug=debug)
