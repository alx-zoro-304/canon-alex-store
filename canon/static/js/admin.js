/* ==========================================================================
   Canon Alex — Admin dashboard interactions (vanilla JS, no dependencies)
   ========================================================================== */
(function () {
  'use strict';

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }

  /* ------------------------------------------------------------------ sidebar (mobile off-canvas) */
  function initSidebar() {
    var side = $('#ad-side');
    if (!side) return;
    var backdrop = $('[data-ad-menu-close]');
    function open() {
      side.classList.add('is-open');
      if (backdrop) backdrop.hidden = false;
      document.documentElement.classList.add('ad-no-scroll');
    }
    function close() {
      side.classList.remove('is-open');
      if (backdrop) backdrop.hidden = true;
      document.documentElement.classList.remove('ad-no-scroll');
    }
    document.addEventListener('click', function (e) {
      if (e.target.closest('[data-ad-menu]')) { e.preventDefault(); open(); return; }
      if (e.target.closest('[data-ad-menu-close]')) { e.preventDefault(); close(); }
    });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') close(); });
    window.addEventListener('resize', function () { if (window.innerWidth > 1024) close(); });
  }

  /* ------------------------------------------------------------------ confirm before destructive submits */
  function initConfirm() {
    document.addEventListener('submit', function (e) {
      var form = e.target;
      if (!form || !form.hasAttribute || !form.hasAttribute('data-confirm')) return;
      if (form._confirmed) { form._confirmed = false; return; }
      var msg = form.getAttribute('data-confirm') || 'متأكد من تنفيذ الإجراء ده؟';
      if (!window.confirm(msg)) {
        e.preventDefault();
        e.stopImmediatePropagation();
        return;
      }
      // allow the submit to continue, flag prevents double prompts on re-submit
      form._confirmed = true;
      // disable submit buttons briefly to avoid double posting
      setTimeout(function () {
        form._confirmed = false;
        $$('button[type="submit"]', form).forEach(function (b) { b.disabled = true; });
        window.addEventListener('pageshow', function () {
          $$('button[type="submit"]', form).forEach(function (b) { b.disabled = false; });
        });
      }, 0);
    }, true);
  }

  /* ------------------------------------------------------------------ toasts */
  function initToasts() {
    var wrap = $('#ad-toasts');
    if (!wrap) return;
    $$('.ad-toast', wrap).forEach(function (el) {
      var timer = setTimeout(function () { hide(el); }, 6500);
      var x = $('[data-ad-toast-close]', el);
      if (x) x.addEventListener('click', function () { clearTimeout(timer); hide(el); });
    });
    function hide(el) {
      if (!el || !el.parentNode) return;
      el.classList.add('is-out');
      setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 260);
    }
  }

  /* ------------------------------------------------------------------ product images file picker */
  function initFileInputs() {
    $$('[data-file-input]').forEach(function (input) {
      var form = input.closest('form');
      var list = form ? $('[data-file-list]', form) : null;
      if (!list) return;
      function render() {
        var files = Array.prototype.slice.call(input.files || []);
        if (!files.length) { list.innerHTML = ''; list.hidden = true; return; }
        list.hidden = false;
        list.innerHTML = '<strong class="ad-file-title">الصور المختارة (' + files.length + '):</strong>' +
          '<ul>' + files.map(function (f) {
            var kb = Math.max(1, Math.round(f.size / 1024));
            var size = kb > 1024 ? (kb / 1024).toFixed(1) + ' ميجا' : kb + ' كيلوبايت';
            return '<li><span>' + escapeHTML(f.name) + '</span><small>' + size + '</small></li>';
          }).join('') + '</ul>' +
          '<small class="ad-hint">أول صورة في الاختيار هي الصورة الرئيسية. الحجم الأقصى للطلب 8 ميجا.</small>';
      }
      input.addEventListener('change', render);
    });
  }
  function escapeHTML(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  /* ------------------------------------------------------------------ models picker search */
  function initModelsPicker() {
    $$('[data-models-picker]').forEach(function (picker) {
      var search = $('[data-models-search]', picker);
      if (!search) return;
      var groups = $$('[data-model-group]', picker);
      var items = $$('[data-model-item]', picker);
      var empty = document.createElement('p');
      empty.className = 'ad-hint ad-models-empty';
      empty.hidden = true;
      empty.textContent = 'مفيش موديل مطابق للبحث — جرّب اسم مختلف أو اترك البحث فاضي لعرض كل الموديلات.';
      picker.appendChild(empty);
      var timer;
      function run() {
        var q = search.value.trim().toLowerCase();
        var tokens = q ? q.split(/\s+/).filter(Boolean) : [];
        var visible = 0;
        items.forEach(function (it) {
          var hay = ((it.getAttribute('data-label') || '') + ' ' + (it.textContent || '')).toLowerCase();
          var ok = tokens.every(function (t) { return hay.indexOf(t) !== -1; });
          it.hidden = !ok;
          it.style.display = ok ? '' : 'none';
          if (ok) visible++;
        });
        groups.forEach(function (g) {
          var any = $$('[data-model-item]', g).some(function (it) { return !it.hidden; });
          g.hidden = !any;
          g.style.display = any ? '' : 'none';
        });
        empty.hidden = !q || visible > 0;
      }
      search.addEventListener('input', function () {
        clearTimeout(timer);
        timer = setTimeout(run, 110);
      });
    });
  }

  /* ------------------------------------------------------------------ coupon type hint */
  function initCouponType() {
    var type = $('[data-coupon-type]');
    if (!type) return;
    var hint = $('[data-coupon-value-hint]');
    var value = $('#cp-value');
    var maxField = $('#cp-max');
    function sync() {
      var isPercent = type.value === 'percent';
      if (hint) {
        hint.textContent = isPercent
          ? 'للنسبة: رقم من 1 إلى 90 (مثال: 5 = خصم 5%).'
          : 'للمبلغ الثابت: القيمة بالجنيه المصري (مثال: 100 = خصم 100 ج.م).';
      }
      if (value) {
        value.max = isPercent ? '90' : '';
        value.placeholder = isPercent ? '5' : '100';
      }
      if (maxField) {
        var field = maxField.closest('.ad-field');
        if (field) field.style.opacity = isPercent ? '' : '0.55';
        maxField.disabled = false;
        var label = field ? $('label', field) : null;
        if (label) label.title = isPercent ? '' : 'أقصى مبلغ خصم يُستخدم مع النسبة المئوية فقط';
      }
    }
    type.addEventListener('change', sync);
    sync();
  }

  /* ------------------------------------------------------------------ auto-submit selects marked data-auto-submit (admin reusable) */
  function initAutoSubmit() {
    $$('[data-auto-submit]').forEach(function (el) {
      el.addEventListener('change', function () {
        var form = el.closest('form');
        if (form) form.submit();
      });
    });
  }

  /* ------------------------------------------------------------------ boot */
  function boot() {
    initSidebar();
    initConfirm();
    initToasts();
    initFileInputs();
    initModelsPicker();
    initCouponType();
    initAutoSubmit();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
