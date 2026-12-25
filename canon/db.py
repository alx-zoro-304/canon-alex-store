# -*- coding: utf-8 -*-
"""SQLite database layer for Canon Alex store."""
from __future__ import annotations

import json
import os
import secrets
import sqlite3
from pathlib import Path

from flask import g
from werkzeug.security import generate_password_hash

from . import seed_data

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("CANON_DB", str(BASE_DIR / "data" / "canon.db")))
SECRET_PATH = BASE_DIR / "data" / "secret_key"

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    parent_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    icon TEXT NOT NULL DEFAULT 'tag',
    description TEXT NOT NULL DEFAULT '',
    tagline TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_featured INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    short_desc TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    price_minor INTEGER NOT NULL DEFAULT 0,
    compare_at_minor INTEGER,
    condition TEXT NOT NULL DEFAULT 'new',
    technology TEXT NOT NULL DEFAULT '',
    color_mode TEXT NOT NULL DEFAULT '',
    functions TEXT NOT NULL DEFAULT '[]',
    connectivity TEXT NOT NULL DEFAULT '[]',
    authenticity TEXT NOT NULL DEFAULT '',
    specs TEXT NOT NULL DEFAULT '[]',
    highlights TEXT NOT NULL DEFAULT '[]',
    stock_quantity INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    is_featured INTEGER NOT NULL DEFAULT 0,
    is_best_seller INTEGER NOT NULL DEFAULT 0,
    is_new_arrival INTEGER NOT NULL DEFAULT 0,
    highlight TEXT NOT NULL DEFAULT '',
    primary_category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
);

CREATE TABLE IF NOT EXISTS product_categories (
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
    PRIMARY KEY (product_id, category_id)
);

CREATE TABLE IF NOT EXISTS product_images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    path TEXT NOT NULL,
    alt TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS printer_models (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    series TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS product_models (
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    model_id INTEGER NOT NULL REFERENCES printer_models(id) ON DELETE CASCADE,
    PRIMARY KEY (product_id, model_id)
);

CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    author TEXT NOT NULL,
    rating INTEGER NOT NULL DEFAULT 5,
    title TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    is_approved INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
);

CREATE TABLE IF NOT EXISTS coupons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,
    type TEXT NOT NULL DEFAULT 'percent',
    value INTEGER NOT NULL DEFAULT 0,
    min_order_minor INTEGER NOT NULL DEFAULT 0,
    max_discount_minor INTEGER,
    max_uses INTEGER NOT NULL DEFAULT 0,
    used_count INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    description TEXT NOT NULL DEFAULT '',
    expires_at TEXT
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_number TEXT UNIQUE NOT NULL DEFAULT '',
    customer_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    email TEXT NOT NULL DEFAULT '',
    governorate TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    address TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    wallet_phone TEXT NOT NULL DEFAULT '',
    subtotal_minor INTEGER NOT NULL DEFAULT 0,
    discount_minor INTEGER NOT NULL DEFAULT 0,
    shipping_minor INTEGER NOT NULL DEFAULT 0,
    cod_fee_minor INTEGER NOT NULL DEFAULT 0,
    total_minor INTEGER NOT NULL DEFAULT 0,
    coupon_code TEXT NOT NULL DEFAULT '',
    shipping_method TEXT NOT NULL DEFAULT 'delivery',
    shipping_provider TEXT NOT NULL DEFAULT '',
    shipping_eta TEXT NOT NULL DEFAULT '',
    payment_method TEXT NOT NULL DEFAULT 'cod',
    payment_provider TEXT NOT NULL DEFAULT 'manual',
    payment_status TEXT NOT NULL DEFAULT 'pending',
    order_status TEXT NOT NULL DEFAULT 'pending',
    payment_ref TEXT NOT NULL DEFAULT '',
    tracking_number TEXT NOT NULL DEFAULT '',
    carrier TEXT NOT NULL DEFAULT '',
    carrier_shipment_id TEXT NOT NULL DEFAULT '',
    tracking_url TEXT NOT NULL DEFAULT '',
    access_token TEXT NOT NULL DEFAULT '',
    stock_released INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
);

CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    slug TEXT NOT NULL DEFAULT '',
    image TEXT NOT NULL DEFAULT '',
    unit_price_minor INTEGER NOT NULL DEFAULT 0,
    qty INTEGER NOT NULL DEFAULT 1,
    line_total_minor INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS order_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    kind TEXT NOT NULL DEFAULT 'order',
    status TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
);

CREATE TABLE IF NOT EXISTS payment_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    provider TEXT NOT NULL DEFAULT 'demo',
    provider_ref TEXT NOT NULL DEFAULT '',
    amount_minor INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',
    method TEXT NOT NULL DEFAULT '',
    raw TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    phone TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    subject TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
);

CREATE TABLE IF NOT EXISTS subscribers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
);

CREATE TABLE IF NOT EXISTS admin_users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
);

CREATE TABLE IF NOT EXISTS governorates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    zone TEXT NOT NULL DEFAULT '',
    aramex_minor INTEGER NOT NULL DEFAULT 0,
    bosta_minor INTEGER NOT NULL DEFAULT 0,
    egypt_post_minor INTEGER NOT NULL DEFAULT 0,
    eta_min INTEGER NOT NULL DEFAULT 2,
    eta_max INTEGER NOT NULL DEFAULT 4,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX IF NOT EXISTS idx_products_active ON products(is_active);
CREATE INDEX IF NOT EXISTS idx_orders_created ON orders(created_at);
CREATE INDEX IF NOT EXISTS idx_order_items_order ON order_items(order_id);
CREATE INDEX IF NOT EXISTS idx_events_order ON order_events(order_id);
"""


def connect(path: str | Path | None = None) -> sqlite3.Connection:
    path = str(path or DB_PATH)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        g.db = connect()
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def get_secret_key() -> str:
    env = os.environ.get("SECRET_KEY")
    if env:
        return env
    SECRET_PATH.parent.mkdir(parents=True, exist_ok=True)
    if SECRET_PATH.exists():
        return SECRET_PATH.read_text().strip()
    key = secrets.token_hex(32)
    SECRET_PATH.write_text(key)
    try:
        SECRET_PATH.chmod(0o600)
    except OSError:
        pass
    return key


def _find_images(slug: str) -> list[dict]:
    base = BASE_DIR / "canon" / "static" / "products" / slug
    if not base.exists():
        return []
    files = sorted([p for p in base.iterdir() if p.suffix.lower() in (".webp", ".jpg", ".jpeg", ".png")],
                   key=lambda p: int("".join(c for c in p.stem if c.isdigit()) or 0))
    return [{"path": f"products/{slug}/{p.name}", "alt": slug, "sort_order": i} for i, p in enumerate(files)]


def seed(conn: sqlite3.Connection, reset: bool = False) -> None:
    """Create schema and insert curated data (idempotent unless reset=True)."""
    if reset:
        for table in ("order_events", "order_items", "payment_transactions", "orders", "reviews",
                      "product_models", "product_images", "product_categories", "products",
                      "printer_models", "categories", "coupons", "governorates", "messages",
                      "subscribers", "settings", "admin_users"):
            conn.execute(f"DROP TABLE IF EXISTS {table}")
        conn.commit()
    conn.executescript(SCHEMA)

    # --- settings ---
    for key, value in seed_data.SETTINGS.items():
        conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (key, value))

    # --- admin user ---
    if not conn.execute("SELECT 1 FROM admin_users LIMIT 1").fetchone():
        username = os.environ.get("ADMIN_USERNAME", "admin")
        password = os.environ.get("ADMIN_PASSWORD", "canon1234")
        conn.execute("INSERT INTO admin_users(username, password_hash) VALUES (?, ?)",
                     (username, generate_password_hash(password)))

    # --- categories (parents first) ---
    for cat in seed_data.CATEGORIES:
        if cat["parent"]:
            continue
        conn.execute(
            "INSERT OR IGNORE INTO categories(slug, name, parent_id, icon, description, tagline, sort_order, is_featured) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (cat["slug"], cat["name"], None, cat.get("icon", "tag"), cat.get("description", ""),
             cat.get("tagline", ""), cat.get("sort", 0), 1 if cat.get("featured") else 0),
        )
    for cat in seed_data.CATEGORIES:
        if not cat["parent"]:
            continue
        parent = conn.execute("SELECT id FROM categories WHERE slug=?", (cat["parent"],)).fetchone()
        conn.execute(
            "INSERT OR IGNORE INTO categories(slug, name, parent_id, icon, description, tagline, sort_order, is_featured) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (cat["slug"], cat["name"], parent["id"] if parent else None, cat.get("icon", "tag"),
             cat.get("description", ""), cat.get("tagline", ""), cat.get("sort", 0), 1 if cat.get("featured") else 0),
        )
    cat_ids = {r["slug"]: r["id"] for r in conn.execute("SELECT id, slug FROM categories")}

    # --- printer models ---
    for m in seed_data.PRINTER_MODELS:
        conn.execute("INSERT OR IGNORE INTO printer_models(key, name, series) VALUES (?,?,?)",
                     (m["key"], m["name"], m["series"]))
    model_ids = {r["key"]: r["id"] for r in conn.execute("SELECT id, key FROM printer_models")}

    # --- products ---
    for idx, p in enumerate(seed_data.PRODUCTS):
        existing = conn.execute("SELECT id FROM products WHERE slug=?", (p["slug"],)).fetchone()
        if existing:
            continue
        cats = p["categories"]
        primary_cat = cat_ids.get(cats[0]) if cats else None
        cur = conn.execute(
            """INSERT INTO products(slug, name, short_desc, description, price_minor, compare_at_minor,
                   condition, technology, color_mode, functions, connectivity, authenticity, specs, highlights,
                   stock_quantity, is_active, is_featured, is_best_seller, is_new_arrival, highlight,
                   primary_category_id)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                p["slug"], p["name"], p.get("short_desc", ""), p.get("description", ""),
                int(p["price"] * 100), int(p["compare_at"] * 100) if p.get("compare_at") else None,
                p.get("condition", "new"), p.get("technology", ""), p.get("color_mode", ""),
                json.dumps(p.get("functions", []), ensure_ascii=False),
                json.dumps(p.get("connectivity", []), ensure_ascii=False),
                p.get("authenticity", ""),
                json.dumps([[a, b] for a, b in p.get("specs", [])], ensure_ascii=False),
                json.dumps(p.get("highlights", []), ensure_ascii=False),
                int(p.get("stock", 0)), 1,
                1 if p.get("is_featured") else 0,
                1 if p["slug"] in seed_data.BEST_SELLER_ORDER else 0,
                1 if p["slug"] in seed_data.NEW_ARRIVAL_ORDER else 0,
                p.get("highlight", ""), primary_cat,
            ),
        )
        pid = cur.lastrowid
        for cslug in cats:
            if cslug in cat_ids:
                conn.execute("INSERT OR IGNORE INTO product_categories(product_id, category_id) VALUES (?,?)",
                             (pid, cat_ids[cslug]))
        for im in _find_images(p["slug"]):
            conn.execute("INSERT INTO product_images(product_id, path, alt, sort_order) VALUES (?,?,?,?)",
                         (pid, im["path"], p["name"], im["sort_order"]))
        for mkey in seed_data.PRODUCT_MODELS.get(p["slug"], []):
            if mkey in model_ids:
                conn.execute("INSERT OR IGNORE INTO product_models(product_id, model_id) VALUES (?,?)",
                             (pid, model_ids[mkey]))

    # Stagger created_at so "newest" ordering shows new arrivals in the live-store order.
    for i, slug in enumerate(seed_data.NEW_ARRIVAL_ORDER):
        conn.execute("UPDATE products SET created_at=? WHERE slug=?",
                     (f"2026-12-{20 - i:02d} 10:00:00", slug))

    # --- governorates ---
    for name, zone, aramex, bosta, egypt_post, eta_min, eta_max in seed_data.GOVERNORATES:
        conn.execute(
            "INSERT OR IGNORE INTO governorates(name, zone, aramex_minor, bosta_minor, egypt_post_minor, eta_min, eta_max) "
            "VALUES (?,?,?,?,?,?,?)",
            (name, zone, aramex * 100, bosta * 100, egypt_post * 100, eta_min, eta_max),
        )

    # --- coupons ---
    for c in seed_data.COUPONS:
        conn.execute(
            "INSERT OR IGNORE INTO coupons(code, type, value, min_order_minor, max_discount_minor, max_uses, is_active, description) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (c["code"], c["type"], c["value"], c["min_order"] * 100,
             c["max_discount"] * 100 if c.get("max_discount") else None,
             c.get("max_uses", 0), 1, c.get("description", "")),
        )
    conn.commit()


def init_db(reset: bool = False, path: str | Path | None = None) -> None:
    conn = connect(path)
    try:
        seed(conn, reset=reset)
    finally:
        conn.close()


if __name__ == "__main__":
    import sys

    init_db(reset="--reset" in sys.argv)
    print(f"Database ready at {DB_PATH}")
