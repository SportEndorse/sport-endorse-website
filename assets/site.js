/* Sport Endorse - progressive enhancement layer.
   Everything meaningful is server-rendered in the HTML (AEO requirement).
   This script only: (1) picks a region variant, (2) swaps UI strings for
   non-English visitors, (3) runs the mobile menu. */

(function () {
  "use strict";

  /* ---------- safe storage (falls back to memory) ---------- */
  var mem = {};
  var store = {
    get: function (k) { try { return localStorage.getItem(k) || mem[k] || null; } catch (e) { return mem[k] || null; } },
    set: function (k, v) { try { localStorage.setItem(k, v); } catch (e) {} mem[k] = v; }
  };

  function readCookie(name) {
    var m = (document.cookie || "").match(new RegExp("(?:^|;\\s*)" + name + "=([^;]+)"));
    return m ? decodeURIComponent(m[1]) : null;
  }

  /* ---------- REGION (geotargeting) ----------
     Regions: us, uk, ie, eu, it, de, nl, za, row (it = Italy, de = DACH German-speaking, nl = Dutch-speaking NL/Flanders; all three use EU pricing).
     First visit: infer from browser locale + timezone. Always user-overridable.
     For true server-side geotargeting use the CDN header (see README):
     Cloudflare adds CF-IPCountry; map it to one of these codes at the edge. */
  var REGIONS = ["us", "uk", "ie", "eu", "it", "de", "nl", "za", "row"];

  /* Regional English editions (/us/ /uk/ /ie/ /za/): the region is fixed by
     the URL and already resolved in the HTML at build time. */
  var EDITION = document.documentElement.getAttribute("data-edition");
  var ED = window.SE_ED || { regions: ["us", "uk", "ie", "za"],
    slugs: ["index.html", "brands.html", "athletes.html", "subscription.html", "sports-agencies.html"] };

  function pageLang() { return (document.documentElement.lang || "en").slice(0, 2).toLowerCase(); }

  // Navigation targets are root-absolute, so they work whether a page is
  // reached as /uk, /uk/, /uk/brands or /uk/brands.html.
  function upToRoot() { return "/"; }

  // Navigate to the canonical (clean) form of a root-absolute path:
  // /es/brands.html -> /es/brands, /uk/index.html -> /uk, /index.html -> /
  function go(path) {
    var p = path.replace(/\.html$/, "").replace(/\/index$/, "").replace(/\/$/, "");
    location.href = p || "/";
  }

  function detectRegion() {
    if (EDITION) return document.documentElement.getAttribute("data-region") || EDITION;
    var saved = store.get("se-region");
    if (saved && REGIONS.indexOf(saved) > -1) return saved;  // explicit choice (future)
    var ip = readCookie("se-geo");  // set at the edge by Vercel middleware (true IP)
    if (ip && REGIONS.indexOf(ip) > -1) return ip;
    var loc = (navigator.language || "").toLowerCase();
    var tz = "";
    try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch (e) {}
    if (/-us$/.test(loc) || /^america\//.test(tz) && !/argentina|sao_paulo|bogota|lima|mexico/.test(tz.toLowerCase())) return "us";
    if (/-ie$/.test(loc) || tz === "Europe/Dublin") return "ie";
    if (/-gb$/.test(loc) || tz === "Europe/London") return "uk";
    if (/-za$/.test(loc) || tz === "Africa/Johannesburg") return "za";
    if (/^it\b/.test(loc) || /-it$/.test(loc) || tz === "Europe/Rome") return "it";
    // DACH: German locale anywhere, or a DE/AT timezone. Europe/Zurich only counts with a German locale
    // (French/Italian-speaking Swiss fall through to "eu").
    if (/^de\b/.test(loc) || tz === "Europe/Berlin" || tz === "Europe/Vienna" || tz === "Europe/Busingen") return "de";
    // Dutch-speaking: Dutch locale anywhere, or a Netherlands timezone. Europe/Brussels only counts with a
    // Dutch locale (French-speaking Belgians fall through to "eu").
    if (/^nl\b/.test(loc) || tz === "Europe/Amsterdam") return "nl";
    if (/^(de|fr|es|it|nl|pt|pl|sv|da|fi)\b/.test(loc) || /^europe\//.test(tz)) return "eu";
    return "row";
  }

  function applyRegion(region) {
    document.documentElement.setAttribute("data-region", region);
    // Show only matching geo blocks; blocks may list several regions: data-geo="uk ie"
    var blocks = document.querySelectorAll("[data-geo]");
    for (var i = 0; i < blocks.length; i++) {
      var regions = blocks[i].getAttribute("data-geo").split(/\s+/);
      blocks[i].classList.toggle("geo-on", regions.indexOf(region) > -1);
    }
    // Currency symbol swap
    var cur = { us: "$", uk: "£", ie: "€", eu: "€", it: "€", de: "€", nl: "€", za: "€", row: "€" }[region];
    var curEls = document.querySelectorAll("[data-currency]");
    for (var j = 0; j < curEls.length; j++) curEls[j].textContent = cur;
    // Sync pickers
    var pickers = document.querySelectorAll("select[data-region-picker]");
    for (var k = 0; k < pickers.length; k++) pickers[k].value = region;
  }

  /* ---------- LANGUAGE (UI chrome only - full localized pages ship as
     /es/, /de/, /fr/, /it/ static builds with hreflang; see README) ---------- */
  var I18N = {
    es: { "nav.brands": "Para marcas", "nav.talent": "Para atletas", "nav.agencies": "Para agencias", "nav.athletes": "Perfiles", "nav.blog": "Blog", "nav.pricing": "Precios", "nav.compare": "Comparar", "nav.stories": "Casos de éxito", "cta.demo": "Reservar demo", "cta.signup": "Registrarse", "cta.explore": "Explorar atletas", "hero.note": "Plataforma de marketing de atletas y patrocinio deportivo - más de 12.000 atletas de élite verificados." },
    de: { "nav.brands": "Für Marken", "nav.talent": "Für Athleten", "nav.agencies": "Für Agenturen", "nav.athletes": "Profile", "nav.blog": "Blog", "nav.pricing": "Preise", "nav.compare": "Vergleich", "nav.stories": "Erfolgsgeschichten", "cta.demo": "Demo buchen", "cta.signup": "Registrieren", "cta.explore": "Athleten entdecken", "hero.note": "Plattform für Athletenmarketing und Sportsponsoring - über 12.000 verifizierte Spitzenathleten." },
    fr: { "nav.brands": "Pour les marques", "nav.talent": "Pour les athlètes", "nav.agencies": "Pour les agences", "nav.athletes": "Profils", "nav.blog": "Blog", "nav.pricing": "Tarifs", "nav.compare": "Comparer", "nav.stories": "Études de cas", "cta.demo": "Réserver une démo", "cta.signup": "S'inscrire", "cta.explore": "Découvrir les athlètes", "hero.note": "Plateforme de marketing d'athlètes et de sponsoring sportif - plus de 12 000 athlètes d'élite vérifiés." },
    it: { "nav.brands": "Per i brand", "nav.talent": "Per gli atleti", "nav.agencies": "Per le agenzie", "nav.athletes": "Profili", "nav.blog": "Blog", "nav.pricing": "Prezzi", "nav.compare": "Confronta", "nav.stories": "Casi di successo", "cta.demo": "Prenota una demo", "cta.signup": "Registrati", "cta.explore": "Scopri gli atleti", "hero.note": "Piattaforma di athlete marketing e sponsorizzazioni sportive - oltre 12.000 atleti d'élite verificati." }
  };

  function applyLang(lang) {
    var dict = I18N[lang];
    var els = document.querySelectorAll("[data-i18n]");
    for (var i = 0; i < els.length; i++) {
      var key = els[i].getAttribute("data-i18n");
      if (!dict) { // english: restore original
        if (els[i].hasAttribute("data-i18n-en")) els[i].textContent = els[i].getAttribute("data-i18n-en");
      } else if (dict[key]) {
        if (!els[i].hasAttribute("data-i18n-en")) els[i].setAttribute("data-i18n-en", els[i].textContent);
        els[i].textContent = dict[key];
      }
    }
    var pickers = document.querySelectorAll("select[data-lang-picker]");
    for (var k = 0; k < pickers.length; k++) pickers[k].value = lang;
  }

  /* Pages that exist as full native builds in /es/ /fr/ /de/ /it/.
     Picking a language on these pages NAVIGATES to the translated page;
     other pages fall back to the small dictionary swap above. */
  var LOCALIZED = ["index.html", "brands.html", "talent.html", "athletes.html",
                   "subscription.html", "about.html", "faqs.html"];

  var FOLDERS = ["es", "fr", "de", "it", "nl", "us", "uk", "ie", "za"];
  function pageSlug() {
    // Handles clean URLs (/brands, /uk/brands) as well as /brands.html
    var seg = location.pathname.split("/").pop() || "";
    if (!seg || FOLDERS.indexOf(seg) > -1) return "index.html";
    return seg.indexOf(".html") > -1 ? seg : seg + ".html";
  }

  function switchLang(target) {
    var slug = pageSlug();
    var up = upToRoot();
    // Regional English edition picked (us/uk/ie/za)
    if (ED.regions.indexOf(target) > -1) {
      store.set("se-lang", "en");
      store.set("se-region", target);
      if (target === EDITION) return;
      var parts = location.pathname.replace(/^\/+/, "").split("/");
      // a site-root page, or a page directly inside a language/edition folder
      var topLevel = parts.length <= 1 || (parts.length === 2 && FOLDERS.indexOf(parts[0]) > -1);
      var inEnglish = pageLang() === "en";
      if (topLevel && ED.slugs.indexOf(slug) > -1) {
        go(up + target + "/" + slug);      // page has a regional edition
      } else if (EDITION || !inEnglish) {
        go(up + (topLevel ? slug : ""));   // leave the folder for English
      } else {
        applyRegion(target);                           // no edition: re-show this page for the region
      }
      return;
    }
    store.set("se-lang", target);
    var current = pageLang();
    if (target === "en" && EDITION) {          // edition -> global English
      store.set("se-region", "");
      go(up + slug);
      return;
    }
    if (target === current) return;
    var avail = (window.SE_LOC && window.SE_LOC[slug]) || [];
    var hasTarget = target === "en" || avail.indexOf(target) > -1;
    if (LOCALIZED.indexOf(slug) > -1 || avail.length) {
      if (hasTarget) {
        go(up + (target === "en" ? "" : target + "/") + slug);
      } else {
        // page not translated into the target language: go to that language's
        // homepage rather than a dead end
        go(up + (target === "en" ? "" : target + "/"));
      }
      return;
    }
    // Fully English-only page (e.g. blog): light chrome translation only.
    applyLang(target);
  }

  /* ---------- overview video: click-to-play facade ---------- */
  function initVideo() {
    var btn = document.querySelector(".vplay[data-video-id]");
    if (!btn) return;
    btn.addEventListener("click", function () {
      var id = btn.getAttribute("data-video-id");
      var shell = btn.closest(".video-shell");
      if (!id || !shell) return;
      var f = document.createElement("iframe");
      f.src = "https://www.youtube-nocookie.com/embed/" + id + "?autoplay=1&rel=0";
      f.title = "Sport Endorse overview video";
      f.allow = "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture";
      f.setAttribute("allowfullscreen", "");
      shell.innerHTML = "";
      shell.appendChild(f);
    });
  }

  /* ---------- pricing plan builder ---------- */
  function initPlanBuilders() {
    var blocks = document.querySelectorAll("[data-planbuilder]");
    function fmt(n) { return n.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ","); }
    for (var b = 0; b < blocks.length; b++) (function (blk) {
      var billing = "annual";
      var cards = blk.querySelectorAll("[data-market]");
      var tAdd = blk.getAttribute("data-t-add"), tAdded = blk.getAttribute("data-t-added");
      var tOr = blk.getAttribute("data-t-or"), tYr = blk.getAttribute("data-t-yr"), tQtr = blk.getAttribute("data-t-qtr");

      function render() {
        var total = 0, names = [], keys = [], cur = "";
        for (var i = 0; i < cards.length; i++) {
          var c = cards[i];
          cur = c.getAttribute("data-cur");
          var price = parseInt(c.getAttribute("data-" + billing), 10);
          var alt = parseInt(c.getAttribute("data-" + (billing === "annual" ? "quarterly" : "annual")), 10);
          var elP = c.querySelector("[data-mprice]"), elPer = c.querySelector("[data-mper]"),
              elAlt = c.querySelector("[data-malt]"), elAdd = c.querySelector("[data-madd]");
          if (elP) elP.textContent = cur + fmt(price);
          if (elPer) elPer.textContent = billing === "annual" ? tYr : tQtr;
          if (elAlt) elAlt.textContent = tOr + " " + cur + fmt(alt) + (billing === "annual" ? tQtr : tYr);
          var on = c.classList.contains("sel");
          if (elAdd) elAdd.textContent = on ? tAdded : tAdd;
          if (on) { total += price; names.push(c.querySelector("h3").textContent); keys.push(c.getAttribute("data-market")); }
        }
        var sum = blk.querySelector("[data-msummary]");
        if (!sum) return;
        sum.hidden = keys.length === 0;
        if (keys.length) {
          sum.querySelector("[data-msel]").textContent = names.join(" + ");
          sum.querySelector("[data-mtotal]").textContent = cur + fmt(total) + (billing === "annual" ? tYr : tQtr);
          var start = sum.querySelector("[data-mstart]");
          if (start) {
            var base = start.href.split("?")[0];
            start.href = base + "?billing=" + billing + "&markets=" + keys.join(",");
          }
        }
      }

      blk.addEventListener("click", function (e) {
        var bp = e.target.closest("[data-bill]");
        if (bp) {
          var ps = blk.querySelectorAll("[data-bill]");
          for (var i = 0; i < ps.length; i++) ps[i].classList.remove("on");
          bp.classList.add("on");
          billing = bp.getAttribute("data-bill");
          render();
          return;
        }
        var add = e.target.closest("[data-madd]");
        if (add) { add.closest("[data-market]").classList.toggle("sel"); render(); }
      });

      render();
    })(blocks[b]);
  }

  /* ---------- case-study directory: filters + search ---------- */
  function initStoryFilters() {
    var bar = document.querySelector("[data-storyfilters]");
    if (!bar) return;
    var cards = document.querySelectorAll("[data-story]");
    var state = { industry: "", ctype: "", region: "", q: "" };

    function apply() {
      var shown = 0;
      for (var i = 0; i < cards.length; i++) {
        var c = cards[i];
        var ok = (!state.industry || c.getAttribute("data-industry") === state.industry)
              && (!state.ctype || c.getAttribute("data-ctype") === state.ctype)
              && (!state.region || c.getAttribute("data-region") === state.region)
              && (!state.q || (c.getAttribute("data-search") || "").indexOf(state.q) > -1);
        c.classList.toggle("hidden", !ok);
        if (ok) shown++;
      }
      var count = document.querySelector("[data-fcount]");
      if (count) count.textContent = "Showing " + shown + " of " + cards.length + " campaigns";
      var empty = document.querySelector("[data-fempty]");
      if (empty) empty.hidden = shown !== 0;
    }

    bar.addEventListener("click", function (e) {
      var pill = e.target.closest(".fpill");
      if (!pill) return;
      var group = pill.closest("[data-fgroup]");
      var key = group.getAttribute("data-fgroup");
      var pills = group.querySelectorAll(".fpill");
      for (var i = 0; i < pills.length; i++) pills[i].classList.remove("on");
      pill.classList.add("on");
      state[key] = pill.getAttribute("data-f") || "";
      apply();
    });

    var search = bar.querySelector("[data-fsearch]");
    if (search) search.addEventListener("input", function () {
      state.q = search.value.trim().toLowerCase();
      apply();
    });

    apply();
  }

  /* ---------- gentle language suggestion banner ----------
     If the visitor's browser prefers a language we ship (and it isn't the
     current page's language), offer a one-tap switch. Never auto-redirects;
     dismissible and remembered. */
  function langSuggest() {
    var SUP = { es: 1, fr: 1, de: 1, it: 1, nl: 1 };
    var SENT = {
      es: "Esta p\u00e1gina tambi\u00e9n est\u00e1 disponible en espa\u00f1ol.",
      fr: "Cette page est aussi disponible en fran\u00e7ais.",
      de: "Diese Seite ist auch auf Deutsch verf\u00fcgbar.",
      it: "Questa pagina \u00e8 disponibile anche in italiano.",
      nl: "Deze pagina is ook beschikbaar in het Nederlands.",
      en: "This page is also available in English."
    };
    var ACT = { es: "Ver en espa\u00f1ol", fr: "Voir en fran\u00e7ais", de: "Auf Deutsch ansehen",
                it: "Vedi in italiano", nl: "Bekijk in het Nederlands", en: "View in English" };
    var DIS = { es: "Cerrar", fr: "Fermer", de: "Schlie\u00dfen", it: "Chiudi", nl: "Sluiten", en: "Dismiss" };
    try { if (localStorage.getItem("se-lang-suggest") === "off") return; } catch (e) {}
    if (store.get("se-lang")) return;                 // user already chose a language
    var cur = pageLang();
    var langs = navigator.languages || [navigator.language || ""];
    var pref = null;
    for (var i = 0; i < langs.length; i++) {
      var two = (langs[i] || "").slice(0, 2).toLowerCase();
      if (two === "en" || SUP[two]) { pref = two; break; }   // first language we support
    }
    if (!pref || pref === cur) return;                 // none, or already on it
    var slug = pageSlug();
    var avail = (window.SE_LOC && window.SE_LOC[slug]) || [];
    if (!(pref === "en" || LOCALIZED.indexOf(slug) > -1 || avail.indexOf(pref) > -1)) return;

    var bar = document.createElement("div");
    bar.className = "langbar";
    bar.setAttribute("role", "region");
    bar.setAttribute("aria-label", "Language");
    var span = document.createElement("span");
    span.textContent = SENT[pref] || SENT.en;
    var go = document.createElement("button");
    go.className = "langbar-go"; go.type = "button";
    go.textContent = ACT[pref] || ACT.en;
    var x = document.createElement("button");
    x.className = "langbar-x"; x.type = "button";
    x.setAttribute("aria-label", DIS[pref] || "Dismiss");
    x.innerHTML = "&#10005;";
    go.addEventListener("click", function () { switchLang(pref); });
    x.addEventListener("click", function () {
      try { localStorage.setItem("se-lang-suggest", "off"); } catch (e) {}
      if (bar.parentNode) bar.parentNode.removeChild(bar);
    });
    bar.appendChild(span); bar.appendChild(go); bar.appendChild(x);
    document.body.appendChild(bar);
  }

  /* ---------- regional edition suggestion ----------
     On a global English page that also exists as a regional edition, offer
     the visitor's edition (from the edge geo cookie / browser hints). Never
     auto-redirects - Google and people both keep the URL they asked for. */
  function editionSuggest(region) {
    if (EDITION || pageLang() !== "en") return;
    if (ED.regions.indexOf(region) < 0) return;
    if (ED.slugs.indexOf(pageSlug()) < 0) return;
    if (store.get("se-region")) return;                       // explicit choice already made
    try { if (localStorage.getItem("se-ed-suggest") === "off") return; } catch (e) {}
    if (document.querySelector(".langbar")) return;           // don't stack banners
    var NAME = { us: "the USA", uk: "the UK", ie: "Ireland", za: "South Africa" };
    var bar = document.createElement("div");
    bar.className = "langbar";
    bar.setAttribute("role", "region");
    bar.setAttribute("aria-label", "Regional site");
    var span = document.createElement("span");
    span.textContent = "Visiting from " + NAME[region] + "? See athletes, campaigns and pricing for your market.";
    var go = document.createElement("button");
    go.className = "langbar-go"; go.type = "button";
    go.textContent = "View the " + region.toUpperCase() + " site";
    var x = document.createElement("button");
    x.className = "langbar-x"; x.type = "button";
    x.setAttribute("aria-label", "Dismiss");
    x.innerHTML = "&#10005;";
    go.addEventListener("click", function () { switchLang(region); });
    x.addEventListener("click", function () {
      try { localStorage.setItem("se-ed-suggest", "off"); } catch (e) {}
      if (bar.parentNode) bar.parentNode.removeChild(bar);
    });
    bar.appendChild(span); bar.appendChild(go); bar.appendChild(x);
    document.body.appendChild(bar);
  }

  /* ---------- boot ---------- */
  document.addEventListener("DOMContentLoaded", function () {
    var region = detectRegion();
    applyRegion(region);

    var lang = pageLang();
    var saved = store.get("se-lang");
    if (EDITION) {
      var ep = document.querySelectorAll("select[data-lang-picker]");
      for (var q = 0; q < ep.length; q++) ep[q].value = EDITION;
    } else if (lang === "en") {
      // On English pages the dictionary handles chrome strings if a
      // non-English preference is stored (native builds cover the rest).
      applyLang(saved && I18N[saved] ? saved : "en");
    } else {
      // Native locale page: content is already translated; just sync pickers.
      var pickers = document.querySelectorAll("select[data-lang-picker]");
      for (var k = 0; k < pickers.length; k++) pickers[k].value = lang;
    }

    langSuggest();
    editionSuggest(region);

    document.addEventListener("change", function (e) {
      if (e.target.matches("select[data-region-picker]")) {
        store.set("se-region", e.target.value);
        applyRegion(e.target.value);
      }
      if (e.target.matches("select[data-lang-picker]")) {
        switchLang(e.target.value);
      }
    });

    initVideo();
    initStoryFilters();
    initPlanBuilders();

    var toggle = document.querySelector(".menu-toggle");
    if (toggle) toggle.addEventListener("click", function () {
      var nav = document.querySelector(".nav");
      var open = nav.classList.toggle("open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
    });
  });
})();
