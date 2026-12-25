# -*- coding: utf-8 -*-
"""Static / content pages: about, contact, FAQ, policies."""
from __future__ import annotations

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from .. import services

bp = Blueprint("content", __name__)


@bp.route("/about")
def about():
    db = g.db
    settings = services.get_settings(db)
    counts = services.category_counts(db)
    return render_template("about.html", settings=settings, counts=counts,
                           breadcrumbs=[{"name": "عن Canon Alex", "url": None}])


@bp.route("/contact", methods=["GET", "POST"])
def contact():
    db = g.db
    settings = services.get_settings(db)
    sent = False
    errors = []
    form = {}
    if request.method == "POST":
        form = {k: (request.form.get(k) or "").strip() for k in ("name", "phone", "email", "subject", "body", "website")}
        if form["website"]:  # honeypot
            return redirect(url_for("content.contact"))
        if len(form["name"]) < 3:
            errors.append("اكتب اسمك بالكامل")
        if form["phone"] and not services.valid_phone(form["phone"]):
            errors.append("رقم الموبايل غير صحيح")
        if not form["phone"] and not form["email"]:
            errors.append("سيب لنا رقم موبايل أو بريد إلكتروني للتواصل")
        if form["email"] and "@" not in form["email"]:
            errors.append("البريد الإلكتروني غير صحيح")
        if len(form["body"]) < 10:
            errors.append("اكتب تفاصيل رسالتك (10 أحرف على الأقل)")
        if not errors:
            db.execute(
                "INSERT INTO messages(name, phone, email, subject, body) VALUES (?,?,?,?,?)",
                (form["name"][:80], services.normalize_phone(form["phone"])[:20], form["email"][:120],
                 (form["subject"] or "استفسار عام")[:120], form["body"][:2000]),
            )
            db.commit()
            sent = True
            form = {}
    return render_template("contact.html", settings=settings, sent=sent, errors=errors, form=form,
                           breadcrumbs=[{"name": "تواصل معنا", "url": None}])


@bp.route("/faq")
def faq():
    return render_template("faq.html", breadcrumbs=[{"name": "الأسئلة الشائعة", "url": None}])


@bp.route("/shipping")
def shipping():
    db = g.db
    govs = services.get_governorates(db)
    zones: dict[str, list[dict]] = {}
    for gov in govs:
        zones.setdefault(gov["zone"], []).append(gov)
    settings = services.get_settings(db)
    carriers_meta = [
        {"key": "aramex", "label": "أرامكس", "desc": "شحن سريع لباب البيت مع رقم تتبع دولي."},
        {"key": "bosta", "label": "بوبسطة", "desc": "شحن سريع بتتبع لحظي وإشعارات SMS."},
        {"key": "egypt_post", "label": "البريد المصري", "desc": "الخيار الاقتصادي الرسمي للتوصيل لكل المحافظات."},
        {"key": "pickup", "label": "استلام من الفرع", "desc": "من فرع Canon Alex في سموحة خلال ساعات العمل."},
    ]
    return render_template("shipping.html", zones=zones, settings=settings, carriers_meta=carriers_meta,
                           free_threshold=services.setting_int(db, "free_shipping_threshold_minor", 0),
                           breadcrumbs=[{"name": "الشحن والتوصيل", "url": None}])


@bp.route("/returns")
def returns():
    return render_template("returns.html", breadcrumbs=[{"name": "الاستبدال والاسترجاع", "url": None}])


LEGAL_PAGES = {
    "privacy": {
        "title": "سياسة الخصوصية",
        "intro": "خصوصيتك مهمة لنا. الصفحة دي بتوضح إيه البيانات اللي بنجمعها لما تستخدم موقع Canon Alex وإزاي بنستخدمها ونحميها.",
        "sections": [
            ("البيانات اللي بنجمعها",
             ["بيانات الطلب: الاسم، رقم الموبايل، البريد الإلكتروني (اختياري)، المحافظة، العنوان، وملاحظات الطلب.",
              "بيانات الدفع: طرق الدفع اللي بتختارها وحالة العملية وأرقام المراجع. بيانات البطاقات بتتعالج بالكامل عبر بوابة الدفع (Paymob) ومش بتوصل لسيرفراتنا ولا بنخزنها.",
              "بيانات الاستخدام: السلة، المفضلة والمقارنة محفوظة في المتصفح (localStorage) أو جلسة الموقع."]),
            ("إزاي بنستخدم البيانات",
             ["تنفيذ الطلب وتجهيزه وشحنه مع شركة الشحن المختارة، والتواصل معاك بخصوص الطلب.",
              "الرد على الرسائل والاستفسارات وتقديم الدعم الفني.",
              "تحسين تجربة التسوق ومعرفة المنتجات الأكثر طلبًا (بشكل إجمالي)."]),
            ("مشاركة البيانات",
             ["بنتشارك بيانات الشحن الضرورية فقط مع شركة الشحن المختارة (أرامكس / بوبسطة / البريد المصري) لتوصيل الطلب.",
              "مزود الدفع بنستخدمه لمعالجة المدفوعات الإلكترونية بأمان. مش بنبيع بياناتك لأي طرف تالت."]),
            ("حقوقك",
             ["تقدر تطلب مراجعة أو تصحيح أو حذف بياناتك بالتواصل معنا على واتساب أو من صفحة التواصل.",
              "تقدر تطلب مننا عدم إرسال عروض أو رسائل تسويقية في أي وقت."]),
            ("ملفات تعريف الارتباط (Cookies)",
             ["بنستخدم كوكيز أساسية لتشغيل السلة وجلسة تسجيل الدخول وتذكر آخر محافظة اخترتها. لا نستخدم كوكيز إعلانية."]),
        ],
    },
    "terms": {
        "title": "الشروط والأحكام",
        "intro": "باستخدامك موقع Canon Alex وإتمام أي طلب، فإنك بتوافق على الشروط دي. برجاء قراءتها بعناية.",
        "sections": [
            ("المنتجات والأسعار",
             ["كل الأسعار المعروضة بالجنيه المصري (ج.م) وشاملة ضريبة القيمة المضافة، وقابلة للتغيير بدون إشعار مسبق.",
              "بنحرص على دقة صور ومواصفات المنتجات، ومع ذلك بعض الصور قد تكون توضيحية. المواصفات المذكورة على صفحة المنتج هي المرجع.",
              "المنتجات «استعمال خارج – كسر زيرو» موضح حالتها بوضوح، وبتخضع لنفس شروط الاستبدال والاسترجاع المذكورة في سياسة الاستبدال."]),
            ("الطلبات والتأكيد",
             ["الطلب يعتبر مؤكد بعد التحقق من البيانات وتأكيد الدفع (أو تأكيد الطلب للدفع عند الاستلام) من خلال فريق Canon Alex.",
              "بنحتفظ بحق رفض أو إلغاء أي طلب في حالة نفاد المخزون، أو وجود خطأ واضح في السعر، أو عدم القدرة على التوصيل للعنوان، مع استرداد أي مبالغ مدفوعة بالكامل.",
              "أرقام الكميات على الموقع محدودة بالمخزون المتاح، وفي حالة وجود طلب كبير ممكن نتواصل معاك لتأكيد التوافر."]),
            ("الدفع",
             ["طرق الدفع المتاحة: الدفع عند الاستلام، البطاقات البنكية والمحافظ الإلكترونية عبر بوابة الدفع، والتحويل البنكي / إنستاباي.",
              "في حالة الدفع الإلكتروني، تأكيد الطلب بيتم أوتوماتيك بعد نجاح العملية. في حالة التحويل البنكي، التأكيد بيتم بعد مراجعة التحويل.",
              "رسوم الدفع عند الاستلام (إن وجدت) بتظهر بوضوح في صفحة الدفع قبل تأكيد الطلب."]),
            ("الملكية الفكرية",
             ["أسماء وعلامات Canon و PIXMA و i-SENSYS هي علامات مسجلة لشركة Canon Inc. والصور والكتالوجات مملوكة لأصحابها.",
              "Canon Alex متجر معتمد لبيع منتجات Canon وملحقاتها في الإسكندرية، والموقع ده بيتم تشغيله بواسطة إدارة المتجر."]),
            ("القانون الواجب التطبيق",
             ["تخضع الشروط دي لقوانين جمهورية مصر العربية، وأي نزاع يتم حله ودياً أولًا ثم أمام المحاكم المختصة بالإسكندرية."]),
        ],
    },
}


@bp.route("/privacy")
def privacy():
    return render_template("legal.html", legal=LEGAL_PAGES["privacy"],
                           breadcrumbs=[{"name": "سياسة الخصوصية", "url": None}])


@bp.route("/terms")
def terms():
    return render_template("legal.html", legal=LEGAL_PAGES["terms"],
                           breadcrumbs=[{"name": "الشروط والأحكام", "url": None}])
