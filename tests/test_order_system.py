"""Comprehensive test suite for Dad Of Diamond Order & Workshop Sheet System."""

from __future__ import annotations

import io
import json
import os
import sqlite3
from unittest.mock import MagicMock

import pytest
from PIL import Image

from app import create_app
from backup_db import create_local_backup
from database import (
    delete_order,
    get_order_by_id,
    get_workshop_order_by_id,
    init_db,
    list_all_orders,
    order_exists,
    save_order,
)
from drive_uploader import upload_order_media
from pdf_generator import render_ourpdf_html, render_workpdf_html, render_workshop_html


def _make_png_bytes(color: tuple[int, int, int] = (63, 7, 12)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (320, 240), color=color)
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture()
def app_client(tmp_path, monkeypatch):
    monkeypatch.setattr("app.get_drive_status", lambda: {"configured": False, "mode": "local_only"})
    db_path = str(tmp_path / "test_orders.db")
    upload_dir = str(tmp_path / "uploads")
    pdf_dir = str(tmp_path / "generated_pdfs")
    app = create_app(
        {
            "TESTING": True,
            "DB_PATH": db_path,
            "UPLOAD_DIR": upload_dir,
            "PDF_DIR": pdf_dir,
            "MAX_VIDEO_SIZE_MB": 5,
        }
    )
    with app.test_client() as client:
        with client.session_transaction() as sess:
            sess["user_id"] = 1
            sess["username"] = "admin"
            sess["role"] = "admin"
        yield client, app, db_path, pdf_dir


def test_database_crud_and_pii_boundary(tmp_path):
    db_path = str(tmp_path / "orders.db")
    init_db(db_path)

    save_order(
        order_data={
            "order_id": "DOD1001",
            "customer_name": "Ananya Sharma",
            "mobile_number": None,  # Missing optional mobile number
            "email": "ananya@example.com",
            "living_address": "42 Marine Drive, Mumbai",
            "dispatch_date": "2026-12-10",
        },
        item_data={
            "product_type": "Ring",
            "product_sku": "DOD-SOL-01",
            "quantity": 1,
            "metal_option": "18K Solid Gold",
            "metal_tone": "Yellow",
            "size_or_closure": "US 6.25",
            "engraving": "A ♥ R & Forever <3",
            "special_requirements": "Hidden halo with cathedral prongs",
            "stone_details": [
                {
                    "stone_type": "Lab Diamond",
                    "shape": "Oval",
                    "size_mm": "9.5 x 6.8",
                    "carat_weight": "2.20 ct",
                    "color": "E",
                }
            ],
        },
        media_list=[],
        db_path=db_path,
    )

    assert order_exists("DOD1001", db_path=db_path) is True
    assert order_exists("dod1001", db_path=db_path) is True

    full = get_order_by_id("DOD1001", db_path=db_path)
    assert full is not None
    assert full["customer_name"] == "Ananya Sharma"
    assert full["mobile_number"] is None
    assert len(full["item"]["stone_details"]) == 1

    workshop = get_workshop_order_by_id("DOD1001", db_path=db_path)
    assert workshop is not None
    for pii_key in ("mobile_number", "email", "living_address"):
        assert pii_key not in workshop

    html = render_workshop_html(workshop)
    assert "DOD1001" in html
    assert "DOD-SOL-01" in html
    assert "2026-12-10" in html
    assert "Ananya Sharma" in html
    assert "ananya@example.com" not in html
    assert "42 Marine Drive, Mumbai" not in html
    assert "Clarity / Cert" not in html
    assert "A ♥ R &amp; Forever &lt;3" in html


def test_create_order_zero_media_and_missing_mobile_generates_pdf(app_client):
    client, _app, _db_path, pdf_dir = app_client

    resp = client.post(
        "/api/orders",
        data={
            "order_id": "DOD2026ZERO",
            "customer_name": "Rohan Kapoor",
            "mobile_number": "",
            "email": "rohan@private.test",
            "living_address": "18 Park Street, Kolkata",
            "dispatch_date": "2026-12-15",
            "product_type": "Earrings",
            "product_sku": "DOD-EAR-99",
            "quantity": "2",
            "metal_option": "14K Solid Gold",
            "metal_tone": "Rose",
            "size_or_closure": "La Poussette",
            "engraving": "",
            "special_requirements": "Mirror polish",
            "stone_details_json": json.dumps([]),
        },
        content_type="multipart/form-data",
    )

    assert resp.status_code == 201
    payload = resp.get_json()
    assert payload["ok"] is True
    assert payload["order_id"] == "DOD2026ZERO"

    expected_workpdf = os.path.join(pdf_dir, "DOD2026ZERO_workpdf.pdf")
    expected_ourpdf = os.path.join(pdf_dir, "DOD2026ZERO_ourpdf.pdf")
    assert os.path.isfile(expected_workpdf)
    assert os.path.isfile(expected_ourpdf)
    with open(expected_workpdf, "rb") as fh:
        assert fh.read(5) == b"%PDF-"
    with open(expected_ourpdf, "rb") as fh:
        assert fh.read(5) == b"%PDF-"

    dl_resp = client.get("/orders/DOD2026ZERO/workpdf")
    assert dl_resp.status_code == 200
    assert dl_resp.mimetype == "application/pdf"

    dl_our_resp = client.get("/orders/DOD2026ZERO/ourpdf")
    assert dl_our_resp.status_code == 200
    assert dl_our_resp.mimetype == "application/pdf"


def test_create_order_ten_images_and_two_videos_multipage_pdf(app_client, monkeypatch):
    client, _app, db_path, pdf_dir = app_client

    # Simulate configured Google Drive returning shareable links for 10 images + 2 videos
    monkeypatch.setattr(
        "app.get_drive_status",
        lambda: {"configured": True, "mode": "oauth2"},
    )

    def fake_upload_order_media(order_id, entries, **_kwargs):
        return [
            {
                "media_type": e["media_type"],
                "local_temp_path": e["local_temp_path"],
                "drive_file_id": f"drv_{idx}",
                "drive_view_link": f"https://drive.google.com/file/d/drv_{idx}/view",
            }
            for idx, e in enumerate(entries, start=1)
        ]

    monkeypatch.setattr("app.upload_order_media", fake_upload_order_media)

    png_bytes = _make_png_bytes()
    images = [(io.BytesIO(png_bytes), f"ref_{i}.png") for i in range(1, 11)]
    videos = [
        (io.BytesIO(b"\x00\x00\x00\x18ftypmp42" + b"0" * 1024), "spin_1.mp4"),
        (io.BytesIO(b"\x00\x00\x00\x18ftypqt  " + b"0" * 1024), "hand_2.mov"),
    ]

    stones = [
        {
            "stone_type": "Lab Diamond",
            "shape": "Oval",
            "size_mm": "10.0 x 7.0",
            "carat_weight": "2.50 ct",
            "color": "D",
            "clarity_cert": "VVS1 / IGI",
        },
        {
            "stone_type": "Natural",
            "shape": "Round",
            "size_mm": "1.2",
            "carat_weight": "0.35 ct total",
            "color": "E-F",
            "quantity": "24",
        },
    ]

    data = {
        "order_id": "DOD10IMG2VID",
        "customer_name": "Secret VIP Client",
        "mobile_number": "+919999988888",
        "email": "vip@secret.example",
        "living_address": "999 Confidential Villa",
        "dispatch_date": "2026-12-20",
        "product_type": "Ring",
        "product_sku": "DOD-HALO-10",
        "quantity": "1",
        "metal_option": "950 Platinum",
        "metal_tone": "White",
        "size_or_closure": "US 6.75",
        "engraving": 'Dad Of Diamond "2026" & ♥',
        "special_requirements": "Low profile basket; pave 3/4 eternity",
        "stone_details_json": json.dumps(stones),
        "images": images,
        "videos": videos,
    }

    resp = client.post("/api/orders", data=data, content_type="multipart/form-data")
    assert resp.status_code == 201
    payload = resp.get_json()
    assert payload["drive_uploaded"] is True

    saved = get_order_by_id("DOD10IMG2VID", db_path=db_path)
    assert len(saved["images"]) == 10
    assert len(saved["videos"]) == 2
    assert all(img["drive_view_link"].startswith("https://drive.google.com/") for img in saved["images"])
    assert all(vid["drive_view_link"].startswith("https://drive.google.com/") for vid in saved["videos"])

    workshop = get_workshop_order_by_id("DOD10IMG2VID", db_path=db_path)
    html = render_workshop_html(workshop)
    assert "DOD10IMG2VID" in html
    assert "DOD-HALO-10" in html
    assert "2026-12-20" in html
    assert "Secret VIP Client" in html
    assert "+919999988888" not in html
    assert "vip@secret.example" not in html
    assert "999 Confidential Villa" not in html
    assert "data:image/png;base64," in html  # QR codes + embedded image previews
    assert "<td><strong>24</strong></td>" in html  # Optional diamond quantity rendered when provided

    pdf_path = os.path.join(pdf_dir, "DOD10IMG2VID_workpdf.pdf")
    our_pdf_path = os.path.join(pdf_dir, "DOD10IMG2VID_ourpdf.pdf")
    assert os.path.isfile(pdf_path)
    assert os.path.isfile(our_pdf_path)
    assert os.path.getsize(pdf_path) > 15000


def test_validation_rejects_duplicates_and_excess_media(app_client):
    client, _app, _db_path, _pdf_dir = app_client

    # Seed an order
    client.post(
        "/api/orders",
        data={
            "order_id": "DODDUP1",
            "customer_name": "First Customer",
            "product_type": "Pendant",
            "product_sku": "SKU-1",
            "quantity": "1",
            "metal_option": "10K Solid Gold",
            "metal_tone": "Gold",
            "size_or_closure": '18" Chain',
        },
        content_type="multipart/form-data",
    )

    # Check duplicate endpoint
    chk = client.get("/api/check-order-id/doddup1").get_json()
    assert chk["available"] is False
    assert chk["exists"] is True

    # Reject duplicate, >15 char ID, 11 images, 3 videos
    png_bytes = _make_png_bytes()
    resp = client.post(
        "/api/orders",
        data={
            "order_id": "DODDUP1",
            "customer_name": "Second Customer",
            "product_type": "Ring",
            "product_sku": "SKU-2",
            "quantity": "1",
            "metal_option": "14K Solid Gold",
            "metal_tone": "White",
            "size_or_closure": "US 7",
            "images": [(io.BytesIO(png_bytes), f"i{i}.png") for i in range(11)],
            "videos": [(io.BytesIO(b"vid"), f"v{i}.mp4") for i in range(3)],
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 400
    errs = " ".join(resp.get_json()["errors"])
    assert "already exists" in errs
    assert "Maximum 10 images" in errs
    assert "Maximum 2 videos" in errs

    # Reject non-alphanumeric or >15 char order ID
    bad_id = client.get("/api/check-order-id/INVALID-ID-TOO-LONG").get_json()
    assert bad_id["valid_format"] is False
    assert bad_id["available"] is False


def test_search_orders_by_id_sku_and_customer(app_client):
    client, _app, _db_path, _pdf_dir = app_client

    for oid, cname, sku in [
        ("DODSRCH1", "Meera Patel", "RG-OVAL-101"),
        ("DODSRCH2", "Kabir Mehta", "BR-TENNIS-202"),
    ]:
        resp = client.post(
            "/api/orders",
            data={
                "order_id": oid,
                "customer_name": cname,
                "product_type": "Ring",
                "product_sku": sku,
                "quantity": "1",
                "metal_option": "18K Solid Gold",
                "metal_tone": "White",
                "size_or_closure": "US 6",
            },
            content_type="multipart/form-data",
        )
        assert resp.status_code == 201

    assert client.get("/api/orders?q=DODSRCH1").get_json()["count"] == 1
    assert client.get("/api/orders?q=TENNIS").get_json()["count"] == 1
    assert client.get("/api/orders?q=Meera").get_json()["count"] == 1
    assert client.get("/api/orders?q=").get_json()["count"] == 2


def test_shape_options_and_delete_order_cleanup(app_client):
    client, app, db_path, pdf_dir = app_client

    home_html = client.get("/").get_data(as_text=True)
    for shape in (
        "Marquise",
        "Round",
        "Pear",
        "Oval",
        "Emerald",
        "Radiant",
        "Heart",
        "Asscher",
        "Cushion",
        "Custom shape",
    ):
        assert shape in home_html
    assert "Vermeil" in home_html
    assert "Custom Metal" in home_html
    assert "Clarity / Cert" not in home_html

    png_bytes = _make_png_bytes()
    create_resp = client.post(
        "/api/orders",
        data={
            "order_id": "DODDEL99",
            "customer_name": "Delete Me",
            "product_type": "Engagement Ring",
            "product_sku": "RG-DEL-99",
            "quantity": "1",
            "metal_option": "14K Solid Gold",
            "metal_tone": "Yellow",
            "size_or_closure": "US 6.5",
            "stone_details_json": json.dumps(
                [
                    {
                        "stone_type": "Lab Diamond",
                        "shape": "Asscher",
                        "size_mm": "7.0 x 7.0",
                        "carat_weight": "1.80 ct",
                        "color": "F",
                    }
                ]
            ),
            "images": [(io.BytesIO(png_bytes), "ring.png")],
        },
        content_type="multipart/form-data",
    )
    assert create_resp.status_code == 201
    assert order_exists("DODDEL99", db_path=db_path) is True

    pdf_file = os.path.join(pdf_dir, "DODDEL99_workpdf.pdf")
    upload_dir = os.path.join(app.config["UPLOAD_DIR"], "DODDEL99")
    assert os.path.isfile(pdf_file)
    assert os.path.isdir(upload_dir)

    del_resp = client.delete("/api/orders/DODDEL99")
    assert del_resp.status_code == 200
    assert del_resp.get_json()["ok"] is True
    assert order_exists("DODDEL99", db_path=db_path) is False
    assert not os.path.isfile(pdf_file)
    assert not os.path.isdir(upload_dir)

    missing_del = client.delete("/api/orders/DODDEL99")
    assert missing_del.status_code == 404

    # Bulk delete stored entries
    for oid in ("DODBULK1", "DODBULK2"):
        r = client.post(
            "/api/orders",
            data={
                "order_id": oid,
                "customer_name": f"Client {oid}",
                "product_type": "Bracelet",
                "product_sku": f"SKU-{oid}",
                "quantity": "1",
                "metal_option": "Vermeil",
                "metal_tone": "Yellow",
                "size_or_closure": '7"',
            },
            content_type="multipart/form-data",
        )
        assert r.status_code == 201

    bulk_resp = client.post(
        "/api/orders/bulk-delete",
        json={"order_ids": ["DODBULK1", "DODBULK2"]},
    )
    assert bulk_resp.status_code == 200
    assert bulk_resp.get_json()["count"] == 2
    assert order_exists("DODBULK1", db_path=db_path) is False
    assert order_exists("DODBULK2", db_path=db_path) is False


def test_drive_uploader_creates_subfolder_and_public_permissions(tmp_path, monkeypatch):
    monkeypatch.delenv("GOOGLE_DRIVE_ROOT_FOLDER_ID", raising=False)
    img_path = tmp_path / "sample.png"
    img_path.write_bytes(_make_png_bytes())

    mock_service = MagicMock()
    files_api = mock_service.files.return_value
    perms_api = mock_service.permissions.return_value

    # Root folder lookup -> missing; subfolder lookup -> missing
    files_api.list.return_value.execute.side_effect = [{"files": []}, {"files": []}]
    # Create root folder, create order subfolder, upload file
    files_api.create.return_value.execute.side_effect = [
        {"id": "root_folder_123"},
        {"id": "order_folder_456"},
        {"id": "file_789", "name": "sample.png", "webViewLink": "https://drive.google.com/file/d/file_789/view"},
    ]
    files_api.get.return_value.execute.return_value = {
        "id": "file_789",
        "webViewLink": "https://drive.google.com/file/d/file_789/view",
    }

    results = upload_order_media(
        order_id="DODDRV1",
        file_entries=[
            {
                "media_type": "image",
                "local_temp_path": str(img_path),
                "filename": "sample.png",
            }
        ],
        service=mock_service,
    )

    assert len(results) == 1
    assert results[0]["drive_file_id"] == "file_789"
    assert results[0]["drive_view_link"] == "https://drive.google.com/file/d/file_789/view"
    assert results[0]["drive_folder_link"] == "https://drive.google.com/drive/folders/order_folder_456"
    perms_api.create.assert_any_call(
        fileId="order_folder_456",
        body={"type": "anyone", "role": "reader"},
        supportsAllDrives=True,
    )
    perms_api.create.assert_any_call(
        fileId="file_789",
        body={"type": "anyone", "role": "reader"},
        supportsAllDrives=True,
    )


def test_local_database_backup(tmp_path):
    db_path = str(tmp_path / "orders.db")
    init_db(db_path)
    save_order(
        order_data={"order_id": "DODBAK1", "customer_name": "Backup Test"},
        item_data={
            "product_type": "Pendant",
            "product_sku": "PEN-01",
            "quantity": 1,
            "metal_option": "925 Sterling Silver",
            "metal_tone": "White",
            "size_or_closure": "Pendant Only",
        },
        db_path=db_path,
    )

    backup_dir = str(tmp_path / "backups")
    backup_file = create_local_backup(db_path=db_path, backup_dir=backup_dir)
    assert os.path.isfile(backup_file)

    conn = sqlite3.connect(backup_file)
    count = conn.execute("SELECT COUNT(*) FROM orders WHERE order_id = 'DODBAK1'").fetchone()[0]
    conn.close()
    assert count == 1


def test_auth_login_and_admin_only_user_management(tmp_path, monkeypatch):
    monkeypatch.setattr("app.get_drive_status", lambda: {"configured": False, "mode": "local_only"})
    monkeypatch.setenv("ADMIN_USERNAME", "bossadmin")
    monkeypatch.setenv("ADMIN_PASSWORD", "SecretAdmin123!")

    db_path = str(tmp_path / "auth_orders.db")
    upload_dir = str(tmp_path / "uploads")
    pdf_dir = str(tmp_path / "pdfs")

    app = create_app(
        {
            "TESTING": True,
            "DB_PATH": db_path,
            "UPLOAD_DIR": upload_dir,
            "PDF_DIR": pdf_dir,
        }
    )

    with app.test_client() as client:
        # Unauthenticated visitors are redirected to /login
        for protected_path in ("/", "/orders", "/admin/users"):
            resp = client.get(protected_path)
            assert resp.status_code == 302
            assert "/login" in resp.headers["Location"]

        # Admin login succeeds
        login_resp = client.post(
            "/login",
            data={"username": "bossadmin", "password": "SecretAdmin123!"},
            follow_redirects=True,
        )
        assert login_resp.status_code == 200
        home_html = login_resp.get_data(as_text=True)
        assert "Add Users" in home_html

        # Admin creates a standard user
        create_resp = client.post(
            "/admin/users",
            data={"username": "karigar1", "password": "UserPass123!"},
            follow_redirects=True,
        )
        assert create_resp.status_code == 200
        admin_html = create_resp.get_data(as_text=True)
        assert "karigar1" in admin_html
        assert "created successfully" in admin_html

        # Logout and sign in as standard user
        client.get("/logout")
        user_login = client.post(
            "/login",
            data={"username": "karigar1", "password": "UserPass123!"},
            follow_redirects=True,
        )
        assert user_login.status_code == 200
        user_home = user_login.get_data(as_text=True)
        assert "Add Users" not in user_home

        # Regular user gets 403 Forbidden on /admin/users
        assert client.get("/admin/users").status_code == 403
        assert client.post("/admin/users", data={"username": "x", "password": "y"}).status_code == 403

    # Persistence across app restart
    app_restarted = create_app(
        {
            "TESTING": True,
            "DB_PATH": db_path,
            "UPLOAD_DIR": upload_dir,
            "PDF_DIR": pdf_dir,
        }
    )
    with app_restarted.test_client() as client2:
        r1 = client2.post("/login", data={"username": "bossadmin", "password": "SecretAdmin123!"})
        assert r1.status_code == 302
        client2.get("/logout")
        r2 = client2.post("/login", data={"username": "karigar1", "password": "UserPass123!"})
        assert r2.status_code == 302

        # Login as admin and test edit user + delete user + Show password button
        client2.get("/logout")
        client2.post("/login", data={"username": "bossadmin", "password": "SecretAdmin123!"})
        admin_page = client2.get("/admin/users").get_data(as_text=True)
        assert "Show" in admin_page

        # Find karigar1's user ID from list_users
        from auth_setup import list_users

        all_users = list_users(db_path=db_path)
        karigar = next(u for u in all_users if u["username"] == "karigar1")

        edit_user_resp = client2.post(
            f"/admin/users/{karigar['id']}/edit",
            data={"username": "karigar_edited", "password": "NewUserPass123!"},
            follow_redirects=True,
        )
        assert edit_user_resp.status_code == 200
        assert "karigar_edited" in edit_user_resp.get_data(as_text=True)

        # Verify edited user can log in with new username & password
        client2.get("/logout")
        edited_login = client2.post(
            "/login", data={"username": "karigar_edited", "password": "NewUserPass123!"}
        )
        assert edited_login.status_code == 302

        # Admin deletes the edited user
        client2.get("/logout")
        client2.post("/login", data={"username": "bossadmin", "password": "SecretAdmin123!"})
        del_user_resp = client2.post(
            f"/admin/users/{karigar['id']}/delete",
            follow_redirects=True,
        )
        assert del_user_resp.status_code == 200
        assert "deleted" in del_user_resp.get_data(as_text=True)
        assert all(u["id"] != karigar["id"] for u in list_users(db_path=db_path))


def test_extended_specs_stone_tables_side_engraving_and_edit_order(app_client):
    client, _app, db_path, pdf_dir = app_client

    stones = [
        {
            "stone_category": "Center Stone",
            "stone_type": "Lab Diamond",
            "shape": "Oval",
            "size_mm": "9.5 x 6.8",
            "carat_weight": "1.50 ct",
            "color": "E",
            "clarity": "VVS1",
            "igi_certificate": "LG612345678",
            "quantity": "1",
            "other_remark": "Ideal cut",
        },
        {
            "stone_category": "Side Stone",
            "stone_type": "Natural",
            "shape": "Round",
            "size_mm": "1.3",
            "carat_weight": "0.25 ct",
            "color": "F-G",
            "clarity": "VS1",
            "igi_certificate": "",
            "quantity": "16",
            "other_remark": "French cut pave",
        },
    ]

    resp = client.post(
        "/api/orders",
        data={
            "order_id": "DODEXT01",
            "customer_name": "Meera Patel",
            "dispatch_date": "2026-12-28",
            "order_placing_date": "2026-11-27",
            "factory_receiving_date": "2026-12-02",
            "product_type": "Engagement Ring",
            "product_sku": "DOD-EXT-01",
            "quantity": "1",
            "metal_option": "14K Solid Gold",
            "metal_tone": "Two-Tone",
            "band_tone": "Yellow",
            "prong_tone": "White",
            "basket_tone": "White",
            "cad_image_no": "CAD-778",
            "size_or_closure": "US 6.5",
            "engraving": "M ♥ K",
            "special_requirements": "Cathedral setting",
            "stone_details_json": json.dumps(stones),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201

    workshop = get_workshop_order_by_id("DODEXT01", db_path=db_path)
    assert workshop is not None
    html = render_workshop_html(workshop)
    assert "Center Stone" in html
    assert "Side Stone" in html
    assert "LG612345678" in html
    assert "VVS1" in html
    assert "Ideal cut" in html
    assert "French cut pave" in html
    assert "DOD 14KT" in html
    assert "CAD-778" in html
    assert "2026-11-27" in html
    assert "2026-12-02" in html

    # Verify workpdf includes order_id while excluding SKU/customer/dispatch/placing details
    work_html = render_workpdf_html(workshop)
    assert "DODEXT01" in work_html
    assert "DOD-EXT-01" not in work_html
    assert "Meera Patel" not in work_html
    assert "2026-12-28" not in work_html
    assert "2026-11-27" not in work_html
    assert "2026-12-02" in work_html
    assert "CAD-778" in work_html
    assert "LG612345678" in work_html
    assert work_html.count("LG612345678") == 1
    assert "IGI Cert No.:" not in work_html
    assert "DOD 14KT" in work_html
    assert "Center Stone" in work_html
    assert "Side Stone" in work_html
    assert "A4 portrait" in work_html
    assert "Total Stones: 1" in work_html
    assert "Total Carat Weight: 1.5 ct" in work_html
    assert "Total Stones: 16" in work_html
    assert "Total Carat Weight: 0.25 ct" in work_html

    # Verify ourpdf contains every entered detail
    full_order = get_order_by_id("DODEXT01", db_path=db_path)
    our_html = render_ourpdf_html(full_order)
    assert our_html.count("LG612345678") == 1
    assert "IGI Cert No.:" not in our_html
    assert "A4 portrait" in our_html
    assert "Total Stones: 1" in our_html
    our_norm = " ".join(our_html.split())
    assert "Total Carat Weight: 1.5 ct" in our_norm
    assert "DODEXT01" in our_html
    assert "DOD-EXT-01" in our_html
    assert "Meera Patel" in our_html
    assert "2026-12-28" in our_html
    assert "2026-11-27" in our_html
    assert "2026-12-02" in our_html

    # Edit order via PUT /api/orders/<order_id>
    edit_resp = client.put(
        "/api/orders/DODEXT01",
        json={
            "customer_name": "Meera Patel Updated",
            "dispatch_date": "2026-12-30",
            "order_placing_date": "2026-11-27",
            "factory_receiving_date": "2026-12-05",
            "product_type": "Engagement Ring",
            "product_sku": "DOD-EXT-02",
            "quantity": 2,
            "metal_option": "950 Platinum",
            "metal_tone": "White",
            "band_tone": "White",
            "prong_tone": "White",
            "basket_tone": "White",
            "cad_image_no": "CAD-779",
            "size_or_closure": "US 7",
            "engraving": "M ♥ K 2026",
            "special_requirements": "Updated cathedral setting",
            "stone_details": stones,
        },
    )
    assert edit_resp.status_code == 200
    edit_payload = edit_resp.get_json()
    assert edit_payload["ok"] is True
    assert edit_payload["order"]["customer_name"] == "Meera Patel Updated"
    assert edit_payload["order"]["item"]["side_engraving"] == "DOD 950P"
    assert edit_payload["order"]["item"]["cad_image_no"] == "CAD-779"
    assert os.path.isfile(os.path.join(pdf_dir, "DODEXT01_workpdf.pdf"))
    assert os.path.isfile(os.path.join(pdf_dir, "DODEXT01_ourpdf.pdf"))

    # Verify missing stone quantity is treated as dash ("—") and not counted in total
    from pdf_generator import _compute_stone_totals

    totals_no_qty = _compute_stone_totals([{"stone_category": "Side Stone", "carat_weight": "0.25 ct", "quantity": ""}])
    assert totals_no_qty["total_qty"] == "—"
    assert totals_no_qty["total_carat"] == "0.25 ct"

    # Verify stone size chart script & all chart shapes are present
    home_html = client.get("/").get_data(as_text=True)
    assert "stone_size_chart.js" in home_html
    for chart_shape in ("Baguette", "Princess", "Triangle", "Trillion", "E. Cushion", "Tapper"):
        assert chart_shape in home_html

    chart_js = client.get("/static/js/stone_size_chart.js").get_data(as_text=True)
    assert "lookupStoneSizeByCarat" in chart_js
    assert '"7X10"' in chart_js
    assert "Nearest greater carat weight" in chart_js

    # Verify /orders filter panel and stone summary table render
    orders_html = client.get("/orders").get_data(as_text=True)
    assert "Filter Orders" in orders_html
    assert "Last 3 Days" in orders_html
    assert "Filtered Stone Summary" in orders_html

    # Verify date_range and stone_type filters on /api/orders
    from datetime import date, timedelta

    today_str = date.today().isoformat()
    yesterday_str = (date.today() - timedelta(days=1)).isoformat()
    # Update DODEXT01 placing date to today and check today + Lab Diamond filter
    edit_media_resp = client.put(
        "/api/orders/DODEXT01",
        data={
            "customer_name": "Meera Patel Updated",
            "dispatch_date": "2026-12-30",
            "order_placing_date": today_str,
            "factory_receiving_date": "2026-12-05",
            "product_type": "Engagement Ring",
            "product_sku": "DOD-EXT-02",
            "quantity": "2",
            "metal_option": "950 Platinum",
            "metal_tone": "White",
            "band_tone": "White",
            "prong_tone": "White",
            "basket_tone": "White",
            "cad_image_no": "CAD-779",
            "size_or_closure": "US 7",
            "engraving": "M ♥ K 2026",
            "special_requirements": "Updated",
            "stone_details_json": json.dumps(stones),
            "images": [(io.BytesIO(_make_png_bytes()), "added_edit.png")],
            "videos": [(io.BytesIO(b"\x00\x00\x00\x18ftypmp42" + b"0" * 512), "added_vid.mp4")],
        },
        content_type="multipart/form-data",
    )
    assert edit_media_resp.status_code == 200
    edited_order = edit_media_resp.get_json()["order"]
    assert len(edited_order["images"]) == 1
    assert len(edited_order["videos"]) == 1

    # Now remove that image via remove_media_ids
    img_id = edited_order["images"][0]["id"]
    rm_resp = client.put(
        "/api/orders/DODEXT01",
        data={
            "customer_name": "Meera Patel Updated",
            "product_type": "Engagement Ring",
            "product_sku": "DOD-EXT-02",
            "quantity": "2",
            "metal_option": "950 Platinum",
            "metal_tone": "White",
            "size_or_closure": "US 7",
            "order_placing_date": today_str,
            "stone_details_json": json.dumps(stones),
            "remove_media_ids": json.dumps([img_id]),
        },
        content_type="multipart/form-data",
    )
    assert rm_resp.status_code == 200
    assert len(rm_resp.get_json()["order"]["images"]) == 0
    assert len(rm_resp.get_json()["order"]["videos"]) == 1

    today_filter = client.get(f"/api/orders?date_range=today&stone_type=Lab+Diamond").get_json()
    assert today_filter["count"] == 1
    assert today_filter["orders"][0]["order_id"] == "DODEXT01"

    wrong_stone = client.get(f"/api/orders?date_range=today&stone_type=Moissanite").get_json()
    assert wrong_stone["count"] == 0

    yest_filter = client.get(f"/api/orders?date_range=custom&date_from={yesterday_str}&date_to={yesterday_str}").get_json()
    assert yest_filter["count"] == 0


def test_pdf_cad_first_no_dash_symbols_and_split_image_uploads(app_client):
    client, _app, db_path, pdf_dir = app_client

    # Verify New Order page renders separate single first-image and multi extra-images sections
    home_html = client.get("/").get_data(as_text=True)
    assert 'id="mainImageInput"' in home_html
    assert 'id="extraImageInput"' in home_html
    assert 'id="mainImageInput" accept=".jpg,.jpeg,.png,.webp" class="hidden"' in home_html
    assert 'id="extraImageInput" accept=".jpg,.jpeg,.png,.webp" multiple class="hidden"' in home_html

    # Reject more than 1 image in main_image
    png_bytes = _make_png_bytes()
    bad_main_resp = client.post(
        "/api/orders",
        data={
            "order_id": "DODBADMAIN1",
            "customer_name": "Test Client",
            "product_type": "Ring",
            "product_sku": "SKU-BAD-1",
            "quantity": "1",
            "metal_option": "14K Solid Gold",
            "metal_tone": "White",
            "size_or_closure": "US 6",
            "main_image": [
                (io.BytesIO(png_bytes), "m1.png"),
                (io.BytesIO(png_bytes), "m2.png"),
            ],
        },
        content_type="multipart/form-data",
    )
    assert bad_main_resp.status_code == 400
    assert "only allows 1 image" in " ".join(bad_main_resp.get_json()["errors"])

    # Create order with empty CAD No., empty optional fields, 1 main_image + 2 extra_images
    ok_resp = client.post(
        "/api/orders",
        data={
            "order_id": "DODSPLIT01",
            "customer_name": "Split Image Client",
            "product_type": "Engagement Ring",
            "product_sku": "SKU-SPLIT-1",
            "quantity": "1",
            "metal_option": "14K Solid Gold",
            "metal_tone": "Yellow",
            "size_or_closure": "US 6.5",
            "cad_image_no": "",
            "stone_details_json": json.dumps(
                [
                    {
                        "stone_category": "Center Stone",
                        "stone_type": "Lab Diamond",
                        "shape": "Oval",
                        "size_mm": "",
                        "carat_weight": "",
                        "color": "",
                        "clarity": "",
                        "igi_certificate": "",
                        "quantity": "",
                        "other_remark": "",
                    }
                ]
            ),
            "main_image": (io.BytesIO(png_bytes), "hero.png"),
            "extra_images": [
                (io.BytesIO(png_bytes), "side_a.png"),
                (io.BytesIO(png_bytes), "side_b.png"),
            ],
        },
        content_type="multipart/form-data",
    )
    assert ok_resp.status_code == 201

    full_order = get_order_by_id("DODSPLIT01", db_path=db_path)
    work_order = get_workshop_order_by_id("DODSPLIT01", db_path=db_path)
    assert len(full_order["images"]) == 3

    our_html = render_ourpdf_html(full_order)
    work_html = render_workpdf_html(work_order)

    # CAD No. must always appear FIRST in the main table and leave blank space (no em-dash)
    assert work_html.index("CAD No.:") < work_html.index("Order No.:") < work_html.index("Item:")
    assert "DODSPLIT01" in work_html
    assert our_html.index("CAD Image No.:") < our_html.index("Order No. :")
    for html in (work_html, our_html):
        assert ">—<" not in html
        assert "Total Stones: —" not in html
        assert "Total Carat Weight: —" not in html
    assert '<td class="col-label">CAD No.:</td> <td class="col-value"></td>' in " ".join(work_html.split())
    assert '<td class="col-label">CAD Image No.:</td> <td class="col-value"></td>' in " ".join(our_html.split())

    # Main image is hero.png in both PDFs; extra images appear in both Our PDF and Work PDF
    assert "main_01_hero.png" in work_html
    assert "main_01_hero.png" in our_html
    assert "Additional Images (2)" in our_html
    assert "extra_01_side_a.png" in our_html
    assert "extra_02_side_b.png" in our_html
    assert "Additional Images (2)" in work_html
    assert "extra_01_side_a.png" in work_html
    assert "extra_02_side_b.png" in work_html
    assert os.path.isfile(os.path.join(pdf_dir, "DODSPLIT01_workpdf.pdf"))
    assert os.path.isfile(os.path.join(pdf_dir, "DODSPLIT01_ourpdf.pdf"))

    # Also test uploading ONLY extra_images without main_image keeps main image box empty in Work PDF and shows them in Our PDF
    extra_only_resp = client.post(
        "/api/orders",
        data={
            "order_id": "DODEXTONLY1",
            "customer_name": "Extra Only Client",
            "product_type": "Ring",
            "product_sku": "SKU-EO-1",
            "quantity": "1",
            "metal_option": "18K Solid Gold",
            "metal_tone": "White",
            "size_or_closure": "US 7",
            "extra_images": [(io.BytesIO(png_bytes), "only_extra.png")],
        },
        content_type="multipart/form-data",
    )
    assert extra_only_resp.status_code == 201
    eo_work_html = render_workpdf_html(get_workshop_order_by_id("DODEXTONLY1", db_path=db_path))
    eo_our_html = render_ourpdf_html(get_order_by_id("DODEXTONLY1", db_path=db_path))
    assert "No Reference Image" in eo_work_html
    assert "Additional Images (1)" in eo_work_html
    assert "extra_01_only_extra.png" in eo_work_html
    assert "Additional Images (1)" in eo_our_html
    assert "extra_01_only_extra.png" in eo_our_html


def test_moren_studio_switch_isolation_theme_sidebar_and_field_validation(app_client, monkeypatch):
    client, app, dod_db_path, dod_pdf_dir = app_client
    moren_db_path = app.config["MOREN_DB_PATH"]
    moren_pdf_dir = app.config["MOREN_PDF_DIR"]

    # 1. Verify collapsible sidebar, store switcher, and number-input spinner/scroll removal
    dod_home = client.get("/").get_data(as_text=True)
    assert 'id="sidebarToggleBtn"' in dod_home
    assert 'id="appSidebar"' in dod_home
    assert 'action="/switch-store"' in dod_home
    assert 'class="theme-dod"' in dod_home
    assert "DOD 925S" in dod_home

    css_text = client.get("/static/css/styles.css").get_data(as_text=True)
    assert "appearance: textfield" in css_text
    assert "-webkit-inner-spin-button" in css_text
    assert "body.theme-moren" in css_text
    assert ".orders-layout" in css_text

    shell_js = client.get("/static/js/app_shell.js").get_data(as_text=True)
    assert 'target.type === "number"' in shell_js

    # 2. Verify field validation rejects invalid email, phone, date, quantity, stone qty, and IGI
    bad_fields_resp = client.post(
        "/api/orders",
        data={
            "order_id": "BADFLD01",
            "customer_name": "A",
            "mobile_number": "not-a-phone",
            "email": "bad-email",
            "dispatch_date": "2026-99-99",
            "product_type": "Ring",
            "product_sku": "SKU-BAD",
            "quantity": "0",
            "metal_option": "14K Solid Gold",
            "metal_tone": "White",
            "size_or_closure": "US 6",
            "stone_details_json": json.dumps(
                [{"stone_type": "Lab Diamond", "quantity": "abc", "igi_certificate": "!!"}]
            ),
        },
        content_type="multipart/form-data",
    )
    assert bad_fields_resp.status_code == 400
    bad_errs = " ".join(bad_fields_resp.get_json()["errors"])
    assert "Customer Name" in bad_errs
    assert "Mobile Number" in bad_errs
    assert "Email Address" in bad_errs
    assert "Dispatch Date" in bad_errs
    assert "Quantity" in bad_errs
    assert "IGI Certificate" in bad_errs

    # 3. Create an order in Dad Of Diamond with ID SHARED01
    r_dod = client.post(
        "/api/orders",
        data={
            "order_id": "SHARED01",
            "customer_name": "DOD Client",
            "product_type": "Ring",
            "product_sku": "DOD-SKU-1",
            "quantity": "1",
            "metal_option": "14K Solid Gold",
            "metal_tone": "Yellow",
            "size_or_closure": "US 6",
        },
        content_type="multipart/form-data",
    )
    assert r_dod.status_code == 201
    assert order_exists("SHARED01", db_path=dod_db_path) is True
    assert order_exists("SHARED01", db_path=moren_db_path) is False

    # 4. Switch to Moren Studio and verify B&W theme + isolated DB/PDFs/Drive folder
    sw_resp = client.post(
        "/switch-store",
        data={"store": "moren", "next": "/"},
        follow_redirects=True,
    )
    assert sw_resp.status_code == 200
    moren_home = sw_resp.get_data(as_text=True)
    assert 'class="theme-moren"' in moren_home
    assert "Moren Studio" in moren_home
    assert "MOREN 925S" in moren_home

    # DOD order SHARED01 must NOT appear in Moren Studio
    assert client.get("/api/orders").get_json()["count"] == 0
    assert client.get("/api/check-order-id/SHARED01").get_json()["available"] is True

    # Track Drive folder target when uploading media in Moren Studio
    monkeypatch.setattr("app.get_drive_status", lambda: {"configured": True, "mode": "oauth2"})
    drive_calls = []

    def fake_moren_drive(order_id, entries, **kwargs):
        drive_calls.append({"order_id": order_id, "kwargs": kwargs})
        return [
            {
                "media_type": e["media_type"],
                "local_temp_path": e["local_temp_path"],
                "drive_file_id": "m_drv_1",
                "drive_view_link": "https://drive.google.com/file/d/m_drv_1/view",
            }
            for e in entries
        ]

    monkeypatch.setattr("app.upload_order_media", fake_moren_drive)

    r_moren = client.post(
        "/api/orders",
        data={
            "order_id": "SHARED01",
            "customer_name": "Moren Client",
            "product_type": "Ring",
            "product_sku": "MS-SKU-9",
            "quantity": "1",
            "metal_option": "14K Solid Gold",
            "metal_tone": "White",
            "size_or_closure": "US 7",
            "main_image": (io.BytesIO(_make_png_bytes((0, 0, 0))), "bw.png"),
        },
        content_type="multipart/form-data",
    )
    assert r_moren.status_code == 201
    assert len(drive_calls) == 1
    assert drive_calls[0]["kwargs"].get("root_folder_name") == "Moren_Studio_Order_Media"

    # Both stores now have their own separate SHARED01
    moren_orders = client.get("/api/orders").get_json()
    assert moren_orders["count"] == 1
    assert moren_orders["orders"][0]["customer_name"] == "Moren Client"
    assert moren_orders["orders"][0]["side_engraving"] == "MOREN 14KT"
    assert os.path.isfile(os.path.join(moren_pdf_dir, "SHARED01_workpdf.pdf"))
    assert os.path.isfile(os.path.join(dod_pdf_dir, "SHARED01_workpdf.pdf"))

    # Moren PDF uses Moren Studio branding and Black & White theme (#111111, not #3F070C)
    moren_order = get_order_by_id("SHARED01", db_path=moren_db_path)
    moren_store_cfg = {"name": "Moren Studio", "pdf_primary": "#111111", "pdf_tint": "#f3f4f6"}
    moren_work_html = render_workpdf_html(moren_order, store_config=moren_store_cfg)
    assert "Moren Studio" in moren_work_html
    assert "#111111" in moren_work_html
    assert "#3F070C" not in moren_work_html

    # Switch back to Dad Of Diamond and confirm Moren Client is invisible there
    client.post("/switch-store", data={"store": "dod", "next": "/orders"})
    dod_orders = client.get("/api/orders").get_json()
    assert dod_orders["count"] == 1
    assert dod_orders["orders"][0]["customer_name"] == "DOD Client"


def test_factory_name_and_person_name_pdf_and_order_history_edit(app_client):
    client, _app, db_path, pdf_dir = app_client

    # Order entry page should NOT have factory_name / person_name inputs
    home_html = client.get("/").get_data(as_text=True)
    assert 'name="factory_name"' not in home_html
    assert 'name="person_name"' not in home_html

    # Orders JS should provide Edit button and factory_name / person_name inputs
    orders_js = client.get("/static/js/orders_history.js").get_data(as_text=True)
    assert "edit-order-row-btn" in orders_js
    assert "edit_factory_name" in orders_js
    assert "edit_person_name" in orders_js

    # Create order without factory_name or person_name
    resp = client.post(
        "/api/orders",
        data={
            "order_id": "DODFAC01",
            "customer_name": "Factory Test Client",
            "product_type": "Ring",
            "product_sku": "SKU-FAC-1",
            "quantity": "1",
            "metal_option": "14K Solid Gold",
            "metal_tone": "Yellow",
            "size_or_closure": "US 6.5",
            "cad_image_no": "CAD-500",
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201

    orders_html = client.get("/orders").get_data(as_text=True)
    assert "edit-order-row-btn" in orders_html

    full_initial = get_order_by_id("DODFAC01", db_path=db_path)
    work_initial = render_workpdf_html(get_workshop_order_by_id("DODFAC01", db_path=db_path))
    our_initial = render_ourpdf_html(full_initial)

    # Factory Name and Person Name always appear right below CAD No. and are blank when empty
    assert work_initial.index("CAD No.:") < work_initial.index("Factory Name:") < work_initial.index("Person Name:") < work_initial.index("Order No.:")
    assert our_initial.index("CAD Image No.:") < our_initial.index("Factory Name:") < our_initial.index("Person Name:") < our_initial.index("Order No. :")
    assert ">—<" not in work_initial
    assert ">—<" not in our_initial

    # Edit in Order History to add factory_name and person_name
    edit_resp = client.put(
        "/api/orders/DODFAC01",
        data={
            "customer_name": "Factory Test Client",
            "product_type": "Ring",
            "product_sku": "SKU-FAC-1",
            "quantity": "1",
            "metal_option": "14K Solid Gold",
            "metal_tone": "Yellow",
            "size_or_closure": "US 6.5",
            "cad_image_no": "CAD-500",
            "factory_name": "Royal Casting Works",
            "person_name": "Ramesh Karigar",
        },
        content_type="multipart/form-data",
    )
    assert edit_resp.status_code == 200
    updated = edit_resp.get_json()["order"]
    assert updated["factory_name"] == "Royal Casting Works"
    assert updated["person_name"] == "Ramesh Karigar"

    work_updated = render_workpdf_html(get_workshop_order_by_id("DODFAC01", db_path=db_path))
    our_updated = render_ourpdf_html(get_order_by_id("DODFAC01", db_path=db_path))
    for html in (work_updated, our_updated):
        assert "Royal Casting Works" in html
        assert "Ramesh Karigar" in html
    assert os.path.isfile(os.path.join(pdf_dir, "DODFAC01_workpdf.pdf"))
    assert os.path.isfile(os.path.join(pdf_dir, "DODFAC01_ourpdf.pdf"))


def test_diamond_calculator_sidebar_page_grouping_and_whatsapp(app_client):
    client, _app, _db_path, _pdf_dir = app_client

    # Sidebar includes links to /diamond-calculator and /price-calculator
    home_html = client.get("/").get_data(as_text=True)
    assert 'href="/diamond-calculator"' in home_html
    assert "Diamond Calculator" in home_html
    assert 'href="/price-calculator"' in home_html
    assert "Price Calculator" in home_html

    # Diamond Calculator page renders in DOD theme and Moren B&W theme, with Color & without Copy Text
    calc_html = client.get("/diamond-calculator").get_data(as_text=True)
    assert 'id="calcDiamondType"' in calc_html
    assert 'id="calcDiamondShape"' in calc_html
    assert 'id="calcDiamondCarat"' in calc_html
    assert 'id="calcDiamondSize"' in calc_html
    assert 'id="calcDiamondColor"' in calc_html
    assert 'id="diamondOutputSections"' in calc_html
    assert 'id="shareWhatsappBtn"' in calc_html
    assert 'id="copyTextBtn"' not in calc_html
    assert 'id="clearAllEntriesBtn"' in calc_html
    assert 'class="theme-dod"' in calc_html

    # Price Calculator page renders tabular Quick Calculator + Main Calculator with right sidebar
    price_html = client.get("/price-calculator").get_data(as_text=True)
    for expected_id in (
        'id="qcDiamondType"',
        'id="qcCenterCaratSelect"',
        'id="qcCenterRate"',
        'id="qcSideStoneType"',
        'id="qcSideCarat"',
        'id="qcSideRate"',
        'id="qcMetal"',
        'id="qcMetalRate"',
        'id="qcProfitMargin"',
        'id="qcEtsyCharges"',
        'id="qcResultBody"',
        'id="mcCenterType"',
        'id="mcSideType"',
        'id="mcCaratChips"',
        'id="mcCustomCarats"',
        'id="mcGold14kWeight"',
        'id="mcMetalRatesBody"',
        'id="mcVariationsBody"',
    ):
        assert expected_id in price_html
    assert 'class="theme-dod"' in price_html
    assert "orders-layout" in price_html
    assert "orders-filter-aside" in price_html
    assert 'id="qcGold14kWeight" step="any" min="0" value="0"' in price_html
    assert 'id="mcGold14kWeight" step="any" min="0" value="0"' in price_html
    assert "<th>50% Etsy</th>" not in price_html
    matrix_header = price_html.split('class="data-table calc-matrix-table"')[1].split('id="mcVariationsBody"')[0]
    for hidden_col in (
        "<th>Diamond (ct)</th>",
        "<th>Rate</th>",
        "<th>Center Rate</th>",
        "<th>Side Rate</th>",
        "<th>50% Etsy</th>",
        "<th>Labour Amt</th>",
        "<th>Total Amt</th>",
        "<th>+ Margin</th>",
        "<th>+ Etsy</th>",
        "<th>Total</th>",
    ):
        assert hidden_col not in matrix_header
    assert "<th>Labour Amt</th>" in price_html

    client.post("/switch-store", data={"store": "moren", "next": "/diamond-calculator"})
    moren_calc_html = client.get("/diamond-calculator").get_data(as_text=True)
    assert 'class="theme-moren"' in moren_calc_html
    moren_price_html = client.get("/price-calculator").get_data(as_text=True)
    assert 'class="theme-moren"' in moren_price_html

    # Verify Diamond Calculator JS logic (Lab Diamond auto-size disabled, Color, WhatsApp, no copyTextBtn)
    calc_js = client.get("/static/js/diamond_calculator.js").get_data(as_text=True)
    assert "lookupStoneSizeByCarat" in calc_js
    assert "isLabGrownSelected" in calc_js
    assert "copyTextBtn" not in calc_js
    assert "calc-edit-btn" in calc_js
    assert "calc-delete-btn" in calc_js
    assert "clearAllBtn" in calc_js
    assert "https://wa.me/?text=" in calc_js

    # Verify Price Calculator JS contains spreadsheet metal offsets, updated stone rates, and up to 15 ct options
    price_js = client.get("/static/js/price_calculator.js").get_data(as_text=True)
    assert "offsetFrom14k: 0.5" in price_js
    assert "offsetFrom14k: -0.3" in price_js
    assert "offsetFrom14k: 0.7" in price_js
    assert "offsetFrom14k: 0.8" in price_js
    assert "15.0" in price_js
    assert "9818" in price_js
    for rate_str in ('"Moissanite": 1500', '"Color Moissanite": 3000', '"Fancy Cut Moissanite": 4000', '"Lab Grown Diamond": 11000', '"Color Lab Grown Diamond": 15000', '"Fancy Lab Grown": 20000', '"Color Stone": 700', '"Gemstone": 3000', '"CZ": 550'):
        assert rate_str in price_js
    assert "copy-price-cell" in price_js
    assert "getEffectiveShipping" in price_js


def test_prideaux_store_isolation_and_no_fixed_engraving(app_client, monkeypatch):
    client, app, dod_db_path, _dod_pdf_dir = app_client
    prideaux_db_path = app.config["PRIDEAUX_DB_PATH"]
    prideaux_pdf_dir = app.config["PRIDEAUX_PDF_DIR"]

    # Switch to Prideaux store
    sw = client.post("/switch-store", data={"store": "prideaux", "next": "/"}, follow_redirects=True)
    assert sw.status_code == 200
    px_home = sw.get_data(as_text=True)
    assert 'class="theme-prideaux"' in px_home
    assert "Prideaux" in px_home
    assert "hasFixedEngraving: false" in px_home
    assert "requireFields: false" in px_home
    assert "Fixed " not in px_home
    assert 'id="side_engraving" name="side_engraving" value=""' in px_home

    # Create order in Prideaux with EVERY field completely blank -> still succeeds (201)
    blank_resp = client.post(
        "/api/orders",
        data={},
        content_type="multipart/form-data",
    )
    assert blank_resp.status_code == 201
    blank_id = blank_resp.get_json()["order_id"]
    assert blank_id.startswith("PX")
    assert os.path.isfile(os.path.join(prideaux_pdf_dir, f"{blank_id}_workpdf.pdf"))
    assert os.path.isfile(os.path.join(prideaux_pdf_dir, f"{blank_id}_ourpdf.pdf"))

    # Create order in Prideaux without entering side_engraving -> remains None (no fixed prefix)
    monkeypatch.setattr("app.get_drive_status", lambda: {"configured": True, "mode": "oauth2"})
    drive_calls = []

    def fake_px_drive(order_id, entries, **kwargs):
        drive_calls.append({"order_id": order_id, "kwargs": kwargs})
        return [
            {
                "media_type": e["media_type"],
                "local_temp_path": e["local_temp_path"],
                "drive_file_id": "px_drv_1",
                "drive_view_link": "https://drive.google.com/file/d/px_drv_1/view",
            }
            for e in entries
        ]

    monkeypatch.setattr("app.upload_order_media", fake_px_drive)

    resp = client.post(
        "/api/orders",
        data={
            "order_id": "PXORD01",
            "customer_name": "Prideaux Client",
            "product_type": "Ring",
            "product_sku": "PX-101",
            "quantity": "1",
            "metal_option": "14K Solid Gold",
            "metal_tone": "White",
            "size_or_closure": "US 6.5",
            "main_image": (io.BytesIO(_make_png_bytes()), "px.png"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201
    assert len(drive_calls) == 1
    assert drive_calls[0]["kwargs"].get("root_folder_name") == "Prideaux_Order_Media"

    px_order = get_order_by_id("PXORD01", db_path=prideaux_db_path)
    assert px_order is not None
    assert px_order["item"]["side_engraving"] is None
    assert order_exists("PXORD01", db_path=dod_db_path) is False
    assert os.path.isfile(os.path.join(prideaux_pdf_dir, "PXORD01_workpdf.pdf"))
    assert os.path.isfile(os.path.join(prideaux_pdf_dir, "PXORD01_ourpdf.pdf"))

    # Optional manual side engraving is preserved when explicitly provided
    resp2 = client.post(
        "/api/orders",
        data={
            "order_id": "PXORD02",
            "customer_name": "Prideaux Custom",
            "product_type": "Ring",
            "product_sku": "PX-102",
            "quantity": "1",
            "metal_option": "18K Solid Gold",
            "metal_tone": "Yellow",
            "size_or_closure": "US 7",
            "side_engraving": "Custom Note",
        },
        content_type="multipart/form-data",
    )
    assert resp2.status_code == 201
    assert get_order_by_id("PXORD02", db_path=prideaux_db_path)["item"]["side_engraving"] == "Custom Note"


def test_no_auto_download_drive_folder_qr_half_a4_and_bulk_workpdf(app_client, monkeypatch):
    client, _app, db_path, _pdf_dir = app_client

    # 1. Verify order_form.js does NOT auto-download PDF on save
    order_js = client.get("/static/js/order_form.js").get_data(as_text=True)
    assert "triggerDownload(" not in order_js

    # 2. Verify Orders History exposes Download Selected Work PDF button
    orders_html = client.get("/orders").get_data(as_text=True)
    assert 'id="downloadSelectedWorkPdfBtn"' in orders_html

    # 3. Create 2 orders with Drive folder links & extra media, verify Work PDF omits extra media & has Drive Folder QR
    monkeypatch.setattr("app.get_drive_status", lambda: {"configured": True, "mode": "oauth2"})

    def fake_upload(order_id, entries, **_kwargs):
        return [
            {
                "media_type": e["media_type"],
                "local_temp_path": e["local_temp_path"],
                "drive_file_id": f"f_{order_id}_{idx}",
                "drive_view_link": f"https://drive.google.com/file/d/f_{order_id}_{idx}/view",
                "drive_folder_id": f"folder_{order_id}",
                "drive_folder_link": f"https://drive.google.com/drive/folders/folder_{order_id}",
            }
            for idx, e in enumerate(entries, start=1)
        ]

    monkeypatch.setattr("app.upload_order_media", fake_upload)
    png_bytes = _make_png_bytes()

    for oid in ("BULK01", "BULK02"):
        r = client.post(
            "/api/orders",
            data={
                "order_id": oid,
                "customer_name": f"Client {oid}",
                "product_type": "Ring",
                "product_sku": f"SKU-{oid}",
                "quantity": "1",
                "metal_option": "14K Solid Gold",
                "metal_tone": "Yellow",
                "size_or_closure": "US 6",
                "main_image": (io.BytesIO(png_bytes), "main.png"),
                "extra_images": [(io.BytesIO(png_bytes), "extra.png")],
                "videos": [(io.BytesIO(b"\x00\x00\x00\x18ftypmp42" + b"0" * 256), "clip.mp4")],
            },
            content_type="multipart/form-data",
        )
        assert r.status_code == 201
        saved = get_order_by_id(oid, db_path=db_path)
        assert saved["drive_folder_link"] == f"https://drive.google.com/drive/folders/folder_{oid}"
        whtml = render_workpdf_html(get_workshop_order_by_id(oid, db_path=db_path))
        assert "Drive Folder QR Code" in whtml
        assert "data:image/png;base64," in whtml
        assert "Additional Images (1)" in whtml
        assert "Video" in whtml and "Links:" in whtml
        assert "clip.mp4" in whtml
        assert "work-order-sheet" in whtml

    # 4. Bulk Work PDF download uses 2x2 quarter-page grid (4 orders per A4 page)
    from pdf_generator import render_bulk_workpdf_html

    bulk_html = render_bulk_workpdf_html(
        [
            get_order_by_id("BULK01", db_path=db_path),
            get_order_by_id("BULK02", db_path=db_path),
            get_order_by_id("BULK01", db_path=db_path),
            get_order_by_id("BULK02", db_path=db_path),
            get_order_by_id("BULK01", db_path=db_path),
        ]
    )
    assert bulk_html.count('class="bulk-grid-page"') == 2
    assert bulk_html.count('class="bulk-quarter-card"') == 5
    assert "A4 landscape" in bulk_html
    assert "BULK01" in bulk_html
    assert "BULK02" in bulk_html

    bulk_resp = client.post("/api/orders/bulk-workpdf", json={"order_ids": ["BULK01", "BULK02"]})
    assert bulk_resp.status_code == 200
    assert bulk_resp.mimetype == "application/pdf"
    assert bulk_resp.data[:5] == b"%PDF-"


def test_shipping_tracker_statuses_cad_and_drive_photos(app_client, monkeypatch):
    client, _app, db_path, _pdf_dir = app_client
    png_bytes = _make_png_bytes((20, 120, 90))

    resp = client.post(
        "/api/orders",
        data={
            "order_id": "SHIP01",
            "customer_name": "Priya Patel",
            "dispatch_date": "2027-01-15",
            "product_type": "Ring",
            "product_sku": "SKU-SHIP-1",
            "quantity": "1",
            "metal_option": "14K Solid Gold",
            "metal_tone": "Yellow",
            "size_or_closure": "US 6",
            "main_image": (io.BytesIO(png_bytes), "hero_ship.png"),
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201

    # 1. Shipping page & sidebar link render properly
    ship_page = client.get("/shipping")
    assert ship_page.status_code == 200
    ship_html = ship_page.get_data(as_text=True)
    assert "Shipping &amp; Production Tracker" in ship_html
    assert "shipping.js" in ship_html
    assert 'href="/shipping"' in ship_html

    # 2. /api/orders returns main_image_url for the 75x75 thumbnail
    orders_data = client.get("/api/orders").get_json()
    ship_order = next(o for o in orders_data["orders"] if o["order_id"] == "SHIP01")
    assert ship_order["main_image_url"] == "/uploads/SHIP01/main_01_hero_ship.png"
    assert ship_order["shipping_status"] is None

    # 3. Set CAD No. + CAD status, then cycle through all shipping statuses
    cad_resp = client.patch(
        "/api/orders/SHIP01/shipping",
        json={"cad_image_no": "CAD-7788", "shipping_status": "CAD"},
    )
    assert cad_resp.status_code == 200
    cad_order = cad_resp.get_json()["order"]
    assert cad_order["shipping_status"] == "CAD"
    assert cad_order["item"]["cad_image_no"] == "CAD-7788"

    for next_status in [
        "Production",
        "Received from Production",
        "Shipped",
        "Fake Tracking",
        "Delivered",
        "Review",
    ]:
        st_resp = client.patch("/api/orders/SHIP01/shipping", json={"shipping_status": next_status})
        assert st_resp.status_code == 200
        assert st_resp.get_json()["order"]["shipping_status"] == next_status

    bad_resp = client.patch("/api/orders/SHIP01/shipping", json={"shipping_status": "UnknownStatus"})
    assert bad_resp.status_code == 400

    # 4. Upload shipping photos to Drive under customer name folder
    captured_calls = {}
    monkeypatch.setattr("app.get_drive_status", lambda: {"configured": True, "mode": "service_account", "detail": "ok"})

    def fake_upload_shipping_photos(customer_name, file_entries, **_kwargs):
        captured_calls["customer_name"] = customer_name
        captured_calls["count"] = len(file_entries)
        return {
            "drive_folder_id": "cust_folder_123",
            "drive_folder_link": "https://drive.google.com/drive/folders/cust_folder_123",
            "uploaded_files": [
                {
                    "filename": e["filename"],
                    "drive_file_id": f"file_{i}",
                    "drive_view_link": f"https://drive.google.com/file/d/file_{i}/view",
                }
                for i, e in enumerate(file_entries, start=1)
            ],
        }

    monkeypatch.setattr("app.upload_shipping_photos", fake_upload_shipping_photos)

    photo_resp = client.post(
        "/api/orders/SHIP01/shipping-photos",
        data={
            "photos": [
                (io.BytesIO(png_bytes), "finished_1.png"),
                (io.BytesIO(png_bytes), "finished_2.png"),
            ]
        },
        content_type="multipart/form-data",
    )
    assert photo_resp.status_code == 200
    photo_json = photo_resp.get_json()
    assert photo_json["success"] is True
    assert photo_json["drive_folder_link"] == "https://drive.google.com/drive/folders/cust_folder_123"
    assert captured_calls["customer_name"] == "Priya Patel"
    assert captured_calls["count"] == 2

    saved_after = get_order_by_id("SHIP01", db_path=db_path)
    assert saved_after["shipping_drive_folder_link"] == "https://drive.google.com/drive/folders/cust_folder_123"
    assert saved_after["shipping_status"] == "Review"
    assert saved_after["last_edited_by"] is not None
    assert saved_after["last_edited_at"] is not None

    # 5. Order History page displays CAD No. column, Edit/Save controls, 24h reminder, highlighted dates, and edit audit
    orders_html = client.get("/orders").get_data(as_text=True)
    assert "CAD No." in orders_html
    assert "Order &amp; Dispatch Date" in orders_html
    assert "CAD-7788" in orders_html
    assert "history-cad-edit-btn" in orders_html
    assert "order-date-pill" in orders_html
    assert "dispatch-date-pill" in orders_html
    assert "history-edit-audit" in orders_html
    assert "history-main-thumb" in orders_html
    assert "/uploads/SHIP01/main_01_hero_ship.png" in orders_html
    assert saved_after["last_edited_by"] in orders_html
    ship_js_latest = client.get("/static/js/shipping.js").get_data(as_text=True)
    assert "shipping-edit-audit" in ship_js_latest


def test_whatsapp_cad_24h_and_dispatch_5pm_reminders(app_client, tmp_path):
    from datetime import datetime, timedelta
    from database import get_connection
    from whatsapp_reminders import evaluate_due_reminders, process_store_reminders

    client, app, db_path, _pdf_dir = app_client
    now_dt = datetime(2026, 12, 23, 17, 15, 0)
    tomorrow_str = (now_dt.date() + timedelta(days=1)).isoformat()

    # Create two orders: REM01 (no CAD, dispatch tomorrow, not shipped), REM02 (has CAD, dispatch tomorrow, shipped)
    for oid, cname, cad, shipped in [
        ("REM01", "Meera Shah", "", False),
        ("REM02", "Karan Joshi", "CAD-99", True),
    ]:
        r = client.post(
            "/api/orders",
            data={
                "order_id": oid,
                "customer_name": cname,
                "dispatch_date": tomorrow_str,
                "product_type": "Ring",
                "product_sku": f"SKU-{oid}",
                "quantity": "1",
                "metal_option": "14K Solid Gold",
                "metal_tone": "Yellow",
                "size_or_closure": "US 6",
                "cad_image_no": cad,
            },
            content_type="multipart/form-data",
        )
        assert r.status_code == 201
        if shipped:
            client.patch(f"/api/orders/{oid}/shipping", json={"shipping_statuses": ["Shipped"]})

    # Backdate REM01 created_at to 25 hours ago
    old_ts = (now_dt - timedelta(hours=25)).strftime("%Y-%m-%d %H:%M:%S")
    with get_connection(db_path) as conn:
        conn.execute("UPDATE orders SET created_at = ? WHERE order_id = 'REM01'", (old_ts,))

    # Before 5 PM (16:30): CAD 24h reminder IS due, dispatch reminder is NOT yet due
    before_5pm = datetime(2026, 12, 23, 16, 30, 0)
    orders_before = client.get("/api/orders").get_json()["orders"]
    due_before = evaluate_due_reminders(orders_before, "DOD", now=before_5pm, dispatch_hour=17)
    assert len(due_before) == 1
    assert due_before[0]["reminder_type"] == "cad"
    assert due_before[0]["order_id"] == "REM01"
    assert "DOD" in due_before[0]["message"]
    assert "Meera Shah" in due_before[0]["message"]
    assert "No CAD Image" in due_before[0]["message"]

    # At/after 5 PM (17:15): both 24h CAD and 5 PM Dispatch Tomorrow reminders trigger for REM01 (and none for shipped REM02)
    sent_messages = []

    def fake_sender(msg, _cfg):
        sent_messages.append(msg)
        return True, "Sent (test)"

    cfg_path = str(tmp_path / "wa_cfg.json")
    log_path = str(tmp_path / "wa_log.json")
    res = process_store_reminders(
        [("DOD", db_path)],
        cfg_path,
        log_path,
        now=now_dt,
        sender_fn=fake_sender,
    )
    assert len(res["sent"]) == 2
    assert {item["reminder_type"] for item in res["sent"]} == {"cad", "dispatch"}
    assert len(sent_messages) == 2

    # Re-running does not send duplicate reminders
    res_again = process_store_reminders(
        [("DOD", db_path)],
        cfg_path,
        log_path,
        now=now_dt,
        sender_fn=fake_sender,
    )
    assert len(res_again["due"]) == 0
    assert len(sent_messages) == 2

    # Config & Run API endpoints work cleanly
    save_cfg_resp = client.post(
        "/api/whatsapp-reminders/config",
        json={"provider": "greenapi", "group_id": "120363000000@g.us", "dispatch_hour": 17},
    )
    assert save_cfg_resp.status_code == 200
    assert save_cfg_resp.get_json()["config"]["group_id"] == "120363000000@g.us"
    get_cfg_resp = client.get("/api/whatsapp-reminders/config")
    assert get_cfg_resp.status_code == 200
    assert "config" in get_cfg_resp.get_json()


def test_generated_pdfs_uploaded_to_drive_pdf_folder(app_client, monkeypatch):
    client, _app, _db_path, _pdf_dir = app_client
    captured_pdf_calls = []

    monkeypatch.setattr("app.get_drive_status", lambda: {"configured": True, "mode": "service_account", "detail": "ok"})
    monkeypatch.setattr(
        "app.upload_order_media",
        lambda order_id, entries, **_kw: [
            {
                "media_type": e["media_type"],
                "local_temp_path": e["local_temp_path"],
                "drive_file_id": "m1",
                "drive_view_link": "https://drive.google.com/file/d/m1/view",
                "drive_folder_link": f"https://drive.google.com/drive/folders/folder_{order_id}",
            }
            for e in entries
        ],
    )

    def fake_upload_pdf_files(pdf_paths, pdf_folder_name="PDF", **_kw):
        captured_pdf_calls.append({"paths": [os.path.basename(p) for p in pdf_paths], "folder": pdf_folder_name})
        return [
            {
                "filename": os.path.basename(p),
                "drive_file_id": f"pdf_{i}",
                "drive_view_link": f"https://drive.google.com/file/d/pdf_{i}/view",
                "drive_folder_link": "https://drive.google.com/drive/folders/pdf_folder_id",
            }
            for i, p in enumerate(pdf_paths, start=1)
        ]

    monkeypatch.setattr("app.upload_pdf_files", fake_upload_pdf_files)

    resp = client.post(
        "/api/orders",
        data={
            "order_id": "PDFDRV01",
            "customer_name": "Riya Verma",
            "product_type": "Ring",
            "product_sku": "SKU-PDF-1",
            "quantity": "1",
            "metal_option": "14K Solid Gold",
            "metal_tone": "Yellow",
            "size_or_closure": "US 6",
        },
        content_type="multipart/form-data",
    )
    assert resp.status_code == 201
    data = resp.get_json()
    assert len(captured_pdf_calls) == 1
    assert captured_pdf_calls[0]["folder"] == "PDF"
    assert "PDFDRV01_workpdf.pdf" in captured_pdf_calls[0]["paths"]
    assert "PDFDRV01_ourpdf.pdf" in captured_pdf_calls[0]["paths"]
    assert len(data["pdf_drive_links"]) == 2
    assert data["pdf_drive_links"][0]["drive_folder_link"] == "https://drive.google.com/drive/folders/pdf_folder_id"
