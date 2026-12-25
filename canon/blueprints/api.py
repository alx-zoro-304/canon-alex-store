# -*- coding: utf-8 -*-
"""JSON endpoints used by the storefront JS."""
from __future__ import annotations

import re

from flask import Blueprint, g, jsonify, request, session, url_for

from .. import services
from .cart import cart_payload

bp = Blueprint("api", __name__, url_prefix="/api")


def _product_brief(p: dict, full: bool = False) -> dict:
    data = {
        "slug": p["slug"], "name": p["name"], "url": url_for("shop.product", slug=p["slug"]),
        "image": url_for("static", filename=p["image"]) if p.get("image") else "",
        "price_minor": p["price_minor"], "price": services.money(p["price_minor"]),
        "compare_at_minor": p.get("compare_at_minor"),
        "compare_at": services.money(p.get("compare_at_minor")) if p.get("compare_at_minor") else "",
        "short_desc": p.get("short_desc", ""), "condition": p.get("condition", ""),
        "condition_label": services.CONDITIONS.get(p.get("condition", ""), ""),
        "technology": p.get("technology", ""),
        "technology_label": services.TECHNOLOGIES.get(p.get("technology", ""), ""),
        "color_mode": p.get("color_mode", ""),
        "color_mode_label": services.COLOR_MODES.get(p.get("color_mode", ""), "—"),
        "authenticity": p.get("authenticity", ""),
        "authenticity_label": services.AUTHENTICITY.get(p.get("authenticity", ""), ""),
        "stock": p.get("stock_quantity", 0), "in_stock": bool(p.get("in_stock")),
        "rating": p.get("rating", 0), "review_count": p.get("review_count", 0),
        "highlight": p.get("highlight", ""),
        "categories": p.get("categories", []),
    }
    if full:
        data.update({
            "specs": p.get("specs", []), "highlights": p.get("highlights", []),
            "functions": [services.FUNCTIONS.get(f, f) for f in p.get("functions", [])],
            "connectivity": [services.CONNECTIVITY.get(c, c) for c in p.get("connectivity", [])],
            "compatible_models": [m["name"] for m in p.get("compatible_models", [])],
            "description": p.get("description", ""),
        })
    return data


@bp.route("/search")
def search():
    db = g.db
    q = (request.args.get("q") or "").strip()[:80]
    results = services.search_products(db, q, limit=6) if q else []
    data = {"ok": True, "q": q, "products": [_product_brief(p) for p in results],
            "categories": [], "url": url_for("shop.search", q=q) if q else ""}
    if q:
        like = f"%{q}%"
        cats = db.execute(
            "SELECT slug, name FROM categories WHERE is_active=1 AND (name LIKE ? OR slug LIKE ?) LIMIT 4",
            (like, like)).fetchall()
        data["categories"] = [{"name": c["name"], "url": url_for("shop.category", slug=c["slug"])} for c in cats]
    return jsonify(data)


@bp.route("/cart")
def cart():
    return jsonify(cart_payload(g.db))


@bp.route("/products")
def products():
    db = g.db
    slugs = [s.strip() for s in (request.args.get("slugs") or "").split(",") if s.strip()][:4]
    out = []
    for slug in slugs:
        p = services.get_product(db, slug)
        if p:
            out.append(_product_brief(p, full=True))
    return jsonify({"ok": True, "products": out})


@bp.route("/shipping-quote")
def shipping_quote():
    db = g.db
    settings = services.get_settings(db)
    governorate = (request.args.get("governorate") or "").strip()
    provider = (request.args.get("provider") or "").strip()
    payment_method = (request.args.get("payment_method") or "cod").strip()
    try:
        payable = max(0, int(request.args.get("payable_minor") or 0))
    except ValueError:
        payable = 0
    if governorate and not services.get_governorate(db, governorate):
        return jsonify({"ok": False, "message": "المحافظة غير متاحة"}), 400
    opts = services.shipping_options(db, governorate, payable)
    keys = [o["key"] for o in opts]
    if provider not in keys:
        provider = next((k for k in keys if k != "pickup"), keys[0] if keys else "pickup")
    selected = next(o for o in opts if o["key"] == provider)
    cod_fee = services.setting_int(db, "cod_fee_minor", 0) if (payment_method == "cod" and provider != "pickup") else 0
    threshold = services.setting_int(db, "free_shipping_threshold_minor", 0)
    return jsonify({
        "ok": True, "governorate": governorate, "selected": provider,
        "options": [{
            "key": o["key"], "label": o["label"], "desc": o["desc"], "price_minor": o["price_minor"],
            "price": services.money(o["price_minor"]) if o["price_minor"] else "مجاني",
            "base_price": services.money(o["base_price_minor"]) if o["base_price_minor"] else "",
            "is_free": o["is_free"], "eta": o["eta"],
        } for o in opts],
        "shipping_minor": selected["price_minor"],
        "shipping": services.money(selected["price_minor"]) if selected["price_minor"] else "مجاني",
        "cod_fee_minor": cod_fee, "cod_fee": services.money(cod_fee) if cod_fee else "",
        "total_minor": payable + selected["price_minor"] + cod_fee,
        "total": services.money(payable + selected["price_minor"] + cod_fee),
        "free_threshold": threshold,
        "remaining_for_free": max(0, threshold - payable) if threshold else 0,
    })


@bp.route("/newsletter", methods=["POST"])
def newsletter():
    db = g.db
    data = request.get_json(silent=True) or request.form
    email = (data.get("email") or "").strip().lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email) or len(email) > 120:
        return jsonify({"ok": False, "message": "اكتب بريد إلكتروني صحيح"}), 400
    try:
        db.execute("INSERT INTO subscribers(email) VALUES (?)", (email,))
        db.commit()
        message = "تم تسجيلك! هنبعتلك أحدث العروض والمنتجات الجديدة."
    except Exception:
        message = "البريد ده مسجل عندنا بالفعل — شكرًا لاهتمامك!"
    return jsonify({"ok": True, "message": message})


@bp.route("/review", methods=["POST"])
def review():
    db = g.db
    data = request.get_json(silent=True) or request.form
    slug = (data.get("product_slug") or "").strip()
    product = db.execute("SELECT id, name FROM products WHERE slug=? AND is_active=1", (slug,)).fetchone()
    if not product:
        return jsonify({"ok": False, "message": "المنتج غير موجود"}), 404
    author = (data.get("author") or "").strip()
    body = (data.get("body") or "").strip()
    title = (data.get("title") or "").strip()
    try:
        rating = int(data.get("rating") or 5)
    except (TypeError, ValueError):
        rating = 5
    if len(author) < 2:
        return jsonify({"ok": False, "message": "اكتب اسمك (حرفين على الأقل)"}), 400
    if len(body) < 5:
        return jsonify({"ok": False, "message": "اكتب رأيك في المنتج (5 أحرف على الأقل)"}), 400
    if not 1 <= rating <= 5:
        return jsonify({"ok": False, "message": "التقييم لازم يكون من 1 لـ 5 نجوم"}), 400
    auto = services.get_settings(db).get("reviews_auto_publish", "0") == "1"
    services.add_review(db, product["id"], author, rating, title, body)
    if auto:
        db.execute("UPDATE reviews SET is_approved=1 WHERE product_id=? AND author=? ORDER BY id DESC LIMIT 1",
                   (product["id"], author[:60]))
        db.commit()
    message = "تم نشر تقييمك، شكرًا لمشاركتك تجربتك!" if auto else "تم إرسال تقييمك، وهينشر بعد مراجعة فريق المتجر."
    return jsonify({"ok": True, "message": message, "auto_published": auto})
