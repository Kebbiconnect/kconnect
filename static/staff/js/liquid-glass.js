/* KPN §50 liquid glass — vanilla JS, no dependencies, defer-safe.
   Load once in base.html:  <script src="{% static 'staff/js/liquid-glass.js' %}" defer></script>
   To avoid a tempo flash, the template may also inline this tiny
   pre-paint snippet in <head> (optional; this file re-applies it):
     try{var t=localStorage.getItem("kpnMotionTempo");
     if(t==="quick"||t==="default")document.documentElement.dataset.motion=t}catch(e){}

   Markup contract (all opt-in; missing pieces are created/skipped):
   1. Motion toggle (footer):
        <div class="lg-motion-toggle" role="group" aria-label="Motion speed">
          <span class="lg-motion-lens" aria-hidden="true"></span>
          <button type="button" data-motion-toggle="default" aria-pressed="true">Default</button>
          <button type="button" data-motion-toggle="quick" aria-pressed="false">Quick</button>
        </div>
      Sets html[data-motion], remembers localStorage "kpnMotionTempo".
      System prefers-reduced-motion wins: toggle disabled + title note.
   2. Travelling lens (nav, or any tab row):
        <nav class="lg-nav"><span class="lg-lens" aria-hidden="true"></span>
          <a class="kpn-nav-link is-active" href="…">Home</a> …</nav>
      Items: .kpn-nav-link / .kpn-tab / [data-lg-lens-item] inside
      .lg-nav or [data-lg-lens]. Lens follows hover/focus and
      returns to .is-active (or .active). Resize-safe.
   3. Header search:
        <form class="lg-search" data-lg-search role="search"
              data-lg-search-all="/campaigns/?q=">   (all-link optional)
          <label class="lg-search-field">
            <i class="lg-search-icon" aria-hidden="true">…</i>
            <input class="lg-search-input" type="search" name="q"
                   placeholder="Search KPN" autocomplete="off"
                   aria-expanded="false" aria-controls="lg-search-panel-1">
            <button class="lg-search-clear" type="button" aria-label="Clear search">×</button>
          </label>
          <div class="lg-search-panel" id="lg-search-panel-1"
               role="listbox" aria-label="Search results" hidden></div>
        </form>
      Fetches GET /api/v1/search/?q=<term>&limit=5 (override the
      endpoint with data-lg-search-url on the form), debounced
      200ms, min 2 chars. Expected JSON (tolerant reader):
        {"groups":{"news":[…],"opportunities":[…],"community":[…],
                   "pages":[…],"members":[…]}}
      Each item: {title|name, url|link|href, meta|subtitle|
      description|location|date}. A flat {"results":[{group|type,…}]}
      is also accepted. Results are built with textContent only —
      no unescaped HTML ever reaches the panel.
   4. Accordion (opt-in):
        <div class="lg-accordion-item" data-lg-accordion-item>
          <button class="lg-accordion-button" type="button"
                  data-lg-accordion aria-expanded="false"
                  aria-controls="panel-id">Title
            <span class="lg-accordion-chev" aria-hidden="true">▾</span></button>
          <div class="lg-accordion-panel" id="panel-id"><div>
            <div class="lg-accordion-body">…</div></div></div>
        </div>
      Add data-lg-accordion-single on a shared parent for one-open.
   5. Dialog (opt-in): <button data-lg-dialog-open="dialog-id">,
      inside <dialog class="lg-dialog" id="dialog-id"> a
      [data-lg-dialog-close] button. Backdrop click closes.
   6. Toast: window.KPNGlass.toast("Saved.", "success"|"error"|"info")
*/
(function () {
  "use strict";
  var root = document.documentElement;
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)");

  function stored(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }
  function store(key, value) { try { localStorage.setItem(key, value); } catch (e) {} }

  /* ── Motion tempo ─────────────────────────────────────────── */
  var tempo = stored("kpnMotionTempo");
  if (tempo !== "quick" && tempo !== "default") tempo = "default";

  function applyTempo() {
    root.dataset.motion = tempo;
    root.classList.toggle("lg-reduced-motion", reduced.matches);
    document.querySelectorAll("[data-motion-toggle]").forEach(function (btn) {
      btn.setAttribute("aria-pressed", String(btn.getAttribute("data-motion-toggle") === tempo));
      btn.disabled = reduced.matches;
      btn.title = reduced.matches ? "Reduced motion is on in your system settings" : "";
    });
  }
  applyTempo(); /* immediately, even before DOMContentLoaded */
  if (reduced.addEventListener) reduced.addEventListener("change", applyTempo);
  else if (reduced.addListener) reduced.addListener(applyTempo);

  /* Data saver gets solid surfaces (CSS html[data-saver]). */
  try {
    if (navigator.connection && navigator.connection.saveData) {
      root.setAttribute("data-saver", "true");
    }
  } catch (e) {}

  function bindMotionToggle() {
    document.querySelectorAll("[data-motion-toggle]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var value = btn.getAttribute("data-motion-toggle");
        if (value !== "quick" && value !== "default") return;
        tempo = value;
        store("kpnMotionTempo", tempo);
        applyTempo();
      });
    });
    applyTempo();
  }

  /* ── Travelling lens ──────────────────────────────────────── */
  function bindLens(container) {
    var lens = container.querySelector(":scope > .lg-lens");
    if (!lens) return;
    var scoped = container.querySelectorAll("[data-lg-nav-link]");
    var items = Array.prototype.slice.call(scoped.length ? scoped :
      container.querySelectorAll(".kpn-nav-link, .kpn-tab, [data-lg-lens-item]"));
    if (!items.length) return;
    function activeItem() {
      return container.querySelector(".is-active, .active") || null;
    }
    function move(el) {
      if (!el || !el.offsetParent && el.getClientRects().length === 0) {
        lens.style.opacity = "0";
        return;
      }
      var c = container.getBoundingClientRect();
      var r = el.getBoundingClientRect();
      if (!r.width) { lens.style.opacity = "0"; return; }
      lens.style.width = r.width + "px";
      lens.style.height = r.height + "px";
      lens.style.transform = "translate(" +
        (r.left - c.left + container.scrollLeft) + "px," +
        (r.top - c.top + container.scrollTop) + "px)";
      lens.style.opacity = "1";
    }
    items.forEach(function (item) {
      item.addEventListener("mouseenter", function () { move(item); });
      item.addEventListener("focus", function () { move(item); });
    });
    container.addEventListener("mouseleave", function () { move(activeItem()); });
    container.addEventListener("focusout", function (e) {
      if (!container.contains(e.relatedTarget)) move(activeItem());
    });
    var resizeTimer = null;
    window.addEventListener("resize", function () {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(function () { move(activeItem()); }, 80);
    });
    window.addEventListener("load", function () { move(activeItem()); });
    if (window.requestAnimationFrame) {
      requestAnimationFrame(function () { move(activeItem()); });
    } else {
      move(activeItem());
    }
    /* Fonts settling can shift item widths; re-seat once. */
    setTimeout(function () { move(activeItem()); }, 350);
  }

  /* ── Header search ────────────────────────────────────────── */
  var GROUP_ORDER = [
    ["news", "Newsroom"], ["newsroom", "Newsroom"],
    ["opportunities", "Opportunities"], ["community", "Community"],
    ["pages", "Pages"], ["members", "Members"]
  ];
  var searchSeq = 0;

  function safeUrl(value) {
    if (typeof value !== "string" || !value) return null;
    try {
      var url = new URL(value, window.location.origin);
      if (url.protocol !== "http:" && url.protocol !== "https:") return null;
      return url.href;
    } catch (e) { return null; }
  }
  function itemTitle(item) {
    return String(item.title || item.name || item.label || "").trim();
  }
  function itemMeta(item) {
    var parts = [item.meta, item.subtitle, item.location, item.date]
      .filter(function (v) { return typeof v === "string" && v.trim(); });
    if (parts.length) return parts.join(" · ");
    if (typeof item.description === "string") return item.description.trim();
    if (typeof item.role === "string") {
      return [item.role, item.lga].filter(Boolean).join(" · ");
    }
    return "";
  }
  /* Normalise the tolerant response shapes into ordered groups. */
  function normaliseGroups(data) {
    var byKey = {};
    function push(key, item) {
      if (!item || typeof item !== "object") return;
      var title = itemTitle(item);
      var url = safeUrl(item.url || item.link || item.href);
      if (!title) return; // url may be null (ordinary members: plain row)
      (byKey[key] = byKey[key] || []).push({ title: title, url: url, meta: itemMeta(item) });
    }
    if (data && data.groups && typeof data.groups === "object") {
      Object.keys(data.groups).forEach(function (key) {
        var list = data.groups[key];
        if (Array.isArray(list)) list.forEach(function (item) { push(key.toLowerCase(), item); });
      });
    } else if (data && Array.isArray(data.results)) {
      data.results.forEach(function (item) {
        push(String(item.group || item.type || "pages").toLowerCase(), item);
      });
    } else if (data && typeof data === "object") {
      GROUP_ORDER.forEach(function (pair) {
        var list = data[pair[0]];
        if (Array.isArray(list)) list.forEach(function (item) { push(pair[0], item); });
      });
    }
    var seenLabel = {}, groups = [];
    GROUP_ORDER.forEach(function (pair) {
      var items = byKey[pair[0]];
      if (!items || !items.length || seenLabel[pair[1]]) return;
      seenLabel[pair[1]] = true;
      groups.push({ label: pair[1], items: items.slice(0, 5) });
    });
    return groups;
  }

  function bindSearch(form) {
    var input = form.querySelector(
      ".lg-search-input, input[type='search'], input[name='q'], input[type='text']");
    if (!input) return;
    var panel = form.querySelector(".lg-search-panel");
    if (!panel) {
      panel = document.createElement("div");
      panel.className = "lg-search-panel";
      panel.setAttribute("role", "listbox");
      panel.setAttribute("aria-label", "Search results");
      form.appendChild(panel);
    }
    if (!panel.id) panel.id = "lg-search-panel-" + (++searchSeq);
    panel.hidden = true;
    input.setAttribute("aria-expanded", "false");
    input.setAttribute("aria-controls", panel.id);
    input.setAttribute("aria-autocomplete", "list");
    var clear = form.querySelector(".lg-search-clear");
    if (!clear) {
      clear = document.createElement("button");
      clear.type = "button";
      clear.className = "lg-search-clear";
      clear.setAttribute("aria-label", "Clear search");
      clear.textContent = "×";
      var field = form.querySelector(".lg-search-field") || form;
      field.appendChild(clear);
    }

    var endpoint = form.getAttribute("data-lg-search-url") || "/api/v1/search/";
    var allBase = form.getAttribute("data-lg-search-all") || "";
    var debounce = null, controller = null, requestId = 0;
    var selected = -1, lastQuery = "", hasResults = false;

    function items() {
      return Array.prototype.slice.call(panel.querySelectorAll(".lg-search-item"));
    }
    function setOpen(open) {
      form.classList.toggle("is-open", open);
      panel.hidden = !open;
      input.setAttribute("aria-expanded", String(open));
      if (!open) { selected = -1; input.removeAttribute("aria-activedescendant"); }
    }
    function message(className, text) {
      panel.textContent = "";
      var div = document.createElement("div");
      div.className = className;
      div.textContent = text;
      panel.appendChild(div);
      hasResults = false;
      setOpen(true);
    }
    function render(groups, query) {
      panel.textContent = "";
      selected = -1;
      input.removeAttribute("aria-activedescendant");
      if (!groups.length) {
        message("lg-search-empty",
          "No results for “" + query + "”. Try a place, topic or opportunity.");
        return;
      }
      hasResults = true;
      var index = 0;
      groups.forEach(function (group) {
        var section = document.createElement("section");
        section.className = "lg-search-group";
        var heading = document.createElement("h3");
        heading.className = "lg-search-group-title";
        heading.textContent = group.label;
        section.appendChild(heading);
        group.items.forEach(function (item) {
          var link = document.createElement(item.url ? "a" : "div");
          link.className = "lg-search-item";
          if (item.url) link.href = item.url;
          link.setAttribute("role", "option");
          link.setAttribute("aria-selected", "false");
          link.id = panel.id + "-item-" + (index++);
          var title = document.createElement("strong");
          title.className = "lg-search-item-title";
          title.textContent = item.title;
          link.appendChild(title);
          if (item.meta) {
            var meta = document.createElement("span");
            meta.className = "lg-search-item-meta";
            meta.textContent = item.meta;
            link.appendChild(meta);
          }
          section.appendChild(link);
        });
        panel.appendChild(section);
      });
      if (allBase) {
        var all = document.createElement("a");
        all.className = "lg-search-all";
        all.href = allBase + encodeURIComponent(query);
        all.textContent = "See all results";
        panel.appendChild(all);
      }
      setOpen(true);
    }
    function runSearch(query) {
      var id = ++requestId;
      if (controller && controller.abort) controller.abort();
      controller = window.AbortController ? new AbortController() : null;
      form.classList.add("is-loading");
      message("lg-search-loading", "Searching…");
      var url = endpoint + (endpoint.indexOf("?") === -1 ? "?" : "&") +
        "q=" + encodeURIComponent(query) + "&limit=5";
      fetch(url, {
        credentials: "same-origin",
        headers: { "Accept": "application/json" },
        signal: controller ? controller.signal : undefined
      }).then(function (response) {
        if (!response.ok) throw new Error("Search failed: " + response.status);
        return response.json();
      }).then(function (data) {
        if (id !== requestId) return;
        form.classList.remove("is-loading");
        lastQuery = query;
        render(normaliseGroups(data), query);
      }).catch(function (error) {
        if (id !== requestId || (error && error.name === "AbortError")) return;
        form.classList.remove("is-loading");
        message("lg-search-error", "Search could not load. Check your connection and try again.");
      });
    }
    function onInput() {
      var query = input.value.trim();
      form.classList.toggle("has-text", Boolean(query));
      clearTimeout(debounce);
      if (query.length < 2) {
        requestId++;
        if (controller && controller.abort) controller.abort();
        form.classList.remove("is-loading");
        hasResults = false;
        setOpen(false);
        return;
      }
      debounce = setTimeout(function () { runSearch(query); }, 200);
    }
    function select(next) {
      var links = items();
      if (!links.length) return;
      selected = Math.max(-1, Math.min(next, links.length - 1));
      links.forEach(function (link, i) {
        link.setAttribute("aria-selected", String(i === selected));
      });
      if (selected >= 0) {
        input.setAttribute("aria-activedescendant", links[selected].id);
        links[selected].scrollIntoView({ block: "nearest" });
      } else {
        input.removeAttribute("aria-activedescendant");
      }
    }

    input.addEventListener("input", onInput);
    input.addEventListener("focus", function () {
      var query = input.value.trim();
      form.classList.toggle("has-text", Boolean(query));
      if (query.length >= 2 && (hasResults || query !== lastQuery)) onInput();
      else if (query.length >= 2) setOpen(true);
    });
    input.addEventListener("keydown", function (e) {
      if (e.key === "Escape") {
        if (form.classList.contains("is-open")) { setOpen(false); }
        else if (input.value) { input.value = ""; onInput(); }
        return;
      }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        if (!form.classList.contains("is-open")) { onInput(); return; }
        e.preventDefault();
        select(e.key === "ArrowDown" ? selected + 1 : selected - 1);
        return;
      }
      if (e.key === "Enter") {
        var links = items();
        var target = selected >= 0 ? links[selected] : links[0];
        if (target) { e.preventDefault(); window.location.href = target.href; }
      }
    });
    form.addEventListener("submit", function (e) {
      /* The header search never posts a page; Enter opens a result. */
      e.preventDefault();
      var links = items();
      if (links.length) window.location.href = (selected >= 0 ? links[selected] : links[0]).href;
      else onInput();
    });
    clear.addEventListener("click", function (e) {
      e.preventDefault();
      input.value = "";
      onInput();
      input.focus();
    });
    panel.addEventListener("mousedown", function (e) {
      /* Keep focus in the input until the click lands. */
      if (e.target.closest && e.target.closest(".lg-search-item, .lg-search-all")) {
        e.preventDefault();
      }
    });
    panel.addEventListener("click", function (e) {
      var link = e.target.closest ? e.target.closest(".lg-search-item, .lg-search-all") : null;
      if (link) window.location.href = link.href;
    });
    document.addEventListener("click", function (e) {
      if (!form.contains(e.target)) setOpen(false);
    });
  }

  /* ── Accordion (opt-in, data attributes only) ─────────────── */
  function bindAccordions() {
    document.querySelectorAll("[data-lg-accordion]").forEach(function (button) {
      var panelId = button.getAttribute("aria-controls");
      var panel = panelId ? document.getElementById(panelId) : null;
      if (!panel) return;
      var item = button.closest("[data-lg-accordion-item]") || button.parentElement;
      function set(open) {
        if (item) item.classList.toggle("is-open", open);
        button.setAttribute("aria-expanded", String(open));
        if ("inert" in panel) panel.inert = !open;
        panel.setAttribute("aria-hidden", String(!open));
      }
      set(button.getAttribute("aria-expanded") === "true" ||
          (item && item.classList.contains("is-open")));
      button.addEventListener("click", function () {
        var open = button.getAttribute("aria-expanded") !== "true";
        var scope = button.closest("[data-lg-accordion-single]");
        if (open && scope) {
          scope.querySelectorAll("[data-lg-accordion]").forEach(function (other) {
            if (other !== button && other.getAttribute("aria-expanded") === "true") {
              other.click();
            }
          });
        }
        set(open);
      });
    });
  }

  /* ── Dialog (opt-in, native <dialog> only) ────────────────── */
  function bindDialogs() {
    document.querySelectorAll("[data-lg-dialog-open]").forEach(function (button) {
      button.addEventListener("click", function () {
        var dialog = document.getElementById(button.getAttribute("data-lg-dialog-open"));
        if (!dialog || typeof dialog.showModal !== "function") return;
        if (!dialog.open) dialog.showModal();
      });
    });
    document.querySelectorAll("dialog.lg-dialog").forEach(function (dialog) {
      dialog.querySelectorAll("[data-lg-dialog-close]").forEach(function (button) {
        button.addEventListener("click", function () { dialog.close(); });
      });
      dialog.addEventListener("click", function (e) {
        var r = dialog.getBoundingClientRect();
        var inside = e.clientX >= r.left && e.clientX <= r.right &&
                     e.clientY >= r.top && e.clientY <= r.bottom;
        if (!inside) dialog.close();
      });
    });
  }

  /* ── Toast ────────────────────────────────────────────────── */
  function toast(text, type) {
    var wrap = document.querySelector(".lg-toast-wrap");
    if (!wrap) {
      wrap = document.createElement("div");
      wrap.className = "lg-toast-wrap";
      wrap.setAttribute("aria-live", "polite");
      document.body.appendChild(wrap);
    }
    var el = document.createElement("div");
    el.className = "lg-toast" +
      (type === "success" || type === "error" || type === "info" ? " lg-toast-" + type : "");
    el.setAttribute("role", type === "error" ? "alert" : "status");
    var body = document.createElement("div");
    body.className = "lg-toast-body";
    body.textContent = String(text == null ? "" : text);
    var close = document.createElement("button");
    close.type = "button";
    close.className = "lg-toast-close";
    close.setAttribute("aria-label", "Dismiss");
    close.textContent = "×";
    el.appendChild(body);
    el.appendChild(close);
    wrap.appendChild(el);
    var timer = setTimeout(dismiss, 5000);
    function dismiss() {
      clearTimeout(timer);
      el.classList.add("is-leaving");
      setTimeout(function () { el.remove(); }, reduced.matches ? 0 : 300);
    }
    close.addEventListener("click", dismiss);
    return el;
  }

  window.KPNGlass = window.KPNGlass || {};
  window.KPNGlass.toast = toast;
  window.KPNGlass.setMotion = function (value) {
    if (value !== "quick" && value !== "default") return;
    tempo = value;
    store("kpnMotionTempo", tempo);
    applyTempo();
  };

  /* Mobile menu scroll cue (§51c): the sheet fits every item on
     typical phones; only when content truly overflows (short
     viewport, open accordion, many account actions) does it
     scroll, and then a fade edge + "More" pill say so. The pill
     sits above the pinned account footer, whose height is
     measured into --kpn-menu-foot. */
  function bindMobileMenu() {
    var panel = document.querySelector(".kpn-mobile-menu-panel");
    if (!panel) return;
    var scroll = panel.querySelector(".kpn-mobile-menu-scroll");
    if (!scroll) return;
    var more = document.createElement("button");
    more.type = "button";
    more.className = "kpn-mobile-menu-more";
    more.setAttribute("aria-label", "Scroll menu to see more items");
    more.textContent = "More ⌄";
    more.addEventListener("click", function () {
      scroll.scrollBy({
        top: Math.max(160, scroll.clientHeight * 0.7),
        behavior: reduced.matches ? "auto" : "smooth"
      });
    });
    panel.appendChild(more);
    function update() {
      var foot = panel.children[1];
      if (foot) {
        panel.style.setProperty("--kpn-menu-foot", foot.offsetHeight + "px");
      }
      var scrollable = scroll.scrollHeight > scroll.clientHeight + 4;
      var atEnd = scroll.scrollTop + scroll.clientHeight >=
        scroll.scrollHeight - 4;
      panel.classList.toggle("is-scrollable", scrollable);
      panel.classList.toggle("is-at-end", atEnd);
    }
    scroll.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    panel.addEventListener("click", function () {
      requestAnimationFrame(update);
      setTimeout(update, 220);
    });
    if (window.MutationObserver) {
      new MutationObserver(function () {
        requestAnimationFrame(update);
      }).observe(panel, {
        attributes: true, attributeFilter: ["style", "class"], subtree: true
      });
    }
    update();
  }


  /* ── §53 glass dropdowns (every <select>, site-wide) ───────
     Progressive enhancement: the native select stays in the DOM
     as the real form control (same name/value/validation, all
     existing change handlers and dependent-option scripts keep
     working); a glass pill trigger + glass listbox panel replace
     only the rendering, so no old native sheet ever shows. If
     this script fails, the native select remains visible and
     usable as a styled glass pill. */
  var glassSelects = [];
  var glassSelectSeq = 0;
  var openGlassSelect = null;

  function glassSelectLabel(select) {
    var opt = select.options[select.selectedIndex];
    return opt ? opt.textContent.trim() : "";
  }

  function syncGlassSelect(entry) {
    var select = entry.select;
    entry.label.textContent = glassSelectLabel(select);
    entry.trigger.disabled = select.disabled;
    entry.wrap.classList.toggle("is-disabled", select.disabled);
    entry.trigger.setAttribute("aria-required",
      String(!!select.required));
    if (select.value) {
      entry.wrap.classList.remove("is-invalid");
      entry.trigger.removeAttribute("aria-invalid");
    }
    if (entry.open) buildGlassOptions(entry);
  }

  function buildGlassOptions(entry) {
    var select = entry.select;
    entry.panel.textContent = "";
    entry.optionEls = [];
    function addOption(opt, groupLabel) {
      var el = document.createElement("div");
      el.className = "lg-select-option";
      el.id = entry.panelId + "-opt-" + entry.optionEls.length;
      el.setAttribute("role", "option");
      el.setAttribute("aria-selected",
        String(opt.selected));
      if (opt.disabled) el.setAttribute("aria-disabled", "true");
      el.classList.toggle("is-selected", opt.selected);
      el.classList.toggle("is-disabled", opt.disabled);
      var text = document.createElement("span");
      text.className = "lg-select-option-text";
      text.textContent = opt.textContent.trim();
      el.appendChild(text);
      var check = document.createElement("span");
      check.className = "lg-select-check";
      check.setAttribute("aria-hidden", "true");
      check.textContent = "✓";
      el.appendChild(check);
      el._option = opt;
      el.addEventListener("pointerenter", function () {
        if (!opt.disabled) setGlassActive(entry, el, false);
      });
      el.addEventListener("click", function () {
        if (!opt.disabled) chooseGlassOption(entry, opt);
      });
      entry.panel.appendChild(el);
      entry.optionEls.push(el);
    }
    Array.prototype.forEach.call(select.children, function (child) {
      if (child.tagName === "OPTGROUP") {
        var head = document.createElement("div");
        head.className = "lg-select-group";
        head.textContent = child.label;
        entry.panel.appendChild(head);
        Array.prototype.forEach.call(child.children, function (opt) {
          if (opt.tagName === "OPTION") addOption(opt, child.label);
        });
      } else if (child.tagName === "OPTION") {
        addOption(child, null);
      }
    });
    if (!entry.optionEls.length) {
      var empty = document.createElement("div");
      empty.className = "lg-select-option is-disabled";
      empty.textContent = "No options";
      entry.panel.appendChild(empty);
    }
  }

  function setGlassActive(entry, el, scroll) {
    entry.optionEls.forEach(function (o) {
      o.classList.toggle("is-active", o === el);
    });
    entry.activeEl = el;
    if (el) {
      entry.trigger.setAttribute("aria-activedescendant", el.id);
      if (scroll !== false) {
        el.scrollIntoView({ block: "nearest" });
      }
    } else {
      entry.trigger.removeAttribute("aria-activedescendant");
    }
  }

  function positionGlassPanel(entry) {
    var r = entry.trigger.getBoundingClientRect();
    var panel = entry.panel;
    var vw = document.documentElement.clientWidth;
    var vh = window.innerHeight;
    var width = Math.max(r.width, 190);
    width = Math.min(width, vw - 24);
    panel.style.width = width + "px";
    var left = Math.min(Math.max(12, r.left), vw - width - 12);
    panel.style.left = left + "px";
    var below = vh - r.bottom - 16;
    var above = r.top - 16;
    var flip = below < 220 && above > below;
    var maxH = Math.max(160, Math.min(360, flip ? above : below));
    panel.style.maxHeight = maxH + "px";
    if (flip) {
      panel.style.top = "auto";
      panel.style.bottom = (vh - r.top + 8) + "px";
      panel.classList.add("is-flipped");
    } else {
      panel.style.bottom = "auto";
      panel.style.top = (r.bottom + 8) + "px";
      panel.classList.remove("is-flipped");
    }
  }

  function closeGlassSelect(entry, refocus) {
    if (!entry || !entry.open) return;
    entry.open = false;
    entry.panel.hidden = true;
    entry.wrap.classList.remove("is-open");
    entry.trigger.setAttribute("aria-expanded", "false");
    entry.trigger.removeAttribute("aria-activedescendant");
    if (openGlassSelect === entry) openGlassSelect = null;
    if (refocus) entry.trigger.focus();
  }

  function openGlassSelectPanel(entry) {
    if (entry.select.disabled) return;
    if (openGlassSelect && openGlassSelect !== entry) {
      closeGlassSelect(openGlassSelect, false);
    }
    syncGlassSelect(entry);
    buildGlassOptions(entry);
    entry.open = true;
    openGlassSelect = entry;
    entry.panel.hidden = false;
    entry.wrap.classList.add("is-open");
    entry.trigger.setAttribute("aria-expanded", "true");
    positionGlassPanel(entry);
    var selected = entry.optionEls.filter(function (el) {
      return el._option.selected && !el._option.disabled;
    })[0] || entry.optionEls.filter(function (el) {
      return !el._option.disabled;
    })[0];
    setGlassActive(entry, selected || null, true);
    /* Re-position once fonts/layout settle. */
    requestAnimationFrame(function () {
      if (entry.open) positionGlassPanel(entry);
    });
  }

  function chooseGlassOption(entry, opt) {
    var select = entry.select;
    var changed = select.value !== opt.value;
    select.value = opt.value;
    closeGlassSelect(entry, true);
    syncGlassSelect(entry);
    if (changed) {
      select.dispatchEvent(new Event("input", { bubbles: true }));
      select.dispatchEvent(new Event("change", { bubbles: true }));
    }
    /* Dependent scripts may rewrite other selects' options or
       values inside their change handlers; resync every trigger
       after they have run. */
    setTimeout(syncAllGlassSelects, 0);
    setTimeout(syncAllGlassSelects, 350);
  }

  function syncAllGlassSelects() {
    glassSelects.forEach(syncGlassSelect);
  }

  function moveGlassActive(entry, delta) {
    var enabled = entry.optionEls.filter(function (el) {
      return !el._option.disabled;
    });
    if (!enabled.length) return;
    var idx = enabled.indexOf(entry.activeEl);
    idx = idx < 0 ? 0 :
      Math.min(enabled.length - 1, Math.max(0, idx + delta));
    setGlassActive(entry, enabled[idx], true);
  }

  function enhanceGlassSelect(select) {
    if (select.dataset.lgEnhanced || select.multiple) return;
    select.dataset.lgEnhanced = "1";
    glassSelectSeq += 1;
    var panelId = "lg-select-panel-" + glassSelectSeq;

    var wrap = document.createElement("span");
    wrap.className = "lg-select-wrap";
    var computed = window.getComputedStyle(select);
    var parentDisplay = select.parentNode ?
      window.getComputedStyle(select.parentNode).display : "";
    var inFlexRow = parentDisplay === "flex" ||
      parentDisplay === "inline-flex";
    if (!inFlexRow && (computed.display === "block" ||
        select.classList.contains("w-full"))) {
      wrap.classList.add("lg-select-wrap--block");
    }
    select.parentNode.insertBefore(wrap, select);
    wrap.appendChild(select);

    var trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = select.className + " lg-select-trigger";
    trigger.setAttribute("aria-haspopup", "listbox");
    trigger.setAttribute("aria-expanded", "false");
    trigger.setAttribute("aria-controls", panelId);
    var ariaLabel = select.getAttribute("aria-label");
    if (ariaLabel) trigger.setAttribute("aria-label", ariaLabel);
    var label = document.createElement("span");
    label.className = "lg-select-label";
    var chev = document.createElement("span");
    chev.className = "lg-select-chev";
    chev.setAttribute("aria-hidden", "true");
    chev.textContent = "⌄";
    trigger.appendChild(label);
    trigger.appendChild(chev);
    wrap.appendChild(trigger);

    var panel = document.createElement("div");
    panel.className = "lg-select-panel lg-glass-panel";
    panel.id = panelId;
    panel.setAttribute("role", "listbox");
    if (ariaLabel) panel.setAttribute("aria-label", ariaLabel);
    panel.hidden = true;
    document.body.appendChild(panel);

    select.classList.add("lg-select-native");
    select.setAttribute("tabindex", "-1");
    select.setAttribute("aria-hidden", "true");

    var entry = {
      select: select, wrap: wrap, trigger: trigger, label: label,
      panel: panel, panelId: panelId, optionEls: [],
      activeEl: null, open: false
    };
    glassSelects.push(entry);

    trigger.addEventListener("click", function () {
      if (entry.open) closeGlassSelect(entry, false);
      else openGlassSelectPanel(entry);
    });
    trigger.addEventListener("keydown", function (e) {
      if (!entry.open) {
        if (e.key === "ArrowDown" || e.key === "ArrowUp" ||
            e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          openGlassSelectPanel(entry);
        }
        return;
      }
      if (e.key === "ArrowDown") {
        e.preventDefault(); moveGlassActive(entry, 1);
      } else if (e.key === "ArrowUp") {
        e.preventDefault(); moveGlassActive(entry, -1);
      } else if (e.key === "Home") {
        e.preventDefault(); moveGlassActive(entry, -Infinity);
      } else if (e.key === "End") {
        e.preventDefault(); moveGlassActive(entry, Infinity);
      } else if (e.key === "PageDown") {
        e.preventDefault(); moveGlassActive(entry, 10);
      } else if (e.key === "PageUp") {
        e.preventDefault(); moveGlassActive(entry, -10);
      } else if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        if (entry.activeEl) chooseGlassOption(entry, entry.activeEl._option);
      } else if (e.key === "Escape") {
        e.preventDefault(); closeGlassSelect(entry, true);
      } else if (e.key === "Tab") {
        closeGlassSelect(entry, false);
      } else if (e.key.length === 1) {
        var now = Date.now();
        if (now - (entry.typeAt || 0) > 700) entry.typeBuf = "";
        entry.typeAt = now;
        entry.typeBuf = (entry.typeBuf || "") + e.key.toLowerCase();
        var match = entry.optionEls.filter(function (el) {
          return !el._option.disabled &&
            el._option.textContent.trim().toLowerCase()
              .indexOf(entry.typeBuf) === 0;
        })[0];
        if (match) setGlassActive(entry, match, true);
      }
    });
    select.addEventListener("change", function () {
      syncGlassSelect(entry);
      setTimeout(syncAllGlassSelects, 0);
    });
    select.addEventListener("focus", function () {
      if (document.activeElement === select) trigger.focus();
    });
    /* Required validation stays visible: instead of a browser
       bubble anchored to the hidden native control, mark the
       glass trigger and open its panel. */
    select.addEventListener("invalid", function (e) {
      e.preventDefault();
      wrap.classList.add("is-invalid");
      trigger.setAttribute("aria-invalid", "true");
      if (!openGlassSelect) {
        trigger.scrollIntoView({ block: "center" });
        trigger.focus();
        openGlassSelectPanel(entry);
      }
    });
    if (window.MutationObserver) {
      new MutationObserver(function () {
        syncGlassSelect(entry);
      }).observe(select, {
        childList: true, subtree: true,
        attributes: true,
        attributeFilter: ["disabled", "required", "class"]
      });
    }
    syncGlassSelect(entry);
  }

  function bindGlassSelects() {
    document.querySelectorAll("select").forEach(enhanceGlassSelect);
    document.addEventListener("pointerdown", function (e) {
      if (openGlassSelect &&
          !openGlassSelect.panel.contains(e.target) &&
          !openGlassSelect.wrap.contains(e.target)) {
        closeGlassSelect(openGlassSelect, false);
      }
    }, true);
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && openGlassSelect) {
        closeGlassSelect(openGlassSelect, true);
      }
    });
    window.addEventListener("resize", function () {
      if (openGlassSelect) positionGlassPanel(openGlassSelect);
    });
    window.addEventListener("scroll", function () {
      if (openGlassSelect) positionGlassPanel(openGlassSelect);
    }, { passive: true, capture: true });
    /* Selects added later (Alpine x-if, injected fragments). */
    if (window.MutationObserver) {
      new MutationObserver(function (mutations) {
        mutations.forEach(function (m) {
          m.addedNodes.forEach(function (node) {
            if (node.nodeType !== 1) return;
            if (node.tagName === "SELECT") enhanceGlassSelect(node);
            if (node.querySelectorAll) {
              node.querySelectorAll("select")
                .forEach(enhanceGlassSelect);
            }
          });
        });
      }).observe(document.body, { childList: true, subtree: true });
    }
  
  window.KPNGlass = window.KPNGlass || {};
    window.KPNGlass.refreshSelects = function () {
      document.querySelectorAll("select").forEach(enhanceGlassSelect);
      syncAllGlassSelects();
    };
  }

  function init() {
    bindMotionToggle();
    bindGlassSelects();
    bindMobileMenu();
    document.querySelectorAll(".lg-nav, [data-lg-lens]").forEach(bindLens);
    document.querySelectorAll("[data-lg-search]").forEach(bindSearch);
    bindAccordions();
    bindDialogs();
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
