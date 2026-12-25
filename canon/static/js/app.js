/* ==========================================================================
   Canon Alex — storefront interactions (vanilla JS, no dependencies)
   ========================================================================== */
(function () {
  'use strict';

  var CANON = window.CANON || {};
  var urls = CANON.urls || {};
  var CSRF = CANON.csrf || '';

  /* ------------------------------------------------------------------ utils */
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function esc(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function fmtMoney(minor) {
    if (minor == null || isNaN(minor)) return '';
    var v = Number(minor) / 100;
    var s = (Math.round(v) === v)
      ? v.toLocaleString('en-US')
      : v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    return s + ' ج.م';
  }
  function debounce(fn, wait) {
    var t;
    return function () {
      var args = arguments, ctx = this;
      clearTimeout(t);
      t = setTimeout(function () { fn.apply(ctx, args); }, wait || 200);
    };
  }
  function parseMoneyText(txt) {
    var m = String(txt || '').replace(/,/g, '').match(/-?\d+(\.\d+)?/);
    return m ? Math.round(parseFloat(m[0]) * 100) : null;
  }
  function jsonFetch(url, opts) {
    opts = opts || {};
    var headers = Object.assign({ 'X-Requested-With': 'fetch', 'Accept': 'application/json' }, opts.headers || {});
    if (opts.method && opts.method !== 'GET') headers['X-CSRF-Token'] = CSRF;
    if (opts.body && typeof opts.body !== 'string') {
      headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(opts.body);
    }
    return fetch(url, {
      method: opts.method || 'GET', headers: headers, body: opts.body,
      credentials: 'same-origin', cache: 'no-store'
    }).then(function (res) {
      return res.json().catch(function () { return { ok: false, message: 'حدث خطأ غير متوقع' }; })
        .then(function (data) { data._status = res.status; return data; });
    }).catch(function () {
      return { ok: false, message: 'تعذر الاتصال بالخادم — تأكد من اتصالك بالإنترنت وحاول مرة أخرى', _status: 0 };
    });
  }
  function safeGet(key, fallback) {
    try {
      var raw = localStorage.getItem(key);
      var val = raw ? JSON.parse(raw) : fallback;
      return Array.isArray(val) ? val : fallback;
    } catch (e) { return fallback; }
  }
  function safeSet(key, val) {
    try { localStorage.setItem(key, JSON.stringify(val)); } catch (e) { /* ignore */ }
  }

  /* ------------------------------------------------------------------ toasts */
  function toast(message, type, timeout) {
    var wrap = $('#toasts');
    if (!wrap) return;
    type = type === 'success' || type === 'error' || type === 'info' ? type : 'info';
    var icons = {
      success: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>',
      error: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 9v4"/><path d="M12 17h.01"/><circle cx="12" cy="12" r="9"/></svg>',
      info: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 8h.01"/></svg>'
    };
    var el = document.createElement('div');
    el.className = 'toast toast-' + type;
    el.setAttribute('role', 'status');
    el.innerHTML = '<span class="toast-ico">' + icons[type] + '</span>' +
      '<span class="toast-msg">' + esc(message) + '</span>' +
      '<button type="button" class="toast-x" aria-label="إغلاق">✕</button>';
    wrap.appendChild(el);
    requestAnimationFrame(function () { el.classList.add('is-in'); });
    var timer = setTimeout(function () { dismiss(el); }, timeout || 4500);
    $('.toast-x', el).addEventListener('click', function () { clearTimeout(timer); dismiss(el); });
  }
  function dismiss(el) {
    if (!el || !el.parentNode) return;
    el.classList.remove('is-in');
    el.classList.add('is-out');
    setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 260);
  }
  function flashPendingToast() {
    try {
      var raw = sessionStorage.getItem('canon_flash');
      if (raw) {
        sessionStorage.removeItem('canon_flash');
        var d = JSON.parse(raw);
        if (d && d.message) setTimeout(function () { toast(d.message, d.type || 'info'); }, 150);
      }
    } catch (e) { /* ignore */ }
  }
  function setFlash(message, type) {
    try { sessionStorage.setItem('canon_flash', JSON.stringify({ message: message, type: type || 'success' })); } catch (e) { /* ignore */ }
  }

  /* ------------------------------------------------------------------ overlays / drawers */
  var overlay = $('[data-overlay]');
  function anyOpen() {
    return $$('.drawer.is-open').length > 0 || ($('#search-overlay') && $('#search-overlay').classList.contains('is-open'));
  }
  function syncOverlay() {
    var open = anyOpen();
    if (overlay) overlay.hidden = !open;
    document.documentElement.classList.toggle('no-scroll', open);
  }
  function openDrawer(el) {
    if (!el) return;
    closeAllDrawers(true);
    el.classList.add('is-open');
    el.setAttribute('aria-hidden', 'false');
    syncOverlay();
    var focusable = el.querySelector('input, button, a[href]');
    if (focusable) setTimeout(function () { try { focusable.focus({ preventScroll: true }); } catch (e) {} }, 60);
  }
  function closeAllDrawers(silent) {
    $$('.drawer.is-open').forEach(function (d) { d.classList.remove('is-open'); d.setAttribute('aria-hidden', 'true'); });
    var so = $('#search-overlay');
    if (so) { so.classList.remove('is-open'); so.setAttribute('aria-hidden', 'true'); }
    if (!silent) syncOverlay();
    else syncOverlay();
  }

  function initDrawers() {
    document.addEventListener('click', function (e) {
      var t = e.target.closest('[data-cart-open]');
      if (t) { e.preventDefault(); openCartDrawer(); return; }
      if (e.target.closest('[data-menu-open]')) { e.preventDefault(); openDrawer($('#mobile-menu')); return; }
      if (e.target.closest('[data-search-open]')) { e.preventDefault(); openSearch(); return; }
      if (e.target.closest('[data-close-drawers]')) { e.preventDefault(); closeAllDrawers(); return; }
      if (e.target.closest('[data-search-close]')) { e.preventDefault(); closeAllDrawers(); return; }
      if (e.target.closest('[data-to-top]')) { window.scrollTo({ top: 0, behavior: 'smooth' }); return; }
    });
    if (overlay) overlay.addEventListener('click', function () { closeAllDrawers(); });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') closeAllDrawers();
      if ((e.key === '/' || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k')) &&
          !/input|textarea|select/i.test((document.activeElement || {}).tagName || '')) {
        e.preventDefault(); openSearch();
      }
    });
  }

  /* ------------------------------------------------------------------ cart */
  var cartState = { count: 0, items: [], payable_minor: 0 };

  function updateCartBadges(count) {
    cartState.count = count || 0;
    $$('[data-cart-count]').forEach(function (el) {
      el.textContent = cartState.count;
      el.hidden = !cartState.count;
    });
    $$('[data-drawer-count]').forEach(function (el) {
      el.textContent = cartState.count ? ('(' + cartState.count + ' قطعة)') : '';
    });
  }

  function renderCartDrawer(payload) {
    var body = $('[data-cart-items]');
    var foot = $('[data-cart-foot]');
    if (!body) return;
    var items = payload.items || [];
    updateCartBadges(payload.count != null ? payload.count : items.reduce(function (s, i) { return s + i.qty; }, 0));
    if (!items.length) {
      body.innerHTML =
        '<div class="drawer-empty">' +
        '<span class="drawer-empty-ico"><svg width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="20" r="1.4"/><circle cx="18" cy="20" r="1.4"/><path d="M2.5 3h2.2l2.3 12.1a2 2 0 0 0 2 1.6h8.9a2 2 0 0 0 2-1.6L21.5 7H6"/></svg></span>' +
        '<h3>سلتك فاضية</h3><p>ابدأ تسوقك واختار اللي يناسب طابعتك من البرنترات والأحبار.</p>' +
        '<button type="button" class="btn btn-red" data-close-drawers>تصفح المتجر</button></div>';
      if (foot) foot.hidden = true;
      return;
    }
    var html = '';
    items.forEach(function (it) {
      html += '<div class="drawer-item" data-slug="' + esc(it.slug) + '">' +
        '<a class="di-img" href="' + esc(it.url) + '">' + (it.image_url ? '<img src="' + esc(it.image_url) + '" alt="' + esc(it.name) + '" loading="lazy">' : '') + '</a>' +
        '<div class="di-info">' +
          '<a class="di-name" href="' + esc(it.url) + '">' + esc(it.name) + '</a>' +
          '<small class="di-meta">' + esc(it.price) + ' × ' + it.qty + '</small>' +
          '<strong class="di-price">' + esc(it.line_total) + '</strong>' +
        '</div>' +
        '<button type="button" class="icon-btn icon-btn-sm di-remove" data-drawer-remove="' + esc(it.slug) + '" aria-label="حذف ' + esc(it.name) + ' من السلة" title="حذف">' +
          '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6M14 11v6"/></svg>' +
        '</button>' +
      '</div>';
    });
    (payload.notices || []).forEach(function (n) {
      html += '<div class="drawer-notice">' + esc(n) + '</div>';
    });
    body.innerHTML = html;

    if (foot) {
      foot.hidden = false;
      var subEl = $('[data-cart-subtotal]', foot);
      if (subEl) subEl.textContent = payload.subtotal || '';
      var noteEl = $('[data-cart-ship-note]', foot);
      if (noteEl) {
        var threshold = Number(CANON.freeShipping || 0);
        var payable = payload.payable_minor != null ? payload.payable_minor : (payload.subtotal_minor || 0);
        if (threshold > 0) {
          if (payable >= threshold) {
            noteEl.innerHTML = '<span class="dsn-ok">🎉 مبروك! طلبك مؤهل للشحن المجاني</span>';
          } else {
            noteEl.innerHTML = 'أضف بـ <strong>' + esc(fmtMoney(threshold - payable)) + '</strong> كمان وهتاخد <strong>شحن مجاني</strong>';
          }
        } else {
          noteEl.textContent = 'استلام مجاني متاح من فرع سموحة';
        }
      }
    }
  }

  function loadCartDrawer() {
    var body = $('[data-cart-items]');
    var foot = $('[data-cart-foot]');
    if (body && !body.querySelector('.drawer-item, .drawer-empty') && !body.querySelector('.spinner')) {
      body.innerHTML = '<div class="drawer-loading"><span class="spinner"></span></div>';
    }
    return jsonFetch(urls.cart).then(function (data) {
      if (data && data.ok !== false) renderCartDrawer(data);
      return data;
    });
  }
  function openCartDrawer() {
    openDrawer($('#cart-drawer'));
    loadCartDrawer();
  }

  function initCartDrawerEvents() {
    document.addEventListener('click', function (e) {
      var rm = e.target.closest('[data-drawer-remove]');
      if (!rm) return;
      e.preventDefault();
      var slug = rm.getAttribute('data-drawer-remove');
      rm.disabled = true;
      jsonFetch(urls.cartRemove, { method: 'POST', body: { slug: slug } }).then(function (data) {
        if (data && data.ok !== false) {
          renderCartDrawer(data);
          if (data.message) toast(data.message, 'success');
          syncCatalogState(data);
        } else {
          rm.disabled = false;
          toast((data && data.message) || 'تعذر الحذف', 'error');
        }
      });
    });

    // add to cart (quick add + product page forms)
    document.addEventListener('submit', function (e) {
      var form = e.target.closest('[data-add-to-cart]');
      if (!form) return;
      if (form.getAttribute('data-native') === '1') return;
      e.preventDefault();
      if (form._busy) return;
      var slugInput = form.querySelector('[name="slug"]');
      var qtyInput = form.querySelector('[name="qty"]');
      var slug = slugInput ? slugInput.value : form.getAttribute('data-slug');
      var qty = qtyInput ? parseInt(qtyInput.value, 10) || 1 : 1;
      var submitter = e.submitter || null;
      var buyNow = false;
      if (form.hasAttribute('data-buy-form') && submitter && submitter.value === '1') buyNow = true;
      if (!slug) return;
      form._busy = true;
      var btn = submitter || form.querySelector('button[type="submit"]');
      if (btn) btn.classList.add('is-loading');
      jsonFetch(form.getAttribute('action') || urls.cartAdd, {
        method: 'POST', body: { slug: slug, qty: qty, buy_now: buyNow }
      }).then(function (data) {
        form._busy = false;
        if (btn) btn.classList.remove('is-loading');
        if (data && data.ok) {
          renderCartDrawer(data);
          syncCatalogState(data);
          if (buyNow) {
            window.location.href = urls.checkout || '/checkout';
            return;
          }
          toast(data.message || 'تمت إضافة المنتج إلى السلة', 'success');
          openCartDrawerFromPayload(data);
        } else {
          toast((data && data.message) || 'تعذر إضافة المنتج إلى السلة', 'error');
        }
      });
    });
  }
  function syncCatalogState(_data) { /* reserved */ }
  function openCartDrawerFromPayload(payload) {
    var drawer = $('#cart-drawer');
    if (drawer) {
      // render from payload without re-fetch
      var body = $('[data-cart-items]');
      if (body) {
        // open and render
        closeAllDrawers(true);
        drawer.classList.add('is-open');
        drawer.setAttribute('aria-hidden', 'false');
        syncOverlay();
        renderCartDrawer(payload);
      }
    }
  }

  /* ------------------------------------------------------------------ cart page */
  function initCartPage() {
    var page = $('[data-cart-page]') || $('.section-cart');
    if (!page) return;

    function updateCartRow(slug, qty) {
      return jsonFetch(urls.cartUpdate, { method: 'POST', body: { slug: slug, qty: qty } });
    }

    // quantity stepper in cart (data-qty-step buttons)
    $$('[data-qty-step]', page).forEach(function (btn) {
      btn.addEventListener('click', function () {
        var form = btn.closest('form');
        var input = form ? form.querySelector('input[name="qty"]') : null;
        if (!input) return;
        var min = parseInt(input.min || '1', 10) || 1;
        var max = parseInt(input.max || '99', 10) || 99;
        var val = (parseInt(input.value, 10) || 1) + parseInt(btn.getAttribute('data-qty-step'), 10);
        val = Math.max(min, Math.min(max, val));
        if (val === (parseInt(input.value, 10) || 1)) return;
        input.value = val;
        var slug = form.querySelector('[name="slug"]') ? form.querySelector('[name="slug"]').value : '';
        if (!slug) return;
        btn.disabled = true;
        updateCartRow(slug, val).then(function (data) {
          if (data && data.ok !== false) {
            setFlash(data.message || 'تم تحديث الكمية', 'success');
            window.location.reload();
          } else {
            btn.disabled = false;
            toast((data && data.message) || 'تعذر تحديث الكمية', 'error');
          }
        });
      });
    });
    // direct input change
    $$('[data-cart-update] input[name="qty"]', page).forEach(function (input) {
      input.addEventListener('change', function () {
        var form = input.closest('form');
        var slug = form.querySelector('[name="slug"]').value;
        var min = parseInt(input.min || '1', 10) || 1;
        var max = parseInt(input.max || '99', 10) || 99;
        var val = Math.max(min, Math.min(max, parseInt(input.value, 10) || 1));
        input.value = val;
        updateCartRow(slug, val).then(function (data) {
          if (data && data.ok !== false) {
            setFlash(data.message || 'تم تحديث الكمية', 'success');
            window.location.reload();
          } else { toast((data && data.message) || 'تعذر تحديث الكمية', 'error'); }
        });
      });
    });
    // remove item
    $$('[data-cart-remove]', page).forEach(function (btn) {
      btn.addEventListener('click', function () {
        var slug = btn.getAttribute('data-cart-remove');
        btn.disabled = true;
        jsonFetch(urls.cartRemove, { method: 'POST', body: { slug: slug } }).then(function (data) {
          if (data && data.ok !== false) {
            setFlash(data.message || 'تم حذف المنتج من السلة', 'success');
            window.location.reload();
          } else {
            btn.disabled = false;
            toast((data && data.message) || 'تعذر الحذف', 'error');
          }
        });
      });
    });
    // coupon apply
    var couponForm = $('[data-coupon-form]', page);
    if (couponForm) {
      couponForm.addEventListener('submit', function (e) {
        e.preventDefault();
        var input = couponForm.querySelector('input[name="code"]');
        var code = input ? input.value.trim() : '';
        var hint = $('.coupon-hint', couponForm);
        if (!code) { toast('اكتب كود الخصم أولًا', 'info'); if (input) input.focus(); return; }
        var btn = couponForm.querySelector('button[type="submit"]');
        if (btn) { btn.disabled = true; btn.classList.add('is-loading'); }
        jsonFetch(urls.coupon, { method: 'POST', body: { code: code } }).then(function (data) {
          if (btn) { btn.disabled = false; btn.classList.remove('is-loading'); }
          if (data && data.ok) {
            setFlash(data.message || 'تم تطبيق الكوبون', 'success');
            window.location.reload();
          } else {
            toast((data && data.message) || 'كود الخصم غير صحيح', 'error');
            if (couponForm) couponForm.classList.add('has-error');
            if (hint) hint.textContent = (data && data.message) || 'كود الخصم غير صحيح';
            if (input) input.focus();
          }
        });
      });
    }
    $$('[data-coupon-remove]', page).forEach(function (btn) {
      btn.addEventListener('click', function () {
        btn.disabled = true;
        jsonFetch(urls.couponRemove, { method: 'POST', body: {} }).then(function (data) {
          setFlash((data && data.message) || 'تم إلغاء الكوبون', 'info');
          window.location.reload();
        });
      });
    });
  }

  /* ------------------------------------------------------------------ quantity steppers on product */
  function initQtySteppers() {
    document.addEventListener('click', function (e) {
      var minus = e.target.closest('[data-qty-minus]');
      var plus = e.target.closest('[data-qty-plus]');
      if (!minus && !plus) return;
      var wrap = (minus || plus).closest('[data-qty]');
      if (!wrap) return;
      var input = wrap.querySelector('input');
      if (!input) return;
      var min = parseInt(input.min || '1', 10) || 1;
      var max = parseInt(input.max || '99', 10) || 99;
      var val = parseInt(input.value, 10) || min;
      val = minus ? Math.max(min, val - 1) : Math.min(max, val + 1);
      input.value = val;
      input.dispatchEvent(new Event('change', { bubbles: true }));
    });
    $$('[data-qty] input').forEach(function (input) {
      input.addEventListener('change', function () {
        var min = parseInt(input.min || '1', 10) || 1;
        var max = parseInt(input.max || '99', 10) || 99;
        var v = parseInt(input.value, 10);
        if (isNaN(v) || v < min) v = min;
        if (v > max) v = max;
        input.value = v;
      });
    });
  }

  /* ------------------------------------------------------------------ search overlay */
  var searchHintsHTML = '';
  function openSearch() {
    var so = $('#search-overlay');
    if (!so) return;
    var body = $('[data-search-results]');
    if (body && !searchHintsHTML) searchHintsHTML = body.innerHTML;
    openOverlay(so);
    var input = $('#search-input');
    if (input) setTimeout(function () { input.focus(); input.select && input.select(); }, 60);
  }
  function openOverlay(el) {
    closeAllDrawers(true);
    el.classList.add('is-open');
    el.setAttribute('aria-hidden', 'false');
    syncOverlay();
  }
  function renderSearch(data) {
    var body = $('[data-search-results]');
    if (!body) return;
    var q = (data && data.q) || '';
    if (!q) { body.innerHTML = searchHintsHTML; return; }
    var products = (data && data.products) || [];
    var cats = (data && data.categories) || [];
    if (!products.length && !cats.length) {
      body.innerHTML = '<div class="sr-empty"><strong>مفيش نتائج لـ «' + esc(q) + '»</strong>' +
        '<p>جرّب كلمة أقصر أو ابحث برقم الموديل (مثال: G3430 أو 490)، أو اسألنا على واتساب.</p></div>';
      return;
    }
    var html = '';
    if (cats.length) {
      html += '<div class="sr-cats"><span class="sr-label">الأقسام:</span>' + cats.map(function (c) {
        return '<a class="sr-cat" href="' + esc(c.url) + '">' + esc(c.name) + '</a>';
      }).join('') + '</div>';
    }
    if (products.length) {
      html += '<div class="sr-list">';
      products.forEach(function (p) {
        html += '<a class="sr-item" href="' + esc(p.url) + '">' +
          '<span class="sr-img">' + (p.image ? '<img src="' + esc(p.image) + '" alt="" loading="lazy">' : '') + '</span>' +
          '<span class="sr-info"><strong>' + esc(p.name) + '</strong><small>' + esc((p.categories || []).map(function (c) { return c.name; }).join(' • ')) + '</small></span>' +
          '<span class="sr-price">' + esc(p.price) + '</span></a>';
      });
      html += '</div>';
    }
    html += '<a class="sr-all" href="' + esc(data.url || ('/search?q=' + encodeURIComponent(q))) + '">عرض كل النتائج لـ «' + esc(q) + '» ←</a>';
    body.innerHTML = html;
  }
  function initSearch() {
    var input = $('#search-input');
    if (!input) return;
    var so = $('#search-overlay');
    if (so) {
      // clicking outside the panel closes search
      so.addEventListener('click', function (e) { if (e.target === so) closeAllDrawers(); });
    }
    var lastQ = '';
    var run = debounce(function () {
      var q = input.value.trim();
      if (q === lastQ) return;
      lastQ = q;
      if (!q) { renderSearch({ q: '', products: [], categories: [] }); return; }
      var body = $('[data-search-results]');
      if (body) body.innerHTML = '<div class="sr-loading"><span class="spinner"></span> جاري البحث…</div>';
      jsonFetch(urls.search + '?q=' + encodeURIComponent(q)).then(function (data) {
        if (input.value.trim() !== q) return;
        renderSearch(data && data.ok ? data : { q: q, products: [], categories: [] });
      });
    }, 180);
    input.addEventListener('input', run);
    var form = input.closest('form');
    if (form) form.addEventListener('submit', function (e) {
      if (!input.value.trim()) { e.preventDefault(); return; }
      closeAllDrawers();
    });
  }

  /* ------------------------------------------------------------------ home tabs & product tabs */
  function initHomeTabs() {
    $$('[data-tab]').forEach(function (btn) {
      btn.addEventListener('click', function () {
        var key = btn.getAttribute('data-tab');
        $$('[data-tab]').forEach(function (b) {
          var on = b === btn;
          b.classList.toggle('is-active', on);
          b.setAttribute('aria-selected', on ? 'true' : 'false');
        });
        $$('[data-panel]').forEach(function (p) {
          var on = p.getAttribute('data-panel') === key;
          p.hidden = !on;
          p.classList.toggle('is-active', on);
        });
      });
    });
  }
  function initProductTabs() {
    var wrap = $('[data-tabs]');
    if (!wrap) return;
    var buttons = $$('[data-tab-target]', wrap);
    function activate(id) {
      var found = false;
      buttons.forEach(function (b) { if (b.getAttribute('data-tab-target') === id) found = true; });
      if (!found) return;
      buttons.forEach(function (b) {
        var on = b.getAttribute('data-tab-target') === id;
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-selected', on ? 'true' : 'false');
      });
      $$('.tab-panel', wrap).forEach(function (p) {
        var on = p.id === id;
        p.hidden = !on;
        p.classList.toggle('is-active', on);
      });
    }
    buttons.forEach(function (b) {
      b.addEventListener('click', function () { activate(b.getAttribute('data-tab-target')); });
    });
    if (location.hash === '#reviews' || location.hash === '#panel-reviews') activate('panel-reviews');
    window.addEventListener('hashchange', function () {
      if (location.hash === '#reviews' || location.hash === '#panel-reviews') activate('panel-reviews');
    });
  }

  /* ------------------------------------------------------------------ gallery */
  function initGallery() {
    var gallery = $('[data-gallery]');
    if (!gallery) return;
    var main = $('#gallery-main-img');
    var thumbs = $$('[data-gallery-thumb]', gallery);
    if (!main || !thumbs.length) return;
    thumbs.forEach(function (t) {
      t.addEventListener('click', function () {
        var src = t.getAttribute('data-src');
        if (!src) return;
        main.src = src;
        thumbs.forEach(function (x) { x.classList.toggle('is-active', x === t); });
      });
    });
  }

  /* ------------------------------------------------------------------ listing filters */
  function initListing() {
    $$('[data-auto-submit]').forEach(function (sel) {
      sel.addEventListener('change', function () {
        var form = sel.closest('form');
        if (form) form.submit();
      });
    });
    var filterForm = $('[data-filter-form]');
    var filters = $('#filters');
    function openFilters() {
      if (!filters) return;
      filters.classList.add('is-open');
      if (overlay) overlay.hidden = false;
      document.documentElement.classList.add('no-scroll');
    }
    function closeFilters() {
      if (!filters) return;
      filters.classList.remove('is-open');
      if (!anyOpen()) { if (overlay) overlay.hidden = true; document.documentElement.classList.remove('no-scroll'); }
    }
    document.addEventListener('click', function (e) {
      if (e.target.closest('[data-filters-open]')) { e.preventDefault(); openFilters(); }
      if (e.target.closest('[data-filters-close]')) { e.preventDefault(); closeFilters(); }
    });
    if (overlay) overlay.addEventListener('click', closeFilters);
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') closeFilters(); });
    if (filterForm) {
      // submit when pressing Enter in price inputs
      $$('input', filterForm).forEach(function (inp) {
        if (inp.type === 'number') {
          inp.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); filterForm.submit(); } });
        }
      });
    }
  }

  /* ------------------------------------------------------------------ wishlist & compare */
  var WKEY = 'canon_wishlist_v1';
  var CKEY = 'canon_compare_v1';
  function getWishlist() { return safeGet(WKEY, []); }
  function getCompare() { return safeGet(CKEY, []); }
  function syncBadges() {
    var w = getWishlist().length;
    var c = getCompare().length;
    $$('[data-wishlist-count]').forEach(function (el) { el.textContent = w; el.hidden = !w; });
    $$('[data-compare-count]').forEach(function (el) { el.textContent = c; el.hidden = !c; });
    $$('[data-wishlist]').forEach(function (b) {
      var on = getWishlist().indexOf(b.getAttribute('data-wishlist')) !== -1;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      var lbl = b.querySelector('[data-wishlist-label-text]');
      if (lbl) lbl.textContent = on ? 'في المفضلة' : 'أضف للمفضلة';
      if (b.hasAttribute('data-wishlist-label') || b.closest('.buy-row')) {
        b.setAttribute('aria-label', on ? 'إزالة من المفضلة' : 'أضف للمفضلة');
        b.setAttribute('title', on ? 'إزالة من المفضلة' : 'أضف للمفضلة');
      }
    });
    $$('[data-compare]').forEach(function (b) {
      var on = getCompare().indexOf(b.getAttribute('data-compare')) !== -1;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }
  function emit(name, detail) {
    try { document.dispatchEvent(new CustomEvent(name, { detail: detail })); } catch (e) { /* ignore */ }
  }
  function initWishCompareClicks() {
    document.addEventListener('click', function (e) {
      var wb = e.target.closest('[data-wishlist]');
      if (wb) {
        e.preventDefault();
        var slug = wb.getAttribute('data-wishlist');
        var list = getWishlist();
        var i = list.indexOf(slug);
        if (i === -1) { list.unshift(slug); toast('تمت الإضافة إلى قائمة المفضلة', 'success'); }
        else { list.splice(i, 1); toast('تمت الإزالة من قائمة المفضلة', 'info'); }
        safeSet(WKEY, list);
        syncBadges();
        emit('canon:wishlist-changed', { slug: slug });
        return;
      }
      var cb = e.target.closest('[data-compare]');
      if (cb) {
        e.preventDefault();
        var cslug = cb.getAttribute('data-compare');
        var clist = getCompare();
        var ci = clist.indexOf(cslug);
        if (ci === -1) {
          if (clist.length >= 4) { toast('يمكن المقارنة بين 4 منتجات كحد أقصى — احذف منتجًا أولًا', 'info'); return; }
          clist.push(cslug); toast('تمت الإضافة إلى المقارنة', 'success');
        } else {
          clist.splice(ci, 1); toast('تمت الإزالة من المقارنة', 'info');
        }
        safeSet(CKEY, clist);
        syncBadges();
        emit('canon:compare-changed', { slug: cslug });
      }
    });
  }

  function starsHTML(rating, count) {
    var pct = Math.max(0, Math.min(100, Math.round((Number(rating) || 0) * 20)));
    return '<span class="stars stars-sm" role="img" aria-label="التقييم ' + esc(rating) + ' من 5">' +
      '<span class="stars-base" aria-hidden="true">★★★★★</span>' +
      '<span class="stars-fill" style="width:' + pct + '%" aria-hidden="true">★★★★★</span></span>' +
      '<span class="stars-count">' + (count ? '(' + count + ')' : '<span class="muted">جديد</span>') + '</span>';
  }
  function cardHTML(p) {
    var compareOn = p.compare_at_minor && p.compare_at_minor > p.price_minor;
    var discount = compareOn ? Math.round((1 - p.price_minor / p.compare_at_minor) * 100) : 0;
    var badges = '';
    if (p.highlight && p.condition !== 'used') badges += '<span class="badge badge-red">' + esc(p.highlight) + '</span>';
    if (p.condition === 'used') badges += '<span class="badge badge-ink">استعمال خارج</span>';
    if (compareOn) badges += '<span class="badge badge-sale">خصم ' + discount + '%</span>';
    var catName = (p.categories && p.categories[0]) ? p.categories[0].name : 'منتجات';
    return '<article class="p-card" data-product="' + esc(p.slug) + '">' +
      '<div class="p-card-media">' +
        '<a href="' + esc(p.url) + '" class="p-card-link" aria-label="' + esc(p.name) + '">' +
          (p.image ? '<img src="' + esc(p.image) + '" alt="' + esc(p.name) + '" loading="lazy" width="480" height="480">' : '<span class="img-placeholder">Canon</span>') +
        '</a>' +
        '<div class="p-badges">' + badges + '</div>' +
        '<div class="p-card-actions">' +
          '<button type="button" class="icon-btn icon-btn-sm" data-wishlist="' + esc(p.slug) + '" aria-label="إضافة ' + esc(p.name) + ' للمفضلة" title="المفضلة">' +
            '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 21s-7.2-4.35-9.6-8.4C.6 9.4 2.3 5 6.1 5c2 0 3.4 1.1 4.1 2.1.4.5 1.2.5 1.6 0C12.5 6.1 13.9 5 15.9 5c3.8 0 5.5 4.4 3.7 7.6C19.2 16.65 12 21 12 21z"/></svg>' +
          '</button>' +
          '<button type="button" class="icon-btn icon-btn-sm" data-compare="' + esc(p.slug) + '" aria-label="إضافة ' + esc(p.name) + ' للمقارنة" title="المقارنة">' +
            '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M8 3 4 7l4 4"/><path d="M4 7h16"/><path d="m16 21 4-4-4-4"/><path d="M20 17H4"/></svg>' +
          '</button>' +
        '</div>' +
      '</div>' +
      '<div class="p-card-body">' +
        '<div class="p-card-cat">' + esc(catName) + '</div>' +
        '<h3 class="p-card-title"><a href="' + esc(p.url) + '">' + esc(p.name) + '</a></h3>' +
        '<p class="p-card-desc">' + esc((p.short_desc || '').slice(0, 90)) + '</p>' +
        '<div class="p-card-rating">' + starsHTML(p.rating, p.review_count) + '</div>' +
        '<div class="p-card-foot">' +
          '<div class="p-price"><span class="price-now">' + esc(p.price) + '</span>' +
            (compareOn ? '<s class="price-was">' + esc(p.compare_at) + '</s>' : '') + '</div>' +
          (p.in_stock
            ? '<form method="post" action="' + esc(urls.cartAdd || '/cart/add') + '" class="quick-add" data-add-to-cart>' +
                '<input type="hidden" name="_csrf" value="' + esc(CSRF) + '">' +
                '<input type="hidden" name="slug" value="' + esc(p.slug) + '">' +
                '<input type="hidden" name="qty" value="1">' +
                '<button type="submit" class="btn btn-add" aria-label="أضف ' + esc(p.name) + ' إلى السلة"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="9" cy="20" r="1.4"/><circle cx="18" cy="20" r="1.4"/><path d="M2.5 3h2.2l2.3 12.1a2 2 0 0 0 2 1.6h8.9a2 2 0 0 0 2-1.6L21.5 7H6"/></svg><span>أضف</span></button>' +
              '</form>'
            : '<span class="stock-out-pill">نفدت الكمية</span>') +
        '</div>' +
      '</div>' +
    '</article>';
  }
  function fetchProducts(slugs) {
    if (!slugs.length) return Promise.resolve([]);
    return jsonFetch(urls.products + '?slugs=' + encodeURIComponent(slugs.join(','))).then(function (data) {
      return (data && data.products) || [];
    });
  }

  function initWishlistPage() {
    var root = $('[data-wishlist-page]');
    if (!root) return;
    var clearBtn = $('[data-wishlist-clear]');
    if (clearBtn) clearBtn.addEventListener('click', function () {
      if (!getWishlist().length) { toast('قائمة المفضلة فاضية بالفعل', 'info'); return; }
      if (!window.confirm('مسح كل المنتجات من قائمة المفضلة؟')) return;
      safeSet(WKEY, []); syncBadges(); renderWishlist();
      toast('تم مسح قائمة المفضلة', 'info');
    });
    function renderWishlist() {
      var slugs = getWishlist();
      if (!slugs.length) {
        root.innerHTML = '<div class="empty-state"><div class="empty-icon">' +
          '<svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M12 21s-7.2-4.35-9.6-8.4C.6 9.4 2.3 5 6.1 5c2 0 3.4 1.1 4.1 2.1.4.5 1.2.5 1.6 0C12.5 6.1 13.9 5 15.9 5c3.8 0 5.5 4.4 3.7 7.6C19.2 16.65 12 21 12 21z"/></svg></div>' +
          '<h3>قائمة المفضلة فاضية</h3><p>اضغط على أيقونة القلب في أي منتج عشان تحفظه هنا وترجع له في أي وقت.</p>' +
          '<a href="' + esc(urls.home || '/') + '" class="btn btn-red">تصفح المتجر</a></div>';
        return;
      }
      root.innerHTML = '<div class="compare-loading"><span class="spinner"></span> جاري تحميل المفضلة…</div>';
      fetchProducts(slugs).then(function (products) {
        if (!products.length) {
          root.innerHTML = '<div class="empty-state"><div class="empty-icon">❤</div><h3>المنتجات المحفوظة غير متاحة حاليًا</h3><p>يمكن بعض المنتجات تغيرت — جرّب تضيف منتجات جديدة للمفضلة.</p><a href="' + esc(urls.home || '/') + '" class="btn btn-red">تصفح المتجر</a></div>';
          return;
        }
        root.innerHTML = '<div class="products-grid products-grid-4">' + products.map(cardHTML).join('') + '</div>';
        syncBadges();
      });
    }
    document.addEventListener('canon:wishlist-changed', function () { renderWishlist(); });
    renderWishlist();
  }

  function initComparePage() {
    var root = $('[data-compare-page]');
    if (!root) return;
    var clearBtn = $('[data-compare-clear]');
    if (clearBtn) clearBtn.addEventListener('click', function () {
      if (!getCompare().length) { toast('قائمة المقارنة فاضية بالفعل', 'info'); return; }
      if (!window.confirm('مسح كل المنتجات من المقارنة؟')) return;
      safeSet(CKEY, []); syncBadges(); renderCompare();
      toast('تم مسح المقارنة', 'info');
    });
    function row(label, values, cls) {
      return '<tr class="' + (cls || '') + '"><th scope="row">' + esc(label) + '</th>' +
        values.map(function (v) { return '<td>' + v + '</td>'; }).join('') + '</tr>';
    }
    function renderCompare() {
      var slugs = getCompare();
      if (!slugs.length) {
        root.innerHTML = '<div class="empty-state"><div class="empty-icon">' +
          '<svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M8 3 4 7l4 4"/><path d="M4 7h16"/><path d="m16 21 4-4-4-4"/><path d="M20 17H4"/></svg></div>' +
          '<h3>مفيش منتجات في المقارنة</h3><p>ضيف لحد 4 منتجات من أي صفحة في المتجر (زرار المقارنة على كارت المنتج) وهنعرضلك المواصفات جنب بعض.</p>' +
          '<a href="' + esc(urls.cartPage ? urls.home : (urls.home || '/')) + '" class="btn btn-red">تصفح المتجر</a></div>';
        return;
      }
      root.innerHTML = '<div class="compare-loading"><span class="spinner"></span> جاري تحميل المقارنة…</div>';
      fetchProducts(slugs).then(function (products) {
        if (!products.length) {
          root.innerHTML = '<div class="empty-state"><h3>المنتجات المختارة غير متاحة</h3><p>يمكن بعض المنتجات تغيرت — امسح المقارنة وابدأ من جديد.</p></div>';
          return;
        }
        var head = '<tr><th scope="row" class="cmp-corner">المنتج</th>' + products.map(function (p) {
          return '<td class="cmp-prod">' +
            '<button type="button" class="cmp-remove" data-compare="' + esc(p.slug) + '" aria-label="إزالة ' + esc(p.name) + ' من المقارنة" title="إزالة">✕</button>' +
            '<a href="' + esc(p.url) + '" class="cmp-img">' + (p.image ? '<img src="' + esc(p.image) + '" alt="' + esc(p.name) + '" loading="lazy" width="200" height="200">' : '') + '</a>' +
            '<a href="' + esc(p.url) + '" class="cmp-name">' + esc(p.name) + '</a>' +
            '<div class="cmp-price">' + esc(p.price) + (p.compare_at_minor && p.compare_at_minor > p.price_minor ? ' <s>' + esc(p.compare_at) + '</s>' : '') + '</div>' +
            (p.in_stock
              ? '<form method="post" action="' + esc(urls.cartAdd || '/cart/add') + '" class="quick-add" data-add-to-cart><input type="hidden" name="_csrf" value="' + esc(CSRF) + '"><input type="hidden" name="slug" value="' + esc(p.slug) + '"><input type="hidden" name="qty" value="1"><button type="submit" class="btn btn-red btn-sm btn-block">أضف إلى السلة</button></form>'
              : '<span class="stock-out-pill">نفدت الكمية</span>') +
          '</td>';
        }).join('') + '</tr>';
        var body = '';
        body += row('القسم', products.map(function (p) { return '<span class="chip">' + esc((p.categories || []).map(function (c) { return c.name; }).join('، ')) + '</span>'; }));
        body += row('السعر', products.map(function (p) { return '<strong>' + esc(p.price) + '</strong>'; }));
        body += row('الحالة', products.map(function (p) { return '<span class="badge ' + (p.condition === 'used' ? 'badge-ink' : 'badge-light') + '">' + esc(p.condition_label || '—') + '</span>'; }));
        body += row('النوع / التقنية', products.map(function (p) { return esc(p.technology_label || '—'); }));
        body += row('الألوان', products.map(function (p) { return esc(p.color_mode_label || '—'); }));
        body += row('الأصالة', products.map(function (p) { return '<span class="badge ' + (p.authenticity === 'original' ? 'badge-green' : 'badge-amber') + '">' + esc(p.authenticity_label || '—') + '</span>'; }));
        body += row('التوفر', products.map(function (p) { return p.in_stock ? '<span class="in-stock">' + (p.stock <= 3 ? 'باقي ' + p.stock + ' فقط' : 'متوفر') + '</span>' : '<span class="out-stock">غير متوفر</span>'; }));
        body += row('التقييم', products.map(function (p) { return starsHTML(p.rating, p.review_count); }));
        body += row('الوظائف', products.map(function (p) { return (p.functions || []).length ? (p.functions || []).map(function (f) { return '<span class="cmp-tag">' + esc(f) + '</span>'; }).join(' ') : '—'; }));
        body += row('الاتصال', products.map(function (p) { return (p.connectivity || []).length ? (p.connectivity || []).map(function (f) { return '<span class="cmp-tag">' + esc(f) + '</span>'; }).join(' ') : '—'; }));
        body += row('الموديلات المتوافقة', products.map(function (p) { return (p.compatible_models || []).length ? esc((p.compatible_models || []).slice(0, 6).join('، ')) + ((p.compatible_models || []).length > 6 ? '…' : '') : '—'; }));
        body += row('أهم المميزات', products.map(function (p) { return (p.highlights || []).length ? '<ul class="cmp-list">' + (p.highlights || []).map(function (h) { return '<li>' + esc(h) + '</li>'; }).join('') + '</ul>' : '—'; }));
        body += row('المواصفات', products.map(function (p) {
          if (!p.specs || !p.specs.length) return '—';
          return '<dl class="cmp-specs">' + p.specs.map(function (sp) { return '<dt>' + esc(sp[0]) + '</dt><dd>' + esc(sp[1]) + '</dd>'; }).join('') + '</dl>';
        }), 'cmp-specs-row');
        root.innerHTML = '<div class="compare-scroll"><table class="compare-table"><thead>' + head + '</thead><tbody>' + body + '</tbody></table></div>' +
          '<p class="compare-note">الأسعار والمواصفات محدثة من كتالوج Canon Alex — ديسمبر 2026. لو محتاج مساعدة تختار، تواصل معنا على واتساب.</p>';
        syncBadges();
      });
    }
    document.addEventListener('canon:compare-changed', function () { renderCompare(); });
    renderCompare();
  }

  /* ------------------------------------------------------------------ checkout */
  function initCheckout() {
    var form = $('[data-checkout-form]');
    if (!form) return;
    var payable = parseInt(form.getAttribute('data-payable') || '0', 10) || 0;
    var govSelect = $('[data-governorate]', form);
    var carrierWrap = $('[data-carrier-options]', form);
    var addressBlock = $('[data-address-block]', form);
    var pickupNote = $('[data-pickup-note]', form);
    var walletBox = $('[data-wallet-box]', form);
    var instapayBox = $('[data-instapay-box]', form);
    var codNote = $('[data-cod-note]', form);
    var shipLabel = $('[data-ship-label]', form);
    var sumShipping = $('[data-sum-shipping]', form);
    var codRow = $('[data-sum-cod-row]', form);
    var sumCod = $('[data-sum-cod]', form);
    var sumTotal = $('[data-sum-total]', form);
    var hintEl = $('.free-ship-hint', form);
    var threshold = Number(CANON.freeShipping || 0);
    var lastQuote = null;
    var quoteSeq = 0;

    function selectedCarrier() {
      var r = form.querySelector('input[name="shipping_provider"]:checked');
      return r ? r.value : 'aramex';
    }
    function selectedPayment() {
      var r = form.querySelector('input[name="payment_method"]:checked');
      return r ? r.value : 'cod';
    }
    function syncChoiceCards() {
      $$('.choice-card', form).forEach(function (card) {
        var input = card.querySelector('input[type="radio"]');
        card.classList.toggle('is-checked', !!(input && input.checked));
      });
    }
    function updatePayUI() {
      var pm = selectedPayment();
      if (walletBox) walletBox.hidden = pm !== 'wallet';
      if (instapayBox) instapayBox.hidden = pm !== 'instapay';
      if (codNote) codNote.hidden = pm !== 'cod';
      syncChoiceCards();
    }
    function updateDeliveryUI() {
      var isPickup = selectedCarrier() === 'pickup';
      if (addressBlock) addressBlock.hidden = isPickup;
      if (pickupNote) pickupNote.hidden = !isPickup;
      var city = form.querySelector('#city');
      var addr = form.querySelector('#address');
      [city, addr].forEach(function (el) {
        if (!el) return;
        if (isPickup) { el.removeAttribute('required'); el.removeAttribute('data-strict'); }
        else { el.setAttribute('data-strict', '1'); }
      });
      syncChoiceCards();
    }
    function applyQuote(q) {
      lastQuote = q;
      if (!q || !q.ok) return;
      // update carrier cards from server options
      (q.options || []).forEach(function (o) {
        var radio = form.querySelector('input[name="shipping_provider"][value="' + o.key + '"]');
        if (!radio) return;
        var card = radio.closest('.choice-card');
        if (!card) return;
        var priceEl = card.querySelector('.choice-price');
        if (priceEl) {
          priceEl.innerHTML = o.price_minor ? esc(o.price) : '<span class="free">مجاني</span>';
          priceEl.classList.toggle('free', !!o.is_free || !o.price_minor);
        }
        var etaEl = card.querySelector('.choice-eta');
        if (etaEl) etaEl.textContent = o.eta || '';
        var small = card.querySelector('.choice-body > small');
        if (small && o.desc) small.textContent = o.desc;
        if (o.base_price && o.is_free && priceEl) {
          priceEl.title = 'السعر الأصلي ' + o.base_price + ' — مجاني لأن طلبك فوق حد الشحن المجاني';
          priceEl.classList.add('is-free-ship');
        } else if (priceEl) {
          priceEl.classList.remove('is-free-ship');
          priceEl.removeAttribute('title');
        }
      });
      // ensure selected radio reflects server-selected provider
      if (q.selected) {
        var sel = form.querySelector('input[name="shipping_provider"][value="' + q.selected + '"]');
        if (sel && !sel.checked) { sel.checked = true; }
      }
      var selOpt = (q.options || []).filter(function (o) { return o.key === (q.selected || selectedCarrier()); })[0];
      if (shipLabel) shipLabel.textContent = selOpt ? (selOpt.label + (selOpt.eta ? ' — ' + selOpt.eta : '')) : '';
      if (sumShipping) {
        sumShipping.textContent = q.shipping_minor ? q.shipping : 'مجاني';
        sumShipping.classList.toggle('free', !q.shipping_minor);
      }
      if (codRow && sumCod) {
        codRow.hidden = !q.cod_fee_minor;
        sumCod.textContent = q.cod_fee || '';
      }
      if (sumTotal) sumTotal.textContent = q.total || '';
      if (hintEl) {
        var showHint = q.free_threshold > 0 && q.remaining_for_free > 0 && q.selected !== 'pickup';
        hintEl.hidden = !showHint;
        var hintStrong = hintEl.querySelector('strong');
        if (showHint && hintStrong) hintStrong.textContent = fmtMoney(q.remaining_for_free);
      }
      updateDeliveryUI();
    }
    function refreshQuote() {
      var gov = govSelect ? govSelect.value : '';
      var provider = selectedCarrier();
      var pm = selectedPayment();
      var seq = ++quoteSeq;
      var url = urls.shippingQuote + '?governorate=' + encodeURIComponent(gov) +
        '&provider=' + encodeURIComponent(provider) + '&payment_method=' + encodeURIComponent(pm) +
        '&payable_minor=' + encodeURIComponent(payable);
      return jsonFetch(url).then(function (q) {
        if (seq !== quoteSeq) return;
        if (q && q.ok) applyQuote(q);
      });
    }
    if (govSelect) govSelect.addEventListener('change', function () { refreshQuote(); });
    if (carrierWrap) carrierWrap.addEventListener('change', function (e) {
      if (e.target && e.target.name === 'shipping_provider') { updateDeliveryUI(); refreshQuote(); }
    });
    form.addEventListener('change', function (e) {
      if (e.target && e.target.name === 'payment_method') { updatePayUI(); refreshQuote(); }
    });
    updateDeliveryUI();
    updatePayUI();
    // refresh once on load to sync free-shipping / cod fee state
    refreshQuote();

    // validate & submit
    form.addEventListener('submit', function (e) {
      if (form._submitting) { e.preventDefault(); return; }
      var errors = [];
      function val(sel) { var el = form.querySelector(sel); return el ? el.value.trim() : ''; }
      var name = val('#customer_name');
      var phone = val('#phone');
      var email = val('#email');
      var gov = govSelect ? govSelect.value : '';
      var pm = selectedPayment();
      if (!name || name.length < 3) errors.push({ el: '#customer_name', msg: 'اكتب اسمك بالكامل (3 أحرف على الأقل)' });
      var phoneDigits = phone.replace(/[^\d]/g, '');
      if (!/^(01[0125]\d{8}|201[0125]\d{8}|\+201[0125]\d{8})$/.test(phoneDigits.replace(/^\+/, ''))) {
        errors.push({ el: '#phone', msg: 'اكتب رقم موبايل مصري صحيح (11 رقم يبدأ بـ 01)' });
      }
      if (email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) errors.push({ el: '#email', msg: 'البريد الإلكتروني غير صحيح' });
      if (!gov) errors.push({ el: '#governorate', msg: 'اختر المحافظة' });
      if (selectedCarrier() !== 'pickup') {
        if (val('#city').length < 2) errors.push({ el: '#city', msg: 'اكتب المدينة / المنطقة' });
        if (val('#address').length < 6) errors.push({ el: '#address', msg: 'اكتب العنوان بالتفصيل (الشارع ورقم العقار)' });
      }
      if (pm === 'wallet') {
        var wp = val('#wallet_phone').replace(/[^\d]/g, '');
        if (!/^01[0125]\d{8}$/.test(wp.replace(/^20/, '0'))) errors.push({ el: '#wallet_phone', msg: 'اكتب رقم المحفظة الإلكترونية بشكل صحيح' });
      }
      var terms = form.querySelector('input[name="terms"]');
      if (terms && !terms.checked) errors.push({ el: 'input[name="terms"]', msg: 'لازم توافق على الشروط والأحكام قبل تأكيد الطلب' });
      $$('.field-error', form).forEach(function (x) { x.remove(); });
      $$('.has-error', form).forEach(function (x) { x.classList.remove('has-error'); });
      if (errors.length) {
        e.preventDefault();
        errors.slice(0, 1).forEach(function (er) {
          var el = form.querySelector(er.el);
          if (el) {
            el.classList.add('has-error');
            var field = el.closest('.field') || el.closest('.terms-check') || el.parentNode;
            var small = document.createElement('small');
            small.className = 'field-error';
            small.textContent = er.msg;
            field.appendChild(small);
          }
        });
        toast(errors[0].msg, 'error');
        var firstEl = form.querySelector(errors[0].el);
        if (firstEl) { try { firstEl.focus({ preventScroll: true }); firstEl.scrollIntoView({ behavior: 'smooth', block: 'center' }); } catch (err) {} }
        return;
      }
      form._submitting = true;
      var btn = $('[data-submit-btn]', form);
      if (btn) {
        btn.disabled = true;
        btn.classList.add('is-loading');
        btn.setAttribute('data-label', btn.innerHTML);
        btn.innerHTML = 'جاري تأكيد الطلب…';
      }
      // allow native submission to proceed
      window.addEventListener('pageshow', function () {
        form._submitting = false;
        if (btn) { btn.disabled = false; btn.classList.remove('is-loading'); }
      });
    });
  }

  /* ------------------------------------------------------------------ product delivery estimator */
  function initDeliveryEstimator() {
    var box = $('[data-delivery-box]');
    if (!box) return;
    var sel = $('[data-ship-gov]', box);
    var btn = $('[data-ship-check]', box);
    var out = $('[data-ship-result]', box);
    var payable = parseInt(box.getAttribute('data-payable') || '0', 10) || 0;
    if (!sel || !out) return;
    function render(q) {
      if (!q || !q.ok) { return; }
      var threshold = q.free_threshold || 0;
      var html = '';
      (q.options || []).forEach(function (o) {
        html += '<div class="delivery-line' + (o.key === q.selected ? ' is-selected' : '') + '">' +
          '<span>' + esc(o.label) + '</span>' +
          '<strong>' + (o.price_minor ? esc(o.price) : 'مجاني') + '</strong>' +
          '<small>' + esc(o.eta || '') + (o.price_minor && o.is_free ? ' • شحن مجاني' : '') + '</small></div>';
      });
      if (threshold > 0) {
        if (q.remaining_for_free > 0 && payable < threshold) {
          html += '<p class="delivery-note">أضف بـ <strong>' + esc(fmtMoney(q.remaining_for_free)) + '</strong> كمان للشحن المجاني (فوق ' + esc(fmtMoney(threshold)) + ') — أو استلم مجانًا من فرع سموحة.</p>';
        } else if (q.remaining_for_free === 0) {
          html += '<p class="delivery-note is-ok">🎉 طلبك مؤهل للشحن المجاني — واستلام مجاني متاح من فرع سموحة.</p>';
        }
      } else {
        html += '<p class="delivery-note">استلام مجاني متاح من فرع سموحة خلال ساعات العمل.</p>';
      }
      out.innerHTML = html;
    }
    function check() {
      if (btn) { btn.disabled = true; btn.classList.add('is-loading'); }
      var url = urls.shippingQuote + '?governorate=' + encodeURIComponent(sel.value) + '&payable_minor=' + encodeURIComponent(payable);
      jsonFetch(url).then(function (q) {
        if (btn) { btn.disabled = false; btn.classList.remove('is-loading'); }
        if (q && q.ok) render(q); else toast((q && q.message) || 'تعذر حساب الشحن', 'error');
      });
    }
    if (btn) btn.addEventListener('click', check);
    sel.addEventListener('change', check);
  }

  /* ------------------------------------------------------------------ review form */
  function initReviewForm() {
    $$('[data-review-form]').forEach(function (form) {
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        if (form._busy) return;
        var author = (form.querySelector('[name="author"]') || {}).value || '';
        var title = (form.querySelector('[name="title"]') || {}).value || '';
        var body = (form.querySelector('[name="body"]') || {}).value || '';
        var ratingEl = form.querySelector('input[name="rating"]:checked');
        var rating = ratingEl ? parseInt(ratingEl.value, 10) : 5;
        author = author.trim(); title = title.trim(); body = body.trim();
        if (author.length < 2) { toast('اكتب اسمك (حرفين على الأقل)', 'error'); return; }
        if (body.length < 5) { toast('اكتب رأيك في المنتج (5 أحرف على الأقل)', 'error'); return; }
        form._busy = true;
        var btn = form.querySelector('button[type="submit"]');
        if (btn) { btn.disabled = true; btn.classList.add('is-loading'); }
        jsonFetch(urls.review, {
          method: 'POST',
          body: { product_slug: form.getAttribute('data-product'), author: author, title: title, body: body, rating: rating }
        }).then(function (data) {
          form._busy = false;
          if (btn) { btn.disabled = false; btn.classList.remove('is-loading'); }
          if (data && data.ok) {
            toast(data.message || 'تم إرسال تقييمك', 'success');
            form.reset();
          } else {
            toast((data && data.message) || 'تعذر إرسال التقييم', 'error');
          }
        });
      });
    });
  }

  /* ------------------------------------------------------------------ newsletter & copy */
  function initNewsletter() {
    $$('[data-newsletter]').forEach(function (form) {
      form.addEventListener('submit', function (e) {
        e.preventDefault();
        if (form._busy) return;
        var input = form.querySelector('input[type="email"]');
        var email = input ? input.value.trim() : '';
        if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) { toast('اكتب بريد إلكتروني صحيح', 'error'); if (input) input.focus(); return; }
        form._busy = true;
        var btn = form.querySelector('button[type="submit"]');
        if (btn) { btn.disabled = true; btn.classList.add('is-loading'); }
        jsonFetch(urls.newsletter, { method: 'POST', body: { email: email } }).then(function (data) {
          form._busy = false;
          if (btn) { btn.disabled = false; btn.classList.remove('is-loading'); }
          if (data && data.ok) { toast(data.message || 'تم الاشتراك بنجاح', 'success'); form.reset(); }
          else toast((data && data.message) || 'تعذر الاشتراك', 'error');
        });
      });
    });
  }
  function initCopy() {
    document.addEventListener('click', function (e) {
      var btn = e.target.closest('[data-copy]');
      if (!btn) return;
      var text = btn.getAttribute('data-copy');
      function done() { toast('تم نسخ الكود ' + text + ' — استخدمه في السلة أو الدفع', 'success'); }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done).catch(function () { fallback(); });
      } else { fallback(); }
      function fallback() {
        var ta = document.createElement('textarea');
        ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
        document.body.appendChild(ta); ta.select();
        try { document.execCommand('copy'); done(); } catch (err) { toast('انسخ الكود يدويًا: ' + text, 'info'); }
        document.body.removeChild(ta);
      }
    });
  }

  /* ------------------------------------------------------------------ finder */
  function initFinder() {
    var search = $('[data-model-search]');
    var groups = $('[data-model-groups]');
    if (search && groups) {
      var empty = $('[data-model-empty]', groups);
      var items = $$('.finder-model', groups);
      var groupEls = $$('.finder-group', groups);
      var run = debounce(function () {
        var q = search.value.trim().toLowerCase();
        var tokens = q.split(/\s+/).filter(Boolean);
        var visible = 0;
        items.forEach(function (a) {
          var hay = ((a.getAttribute('data-model-name') || '') + ' ' + (a.getAttribute('data-model-series') || '') + ' ' + a.textContent).toLowerCase();
          var ok = tokens.every(function (t) { return hay.indexOf(t) !== -1; });
          a.hidden = !ok;
          if (ok) visible++;
        });
        groupEls.forEach(function (g) {
          var any = $$('.finder-model', g).some(function (a) { return !a.hidden; });
          g.hidden = !any;
        });
        if (empty) empty.hidden = visible > 0 || !q;
      }, 120);
      search.addEventListener('input', run);
    }
    $$('[data-series-jump]').forEach(function (a) {
      a.addEventListener('click', function () {
        var id = a.getAttribute('href') || '';
        var target = id.charAt(0) === '#' ? document.querySelector(id) : null;
        if (target) { target.scrollIntoView({ behavior: 'smooth', block: 'start' }); }
      });
    });
  }

  /* ------------------------------------------------------------------ misc init */
  function initFlashToasts() {
    $$('#toasts .toast').forEach(function (el) {
      var timer = setTimeout(function () { dismiss(el); }, 6500);
      var x = $('.toast-x', el);
      if (x) x.addEventListener('click', function () { clearTimeout(timer); dismiss(el); });
    });
  }
  function initToTop() {
    var btn = $('[data-to-top]');
    if (!btn) return;
    var onScroll = function () { btn.classList.toggle('is-visible', window.scrollY > 520); };
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
  }
  function initSubmitOnce() {
    $$('form[data-submit-once]').forEach(function (form) {
      form.addEventListener('submit', function (e) {
        if (form._busy) { e.preventDefault(); return; }
        form._busy = true;
        $$('button[type="submit"]', form).forEach(function (b) {
          b.disabled = true;
          if (b === e.submitter) { b.classList.add('is-loading'); }
        });
        window.addEventListener('pageshow', function () {
          form._busy = false;
          $$('button[type="submit"]', form).forEach(function (b) { b.disabled = false; b.classList.remove('is-loading'); });
        });
      });
    });
  }
  function initHeaderScroll() {
    var header = $('#site-header');
    if (!header) return;
    var onScroll = function () { header.classList.toggle('is-scrolled', window.scrollY > 8); };
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
  }
  function initSmoothAnchors() {
    document.addEventListener('click', function (e) {
      var a = e.target.closest('a[href^="#"]');
      if (!a) return;
      var id = a.getAttribute('href');
      if (!id || id === '#' || id.length < 2) return;
      var el = document.getElementById(id.slice(1));
      if (el && !a.hasAttribute('data-series-jump')) {
        e.preventDefault();
        el.scrollIntoView({ behavior: 'smooth', block: 'start' });
        history.replaceState(null, '', id);
      }
    });
  }

  /* ------------------------------------------------------------------ boot */
  function boot() {
    flashPendingToast();
    initDrawers();
    initCartDrawerEvents();
    initCartPage();
    initQtySteppers();
    initSearch();
    initHomeTabs();
    initProductTabs();
    initGallery();
    initListing();
    syncBadges();
    initWishCompareClicks();
    initWishlistPage();
    initComparePage();
    initCheckout();
    initDeliveryEstimator();
    initReviewForm();
    initNewsletter();
    initCopy();
    initFinder();
    initFlashToasts();
    initToTop();
    initSubmitOnce();
    initHeaderScroll();
    initSmoothAnchors();
    // keep wishlist/compare toggle buttons in sync across tabs
    window.addEventListener('storage', function (e) {
      if (e.key === WKEY || e.key === CKEY) syncBadges();
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();

  window.CanonUI = { toast: toast, fmtMoney: fmtMoney, esc: esc };
})();
