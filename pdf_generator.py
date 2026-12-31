"""Workshop / Karigar PDF generator using Jinja2, QRCode, and Playwright."""

from __future__ import annotations

import base64
import io
import mimetypes
import os
import re
from typing import Any

import qrcode
from jinja2 import Environment, FileSystemLoader, select_autoescape

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None  # type: ignore


def _render_fallback_pdf_from_orders(
    orders_data: list[dict[str, Any]],
    output_path: str,
    title: str = "Order Sheet",
    landscape: bool = False,
) -> None:
    """Pure-Python fpdf2 fallback when headless Chromium is unavailable (e.g. Vercel)."""
    from fpdf import FPDF

    pdf = FPDF(orientation="L" if landscape else "P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=10)
    for order in orders_data:
        pdf.add_page()
        pdf.set_font("Helvetica", "B", 14)
        pdf.cell(0, 8, f"{title} - {order.get('order_id', '')}", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", "", 10)
        item = order.get("item") or order
        fields = [
            ("Customer", order.get("customer_name")),
            ("CAD No.", item.get("cad_image_no")),
            ("Factory", order.get("factory_name")),
            ("Person", order.get("person_name")),
            ("Product", item.get("product_type")),
            ("SKU", item.get("product_sku")),
            ("Quantity", item.get("quantity")),
            ("Metal", f"{item.get('metal_option', '')} ({item.get('metal_tone', '')})"),
            ("Size", item.get("size_or_closure")),
            ("Engraving", item.get("engraving")),
            ("Side Engraving", item.get("side_engraving")),
            ("Dispatch Date", order.get("dispatch_date")),
            ("Remarks", item.get("special_requirements")),
        ]
        for label, val in fields:
            if val is not None and str(val).strip():
                safe_val = str(val).encode("latin-1", "replace").decode("latin-1")
                pdf.cell(40, 6, f"{label}:", border=1)
                pdf.cell(0, 6, safe_val, border=1, new_x="LMARGIN", new_y="NEXT")
    pdf.output(output_path)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates")
DEFAULT_PDF_DIR = os.path.join(BASE_DIR, "generated_pdfs")


def make_qr_data_uri(url: str, fill_color: str = "#3F070C") -> str:
    """Generate a crisp PNG data URI QR code for a video or reference URL."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=6,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color=fill_color, back_color="#FFFFFF")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def file_to_data_uri(file_path: str) -> str | None:
    """Read a local image file and encode it as an inline data URI for PDF rendering."""
    if not file_path or not os.path.isfile(file_path):
        return None
    mime_type, _ = mimetypes.guess_type(file_path)
    if not mime_type:
        mime_type = "image/jpeg"
    with open(file_path, "rb") as fh:
        encoded = base64.b64encode(fh.read()).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


def _compute_stone_totals(stones: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute total stone count and total carat weight for a stone list."""
    total_qty = 0
    has_any_qty = False
    total_carat = 0.0
    for stone in stones:
        qty_raw = str(stone.get("quantity") or "").strip()
        qty_match = re.search(r"\d+", qty_raw)
        if qty_match:
            has_any_qty = True
            total_qty += max(0, int(qty_match.group(0)))

        carat_raw = str(stone.get("carat_weight") or "").strip()
        carat_match = re.search(r"\d+(?:\.\d+)?", carat_raw)
        if carat_match:
            total_carat += float(carat_match.group(0))

    if total_carat > 0:
        carat_str = f"{total_carat:.3f}".rstrip("0").rstrip(".") + " ct"
    else:
        carat_str = "—"

    return {
        "total_qty": total_qty if has_any_qty else "—",
        "total_carat": carat_str,
    }


def build_workshop_context(
    workshop_order: dict[str, Any],
    store_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build sanitized template context strictly free of customer PII."""
    effective_store = store_config or {}
    brand_name = str(effective_store.get("name") or "Dad Of Diamond")
    theme_color = str(effective_store.get("pdf_primary") or "#3F070C")
    theme_tint = str(effective_store.get("pdf_tint") or "#fdf6f6")
    item = workshop_order.get("item") or {}
    raw_images = workshop_order.get("images", [])
    has_explicit_slots = any(
        os.path.basename(img.get("local_temp_path") or "").startswith(("main_", "extra_"))
        for img in raw_images
    )
    main_image: dict[str, Any] | None = None
    extra_images: list[dict[str, Any]] = []
    images_ctx: list[dict[str, Any]] = []
    for idx, img in enumerate(raw_images, start=1):
        local_path = img.get("local_temp_path") or ""
        data_uri = file_to_data_uri(local_path)
        drive_link = img.get("drive_view_link") or ""
        if data_uri or drive_link:
            filename = os.path.basename(local_path) if local_path else f"Image {idx}"
            item_ctx = {
                "index": idx,
                "filename": filename,
                "src": data_uri or drive_link,
                "drive_view_link": drive_link,
            }
            images_ctx.append(item_ctx)
            if has_explicit_slots:
                if filename.startswith("main_") and main_image is None:
                    main_image = item_ctx
                else:
                    extra_images.append(item_ctx)

    if not has_explicit_slots:
        main_image = images_ctx[0] if images_ctx else None
        extra_images = images_ctx[1:]

    videos_ctx: list[dict[str, Any]] = []
    for idx, vid in enumerate(workshop_order.get("videos", []), start=1):
        local_path = vid.get("local_temp_path") or ""
        drive_link = vid.get("drive_view_link") or ""
        qr_target = drive_link or (f"file:///{local_path.replace(os.sep, '/')}" if local_path else "")
        videos_ctx.append(
            {
                "index": idx,
                "filename": os.path.basename(local_path) if local_path else f"Video {idx}",
                "drive_view_link": drive_link,
                "is_drive_link": bool(drive_link),
                "qr_data_uri": make_qr_data_uri(qr_target, fill_color=theme_color) if qr_target else None,
            }
        )

    stones = item.get("stone_details") or []
    center_stones = [
        s for s in stones if (s.get("stone_category") or "Center Stone") != "Side Stone"
    ]
    side_stones = [s for s in stones if s.get("stone_category") == "Side Stone"]
    igi_certificates = [
        str(s.get("igi_certificate") or "").strip()
        for s in stones
        if str(s.get("igi_certificate") or "").strip()
    ]

    drive_folder_link = str(workshop_order.get("drive_folder_link") or "").strip()
    fallback_drive_link = next(
        (v["drive_view_link"] for v in videos_ctx if v.get("drive_view_link")),
        next((im["drive_view_link"] for im in images_ctx if im.get("drive_view_link")), ""),
    )
    qr_folder_target = drive_folder_link or fallback_drive_link

    return {
        "brand_name": brand_name,
        "theme_color": theme_color,
        "theme_tint": theme_tint,
        "drive_folder_link": drive_folder_link,
        "qr_target_url": qr_folder_target,
        "qr_data_uri": make_qr_data_uri(qr_folder_target, fill_color=theme_color) if qr_folder_target else None,
        "order_id": workshop_order.get("order_id", ""),
        "product_sku": workshop_order.get("product_sku", "") or item.get("product_sku", ""),
        "customer_name": workshop_order.get("customer_name", ""),
        "mobile_number": workshop_order.get("mobile_number") or "",
        "email": workshop_order.get("email") or "",
        "living_address": workshop_order.get("living_address") or "",
        "dispatch_date": workshop_order.get("dispatch_date", ""),
        "order_placing_date": workshop_order.get("order_placing_date", "") or "",
        "factory_receiving_date": workshop_order.get("factory_receiving_date", "") or "",
        "factory_name": workshop_order.get("factory_name") or "",
        "person_name": workshop_order.get("person_name") or "",
        "product_type": item.get("product_type", ""),
        "quantity": item.get("quantity", 1),
        "metal_option": item.get("metal_option", ""),
        "metal_tone": item.get("metal_tone", ""),
        "band_tone": item.get("band_tone") or "",
        "prong_tone": item.get("prong_tone") or "",
        "basket_tone": item.get("basket_tone") or "",
        "cad_image_no": item.get("cad_image_no") or "",
        "size_or_closure": item.get("size_or_closure", ""),
        "engraving": item.get("engraving") or "",
        "side_engraving": item.get("side_engraving") or "",
        "special_requirements": item.get("special_requirements") or "",
        "stones": stones,
        "center_stones": center_stones,
        "side_stones": side_stones,
        "center_totals": _compute_stone_totals(center_stones),
        "side_totals": _compute_stone_totals(side_stones),
        "igi_certificates": igi_certificates,
        "images": images_ctx,
        "main_image": main_image,
        "extra_images": extra_images,
        "videos": videos_ctx,
    }


def render_workshop_html(
    workshop_order: dict[str, Any],
    pdf_type: str = "our",
    store_config: dict[str, Any] | None = None,
) -> str:
    """Render either the full 'our' PDF HTML or the workshop-only 'work' PDF HTML."""
    env = Environment(
        loader=FileSystemLoader(TEMPLATES_DIR),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template_name = "workpdf_template.html" if pdf_type == "work" else "pdf_template.html"
    template = env.get_template(template_name)
    context = build_workshop_context(workshop_order, store_config=store_config)
    if pdf_type == "work":
        context["orders"] = [context]
        context["is_bulk"] = False
    return template.render(**context)


def render_bulk_workpdf_html(
    orders_list: list[dict[str, Any]],
    store_config: dict[str, Any] | None = None,
) -> str:
    """Render multiple workshop orders in a 2x2 quarter-page grid (4 orders per A4 page)."""
    env = Environment(
        loader=FileSystemLoader(TEMPLATES_DIR),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("workpdf_template.html")
    contexts = [build_workshop_context(o, store_config=store_config) for o in orders_list]
    pages = [contexts[i : i + 4] for i in range(0, len(contexts), 4)]
    base_ctx = contexts[0] if contexts else build_workshop_context({}, store_config=store_config)
    return template.render(
        brand_name=base_ctx["brand_name"],
        theme_color=base_ctx["theme_color"],
        theme_tint=base_ctx["theme_tint"],
        is_bulk=True,
        pages=pages,
        orders=contexts,
    )


def render_workpdf_html(
    workshop_order: dict[str, Any],
    store_config: dict[str, Any] | None = None,
) -> str:
    """Render the workshop-only 'workpdf' HTML string."""
    return render_workshop_html(workshop_order, pdf_type="work", store_config=store_config)


def render_ourpdf_html(
    full_order: dict[str, Any],
    store_config: dict[str, Any] | None = None,
) -> str:
    """Render the full internal 'ourpdf' HTML string with every entered detail."""
    return render_workshop_html(full_order, pdf_type="our", store_config=store_config)


def _launch_chromium(playwright: Any):
    """Launch headless Chromium using Playwright's browser or system Chrome/Edge on Windows."""
    last_error: Exception | None = None
    for launch_kwargs in (
        {"headless": True},
        {"headless": True, "channel": "chrome"},
        {"headless": True, "channel": "msedge"},
    ):
        try:
            return playwright.chromium.launch(**launch_kwargs)
        except Exception as exc:  # noqa: BLE001
            last_error = exc
    raise RuntimeError(
        "Unable to launch a Chromium/Chrome/Edge browser for PDF generation. "
        "Run 'playwright install chromium' or ensure Chrome/Edge is installed."
    ) from last_error


def get_pdf_filename(order_id: str, pdf_type: str = "work") -> str:
    """Return the canonical PDF filename for 'work' or 'our' PDF."""
    safe_order_id = "".join(c for c in order_id if c.isalnum() or c in ("-", "_"))
    suffix = "workpdf" if pdf_type == "work" else "ourpdf"
    return f"{safe_order_id}_{suffix}.pdf"


def generate_order_pdf(
    workshop_order: dict[str, Any],
    output_dir: str | None = None,
    pdf_type: str = "work",
    store_config: dict[str, Any] | None = None,
) -> str:
    """Render order to an A4 PDF file ('work' or 'our') in output_dir and return the file path."""
    target_dir = output_dir or os.environ.get("DOD_PDF_DIR", DEFAULT_PDF_DIR)
    os.makedirs(target_dir, exist_ok=True)
    pdf_path = os.path.join(target_dir, get_pdf_filename(workshop_order["order_id"], pdf_type=pdf_type))

    html_content = render_workshop_html(workshop_order, pdf_type=pdf_type, store_config=store_config)

    margin = (
        {"top": "6mm", "right": "6mm", "bottom": "6mm", "left": "6mm"}
        if pdf_type == "work"
        else {"top": "12mm", "right": "12mm", "bottom": "12mm", "left": "12mm"}
    )

    try:
        if sync_playwright is None:
            raise RuntimeError("Playwright unavailable")
        with sync_playwright() as p:
            browser = _launch_chromium(p)
            try:
                page = browser.new_page()
                page.set_content(html_content, wait_until="load")
                page.pdf(
                    path=pdf_path,
                    format="A4",
                    print_background=True,
                    margin=margin,
                )
            finally:
                browser.close()
    except Exception:
        _render_fallback_pdf_from_orders(
            [workshop_order],
            pdf_path,
            title="Our PDF" if pdf_type == "our" else "Work PDF",
        )

    return pdf_path


def generate_bulk_workpdf(
    orders_list: list[dict[str, Any]],
    output_path: str,
    store_config: dict[str, Any] | None = None,
) -> str:
    """Render multiple orders consecutively into a single half-A4-per-order Work PDF."""
    parent = os.path.dirname(output_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    html_content = render_bulk_workpdf_html(orders_list, store_config=store_config)

    try:
        if sync_playwright is None:
            raise RuntimeError("Playwright unavailable")
        with sync_playwright() as p:
            browser = _launch_chromium(p)
            try:
                page = browser.new_page()
                page.set_content(html_content, wait_until="load")
                page.pdf(
                    path=output_path,
                    format="A4",
                    landscape=True,
                    print_background=True,
                    margin={"top": "4mm", "right": "4mm", "bottom": "4mm", "left": "4mm"},
                )
            finally:
                browser.close()
    except Exception:
        _render_fallback_pdf_from_orders(
            orders_list,
            output_path,
            title="Bulk Work PDF",
            landscape=True,
        )

    return output_path


def generate_both_order_pdfs(
    order_data: dict[str, Any],
    output_dir: str | None = None,
    store_config: dict[str, Any] | None = None,
) -> dict[str, str]:
    """Generate both workpdf and ourpdf for an order in one browser session."""
    target_dir = output_dir or os.environ.get("DOD_PDF_DIR", DEFAULT_PDF_DIR)
    os.makedirs(target_dir, exist_ok=True)

    workpdf_path = os.path.join(target_dir, get_pdf_filename(order_data["order_id"], pdf_type="work"))
    ourpdf_path = os.path.join(target_dir, get_pdf_filename(order_data["order_id"], pdf_type="our"))

    work_html = render_workpdf_html(order_data, store_config=store_config)
    our_html = render_ourpdf_html(order_data, store_config=store_config)

    try:
        if sync_playwright is None:
            raise RuntimeError("Playwright unavailable")
        with sync_playwright() as p:
            browser = _launch_chromium(p)
            try:
                page = browser.new_page()
                page.set_content(work_html, wait_until="load")
                page.pdf(
                    path=workpdf_path,
                    format="A4",
                    print_background=True,
                    margin={"top": "6mm", "right": "6mm", "bottom": "6mm", "left": "6mm"},
                )
                page.set_content(our_html, wait_until="load")
                page.pdf(
                    path=ourpdf_path,
                    format="A4",
                    print_background=True,
                    margin={"top": "12mm", "right": "12mm", "bottom": "12mm", "left": "12mm"},
                )
            finally:
                browser.close()
    except Exception:
        _render_fallback_pdf_from_orders([order_data], workpdf_path, title="Work PDF")
        _render_fallback_pdf_from_orders([order_data], ourpdf_path, title="Our PDF")

    return {"workpdf_path": workpdf_path, "ourpdf_path": ourpdf_path}
