# -*- coding: utf-8 -*-
"""Catalogue integrity: 25 products, prices match source, main pages render."""
import json
import sqlite3

import pytest

SOURCE = "/home/zoro/canon-alex-redesign/source/products_site.json"


@pytest.fixture()
def db_path(app):
    return app.config["DATABASE"]


@pytest.fixture()
def db(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


@pytest.fixture()
def source_products():
    with open(SOURCE, encoding="utf-8") as f:
        return json.load(f)


def test_product_count_is_25(db):
    n = db.execute("SELECT COUNT(*) c FROM products").fetchone()["c"]
    assert n == 25


def test_products_match_source(source_products, db):
    rows = db.execute("SELECT * FROM products").fetchall()
    assert len(rows) == len(source_products) == 25
    for row in rows:
        src = next((s for s in source_products if s["slug"] == row["slug"]), None)
        assert src is not None, row["slug"]
        assert row["price_minor"] == src["price_minor"]
        assert row["price_minor"] == src["price_minor"]


def test_home_renders(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "الرئيسية".encode() in r.data


def test_shop(client):
    r = client.get("/shop")
    assert r.status_code == 200


def test_category_pages(client):
    for slug in ("printers", "new-printers", "used-printers", "color-printers", "mono-printers",
                 "inks", "maintenance-kits"):
        r = client.get(f"/category/{slug}")
        assert r.status_code == 200, slug


def test_search(client):
    r = client.get("/search?q=G3430")
    assert r.status_code == 200


def test_finder(client):
    assert client.get("/finder").status_code == 200
    r = client.get("/finder?model=g3410")
    assert r.status_code == 200


def test_product_page(client):
    r = client.get("/product/canon-pixma-g3430")
    assert r.status_code == 200


def test_offers_compare_wishlist_cart(client):
    for path in ("/offers", "/compare", "/wishlist", "/cart", "/track"):
        r = client.get(path)
        assert r.status_code == 200, path


def test_api_search(client):
    r = client.get("/api/search?q=G3430")
    assert r.status_code == 200
    data = r.get_json()
    assert data["ok"] is True
    assert len(data["products"]) > 0


def test_api_products(client):
    r = client.get("/api/products?slugs=canon-pixma-g3430")
    assert r.status_code == 200
    assert r.get_json()["ok"] is True
