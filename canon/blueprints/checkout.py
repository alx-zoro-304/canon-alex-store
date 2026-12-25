# -*- coding: utf-8 -*-
"""Checkout, payment gateway flow, Paymob callbacks, orders, tracking, invoices."""
from __future__ import annotations

import json

from flask import (Blueprint, abort, flash, g, jsonify, redirect, render_template, request,
                   session, url_for)

from .. import payments, services

bp = Blueprint("checkout", __name__)

STATUS_STEPS = [("pending", "قيد المراجعة"), ("confirmed", "تم التأكيد"), ("processing", "قيد التجهيز"),
                ("shipped", "تم الشحن"), ("delivered", "تم التسليم")]


def _payment_methods(db, settings) -> list[dict]:
    methods = []
    demo_card = "demo"
    for key in ("card", "wallet", "instapay", "cod"):
        if settings.get(f"payment_{key}_enabled", "1") != "1":
            continue
        meta = dict(services.PAYMENT_METHODS[key])
        meta["key"] = key
        if key in ("card", "wallet") and payments_configured(settings, key):
            meta["mode"] = "paymob"
        elif key in ("card", "wallet"):
            meta["mode"] = "demo"
        else:
            meta["mode"] = "manual"
        methods.append(meta)
    return methods


def payments_configured(settings, method: str) -> bool:
    if settings.get("paymob_enabled") != "1" or not settings.get("paymob_api_key"):
        return False
    if method == "card":
        return bool(settings.get("paymob_integration_id_card") and settings.get("paymob_iframe_id"))
    if method == "wallet":
        return bool(settings.get("paymob_integration_id_wallet"))
    return False


def _checkout_ctx(db, form: dict | None = None) -> dict:
    settings = services.get_settings(db)
    items, notices = services.load_cart(db, services.get_cart(session))
    pricing = services.price_cart(db, items, session.get("coupon"))
    form = form or {}
    governorate = form.get("governorate") or session.get("last_governorate") or "الإسكندرية"
    if not services.get_governorate(db, governorate):
        governorate = "الإسكندرية"
    shipping_method = form.get("shipping_provider") or "aramex"
    opts = services.shipping_options(db, governorate, pricing["payable_minor"])
    if shipping_method not in [o["key"] for o in opts]:
        shipping_method = next((o["key"] for o in opts if o["key"] != "pickup"), "pickup")
    method_keys = [m["key"] for m in _payment_methods(db, settings)]
    payment_method = form.get("payment_method") if form.get("payment_method") in method_keys else (
        "cod" if "cod" in method_keys else (method_keys[0] if method_keys else "cod"))
    selected_ship = next((o for o in opts if o["key"] == shipping_method), opts[-1])
    cod_fee = services.setting_int(db, "cod_fee_minor", 0) if (
        payment_method == "cod" and shipping_method != "pickup") else 0
    total = pricing["payable_minor"] + selected_ship["price_minor"] + cod_fee
    threshold = services.setting_int(db, "free_shipping_threshold_minor", 0)
    return {
        "items": items, "notices": notices, "pricing": pricing, "governorates": services.get_governorates(db),
        "governorate": governorate, "shipping_options": opts, "shipping_method": shipping_method,
        "payment_methods": _payment_methods(db, settings), "payment_method": payment_method,
        "selected_ship": selected_ship, "totals": {
            "subtotal": pricing["subtotal_minor"], "discount": pricing["discount_minor"],
            "shipping": selected_ship["price_minor"], "cod_fee": cod_fee, "total": total,
            "remaining_for_free": max(0, threshold - pricing["payable_minor"]) if threshold else 0,
            "free_threshold": threshold,
        },
        "form": form, "settings": settings,
    }


@bp.route("/checkout")
def checkout():
    db = g.db
    items, _ = services.load_cart(db, services.get_cart(session))
    if not items:
        flash("السلة فاضية — أضف منتجات أولًا.", "info")
        return redirect(url_for("cart.view"))
    return render_template("checkout.html", **_checkout_ctx(db),
                           breadcrumbs=[{"name": "السلة", "url": url_for("cart.view")},
                                        {"name": "إتمام الطلب", "url": None}])


@bp.route("/checkout", methods=["POST"])
def place_order():
    db = g.db
    settings = services.get_settings(db)
    items, _ = services.load_cart(db, services.get_cart(session))
    if not items:
        flash("السلة فاضية — أضف منتجات أولًا.", "info")
        return redirect(url_for("cart.view"))
    form = {k: v for k, v in request.form.items() if k != "_csrf"}
    if request.form.get("terms") != "1":
        flash("لازم توافق على الشروط والأحكام قبل تأكيد الطلب.", "error")
        ctx = _checkout_ctx(db, form)
        ctx["errors"] = ["لازم توافق على الشروط والأحكام قبل تأكيد الطلب."]
        return render_template("checkout.html", **ctx,
                               breadcrumbs=[{"name": "السلة", "url": url_for("cart.view")},
                                            {"name": "إتمام الطلب", "url": None}]), 400
    # drop coupon if stale
    order, errors = services.create_order(db, form, items, session.get("coupon"), settings)
    if errors or not order:
        ctx = _checkout_ctx(db, form)
        ctx["errors"] = errors or ["تعذر إنشاء الطلب، حاول مرة أخرى."]
        return render_template("checkout.html", **ctx,
                               breadcrumbs=[{"name": "السلة", "url": url_for("cart.view")},
                                            {"name": "إتمام الطلب", "url": None}]), 400
    services.remember_order(session, order)
    session["last_governorate"] = order["governorate"]
    services.clear_cart(session)
    if order["payment_method"] in ("card", "wallet"):
        return redirect(url_for("checkout.pay", order_number=order["order_number"], token=order["access_token"]))
    return redirect(url_for("checkout.success", order_number=order["order_number"], token=order["access_token"]))


def _load_order(order_number: str, require_access: bool = True) -> dict:
    db = g.db
    order = services.get_order_by_number(db, order_number)
    if not order:
        abort(404)
    if require_access and not services.order_can_access(order, request.args.get("token"), session):
        abort(403)
    return order


@bp.route("/pay/<order_number>")
def pay(order_number: str):
    """Entry point for online payments: Paymob (if configured) or the demo gateway."""
    db = g.db
    order = _load_order(order_number)
    if order["payment_status"] == "paid" or order["order_status"] == "cancelled":
        return redirect(url_for("checkout.success", order_number=order_number, token=order["access_token"]))
    if order["payment_method"] not in ("card", "wallet"):
        return redirect(url_for("checkout.success", order_number=order_number, token=order["access_token"]))
    settings = services.get_settings(db)
    token = order["access_token"]
    paymob_error = ""
    use_paymob = payments_configured(settings, order["payment_method"])
    if order["payment_provider"] == "paymob" and use_paymob:
        try:
            if order["payment_method"] == "card":
                res = payments.create_payment_key(settings, order)
                _record_pending_tx(db, order["id"], "paymob", res["paymob_order_id"], order["total_minor"], "card")
                return redirect(res["iframe_url"])
            # wallet via Paymob
            if not services.valid_phone(order.get("wallet_phone")):
                raise payments.PaymobError("رقم المحفظة غير مسجل لهذا الطلب")
            res = payments.create_wallet_payment(settings, order, order["wallet_phone"])
            _record_pending_tx(db, order["id"], "paymob", res["paymob_order_id"], order["total_minor"], "wallet")
            return redirect(res["redirect_url"])
        except payments.PaymobError as exc:
            paymob_error = str(exc)
    return render_template("pay_demo.html", order=order, paymob_error=paymob_error,
                           paymob_enabled=use_paymob, settings=settings,
                           demo_mode=True, token=token)


def _record_pending_tx(db, order_id: int, provider: str, ref: str, amount_minor: int, method: str) -> None:
    existing = db.execute(
        "SELECT id FROM payment_transactions WHERE order_id=? AND provider=? AND provider_ref=? AND status='pending'",
        (order_id, provider, ref)).fetchone()
    if existing:
        return
    db.execute(
        "INSERT INTO payment_transactions(order_id, provider, provider_ref, amount_minor, status, method) "
        "VALUES (?,?,?,?,?,?)", (order_id, provider, ref, amount_minor, "pending", method))
    db.execute("UPDATE orders SET payment_provider=?, payment_ref=?, updated_at=? WHERE id=?",
               (provider, ref, services.now_utc(), order_id))
    db.commit()


@bp.route("/pay/<order_number>/demo", methods=["POST"])
def demo_process(order_number: str):
    db = g.db
    order = _load_order(order_number)
    if order["payment_status"] == "paid":
        return redirect(url_for("checkout.success", order_number=order_number, token=order["access_token"]))
    if order["payment_status"] == "failed":
        # allow retrying a failed demo payment
        db.execute("UPDATE orders SET payment_status='pending' WHERE id=?", (order["id"],))
        db.commit()
    result = request.form.get("result", "success")
    method_label = services.PAYMENT_METHODS.get(order["payment_method"], {}).get("label", order["payment_method"])
    if result == "success":
        ref = payments.demo_ref("DEMO")
        services.mark_order_paid(db, order["id"], "demo", ref,
                                 raw=json.dumps({"gateway": "demo", "method": order["payment_method"], "result": "success"}),
                                 method=order["payment_method"])
        flash(f"تمت عملية الدفع بنجاح (بوابة تجريبية) — رقم العملية {ref}", "success")
    else:
        ref = payments.demo_ref("FAILD")
        services.mark_payment_failed(db, order["id"], "demo", ref,
                                     raw=json.dumps({"gateway": "demo", "method": order["payment_method"], "result": "failed"}),
                                     method=order["payment_method"])
        flash("فشلت عملية الدفع (محاكاة). تقدر تحاول تاني أو تختار طريقة دفع أخرى.", "error")
    return redirect(url_for("checkout.success", order_number=order_number, token=order["access_token"]))


@bp.route("/payments/paymob/response")
def paymob_response():
    """Browser redirect back from Paymob iframe (GET with query params + hmac)."""
    db = g.db
    settings = services.get_settings(db)
    secret = settings.get("paymob_hmac_secret") or ""
    args = request.args
    flat = payments.flatten_query(args)
    hm = args.get("hmac")
    tx = db.execute(
        "SELECT * FROM payment_transactions WHERE provider='paymob' AND provider_ref=? ORDER BY id DESC LIMIT 1",
        (args.get("order", ""),)).fetchone()
    if not tx:
        flash("تعذر العثور على عملية الدفع المطابقة.", "error")
        return redirect(url_for("shop.home"))
    order = services.get_order(db, tx["order_id"])
    if not order:
        abort(404)
    token = order["access_token"]
    if not payments.verify_hmac(secret, flat, hm):
        flash("تعذر التحقق من صحة بيانات الدفع (HMAC). الطلب لسه بانتظار التأكيد — تواصل معنا لو المبلغ اخصم.", "error")
        return redirect(url_for("checkout.order_detail", order_number=order["order_number"], token=token))
    success = str(args.get("success", "")).lower() == "true"
    pending = str(args.get("pending", "")).lower() == "true"
    ref = str(args.get("id", "")) or tx["provider_ref"]
    if success and not pending:
        services.mark_order_paid(db, order["id"], "paymob", ref, raw=json.dumps(dict(args)),
                                 method=order["payment_method"], amount_minor=int(args.get("amount_cents") or order["total_minor"]))
        flash("تمت عملية الدفع بنجاح!", "success")
    else:
        services.mark_payment_failed(db, order["id"], "paymob", ref, raw=json.dumps(dict(args)),
                                     method=order["payment_method"])
        flash("لم تكتمل عملية الدفع. تقدر تحاول تاني.", "error")
    return redirect(url_for("checkout.success", order_number=order["order_number"], token=token))


@bp.route("/payments/paymob/webhook", methods=["POST"])
def paymob_webhook():
    """Server-to-server Paymob transaction webhook (POST JSON, HMAC in query string)."""
    db = g.db
    settings = services.get_settings(db)
    secret = settings.get("paymob_hmac_secret") or ""
    payload = request.get_json(silent=True) or {}
    obj = payload.get("obj") or {}
    if not isinstance(obj, dict) or not obj:
        return jsonify({"ok": False, "error": "empty payload"}), 400
    flat = payments.flatten_transaction(obj)
    if not payments.verify_hmac(secret, flat, request.args.get("hmac")):
        return jsonify({"ok": False, "error": "invalid hmac"}), 403
    pm_order = obj.get("order") if isinstance(obj.get("order"), dict) else {}
    merchant_ref = str(pm_order.get("merchant_order_id") or "")
    order = services.get_order_by_number(db, merchant_ref) if merchant_ref else None
    if not order and pm_order.get("id") is not None:
        tx = db.execute(
            "SELECT * FROM payment_transactions WHERE provider='paymob' AND provider_ref=? ORDER BY id DESC LIMIT 1",
            (str(pm_order.get("id")),)).fetchone()
        if tx:
            order = services.get_order(db, tx["order_id"])
    if not order:
        return jsonify({"ok": False, "error": "order not found"}), 404
    success = bool(obj.get("success"))
    pending = bool(obj.get("pending"))
    ref = str(obj.get("id") or "")
    if success and not pending:
        services.mark_order_paid(db, order["id"], "paymob", ref,
                                 raw=json.dumps({"type": payload.get("type"), "id": obj.get("id")}),
                                 method=order["payment_method"],
                                 amount_minor=int(obj.get("amount_cents") or order["total_minor"]))
    elif not success and not pending:
        services.mark_payment_failed(db, order["id"], "paymob", ref,
                                     raw=json.dumps({"type": payload.get("type"), "id": obj.get("id")}),
                                     method=order["payment_method"])
    return jsonify({"ok": True})


@bp.route("/order/<order_number>/success")
def success(order_number: str):
    db = g.db
    order = services.get_order_by_number(db, order_number)
    if not order:
        abort(404)
    if not services.order_can_access(order, request.args.get("token"), session):
        flash("اكتب رقم الطلب ورقم الموبايل عشان تشوف تفاصيل الطلب.", "info")
        return redirect(url_for("checkout.track", order=order_number))
    services.remember_order(session, order)
    settings = services.get_settings(db)
    wa_msg = (f"السلام عليكم، عايز أأكد طلبي رقم {order['order_number']} "
              f"بإجمالي {services.money(order['total_minor'])}")
    from urllib.parse import quote
    wa_link = "https://wa.me/" + settings.get("store_whatsapp", "") + "?text=" + quote(wa_msg)
    # can this failed payment be retried?
    retry = order["payment_method"] in ("card", "wallet") and order["payment_status"] in ("pending", "failed")
    return render_template("order_success.html", order=order, settings=settings, wa_link=wa_link,
                           retry=retry, token=order["access_token"],
                           breadcrumbs=[{"name": "تأكيد الطلب", "url": None}])


@bp.route("/order/<order_number>")
def order_detail(order_number: str):
    db = g.db
    order = _load_order(order_number)
    settings = services.get_settings(db)
    token = request.args.get("token") or order["access_token"]
    retry = order["payment_method"] in ("card", "wallet") and order["payment_status"] in ("pending", "failed") \
        and order["order_status"] != "cancelled"
    step_index = next((i for i, (k, _l) in enumerate(STATUS_STEPS) if k == order["order_status"]), -1)
    if order["order_status"] == "cancelled":
        step_index = -1
    wa_msg = f"السلام عليكم، بخصوص الطلب رقم {order['order_number']}"
    from urllib.parse import quote
    wa_link = "https://wa.me/" + settings.get("store_whatsapp", "") + "?text=" + quote(wa_msg)
    return render_template("order_detail.html", order=order, settings=settings, steps=STATUS_STEPS,
                           step_index=step_index, token=token, retry=retry, wa_link=wa_link,
                           breadcrumbs=[{"name": "طلباتي", "url": url_for("checkout.track")},
                                        {"name": order["order_number"], "url": None}])


@bp.route("/order/<order_number>/invoice")
def invoice(order_number: str):
    order = _load_order(order_number)
    settings = services.get_settings(g.db)
    return render_template("invoice.html", order=order, settings=settings)


@bp.route("/track", methods=["GET", "POST"])
def track():
    db = g.db
    error = ""
    order_number = (request.values.get("order") or "").strip().upper()
    if request.method == "POST":
        phone = services.normalize_phone(request.form.get("phone"))
        order = services.get_order_by_number(db, order_number)
        if order and phone and services.normalize_phone(order["phone"]) == phone:
            services.remember_order(session, order)
            return redirect(url_for("checkout.order_detail", order_number=order["order_number"]))
        error = "رقم الطلب أو رقم الموبايل غير صحيح. راجع البيانات وحاول مرة أخرى."
    recent = []
    tokens = session.get("order_tokens") or {}
    for num in reversed(list(tokens.keys())[-5:]):
        o = services.get_order_by_number(db, num)
        if o:
            recent.append(o)
    return render_template("track.html", error=error, order_number=order_number, recent=recent,
                           breadcrumbs=[{"name": "تتبع الطلب", "url": None}])
