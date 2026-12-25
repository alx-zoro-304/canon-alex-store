# -*- coding: utf-8 -*-
"""Storefront: home, listings, product, finder, offers, compare, wishlist, SEO."""
from __future__ import annotations

import json
from urllib.parse import urlencode

from flask import Blueprint, abort, g, make_response, redirect, render_template, request, url_for

from .. import services

bp = Blueprint("shop", __name__)

SORT_OPTIONS = [
    ("popular", "الأكثر رواجًا"),
    ("newest", "الأحدث"),
    ("price_asc", "السعر: من الأقل للأعلى"),
    ("price_desc", "السعر: من الأعلى للأقل"),
    ("rating", "الأعلى تقييمًا"),
    ("name", "الاسم (أ–ي)"),
]

FILTER_SETS = {
    "condition": (services.CONDITIONS, "condition"),
    "technology": (services.TECHNOLOGIES, "technology"),
    "color_mode": (services.COLOR_MODES, "color_mode"),
    "authenticity": (services.AUTHENTICITY, "authenticity"),
    "function": (services.FUNCTIONS, "function"),
    "connectivity": (services.CONNECTIVITY, "connectivity"),
}
FLAG_LABELS = {
    "in_stock": "متوفر فقط",
    "on_sale": "عليه خصم",
    "featured": "منتجات مميزة",
    "best_seller": "الأكثر مبيعًا",
    "new_arrival": "وصل حديثًا",
}


def _parse_listing(args, base_endpoint: str, view_args: dict) -> dict:
    """Parse request.args into filters, chips, sort, pagination and URL helpers."""
    filters: dict = {}
    clean: dict[str, list[str]] = {}

    q = (args.get("q") or "").strip()[:120]
    if q:
        filters["q"] = q
        clean["q"] = [q]

    for param, (labels, filter_key) in FILTER_SETS.items():
        vals = [v for v in args.getlist(param) if v in labels]
        vals = list(dict.fromkeys(vals))
        if vals:
            filters[filter_key] = vals
            clean[param] = vals

    for flag in FLAG_LABELS:
        if args.get(flag) == "1":
            filters[flag] = True
            clean[flag] = ["1"]

    min_egp = args.get("min_price", "").strip()
    max_egp = args.get("max_price", "").strip()
    bounds = {"min": 0, "max": 0}
    if min_egp:
        try:
            v = max(0, int(float(min_egp)))
            filters["min_price"] = v * 100
            clean["min_price"] = [str(v)]
        except ValueError:
            min_egp = ""
    if max_egp:
        try:
            v = max(0, int(float(max_egp)))
            if v > 0:
                filters["max_price"] = v * 100
                clean["max_price"] = [str(v)]
        except ValueError:
            max_egp = ""

    sort = args.get("sort", "popular")
    if sort not in dict(SORT_OPTIONS):
        sort = "popular"
    try:
        page = max(1, int(args.get("page", "1")))
    except ValueError:
        page = 1

    def url_with(overrides: dict | None = None, remove: tuple[str, str | None] | None = None,
                 endpoint: str | None = None, **extra_route) -> str:
        params: dict[str, list[str]] = {k: list(v) for k, v in clean.items()}
        if sort != "popular":
            params["sort"] = [sort]
        if page > 1:
            params["page"] = [str(page)]
        if remove:
            key, value = remove
            if key in params:
                if value is None:
                    params.pop(key)
                else:
                    params[key] = [x for x in params[key] if x != value]
                    if not params[key]:
                        params.pop(key)
        for k, v in (overrides or {}).items():
            if v in (None, "", []):
                params.pop(k, None)
            else:
                params[k] = [str(x) for x in (v if isinstance(v, (list, tuple)) else [v])]
        flat: list[tuple[str, str]] = []
        for k, vals in params.items():
            for v in vals:
                flat.append((k, v))
        target = endpoint or base_endpoint
        route_args = {**view_args, **extra_route}
        base = url_for(target, **route_args)
        qs = urlencode(flat)
        return f"{base}?{qs}" if qs else base

    return {
        "filters": filters, "clean": clean, "sort": sort, "page": page, "q": q,
        "url_with": url_with,
    }


def _active_chips(parsed: dict, endpoint: str, view_args: dict) -> list[dict]:
    chips: list[dict] = []
    clean = parsed["clean"]
    for param, (labels, _key) in FILTER_SETS.items():
        for v in clean.get(param, []):
            chips.append({
                "group": param, "value": v, "label": labels.get(v, v),
                "remove_url": parsed["url_with"](remove=(param, v), endpoint=endpoint, **view_args),
            })
    for flag, label in FLAG_LABELS.items():
        if clean.get(flag):
            chips.append({
                "group": flag, "value": "1", "label": label,
                "remove_url": parsed["url_with"](remove=(flag, None), endpoint=endpoint, **view_args),
            })
    mn = clean.get("min_price", [""])[0]
    mx = clean.get("max_price", [""])[0]
    if mn or mx:
        label = "السعر: " + (f"من {int(mn):,} ج.م" if mn else "") + (" " if mn and mx else "") + (f"إلى {int(mx):,} ج.م" if mx else "")
        overrides = {}
        if mn:
            overrides["min_price"] = None
        if mx:
            overrides["max_price"] = None
        chips.append({"group": "price", "value": "", "label": label,
                      "remove_url": parsed["url_with"](overrides=overrides, endpoint=endpoint, **view_args)})
    return chips


def _render_listing(base_endpoint: str, view_args: dict, category: dict | None = None,
                    title: str = "", subtitle: str = "", breadcrumbs: list | None = None):
    db = g.db
    args = request.args
    parsed = _parse_listing(args, base_endpoint, view_args)
    filters = dict(parsed["filters"])
    if category:
        filters["cat"] = category["slug"]
        cat_ids = services.category_descendants(db, category["slug"])
    else:
        cat_ids = []

    per_page = 12
    data = services.list_products(db, filters, sort=parsed["sort"], page=parsed["page"], per_page=per_page)
    # child categories for sidebar when viewing a parent category
    child_cats = []
    if category:
        all_cats = services.get_categories(db)
        counts = services.category_counts(db)
        child_cats = [dict(c, product_count=counts.get(c["slug"], 0)) for c in all_cats
                      if c["parent_id"] == category["id"]]
        if not child_cats and category.get("parent_id"):
            siblings = [dict(c, product_count=counts.get(c["slug"], 0)) for c in all_cats
                        if c["parent_id"] == category["parent_id"]]
            child_cats = siblings

    chips = _active_chips(parsed, base_endpoint, view_args)
    pagination = {
        "page": data["page"], "total_pages": data["total_pages"], "total": data["total"],
        "per_page": data["per_page"],
    }

    def page_url(n: int) -> str:
        return parsed["url_with"](overrides={"page": n if n > 1 else None},
                                  endpoint=base_endpoint, **view_args)

    pagination["prev_url"] = page_url(data["page"] - 1) if data["page"] > 1 else ""
    pagination["next_url"] = page_url(data["page"] + 1) if data["page"] < data["total_pages"] else ""
    page_numbers = []
    if data["total_pages"] > 1:
        cur = data["page"]
        for n in range(1, data["total_pages"] + 1):
            if n == 1 or n == data["total_pages"] or abs(n - cur) <= 1:
                page_numbers.append({"n": n, "url": page_url(n), "current": n == cur})
            elif page_numbers and page_numbers[-1] != "…":
                page_numbers.append("…")
        page_numbers = [p for i, p in enumerate(page_numbers) if not (p == "…" and i + 1 < len(page_numbers) and page_numbers[i + 1] == "…")]
    pagination["numbers"] = page_numbers

    # hidden inputs to keep filters when sorting
    hidden_inputs = []
    for key, vals in parsed["clean"].items():
        if key in ("min_price", "max_price"):
            continue
        for v in vals:
            hidden_inputs.append((key, v))

    price_inputs = {
        "min": parsed["clean"].get("min_price", [""])[0],
        "max": parsed["clean"].get("max_price", [""])[0],
    }
    bounds = data["price_bounds"]
    ctx = {
        "category": category, "child_cats": child_cats, "products": data["products"],
        "total": data["total"], "facets": data["facets"], "price_bounds": bounds,
        "price_inputs": price_inputs, "chips": chips, "pagination": pagination,
        "sort": parsed["sort"], "sort_options": SORT_OPTIONS, "clean": parsed["clean"],
        "hidden_inputs": hidden_inputs, "filter_sets": FILTER_SETS, "flag_labels": FLAG_LABELS,
        "url_with": parsed["url_with"], "endpoint": base_endpoint, "view_args": view_args,
        "q": parsed["q"], "list_title": title, "list_subtitle": subtitle,
        "breadcrumbs": breadcrumbs or [], "clear_url": parsed["url_with"](overrides={k: None for k in list(parsed["clean"].keys()) + ["page"]}, endpoint=base_endpoint, **view_args),
    }
    return render_template("shop.html", **ctx)


@bp.route("/")
def home():
    db = g.db
    counts = services.category_counts(db)
    cats = services.get_categories(db)
    cat_by_slug = {c["slug"]: c for c in cats}
    tree = []
    by_parent: dict = {}
    for c in cats:
        by_parent.setdefault(c["parent_id"], []).append(c)
    for parent in by_parent.get(None, []):
        p = dict(parent)
        p["product_count"] = counts.get(p["slug"], 0)
        p["children"] = [dict(ch, product_count=counts.get(ch["slug"], 0))
                         for ch in by_parent.get(parent["id"], [])]
        tree.append(p)

    # shop by need tiles with a representative image
    needs = []
    for slug, label, desc, icon_name, accent in [
        ("new-printers", "برنترات جديدة", "أحدث موديلات Canon بضمان", "sparkles", "red"),
        ("used-printers", "استعمال خارج", "كسر زيرو بحالة ممتازة", "badge-check", "ink"),
        ("color-printers", "برنترات ألوان", "صور وتصاميم بألوان حقيقية", "palette", "amber"),
        ("mono-printers", "أبيض وأسود", "ليزر سريع للمستندات", "contrast", "teal"),
    ]:
        plist = services.list_products(db, {"cat": slug}, "popular", per_page=1)["products"]
        needs.append({
            "slug": slug, "label": label, "desc": desc, "icon": icon_name, "accent": accent,
            "count": counts.get(slug, 0), "image": plist[0]["image"] if plist else "",
            "from_minor": plist[0]["price_minor"] if plist else 0,
        })

    best = services.list_products(db, {"best_seller": True}, "popular", per_page=4)["products"]
    new_arrivals = services.list_products(db, {"new_arrival": True}, "newest", per_page=8)["products"]
    featured_printers = services.list_products(
        db, {"cats": ["new-printers", "used-printers", "color-printers", "mono-printers"]}, "popular", per_page=4)["products"]
    if not featured_printers:
        featured_printers = services.list_products(db, {"best_seller": True}, "popular", per_page=4)["products"]
    consumables = services.list_products(
        db, {"cats": ["inks", "cartridges", "spare-parts"]}, "popular", per_page=8)["products"]
    offers_products = services.list_products(db, {"cat": "offers"}, "popular", per_page=3)["products"]

    # series shortcuts for finder teaser
    series_counts: dict[str, dict] = {}
    for m in services.finder_models_with_support(db):
        s = series_counts.setdefault(m["series"], {"series": m["series"], "models": 0, "items": 0})
        s["models"] += 1
        s["items"] += 1 if m["items"] else 0

    total_products = sum(counts.get(k, 0) for k in ("printers", "inks", "cartridges", "spare-parts"))
    faqs = [
        ("إيه الفرق بين البرنترات الجديدة والاستعمال الخارج كسر زيرو؟",
         "الجديدة بتيجي من Canon بكارتونة وضمان، والاستعمال الخارج كسر زيرو برنترات ليزر مستوردة بحالة ممتازة وسعر اقتصادي — كل المنتجات موضحة حالتها بوضوح على صفحة المنتج."),
        ("بتوصلوا لكل محافظات مصر؟ الشحن بكام؟",
         "أيوه، بنشحن لكل محافظات مصر عبر أرامكس أو بوبسطة أو البريد المصري، وتقدر تستلم بنفسك من فرعنا في سموحة. تكلفة الشحن بتظهر أوتوماتيك في صفحة الدفع حسب المحافظة، والشحن مجاني للطلبات فوق 5,000 ج.م."),
        ("إيه طرق الدفع المتاحة؟",
         "الدفع عند الاستلام، البطاقات البنكية والمحافظ الإلكترونية عبر بوابة دفع آمنة، أو إنستاباي / تحويل بنكي على حساب الشركة. تقدر تختار الطريقة المناسبة ليك في صفحة الدفع."),
        ("إزاي أعرف الحبر أو الخرطوشة المناسبة لطابعتي؟",
         "استخدم «دليل الحبر والخراطيش» واختار موديل طابعتك، وهنعرضلك كل الأحبار والخراطيش وقطع الغيار المتوافقة معاها. ولو موديل طابعتك مش موجود، كلمنا على واتساب وهنساعدك."),
        ("ينفع أستبدل أو أرجّع منتج؟",
         "المنتجات الأصلية والجديدة قابلة للاستبدال أو الاسترجاع خلال 14 يوم بشرط عدم الاستخدام وسلامة الكارتونة، والأحبار المفتوحة غير قابلة للإرجاع لاعتبارات الصحة والسلامة. راجع صفحة سياسة الاستبدال والاسترجاع للتفاصيل."),
    ]
    ctx = {
        "tree": tree, "needs": needs, "best_sellers": best, "new_arrivals": new_arrivals,
        "featured_printers": featured_printers, "consumables": consumables,
        "offers_products": offers_products, "series_list": list(series_counts.values()),
        "total_products": total_products, "faqs": faqs,
        "counts": counts, "cat_by_slug": cat_by_slug,
        "models_total": sum(s["models"] for s in series_counts.values()),
    }
    return render_template("home.html", **ctx)


@bp.route("/shop")
def shop():
    return _render_listing("shop.shop", {}, title="كل منتجات Canon Alex",
                           subtitle="طابعات جديدة واستعمال خارج، أحبار وخراطيش وقطع غيار — كل حاجة للطباعة في مكان واحد.",
                           breadcrumbs=[{"name": "المتجر", "url": None}])


@bp.route("/category/<slug>")
def category(slug: str):
    db = g.db
    cat = services.get_category(db, slug)
    if not cat:
        abort(404)
    crumbs = []
    if cat.get("parent_id"):
        parent = db.execute("SELECT * FROM categories WHERE id=?", (cat["parent_id"],)).fetchone()
        if parent:
            crumbs.append({"name": parent["name"], "url": url_for("shop.category", slug=parent["slug"])})
    crumbs.append({"name": cat["name"], "url": None})
    title = cat["name"]
    subtitle = cat.get("description") or ""
    return _render_listing("shop.category", {"slug": slug}, category=cat, title=title, subtitle=subtitle,
                           breadcrumbs=crumbs)


@bp.route("/search")
def search():
    q = (request.args.get("q") or "").strip()
    title = f"نتائج البحث عن «{q}»" if q else "ابحث في المتجر"
    return _render_listing("shop.search", {}, title=title,
                           subtitle="اكتب اسم طابعة أو موديل حبر أو كلمة مفتاحية." if not q else "",
                           breadcrumbs=[{"name": "البحث", "url": None}])


@bp.route("/product/<slug>")
def product(slug: str):
    db = g.db
    p = services.get_product(db, slug)
    if not p:
        abort(404)
    reviews = services.get_approved_reviews(db, p["id"])
    dist = {5: 0, 4: 0, 3: 0, 2: 0, 1: 0}
    for r in reviews:
        dist[int(r["rating"])] = dist.get(int(r["rating"]), 0) + 1
    related = services.related_products(db, p, limit=4)
    compat = p.get("compatible_products") or []
    # breadcrumbs
    crumbs = []
    primary = p.get("primary_category")
    if primary:
        if primary.get("parent_id") and p.get("parent_category"):
            pc = p["parent_category"]
            crumbs.append({"name": pc["name"], "url": url_for("shop.category", slug=pc["slug"])})
        crumbs.append({"name": primary["name"], "url": url_for("shop.category", slug=primary["slug"])})
    crumbs = [{"name": "المتجر", "url": url_for("shop.shop")}] + crumbs + [{"name": p["name"], "url": None}]

    settings = services.get_settings(db)
    opts = services.shipping_options(db, "الإسكندرية", p["price_minor"])
    default_ship = next((o for o in opts if o["key"] not in ("pickup",)), opts[0])
    threshold = services.setting_int(db, "free_shipping_threshold_minor", 0)

    jsonld = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": p["name"],
        "description": p["short_desc"] or (p["description"] or "")[:300],
        "sku": p["slug"],
        "image": [request.url_root.rstrip("/") + url_for("static", filename=img["path"]) for img in p.get("images", [])][:4],
        "brand": {"@type": "Brand", "name": "Canon" if p.get("authenticity") == "original" else "متوافق مع Canon"},
        "offers": {
            "@type": "Offer",
            "url": request.url,
            "priceCurrency": "EGP",
            "price": f"{p['price_minor'] / 100:.2f}",
            "availability": "https://schema.org/InStock" if p["in_stock"] else "https://schema.org/OutOfStock",
            "itemCondition": "https://schema.org/UsedCondition" if p["condition"] == "used" else "https://schema.org/NewCondition",
            "seller": {"@type": "Organization", "name": "Canon Alex"},
        },
    }
    agg = None
    if p["review_count"]:
        jsonld["aggregateRating"] = {"@type": "AggregateRating", "ratingValue": p["rating"],
                                     "reviewCount": p["review_count"]}
    return render_template(
        "product.html", p=p, reviews=reviews, dist=dist, related=related, compat=compat,
        breadcrumbs=crumbs, jsonld=jsonld, default_ship=default_ship, free_threshold=threshold,
        governorates=services.get_governorates(db),
        wa_order_link="https://wa.me/" + settings.get("store_whatsapp", "") + "?text=" + _wa_quote(p),
    )


def _wa_quote(p: dict) -> str:
    from urllib.parse import quote
    msg = f"السلام عليكم، عايز أستفسر عن «{p['name']}» بسعر {services.money(p['price_minor'])} من موقع Canon Alex"
    return quote(msg)


@bp.route("/finder")
def finder():
    db = g.db
    model_key = (request.args.get("model") or "").strip()
    series_order = ["PIXMA G Series", "PIXMA GX Series", "PIXMA TS Series", "PIXMA iP Series",
                    "PIXMA MG Series", "i-SENSYS LBP", "i-SENSYS MF", "i-SENSYS MF / imageRUNNER"]
    rows = services.finder_models_with_support(db)
    grouped: dict[str, list[dict]] = {}
    for m in rows:
        m = dict(m)
        m["in_store"] = bool(db.execute(
            "SELECT 1 FROM products p JOIN product_models pm ON pm.product_id=p.id "
            "WHERE pm.model_id=(SELECT id FROM printer_models WHERE key=?) AND p.is_active=1 LIMIT 1",
            (m["key"],)).fetchone())
        grouped.setdefault(m["series"], []).append(m)
    groups = [{"series": s, "models": grouped[s]} for s in series_order if s in grouped]
    for s in grouped:
        if s not in series_order:
            groups.append({"series": s, "models": grouped[s]})

    selected = None
    products = []
    printer_product = None
    if model_key:
        selected = db.execute("SELECT * FROM printer_models WHERE key=?", (model_key,)).fetchone()
        if selected:
            selected = dict(selected)
            products = services.products_for_model(db, model_key)
            row = db.execute("SELECT slug, name FROM products WHERE is_active=1 AND (slug=? OR name=?)",
                             (model_key, selected["name"])).fetchone()
            printer_product = dict(row) if row else None
    popular = [
        "canon-pixma-g3410", "canon-pixma-g3430", "canon-pixma-g3470", "canon-i-sensys-lbp122dw",
        "canon-i-sensys-lbp243dw", "canon-i-sensys-lbp246dw", "canon-i-sensys-mf275dw",
        "canon-i-sensys-mf3010", "canon-i-sensys-lbp325x", "canon-i-sensys-1643i",
    ]
    rows2 = db.execute(
        f"SELECT * FROM printer_models WHERE key IN ({','.join('?' for _ in popular)})", popular).fetchall()
    pm = {r["key"]: dict(r) for r in rows2}
    quick = [pm[k] for k in popular if k in pm]
    return render_template("finder.html", groups=groups, selected=selected, products=products,
                           quick_models=quick, model_key=model_key, printer_product=printer_product,
                           models_total=sum(len(g["models"]) for g in groups),
                           breadcrumbs=[{"name": "دليل الحبر والخراطيش", "url": None}])


@bp.route("/offers")
def offers():
    db = g.db
    offers_products = services.list_products(db, {"cat": "offers"}, "popular", per_page=12)["products"]
    inks = services.list_products(db, {"cats": ["inks", "cartridges"]}, "price_asc", per_page=8)["products"]
    return render_template("offers.html", offers_products=offers_products, ink_deals=inks,
                           breadcrumbs=[{"name": "العروض والباقات", "url": None}])


@bp.route("/compare")
def compare():
    return render_template("compare.html", breadcrumbs=[{"name": "مقارنة المنتجات", "url": None}])


@bp.route("/wishlist")
def wishlist():
    return render_template("wishlist.html", breadcrumbs=[{"name": "قائمة المفضلة", "url": None}])


@bp.route("/sitemap.xml")
def sitemap():
    db = g.db
    settings = services.get_settings(db)
    base = (request.url_root).rstrip("/")
    urls: list[tuple[str, str, str]] = [("", "daily", "1.0"), ("/shop", "daily", "0.9"),
                                        ("/finder", "weekly", "0.9"), ("/offers", "weekly", "0.8"),
                                        ("/about", "monthly", "0.6"), ("/contact", "monthly", "0.6"),
                                        ("/faq", "monthly", "0.6"), ("/shipping", "monthly", "0.5"),
                                        ("/returns", "monthly", "0.5")]
    for c in services.get_categories(db):
        urls.append((url_for("shop.category", slug=c["slug"]), "weekly", "0.8"))
    for p in db.execute("SELECT slug, updated_at FROM products WHERE is_active=1").fetchall():
        urls.append((url_for("shop.product", slug=p["slug"]), "weekly", "0.9"))
    xml = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path, freq, prio in urls:
        xml.append(f"<url><loc>{base}{path}</loc><changefreq>{freq}</changefreq><priority>{prio}</priority></url>")
    xml.append("</urlset>")
    resp = make_response("\n".join(xml))
    resp.headers["Content-Type"] = "application/xml; charset=utf-8"
    return resp


@bp.route("/robots.txt")
def robots():
    base = request.url_root.rstrip("/")
    lines = ["User-agent: *", "Allow: /", "Disallow: /admin", "Disallow: /cart", "Disallow: /checkout",
             "Disallow: /pay", "Disallow: /order", "Disallow: /track", "Disallow: /api/",
             f"Sitemap: {base}/sitemap.xml"]
    resp = make_response("\n".join(lines))
    resp.headers["Content-Type"] = "text/plain; charset=utf-8"
    return resp
