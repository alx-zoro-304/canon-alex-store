# -*- coding: utf-8 -*-
"""Admin auth + CRUD smoke tests."""
import sqlite3

import pytest

from conftest import fresh_csrf, post_json


def login(client, csrf):
    r = client.post("/admin/login", data={"username": "admin", "password": "canon1234", "_csrf": csrf})
    assert r.status_code in (200, 302)


def test_admin_login_required(client):
    r = client.get("/admin/")
    assert r.status_code == 302
    assert "/admin/login" in r.headers["Location"]


def test_admin_wrong_password(client, csrf):
    r = client.post("/admin/login", data={"username": "admin", "password": "wrong", "_csrf": csrf})
    assert r.status_code == 200
    assert "غير" in r.get_data(as_text=True)


def test_admin_login_and_dashboard(client, csrf):
    r = client.post("/admin/login", data={"username": "admin", "password": "wrong", "_csrf": csrf})
    assert r.status_code == 200
    login(client, csrf)
    r = client.get("/admin/")
    assert r.status_code == 200


def test_admin_pages(client, csrf):
    login(client, csrf)
    for path in ("/admin/", "/admin/products", "/admin/categories", "/admin/coupons",
                 "/admin/reviews", "/admin/messages", "/admin/settings"):
        r = client.get(path)
        assert r.status_code == 200, path


def test_admin_product_create(client, csrf):
    login(client, csrf)
    tok = fresh_csrf(client)
    data = {"name": "طابع مختبر تجريبي", "slug": "test-printer-x", "short_desc": "desc",
            "price": "500000", "stock_quantity": "5", "is_active": "1",
            "categories": ["new-printers"], "_csrf": tok}
    r = client.post("/admin/products/new", data=data)
    assert r.status_code in (200, 302), r.get_data(as_text=True)
    # verify product exists
    import sqlite3 as s3
    conn = s3.connect("file:" + client.application.config["DATABASE"] + "?mode=ro", uri=True)
    conn.row_factory = s3.Row
    n = conn.execute("SELECT COUNT(*) c FROM products WHERE slug='test-printer-x'").fetchone()["c"]
    assert n == 1


def test_admin_product_delete(client, csrf):
    login(client, csrf)
    import sqlite3 as s3
    dbp = client.application.config["DATABASE"]
    conn = s3.connect(dbp)
    conn.row_factory = s3.Row
    row = conn.execute("SELECT id FROM products WHERE slug='test-printer-x'").fetchone()
    if not row:
        pytest.skip("product missing")
    pid = row["id"]
    r = client.post(f"/admin/products/{pid}/delete", data={"_csrf": csrf})
    assert r.status_code in (200, 302)
    conn.close()


def test_admin_order_status_and_ship(client, csrf, app):
    # create an order via the checkout flow
    from conftest import fresh_csrf, post_json as pj
    client.get("/")
    with client.session_transaction() as sess:
        csrf_tok = sess["_csrf"]
    r = pj(client, "/cart/add", {"slug": "canon-pixma-g3430", "qty": 1}, token=csrf_tok)
    data = {"customer_name": "أحمد محمد", "phone": "01012345678",
            "governorate": "الإسكندرية", "city": "الإسكندرية", "address": "شارع فوزي معاذ",
            "shipping_provider": "pickup", "payment_method": "cod", "terms": "1", "_csrf": csrf_tok}
    r = client.post("/checkout", data=data)
    assert r.status_code == 302
    login(client, csrf)
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 1").fetchone()
    oid = row["id"]
    tok = fresh_csrf(client)
    r = client.post(f"/admin/orders/{oid}/status", data={"status": "shipped", "_csrf": tok})
    assert r.status_code in (200, 302)
    r = client.post(f"/admin/orders/{oid}/ship", data={"provider": "bosta", "simulate": "1", "_csrf": tok})
    assert r.status_code in (200, 302)
    conn.close()
