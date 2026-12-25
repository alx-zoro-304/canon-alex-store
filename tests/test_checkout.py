# -*- coding: utf-8 -*-
"""Checkout + payment flows: COD, demo card, wallet fail, instapay, tracking."""
import re
import sqlite3

import pytest

from conftest import post_form, post_json

PHONE = "01012345678"


def add(client, token, slug, qty=1):
    return post_json(client, "/cart/add", {"slug": slug, "qty": qty}, token=token)


def order_db(app):
    conn = sqlite3.connect(app.config["DATABASE"])
    conn.row_factory = sqlite3.Row
    return conn


def get_order(conn, order_number):
    return conn.execute("SELECT * FROM orders WHERE order_number=?", (order_number,)).fetchone()


def test_cod_order_lifecycle(client, csrf, app):
    add(client, csrf, "canon-pixma-g3430")
    data = {"customer_name": "أحمد محمد", "phone": PHONE, "email": "a@example.com",
            "governorate": "الالإسكندرية", "city": "الإسكندرية", "address": "شارع فوزي معاذ",
            "notes": "", "shipping_provider": "pickup", "payment_method": "cod", "terms": "1",
            "_csrf": csrf}
    data["governorate"] = "الإسكندرية"
    r = client.post("/checkout", data=data)
    assert r.status_code == 302, r.get_data(as_text=True)
    loc = r.headers["Location"]
    m = re.search(r"/order/(CA-\d+-[\w-]+)", loc)
    assert m, loc
    order_number = m.group(1)
    # order detail with token
    token = re.search(r"token=([^&]+)", loc)
    r = client.get(f"/order/{order_number}?token={token.group(1)}")
    assert r.status_code == 200
    assert order_number.encode() in r.data
    conn = order_db(app)
    row = get_order(conn, order_number)
    assert row["payment_method"] == "cod"
    assert row["payment_status"] == "pending"
    # tracking by phone
    r = client.post("/track", data={"order": order_number, "phone": PHONE, "_csrf": csrf})
    assert r.status_code in (200, 302)
    conn.close()


def test_checkout_requires_terms(client, csrf):
    add(client, csrf, "canon-pixma-g3430")
    data = {"customer_name": "أحمد محمد", "phone": PHONE,
            "governorate": "الإسكندرية", "city": "الإسكندرية", "address": "شارع فوزي معاذ",
            "shipping_provider": "pickup", "payment_method": "cod", "_csrf": csrf}
    r = client.post("/checkout", data=data)
    assert r.status_code == 400
    assert "الشروط".encode() in r.data


def test_demo_card_flow(client, csrf):
    add(client, csrf, "canon-pixma-g3430")
    data = {"customer_name": "أحمد محمد", "phone": PHONE, "email": "a@example.com",
            "governorate": "الإسكندرية", "city": "الإسكندرية", "address": "شارع فوزي معاذ",
            "notes": "", "shipping_provider": "aramex", "payment_method": "card", "terms": "1",
            "_csrf": csrf}
    r = client.post("/checkout", data=data)
    assert r.status_code == 302
    loc = r.headers["Location"]
    assert "/pay/CA-" in loc, loc
    r = client.get(loc)
    assert r.status_code == 200
    # simulate demo gateway success
    r = client.post(loc.split("?")[0] + "/demo", data={"result": "success", "_csrf": csrf})
    assert r.status_code == 302
    loc2 = r.headers["Location"]
    r = client.get(loc2)
    assert r.status_code == 200
    assert "مدفوع".encode() in r.data or "مدفوع".encode() in r.data


def test_wallet_payment_fail_then_retry(client, csrf):
    add(client, csrf, "canon-pixma-g3430")
    data = {"customer_name": "أحمد محمد", "phone": PHONE, "email": "a@example.com",
            "governorate": "الإسكندرية", "city": "الإسكندرية", "address": "شارع فوزي معاذ",
            "notes": "", "shipping_provider": "pickup", "payment_method": "wallet",
            "wallet_phone": PHONE, "terms": "1", "_csrf": csrf}
    r = client.post("/checkout", data=data)
    assert r.status_code == 302
    loc = r.headers["Location"]
    assert "/pay/CA-" in loc, loc
    pay_url = loc.split("?")[0]
    r = client.get(pay_url)
    assert r.status_code == 200
    r = client.post(pay_url + "/demo", data={"result": "fail", "_csrf": csrf})
    assert r.status_code == 302
    loc2 = r.headers["Location"]
    r = client.get(loc2)
    assert r.status_code == 200
    assert "retry".encode() in r.data.lower() or "إعادة" in r.get_data(as_text=True)
