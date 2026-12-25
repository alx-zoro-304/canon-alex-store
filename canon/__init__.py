# -*- coding: utf-8 -*-
"""Canon Alex — application factory."""
from __future__ import annotations

import hmac as hmac_mod
import secrets
from datetime import datetime

from flask import Flask, g, render_template, request, session, url_for
from markupsafe import Markup

from . import db as db_module
from . import services
from .icons import icon, icon_exists

EXEMPT_CSRF = {"checkout.paymob_webhook"}


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.config.update(
        SECRET_KEY=None,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=False,
        MAX_CONTENT_LENGTH=8 * 1024 * 1024,
        CSRF_ENABLED=True,
        DATABASE=None,
        SITE_URL="",
    )
    if config:
        app.config.update(config)
    if not app.config.get("SECRET_KEY"):
        app.config["SECRET_KEY"] = db_module.get_secret_key()

    # Database bootstrap (idempotent)
    db_module.init_db(path=app.config.get("DATABASE"))

    from .blueprints.shop import bp as shop_bp
    from .blueprints.cart import bp as cart_bp
    from .blueprints.checkout import bp as checkout_bp
    from .blueprints.content import bp as content_bp
    from .blueprints.api import bp as api_bp
    from .blueprints.admin import bp as admin_bp

    for bp in (shop_bp, cart_bp, checkout_bp, content_bp, api_bp, admin_bp):
        app.register_blueprint(bp)

    # ------------------------------------------------------------------ DB
    @app.before_request
    def _open_db():
        g.db = db_module.connect(app.config.get("DATABASE") or db_module.DB_PATH)

    @app.teardown_appcontext
    def _close_db(_exc):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    # ------------------------------------------------------------------ CSRF
    def csrf_token() -> str:
        token = session.get("_csrf")
        if not token:
            token = secrets.token_urlsafe(32)
            session["_csrf"] = token
        return token

    @app.before_request
    def _csrf_protect():
        if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
            return None
        if not app.config.get("CSRF_ENABLED", True):
            return None
        if request.endpoint in EXEMPT_CSRF:
            return None
        sent = request.headers.get("X-CSRF-Token") or request.form.get("_csrf") or ""
        if request.is_json and not sent:
            data = request.get_json(silent=True) or {}
            sent = data.get("_csrf", "") if isinstance(data, dict) else ""
        expected = session.get("_csrf") or ""
        if not expected or not sent or not hmac_mod.compare_digest(str(sent), str(expected)):
            if request.is_json or request.headers.get("X-Requested-With") == "fetch":
                return {"ok": False, "message": "انتهت صلاحية الجلسة، حدّث الصفحة وحاول مرة أخرى."}, 400
            return render_template("errors/error.html", code=400,
                                   message="انتهت صلاحية الجلسة، ارجع للصفحة السابقة وحاول مرة أخرى."), 400
        return None

    # ------------------------------------------------------------------ filters
    @app.template_filter("money")
    def _money(minor):
        return services.money(minor)

    @app.template_filter("money_plain")
    def _money_plain(minor):
        return services.money_plain(minor)

    @app.template_filter("dt_ar")
    def _dt_ar(value):
        return services.to_cairo(value)

    @app.template_filter("date_ar")
    def _date_ar(value):
        return services.date_short(value)

    @app.template_filter("phone_ar")
    def _phone_ar(value):
        return services.phone_display(value)

    @app.template_filter("rating_width")
    def _rating_width(value):
        try:
            return max(0, min(100, round(float(value) * 20)))
        except Exception:
            return 0

    @app.template_filter("fromjson")
    def _fromjson(value):
        import json
        try:
            return json.loads(value) if isinstance(value, str) else value
        except Exception:
            return []

    # ------------------------------------------------------------------ globals
    app.jinja_env.globals.update(
        icon=icon,
        icon_exists=icon_exists,
        csrf_token=csrf_token,
        ORDER_STATUSES=services.ORDER_STATUSES,
        PAYMENT_STATUSES=services.PAYMENT_STATUSES,
        CONDITIONS=services.CONDITIONS,
        TECHNOLOGIES=services.TECHNOLOGIES,
        COLOR_MODES=services.COLOR_MODES,
        FUNCTIONS=services.FUNCTIONS,
        CONNECTIVITY=services.CONNECTIVITY,
        AUTHENTICITY=services.AUTHENTICITY,
        CARRIERS=services.CARRIERS,
        SHIPPING_EVENTS=services.SHIPPING_EVENTS,
        now_year=lambda: datetime.now().year,
    )

    @app.context_processor
    def _inject():
        db = g.get("db")
        base = {"settings": {}, "nav_tree": [], "cart_count": 0, "csrf": "", "site_url": "",
                "wa_link": "#", "current_year": datetime.now().year}
        if db is None:
            return base
        settings = services.get_settings(db)
        cats = services.get_categories(db)
        counts = services.category_counts(db)
        by_parent: dict = {}
        for c in cats:
            if c["id"] not in by_parent:
                by_parent.setdefault(c["parent_id"], []).append(c)
        tree = []
        for parent in by_parent.get(None, []):
            parent = dict(parent)
            parent["children"] = [dict(ch, product_count=counts.get(ch["slug"], 0))
                                  for ch in by_parent.get(parent["id"], [])]
            parent["product_count"] = counts.get(parent["slug"], 0)
            tree.append(parent)
        csrf = csrf_token()
        site_url = (app.config.get("SITE_URL") or request.url_root).rstrip("/")
        wa_text = "السلام عليكم، محتاج مساعدة بخصوص طابعات Canon"
        import urllib.parse
        wa_link = "https://wa.me/" + settings.get("store_whatsapp", "") + "?text=" + urllib.parse.quote(wa_text)
        mega_row = db.execute(
            "SELECT p.slug, p.name, p.short_desc, p.price_minor, "
            "(SELECT path FROM product_images pi WHERE pi.product_id=p.id ORDER BY sort_order, id LIMIT 1) image "
            "FROM products p WHERE p.slug='canon-pixma-g3430' AND p.is_active=1").fetchone()
        base.update(
            settings=settings,
            nav_tree=tree,
            mega_featured=dict(mega_row) if mega_row else None,
            cart_count=services.cart_count(session),
            csrf=csrf,
            site_url=site_url,
            wa_link=wa_link,
        )
        return base

    # ------------------------------------------------------------------ errors
    @app.errorhandler(404)
    def _not_found(_e):
        return render_template("errors/error.html", code=404,
                               message="الصفحة اللي بتدور عليها مش موجودة أو اتنقلت."), 404

    @app.errorhandler(403)
    def _forbidden(_e):
        return render_template("errors/error.html", code=403,
                               message="مش مسموح لك بالوصول للصفحة دي."), 403

    @app.errorhandler(500)
    def _server_error(_e):
        return render_template("errors/error.html", code=500,
                               message="حصل خطأ غير متوقع عندنا. جرّب تاني أو تواصل معنا على واتساب."), 500

    @app.after_request
    def _headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.path.startswith("/static/"):
            resp.headers["Cache-Control"] = "public, max-age=604800"
        return resp

    return app
