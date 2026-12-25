# -*- coding: utf-8 -*-
"""Cart flows: add/update/remove, coupon, pricing, shipping quote API."""
import json

import pytest

from conftest import post_json


def add(client, token, slug, qty=1, **extra):
    payload = {"slug": slug, "qty": qty}
    payload.update(extra)
    return post_json(client, "/cart/add", payload, token=token)


def test_add_to_cart_json(client, csrf):
    r = add(client, csrf, "canon-pixma-g3430")
    assert r.status_code == 200
    data = r.get_json()
    assert data["ok"] is True
    assert data["count"] == 1
    assert data["items"][0]["slug"] == "canon-pixma-g3430"


def test_add_missing_product_fails(client, csrf):
    r = add(client, csrf, "no-such-product")
    assert r.status_code == 400
    assert r.get_json()["ok"] is False


def test_cart_view_and_api(client, csrf):
    add(client, csrf, "canon-pixma-g3430")
    r = client.get("/cart")
    assert r.status_code == 200
    r = client.get("/api/cart")
    assert r.status_code == 200
    data = r.get_json()
    assert data["ok"] is True
    assert data["count"] == 1


def test_update_qty(client, csrf):
    add(client, csrf, "canon-pixma-g3430")
    r = post_json(client, "/cart/update", {"slug": "canon-pixma-g3430", "qty": 3}, token=csrf)
    assert r.status_code == 200
    data = r.get_json()
    assert data["ok"] is True
    assert data["count"] == 3


def test_remove_item(client, csrf):
    add(client, csrf, "canon-pixma-g3430")
    r = post_json(client, "/cart/remove", {"slug": "canon-pixma-g3430"}, token=csrf)
    assert r.status_code == 200
    data = r.get_json()
    assert data["count"] == 0


def test_coupon_canonical(client, csrf):
    add(client, csrf, "canon-pixma-g3430")
    r = post_json(client, "/cart/coupon", {"code": "CANON5"}, token=csrf)
    assert r.status_code == 200
    data = r.get_json()
    assert data["ok"] is True
    assert data["discount_minor"] > 0


def test_coupon_invalid(client, csrf):
    add(client, csrf, "canon-pixma-g3430")
    r = post_json(client, "/cart/coupon", {"code": "NOPE"}, token=csrf)
    assert r.status_code == 400
    assert r.get_json()["ok"] is False


def test_coupon_remove(client, csrf):
    add(client, csrf, "canon-pixma-g3430")
    post_json(client, "/cart/coupon", {"code": "CANON5"}, token=csrf)
    r = post_json(client, "/cart/coupon/remove", {}, token=csrf)
    assert r.status_code == 200
    data = r.get_json()
    assert not data["coupon_code"]


def test_csrf_required(client, csrf):
    r = client.post("/cart/add", json={"slug": "canon-pixma-g3430", "qty": 1})
    assert r.status_code == 400


def test_shipping_quote_api(client):
    r = client.get("/api/shipping-quote?governorate=الإسكندرية&provider=aramex&payable_minor=500000")
    assert r.status_code == 200
    data = r.get_json()
    assert data["ok"] is True
    assert data["selected"] == "aramex"
    assert data["total_minor"] >= 500000


def test_csrf_header_accepted(client, csrf):
    r = client.post("/cart/add", json={"slug": "canon-pixma-g3430", "qty": 1},
                     headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200
    assert r.get_json()["ok"] is True
