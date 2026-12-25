# -*- coding: utf-8 -*-
"""Admin dashboard: auth, catalogue CRUD, orders, shipments, coupons, reviews, settings."""
from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

from flask import (Blueprint, abort, flash, g, redirect, render_template, request, session,
                   url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from .. import seed_data, services, shipping

bp = Blueprint("admin", __name__, url_prefix="/admin")

ALLOWED_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
SETTINGS_ALLOWED = set(seed_data.SETTINGS.keys()) | {"reviews_auto_publish"}
MONEY_SETTINGS = {"free_shipping_threshold_minor", "cod_fee_minor"}
BOOLEAN_SETTINGS = {
    "payment_card_enabled", "payment_wallet_enabled", "payment_instapay_enabled", "payment_cod_enabled",
    "paymob_enabled", "bosta_enabled", "aramex_enabled", "reviews_auto_publish",
}
SETTINGS_TABS = {
    "store": ["store_name", "store_tagline", "store_address", "store_governorate", "store_hours",
              "store_whatsapp", "store_phone", "store_landline", "store_instagram", "store_map_url",
              "store_map_embed", "free_shipping_threshold_minor", "cod_fee_minor", "low_stock_threshold"],
    "payments": ["payment_card_enabled", "payment_wallet_enabled", "payment_instapay_enabled",
                 "payment_cod_enabled", "instapay_instructions", "wallet_phone", "paymob_enabled",
                 "paymob_api_key", "paymob_hmac_secret", "paymob_iframe_id", "paymob_integration_id_card",
                 "paymob_integration_id_wallet", "paymob_base_url"],
    "shipping": ["bosta_enabled", "bosta_api_key", "bosta_city_code", "bosta_webhook_secret",
                 "aramex_enabled", "aramex_username", "aramex_password", "aramex_account_number",
                 "aramex_account_pin", "aramex_account_entity", "aramex_account_country_code",
                 "aramex_base_url", "carrier_mode"],
    "content": ["hero_eyebrow", "hero_title", "hero_title_accent", "hero_subtitle", "announcement",
                "reviews_auto_publish"],
}


def admin_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if not session.get("admin_id"):
            nxt = request.full_path.rstrip("?") if request.method == "GET" else ""
            return redirect(url_for("admin.login", next=nxt))
        g.admin = g.db.execute("SELECT id, username FROM admin_users WHERE id=?", (session["admin_id"],)).fetchone()
        if not g.admin:
            session.pop("admin_id", None)
            return redirect(url_for("admin.login"))
        return view(*args, **kwargs)
    return wrapper


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
@bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin_id"):
        return redirect(url_for("admin.dashboard"))
    error = ""
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        row = g.db.execute("SELECT * FROM admin_users WHERE username=?", (username,)).fetchone()
        if row and check_password_hash(row["password_hash"], password):
            session.clear()
            session["admin_id"] = row["id"]
            session.permanent = False
            nxt = request.form.get("next") or ""
            if not nxt.startswith("/admin"):
                nxt = url_for("admin.dashboard")
            return redirect(nxt)
        error = "اسم المستخدم أو كلمة المرور غير صحيحة"
    return render_template("admin/login.html", error=error, next=request.args.get("next", ""))


@bp.route("/logout", methods=["POST"])
def logout():
    session.pop("admin_id", None)
    return redirect(url_for("admin.login"))


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
@bp.route("/")
@admin_required
def dashboard():
    db = g.db
    stats = services.dashboard_stats(db)
    sales = services.daily_sales(db, 7)
    max_total = max([s["total"] for s in sales] + [1])
    for s in sales:
        s["height"] = max(4, round(s["total"] / max_total * 100))
    recent_orders = [dict(r) for r in db.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 7")]
    top = services.top_products(db, 5)
    low_stock = [dict(r) for r in db.execute(
        "SELECT * FROM products WHERE is_active=1 AND stock_quantity <= ? ORDER BY stock_quantity LIMIT 8",
        (services.setting_int(db, "low_stock_threshold", 5),))]
    pending_reviews = [dict(r) for r in db.execute(
        "SELECT r.*, p.name product_name, p.slug product_slug FROM reviews r JOIN products p ON p.id=r.product_id "
        "WHERE r.is_approved=0 ORDER BY r.id DESC LIMIT 5")]
    messages = [dict(r) for r in db.execute("SELECT * FROM messages WHERE is_read=0 ORDER BY id DESC LIMIT 5")]
    settings = services.get_settings(db)
    return render_template("admin/dashboard.html", stats=stats, sales=sales, recent_orders=recent_orders,
                           top=top, low_stock=low_stock, pending_reviews=pending_reviews, messages=messages,
                           settings=settings, active="dashboard")


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------
@bp.route("/orders")
@admin_required
def orders():
    db = g.db
    where, params = ["1=1"], []
    status = request.args.get("status", "")
    pay = request.args.get("payment", "")
    q = (request.args.get("q") or "").strip()
    if status in services.ORDER_STATUSES:
        where.append("order_status=?"); params.append(status)
    if pay in services.PAYMENT_STATUSES:
        where.append("payment_status=?"); params.append(pay)
    if q:
        like = f"%{q}%"
        where.append("(order_number LIKE ? OR customer_name LIKE ? OR phone LIKE ?)")
        params += [like, like, like]
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1
    per_page = 15
    sql_where = " AND ".join(where)
    total = db.execute(f"SELECT COUNT(*) FROM orders WHERE {sql_where}", params).fetchone()[0]
    pages = max(1, (total + per_page - 1) // per_page)
    page = min(page, pages)
    rows = [dict(r) for r in db.execute(
        f"SELECT * FROM orders WHERE {sql_where} ORDER BY id DESC LIMIT ? OFFSET ?",
        params + [per_page, (page - 1) * per_page])]
    counts = {r["order_status"]: r["c"] for r in db.execute(
        "SELECT order_status, COUNT(*) c FROM orders GROUP BY order_status")}
    return render_template("admin/orders.html", orders=rows, total=total, page=page, pages=pages,
                           status=status, payment=pay, q=q, counts=counts, active="orders")


@bp.route("/orders/<int:order_id>")
@admin_required
def order_detail(order_id: int):
    db = g.db
    order = services.get_order(db, order_id)
    if not order:
        abort(404)
    return render_template("admin/order_detail.html", order=order, active="orders")


@bp.route("/orders/<int:order_id>/status", methods=["POST"])
@admin_required
def order_status(order_id: int):
    status = request.form.get("status", "")
    note = (request.form.get("note") or "").strip()
    if status not in services.ORDER_STATUSES:
        flash("حالة غير معروفة", "error")
    else:
        services.update_order_status(g.db, order_id, status, note)
        flash(f"تم تحديث حالة الطلب إلى «{services.ORDER_STATUSES[status]}»", "success")
    return redirect(url_for("admin.order_detail", order_id=order_id))


@bp.route("/orders/<int:order_id>/ship", methods=["POST"])
@admin_required
def order_ship(order_id: int):
    db = g.db
    order = services.get_order(db, order_id)
    if not order:
        abort(404)
    simulate = request.form.get("simulate") == "1"
    provider = request.form.get("provider") or order["shipping_provider"]
    if order["order_status"] == "cancelled":
        flash("لا يمكن إنشاء شحنة لطلب ملغي", "error")
        return redirect(url_for("admin.order_detail", order_id=order_id))
    res = shipping.create_shipment(db, order, force_simulate=simulate, provider=provider)
    if not res.get("ok"):
        flash("فشل إنشاء الشحنة: " + res.get("error", "خطأ غير معروف"), "error")
        return redirect(url_for("admin.order_detail", order_id=order_id))
    services.set_order_tracking(db, order_id, res["tracking_number"], res["carrier"],
                                res.get("tracking_url", ""), res.get("shipment_id", ""))
    label = "شحنة تجريبية" if res.get("simulated") else "شحنة حقيقية"
    services.add_shipping_event(db, order_id, "shipped",
                                f"{res['message']} — {label} — رقم التتبع {res['tracking_number']}")
    flash(f"تم إنشاء الشحنة ({label}) — رقم التتبع {res['tracking_number']}", "success")
    return redirect(url_for("admin.order_detail", order_id=order_id))


@bp.route("/orders/<int:order_id>/tracking", methods=["POST"])
@admin_required
def order_tracking(order_id: int):
    db = g.db
    tracking_number = (request.form.get("tracking_number") or "").strip()[:80]
    carrier = (request.form.get("carrier") or "").strip()[:60]
    provider = request.form.get("provider") or ""
    url = (request.form.get("tracking_url") or "").strip()[:300]
    if provider in services.CARRIERS and not carrier:
        carrier = services.CARRIERS[provider]["label"]
    if tracking_number and not url and provider in ("bosta", "aramex"):
        url = shipping.tracking_url(provider, tracking_number)
    services.set_order_tracking(db, order_id, tracking_number, carrier, url, "")
    flash("تم حفظ بيانات التتبع", "success")
    return redirect(url_for("admin.order_detail", order_id=order_id))


@bp.route("/orders/<int:order_id>/ship-event", methods=["POST"])
@admin_required
def order_ship_event(order_id: int):
    db = g.db
    valid = {k: n for k, n in services.SHIPPING_EVENTS}
    status = request.form.get("status", "")
    note = (request.form.get("note") or "").strip()
    if status not in valid:
        flash("حالة شحن غير معروفة", "error")
    else:
        order = services.get_order(db, order_id)
        if not order:
            abort(404)
        services.add_shipping_event(db, order_id, status, note or valid[status])
        if status == "in_transit" and order["order_status"] in ("pending", "confirmed", "processing"):
            services.update_order_status(db, order_id, "shipped", "الشحنة في الطريق")
        flash("تمت إضافة تحديث الشحنة", "success")
    return redirect(url_for("admin.order_detail", order_id=order_id))


@bp.route("/orders/<int:order_id>/mark-paid", methods=["POST"])
@admin_required
def order_mark_paid(order_id: int):
    db = g.db
    order = services.get_order(db, order_id)
    if not order:
        abort(404)
    ref = (request.form.get("ref") or "").strip() or f"MANUAL-{order['order_number']}"
    if order["payment_status"] == "paid":
        flash("الطلب مسجل كمدفوع بالفعل", "info")
    else:
        services.mark_order_paid(db, order_id, "manual", ref, raw="manual confirmation by admin",
                                 method=order["payment_method"])
        flash("تم تسجيل الدفع وتأكيد الطلب", "success")
    return redirect(url_for("admin.order_detail", order_id=order_id))


@bp.route("/orders/<int:order_id>/cancel", methods=["POST"])
@admin_required
def order_cancel(order_id: int):
    db = g.db
    reason = (request.form.get("reason") or "").strip()
    services.cancel_order(db, order_id, reason or "تم إلغاء الطلب بواسطة الإدارة", by_admin=True)
    flash("تم إلغاء الطلب وإرجاع الكميات للمخزون", "success")
    return redirect(url_for("admin.order_detail", order_id=order_id))


@bp.route("/orders/<int:order_id>/invoice")
@admin_required
def order_invoice(order_id: int):
    order = services.get_order(g.db, order_id)
    if not order:
        abort(404)
    return render_template("invoice.html", order=order, settings=services.get_settings(g.db), admin=True)


# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------
def _slugify(text: str) -> str:
    text = (text or "").strip().lower()
    text = re.sub(r"[^a-z0-9\u0600-\u06FF]+", "-", text)
    text = re.sub(r"-+", "-", text).strip("-")
    return text


def _specs_to_text(specs) -> str:
    return "\n".join(f"{a} | {b}" for a, b in specs)


def _parse_lines(text: str) -> list[str]:
    return [ln.strip() for ln in (text or "").splitlines() if ln.strip()]


def _next_image_index(folder: Path) -> int:
    if not folder.exists():
        return 1
    nums = []
    for p in folder.iterdir():
        digits = "".join(c for c in p.stem if c.isdigit())
        if digits:
            nums.append(int(digits))
    return max(nums + [0]) + 1


def _save_uploads(product_id: int, slug: str, files) -> int:
    from flask import current_app
    folder = Path(current_app.static_folder) / "products" / slug
    folder.mkdir(parents=True, exist_ok=True)
    idx = _next_image_index(folder)
    order = g.db.execute("SELECT COALESCE(MAX(sort_order), -1) FROM product_images WHERE product_id=?",
                         (product_id,)).fetchone()[0] + 1
    saved = 0
    for f in files:
        if not f or not f.filename:
            continue
        ext = Path(f.filename).suffix.lower()
        if ext not in ALLOWED_IMAGE_EXT:
            flash(f"صيغة الصورة {ext} غير مدعومة (المسموح: JPG, PNG, WEBP)", "error")
            continue
        name = f"img_{idx}{ext}"
        f.save(str(folder / name))
        g.db.execute("INSERT INTO product_images(product_id, path, alt, sort_order) VALUES (?,?,?,?)",
                     (product_id, f"products/{slug}/{name}", "", order))
        idx += 1
        order += 1
        saved += 1
    return saved


def _product_form(product: dict | None = None, selected_cats=None, selected_models=None, form=None):
    db = g.db
    cats = services.get_categories(db)
    cat_tree = [c for c in cats if c["parent_id"] is None]
    models = [dict(r) for r in db.execute("SELECT * FROM printer_models ORDER BY series, name")]
    series: dict[str, list] = {}
    for m in models:
        series.setdefault(m["series"], []).append(m)
    spec_text = form.get("specs_text") if form else (_specs_to_text(product.get("specs", [])) if product else "")
    hl_text = form.get("highlights_text") if form else ("\n".join(product.get("highlights", [])) if product else "")
    return render_template(
        "admin/product_form.html", product=product or {}, cat_tree=cat_tree,
        selected_cats=selected_cats or [], selected_models=selected_models or [],
        series=series, spec_text=spec_text, hl_text=hl_text, form=form or {}, active="products",
    )


def _apply_product_form(product_id: int | None):
    """Validate & persist product form. Returns (product_id | None, errors)."""
    db = g.db
    errors: list[str] = []
    f = request.form
    name = (f.get("name") or "").strip()
    if len(name) < 2:
        errors.append("اسم المنتج مطلوب")
    slug = (f.get("slug") or "").strip().lower()
    if product_id:
        row = db.execute("SELECT slug FROM products WHERE id=?", (product_id,)).fetchone()
        if not row:
            abort(404)
        slug = row["slug"]
    else:
        if not slug:
            slug = _slugify(name)
        slug = re.sub(r"[^a-z0-9-]+", "-", slug).strip("-")
        if not slug:
            slug = "product-" + secrets.token_hex(3)
        if db.execute("SELECT 1 FROM products WHERE slug=?", (slug,)).fetchone():
            errors.append(f"الرابط المختصر (slug) «{slug}» مستخدم بالفعل")
    price = services.parse_minor(f.get("price"))
    if price <= 0:
        errors.append("اكتب سعر صحيح بالجنيه المصري")
    compare_raw = (f.get("compare_at") or "").strip()
    compare = services.parse_minor(compare_raw) if compare_raw else None
    if compare is not None and compare <= price:
        compare = None
    stock_raw = (f.get("stock_quantity") or "0").strip()
    try:
        stock = max(0, int(stock_raw))
    except ValueError:
        stock = 0
    condition = f.get("condition") if f.get("condition") in services.CONDITIONS else "new"
    technology = f.get("technology") if f.get("technology") in services.TECHNOLOGIES else ""
    color_mode = f.get("color_mode") if f.get("color_mode") in services.COLOR_MODES else ""
    authenticity = f.get("authenticity") if f.get("authenticity") in services.AUTHENTICITY else ""
    functions = [x for x in f.getlist("functions") if x in services.FUNCTIONS]
    connectivity = [x for x in f.getlist("connectivity") if x in services.CONNECTIVITY]
    cats = [c for c in f.getlist("categories") if db.execute("SELECT 1 FROM categories WHERE slug=?", (c,)).fetchone()]
    if not cats:
        errors.append("اختر قسم واحد على الأقل")
    primary = f.get("primary_category") if f.get("primary_category") in cats else (cats[0] if cats else "")
    specs = _parse_specs(f.get("specs_text") or "")
    highlights = _parse_lines(f.get("highlights_text") or "")
    models = [m for m in f.getlist("models") if db.execute("SELECT 1 FROM printer_models WHERE key=?", (m,)).fetchone()]
    if errors:
        return None, errors

    primary_id = db.execute("SELECT id FROM categories WHERE slug=?", (primary,)).fetchone()["id"] if primary else None
    now = services.now_utc()
    values = (
        name, (f.get("short_desc") or "").strip(), (f.get("description") or "").strip(), price, compare,
        condition, technology, color_mode, json.dumps(functions), json.dumps(connectivity), authenticity,
        json.dumps(specs, ensure_ascii=False), json.dumps(highlights, ensure_ascii=False), stock,
        1 if f.get("is_active") else 0, 1 if f.get("is_featured") else 0, 1 if f.get("is_best_seller") else 0,
        1 if f.get("is_new_arrival") else 0, (f.get("highlight") or "").strip()[:60], primary_id,
    )
    if product_id:
        db.execute(
            "UPDATE products SET name=?, short_desc=?, description=?, price_minor=?, compare_at_minor=?, "
            "condition=?, technology=?, color_mode=?, functions=?, connectivity=?, authenticity=?, specs=?, "
            "highlights=?, stock_quantity=?, is_active=?, is_featured=?, is_best_seller=?, is_new_arrival=?, "
            "highlight=?, primary_category_id=?, updated_at=? WHERE id=?",
            values + (now, product_id),
        )
    else:
        cur = db.execute(
            "INSERT INTO products(name, short_desc, description, price_minor, compare_at_minor, condition, "
            "technology, color_mode, functions, connectivity, authenticity, specs, highlights, stock_quantity, "
            "is_active, is_featured, is_best_seller, is_new_arrival, highlight, primary_category_id, slug, "
            "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            values + (slug, now, now),
        )
        product_id = cur.lastrowid
    db.execute("DELETE FROM product_categories WHERE product_id=?", (product_id,))
    for c in cats:
        cid = db.execute("SELECT id FROM categories WHERE slug=?", (c,)).fetchone()["id"]
        db.execute("INSERT OR IGNORE INTO product_categories(product_id, category_id) VALUES (?,?)", (product_id, cid))
    db.execute("DELETE FROM product_models WHERE product_id=?", (product_id,))
    for m in models:
        mid = db.execute("SELECT id FROM printer_models WHERE key=?", (m,)).fetchone()["id"]
        db.execute("INSERT OR IGNORE INTO product_models(product_id, model_id) VALUES (?,?)", (product_id, mid))
    db.commit()
    saved = _save_uploads(product_id, slug, request.files.getlist("images"))
    if saved:
        db.commit()
    return product_id, []


def _find_product_images(product_id: int) -> list:
    return [dict(r) for r in g.db.execute(
        "SELECT * FROM product_images WHERE product_id=? ORDER BY sort_order, id", (product_id,))]


def _parse_specs(text: str) -> list[list[str]]:
    out = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        sep = "|" if "|" in line else (":" if ":" in line else None)
        if not sep:
            continue
        k, v = line.split(sep, 1)
        if k.strip() and v.strip():
            out.append([k.strip(), v.strip()])
    return out


@bp.route("/products")
@admin_required
def products():
    db = g.db
    where, params = ["1=1"], []
    q = (request.args.get("q") or "").strip()
    cat = request.args.get("cat", "")
    status = request.args.get("status", "")
    if q:
        like = f"%{q}%"
        where.append("(p.name LIKE ? OR p.slug LIKE ?)")
        params += [like, like]
    if cat:
        ids = services.category_descendants(db, cat)
        if ids:
            marks = ",".join("?" for _ in ids)
            where.append(f"EXISTS (SELECT 1 FROM product_categories pc WHERE pc.product_id=p.id AND pc.category_id IN ({marks}))")
            params += ids
        else:
            where.append("0=1")
    if status == "active":
        where.append("p.is_active=1")
    elif status == "inactive":
        where.append("p.is_active=0")
    elif status == "low":
        where.append("p.stock_quantity <= ?")
        params.append(services.setting_int(db, "low_stock_threshold", 5))
    try:
        page = max(1, int(request.args.get("page", "1")))
    except ValueError:
        page = 1
    per_page = 15
    sw = " AND ".join(where)
    total = db.execute(f"SELECT COUNT(*) FROM products p WHERE {sw}", params).fetchone()[0]
    pages = max(1, (total + per_page - 1) // per_page)
    page = min(page, pages)
    rows = db.execute(
        f"SELECT p.*, (SELECT path FROM product_images pi WHERE pi.product_id=p.id ORDER BY sort_order, id LIMIT 1) image "
        f"FROM products p WHERE {sw} ORDER BY p.id DESC LIMIT ? OFFSET ?",
        params + [per_page, (page - 1) * per_page]).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        img = db.execute("SELECT path FROM product_images WHERE product_id=? ORDER BY sort_order, id LIMIT 1",
                         (d["id"],)).fetchone()
        d["image"] = img["path"] if img else ""
        d["cats"] = [x["name"] for x in db.execute(
            "SELECT c.name FROM product_categories pc JOIN categories c ON c.id=pc.category_id WHERE pc.product_id=?",
            (d["id"],))]
        items.append(d)
    cats = [c for c in services.get_categories(db) if c["parent_id"] is None]
    return render_template("admin/products.html", products=items, total=total, page=page, pages=pages, q=q,
                           cat=cat, status=status, cats=cats, active="products")


@bp.route("/products/new", methods=["GET", "POST"])
@admin_required
def product_new():
    if request.method == "POST":
        pid, errors = _apply_product_form(None)
        if errors:
            for e in errors:
                flash(e, "error")
            return _product_form(None, request.form.getlist("categories"), request.form.getlist("models"), request.form)
        flash("تم إضافة المنتج بنجاح", "success")
        return redirect(url_for("admin.product_edit", product_id=pid))
    return _product_form(None, [], [])


@bp.route("/products/<int:product_id>/edit", methods=["GET", "POST"])
@admin_required
def product_edit(product_id: int):
    db = g.db
    row = db.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
    if not row:
        abort(404)
    if request.method == "POST":
        pid, errors = _apply_product_form(product_id)
        if errors:
            for e in errors:
                flash(e, "error")
            return redirect(url_for("admin.product_edit", product_id=product_id))
        flash("تم حفظ تعديلات المنتج", "success")
        return redirect(url_for("admin.product_edit", product_id=product_id))
    product = services.get_product(db, row["slug"], include_inactive=True)
    sel_cats = [c["slug"] for c in product.get("categories", [])]
    sel_models = [r["key"] for r in db.execute(
        "SELECT m.key FROM product_models pm JOIN printer_models m ON m.id=pm.model_id WHERE pm.product_id=?",
        (product_id,))]
    return _product_form(product, sel_cats, sel_models)


@bp.route("/products/<int:product_id>/delete", methods=["POST"])
@admin_required
def product_delete(product_id: int):
    db = g.db
    row = db.execute("SELECT id, name FROM products WHERE id=?", (product_id,)).fetchone()
    if not row:
        abort(404)
    db.execute("DELETE FROM products WHERE id=?", (product_id,))
    db.commit()
    flash(f"تم حذف المنتج «{row['name']}»", "success")
    return redirect(url_for("admin.products"))


@bp.route("/products/<int:product_id>/image/<int:image_id>/delete", methods=["POST"])
@admin_required
def product_image_delete(product_id: int, image_id: int):
    from flask import current_app
    db = g.db
    img = db.execute("SELECT * FROM product_images WHERE id=? AND product_id=?", (image_id, product_id)).fetchone()
    if not img:
        abort(404)
    path = Path(current_app.static_folder) / img["path"]
    try:
        if path.exists() and path.resolve().is_relative_to(Path(current_app.static_folder).resolve() / "products"):
            path.unlink()
    except OSError:
        pass
    db.execute("DELETE FROM product_images WHERE id=?", (image_id,))
    db.commit()
    flash("تم حذف الصورة", "success")
    return redirect(url_for("admin.product_edit", product_id=product_id))


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------
@bp.route("/categories", methods=["GET", "POST"])
@admin_required
def categories():
    db = g.db
    if request.method == "POST":
        cid = request.form.get("id")
        slug = re.sub(r"[^a-z0-9-]+", "-", (request.form.get("slug") or "").strip().lower()).strip("-")
        name = (request.form.get("name") or "").strip()
        if len(name) < 2 or not slug:
            flash("اسم القسم والرابط المختصر مطلوبان (Slug بأحرف إنجليزية)", "error")
            return redirect(url_for("admin.categories"))
        parent_raw = request.form.get("parent_id") or ""
        parent_id = int(parent_raw) if parent_raw.isdigit() else None
        if parent_id and cid and int(cid) == parent_id:
            parent_id = None
        icon = (request.form.get("icon") or "tag").strip()
        data = (slug, name, parent_id, icon, (request.form.get("description") or "").strip(),
                (request.form.get("tagline") or "").strip(), int(request.form.get("sort_order") or 0),
                1 if request.form.get("is_featured") else 0, 1 if request.form.get("is_active") else 0)
        try:
            if cid and cid.isdigit():
                db.execute(
                    "UPDATE categories SET slug=?, name=?, parent_id=?, icon=?, description=?, tagline=?, "
                    "sort_order=?, is_featured=?, is_active=? WHERE id=?", data + (int(cid),))
                flash("تم تحديث القسم", "success")
            else:
                db.execute(
                    "INSERT INTO categories(slug, name, parent_id, icon, description, tagline, sort_order, "
                    "is_featured, is_active) VALUES (?,?,?,?,?,?,?,?,?)", data)
                flash("تم إضافة القسم", "success")
            db.commit()
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            flash("تعذر الحفظ: الرابط المختصر مستخدم بالفعل" if "UNIQUE" in str(exc) else f"تعذر الحفظ: {exc}", "error")
        return redirect(url_for("admin.categories"))
    counts = services.category_counts(db)
    cats = sorted(services.get_categories(db, include_inactive=True), key=lambda c: (c["parent_id"] is not None, c["sort_order"], c["id"]))
    direct = {r["cid"]: r["c"] for r in db.execute(
        "SELECT category_id cid, COUNT(*) c FROM product_categories GROUP BY category_id")}
    for c in cats:
        c["product_count"] = counts.get(c["slug"], 0)
        c["direct_count"] = direct.get(c["id"], 0)
    editing = None
    edit_id = request.args.get("edit")
    if edit_id and edit_id.isdigit():
        row = db.execute("SELECT * FROM categories WHERE id=?", (int(edit_id),)).fetchone()
        editing = dict(row) if row else None
    parents = [c for c in cats if c["parent_id"] is None]
    return render_template("admin/categories.html", cats=cats, editing=editing, parents=parents, active="categories")


@bp.route("/categories/<int:cat_id>/delete", methods=["POST"])
@admin_required
def category_delete(cat_id: int):
    db = g.db
    used = db.execute("SELECT COUNT(*) FROM product_categories WHERE category_id=?", (cat_id,)).fetchone()[0]
    has_children = db.execute("SELECT COUNT(*) FROM categories WHERE parent_id=?", (cat_id,)).fetchone()[0]
    if used or has_children:
        db.execute("UPDATE categories SET is_active=0 WHERE id=?", (cat_id,))
        db.commit()
        flash("القسم مستخدم في منتجات/أقسام فرعية، فتم إخفاؤه بدل حذفه", "info")
    else:
        db.execute("DELETE FROM categories WHERE id=?", (cat_id,))
        db.commit()
        flash("تم حذف القسم", "success")
    return redirect(url_for("admin.categories"))


# ---------------------------------------------------------------------------
# Coupons
# ---------------------------------------------------------------------------
@bp.route("/coupons", methods=["GET", "POST"])
@admin_required
def coupons():
    db = g.db
    editing = None
    if request.method == "POST":
        cid = request.form.get("id")
        code = re.sub(r"[^A-Za-z0-9_-]", "", (request.form.get("code") or "").strip().upper())
        ctype = request.form.get("type") if request.form.get("type") in ("percent", "fixed") else "percent"
        if not code:
            flash("اكتب كود الكوبون (حروف وأرقام إنجليزية)", "error")
            return redirect(url_for("admin.coupons"))
        if ctype == "percent":
            value = max(1, min(90, int(float(request.form.get("value") or 0))))
            max_disc_raw = (request.form.get("max_discount") or "").strip()
            max_disc = services.parse_minor(max_disc_raw) if max_disc_raw else None
        else:
            value = services.parse_minor(request.form.get("value"))
            max_disc = None
        min_order = services.parse_minor(request.form.get("min_order") or "0")
        try:
            max_uses = max(0, int(request.form.get("max_uses") or "0"))
        except ValueError:
            max_uses = 0
        expires = (request.form.get("expires_at") or "").strip()
        expires = expires.replace("T", " ") + ":00" if re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$", expires) else (expires or None)
        desc = (request.form.get("description") or "").strip()
        active = 1 if request.form.get("is_active") else 0
        try:
            if cid and cid.isdigit():
                db.execute(
                    "UPDATE coupons SET code=?, type=?, value=?, min_order_minor=?, max_discount_minor=?, max_uses=?, "
                    "is_active=?, description=?, expires_at=? WHERE id=?",
                    (code, ctype, value, min_order, max_disc, max_uses, active, desc, expires, int(cid)))
                flash("تم تحديث الكوبون", "success")
            else:
                db.execute(
                    "INSERT INTO coupons(code, type, value, min_order_minor, max_discount_minor, max_uses, is_active, "
                    "description, expires_at) VALUES (?,?,?,?,?,?,?,?,?)",
                    (code, ctype, value, min_order, max_disc, max_uses, active, desc, expires))
                flash("تم إضافة الكوبون", "success")
            db.commit()
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            flash("تعذر الحفظ: الكود مستخدم بالفعل" if "UNIQUE" in str(exc) else f"تعذر الحفظ: {exc}", "error")
        return redirect(url_for("admin.coupons"))
    edit_id = request.args.get("edit")
    if edit_id and edit_id.isdigit():
        row = db.execute("SELECT * FROM coupons WHERE id=?", (int(edit_id),)).fetchone()
        editing = dict(row) if row else None
    rows = [dict(r) for r in db.execute("SELECT * FROM coupons ORDER BY id DESC")]
    return render_template("admin/coupons.html", coupons=rows, editing=editing, active="coupons")


@bp.route("/coupons/<int:coupon_id>/delete", methods=["POST"])
@admin_required
def coupon_delete(coupon_id: int):
    g.db.execute("DELETE FROM coupons WHERE id=?", (coupon_id,))
    g.db.commit()
    flash("تم حذف الكوبون", "success")
    return redirect(url_for("admin.coupons"))


# ---------------------------------------------------------------------------
# Reviews
# ---------------------------------------------------------------------------
@bp.route("/reviews")
@admin_required
def reviews():
    db = g.db
    flt = request.args.get("filter", "pending")
    where = "1=1" if flt == "all" else ("r.is_approved=0" if flt == "pending" else "r.is_approved=1")
    rows = [dict(r) for r in db.execute(
        f"SELECT r.*, p.name product_name, p.slug product_slug FROM reviews r JOIN products p ON p.id=r.product_id "
        f"WHERE {where} ORDER BY r.id DESC LIMIT 200")]
    counts = {
        "pending": db.execute("SELECT COUNT(*) FROM reviews WHERE is_approved=0").fetchone()[0],
        "all": db.execute("SELECT COUNT(*) FROM reviews").fetchone()[0],
    }
    return render_template("admin/reviews.html", reviews=rows, flt=flt, counts=counts, active="reviews")


@bp.route("/reviews/<int:review_id>/<action>", methods=["POST"])
@admin_required
def review_action(review_id: int, action: str):
    db = g.db
    if action == "approve":
        db.execute("UPDATE reviews SET is_approved=1 WHERE id=?", (review_id,))
        flash("تم نشر التقييم", "success")
    elif action == "unapprove":
        db.execute("UPDATE reviews SET is_approved=0 WHERE id=?", (review_id,))
        flash("تم إخفاء التقييم", "success")
    elif action == "delete":
        db.execute("DELETE FROM reviews WHERE id=?", (review_id,))
        flash("تم حذف التقييم", "success")
    db.commit()
    return redirect(request.referrer or url_for("admin.reviews"))


# ---------------------------------------------------------------------------
# Messages
# ---------------------------------------------------------------------------
@bp.route("/messages")
@admin_required
def messages():
    db = g.db
    rows = [dict(r) for r in db.execute("SELECT * FROM messages ORDER BY is_read ASC, id DESC LIMIT 200")]
    return render_template("admin/messages.html", messages=rows, active="messages")


@bp.route("/messages/<int:msg_id>/<action>", methods=["POST"])
@admin_required
def message_action(msg_id: int, action: str):
    db = g.db
    if action == "read":
        db.execute("UPDATE messages SET is_read=1 WHERE id=?", (msg_id,))
    elif action == "unread":
        db.execute("UPDATE messages SET is_read=0 WHERE id=?", (msg_id,))
    elif action == "delete":
        db.execute("DELETE FROM messages WHERE id=?", (msg_id,))
    db.commit()
    return redirect(url_for("admin.messages"))


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
@bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    db = g.db
    if request.method == "POST":
        tab = request.form.get("tab", "store")
        keys = SETTINGS_TABS.get(tab, [])
        for key in keys:
            if key not in SETTINGS_ALLOWED:
                continue
            if key in MONEY_SETTINGS:
                val = str(services.parse_minor(request.form.get(key) or "0"))
            elif key in BOOLEAN_SETTINGS:
                val = "1" if request.form.get(key) else "0"
            else:
                val = (request.form.get(key) or "").strip()[:2000]
            db.execute("INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                       (key, val))
        db.commit()
        g.pop("settings", None)
        flash("تم حفظ الإعدادات", "success")
        return redirect(url_for("admin.settings", tab=request.form.get("tab", "store")))
    tab = request.args.get("tab", "store")
    if tab not in SETTINGS_TABS and tab != "account":
        tab = "store"
    current = services.get_settings(db)
    return render_template("admin/settings.html", s=current, tab=tab, active="settings",
                           governorates=services.get_governorates(db))


@bp.route("/account", methods=["POST"])
@admin_required
def account():
    db = g.db
    current_password = request.form.get("current_password") or ""
    new_password = request.form.get("new_password") or ""
    row = db.execute("SELECT * FROM admin_users WHERE id=?", (g.admin["id"],)).fetchone()
    if not check_password_hash(row["password_hash"], current_password):
        flash("كلمة المرور الحالية غير صحيحة", "error")
    elif len(new_password) < 8:
        flash("كلمة المرور الجديدة لازم تكون 8 أحرف على الأقل", "error")
    else:
        db.execute("UPDATE admin_users SET password_hash=? WHERE id=?",
                   (generate_password_hash(new_password), g.admin["id"]))
        db.commit()
        flash("تم تغيير كلمة المرور", "success")
    return redirect(url_for("admin.settings", tab="account"))
