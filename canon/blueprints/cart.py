# -*- coding: utf-8 -*-
"""Cart, coupon and server-side cart JSON."""
from __future__ import annotations

from flask import Blueprint, flash, g, jsonify, redirect, render_template, request, session, url_for

from .. import services

bp = Blueprint("cart", __name__)


def _wants_json() -> bool:
    return (request.headers.get("X-Requested-With") == "fetch" or request.is_json
            or request.args.get("format") == "json")


def cart_payload(db, with_coupon: bool = True) -> dict:
    cart = services.get_cart(session)
    items, notices = services.load_cart(db, cart)
    subtotal = sum(i["line_total_minor"] for i in items)
    count = sum(i["qty"] for i in items)
    payload = {
        "ok": True,
        "count": count,
        "items": [{
            "slug": it["product"]["slug"],
            "name": it["product"]["name"],
            "url": url_for("shop.product", slug=it["product"]["slug"]),
            "image": it["product"].get("image", ""),
            "image_url": url_for("static", filename=it["product"]["image"]) if it["product"].get("image") else "",
            "price_minor": it["product"]["price_minor"],
            "price": services.money(it["product"]["price_minor"]),
            "qty": it["qty"],
            "line_total_minor": it["line_total_minor"],
            "line_total": services.money(it["line_total_minor"]),
            "stock": it["product"]["stock_quantity"],
        } for it in items],
        "subtotal_minor": subtotal,
        "subtotal": services.money(subtotal),
        "notices": notices,
    }
    if with_coupon:
        pricing = services.price_cart(db, items, session.get("coupon"))
        payload.update({
            "coupon_code": pricing["coupon_code"],
            "coupon_error": pricing["coupon_error"] or ("" if pricing["coupon"] else ""),
            "discount_minor": pricing["discount_minor"],
            "discount": services.money(pricing["discount_minor"]),
            "payable_minor": pricing["payable_minor"],
            "payable": services.money(pricing["payable_minor"]),
        })
    return payload


@bp.route("/cart")
def view():
    db = g.db
    items, notices = services.load_cart(db, services.get_cart(session))
    pricing = services.price_cart(db, items, session.get("coupon"))
    threshold = services.setting_int(db, "free_shipping_threshold_minor", 0)
    remaining = max(0, threshold - pricing["payable_minor"]) if threshold else 0
    progress = min(100, round(pricing["payable_minor"] / threshold * 100)) if threshold else 100
    recommended = services.list_products(db, {"best_seller": True}, "popular", per_page=4)["products"]
    in_cart = {i["product"]["slug"] for i in items}
    recommended = [p for p in recommended if p["slug"] not in in_cart][:4]
    return render_template("cart.html", items=items, pricing=pricing, notices=notices,
                           threshold=threshold, remaining=remaining, progress=progress,
                           recommended=recommended,
                           breadcrumbs=[{"name": "سلة التسوق", "url": None}])


@bp.route("/cart/add", methods=["POST"])
def add():
    db = g.db
    slug = (request.form.get("slug") or (request.get_json(silent=True) or {}).get("slug") or "").strip()
    try:
        qty = int(request.form.get("qty") or (request.get_json(silent=True) or {}).get("qty") or 1)
    except (TypeError, ValueError):
        qty = 1
    buy_now = request.form.get("buy_now") == "1" or (request.get_json(silent=True) or {}).get("buy_now")
    ok, message = services.add_to_cart(db, session, slug, qty)
    if _wants_json():
        if not ok:
            payload = {"ok": False, "message": message}
            payload.update(cart_payload(db))
            payload["ok"] = False
            return jsonify(payload), 400
        payload = cart_payload(db)
        payload["message"] = message
        return jsonify(payload)
    flash(message, "success" if ok else "error")
    if ok and buy_now:
        return redirect(url_for("checkout.checkout"))
    return redirect(request.referrer or url_for("cart.view"))


@bp.route("/cart/update", methods=["POST"])
def update():
    db = g.db
    slug = (request.form.get("slug") or (request.get_json(silent=True) or {}).get("slug") or "").strip()
    try:
        qty = int(request.form.get("qty") or (request.get_json(silent=True) or {}).get("qty") or 0)
    except (TypeError, ValueError):
        qty = 0
    ok, message = services.update_cart(db, session, slug, qty)
    if _wants_json():
        payload = cart_payload(db)
        payload.update({"ok": ok, "message": message})
        return jsonify(payload), (200 if ok else 400)
    if message:
        flash(message, "success" if ok else "error")
    return redirect(url_for("cart.view"))


@bp.route("/cart/remove", methods=["POST"])
def remove():
    db = g.db
    slug = (request.form.get("slug") or (request.get_json(silent=True) or {}).get("slug") or "").strip()
    services.remove_from_cart(session, slug)
    if _wants_json():
        payload = cart_payload(db)
        payload["message"] = "تم حذف المنتج من السلة"
        return jsonify(payload)
    flash("تم حذف المنتج من السلة", "success")
    return redirect(url_for("cart.view"))


@bp.route("/cart/coupon", methods=["POST"])
def coupon():
    db = g.db
    code = (request.form.get("code") or (request.get_json(silent=True) or {}).get("code") or "").strip()
    items, _ = services.load_cart(db, services.get_cart(session))
    pricing = services.price_cart(db, items, code)
    if code and not pricing["coupon"]:
        message = pricing["coupon_error"] or "كود الخصم غير صحيح"
        if _wants_json():
            payload = cart_payload(db)
            payload.update({"ok": False, "message": message})
            return jsonify(payload), 400
        flash(message, "error")
        return redirect(url_for("cart.view"))
    if pricing["coupon"]:
        session["coupon"] = pricing["coupon"]["code"]
        message = f"تم تطبيق كوبون {pricing['coupon']['code']} — خصم {services.money(pricing['discount_minor'])}"
        if _wants_json():
            payload = cart_payload(db)
            payload.update({"ok": True, "message": message})
            return jsonify(payload)
        flash(message, "success")
        return redirect(url_for("cart.view"))
    message = "اكتب كود خصم أولًا"
    if _wants_json():
        payload = cart_payload(db)
        payload.update({"ok": False, "message": message})
        return jsonify(payload), 400
    flash(message, "error")
    return redirect(url_for("cart.view"))


@bp.route("/cart/coupon/remove", methods=["POST"])
def remove_coupon():
    db = g.db
    session.pop("coupon", None)
    session.modified = True
    if _wants_json():
        payload = cart_payload(db)
        payload["message"] = "تم إلغاء كوبون الخصم"
        return jsonify(payload)
    flash("تم إلغاء كوبون الخصم", "info")
    return redirect(url_for("cart.view"))
