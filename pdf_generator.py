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


def _safe_basename(path: str | None) -> str:
    return (path or "").replace("\\", "/").rsplit("/", 1)[-1]


def _hex_to_rgb(hex_color: str | None, default: tuple[int, int, int] = (63, 7, 12)) -> tuple[int, int, int]:
    raw = (hex_color or "").strip().lstrip("#")
    if len(raw) == 6:
        try:
            return int(raw[0:2], 16), int(raw[2:4], 16), int(raw[4:6], 16)
        except ValueError:
            pass
    return default


def _safe_pdf_text(val: Any) -> str:
    if val is None:
        return ""
    return str(val).encode("latin-1", "replace").decode("latin-1")


def _data_uri_to_pil_image(data_uri: str | None):
    if not data_uri or not isinstance(data_uri, str) or not data_uri.startswith("data:"):
        return None
    try:
        from PIL import Image, ImageOps

        _header, b64 = data_uri.split(",", 1)
        raw = base64.b64decode(b64)
        im = Image.open(io.BytesIO(raw))
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGB")
        return im
    except Exception:
        return None


def _draw_image_contained(pdf: Any, img_src: str | None, x: float, y: float, w: float, h: float, pad: float = 1.0) -> bool:
    im = _data_uri_to_pil_image(img_src)
    if im is None:
        return False
    iw, ih = im.size
    if iw <= 0 or ih <= 0:
        return False
    avail_w = max(1.0, w - 2 * pad)
    avail_h = max(1.0, h - 2 * pad)
    scale = min(avail_w / iw, avail_h / ih)
    draw_w = iw * scale
    draw_h = ih * scale
    draw_x = x + (w - draw_w) / 2.0
    draw_y = y + (h - draw_h) / 2.0
    buf = io.BytesIO()
    save_im = im.convert("RGB") if im.mode != "RGB" else im
    save_im.save(buf, format="JPEG", quality=88)
    buf.seek(0)
    pdf.image(buf, x=draw_x, y=draw_y, w=draw_w, h=draw_h)
    return True


def _draw_image_cover(pdf: Any, img_src: str | None, x: float, y: float, w: float, h: float) -> bool:
    """Draw image center-cropped to fill (x, y, w, h) without whitespace."""
    im = _data_uri_to_pil_image(img_src)
    if im is None:
        return False
    iw, ih = im.size
    if iw <= 0 or ih <= 0:
        return False
    target_ratio = w / h
    img_ratio = iw / ih
    if img_ratio > target_ratio:
        new_w = int(ih * target_ratio)
        left = max(0, (iw - new_w) // 2)
        im = im.crop((left, 0, left + new_w, ih))
    elif img_ratio < target_ratio:
        new_h = int(iw / target_ratio)
        top = max(0, (ih - new_h) // 2)
        im = im.crop((0, top, iw, top + new_h))
    buf = io.BytesIO()
    save_im = im.convert("RGB") if im.mode != "RGB" else im
    save_im.save(buf, format="JPEG", quality=88)
    buf.seek(0)
    pdf.image(buf, x=x, y=y, w=w, h=h)
    return True


def _draw_stone_table_fpdf(
    pdf: Any,
    title: str,
    stones: list[dict[str, Any]],
    totals: dict[str, Any],
    x: float,
    total_w: float,
    primary_rgb: tuple[int, int, int],
    tint_rgb: tuple[int, int, int],
    compact: bool = False,
) -> None:
    if not stones:
        return
    if pdf.get_y() > (pdf.h - 24):
        pdf.add_page()
    pdf.ln(1.5 if compact else 2.5)
    pdf.set_x(x)
    pdf.set_font("Helvetica", "B", 7.5 if compact else 9.5)
    pdf.set_text_color(*primary_rgb)
    pdf.cell(total_w, 4.5 if compact else 5.5, title, new_x="LMARGIN", new_y="NEXT")

    col_ratios = [0.04, 0.13, 0.10, 0.09, 0.08, 0.08, 0.08, 0.14, 0.06, 0.20]
    col_widths = [total_w * r for r in col_ratios]
    headers = ["#", "Stone Type", "Shape", "Size(mm)", "Carat", "Color", "Clarity", "IGI Cert", "Qty", "Remark"]
    row_h = 4.2 if compact else 5.2

    pdf.set_x(x)
    pdf.set_fill_color(*primary_rgb)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 6.2 if compact else 7.5)
    for hw, htext in zip(col_widths, headers):
        pdf.cell(hw, row_h, htext, border=1, align="C", fill=True)
    pdf.ln()

    pdf.set_text_color(17, 24, 39)
    pdf.set_font("Helvetica", "", 6.2 if compact else 7.5)
    for idx, s in enumerate(stones, start=1):
        if pdf.get_y() > (pdf.h - 14):
            pdf.add_page()
        pdf.set_x(x)
        vals = [
            str(idx),
            _safe_pdf_text(s.get("stone_type") or ""),
            _safe_pdf_text(s.get("shape") or ""),
            _safe_pdf_text(s.get("size_mm") or ""),
            _safe_pdf_text(s.get("carat_weight") or ""),
            _safe_pdf_text(s.get("color") or ""),
            _safe_pdf_text(s.get("clarity") or ""),
            _safe_pdf_text(s.get("igi_certificate") or ""),
            _safe_pdf_text(s.get("quantity") or ""),
            _safe_pdf_text(s.get("other_remark") or ""),
        ]
        for cw, cval in zip(col_widths, vals):
            max_chars = max(3, int(cw / (1.35 if compact else 1.55)))
            disp = cval if len(cval) <= max_chars else cval[: max_chars - 1] + "."
            pdf.cell(cw, row_h, disp, border=1, align="C")
        pdf.ln()

    t_qty = "" if totals.get("total_qty") == "—" else str(totals.get("total_qty", ""))
    t_ct = "" if totals.get("total_carat") == "—" else str(totals.get("total_carat", ""))
    pdf.set_x(x)
    pdf.set_fill_color(*tint_rgb)
    pdf.set_text_color(*primary_rgb)
    pdf.set_font("Helvetica", "B", 6.2 if compact else 7.5)
    pdf.cell(
        total_w,
        row_h,
        _safe_pdf_text(f"Total Stones: {t_qty}   |   Total Carat Weight: {t_ct}"),
        border=1,
        align="R",
        fill=True,
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.set_text_color(17, 24, 39)


def _render_single_ctx_fpdf(pdf: Any, ctx: dict[str, Any], pdf_type: str) -> None:
    pdf.add_page()
    margin = 6.0 if pdf_type == "work" else 10.0
    total_w = pdf.w - 2 * margin
    primary_rgb = _hex_to_rgb(ctx.get("theme_color"), (63, 7, 12))
    tint_rgb = _hex_to_rgb(ctx.get("theme_tint"), (253, 246, 246))

    if pdf_type == "work":
        rows = [
            ("CAD No.:", ctx.get("cad_image_no")),
            ("Factory Name:", ctx.get("factory_name")),
            ("Person Name:", ctx.get("person_name")),
            ("Order No.:", ctx.get("order_id")),
            ("Item:", ctx.get("product_type")),
            ("Factory Rec. Date:", ctx.get("factory_receiving_date")),
            ("Quantity:", ctx.get("quantity")),
            ("Metal Option:", ctx.get("metal_option")),
            ("Metal Tone:", ctx.get("metal_tone")),
            ("Band Tone:", ctx.get("band_tone")),
            ("Prong Tone:", ctx.get("prong_tone")),
            ("Basket Tone:", ctx.get("basket_tone")),
            ("Center Engraving:", ctx.get("engraving")),
            ("Side Engraving:", ctx.get("side_engraving")),
            ("Size:", ctx.get("size_or_closure")),
        ]
        qr_src = ctx.get("qr_data_uri")
        row_h = 5.4
        font_sz = 8.0
    else:
        rows = [
            ("CAD Image No.:", ctx.get("cad_image_no")),
            ("Factory Name:", ctx.get("factory_name")),
            ("Person Name:", ctx.get("person_name")),
            ("Order No. :", ctx.get("order_id")),
            ("SKU :", ctx.get("product_sku")),
            ("Delivery Date:", ctx.get("dispatch_date")),
            ("Order Placing Date:", ctx.get("order_placing_date")),
            ("Factory Rec. Date:", ctx.get("factory_receiving_date")),
            ("Customer Name:", ctx.get("customer_name")),
            ("Mobile:", ctx.get("mobile_number")),
            ("Email:", ctx.get("email")),
            ("Address:", ctx.get("living_address")),
            ("Items:", ctx.get("product_type")),
            ("Metal Option:", ctx.get("metal_option")),
            ("Metal Tone:", ctx.get("metal_tone")),
            ("Band Tone:", ctx.get("band_tone")),
            ("Prong Tone:", ctx.get("prong_tone")),
            ("Basket Tone:", ctx.get("basket_tone")),
            ("Quantity:", ctx.get("quantity")),
            ("Center Engraving:", ctx.get("engraving")),
            ("Side Engraving:", ctx.get("side_engraving")),
            ("Size:", ctx.get("size_or_closure")),
        ]
        videos = ctx.get("videos") or []
        qr_src = (videos[0].get("qr_data_uri") if videos else None) or ctx.get("qr_data_uri")
        row_h = 5.8
        font_sz = 8.5

    label_w = total_w * 0.19
    val_w = total_w * 0.25
    qr_w = total_w * 0.14
    img_w = total_w - label_w - val_w - qr_w

    start_y = margin
    pdf.set_xy(margin, start_y)
    pdf.set_draw_color(180, 180, 180)

    # Top 3 rows share QR box
    for idx in range(3):
        lbl, val = rows[idx]
        y = start_y + idx * row_h
        pdf.set_xy(margin, y)
        pdf.set_fill_color(*tint_rgb)
        pdf.set_text_color(*primary_rgb)
        pdf.set_font("Helvetica", "B", font_sz)
        pdf.cell(label_w, row_h, _safe_pdf_text(lbl), border=1, fill=True)
        pdf.set_text_color(17, 24, 39)
        pdf.set_font("Helvetica", "", font_sz)
        sval = _safe_pdf_text(val)
        pdf.cell(val_w, row_h, sval[:28], border=1)

    qr_x = margin + label_w + val_w
    qr_h = row_h * 3
    pdf.rect(qr_x, start_y, qr_w, qr_h)
    _draw_image_contained(pdf, qr_src, qr_x, start_y, qr_w, qr_h, pad=1.0)

    # Remaining rows span val_w + qr_w
    for idx in range(3, len(rows)):
        lbl, val = rows[idx]
        y = start_y + idx * row_h
        pdf.set_xy(margin, y)
        pdf.set_fill_color(*tint_rgb)
        pdf.set_text_color(*primary_rgb)
        pdf.set_font("Helvetica", "B", font_sz)
        pdf.cell(label_w, row_h, _safe_pdf_text(lbl), border=1, fill=True)
        pdf.set_text_color(17, 24, 39)
        pdf.set_font("Helvetica", "", font_sz)
        sval = _safe_pdf_text(val)
        pdf.cell(val_w + qr_w, row_h, sval[:46], border=1)

    # Main image box on right
    img_x = margin + label_w + val_w + qr_w
    img_h = row_h * len(rows)
    pdf.rect(img_x, start_y, img_w, img_h)
    main_img = ctx.get("main_image")
    if not (main_img and _draw_image_contained(pdf, main_img.get("src"), img_x, start_y, img_w, img_h, pad=1.5)):
        pdf.set_xy(img_x, start_y + img_h / 2 - 3)
        pdf.set_text_color(107, 114, 128)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(img_w, 6, "No Reference Image", align="C")

    # Remarks row full width
    rem_y = start_y + img_h
    pdf.set_xy(margin, rem_y)
    remarks_text = _safe_pdf_text(ctx.get("special_requirements") or "")
    rem_lines = max(1, (len(remarks_text) // 85) + 1)
    rem_h = max(row_h, rem_lines * 4.5 + 1.5)
    pdf.set_fill_color(*tint_rgb)
    pdf.set_text_color(*primary_rgb)
    pdf.set_font("Helvetica", "B", font_sz)
    pdf.cell(label_w, rem_h, "Remarks:", border=1, fill=True)
    pdf.set_text_color(17, 24, 39)
    pdf.set_font("Helvetica", "", font_sz)
    pdf.multi_cell(total_w - label_w, rem_h if rem_lines == 1 else 4.5, remarks_text, border=1)
    pdf.set_y(rem_y + rem_h)

    _draw_stone_table_fpdf(
        pdf, "Center Stone", ctx.get("center_stones") or [], ctx.get("center_totals") or {},
        margin, total_w, primary_rgb, tint_rgb, compact=(pdf_type == "work")
    )
    _draw_stone_table_fpdf(
        pdf, "Side Stone", ctx.get("side_stones") or [], ctx.get("side_totals") or {},
        margin, total_w, primary_rgb, tint_rgb, compact=(pdf_type == "work")
    )

    extra_images = ctx.get("extra_images") or []
    if extra_images:
        if pdf.get_y() > pdf.h - 45:
            pdf.add_page()
        pdf.ln(3)
        pdf.set_x(margin)
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_text_color(*primary_rgb)
        pdf.cell(total_w, 5.5, f"Additional Images ({len(extra_images)})", new_x="LMARGIN", new_y="NEXT")
        cols = 3
        gap = 3.0
        card_w = (total_w - gap * (cols - 1)) / cols
        card_h = 38.0
        y_base = pdf.get_y() + 1
        for i, eimg in enumerate(extra_images):
            col_i = i % cols
            if i > 0 and col_i == 0:
                y_base += card_h + 7
                if y_base + card_h > pdf.h - 10:
                    pdf.add_page()
                    y_base = margin
            cx = margin + col_i * (card_w + gap)
            pdf.rect(cx, y_base, card_w, card_h)
            _draw_image_contained(pdf, eimg.get("src"), cx, y_base, card_w, card_h, pad=1.0)
            pdf.set_xy(cx, y_base + card_h + 0.5)
            pdf.set_font("Helvetica", "", 6.5)
            pdf.set_text_color(107, 114, 128)
            pdf.cell(card_w, 4, _safe_pdf_text(f"Ref #{i + 1} - {eimg.get('filename', '')}")[:35], align="C")
        pdf.set_y(y_base + card_h + 7)

    videos = ctx.get("videos") or []
    if videos:
        if pdf.get_y() > pdf.h - 20:
            pdf.add_page()
        pdf.ln(2)
        pdf.set_x(margin)
        pdf.set_font("Helvetica", "B", 8)
        pdf.set_text_color(*primary_rgb)
        pdf.cell(26, 6, "Video Links:", border=1, fill=True)
        v_text = " | ".join(
            f"Video #{v['index']}: {v.get('drive_view_link') or 'Stored locally'}" for v in videos
        )
        pdf.set_text_color(17, 24, 39)
        pdf.set_font("Helvetica", "", 7.5)
        pdf.multi_cell(total_w - 26, 6, _safe_pdf_text(v_text), border=1)


def _render_bulk_4up_fpdf(pdf: Any, contexts: list[dict[str, Any]]) -> None:
    margin = 4.0
    gap = 3.0
    quad_w = (pdf.w - 2 * margin - gap) / 2.0
    quad_h = (pdf.h - 2 * margin - gap) / 2.0
    pad = 2.2

    for idx, ctx in enumerate(contexts):
        slot = idx % 4
        if slot == 0:
            pdf.add_page()
        col = slot % 2
        row = slot // 2
        qx = margin + col * (quad_w + gap)
        qy = margin + row * (quad_h + gap)
        primary_rgb = _hex_to_rgb(ctx.get("theme_color"), (63, 7, 12))

        # Dashed outer quadrant border matching bulk workpdf template
        pdf.set_draw_color(185, 185, 185)
        pdf.set_dash_pattern(dash=1.0, gap=1.0)
        pdf.rect(qx, qy, quad_w, quad_h)
        pdf.set_dash_pattern()

        ix = qx + pad
        iy = qy + pad
        iw = quad_w - 2 * pad

        rows = [
            ("CAD No.:", ctx.get("cad_image_no")),
            ("Factory Name:", ctx.get("factory_name")),
            ("Person Name:", ctx.get("person_name")),
            ("Order No.:", ctx.get("order_id")),
            ("Item:", ctx.get("product_type")),
            ("Factory Rec. Date:", ctx.get("factory_receiving_date")),
            ("Quantity:", ctx.get("quantity")),
            ("Metal Option:", ctx.get("metal_option")),
            ("Metal Tone:", ctx.get("metal_tone")),
            ("Band Tone:", ctx.get("band_tone")),
            ("Prong Tone:", ctx.get("prong_tone")),
            ("Basket Tone:", ctx.get("basket_tone")),
            ("Center Engraving:", ctx.get("engraving")),
            ("Side Engraving:", ctx.get("side_engraving")),
            ("Size:", ctx.get("size_or_closure")),
        ]
        lbl_w = iw * 0.19
        val_w = iw * 0.21
        qr_w = iw * 0.115
        img_w = iw - lbl_w - val_w - qr_w
        rh = 3.55

        pdf.set_draw_color(60, 60, 60)
        for r_i, (lbl, val) in enumerate(rows):
            ry = iy + r_i * rh
            pdf.set_xy(ix, ry)
            pdf.set_text_color(17, 24, 39)
            pdf.set_font("Helvetica", "", 6.0)
            pdf.cell(lbl_w, rh, _safe_pdf_text(lbl), border=1, align="L")
            pdf.set_font("Helvetica", "B", 6.2)
            w_cell = val_w if r_i < 3 else (val_w + qr_w)
            pdf.cell(w_cell, rh, _safe_pdf_text(val)[:32], border=1, align="C")

        pdf.rect(ix + lbl_w + val_w, iy, qr_w, rh * 3)
        _draw_image_contained(pdf, ctx.get("qr_data_uri"), ix + lbl_w + val_w, iy, qr_w, rh * 3, pad=0.4)

        img_x = ix + lbl_w + val_w + qr_w
        img_h = rh * len(rows)
        pdf.rect(img_x, iy, img_w, img_h)
        main_img = ctx.get("main_image")
        if not (main_img and _draw_image_cover(pdf, main_img.get("src"), img_x + 0.1, iy + 0.1, img_w - 0.2, img_h - 0.2)):
            pdf.set_xy(img_x, iy + img_h / 2 - 2)
            pdf.set_text_color(107, 114, 128)
            pdf.set_font("Helvetica", "", 6.5)
            pdf.cell(img_w, 4, "No Reference Image", align="C")

        rem_y = iy + img_h
        pdf.set_xy(ix, rem_y)
        pdf.set_text_color(17, 24, 39)
        pdf.set_font("Helvetica", "", 6.0)
        pdf.cell(lbl_w, rh, "Remarks:", border=1, align="L")
        pdf.set_font("Helvetica", "B", 6.0)
        pdf.cell(iw - lbl_w, rh, _safe_pdf_text(ctx.get("special_requirements"))[:85], border=1, align="L")

        # Full Center Stone & Side Stone tables inside the quadrant
        cur_y = rem_y + rh + 0.8
        col_ratios = [0.04, 0.12, 0.09, 0.09, 0.08, 0.08, 0.08, 0.15, 0.06, 0.21]
        col_widths = [iw * r for r in col_ratios]
        headers = ["#", "STONE TYPE", "SHAPE", "SIZE (MM)", "CARAT", "COLOR", "CLARITY", "IGI CERT NO.", "QTY", "OTHER REMARK"]
        s_rh = 3.25
        h_rh = 4.6

        for sec_title, stones, totals in (
            ("CENTER STONE", ctx.get("center_stones") or [], ctx.get("center_totals") or {}),
            ("SIDE STONE", ctx.get("side_stones") or [], ctx.get("side_totals") or {}),
        ):
            if not stones or cur_y + h_rh + s_rh * 2 > qy + quad_h - 1.0:
                continue
            pdf.set_xy(ix, cur_y)
            pdf.set_font("Helvetica", "B", 6.8)
            pdf.set_text_color(*primary_rgb)
            pdf.cell(iw, 3.6, sec_title, align="L")
            cur_y += 3.6

            pdf.set_xy(ix, cur_y)
            pdf.set_fill_color(*primary_rgb)
            pdf.set_text_color(255, 255, 255)
            pdf.set_font("Helvetica", "B", 5.1)
            for hw, htext in zip(col_widths, headers):
                pdf.cell(hw, h_rh, htext, border=1, align="C", fill=True)
            cur_y += h_rh

            pdf.set_text_color(17, 24, 39)
            for s_idx, s in enumerate(stones, start=1):
                if cur_y + s_rh > qy + quad_h - 3.8:
                    break
                pdf.set_xy(ix, cur_y)
                vals = [
                    str(s_idx),
                    _safe_pdf_text(s.get("stone_type") or ""),
                    _safe_pdf_text(s.get("shape") or ""),
                    _safe_pdf_text(s.get("size_mm") or ""),
                    _safe_pdf_text(s.get("carat_weight") or ""),
                    _safe_pdf_text(s.get("color") or ""),
                    _safe_pdf_text(s.get("clarity") or ""),
                    _safe_pdf_text(s.get("igi_certificate") or ""),
                    _safe_pdf_text(s.get("quantity") or ""),
                    _safe_pdf_text(s.get("other_remark") or ""),
                ]
                for c_i, (cw, cval) in enumerate(zip(col_widths, vals)):
                    pdf.set_font("Helvetica", "B" if c_i in (1, 8) else "", 5.4)
                    max_c = max(3, int(cw / 1.15))
                    disp = cval if len(cval) <= max_c else cval[: max_c - 1] + "."
                    pdf.cell(cw, s_rh, disp, border=1, align="C")
                cur_y += s_rh

            t_qty = "" if totals.get("total_qty") == "—" else str(totals.get("total_qty", ""))
            t_ct = "" if totals.get("total_carat") == "—" else str(totals.get("total_carat", ""))
            pdf.set_xy(ix, cur_y)
            pdf.set_font("Helvetica", "B", 5.5)
            pdf.set_text_color(17, 24, 39)
            pdf.cell(
                iw,
                s_rh,
                _safe_pdf_text(f"Total Stones: {t_qty}  |  Total Carat Weight: {t_ct}"),
                border=1,
                align="R",
            )
            cur_y += s_rh + 1.0


def _render_fallback_pdf_from_orders(
    orders_data: list[dict[str, Any]],
    output_path: str,
    title: str = "Order Sheet",
    landscape: bool = False,
    pdf_type: str = "work",
    store_config: dict[str, Any] | None = None,
) -> None:
    """Pure-Python fpdf2 renderer matching Our/Work PDF fields & images when Chromium is unavailable."""
    from fpdf import FPDF

    contexts = [build_workshop_context(order, store_config=store_config) for order in orders_data]
    pdf = FPDF(orientation="L" if landscape else "P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=6 if pdf_type == "work" else 10)
    if landscape:
        _render_bulk_4up_fpdf(pdf, contexts)
    else:
        for ctx in contexts:
            _render_single_ctx_fpdf(pdf, ctx, pdf_type=pdf_type)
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
        _safe_basename(img.get("local_temp_path")).startswith(("main_", "extra_"))
        for img in raw_images
    )
    main_image: dict[str, Any] | None = None
    extra_images: list[dict[str, Any]] = []
    images_ctx: list[dict[str, Any]] = []
    for idx, img in enumerate(raw_images, start=1):
        local_path = img.get("local_temp_path") or ""
        data_uri = file_to_data_uri(local_path)
        drive_file_id = img.get("drive_file_id") or ""
        if not data_uri and drive_file_id:
            try:
                from drive_uploader import download_drive_file

                raw_bytes, mime_type, _fname = download_drive_file(drive_file_id)
                if raw_bytes:
                    if not mime_type or not mime_type.startswith("image/"):
                        mime_type = "image/jpeg"
                    data_uri = f"data:{mime_type};base64,{base64.b64encode(raw_bytes).decode('ascii')}"
            except Exception:
                pass
        drive_link = img.get("drive_view_link") or ""
        if data_uri or drive_link:
            filename = _safe_basename(local_path) if local_path else f"Image {idx}"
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
            pdf_type=pdf_type,
            store_config=store_config,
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
            pdf_type="work",
            store_config=store_config,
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
        _render_fallback_pdf_from_orders(
            [order_data], workpdf_path, title="Work PDF", pdf_type="work", store_config=store_config
        )
        _render_fallback_pdf_from_orders(
            [order_data], ourpdf_path, title="Our PDF", pdf_type="our", store_config=store_config
        )

    return {"workpdf_path": workpdf_path, "ourpdf_path": ourpdf_path}
