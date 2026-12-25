# -*- coding: utf-8 -*-
"""Business rules for Canon Alex: catalogue queries, cart, coupons, shipping rates, orders."""
from __future__ import annotations

import json
import re
import secrets
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

# ---------------------------------------------------------------------------
# Labels & constants
# ---------------------------------------------------------------------------
CONDITIONS = {"new": "جديد", "used": "استعمال خارج (كسر زيرو)"}
TECHNOLOGIES = {
    "inkjet": "برنتر حبر مستمر",
    "laser": "برنتر ليزر",
    "ink": "أحبار",
    "toner": "خرطوشة ليزر",
    "ink-cartridge": "خرطوشة حبر",
    "part": "قطعة غيار / صيانة",
}
COLOR_MODES = {"color": "ألوان", "mono": "أبيض وأسود"}
FUNCTIONS = {"print": "طباعة", "scan": "سكانر", "copy": "تصوير", "fax": "فاكس"}
CONNECTIVITY = {"wifi": "Wi-Fi", "usb": "USB", "network": "Network (شبكة)"}
AUTHENTICITY = {"original": "أصلي", "compatible": "متوافق"}

CARRIERS: dict[str, dict[str, Any]] = {
    "aramex": {
        "label": "أرامكس",
        "desc": "شحن سريع لباب البيت",
        "field": "aramex_minor",
        "tracking_url": "https://www.aramex.com/eg/en/track/shipments?ShipmentNumber={tracking}",
        "prefix": "ARX",
    },
    "bosta": {
        "label": "بوبسطة",
        "desc": "شحن سريع بتتبع لحظي",
        "field": "bosta_minor",
        "tracking_url": "",
        "prefix": "BST",
    },
    "egypt_post": {
        "label": "البريد المصري",
        "desc": "الشحن الاقتصادي الرسمي",
        "field": "egypt_post_minor",
        "tracking_url": "",
        "prefix": "EP",
    },
    "pickup": {
        "label": "استلام من الفرع",
        "desc": "من فرع Canon Alex – سموحة، الإسكندرية",
        "field": None,
        "tracking_url": "",
        "prefix": "PKP",
    },
}

PAYMENT_METHODS: dict[str, dict[str, str]] = {
    "card": {"label": "بطاقة ائتمان / خصم", "desc": "فيزا – ماستركارد – ميزة عبر بوابة دفع آمنة", "icon": "card"},
    "wallet": {"label": "محفظة إلكترونية", "desc": "فودافون كاش والمحافظ الإلكترونية", "icon": "wallet"},
    "instapay": {"label": "إنستاباي / تحويل بنكي", "desc": "تحويل على حساب الشركة وتأكيد يدوي سريع", "icon": "bank"},
    "cod": {"label": "الدفع عند الاستلام", "desc": "ادفع كاش للمندوب عند وصول الطلب", "icon": "cash"},
}

ORDER_STATUSES = {
    "pending": "قيد المراجعة",
    "confirmed": "تم التأكيد",
    "processing": "قيد التجهيز",
    "shipped": "تم الشحن",
    "delivered": "تم التسليم",
    "cancelled": "ملغي",
}
PAYMENT_STATUSES = {
    "pending": "بانتظار الدفع",
    "paid": "مدفوع",
    "failed": "فشل الدفع",
    "refunded": "تم الاسترداد",
}
SHIPPING_EVENTS = [
    ("shipped", "تم تجهيز الشحنة وتسليمها لشركة الشحن"),
    ("in_transit", "الشحنة في الطريق إلى محافظة التسليم"),
    ("out_for_delivery", "الشحنة مع مندوب التوصيل"),
    ("delivered", "تم تسليم الطلب بنجاح"),
]

# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------
AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس",
             "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def money(minor: int | None) -> str:
    """Format minor units (piasters) as Egyptian pounds: 7,900 ج.م"""
    if minor is None:
        return ""
    value = Decimal(int(minor)) / Decimal(100)
    if value == value.to_integral_value():
        s = f"{int(value):,}"
    else:
        s = f"{value:,.2f}"
    return f"{s} ج.م"


def money_plain(minor: int | None) -> str:
    if minor is None:
        return ""
    value = Decimal(int(minor)) / Decimal(100)
    return f"{int(value):,}" if value == value.to_integral_value() else f"{value:,.2f}"


def parse_minor(text: str | None) -> int:
    """Parse an EGP amount typed by admin ('7900', '7,900.50') into minor units."""
    if text is None:
        return 0
    cleaned = re.sub(r"[^\d.]", "", str(text).replace("٫", "."))
    if not cleaned:
        return 0
    try:
        return int((Decimal(cleaned) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except Exception:
        return 0


def to_cairo(dt_str: str | None) -> str:
    """Format a UTC SQLite timestamp into a friendly Cairo date-time in Arabic."""
    if not dt_str:
        return ""
    try:
        from zoneinfo import ZoneInfo
        raw = dt_str.replace("T", " ").split(".")[0]
        dt = datetime.strptime(raw[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        dt = dt.astimezone(ZoneInfo("Africa/Cairo"))
        hour = dt.hour % 12 or 12
        suffix = "ص" if dt.hour < 12 else "م"
        return f"{dt.day} {AR_MONTHS[dt.month - 1]} {dt.year} – {hour}:{dt.minute:02d} {suffix}"
    except Exception:
        return dt_str


def date_short(dt_str: str | None) -> str:
    if not dt_str:
        return ""
    try:
        from zoneinfo import ZoneInfo
        raw = dt_str.replace("T", " ").split(".")[0]
        dt = datetime.strptime(raw[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        dt = dt.astimezone(ZoneInfo("Africa/Cairo"))
        return f"{dt.day} {AR_MONTHS[dt.month - 1]} {dt.year}"
    except Exception:
        return dt_str or ""


def stars(rating: float) -> str:
    """Return 5-char representation: full ★ / half / empty ☆ (used in aria labels)."""
    full = int(round(rating))
    return "★" * full + "☆" * (5 - full)


def normalize_phone(raw: str | None) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("0020"):
        digits = digits[2:]
    if digits.startswith("20") and len(digits) == 12:
        digits = "0" + digits[2:]
    if digits.startswith("1") and len(digits) == 10:
        digits = "0" + digits
    return digits


def valid_phone(raw: str | None) -> bool:
    return bool(re.match(r"^01[0125]\d{8}$", normalize_phone(raw)))


def phone_display(raw: str | None) -> str:
    digits = normalize_phone(raw)
    if len(digits) == 11:
        return f"{digits[:4]} {digits[4:7]} {digits[7:]}"
    if len(digits) == 10 and digits.startswith("3"):
        return f"03 {digits[1:4]} {digits[4:]}"
    return raw or ""


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
def get_settings(db: sqlite3.Connection) -> dict[str, str]:
    try:
        from flask import g
        if "settings" in g:
            return g.settings
    except Exception:
        pass
    data = {r["key"]: r["value"] for r in db.execute("SELECT key, value FROM settings")}
    try:
        from flask import g
        g.settings = data
    except Exception:
        pass
    return data


def setting(db: sqlite3.Connection, key: str, default: str = "") -> str:
    return get_settings(db).get(key, default)


def setting_int(db: sqlite3.Connection, key: str, default: int = 0) -> int:
    try:
        return int(float(get_settings(db).get(key) or default))
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# Catalogue queries
# ---------------------------------------------------------------------------
def row_product(row: sqlite3.Row) -> dict[str, Any] | None:
    if row is None:
        return None
    p = dict(row)
    for field in ("functions", "connectivity", "specs", "highlights"):
        try:
            p[field] = json.loads(p.get(field) or "[]")
        except Exception:
            p[field] = []
    return p


def get_categories(db: sqlite3.Connection, include_inactive: bool = False) -> list[dict]:
    rows = db.execute(
        "SELECT * FROM categories" + ("" if include_inactive else " WHERE is_active=1") +
        " ORDER BY sort_order, id"
    ).fetchall()
    cats = [dict(r) for r in rows]
    by_parent: dict[int | None, list[dict]] = {}
    for c in cats:
        by_parent.setdefault(c["parent_id"], []).append(c)
    for c in cats:
        c["children"] = by_parent.get(c["id"], [])
    return cats


def category_tree(db: sqlite3.Connection) -> list[dict]:
    cats = get_categories(db)
    return [c for c in cats if c["parent_id"] is None]


def get_category(db: sqlite3.Connection, slug: str) -> dict | None:
    row = db.execute("SELECT * FROM categories WHERE slug=? AND is_active=1", (slug,)).fetchone()
    return dict(row) if row else None


def category_descendants(db: sqlite3.Connection, slug: str) -> list[int]:
    cats = get_categories(db)
    target = next((c for c in cats if c["slug"] == slug), None)
    if not target:
        return []
    ids = [target["id"]]
    for child in target.get("children", []):
        ids.append(child["id"])
    return ids


def category_counts(db: sqlite3.Connection) -> dict[str, int]:
    """Active product counts per category slug, rolled up into parents."""
    cats = get_categories(db)
    direct = {
        r["slug"]: r["c"] for r in db.execute(
            "SELECT c.slug, COUNT(DISTINCT p.id) c FROM categories c "
            "JOIN product_categories pc ON pc.category_id=c.id "
            "JOIN products p ON p.id=pc.product_id AND p.is_active=1 GROUP BY c.id"
        )
    }
    by_parent: dict = {}
    for c in cats:
        by_parent.setdefault(c["parent_id"], []).append(c)

    def total(cat: dict) -> int:
        return direct.get(cat["slug"], 0) + sum(total(ch) for ch in by_parent.get(cat["id"], []))

    return {c["slug"]: total(c) for c in cats}


def _attach_images(db: sqlite3.Connection, products: list[dict]) -> list[dict]:
    if not products:
        return products
    ids = [p["id"] for p in products]
    marks = ",".join("?" for _ in ids)
    imgs = db.execute(
        f"SELECT * FROM product_images WHERE product_id IN ({marks}) ORDER BY sort_order, id", ids
    ).fetchall()
    by_pid: dict[int, list[dict]] = {}
    for im in imgs:
        by_pid.setdefault(im["product_id"], []).append(dict(im))
    ratings = {
        r["product_id"]: (r["avg_rating"], r["cnt"])
        for r in db.execute(
            f"SELECT product_id, AVG(rating) avg_rating, COUNT(*) cnt FROM reviews "
            f"WHERE is_approved=1 AND product_id IN ({marks}) GROUP BY product_id", ids
        )
    }
    cats_rows = db.execute(
        f"SELECT pc.product_id, c.slug, c.name FROM product_categories pc JOIN categories c ON c.id=pc.category_id "
        f"WHERE pc.product_id IN ({marks}) ORDER BY c.sort_order", ids
    ).fetchall()
    cats_by_pid: dict[int, list[dict]] = {}
    for r in cats_rows:
        cats_by_pid.setdefault(r["product_id"], []).append({"slug": r["slug"], "name": r["name"]})
    for p in products:
        p["images"] = by_pid.get(p["id"], [])
        p["image"] = p["images"][0]["path"] if p["images"] else ""
        p["rating"] = round(ratings.get(p["id"], (0, 0))[0] or 0, 1)
        p["review_count"] = ratings.get(p["id"], (0, 0))[1] or 0
        p["categories"] = cats_by_pid.get(p["id"], [])
        p["in_stock"] = p["stock_quantity"] > 0 and p["is_active"] == 1
        if p.get("compare_at_minor") and p["compare_at_minor"] > p["price_minor"]:
            p["discount_percent"] = round((1 - p["price_minor"] / p["compare_at_minor"]) * 100)
        else:
            p["discount_percent"] = 0
    return products


def list_products(db: sqlite3.Connection, filters: dict | None = None, sort: str = "popular",
                  page: int = 1, per_page: int = 12, include_inactive: bool = False) -> dict[str, Any]:
    filters = filters or {}
    where = ["1=1"]
    params: list[Any] = []
    if not include_inactive:
        where.append("p.is_active=1")

    cat = filters.get("cat")
    if cat:
        ids = category_descendants(db, cat) if isinstance(cat, str) else list(cat)
        if ids:
            marks = ",".join("?" for _ in ids)
            where.append(f"EXISTS (SELECT 1 FROM product_categories pc WHERE pc.product_id=p.id AND pc.category_id IN ({marks}))")
            params.extend(ids)
        else:
            where.append("0=1")

    cats = filters.get("cats") or []
    if cats:
        cids: list[int] = []
        for slug in cats:
            cids.extend(category_descendants(db, slug))
        if cids:
            marks = ",".join("?" for _ in cids)
            where.append(f"EXISTS (SELECT 1 FROM product_categories pc WHERE pc.product_id=p.id AND pc.category_id IN ({marks}))")
            params.extend(cids)

    if filters.get("q"):
        q = f"%{filters['q'].strip()}%"
        where.append("(p.name LIKE ? OR p.short_desc LIKE ? OR p.description LIKE ? OR p.technology LIKE ? OR p.highlight LIKE ?)")
        params.extend([q, q, q, q, q])

    if filters.get("condition"):
        vals = filters["condition"] if isinstance(filters["condition"], (list, tuple)) else [filters["condition"]]
        where.append(f"p.condition IN ({','.join('?' for _ in vals)})")
        params.extend(vals)

    if filters.get("technology"):
        vals = filters["technology"] if isinstance(filters["technology"], (list, tuple)) else [filters["technology"]]
        where.append(f"p.technology IN ({','.join('?' for _ in vals)})")
        params.extend(vals)

    if filters.get("color_mode"):
        vals = filters["color_mode"] if isinstance(filters["color_mode"], (list, tuple)) else [filters["color_mode"]]
        where.append(f"p.color_mode IN ({','.join('?' for _ in vals)})")
        params.extend(vals)

    if filters.get("authenticity"):
        vals = filters["authenticity"] if isinstance(filters["authenticity"], (list, tuple)) else [filters["authenticity"]]
        where.append(f"p.authenticity IN ({','.join('?' for _ in vals)})")
        params.extend(vals)

    for field, values in (("functions", filters.get("function")), ("connectivity", filters.get("connectivity"))):
        if values:
            vals = values if isinstance(values, (list, tuple)) else [values]
            for v in vals:
                where.append(f"p.{field} LIKE ?")
                params.append(f'%"{v}"%')

    if filters.get("min_price") is not None:
        where.append("p.price_minor >= ?")
        params.append(int(filters["min_price"]))
    if filters.get("max_price") is not None:
        where.append("p.price_minor <= ?")
        params.append(int(filters["max_price"]))

    if filters.get("on_sale"):
        where.append("p.compare_at_minor IS NOT NULL AND p.compare_at_minor > p.price_minor")
    if filters.get("in_stock"):
        where.append("p.stock_quantity > 0")
    if filters.get("featured"):
        where.append("p.is_featured=1")
    if filters.get("best_seller"):
        where.append("p.is_best_seller=1")
    if filters.get("new_arrival"):
        where.append("p.is_new_arrival=1")

    where_sql = " AND ".join(where)
    order_map = {
        "popular": "(p.is_best_seller*3 + p.is_featured*2 + p.is_new_arrival) DESC, p.id ASC",
        "newest": "p.is_new_arrival DESC, p.created_at DESC, p.id DESC",
        "price_asc": "p.price_minor ASC, p.id ASC",
        "price_desc": "p.price_minor DESC, p.id ASC",
        "name": "p.name COLLATE NOCASE ASC",
        "rating": "(COALESCE((SELECT AVG(rating) FROM reviews r WHERE r.product_id=p.id AND r.is_approved=1),0)) DESC, p.id ASC",
    }
    order_sql = order_map.get(sort, order_map["popular"])

    total = db.execute(f"SELECT COUNT(*) c FROM products p WHERE {where_sql}", params).fetchone()["c"]

    # facet counts (ignore the facet's own filter → simplified: counts across the current base filters minus facet)
    def facet_counts(field: str, values: list[str]) -> dict[str, int]:
        counts: dict[str, int] = {}
        if field in ("functions", "connectivity"):
            for v in values:
                row = db.execute(
                    f"SELECT COUNT(*) c FROM products p WHERE {where_sql} AND p.{field} LIKE ?",
                    params + [f'%"{v}"%'],
                ).fetchone()
                counts[v] = row["c"]
        else:
            for v in values:
                row = db.execute(
                    f"SELECT COUNT(*) c FROM products p WHERE {where_sql} AND p.{field}=?",
                    params + [v],
                ).fetchone()
                counts[v] = row["c"]
        return counts

    facets = {
        "condition": facet_counts("condition", list(CONDITIONS.keys())),
        "technology": facet_counts("technology", list(TECHNOLOGIES.keys())),
        "color_mode": facet_counts("color_mode", list(COLOR_MODES.keys())),
        "authenticity": facet_counts("authenticity", list(AUTHENTICITY.keys())),
        "function": facet_counts("functions", list(FUNCTIONS.keys())),
        "connectivity": facet_counts("connectivity", list(CONNECTIVITY.keys())),
    }

    # price range (overall active catalogue)
    bounds = db.execute(
        "SELECT MIN(price_minor) mn, MAX(price_minor) mx FROM products WHERE is_active=1"
    ).fetchone()
    price_bounds = {"min": bounds["mn"] or 0, "max": bounds["mx"] or 0}

    per_page = max(1, min(per_page, 48))
    page = max(1, page)
    total_pages = max(1, (total + per_page - 1) // per_page)
    page = min(page, total_pages)
    rows = db.execute(
        f"SELECT p.* FROM products p WHERE {where_sql} ORDER BY {order_sql} LIMIT ? OFFSET ?",
        params + [per_page, (page - 1) * per_page],
    ).fetchall()
    products = _attach_images(db, [row_product(r) for r in rows if r is not None])
    return {
        "products": products, "total": total, "page": page, "per_page": per_page,
        "total_pages": total_pages, "facets": facets, "price_bounds": price_bounds,
    }


def get_product(db: sqlite3.Connection, slug: str, include_inactive: bool = False) -> dict | None:
    sql = "SELECT * FROM products WHERE slug=?"
    if not include_inactive:
        sql += " AND is_active=1"
    row = db.execute(sql, (slug,)).fetchone()
    if not row:
        return None
    p = row_product(row)
    _attach_images(db, [p])
    # specs / models
    p["compatible_models"] = [dict(r) for r in db.execute(
        "SELECT m.key, m.name, m.series FROM product_models pm JOIN printer_models m ON m.id=pm.model_id "
        "WHERE pm.product_id=? ORDER BY m.series, m.name", (p["id"],)
    )]
    # reverse compatibility: if this is a printer, which consumables fit it?
    p["model_key"] = db.execute(
        "SELECT m.key FROM printer_models m WHERE m.name=? OR m.key=?", (p["name"], p["slug"])
    ).fetchone()
    p["model_key"] = p["model_key"]["key"] if p["model_key"] else p["slug"]
    p["compatible_products"] = _attach_images(db, [
        row_product(r) for r in db.execute(
            "SELECT p.* FROM products p JOIN product_models pm ON pm.product_id=p.id "
            "JOIN printer_models m ON m.id=pm.model_id WHERE m.key=? AND p.id<>? AND p.is_active=1",
            (p["model_key"], p["id"]),
        ).fetchall()
    ])
    # primary category + breadcrumb
    p["primary_category"] = None
    if p.get("primary_category_id"):
        r = db.execute("SELECT * FROM categories WHERE id=?", (p["primary_category_id"],)).fetchone()
        if r:
            p["primary_category"] = dict(r)
            if r["parent_id"]:
                parent = db.execute("SELECT * FROM categories WHERE id=?", (r["parent_id"],)).fetchone()
                p["parent_category"] = dict(parent) if parent else None
    return p


def related_products(db: sqlite3.Connection, product: dict, limit: int = 4) -> list[dict]:
    cat_slug = None
    cats = product.get("categories") or []
    for c in cats:
        if c["slug"] in ("inkjet-printers", "laser-bw-printers", "laser-color-printers", "all-in-one-printers",
                         "original-inks", "compatible-inks", "ink-cartridges", "laser-toners",
                         "printheads", "maintenance-kits"):
            cat_slug = c["slug"]
            break
    if not cat_slug and cats:
        cat_slug = cats[0]["slug"]
    rows: list[sqlite3.Row] = []
    if cat_slug:
        ids = category_descendants(db, cat_slug)
        marks = ",".join("?" for _ in ids)
        rows = db.execute(
            f"SELECT p.* FROM products p WHERE p.is_active=1 AND p.id<>? AND EXISTS ("
            f"SELECT 1 FROM product_categories pc WHERE pc.product_id=p.id AND pc.category_id IN ({marks})) "
            f"ORDER BY (p.stock_quantity>0) DESC, p.is_best_seller DESC, p.id LIMIT ?",
            [product["id"], *ids, limit],
        ).fetchall()
    products = _attach_images(db, [row_product(r) for r in rows])
    if len(products) < limit:
        extra = db.execute(
            "SELECT p.* FROM products p WHERE p.is_active=1 AND p.id<>? AND p.id NOT IN (" +
            ",".join(str(x["id"]) for x in products or [{"id": 0}]) + ") ORDER BY p.is_best_seller DESC, p.id LIMIT ?",
            (product["id"], limit - len(products)),
        ).fetchall()
        products += _attach_images(db, [row_product(r) for r in extra])
    return products[:limit]


def search_products(db: sqlite3.Connection, q: str, limit: int = 6) -> list[dict]:
    q = (q or "").strip()
    if not q:
        return []
    like = f"%{q}%"
    rows = db.execute(
        "SELECT p.* FROM products p WHERE p.is_active=1 AND (p.name LIKE ? OR p.short_desc LIKE ? OR p.highlight LIKE ? OR p.technology LIKE ?) "
        "ORDER BY (p.name LIKE ?) DESC, p.is_best_seller DESC, p.id LIMIT ?",
        (like, like, like, like, f"{q}%", limit),
    ).fetchall()
    return _attach_images(db, [row_product(r) for r in rows])


def get_printer_models(db: sqlite3.Connection) -> list[dict]:
    rows = db.execute("SELECT * FROM printer_models ORDER BY series, name").fetchall()
    series: dict[str, list[dict]] = {}
    for r in rows:
        series.setdefault(r["series"], []).append(dict(r))
    return [{"series": s, "models": ms} for s, ms in series.items()]


def products_for_model(db: sqlite3.Connection, model_key: str) -> list[dict]:
    rows = db.execute(
        "SELECT p.* FROM products p JOIN product_models pm ON pm.product_id=p.id "
        "JOIN printer_models m ON m.id=pm.model_id WHERE m.key=? AND p.is_active=1 "
        "ORDER BY p.is_best_seller DESC, p.id", (model_key,)
    ).fetchall()
    return _attach_images(db, [row_product(r) for r in rows])


def finder_models_with_support(db: sqlite3.Connection) -> list[dict]:
    rows = db.execute(
        "SELECT m.*, COUNT(pm.product_id) items FROM printer_models m "
        "LEFT JOIN product_models pm ON pm.model_id=m.id LEFT JOIN products p ON p.id=pm.product_id AND p.is_active=1 "
        "GROUP BY m.id ORDER BY m.series, m.name"
    ).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Reviews
# ---------------------------------------------------------------------------
def get_approved_reviews(db: sqlite3.Connection, product_id: int) -> list[dict]:
    return [dict(r) for r in db.execute(
        "SELECT * FROM reviews WHERE product_id=? AND is_approved=1 ORDER BY created_at DESC", (product_id,)
    )]


def add_review(db: sqlite3.Connection, product_id: int, author: str, rating: int, title: str, body: str) -> int:
    cur = db.execute(
        "INSERT INTO reviews(product_id, author, rating, title, body, is_approved) VALUES (?,?,?,?,?,0)",
        (product_id, author.strip()[:60], max(1, min(5, int(rating))), title.strip()[:120], body.strip()[:1500]),
    )
    db.commit()
    return cur.lastrowid


# ---------------------------------------------------------------------------
# Coupons
# ---------------------------------------------------------------------------
def find_coupon(db: sqlite3.Connection, code: str) -> dict | None:
    row = db.execute("SELECT * FROM coupons WHERE UPPER(code)=UPPER(?) AND is_active=1", ((code or "").strip(),)).fetchone()
    return dict(row) if row else None


def compute_coupon_discount(coupon: dict, subtotal_minor: int) -> tuple[int, str]:
    if subtotal_minor <= 0:
        return 0, "السلة فاضية"
    if subtotal_minor < (coupon.get("min_order_minor") or 0):
        return 0, f"الكوبون يتطلب حد أدنى {money(coupon['min_order_minor'])}"
    if coupon.get("expires_at"):
        try:
            exp = datetime.strptime(coupon["expires_at"][:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
            if exp < datetime.now(timezone.utc):
                return 0, "صلاحية الكوبون انتهت"
        except Exception:
            pass
    if coupon.get("max_uses") and coupon["used_count"] >= coupon["max_uses"]:
        return 0, "تم استهلاك الكوبون بالكامل"
    if coupon["type"] == "percent":
        disc = subtotal_minor * int(coupon["value"]) // 100
    else:
        disc = int(coupon["value"]) * 100
    if coupon.get("max_discount_minor"):
        disc = min(disc, int(coupon["max_discount_minor"]))
    return max(0, min(disc, subtotal_minor)), ""


# ---------------------------------------------------------------------------
# Cart (session-backed)
# ---------------------------------------------------------------------------
def get_cart(session) -> dict[str, int]:
    raw = session.get("cart") or {}
    out: dict[str, int] = {}
    for k, v in raw.items():
        try:
            q = int(v)
            if q > 0:
                out[str(k)] = min(q, 99)
        except Exception:
            continue
    return out


def save_cart(session, cart: dict[str, int]) -> None:
    session["cart"] = {k: int(v) for k, v in cart.items() if int(v) > 0}
    session.modified = True


def cart_count(session) -> int:
    return sum(get_cart(session).values())


def add_to_cart(db: sqlite3.Connection, session, slug: str, qty: int = 1) -> tuple[bool, str]:
    qty = max(1, int(qty or 1))
    p = db.execute("SELECT * FROM products WHERE slug=? AND is_active=1", (slug,)).fetchone()
    if not p:
        return False, "المنتج غير متوفر"
    if p["stock_quantity"] <= 0:
        return False, "المنتج غير متوفر حاليًا"
    cart = get_cart(session)
    new_qty = cart.get(slug, 0) + qty
    if new_qty > p["stock_quantity"]:
        return False, f"الكمية المتاحة من «{p['name']}» هي {p['stock_quantity']} فقط"
    cart[slug] = new_qty
    save_cart(session, cart)
    return True, f"تمت إضافة «{p['name']}» إلى السلة"


def update_cart(db: sqlite3.Connection, session, slug: str, qty: int) -> tuple[bool, str]:
    cart = get_cart(session)
    if qty <= 0:
        cart.pop(slug, None)
        save_cart(session, cart)
        return True, "تم حذف المنتج من السلة"
    p = db.execute("SELECT * FROM products WHERE slug=? AND is_active=1", (slug,)).fetchone()
    if not p:
        cart.pop(slug, None)
        save_cart(session, cart)
        return False, "المنتج غير متوفر"
    if qty > p["stock_quantity"]:
        return False, f"الكمية المتاحة {p['stock_quantity']} فقط"
    cart[slug] = qty
    save_cart(session, cart)
    return True, "تم تحديث الكمية"


def remove_from_cart(session, slug: str) -> None:
    cart = get_cart(session)
    cart.pop(slug, None)
    save_cart(session, cart)


def clear_cart(session) -> None:
    session.pop("cart", None)
    session.pop("coupon", None)
    session.modified = True


def load_cart(db: sqlite3.Connection, cart: dict[str, int]) -> tuple[list[dict], list[str]]:
    """Load cart products, dropping anything unavailable. Returns (items, notices)."""
    items: list[dict] = []
    notices: list[str] = []
    for slug, qty in cart.items():
        p = get_product(db, slug)
        if not p:
            notices.append(f"تم حذف منتج غير متاح ({slug})")
            continue
        if p["stock_quantity"] <= 0:
            notices.append(f"«{p['name']}» غير متوفر حاليًا وتم حذفه من السلة")
            continue
        if qty > p["stock_quantity"]:
            qty = p["stock_quantity"]
            notices.append(f"تم تعديل كمية «{p['name']}» إلى {qty} حسب المتاح")
        items.append({"product": p, "qty": qty, "line_total_minor": qty * p["price_minor"]})
    return items, notices


def price_cart(db: sqlite3.Connection, items: list[dict], coupon_code: str | None = None) -> dict[str, Any]:
    subtotal = sum(i["line_total_minor"] for i in items)
    coupon = None
    discount = 0
    coupon_error = ""
    if coupon_code:
        coupon = find_coupon(db, coupon_code)
        if not coupon:
            coupon_error = "كود الخصم غير صحيح"
        else:
            discount, coupon_error = compute_coupon_discount(coupon, subtotal)
            if coupon_error:
                coupon = None
    return {
        "subtotal_minor": subtotal,
        "coupon": coupon,
        "coupon_code": coupon["code"] if coupon else "",
        "discount_minor": discount,
        "payable_minor": subtotal - discount,
        "coupon_error": coupon_error,
    }


# ---------------------------------------------------------------------------
# Shipping
# ---------------------------------------------------------------------------
def get_governorates(db: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in db.execute("SELECT * FROM governorates WHERE is_active=1 ORDER BY id")]


def get_governorate(db: sqlite3.Connection, name: str) -> dict | None:
    row = db.execute("SELECT * FROM governorates WHERE name=? AND is_active=1", (name or "",)).fetchone()
    return dict(row) if row else None


def eta_text(eta_min: int, eta_max: int) -> str:
    if eta_max <= eta_min:
        return f"{eta_max} أيام عمل" if eta_max > 2 else ("خلال 24 ساعة" if eta_max <= 1 else "1–2 يوم عمل")
    return f"{eta_min}–{eta_max} أيام عمل"


def shipping_options(db: sqlite3.Connection, governorate: str | None, payable_minor: int) -> list[dict]:
    """Return available shipping options with final price for this order."""
    settings = get_settings(db)
    threshold = setting_int(db, "free_shipping_threshold_minor", 0)
    free = threshold > 0 and payable_minor >= threshold
    gov = get_governorate(db, governorate or "")
    options: list[dict] = []
    if gov:
        for key in ("aramex", "bosta", "egypt_post"):
            c = CARRIERS[key]
            base = int(gov[c["field"]])
            price = 0 if free else base
            options.append({
                "key": key, "label": c["label"], "desc": c["desc"], "price_minor": price,
                "base_price_minor": base, "is_free": free and base > 0,
                "eta": eta_text(gov["eta_min"], gov["eta_max"]),
                "eta_min": gov["eta_min"], "eta_max": gov["eta_max"],
            })
    options.append({
        "key": "pickup", "label": CARRIERS["pickup"]["label"], "desc": CARRIERS["pickup"]["desc"],
        "price_minor": 0, "base_price_minor": 0, "is_free": True,
        "eta": "جاهز للاستلام خلال ساعتين (في ساعات العمل)",
        "eta_min": 0, "eta_max": 0,
    })
    return options


def shipping_option(db: sqlite3.Connection, provider: str, governorate: str | None, payable_minor: int) -> dict | None:
    for opt in shipping_options(db, governorate, payable_minor):
        if opt["key"] == provider:
            return opt
    return None


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------
def next_order_number(db: sqlite3.Connection, order_id: int) -> str:
    year = datetime.now(timezone.utc).strftime("%y")
    return f"CA-{year}-{order_id:04d}"


def add_order_event(db: sqlite3.Connection, order_id: int, status: str, note: str = "", kind: str = "order") -> None:
    db.execute("INSERT INTO order_events(order_id, kind, status, note) VALUES (?,?,?,?)",
               (order_id, kind, status, note))


def get_order(db: sqlite3.Connection, order_id: int) -> dict | None:
    row = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not row:
        return None
    o = dict(row)
    o["items"] = [dict(r) for r in db.execute("SELECT * FROM order_items WHERE order_id=? ORDER BY id", (order_id,))]
    o["events"] = [dict(r) for r in db.execute("SELECT * FROM order_events WHERE order_id=? ORDER BY id", (order_id,))]
    o["transactions"] = [dict(r) for r in db.execute(
        "SELECT * FROM payment_transactions WHERE order_id=? ORDER BY id DESC", (order_id,))]
    o["shipping_events"] = [e for e in o["events"] if e["kind"] == "shipping"]
    return o


def get_order_by_number(db: sqlite3.Connection, order_number: str) -> dict | None:
    row = db.execute("SELECT id FROM orders WHERE order_number=?", ((order_number or "").strip().upper(),)).fetchone()
    return get_order(db, row["id"]) if row else None


def clear_cart_items(db: sqlite3.Connection, order: dict) -> None:
    """Return reserved stock for all items of an order (used on cancellation)."""
    if order.get("stock_released"):
        return
    for it in order["items"]:
        if it.get("product_id"):
            db.execute("UPDATE products SET stock_quantity = stock_quantity + ? WHERE id=?",
                       (it["qty"], it["product_id"]))
    db.execute("UPDATE orders SET stock_released=1 WHERE id=?", (order["id"],))


def _payment_enabled(settings: dict, method: str) -> bool:
    key = f"payment_{method}_enabled"
    return settings.get(key, "1") == "1"


def paymob_configured(settings: dict) -> bool:
    return (settings.get("paymob_enabled") == "1" and bool(settings.get("paymob_api_key"))
            and bool(settings.get("paymob_iframe_id")) and bool(settings.get("paymob_integration_id_card")))


def create_order(db: sqlite3.Connection, form: dict, items: list[dict], coupon_code: str | None,
                 settings: dict) -> tuple[dict | None, list[str]]:
    errors: list[str] = []
    if not items:
        return None, ["السلة فاضية — أضف منتجات أولًا"]
    name = (form.get("customer_name") or "").strip()
    phone_raw = (form.get("phone") or "").strip()
    phone = normalize_phone(phone_raw)
    email = (form.get("email") or "").strip()
    governorate = (form.get("governorate") or "").strip()
    city = (form.get("city") or "").strip()
    address = (form.get("address") or "").strip()
    notes = (form.get("notes") or "").strip()[:600]
    shipping_method = form.get("shipping_provider") or "aramex"
    payment_method = form.get("payment_method") or "cod"
    wallet_phone = normalize_phone(form.get("wallet_phone") or "")

    if len(name) < 3:
        errors.append("اكتب الاسم بالكامل (3 أحرف على الأقل)")
    if not valid_phone(phone):
        errors.append("اكتب رقم موبايل مصري صحيح (مثال: 01012345678)")
    if payment_method == "wallet" and not valid_phone(wallet_phone):
        errors.append("اكتب رقم المحفظة الإلكترونية (11 رقم يبدأ بـ 01)")
    if wallet_phone:
        wallet_phone = normalize_phone(wallet_phone)
    if email and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        errors.append("البريد الإلكتروني غير صحيح")
    if payment_method not in PAYMENT_METHODS or not _payment_enabled(settings, payment_method):
        errors.append("طريقة الدفع غير متاحة حاليًا")

    payable_minor = sum(i["line_total_minor"] for i in items)
    pricing = price_cart(db, items, coupon_code)
    payable_minor = pricing["payable_minor"]

    ship_opt = None
    if shipping_method == "pickup":
        ship_opt = shipping_option(db, "pickup", governorate, payable_minor)
    else:
        gov = get_governorate(db, governorate)
        if not gov:
            errors.append("اختار المحافظة")
        elif len(city) < 2:
            errors.append("اكتب المدينة / المنطقة")
        elif len(address) < 8:
            errors.append("اكتب العنوان بالتفصيل (الشارع ورقم العقار)")
        ship_opt = shipping_option(db, shipping_method, governorate, payable_minor)
        if not ship_opt:
            errors.append("اختار شركة الشحن")
    if not ship_opt:
        errors.append("وسيلة الشحن غير متاحة")

    if errors:
        return None, errors

    # stock recheck
    for it in items:
        p = it["product"]
        if it["qty"] > p["stock_quantity"]:
            errors.append(f"الكمية المتاحة من «{p['name']}» هي {p['stock_quantity']} فقط")
    if errors:
        return None, errors

    subtotal = pricing["subtotal_minor"]
    discount = pricing["discount_minor"]
    shipping = int(ship_opt["price_minor"])
    cod_fee = setting_int(db, "cod_fee_minor", 0) if (payment_method == "cod" and shipping_method != "pickup") else 0
    total = subtotal - discount + shipping + cod_fee
    token = secrets.token_urlsafe(16)
    provider = "cod" if payment_method == "cod" else (
        "manual" if payment_method == "instapay" else ("paymob" if paymob_configured(settings) else "demo"))

    cur = db.execute(
        """INSERT INTO orders(customer_name, phone, email, governorate, city, address, notes, wallet_phone,
               subtotal_minor, discount_minor, shipping_minor, cod_fee_minor, total_minor, coupon_code,
               shipping_method, shipping_provider, shipping_eta, payment_method, payment_provider,
               payment_status, order_status, access_token)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (name, phone, email, governorate if shipping_method != "pickup" else (governorate or "الإسكندرية"),
         city if shipping_method != "pickup" else "", address if shipping_method != "pickup" else "استلام من الفرع – سموحة",
         notes, wallet_phone, subtotal, discount, shipping, cod_fee, total,
         pricing["coupon_code"] if discount else "",
         shipping_method, shipping_method, ship_opt["eta"],
         payment_method, provider, "pending", "pending", token),
    )
    order_id = cur.lastrowid
    order_number = next_order_number(db, order_id)
    db.execute("UPDATE orders SET order_number=? WHERE id=?", (order_number, order_id))

    for it in items:
        p = it["product"]
        db.execute(
            "INSERT INTO order_items(order_id, product_id, name, slug, image, unit_price_minor, qty, line_total_minor) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (order_id, p["id"], p["name"], p["slug"], p.get("image", ""), p["price_minor"], it["qty"],
             it["line_total_minor"]),
        )
        db.execute("UPDATE products SET stock_quantity = MAX(0, stock_quantity - ?) WHERE id=?",
                   (it["qty"], p["id"]))

    if discount and pricing["coupon"]:
        db.execute("UPDATE coupons SET used_count = used_count + 1 WHERE id=?", (pricing["coupon"]["id"],))

    add_order_event(db, order_id, "pending", "تم إنشاء الطلب وحجز المنتجات")
    if payment_method == "cod":
        add_order_event(db, order_id, "pending", "طريقة الدفع: الدفع عند الاستلام" +
                        (f" (رسوم إضافية {money(cod_fee)})" if cod_fee else ""), kind="payment")
    elif payment_method == "instapay":
        add_order_event(db, order_id, "pending", "بانتظار تأكيد التحويل البنكي / إنستاباي", kind="payment")
    else:
        db.execute("INSERT INTO payment_transactions(order_id, provider, provider_ref, amount_minor, status, method) "
                   "VALUES (?,?,?,?,?,?)", (order_id, provider, "", total, "pending", payment_method))

    db.commit()
    return get_order(db, order_id), []


def mark_order_paid(db: sqlite3.Connection, order_id: int, provider: str, ref: str,
                    raw: str = "", method: str | None = None, amount_minor: int | None = None) -> None:
    order = get_order(db, order_id)
    if not order:
        return
    if order["payment_status"] != "paid":
        db.execute(
            "UPDATE orders SET payment_status='paid', payment_ref=?, payment_provider=?, updated_at=? WHERE id=?",
            (ref[:120], provider, now_utc(), order_id),
        )
        if order["order_status"] == "pending":
            db.execute("UPDATE orders SET order_status='confirmed', updated_at=? WHERE id=?", (now_utc(), order_id))
            add_order_event(db, order_id, "confirmed", "تم تأكيد الطلب بعد نجاح الدفع")
        add_order_event(db, order_id, "paid", f"تم استلام الدفع عبر {provider} – رقم العملية {ref}", kind="payment")
    db.execute(
        "INSERT INTO payment_transactions(order_id, provider, provider_ref, amount_minor, status, method, raw) "
        "VALUES (?,?,?,?,?,?,?)",
        (order_id, provider, ref[:120], amount_minor if amount_minor is not None else order["total_minor"],
         "success", method or order["payment_method"], (raw or "")[:4000]),
    )
    db.commit()


def mark_payment_failed(db: sqlite3.Connection, order_id: int, provider: str, ref: str, raw: str = "",
                        method: str | None = None) -> None:
    order = get_order(db, order_id)
    if not order:
        return
    if order["payment_status"] != "paid":
        db.execute("UPDATE orders SET payment_status='failed', updated_at=? WHERE id=?", (now_utc(), order_id))
        add_order_event(db, order_id, "failed", "فشلت عملية الدفع – يمكن إعادة المحاولة", kind="payment")
    db.execute(
        "INSERT INTO payment_transactions(order_id, provider, provider_ref, amount_minor, status, method, raw) "
        "VALUES (?,?,?,?,?,?,?)",
        (order_id, provider, ref[:120], order["total_minor"], "failed", method or order["payment_method"],
         (raw or "")[:4000]),
    )
    db.commit()


def update_order_status(db: sqlite3.Connection, order_id: int, status: str, note: str = "") -> None:
    if status not in ORDER_STATUSES:
        return
    order = get_order(db, order_id)
    if not order:
        return
    db.execute("UPDATE orders SET order_status=?, updated_at=? WHERE id=?", (status, now_utc(), order_id))
    add_order_event(db, order_id, status, note or ORDER_STATUSES[status])
    if status == "delivered" and order["payment_method"] == "cod" and order["payment_status"] != "paid":
        db.execute("UPDATE orders SET payment_status='paid', payment_ref=? WHERE id=?",
                   (f"COD-{order['order_number']}", order_id))
        add_order_event(db, order_id, "paid", "تم تحصيل المبلغ نقدًا عند الاستلام", kind="payment")
    db.commit()


def cancel_order(db: sqlite3.Connection, order_id: int, reason: str = "", by_admin: bool = False) -> None:
    order = get_order(db, order_id)
    if not order or order["order_status"] == "cancelled":
        return
    db.execute("UPDATE orders SET order_status='cancelled', updated_at=? WHERE id=?", (now_utc(), order_id))
    clear_cart_items(db, order)
    add_order_event(db, order_id, "cancelled", reason or ("تم إلغاء الطلب بواسطة الإدارة" if by_admin else "تم إلغاء الطلب"))
    db.commit()


def set_order_tracking(db: sqlite3.Connection, order_id: int, tracking_number: str, carrier: str,
                       tracking_url: str = "", shipment_id: str = "") -> None:
    db.execute(
        "UPDATE orders SET tracking_number=?, carrier=?, tracking_url=?, carrier_shipment_id=?, updated_at=? WHERE id=?",
        (tracking_number, carrier, tracking_url, shipment_id, now_utc(), order_id),
    )
    db.commit()


def add_shipping_event(db: sqlite3.Connection, order_id: int, status: str, note: str) -> None:
    add_order_event(db, order_id, status, note, kind="shipping")
    if status == "delivered":
        order = get_order(db, order_id)
        if order and order["order_status"] not in ("cancelled", "delivered"):
            update_order_status(db, order_id, "delivered", note or "تم تسليم الطلب")


def order_can_access(order: dict, token: str | None, session=None, is_admin: bool = False) -> bool:
    if is_admin:
        return True
    if token and secrets.compare_digest(str(token), str(order.get("access_token", ""))):
        return True
    if session is not None:
        tokens = session.get("order_tokens") or {}
        t = tokens.get(order.get("order_number"))
        return bool(t and secrets.compare_digest(str(t), str(order.get("access_token", ""))))
    return False


def remember_order(session, order: dict) -> None:
    tokens = session.get("order_tokens") or {}
    tokens[order["order_number"]] = order["access_token"]
    session["order_tokens"] = tokens
    session.modified = True


def dashboard_stats(db: sqlite3.Connection) -> dict[str, Any]:
    def one(sql: str, params=()):
        return db.execute(sql, params).fetchone()[0]

    paid_orders = "SELECT COUNT(*) FROM orders WHERE payment_status='paid' AND order_status<>'cancelled'"
    revenue = "SELECT COALESCE(SUM(total_minor),0) FROM orders WHERE payment_status='paid' AND order_status<>'cancelled'"
    sales_statuses = "('pending','confirmed','processing','shipped','delivered')"
    stats = {
        "orders_total": one("SELECT COUNT(*) FROM orders"),
        "orders_open": one("SELECT COUNT(*) FROM orders WHERE order_status IN ('pending','confirmed','processing')"),
        "orders_shipped": one("SELECT COUNT(*) FROM orders WHERE order_status='shipped'"),
        "orders_paid": one(paid_orders),
        "revenue_paid": one(revenue),
        "revenue_pipeline": one(f"SELECT COALESCE(SUM(total_minor),0) FROM orders WHERE order_status IN {sales_statuses}"),
        "avg_order": one("SELECT COALESCE(AVG(total_minor),0) FROM orders WHERE order_status IN " + sales_statuses),
        "products_total": one("SELECT COUNT(*) FROM products"),
        "products_low": one("SELECT COUNT(*) FROM products WHERE stock_quantity <= ? AND stock_quantity > 0",
                            (setting_int(db, "low_stock_threshold", 5),)),
        "products_out": one("SELECT COUNT(*) FROM products WHERE stock_quantity <= 0"),
        "reviews_pending": one("SELECT COUNT(*) FROM reviews WHERE is_approved=0"),
        "messages_unread": one("SELECT COUNT(*) FROM messages WHERE is_read=0"),
        "subscribers": one("SELECT COUNT(*) FROM subscribers"),
    }
    return stats


def top_products(db: sqlite3.Connection, limit: int = 5) -> list[dict]:
    rows = db.execute(
        "SELECT oi.name, oi.slug, SUM(oi.qty) qty, SUM(oi.line_total_minor) revenue "
        "FROM order_items oi JOIN orders o ON o.id=oi.order_id "
        "WHERE o.order_status<>'cancelled' GROUP BY oi.slug, oi.name ORDER BY qty DESC LIMIT ?", (limit,)
    ).fetchall()
    return [dict(r) for r in rows]


def daily_sales(db: sqlite3.Connection, days: int = 7) -> list[dict]:
    rows = db.execute(
        "SELECT substr(created_at,1,10) day, COUNT(*) orders, COALESCE(SUM(total_minor),0) total "
        "FROM orders WHERE order_status<>'cancelled' AND date(created_at) >= date('now', ?) "
        "GROUP BY substr(created_at,1,10) ORDER BY day", (f"-{days - 1} days",)
    ).fetchall()
    by_day = {r["day"]: dict(r) for r in rows}
    out = []
    from datetime import timedelta
    today = datetime.now(timezone.utc).date()
    for i in range(days - 1, -1, -1):
        d = (today - timedelta(days=i)).isoformat()
        rec = by_day.get(d, {"day": d, "orders": 0, "total": 0})
        out.append(rec)
    return out
