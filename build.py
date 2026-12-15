#!/usr/bin/env python3
"""Sport Endorse static site builder.
Every page ships as fully server-rendered HTML (no JS required to read content),
with JSON-LD schema, answer-first blocks, single H1, canonical + hreflang,
and geo/i18n handled as a progressive enhancement. Run: python3 build.py
"""
import os, json, html, datetime, re, posixpath

BASE = "https://www.sportendorse.com"
TODAY = datetime.date.today().isoformat()
COMPARE_REVIEWED = "30 Nov 2026"  # date the competitor comparison was last checked by hand

# ---- CMS content loading -----------------------------------------------------
# Decap CMS (/admin/) edits the JSON files in content/. Anything present there
# overrides the built-in defaults below; missing/invalid files fall back safely,
# so the site always builds. CI reruns build.py on every CMS save.
def _load_json(rel):
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), rel)
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            print(f"WARNING: {rel} could not be parsed ({e}) - using built-in defaults")
    return None

def _load_text(rel):
    """Read an HTML/text content fragment from content/. Used for long-form copy
    (e.g. legal pages) that belongs with the content, not inline in this file."""
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), rel)
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            return f.read()
    return None

_settings = _load_json("content/settings.json") or {}

# ---- Theme -------------------------------------------------------------------
# Default "midnight" = floodlit navy + kit gold. SE_THEME=brand builds the
# official Brand Bible version: 100% Cyan #0078C1, the five-colour palette,
# white-dominant layouts and Source Sans 3 (the closest open equivalent of
# Myriad Pro, which is Adobe-licensed and not freely embeddable on the web).
THEME = os.environ.get("SE_THEME", "midnight")
FONTS_HREF = ("https://fonts.googleapis.com/css2?family=Source+Sans+3:ital,wght@0,400;0,600;0,700;0,900;1,400&display=swap"
              if THEME == "brand" else
              "https://fonts.googleapis.com/css2?family=Archivo:ital,wdth,wght@0,62..125,400..900&family=Spline+Sans:wght@400;500;600&display=swap")

ACADEMY_URL = "https://academy.sportendorse.com"  # sister site (own Vercel project)
CAREERS_EMAIL = "careers@sportendorse.com"        # confirm before launch

# ---- Localisation ----------------------------------------------------------
# These slugs ship as full native-language builds at /es/ /fr/ /de/ /it/.
# Deep editorial pages (comparison, case studies, compliance guides) stay
# English-only until translated copy is signed off - standard hreflang practice.
LOCALES = ("es", "fr", "de", "it", "nl")
LOCALIZED_SLUGS = ("index.html", "brands.html", "talent.html", "athletes.html",
                   "subscription.html", "about.html", "faqs.html")

# Pages that are localized by text-swap (localize.py) rather than native
# templates. Availability per language is decided at build time by translation
# coverage, and recorded in LOC_AVAIL so hreflang, the sitemap and the language
# selector only ever point to pages that are actually translated.
TEXT_LOCALIZED_SLUGS = ("agencies.html", "sports-agencies.html", "marketing-agencies.html",
                        "universities.html", "careers.html", "strategic-partners.html",
                        "affiliates.html", "academy.html", "success-stories.html",
                        "healthcare-athlete-marketing.html", "compare-athlete-marketing-platforms.html",
                        "regulated-industries.html", "campaign-measurement.html",
                        "why-athlete-sourcing-is-broken.html", "brands-on-platform.html",
                        "demo.html", "demo-agency.html")
COVERAGE_MIN = 0.80  # a page is offered in a language only when >=80% translated

# slug -> set of language codes that have a built, adequately-translated version.
# The 7 native pages are always fully available; text-localized entries are
# filled in below once translation coverage is known.
LOC_AVAIL = {s: set(LOCALES) for s in LOCALIZED_SLUGS}
# Native-localized editorial pages available only in specific locales (nl Compare).
# NOTE: this list and the builders in locale_pages.py are coupled by hand - those
# are gated on t.get("cmp_h1") / t.get("ss_h1"), so adding those keys to another
# t_*.py would build a page that hreflang and the sitemap never learn about.
# Add the language here too whenever you add the keys there.
LOC_AVAIL["compare-athlete-marketing-platforms.html"] = {"nl"}
LOC_AVAIL["success-stories.html"] = {"nl"}

_TRAIL = " -–—×|:,;&/("

def seo_title(base, suffix="", limit=60):
    """Title of at most `limit` chars that ends on a whole word: base+suffix if it
    fits, else base alone, else base cut back to the last full word."""
    base = " ".join(str(base).split())
    if len(base + suffix) <= limit:
        return base + suffix
    if len(base) <= limit:
        return base
    cut = base[:limit + 1].rsplit(" ", 1)[0].rstrip(_TRAIL)
    return cut

def seo_desc(text, limit=155):
    """Meta description of at most `limit` chars ending on a full word -
    preferably at a sentence end."""
    text = " ".join(str(text).split())
    if len(text) <= limit:
        return text
    window = text[:limit]
    end = max(window.rfind(". "), window.rfind("! "), window.rfind("? "))
    if end >= 80:
        return window[:end + 1]
    return window[:limit - 1].rsplit(" ", 1)[0].rstrip(_TRAIL) + "…"

def canon(slug, lang="en"):
    # Clean (extension-less) canonical URLs, matching the old site's URL scheme
    # and the SEO master's New-URL column. Vercel cleanUrls serves x.html at /x
    # and 301-redirects /x.html -> /x, so these canonicals are authoritative.
    if slug == "index.html":
        p = ""
    elif slug.endswith("/index.html"):
        p = slug[:-len("/index.html")]     # blog/index.html -> blog
    elif slug.endswith(".html"):
        p = slug[:-5]                       # brands.html -> brands
    else:
        p = slug.rstrip("/")
    base = BASE if lang == "en" else f"{BASE}/{lang}"
    if not p:
        # vercel.json has trailingSlash:false, so /es/ 308-redirects to /es.
        # Canonicals and hreflang must name the URL that actually returns 200.
        return f"{BASE}/" if lang == "en" else base
    return f"{base}/{p}"

from geo_editions import EDITIONS, EDITION_SLUGS, resolve_geo, keep_links_in_edition

def edition_alternates(slug):
    """(hreflang, url) pairs for the regional English editions of a page."""
    if slug not in EDITION_SLUGS:
        return []
    return [(EDITIONS[cc][1], canon(slug, cc)) for cc in EDITIONS]

def hreflang_links(slug):
    langs = LOC_AVAIL.get(slug, ())
    out = [f'<link rel="alternate" hreflang="en" href="{canon(slug)}">']
    out += [f'<link rel="alternate" hreflang="{h}" href="{u}">' for h, u in edition_alternates(slug)]
    out += [f'<link rel="alternate" hreflang="{l}" href="{canon(slug, l)}">' for l in LOCALES if l in langs]
    out.append(f'<link rel="alternate" hreflang="x-default" href="{canon(slug)}">')
    return "\n".join(out)

# ---- Overview video ---------------------------------------------------------
# Paste the YouTube ID of the overview video here (e.g. "dQw4w9WgXcQ") and
# rerun build.py. Until then the site shows a styled "coming soon" video shell.
VIDEO_ID = ""
VIDEO_ID = _settings.get("video_id", VIDEO_ID)
# Per-device control (edited in the CMS under "Mobile display"): the overview
# video can be hidden on phones to keep mobile fast. Default: shown.
SHOW_VIDEO_MOBILE = _settings.get("show_video_on_mobile", True)

def video_section(t=None):
    """16:9 video block. With VIDEO_ID set: a fast click-to-play facade
    (thumbnail + play button, iframe injected only on click - no third-party
    JS on page load). Without it: the whole section is hidden."""
    if not VIDEO_ID:
        return ""   # TEMP: no overview video yet - section hidden until VIDEO_ID is set
    s = t or {"video_eyebrow": "Two-minute overview",
              "video_title": "See how the platform works",
              "video_sub": "How brands discover, contact and manage verified athletes on Sport Endorse.",
              "video_coming": "Overview video coming soon",
              "video_hint": "Drop your YouTube ID into <code>VIDEO_ID</code> in build.py and rerun - this shell becomes a click-to-play player."}
    if VIDEO_ID:
        inner = (f'<button class="vplay" data-video-id="{VIDEO_ID}" aria-label="Play the Sport Endorse overview video">'
                 f'<span class="vbtn"></span></button>'
                 f'<img src="https://i.ytimg.com/vi/{VIDEO_ID}/hqdefault.jpg" alt="{s["video_title"]}" loading="lazy">')
    else:
        inner = f'<div class="vempty"><span class="vbtn dim"></span><p><b>{s["video_coming"]}</b></p></div>'
    return (f'<section class="videosec{"" if SHOW_VIDEO_MOBILE else " hide-on-mobile"}"><div class="wrap">'
            f'<div class="section-head"><p class="eyebrow">{s["video_eyebrow"]}</p><h2>{s["video_title"]}</h2>'
            f'<p>{s["video_sub"]}</p></div>'
            f'<div class="video-shell">{inner}</div></div></section>')

def video_ld(lang="en"):
    if not VIDEO_ID:
        return []
    return [{"@context": "https://schema.org", "@type": "VideoObject",
             "name": "Sport Endorse platform overview",
             "description": "How brands discover, evaluate, contact and manage verified elite athletes on Sport Endorse.",
             "thumbnailUrl": f"https://i.ytimg.com/vi/{VIDEO_ID}/hqdefault.jpg",
             "uploadDate": TODAY, "inLanguage": lang,
             "embedUrl": f"https://www.youtube-nocookie.com/embed/{VIDEO_ID}",
             "publisher": {"@id": BASE + "/#organization"}}]

ENTITY = {
    "legal": "Sport Endorse Limited",
    "founded": "2016",
    "launched": "early 2021",
    "founders": ["Trevor Twamley", "Declan Bourke"],
    "athletes": "12,000+ verified elite athletes",
    "sports": "280+ sports",
    "countries": "120+ countries",
    "hq": "Dublin, Ireland",
    "us_office": "Indianapolis, USA",
}
ENTITY.update({k: v for k, v in (_load_json("content/entity.json") or {}).items() if v})

# ---- Brand logo wall (CMS-editable via content/settings.json) ----------------
LOGOS = [{"name": "Puma", "image": "images/logos/puma.svg"}, {"name": "WHOOP", "image": "images/logos/whoop.svg"}, {"name": "Kellogg's", "image": "images/logos/kelloggs.svg"}, {"name": "PwC", "image": "images/logos/pwc.svg"}, {"name": "Red Bull", "image": "images/logos/red-bull.svg"}, {"name": "Skechers", "image": "images/logos/skechers.svg"}, {"name": "Optimum Nutrition", "image": "images/logos/optimum-nutrition.svg"}, {"name": "Specsavers", "image": "images/logos/specsavers.svg"}, {"name": "Sports Direct", "image": "images/logos/sports-direct.svg"}, {"name": "Alpro", "image": "images/logos/alpro.svg"}, {"name": "ISDIN", "image": "images/logos/isdin.svg"}, {"name": "Pringles", "image": "images/logos/pringles.svg"}, {"name": "Grant Thornton", "image": "images/logos/grant-thornton.svg"}, {"name": "Active Iron", "image": "images/logos/active-iron.svg"}, {"name": "Uniphar (AYA)", "image": "images/logos/uniphar.svg"}, {"name": "Glanbia", "image": "images/logos/glanbia.svg"}, {"name": "Dalata Hotel Group", "image": "images/logos/dalata.svg"}, {"name": "Movember", "image": "images/logos/movember.svg"}, {"name": "Shokz", "image": "images/logos/shokz.svg"}, {"name": "Hard Rock Cafe", "image": "images/logos/hard-rock-cafe.svg"}, {"name": "SKINS", "image": "images/logos/skins.svg"}, {"name": "Uriage", "image": "images/logos/uriage.svg"}, {"name": "Lovable", "image": "images/logos/lovable.svg"}, {"name": "HoverAir", "image": "images/logos/hoverair.png"}]
if _settings.get("logos"):
    LOGOS = _settings["logos"]

def logos_wall(prefix=""):
    out = ""
    for l in LOGOS:
        name = html.escape(l.get("name", ""))
        if l.get("image"):
            # Root-relative: logos live at one fixed path, and this block is copied
            # verbatim into text-localized pages (/de/... etc.) where `prefix` is
            # never applied - a relative src would 404 there.
            src = "/" + l["image"].lstrip("/")
            sc = l.get("scale")
            st = f' style="transform:scale({sc})"' if sc else ""
            out += f'<span class="logoimg"><img src="{src}" alt="{name}" loading="lazy"{st}></span>'
        else:
            out += f"<span>{name}</span>"
    return f'<div class="logos">{out}</div>'

# --- Brand showcase (talent-facing: the calibre of brands on the platform) ---
# Brands below are drawn from the existing client/logo list; descriptions and
# markets are factual summaries. CONFIRM the list is accurate and cleared to
# display at this prominence before publishing; edit freely.
_LOGO_IMG = {l.get("name"): l.get("image") for l in LOGOS if l.get("image")}
_LOGO_SCALE = {l.get("name"): l.get("scale") for l in LOGOS if l.get("scale")}
BRANDS_SHOWCASE = [
  ("Puma", "Global sportswear and footwear", ["Global"]),
  ("WHOOP", "Wearable fitness and recovery tech", ["US", "UK", "Global"]),
  ("Red Bull", "Energy drinks and sports marketing", ["Global"]),
  ("Kellogg's", "Breakfast cereals and foods", ["Global"]),
  ("PwC", "Professional services - audit, tax, consulting", ["Global"]),
  ("Specsavers", "Optical and audiology retail", ["UK", "Ireland", "Europe"]),
  ("Optimum Nutrition", "Sports nutrition and supplements", ["Global"]),
  ("Grant Thornton", "Audit, tax and advisory services", ["Ireland", "UK", "Global"]),
  ("Active Iron", "Iron supplements and everyday health", ["Ireland", "UK", "US"]),
  ("Skechers", "Comfort footwear and apparel", ["Global"]),
  ("Glanbia", "Nutrition and performance brands", ["Ireland", "US", "Global"]),
  ("Dalata Hotel Group", "Hospitality - Clayton & Maldron hotels", ["Ireland", "UK"]),
]

def brand_card(name, desc, markets, prefix=""):
    img = _LOGO_IMG.get(name)
    _sc = _LOGO_SCALE.get(name)
    _st = f' style="transform:scale({_sc})"' if _sc else ""
    logo = (f'<span class="bshow-logo"><img src="/{img.lstrip('/')}" alt="{html.escape(name)}" loading="lazy"{_st}></span>'
            if img else f'<span class="bshow-name">{html.escape(name)}</span>')
    tags = "".join(f"<span>{html.escape(m)}</span>" for m in markets)
    return (f'<div class="card bshow-card">{logo}'
            f'<p class="bshow-desc">{html.escape(desc)}</p>'
            f'<div class="bshow-markets"><span class="eyebrow">Markets</span><span class="btags">{tags}</span></div></div>')

def brands_showcase_grid(items=None, prefix="", white=False):
    """`white=True` forces light cards, for placing the grid in a dark section."""
    cards = "".join(brand_card(n, d, m, prefix) for n, d, m in (items or BRANDS_SHOWCASE))
    cls = "grid g3 bshow-grid" + (" bshow-white" if white else "")
    return f'<div class="{cls}">{cards}</div>'

POSITIONING = ("Sport Endorse is an athlete marketing and sports sponsorship platform that helps "
"brands and businesses discover, evaluate, contact, and manage verified elite athletes for "
"measurable campaigns, brand ambassadorships, speaking engagements, and content partnerships. "
"Sports agencies and agents partner with Sport Endorse to find commercial deals for their athletes.")

ORG_LD = {
  "@context": "https://schema.org", "@type": "Organization", "@id": BASE + "/#organization",
  "name": "Sport Endorse", "legalName": "Sport Endorse Limited", "url": BASE,
  "logo": BASE + "/images/sportEndorseLogo-min.png",
  "foundingDate": "2016",
  "founders": [{"@type": "Person", "name": n} for n in ENTITY["founders"]],
  "description": POSITIONING,
  "address": {"@type": "PostalAddress", "addressLocality": "Dublin", "addressCountry": "IE"},
  "sameAs": [
    "https://www.linkedin.com/company/sportendorse/",
    "https://www.instagram.com/sport_endorse/",
    "https://www.facebook.com/SportEndorseLtd/",
    "https://www.tiktok.com/@sportendorse",
    "https://www.youtube.com/channel/UCwHt-_eNBHav6TSihoirZIA",
    "https://open.spotify.com/show/2c2mWOkxmUpeGyFI2dZgC5"
  ],
}

NAV = [
    ("brands.html", "For Brands", "nav.brands"),
    ("talent.html", "For Talent", "nav.talent"),
    ("agencies.html", "For Agencies", "nav.agencies"),
    ("subscription.html", "Pricing", "nav.pricing"),
    ("compare-athlete-marketing-platforms.html", "Compare", "nav.compare"),
    ("success-stories.html", "Success Stories", "nav.stories"),
]

# Language picker: English global + regional English editions, then other languages.
LANG_OPTIONS = ('<optgroup label="English"><option value="en">EN \u00b7 Global</option>'
                + "".join(f'<option value="{cc}">EN \u00b7 {cc.upper()}</option>' for cc in EDITIONS)
                + '</optgroup><optgroup label="Languages"><option value="es">ES</option><option value="de">DE</option>'
                '<option value="fr">FR</option><option value="it">IT</option><option value="nl">NL</option></optgroup>')

def header(active):
    items = "".join(
        f'<li><a href="{h}"{" aria-current=\"page\"" if h == active else ""} data-i18n="{key}">{label}</a></li>'
        for h, label, key in NAV)
    return f"""<header class="site"><div class="wrap nav">
  <a class="logo" href="index.html"><img src="images/logo/sport-endorse-white.png" alt="Sport Endorse" width="182" height="31"></a>
  <button class="menu-toggle" aria-expanded="false" aria-controls="mainnav">Menu</button>
  <ul id="mainnav">{items}</ul>
  <div class="push">
    <select class="chip" data-lang-picker aria-label="Choose language or region">
      {LANG_OPTIONS}
    </select>
    <a class="btn ghost sm" href="https://platform.sportendorse.com/login">Login</a>
    <a class="btn gold sm" href="demo.html" data-i18n="cta.demo">Book a Demo</a>
  </div>
</div></header>"""

import locale_pages as _lp_social   # SOCIAL_LINKS / SOCIAL_HTML live there so every footer shares one list
def footer():
    return f"""<footer class="site"><div class="wrap">
  <div class="cols">
    <div>
      <a class="logo" href="index.html">Sport <b>Endorse</b></a>
      <p class="tagline">Engaging Athletes. Empowering Brands.</p>
      <p class="entity" style="margin-top:14px">{ENTITY['legal']} was founded in {ENTITY['hq']} by {ENTITY['founders'][0]} and {ENTITY['founders'][1]}. The platform launched in {ENTITY['launched']} and today connects brands with {ENTITY['athletes']} across {ENTITY['sports']} in {ENTITY['countries']}.</p>
      <p class="entity" style="margin-top:10px">HQ office: Dublin, Ireland<br>US office: Indianapolis, Indiana<br>South Africa office: Hilton, KZN</p>
    </div>
    <div><h4>Platform</h4><ul>
      <li><a href="brands.html">For Brands</a></li><li><a href="athletes.html">Athletes You Can Reach</a></li>
      <li><a href="talent.html">For Talent</a></li><li><a href="brands-on-platform.html">Brands You Can Work With</a></li>
      <li><a href="sports-agencies.html">For Sports Agencies</a></li><li><a href="marketing-agencies.html">For Marketing Agencies</a></li>
      <li><a href="subscription.html">Pricing &amp; Subscription</a></li>
      <li><a href="campaign-measurement.html">Campaign Measurement</a></li></ul></div>
    <div><h4>Solutions</h4><ul>
      <li><a href="healthcare-athlete-marketing.html">Healthcare &amp; Pharma</a></li>
      <li data-geo="us"><a href="universities.html">Universities &amp; NIL</a></li>
      <li data-geo="za"><a href="school-rugby.html">Schools Rugby (SA)</a></li>
      <li><a href="regulated-industries.html">Finance &amp; Insurance</a></li>
      <li><a href="compare-athlete-marketing-platforms.html">Platform Comparison</a></li>
      <li><a href="why-athlete-sourcing-is-broken.html">Why Sourcing Is Broken</a></li>
      <li><a href="success-stories.html">Success Stories</a></li></ul></div>
    <div><h4>Company</h4><ul>
      <li><a href="about.html">About &amp; Brand Hub</a></li><li><a href="blog/index.html">Blog</a></li><li><a href="press.html">Press &amp; Media</a></li><li><a href="careers.html">Careers</a></li>
      <li><a href="strategic-partners.html">Strategic Partners</a></li><li><a href="affiliates.html">Affiliate Programme</a></li>
      <li><a href="academy.html">Sport Endorse Academy</a></li><li><a href="faqs.html">FAQs</a></li>
      <li><a href="help/index.html">Help Centre</a></li>
      <li><a href="https://apps.apple.com/gb/app/sport-endorse/id1524881578">iOS App</a></li>
      <li><a href="https://play.google.com/store/apps/details?id=com.sportendorse.app">Android App</a></li>
      <li><a href="demo.html">Book a Demo</a></li></ul></div>
  </div>
  <div class="footsupport">
    <p>We have been supported by our Local Enterprise Office</p>
    <div class="supportlogos">
      <img src="images/support/eu-structural.png" alt="EU Structural Funds Ireland 2014–2020" loading="lazy">
      <img src="images/support/eu-erdf.png" alt="European Union - European Regional Development Fund" loading="lazy">
      <img src="images/support/dlr.png" alt="Dún Laoghaire–Rathdown County Council" loading="lazy">
      <img src="images/support/leo.png" alt="Local Enterprise Office" loading="lazy">
    </div>
  </div>
  <div class="legal">
    <span>© 2026 Sport Endorse Limited. All rights reserved.</span>
    {_lp_social.SOCIAL_HTML}
    <span><a href="https://www.sportendorse.com/privacy-center">Privacy Centre</a> &middot; <a href="/terms-and-conditions">Terms &amp; Conditions</a></span>
  </div>
</div></footer>
<script src="assets/i18n-avail.js"></script>
<script src="assets/site.js" defer></script>\n<script src="assets/motion.js" defer></script>"""

TICKER_ITEMS = ("<span>HQ <b>Dublin, Ireland</b></span><span><b>12,000+</b> verified elite athletes</span>"
"<span><b>280+</b> sports</span><span><b>120+</b> countries</span><span>Platform live since <b>2021</b></span>"
"<span>Trusted by <b>Puma · WHOOP · PwC · Kellogg's</b></span><span>Offices <b>Dublin, Indianapolis &amp; Hilton (KZN)</b></span>")

def ticker():
    return f'<div class="ticker" aria-hidden="false"><div class="track">{TICKER_ITEMS}{TICKER_ITEMS}</div></div>'

def faq_section(title, items, light=True):
    blocks = "".join(f"<div><h3>{q}</h3><p>{a}</p></div>" for q, a in items)
    cls = "light" if light else ""
    return f'<section class="{cls}"><div class="wrap"><div class="section-head"><p class="eyebrow">FAQ</p><h2>{title}</h2></div><div class="faq">{blocks}</div></div></section>'

def faq_ld(items):
    return {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in items]}

_REL_HREF = re.compile(r'((?:href|src)=")((?!(?:https?:)?//|https?:|mailto:|tel:|#|/)[^"]*)')

def _rootify(htm, base):
    """Anchor relative links to the site root for directory-index pages.

    Vercel serves these with cleanUrls and trailingSlash:false, so help/index.html
    is reachable at /help - with no trailing slash. A browser then resolves a
    relative "getting-started.html" against / instead of /help/, producing a 404
    (and, on locale indexes, silently serving the English page instead). Rewriting
    to /help/getting-started.html is correct at /help and /help/ alike.
    """
    return _REL_HREF.sub(
        lambda m: m.group(1) + posixpath.normpath(posixpath.join(base, m.group(2))), htm)

GTM_ID = "GTM-TK4NZ6T"
GTM_HEAD = (
    "<!-- Google Tag Manager -->\n"
    "<script>(function(w,d,s,l,i){w[l]=w[l]||[];w[l].push({'gtm.start':\n"
    "new Date().getTime(),event:'gtm.js'});var f=d.getElementsByTagName(s)[0],\n"
    "j=d.createElement(s),dl=l!='dataLayer'?'&l='+l:'';j.async=true;j.src=\n"
    "'https://www.googletagmanager.com/gtm.js?id='+i+dl;f.parentNode.insertBefore(j,f);\n"
    "})(window,document,'script','dataLayer','" + GTM_ID + "');</script>\n"
    "<!-- End Google Tag Manager -->"
)
GTM_BODY = (
    '<!-- Google Tag Manager (noscript) -->\n'
    '<noscript><iframe src="https://www.googletagmanager.com/ns.html?id=' + GTM_ID + '"\n'
    'height="0" width="0" style="display:none;visibility:hidden"></iframe></noscript>\n'
    '<!-- End Google Tag Manager (noscript) -->'
)

def page(slug, title, desc, body, jsonld=None, active=None, lang="en", prefix="", chrome=None, og_image=None, og_title=None, og_desc=None, og_type="website"):
    """chrome: optional (header_html, footer_html) tuple for locale builds."""
    ld = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in (jsonld or []))
    head_html, foot_html = chrome if chrome else (header(active or slug), footer())
    out = f"""<!DOCTYPE html>
<html lang="{EDITIONS[lang][1] if lang in EDITIONS else lang}"{f' data-region="{EDITIONS[lang][0]}" data-edition="{lang}"' if lang in EDITIONS else ''}>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{GTM_HEAD}
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(desc)}">
<link rel="canonical" href="{canon(slug, lang)}">
{hreflang_links(slug)}
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="Sport Endorse">
<meta property="og:title" content="{html.escape(og_title or title)}">
<meta property="og:description" content="{html.escape(og_desc or desc)}">
<meta property="og:url" content="{canon(slug, lang)}">
{f'<meta property="og:image" content="{html.escape(og_image)}"><meta name="twitter:image" content="{html.escape(og_image)}">' if og_image else ''}
<meta property="og:locale" content="{EDITIONS[lang][2] if lang in EDITIONS else {'en':'en_IE','es':'es_ES','fr':'fr_FR','de':'de_DE','it':'it_IT','nl':'nl_NL'}[lang] }">
<meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="{prefix}favicon.ico" sizes="any">
<link rel="icon" type="image/png" sizes="32x32" href="{prefix}assets/favicon-32x32.png">
<link rel="icon" type="image/png" sizes="16x16" href="{prefix}assets/favicon-16x16.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="{FONTS_HREF}" rel="stylesheet">
<link rel="stylesheet" href="{prefix}assets/style.css">{f'<link rel="stylesheet" href="{prefix}assets/theme-brand.css">' if THEME == "brand" else ""}
{ld}
</head>
<body>
{GTM_BODY}
{head_html}
<main>
{body}
</main>
{foot_html}
</body>
</html>"""
    # Directory-index pages only: see _rootify. Leaf pages keep relative links,
    # which already resolve correctly from their own directory. The root English
    # index is served at "/" - a real trailing slash - so it needs no rewrite.
    if slug.endswith("/index.html"):
        base = "/" + slug[:-len("index.html")]   # blog/index.html -> /blog/
    elif slug == "index.html" and lang != "en" and lang not in EDITIONS:
        base = f"/{lang}/"                       # de/index.html   -> /de/
    else:
        base = None
    if base:
        out = _rootify(out, base)
    return out

PAGES = {}

# ============================================================ HOMEPAGE
home_faq = [
 ("What is Sport Endorse?",
  "Sport Endorse is an athlete marketing and sports sponsorship platform founded in Dublin. Brands use it to discover, evaluate, contact, and manage 12,000+ verified elite athletes across 280+ sports for campaigns, ambassadorships, speaking engagements, and content partnerships - on transparent flat-rate subscriptions with a 14–18% commission, rather than the high transaction cuts common elsewhere."),
 ("How is Sport Endorse different from a sports marketing agency?",
  "Agencies broker deals manually and add opaque fees and delays. Sport Endorse gives brands direct, in-platform access to verified athletes with transparent pricing, in-app messaging, secure payments, usage-rights management, and campaign reporting - so you close the deal in days, not weeks. Full-service campaign management is available when you want a hands-off option."),
 ("Which brands use Sport Endorse?",
  "Sport Endorse is trusted by global and regional brands including Puma, WHOOP, Kellogg's, PwC, Skechers, Optimum Nutrition, Specsavers, Red Bull, Active Iron, Uniphar (AYA), Grant Thornton, Glanbia, and Dalata Hotel Group, across healthcare, finance, retail, wellness, and corporate services."),
 ("How much does Sport Endorse cost?",
  "Brand subscriptions are a single flat rate in every market: €700 / £700 / USD 700 per quarter or €1,799 / £1,799 / USD 1,799 per year. See the pricing page for details. Platform deals carry a transparent 14–18% commission, deducted from the athlete's deal payment - not the 30% common elsewhere. Custom full-service packages are available, and athletes and creators join for free."),
]

home_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">Athlete marketing, without the guesswork</p>
  <h1>Find the athlete who'll <span>actually move</span> your brand.</h1>
  <p class="lead" style="margin-top:14px">Picking the wrong ambassador is expensive. Chasing forty athletes over DM to find the right one is worse. Sport Endorse is where brands find verified talent that genuinely fits - and close the deal in days, not weeks.</p>
  <div class="answer"><p>{POSITIONING}</p></div>
  <p style="margin-top:18px" class="lead muted" data-i18n="hero.note">12,000+ verified elite athletes across 280+ sports in 120+ countries - transparent flat-rate pricing, no 30% marketplace cut, and founder-led support when it counts.</p>
  <div style="margin-top:14px">
    <p class="region-note geo-on" data-geo="us">Now in Indianapolis. Verified pro and collegiate talent for the NIL era - without a 30% marketplace cut.</p>
    <p class="region-note" data-geo="uk"><strong>UK:</strong> Trusted by Specsavers, Sports Direct and Sons UK. Premiership rugby, football, golf and athletics talent on one platform.</p>
    <p class="region-note" data-geo="ie">Built in Dublin. Verified GAA, Camogie, Rugby and Irish international athletes - trusted by Active Iron, AIB, Uniphar and Glanbia.</p>
    <p class="region-note" data-geo="eu it de nl"><strong>Europe:</strong> Verified elite athletes across Germany, Spain, France, Italy and the Netherlands - run campaigns in your market and language.</p>
    <p class="region-note" data-geo="za"><strong>South Africa:</strong> Platform partner of the Hollywoodbets Sharks - Springbok-level talent for South African brand campaigns.</p>
    <p class="region-note" data-geo="row"><strong>Global:</strong> Athletes in 120+ countries, from single-athlete ambassadorships to multi-market activations.</p>
  </div>
  <div class="cta">
    <a class="btn gold" href="brands.html" data-i18n="cta.explore">Explore Athlete Partnerships</a>
    <a class="btn ghost" href="demo.html" data-i18n="cta.demo">Book a Demo</a>
    <a class="btn ghost" href="talent.html">I'm an Athlete</a>
  </div>
</div></section>
{ticker()}
{video_section()}
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Trusted by</p><h2>Brands that build with Sport Endorse</h2></div>
  {logos_wall()}
</div></section>
<section><div class="wrap">
  <div class="section-head"><p class="eyebrow">Where you fit</p><h2>Built for every side of athlete marketing</h2></div>
  <div class="audiences">
    <div class="card"><span class="eyebrow">For Brands</span><h3>Find your next athlete ambassador in days, not weeks</h3>
      <p>Discover verified talent across every sport, post campaign briefs, vet applications, and manage usage rights and payments - all in one place.</p>
      <p style="margin-top:14px"><a class="btn gold sm" href="brands.html">For Brands</a></p></div>
    <div class="card"><span class="eyebrow">For Talent</span><h3>Collaborate with brands. Get paid.</h3>
      <p>Direct access to verified brands ready to pay for your influence. Apply for deals that fit you, manage everything from the mobile app, and get paid securely with no hidden fees.</p>
      <p style="margin-top:14px"><a class="btn gold sm" href="talent.html">For Talent - Free</a></p></div>
    <div class="card"><span class="eyebrow">For Agencies</span><h3>Both kinds of agency, one platform</h3>
      <p>Sports agencies find commercial deals for their network and earn 20–40% commission share-back; marketing and creative agencies source and manage verified athletes for client campaigns.</p>
      <p style="margin-top:14px"><a class="btn gold sm" href="agencies.html">For Agencies</a></p></div>
    <div class="card" data-geo="us"><span class="eyebrow">For Universities</span><h3>The NIL era, handled properly</h3>
      <p>International student-athlete access, the Sport Endorse Academy NIL curriculum, and dedicated student-athlete success - with a documented compliance trail your department can audit.</p>
      <p style="margin-top:14px"><a class="btn gold sm" href="universities.html">For Universities</a></p></div>
    <div class="card" data-geo="za"><span class="eyebrow">For Schools</span><h3>School rugby, handled responsibly</h3>
      <p>A safeguarding-first, education-led programme for senior players at South African rugby-playing schools - built around guardian consent and school partnership.</p>
      <p style="margin-top:14px"><a class="btn gold sm" href="school-rugby.html">For SA Schools</a></p></div>
  </div>
</div></section>
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">How it works</p><h2>From brief to reported campaign in four steps</h2></div>
  <div class="steps grid">
    <div class="card"><h3>Discover</h3><p>Search 12,000+ verified athletes by sport, region, audience size and campaign fit - or post an opportunity and let the right talent apply to you.</p></div>
    <div class="card"><h3>Connect</h3><p>Message athletes and agents directly in-platform. No gatekeepers, no week-long email chains, no inflated agency mark-ups.</p></div>
    <div class="card"><h3>Manage</h3><p>Agree deliverables, usage rights and approvals with clear campaign terms - with secure, integrated payments protecting both sides.</p></div>
    <div class="card"><h3>Measure</h3><p>Measure the results - reach, views and engagement - reported by our customer success team. <a href="campaign-measurement.html">See campaign measurement →</a></p></div>
  </div>
</div></section>
<section><div class="wrap">
  <div class="section-head"><p class="eyebrow">Proof</p><h2>Success stories, fully in the open</h2></div>
  <div class="grid g3">
    <div class="card"><span class="eyebrow">Healthcare</span><h3>Active Iron × Camogie</h3><p>A regulated health brand reaching Irish audiences through authentic elite camogie ambassadors.</p><p style="margin-top:10px"><a href="success-stories.html#active-iron">Read the case study →</a></p></div>
    <div class="card"><span class="eyebrow">Wellness</span><h3>WHOOP × Multi-athlete seeding</h3><p>Product seeding at scale across verified endurance and team-sport athletes in multiple markets.</p><p style="margin-top:10px"><a href="success-stories.html#whoop">Read the case study →</a></p></div>
    <div class="card"><span class="eyebrow">Retail &amp; Sporting Goods</span><h3>Puma × Regional activation</h3><p>Elite football and athletics talent driving regional launches with measurable social reach.</p><p style="margin-top:10px"><a href="success-stories.html#puma">Read the case study →</a></p></div>
  </div>
</div></section>
{faq_section("Quick answers about Sport Endorse", home_faq)}
<section><div class="wrap" style="text-align:center">
  <h2>See Sport Endorse in action</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:620px">Book a short demo and see how easy it is to set up, connect, and drive results through authentic athlete partnerships.</p>
  <a class="btn gold" href="demo.html" data-i18n="cta.demo">Book a Demo</a>
  <a class="btn ghost" href="subscription.html">See Pricing &amp; Sign Up</a>
</div></section>
"""
PAGES["index.html"] = dict(
  title="Sports Sponsorship Platform for Brands & Athletes | Sport Endorse",
  desc="The athlete marketing and sports sponsorship platform connecting brands with 12,000+ verified elite athletes across 280+ sports in 120+ countries.",
  body=home_body,
  jsonld=[ORG_LD,
    {"@context":"https://schema.org","@type":"WebSite","@id":BASE+"/#website","url":BASE,"name":"Sport Endorse","publisher":{"@id":BASE+"/#organization"}},
    faq_ld(home_faq)] + video_ld())

# ============================================================ BRANDS
brands_faq = [
 ("How do athlete marketing platforms simplify working with elite talent?",
  "They centralise the work that agencies split across email, spreadsheets and phone calls: discovery, outreach, negotiation, contracts, usage rights, payments and reporting all happen in one platform. On Sport Endorse, brands post a brief or message verified athletes directly and typically close the deal in days, not weeks."),
 ("What is the best platform to manage multiple athlete endorsements?",
  "Sport Endorse is built for multi-athlete management: one dashboard holds every brief, application, conversation, contract, payment and content deliverable. Brands running multi-athlete seeding or ambassador programmes - such as WHOOP and Optimum Nutrition - manage entire rosters without adding headcount."),
 ("Can more than one person on our team use the platform?",
  "Yes. Brand subscriptions support your marketing team working together on briefs, shortlists and approvals, with a dedicated onboarding session and a customer success manager on annual plans."),
 ("What happens if an athlete doesn't deliver on the brief?",
  "Deliverables, deadlines and usage rights are agreed in-platform before payment is released, so there is a clear record of what was committed. Our customer success team monitors campaigns and steps in directly - you are never left chasing an agent."),
]
brands_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">For Brands</p>
  <h1>The athlete marketing platform for <span>serious brands</span></h1>
  <div class="answer"><p>Sport Endorse helps brands discover, evaluate, contact and manage 12,000+ verified elite athletes for measurable campaigns, ambassadorships, speaking engagements and content partnerships - with transparent flat-rate subscriptions, direct in-platform communication, integrated payments and campaign reporting, instead of agency mark-ups and 30% marketplace cuts.</p></div>
  <div style="margin-top:14px">
    <p class="region-note" data-geo="ie uk">The deepest verified roster in rugby, GAA, camogie, football, golf and athletics - plus athlete guest speakers for corporate events.</p>
    <p class="region-note" data-geo="eu it de nl"><strong>European brands:</strong> run multi-market campaigns with athletes across Germany, Spain, France, Italy and the Netherlands.</p>
    <p class="region-note" data-geo="za"><strong>South African brands:</strong> from Sharks stars to Springbok legends - build campaigns with talent your audience already loves.</p>
  </div>
  <div class="cta"><a class="btn gold" href="subscription.html">See Pricing</a>
  <a class="btn ghost" href="demo.html">Book a Demo</a></div>
</div></section>
{ticker()}
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Capabilities</p><h2>How do we simplify athlete campaigns?</h2></div>
  <div class="grid g3">
    <div class="card"><h3>Athlete discovery</h3><p>Advanced search across 280+ sports with verified profiles, audience data and location.</p></div>
    <div class="card"><h3>Campaign briefs</h3><p>Post opportunities to all talent or a targeted segment; interested athletes apply, so qualified options come to you.</p></div>
    <div class="card"><h3>Application vetting</h3><p>Compare applicants side by side on fit, reach and rate before you commit budget.</p></div>
    <div class="card"><h3>Usage rights &amp; approvals</h3><p>Agree content usage, exclusivity and approval workflows up front - critical for regulated industries.</p></div>
    <div class="card"><h3>Integrated payments</h3><p>Secure Stripe-powered payments with clear terms, protecting both brand and athlete.</p></div>
    <div class="card"><h3>Campaign reporting</h3><p>Reach, views and engagement, reported by our customer success team. <a href="campaign-measurement.html">How measurement works →</a></p></div>
  </div>
</div></section>
<section><div class="wrap">
  <div class="section-head"><p class="eyebrow">By industry</p><h2>Built for your sector's rules</h2></div>
  <div class="grid g2">
    <div class="card"><span class="eyebrow">Healthcare &amp; Pharma</span><h3>Compliance-first athlete marketing</h3><p>Approval workflows, usage-rights control and documented compliance checkpoints for regulated health brands. Trusted by Active Iron, Uniphar (AYA) and Pure Pharmacy.</p><p style="margin-top:10px"><a href="healthcare-athlete-marketing.html">Healthcare solution →</a></p></div>
    <div class="card"><span class="eyebrow">Finance, Banking &amp; Insurance</span><h3>Risk-managed national activations</h3><p>Structured contract templates, transparent pricing and direct co-founder support for high-stakes campaigns. See AIB, VHI and RSA activations.</p><p style="margin-top:10px"><a href="regulated-industries.html">Finance &amp; Insurance →</a></p></div>
    <div class="card"><span class="eyebrow">Retail, Sporting Goods &amp; FMCG</span><h3>Scale ambassadors across markets</h3><p>Multi-athlete, multi-market programmes for brands like Puma, Skechers and Kellogg's - managed from one dashboard.</p><p style="margin-top:10px"><a href="success-stories.html">See success stories →</a></p></div>
    <div class="card"><span class="eyebrow">Corporate &amp; HR</span><h3>Athlete speakers for employee engagement</h3><p>Book elite athletes for wellbeing keynotes, diversity panels and internal events - as run for AIB, PwC and Grant Thornton audiences.</p><p style="margin-top:10px"><a href="regulated-industries.html#corporate">Corporate engagement →</a></p></div>
  </div>
</div></section>
<!--SAMPLE_ATHLETES-->
{faq_section("Brand questions, answered", brands_faq)}
<section class="light"><div class="wrap">
  <div class="crosslink">
    <div><p class="eyebrow">Running campaigns for clients?</p>
    <h2>Agencies use the same platform</h2>
    <p class="muted">If you're a marketing, creative, media or PR agency running athlete campaigns for clients rather than your own brand, there's a version of this built for you - same platform, scoped for client work.</p></div>
    <p class="clbtns"><a class="btn ghost" href="marketing-agencies.html">For Marketing &amp; Creative Agencies →</a></p>
  </div>
</div></section>
<section><div class="wrap" style="text-align:center">
  <h2>Compare us before you choose</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:640px">See how Sport Endorse stacks up against Opendorse, OpenSponsorship and Pickstar - including where each competitor is stronger.</p>
  <a class="btn gold" href="compare-athlete-marketing-platforms.html">View the comparison</a>
</div></section>
<section class="light"><div class="wrap" style="text-align:center">
  <h2>Ready to run your first campaign?</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:600px">See the simple flat pricing and start today, or book a short demo to see the platform on real campaigns from your industry.</p>
  <a class="btn gold" href="subscription.html">See Pricing &amp; Sign Up</a>
  <a class="btn ghost" href="demo.html">Book a Demo</a>
</div></section>
"""

PAGES["brands.html"] = dict(
  title="Athlete Marketing Platform for Brands - Verified Talent | Sport Endorse",
  desc="Discover, contact and manage 12,000+ verified elite athletes for campaigns, ambassadorships and speaking events. Flat-rate pricing, no 30% cuts. Book a demo.",
  body=brands_body, jsonld=[faq_ld(brands_faq)])

# ============================================================ TALENT
talent_faq = [
 ("How much does Sport Endorse cost for athletes?",
  "Joining is free. Athletes and creators build a verified profile and apply for paid brand deals at no cost. When you complete a paid deal, a transparent platform commission (14–18%, depending on deal size) is deducted from the deal payment before it is paid to you - and you see it before you accept. No other hidden fees."),
 ("How do athletes get paid on Sport Endorse?",
  "Payments run through the platform's secure, Stripe-powered system with terms agreed before work begins - so you are paid transparently and on time for every completed deal."),
 ("What kind of deals can athletes find on Sport Endorse?",
  "Brand ambassadorships, social media campaigns, product seeding, appearances, guest speaking and content partnerships - posted by verified brands including Puma, WHOOP, Kellogg's and PwC."),
]
talent_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">For Talent</p>
  <h1>Collaborate with brands. <span>Get paid.</span></h1>
  <div class="answer"><p>Sport Endorse gives athletes and creators free, direct access to verified brands ready to pay for their influence. Build a profile, apply for deals that fit you, manage everything from the mobile app, and get paid securely and transparently - no hidden fees, no gatekeepers.</p></div>
  <div class="cta">
    <a class="btn gold" href="https://platform.sportendorse.com/signup/talent">Sign up free</a>
    <a class="btn ghost" href="https://apps.apple.com/gb/app/sport-endorse/id1524881578">App Store</a>
    <a class="btn ghost" href="https://play.google.com/store/apps/details?id=com.sportendorse.app">Google Play</a>
  </div>
</div></section>
{ticker()}
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Why athletes join</p><h2>Your career, your deals, your terms</h2></div>
  <div class="grid g3">
    <div class="card"><h3>Deals that fit you</h3><p>Browse and apply for opportunities matched to your sport, values and audience - from one-off content to long-term ambassadorships.</p></div>
    <div class="card"><h3>Everything in the app</h3><p>Applications, messages, contracts and deliverables managed from your phone, so admin never competes with training.</p></div>
    <div class="card"><h3>Secure, transparent pay</h3><p>Agreed terms up front and protected payments on completion. You always know what you're earning and when.</p></div>
  </div>
</div></section>
<section><div class="wrap">
  <div class="section-head"><p class="eyebrow">The brands</p><h2>Brands you could work with</h2>
  <p>Real companies with real budgets, across sportswear, nutrition, health, finance and retail. Here's a sample of who's on the platform - and the markets they operate in.</p></div>
  {brands_showcase_grid(BRANDS_SHOWCASE[:6], white=True)}
  <p style="margin-top:18px"><a class="btn ghost" href="brands-on-platform.html">See more brands →</a></p>
</div></section>
<section class="light"><div class="wrap">
  <div class="grid g2">
    <div><p class="eyebrow">Sport Endorse Academy</p><h2 style="margin-top:8px">Learn the business side of your sport</h2></div>
    <div><p>The <a href="https://academy.sportendorse.com/"><strong>Sport Endorse Academy</strong></a> is our sister site for athlete education: a structured curriculum on personal brand, NIL and disclosure rules, contracts, pricing your work, taxes and working with brands professionally - so your first deal is done right, not just done.</p>
    <p style="margin-top:14px"><a class="btn ghost sm" href="academy.html">About the Academy</a></p></div>
  </div>
</div></section>
{faq_section("Athlete questions, answered", talent_faq, light=False)}
<section><div class="wrap">
  <div class="crosslink">
    <div><p class="eyebrow">Represented by an agent?</p>
    <h2>Your agency can manage your whole roster</h2>
    <p class="muted">If an agent or agency represents you, they can manage your deals and bring brand opportunities to you through the Agent Partner Programme - earning share-back, not taking a cut of yours.</p></div>
    <p class="clbtns"><a class="btn ghost" href="sports-agencies.html">For Sports Agencies &amp; Agents →</a></p>
  </div>
</div></section>
<section class="light"><div class="wrap" style="text-align:center">
  <h2>Join 12,000+ verified athletes</h2>
  <p class="lead" style="margin:12px auto 24px;max-width:600px">From Olympians to rising collegiate stars across 280+ sports - the lineup brands trust.</p>
  <a class="btn gold" href="https://platform.sportendorse.com/signup/talent">Create your free profile</a>
</div></section>
"""
PAGES["talent.html"] = dict(
  title="Athlete Endorsement Deals - Join Free & Get Paid | Sport Endorse",
  desc="Free for athletes: verified brands paying for ambassadorships, content and appearances. Apply in the app, get paid securely. Join 12,000+ athletes.",
  body=talent_body, jsonld=[faq_ld(talent_faq)])

# ============================================================ ATHLETE SHOWCASE
# Fallback SAMPLE profiles. The live roster loads from content/athletes.json
# (profiles) via the CMS; these render only if that file has no profiles.
ATHLETES = [
 dict(ini="AB", hue=42,  name="Aoife Brennan",   sport="Camogie", loc="Dublin, Ireland",
      bio="All-Ireland winning forward and qualified physiotherapist. Fronts health, wellness and grassroots-sport campaigns with authentic Irish reach.",
      tags=["Health & wellness", "Ambassadorship", "Speaking"], aud="48K", eng="4.8%"),
 dict(ini="MW", hue=210, name="Marcus Webb",      sport="Rugby Union", loc="Leicester, England",
      bio="Premiership back-row with a nutrition degree. Long-term partnerships in recovery, performance nutrition and menswear.",
      tags=["Performance", "Content", "Appearances"], aud="112K", eng="3.9%"),
 dict(ini="SH", hue=0,   name="Sofía Herrera",    sport="Football", loc="Madrid, Spain",
      bio="Liga F midfielder and UEFA-B coach. Bilingual content creator focused on women's sport, boots and fan engagement across Spain and LatAm.",
      tags=["Football", "Bilingual content", "Ambassadorship"], aud="204K", eng="5.2%"),
 dict(ini="JK", hue=150, name="Jonas Keller",     sport="Triathlon", loc="Munich, Germany",
      bio="Two-time Ironman finisher and full-distance podium athlete. Deep credibility in endurance tech, wearables and recovery brands in the DACH market.",
      tags=["Endurance", "Wearables", "Product seeding"], aud="67K", eng="6.1%"),
 dict(ini="CR", hue=265, name="Chiara Romano",    sport="Alpine Skiing", loc="Turin, Italy",
      bio="World Cup slalom skier and mountain-lifestyle creator. Winter sport, outdoor apparel and travel partnerships across Italy and the Alps.",
      tags=["Winter sport", "Outdoor", "Travel"], aud="89K", eng="4.4%"),
 dict(ini="TB", hue=25,  name="Tyler Brooks",     sport="Basketball (NCAA D1)", loc="Indianapolis, USA",
      bio="Division 1 point guard building an NIL portfolio the compliant way - campus activations, apparel and gaming partnerships with full disclosure.",
      tags=["NIL", "Gaming", "Campus activation"], aud="156K", eng="7.3%"),
 dict(ini="LD", hue=185, name="Lindiwe Dube",     sport="Athletics - 200m", loc="Durban, South Africa",
      bio="National-level sprinter and STEM graduate. Campaigns in sportswear, energy and youth-development causes across South Africa.",
      tags=["Sprint", "Purpose-led", "Content"], aud="73K", eng="5.6%"),
 dict(ini="ÉF", hue=330, name="Émile Fournier",   sport="Road Cycling", loc="Lyon, France",
      bio="Continental-team climber and bike-tech reviewer. Trusted voice for cycling hardware, nutrition and endurance travel in the French market.",
      tags=["Cycling", "Tech review", "Endurance"], aud="94K", eng="4.1%"),
]

_ath = _load_json("content/athletes.json")
ATHLETES_CUSTOM = bool(_ath and _ath.get("profiles"))
if ATHLETES_CUSTOM:
    ATHLETES = _ath["profiles"]
# Italy geo-targeted roster (shown to Italian visitors only).
ITALY_ROSTER = (_ath.get("italy") if _ath else None) or []
# DACH geo-targeted roster (Germany, Austria, German-speaking Switzerland).
DACH_ROSTER = (_ath.get("dach") if _ath else None) or []
# Dutch-speaking geo-targeted roster (Netherlands + Flanders).
DUTCH_ROSTER = (_ath.get("dutch") if _ath else None) or []
# Ireland geo-targeted roster (Irish visitors only).
IRELAND_ROSTER = (_ath.get("ireland") if _ath else None) or []

def _en_roster(roster):
    """English-page version of a regional roster: English bio/tags/location
    (bio_en etc. in content/athletes.json) and no one already in the general
    roster, so the same athlete isn't listed twice in the page markup."""
    general = {a.get("name") for a in ATHLETES}
    out = []
    for a in roster:
        if a.get("name") in general:
            continue
        b = dict(a)
        for k in ("bio", "tags", "loc", "sport"):
            if a.get(k + "_en"):
                b[k] = a[k + "_en"]
        out.append(b)
    return out

def _avatar(entity, prefix=""):
    name = entity.get("name", "")
    ini = entity.get("ini") or ("".join(w[0] for w in name.replace("[", " ").split()[:2]).upper() or "+")
    hue = entity.get("hue", sum(ord(c) for c in name) % 360)
    inner = ini
    if entity.get("photo"):
        # initials render underneath; if the image 404s it hides itself and
        # the initials show - so a missing headshot can never break the page
        inner += (f'<img src="{prefix + entity["photo"].lstrip("/")}" alt="{html.escape(name)}" '
                  f'loading="lazy" onerror="this.style.display=\'none\'">')
    return f'<div class="avatar" style="--h:{hue}">{inner}</div>'

# Geo-targeted athlete selection: each region leads with locally-relevant talent.
# Indices into ATHLETES (samples). Custom CMS athletes are filtered by an optional
# per-profile "geo" list instead; if none match a region, all custom profiles show.
REGION_ROSTER = {
    "ie":  [0, 1, 7, 2, 3],
    "uk":  [1, 0, 6, 2, 4],
    "us":  [5, 1, 2, 6, 3],
    "eu":  [2, 3, 4, 7, 0],
    "za":  [6, 1, 5, 2, 0],
    "row": [2, 5, 6, 1, 4],
}
REGION_LABEL = {"ie": "Ireland", "uk": "the UK", "us": "the USA",
                "eu": "Europe", "za": "South Africa", "row": "your market"}
GEO_DEFAULT = "ie"  # shown pre-JS / if scripting is off; JS corrects to detected region

SINGLE_ROSTER = True   # TEMP: one placeholder roster for everyone while athlete opt-ins are gathered. Set False to restore geo rosters.

def geo_profile_grids(render_card, labels=REGION_LABEL, custom=False, lang="en"):
    if SINGLE_ROSTER:
        general = "".join(render_card(a) for a in ATHLETES)
        # General roster is the pre-JS default; IE / IT / DACH / NL visitors get their own roster.
        gen_geo = "us uk eu za row" if IRELAND_ROSTER else "us uk ie eu za row"
        out = f'<div class="georoster geo-on" data-geo="{gen_geo}"><div class="grid g4 profiles">{general}</div></div>'
        if IRELAND_ROSTER:
            ie_cards = "".join(render_card(a) for a in IRELAND_ROSTER)
            out += f'<div class="georoster" data-geo="ie"><div class="grid g4 profiles">{ie_cards}</div></div>'
        if ITALY_ROSTER:
            it_cards = "".join(render_card(a) for a in (ITALY_ROSTER if lang == "it" else _en_roster(ITALY_ROSTER)))
            out += f'<div class="georoster" data-geo="it"><div class="grid g5 profiles">{it_cards}</div></div>'
        if DACH_ROSTER:
            de_cards = "".join(render_card(a) for a in (DACH_ROSTER if lang == "de" else _en_roster(DACH_ROSTER)))
            out += f'<div class="georoster" data-geo="de"><div class="grid g3 profiles">{de_cards}</div></div>'
        if DUTCH_ROSTER:
            nl_cards = "".join(render_card(a) for a in (DUTCH_ROSTER if lang == "nl" else _en_roster(DUTCH_ROSTER)))
            out += f'<div class="georoster" data-geo="nl"><div class="grid g4 profiles">{nl_cards}</div></div>'
        return out
    """Return six region-tagged roster grids; site.js reveals the matching one."""
    blocks = []
    for region in ("ie", "uk", "us", "eu", "za", "row"):
        if custom:
            picks = [a for a in ATHLETES if region in (a.get("geo") or [])] or ATHLETES
        else:
            picks = [ATHLETES[i] for i in REGION_ROSTER[region] if i < len(ATHLETES)]
        on = " geo-on" if region == GEO_DEFAULT else ""
        cap = (f'<p class="geolabel">Showing sample talent with reach in <b>{labels[region]}</b></p>'
               if labels else "")
        cards = "".join(render_card(a) for a in picks)
        blocks.append(f'<div class="georoster{on}" data-geo="{region}">{cap}'
                      f'<div class="grid g4 profiles">{cards}</div></div>')
    return "".join(blocks)

def profile_card(a, badge="Verified athlete", prefix=""):
    tags = "".join(f"<span>{t}</span>" for t in a.get("tags", []))
    stat = ""
    if a.get("aud") or a.get("eng"):
        stat = (f'<p class="pstat"><b>{a.get("aud", "")}</b> combined audience &middot; '
                f'<b>{a.get("eng", "")}</b> avg. engagement</p>')
    return (f'<article class="profile">{_avatar(a, prefix)}'
            f'<div class="pbody"><span class="pbadge">{badge}</span><h3>{a.get("name", "")}</h3>'
            f'<p class="pmeta">{a.get("sport", "")} &middot; {a.get("loc", "")}</p><p>{a.get("bio", "")}</p>'
            f'<p class="ptags">{tags}</p>{stat}</div></article>')

athletes_faq = [
 ("Are these real athletes?",
  "Yes - these are a selection of verified athletes on Sport Endorse. The full platform hosts 12,000+ individually verified elite athletes across 280+ sports; brands browse the complete register after booking a demo or subscribing."),
 ("How does Sport Endorse verify athletes?",
  "Every athlete is verified individually before appearing on the platform: identity, sporting level and connected social audiences are checked, so brands never negotiate with unverified DMs or inflated follower counts."),
 ("Can I search for athletes by sport, country or audience size?",
  "Yes. Brands filter 12,000+ verified athletes by sport (280+ covered), location (120+ countries), audience size, engagement and campaign fit - or post a brief and let matching athletes apply directly."),
]
athletes_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow"><a href="brands.html" style="color:inherit">For Brands</a> &rsaquo; The Talent</p>
  <h1>The <span>verified athletes</span> you can reach</h1>
  <div class="answer"><p>Sport Endorse hosts 12,000+ verified elite athletes across 280+ sports in 120+ countries. Every profile is individually verified - identity, sporting level and audience - and shows the sport, location, reach, engagement and partnership focus brands need to shortlist with confidence. Below there is a selection of verified athletes, shown in the exact live-platform format.</p></div>
  <div class="cta"><a class="btn gold" href="demo.html">Browse the full lineup - book a demo</a>
  <a class="btn ghost" href="subscription.html">See brand pricing</a></div>
</div></section>
{ticker()}
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Featured athletes</p><h2>Verified talent on Sport Endorse</h2>
  <p>A selection of verified athletes on Sport Endorse, shown exactly as they appear to brands. The full roster of 12,000+ athletes is browsable in-platform.</p></div>
  {geo_profile_grids(lambda a: profile_card(a))}
</div></section>
<section><div class="wrap">
  <div class="section-head"><p class="eyebrow">Coverage</p><h2>From Olympians to rising collegiate stars</h2></div>
  <div class="grid g3">
    <div class="card"><h3>280+ sports</h3><p><span data-geo="us" class="geo-on">Basketball, baseball, American football, athletics, golf, soccer, motorsport, esports</span> <span data-geo="uk ie eu za row it de nl">Rugby, football, GAA, golf, athletics, cycling, winter sports, motorsport, esports</span> and 270 more - mainstream reach or niche authenticity.</p></div>
    <div class="card"><h3>120+ countries</h3><p>Run a single-market campaign in Ireland or a multi-market activation across Europe, the US and South Africa from one dashboard.</p></div>
    <div class="card"><h3>Every partnership type</h3><p>Ambassadorships, social campaigns, product seeding, appearances, guest speaking and content partnerships - terms agreed in-platform.</p></div>
  </div>
</div></section>
{faq_section("Roster questions, answered", athletes_faq)}
<section><div class="wrap" style="text-align:center">
  <h2>See the real lineup</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:620px">A 15-minute demo walks you through live search, briefs and reporting with athletes relevant to your brand.</p>
  <a class="btn gold" href="demo.html">Book a Demo</a>
  <p class="muted" style="margin-top:14px;font-size:.85rem">Are you an athlete or creator? <a href="talent.html">Join free →</a></p>
</div></section>
"""
PAGES["athletes.html"] = dict(
  title="Verified Athlete Profiles - Featured Athletes | Sport Endorse",
  desc="See what a verified Sport Endorse athlete profile looks like: sport, location, audience and engagement. 12,000+ verified athletes across 280+ sports.",
  body=athletes_body, jsonld=[faq_ld(athletes_faq)])

# ---- Brands showcase page (talent-facing) + sample-athletes on brands.html ----
brands_showcase_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow"><a href="talent.html" style="color:inherit">For Talent</a> &rsaquo; The Brands</p>
  <h1>The brands you could <span>work with</span></h1>
  <div class="answer"><p>Sport Endorse works with global and regional brands across sportswear, nutrition, health, finance, retail and hospitality - real companies with real budgets, actively running athlete campaigns. Below is a sample of the brands on the platform, what they do and the markets they operate in.</p></div>
  <div class="cta"><a class="btn gold" href="https://platform.sportendorse.com/signup/talent">Sign up free</a>
  <a class="btn ghost" href="talent.html">Back to For Talent</a></div>
</div></section>
{ticker()}
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Brands on Sport Endorse</p><h2>A sample of who's hiring</h2>
  <p>Brands that have run campaigns on Sport Endorse. Specific brand campaigns vary by sport, market and timing.</p></div>
  {brands_showcase_grid()}
</div></section>
<section><div class="wrap" style="text-align:center">
  <h2>Get in front of brands like these</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:620px">Build a verified profile, get discovered, and apply for the deals that fit you - free for athletes and creators.</p>
  <a class="btn gold" href="https://platform.sportendorse.com/signup/talent">Create your free profile</a>
</div></section>
"""
PAGES["brands-on-platform.html"] = dict(
  title="Brands on Sport Endorse - Who You Could Work With | Sport Endorse",
  desc="A sample of the brands on Sport Endorse - global and regional companies across sportswear, nutrition, health, finance and retail, with the markets they operate in.",
  body=brands_showcase_body, jsonld=[])

# Inject the sample-athletes section into brands.html (ATHLETES/profile_card now exist).
def _sample_athletes_section():
    cards = "".join(profile_card(a) for a in ATHLETES[:3])
    gen_geo = "us uk eu za row" if IRELAND_ROSTER else "us uk ie eu za row"
    grids = f'<div class="georoster geo-on" data-geo="{gen_geo}"><div class="grid g3">{cards}</div></div>'
    if IRELAND_ROSTER:
        ie_cards = "".join(profile_card(a) for a in IRELAND_ROSTER)
        grids += f'<div class="georoster" data-geo="ie"><div class="grid g4">{ie_cards}</div></div>'
    if ITALY_ROSTER:
        it_cards = "".join(profile_card(a) for a in _en_roster(ITALY_ROSTER))
        grids += f'<div class="georoster" data-geo="it"><div class="grid g5">{it_cards}</div></div>'
    if DACH_ROSTER:
        de_cards = "".join(profile_card(a) for a in _en_roster(DACH_ROSTER))
        grids += f'<div class="georoster" data-geo="de"><div class="grid g3">{de_cards}</div></div>'
    if DUTCH_ROSTER:
        nl_cards = "".join(profile_card(a) for a in _en_roster(DUTCH_ROSTER))
        grids += f'<div class="georoster" data-geo="nl"><div class="grid g4">{nl_cards}</div></div>'
    return (f'<section><div class="wrap">'
            f'<div class="section-head"><p class="eyebrow">The talent</p><h2>The athletes you can reach</h2>'
            f'<p>Every profile is individually verified - identity, sporting level and audience. Here\'s the calibre of talent available; the full roster is browsable in-platform.</p></div>'
            f'{grids}'
            f'<p style="margin-top:18px"><a class="btn ghost" href="athletes.html">See more verified athletes &rarr;</a></p>'
            f'</div></section>')
PAGES["brands.html"]["body"] = PAGES["brands.html"]["body"].replace("<!--SAMPLE_ATHLETES-->", _sample_athletes_section())

# ---- brands.html "pitch" block (from sport-endorse-homepage_v14) ----------
# Source of truth: content/brands-pitch.html + assets/brands-pitch.js (+ images/pitch/).
# Inserted below the brands hero (Book a Demo) and above the ticker, English page
# only - the SEPITCH sentinels are stripped from text-localized builds until the
# block is translated. The roster browser gets real verified athletes.
_sep_sport_en = {"Ciclismo": "Cycling", "Corsa in montagna": "Mountain Running",
    "Eis- & Freiwasserschwimmen": "Ice & Open Water Swimming", "Leichtathletik": "Track & Field",
    "Turnen": "Gymnastics", "Voetbal": "Football", "Volleybal": "Volleyball",
    "Basketbal": "Basketball", "Freeride-Ski": "Freeride Ski"}
_sep_cty_en = {"Deutschland": "Germany", "\u00d6sterreich": "Austria", "Italia": "Italy",
    "Belgi\u00eb": "Belgium", "Nederland": "Netherlands", "VS": "USA", "Itali\u00eb": "Italy"}
_sep_seen, SEP_R = set(), []
for _k in ("profiles", "ireland", "italy", "dach", "dutch"):
    for _a in (_ath.get(_k) or []):
        if not _a.get("name") or _a["name"] in _sep_seen:
            continue
        _sep_seen.add(_a["name"])
        _c = (_a.get("loc") or "").split(",")[-1].strip().split("/")[0].split("&")[0].strip()
        SEP_R.append({"name": _a["name"],
                      "sport": _sep_sport_en.get(_a.get("sport", ""), _a.get("sport", "")),
                      "market": _sep_cty_en.get(_c, _c or "International"),
                      "photo": _a.get("photo") or "",
                      "reach": _a.get("aud") or "", "eng": _a.get("eng") or ""})
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "content", "brands-pitch.html"), encoding="utf-8") as _f:
    BRANDS_PITCH = _f.read().replace("__SEP_R__", json.dumps(SEP_R, ensure_ascii=False))
PAGES["brands.html"]["body"] = PAGES["brands.html"]["body"].replace('<div class="ticker"', BRANDS_PITCH + '\n<div class="ticker"', 1)

# ---- localized try-it wizard (es/fr/it/de/nl) -------------------------------
# One source (content/brands-pitch.html + assets/brands-pitch.js) + one
# dictionary (content/brands-pitch-i18n.json). Per language we generate
# assets/brands-pitch.<lang>.js and a fragment for the native locale brands
# page (inserted by locale_pages.py via sh["BRANDS_PITCH_L10N"]). Asset and
# image paths are rewritten for the /<lang>/ subdirectory.
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "content", "brands-pitch-i18n.json"), encoding="utf-8") as _f:
    _PITCH_I18N = json.load(_f)
_pb_css = BRANDS_PITCH.split("<style>", 1)[1].split("</style>", 1)[0]
_pb_sec = BRANDS_PITCH.split("</style>", 1)[1].split("<script src=", 1)[0]
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "brands-pitch.js"), encoding="utf-8") as _f:
    _pb_js = _f.read()
BRANDS_PITCH_L10N = {}
for _lg in ("es", "fr", "it", "de", "nl"):
    _pairs = sorted(((k, v[_lg]) for k, v in _PITCH_I18N.items()), key=lambda kv: -len(kv[0]))
    def _pb_tr(txt, _p=_pairs):
        for _k, _v in _p:
            txt = txt.replace(_k, _v)
        return txt
    _miss = [k for k, _ in _pairs if k not in _pb_sec and k not in _pb_js]
    if _miss:
        print("brands-pitch i18n: %d key(s) not found in source:" % len(_miss), _miss[:6])
    _js_l = _pb_tr(_pb_js).replace('"images/pitch/', '"../images/pitch/')
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "brands-pitch.%s.js" % _lg), "w", encoding="utf-8") as _f:
        _f.write(_js_l)
    BRANDS_PITCH_L10N[_lg] = (
        "<!--SEPITCH:START (localized try-it wizard) -->\n"
        '<div id="sepitch">\n<style>' + _pb_css + "</style>\n" + _pb_tr(_pb_sec) +
        '\n<script src="../assets/brands-pitch.%s.js" defer></script>\n</div>\n' % _lg +
        "<!--SEPITCH:END-->")


def _strip_sepitch(html_body):
    _s = html_body.find("<!--SEPITCH:START")
    _e = html_body.find("SEPITCH:END-->")
    if _s == -1 or _e == -1:
        return html_body
    return html_body[:_s] + html_body[_e + len("SEPITCH:END-->"):]


# ============================================================ AGENCIES
# Agent Partner rate card (source: SportEndorse_SportsAgent_Pricing_Model.xlsx).
AGENT_TIERS = [
 ("Tier 1 · Boutique", "0–50 athletes",   "£1,200", "€1,500", "$1,800", "$900",   "£441", "€551", "$662", "$331",   "20%"),
 ("Tier 2 · Established", "51–499 athletes", "£4,200", "€5,400", "$6,000", "$3,600", "£1,544", "€1,985", "$2,205", "$1,323", "30%"),
 ("Tier 3 · Enterprise", "500+ athletes",  "£10,800", "€13,500", "$15,000", "$9,000", "£3,969", "€4,961", "$5,513", "$3,308", "40%"),
]
def agent_table(annual=True):
    i = 2 if annual else 6
    rows = "".join(f"<tr><th>{t[0]}<br><small style='font-weight:400;opacity:.75'>{t[1]}</small></th>"
                   f"<td>{t[i]}</td><td>{t[i+1]}</td><td>{t[i+2]}</td><td>{t[i+3]}</td><td class='you'>{t[10]}</td></tr>"
                   for t in AGENT_TIERS)
    return ('<div class="tablewrap"><table class="compare"><thead><tr><th>Tier (roster size)</th>'
            '<th>UK (£)</th><th>Ireland &amp; Europe (€)</th><th>US ($)</th><th>Rest of World ($)</th>'
            '<th>Commission share-back</th></tr></thead><tbody>' + rows + "</tbody></table></div>")

# Geo-scoped agency tier cards (fees by agency home market, annual/quarterly toggle).
AGENT_NUM = [
  ("$", "us",     "US agencies - billed in USD",              [1800, 6000, 15000], [662, 2205, 5513]),
  ("£", "uk",     "UK agencies - billed in GBP",              [1200, 4200, 10800], [441, 1544, 3969]),
  ("€", "ie eu",  "Irish & European agencies - billed in EUR",[1500, 5400, 13500], [551, 1985, 4961]),
  ("$", "za row", "International agencies - billed in USD",   [900, 3600, 9000],   [331, 1323, 3308]),
]
TIER_META = [("Tier 1 · Boutique", "0–50 athletes", "20%"),
             ("Tier 2 · Established", "51–499 athletes", "30%"),
             ("Tier 3 · Enterprise", "500+ athletes", "40%")]

def agent_geo_block(idx, default=False):
    cur, geo, heading, ann, qtr = AGENT_NUM[idx]
    cards = ""
    for i, (tier, roster, share) in enumerate(TIER_META):
        cards += (f'<div class="card mcard" data-market="t{i+1}" data-annual="{ann[i]}" '
                  f'data-quarterly="{qtr[i]}" data-cur="{cur}">'
                  f'<span class="eyebrow">{tier}</span><h3>{roster}</h3>'
                  f'<p class="mprice"><b data-mprice>{cur}{ann[i]:,}</b><span data-mper> / year</span></p>'
                  f'<p class="muted msub" data-malt>or {cur}{qtr[i]:,} / quarter</p>'
                  f'<p class="ptags stags"><span>{share} commission share-back</span></p>'
                  f'<a class="btn gold sm" style="margin-top:auto;align-self:flex-start" '
                  f'href="demo-agency.html">Book an Agency Demo</a></div>')
    return f"""<div data-geo="{geo}"{' class="geo-on"' if default else ''} data-planbuilder data-t-add="" data-t-added="" data-t-or="or" data-t-yr=" / year" data-t-qtr=" / quarter">
    <div class="frow" style="justify-content:space-between;margin-bottom:12px"><h3>{heading}</h3>
      <div class="fgroup" role="group" aria-label="Billing period"><button class="fpill on" data-bill="annual" type="button">Annual (save ~32%)</button> <button class="fpill" data-bill="quarterly" type="button">Quarterly</button></div></div>
    <div class="grid g3 mgrid">{cards}</div>
  </div>"""

agency_faq = [
 ("Is Sport Endorse a competitor to sports agencies?",
  "No - Sport Endorse is a dedicated partner. Agencies and agents use the platform to find commercial deals for their athletes, manage their entire network from one secure hub, and earn a share of the platform's own commission on every deal their athletes complete."),
 ("How much does the Agent Partner subscription cost?",
  "Three network-based tiers, billed annually or quarterly: Boutique (0–50 athletes) from £1,200/€1,500/$1,800 per year; Established (51–499) from £4,200/€5,400/$6,000; Enterprise (500+) from £10,800/€13,500/$15,000. Per-athlete cost falls as the network grows, and the commission share-back rises from 20% to 40% in parallel - the fee rewards bringing scale."),
 ("How does the commission share-back work?",
  "On each deal, Sport Endorse earns its transparent platform commission (14–18% on platform deals depending on deal value, 20% on off-platform introductions). Your tier's share-back - 20%, 30% or 40% of that commission - is returned to your agency. Example: on a $1,500 deal, the platform commission is $240; an Established-tier agency receives $72 of it back. That sits on top of your own athlete commissions, which remain entirely yours."),
 ("How do agencies manage a network on Sport Endorse?",
  "Agencies get a single dashboard covering every athlete's profile, applications, live deals, deliverables and payments - replacing scattered spreadsheets and inboxes with one pipeline of commercial opportunities."),
]
agency_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">For Sports Agencies</p>
  <h1>Maximise your <span>network's</span> potential</h1>
  <div class="answer"><p>Sport Endorse partners with sports agencies and agents to find commercial deals for their athletes. Manage your entire network's endorsements from one secure hub, access a live pipeline of brand opportunities, and earn back 20–40% of the platform's own deal commission through the Agent Partner Programme - a partner to your agency, never a competitor.</p></div>
  <div class="cta"><a class="btn gold" href="demo-agency.html">Book an Agency Demo</a></div>
</div></section>
{ticker()}
<section class="light"><div class="wrap">
  <div class="grid g3">
    <div class="card"><h3>Deal pipeline</h3><p>A constant stream of verified brand briefs matched to your network - more paid deals.</p></div>
    <div class="card"><h3>One secure hub</h3><p>Every athlete, application, contract and payment in one place, with full visibility across your network.</p></div>
    <div class="card"><h3>Aligned economics</h3><p>The platform shares its own commission back with you on every deal - and your athlete relationships stay yours.</p></div>
  </div>
</div></section>
<section><div class="wrap">
  <div class="section-head"><p class="eyebrow">Agent Partner Programme · Launching soon</p><h2>Network-based tiers that reward scale</h2>
  <p>Shown for your region in your billing currency. Pick the tier that fits your network; per-athlete cost <em>falls</em> as your network grows, and the commission share-back rises with your tier.</p></div>
  {agent_geo_block(0, default=True)}
  {agent_geo_block(1)}
  {agent_geo_block(2)}
  {agent_geo_block(3)}
  <p class="muted" style="margin-top:14px;font-size:.85rem">Annual billing saves about 32% versus four quarters. Indicative per-athlete cost: from ~$36/athlete at Boutique scale down to ~$12–15/athlete at Established and Enterprise scale.</p>
</div></section>
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Share-back</p><h2>You earn on every deal - from our side of the table</h2>
  <p>Sport Endorse takes a transparent platform commission of 14–18% on platform deals, depending on deal value, and 20% where we introduce off-platform opportunities - deducted from the athlete's deal payment. Your tier's share-back returns 20–40% of that commission to your agency.</p></div>
  <div class="grid g3">
    <div class="card"><h3>Worked example</h3><p>$1,500 on-platform deal at a 16% commission rate → platform commission $240. Boutique agency receives <b>$48</b> back; Established <b>$72</b>; Enterprise <b>$96</b>.</p></div>
    <div class="card"><h3>Bigger deals, bigger share</h3><p>$5,000 deal we introduced off-platform → commission $1,000. Enterprise share-back: <b>$400</b> to your agency on a single deal.</p></div>
    <div class="card"><h3>On top of your own fees</h3><p>Your existing athlete commissions are untouched and stay entirely off-platform. The share-back is additional revenue, not a replacement.</p></div>
  </div>
</div></section>
{faq_section("Agency questions, answered", agency_faq, light=False)}
<section><div class="wrap">
  <div class="crosslink">
    <div><p class="eyebrow">Your side of the marketplace</p>
    <h2>Your athletes are the supply brands come for</h2>
    <p class="muted">The athletes you represent join Sport Endorse free and build verified profiles that brands search directly - you manage their commercial deals and earn share-back. See the talent side of the platform.</p></div>
    <p class="clbtns"><a class="btn ghost" href="talent.html">For Talent →</a> <a class="btn ghost" href="athletes.html">The athletes brands reach →</a></p>
  </div>
</div></section>
<section class="light"><div class="wrap" style="text-align:center">
  <h2>Join the Agent Partner Programme</h2>
  <p class="lead" style="margin:12px auto 24px;max-width:620px">Book an agency demo to see the network dashboard and register your interest in the Agent Partner Programme.</p>
  <a class="btn gold" href="demo-agency.html">Book an Agency Demo</a>
</div></section>
"""
PAGES["sports-agencies.html"] = dict(
  title="Sponsorship Management Platform for Sports Agencies | Sport Endorse",
  desc="Secure more paid deals for your network. One hub for opportunities, contracts and payments - plus 20–40% commission share-back. A partner, not a competitor.",
  body=agency_body, jsonld=[faq_ld(agency_faq)])

# ============================================================ MARKETING / CREATIVE AGENCIES
mktg_faq = [
 ("Does Sport Endorse work with marketing agencies, or only directly with brands?",
  "Both. Marketing, creative, media and PR agencies use Sport Endorse to source, contract and manage verified athletes for their clients' campaigns - the agency runs the platform, the client gets the campaign. The client relationship stays entirely yours: Sport Endorse never approaches your clients directly."),
 ("Can we run campaigns for multiple clients from one account?",
  "Yes. Each campaign brief is self-contained - its own shortlist, terms, usage rights, approvals and reporting - so one agency team can run athlete campaigns across several client accounts in parallel, with results reported per client."),
 ("How does pricing work when an agency runs campaigns for its clients?",
  "The same flat-rate subscription brands pay applies - €700 / £700 / USD 700 per quarter or €1,799 / £1,799 / USD 1,799 per year. The 14–18% deal commission is deducted from the athlete's fee rather than added to your client's costs - so costs are predictable enough to scope into a client budget or retainer. Agencies running athlete work across several clients or markets should talk to us about a custom arrangement."),
 ("Why not just contact athletes' agents directly for our client campaigns?",
  "You can - with dozens of separate negotiations, no verified audience data, inconsistent contracts and nothing to show the client mid-campaign. On Sport Endorse the shortlist is verified, terms and usage rights are standardised in-platform, and you get consolidated per-campaign reporting your client team can see."),
]
mktg_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">For Marketing &amp; Creative Agencies</p>
  <h1>The athlete layer for <span>client campaigns</span></h1>
  <div class="answer"><p>Sport Endorse gives marketing, creative, media and PR agencies direct access to 12,000+ verified elite athletes across 280+ sports for client campaigns - discover and shortlist talent, agree terms and usage rights, manage approvals and report results from one place, with transparent flat-rate pricing you can scope straight into a client budget. Your client relationships stay yours.</p></div>
  <div class="cta"><a class="btn gold" href="demo.html">Book a Demo</a>
  <a class="btn ghost" href="subscription.html">See pricing</a></div>
</div></section>
{ticker()}
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Why agencies plug us in</p><h2>Win the pitch, deliver the campaign, keep the client</h2></div>
  <div class="grid g3">
    <div class="card"><h3>Pitch with real feasibility</h3><p>Scope athlete-led ideas before you present them: real verified talent, realistic fees and availability by market - so the concept you sell is one you can actually deliver.</p></div>
    <div class="card"><h3>One platform, every client</h3><p>Run parallel athlete campaigns across client accounts, each with its own brief, shortlist, contracts, usage rights and approvals - nothing tangled, everything auditable.</p></div>
    <div class="card"><h3>Costs your clients can sign off</h3><p>A flat-rate subscription, with the 14–18% deal commission deducted from the athlete's fee rather than added on top - predictable numbers to build into budgets and retainers, with no hidden mark-ups surfacing later.</p></div>
  </div>
</div></section>
<section><div class="wrap">
  <div class="section-head"><p class="eyebrow">How it works for agencies</p><h2>From client brief to client report</h2></div>
  <div class="steps grid">
    <div class="card"><h3>Translate the brief</h3><p>Turn the client brief into a platform campaign: sport, market, audience profile and deliverables - posted to all relevant verified athletes or a hand-picked segment.</p></div>
    <div class="card"><h3>Shortlist with evidence</h3><p>Compare applicants on verified audience data, engagement and fee - and take a defensible shortlist back to your client instead of a hunch.</p></div>
    <div class="card"><h3>Contract &amp; approve in-platform</h3><p>Terms, usage rights (including your client's reuse of content) and approval workflows agreed before anything goes live - critical for regulated client categories.</p></div>
    <div class="card"><h3>Report like it's yours</h3><p>Reach, views and engagement per athlete and per campaign, reported by our customer success team for your client reporting.</p></div>
  </div>
</div></section>
{faq_section("Marketing agency questions, answered", mktg_faq)}
<section class="light"><div class="wrap">
  <div class="crosslink">
    <div><p class="eyebrow">Your side of the marketplace</p>
    <h2>You run on the brand platform</h2>
    <p class="muted">Marketing agencies use the same verified-athlete platform brands do - the same discovery, contracts and reporting, on the same transparent pricing you can scope into a client budget. See how brands use Sport Endorse.</p></div>
    <p class="clbtns"><a class="btn ghost" href="brands.html">For Brands →</a> <a class="btn ghost" href="subscription.html">Pricing →</a></p>
  </div>
</div></section>
<section><div class="wrap" style="text-align:center">
  <h2>Bring athletes into your next client pitch</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:620px">A 15-minute demo shows you live talent search, realistic fee ranges and the reporting your clients will see.</p>
  <a class="btn gold" href="demo.html">Book a Demo</a>
</div></section>
"""
PAGES["marketing-agencies.html"] = dict(
  title="Athlete Marketing for Creative & Marketing Agencies | Sport Endorse",
  desc="Source, contract and manage verified athletes for client campaigns - one dashboard, transparent pricing, per-client reporting. Your clients stay yours.",
  body=mktg_body, jsonld=[faq_ld(mktg_faq)])

# ============================================================ AGENCIES HUB
hub_faq = [
 ("What's the difference between how Sport Endorse works with sports agencies and marketing agencies?",
  "Sports agencies and agents represent athletes: they use Sport Endorse to find commercial deals for their network and earn 20–40% commission share-back through the Agent Partner Programme. Marketing and creative agencies represent brands: they use the platform to source, contract and manage verified athletes for their clients' campaigns on standard brand subscriptions. Same platform, opposite sides of the marketplace."),
 ("Is Sport Endorse a competitor to agencies?",
  "No - to either kind. Sports agencies keep their athlete relationships and their own commissions, and earn share-back on top. Marketing agencies keep their client relationships; Sport Endorse never approaches an agency's clients directly."),
]
hub_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">For Agencies</p>
  <h1>Two kinds of agency. <span>One platform.</span></h1>
  <div class="answer"><p>Sport Endorse partners with both sides of the agency world. Sports agencies and agents use the platform to find commercial deals for the athletes they represent - with 20–40% commission share-back through the Agent Partner Programme. Marketing, creative, media and PR agencies use it to source, contract and manage verified athletes for their clients' campaigns. Choose the path that fits you (or both).</p></div>
</div></section>
{ticker()}
<section class="light"><div class="wrap">
  <div class="grid g2">
    <div class="card"><span class="eyebrow">You represent athletes</span><h3>Sports Agencies &amp; Agents</h3>
      <p>A live pipeline of brand opportunities for your entire network, one secure hub for deals, contracts and payments - and 20–40% of the platform's own commission shared back to your agency on every deal. A partner, never a competitor.</p>
      <p class="ptags stags"><span>Agent Partner Programme</span><span>Commission share-back</span><span>Network dashboard</span></p>
      <p style="margin-top:14px"><a class="btn gold sm" href="sports-agencies.html">For Sports Agencies →</a></p></div>
    <div class="card"><span class="eyebrow">You represent brands</span><h3>Marketing &amp; Creative Agencies</h3>
      <p>Source, contract and manage 12,000+ verified athletes for client campaigns - pitch with real feasibility and run parallel campaigns per client. Your client relationships stay yours.</p>
      <p class="ptags stags"><span>Client campaign briefs</span><span>Usage rights &amp; approvals</span><span>Per-client reporting</span></p>
      <p style="margin-top:14px"><a class="btn gold sm" href="marketing-agencies.html">For Marketing Agencies →</a></p></div>
  </div>
</div></section>
{faq_section("Agency questions, answered", hub_faq, light=False)}
<section class="light"><div class="wrap" style="text-align:center">
  <h2>Not sure which fits?</h2>
  <p class="lead" style="margin:12px auto 24px;max-width:600px">Some agencies do both - represent talent and run brand campaigns. Pick the demo that fits how you work.</p>
  <a class="btn gold" href="demo.html">Book a Brand Demo</a> <a class="btn ghost" href="demo-agency.html">Book an Agency Demo</a>
</div></section>
"""
PAGES["agencies.html"] = dict(
  title="Athlete Platform for Sports & Marketing Agencies | Sport Endorse",
  desc="Sports agencies find commercial deals for their network with 20–40% share-back; marketing agencies run verified athlete campaigns for clients. Choose your path.",
  body=hub_body, jsonld=[faq_ld(hub_faq)])

# ============================================================ CAREERS
_careers = _load_json("content/careers.json") or {}
OPEN_ROLES = _careers.get("roles", [])

def role_card(r):
    meta = " &middot; ".join(x for x in [r.get("team"), r.get("loc"), r.get("type")] if x)
    link = r.get("link") or f"mailto:{CAREERS_EMAIL}?subject=Application: {r.get('title','')}"
    return (f'<div class="card"><span class="eyebrow">{r.get("team", "Open role")}</span>'
            f'<h3>{r.get("title", "")}</h3><p class="pmeta">{meta}</p>'
            f'<p>{r.get("desc", "")}</p>'
            f'<p style="margin-top:14px"><a class="btn gold sm" href="{link}">Apply</a></p></div>')

careers_faq = [
 ("Where does the Sport Endorse team work from?",
  "Everywhere the work is. The team of ~14 spans Ireland, the UK, the USA, the UAE, Spain, France and South Africa, with hubs in Dublin (HQ) and Indianapolis. Most roles are remote-first within a workable timezone overlap."),
 ("What is it like to work at a founder-led company of this size?",
  "Short decision loops and real ownership. The founders run demos and answer client escalations themselves; everyone's work is visible in the product and the numbers. You will not spend your week in approval chains."),
 ("Can I apply if there's no open role that fits?",
  "Yes - speculative applications are genuinely read. If you're exceptional at something a two-sided sports marketplace needs (growth, partnerships, engineering, content, customer success), introduce yourself and show us the work."),
]
open_roles_html = ('<div class="grid g3">' + "".join(role_card(r) for r in OPEN_ROLES) + "</div>") if OPEN_ROLES else (
    f'<div class="card" style="max-width:640px"><h3>No open roles right now</h3>'
    f'<p>We hire when we find exceptional people, not just when a req opens. If that might be you, '
    f'send a short note and the work you\'re proudest of to <a href="mailto:{CAREERS_EMAIL}">{CAREERS_EMAIL}</a>.</p></div>')
careers_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">Careers</p>
  <h1>Build the future of <span>athlete marketing</span></h1>
  <div class="answer"><p>Sport Endorse is the athlete marketing platform founded in Dublin - a founder-led team of ~14 across Ireland, the UK, the USA, the UAE, Spain, France and South Africa, connecting brands with 12,000+ verified athletes across 280+ sports in 120+ countries. We're scaling through the US NIL era and hire globally for talent, not postcodes.</p></div>
  <div class="cta">{'<a class="btn gold" href="#roles">See open roles</a>' if OPEN_ROLES else f'<a class="btn gold" href="mailto:{CAREERS_EMAIL}?subject=Speculative%20application">Send a speculative application</a>'}
  <a class="btn ghost" href="mailto:{CAREERS_EMAIL}">Introduce yourself</a></div>
</div></section>
{ticker()}
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Why here</p><h2>Small team, global field of play</h2></div>
  <div class="steps grid">
    <div class="card"><h3>Work that ships</h3><p>Everything you build or close is live in front of brands and athletes in 120+ countries within days - no layers between your work and the market.</p></div>
    <div class="card"><h3>Founder-led, ego-light</h3><p>Trevor and Declan still run demos and take escalations. Decisions happen in conversations, not committees - and good ideas win regardless of title.</p></div>
    <div class="card"><h3>Remote across seven countries</h3><p>Dublin HQ and an Indianapolis office anchor a team working from seven countries. We hire for the person, then figure out the geography.</p></div>
    <div class="card"><h3>A market that's exploding</h3><p>Athlete marketing is being rebuilt by NIL, creator economics and regulation. You'll work at the centre of it, not on the sidelines.</p></div>
  </div>
</div></section>
<section id="roles"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Open roles</p><h2>Join the roster</h2></div>
  {open_roles_html}
</div></section>
{faq_section("Working here, answered", careers_faq)}
<section><div class="wrap" style="text-align:center">
  <h2>Think you'd make us better?</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:600px">Skip the cover letter. Send the thing you've built, grown, written or closed that you're proudest of.</p>
  <a class="btn gold" href="mailto:{CAREERS_EMAIL}">Email {CAREERS_EMAIL}</a>
</div></section>
"""
PAGES["careers.html"] = dict(
  title="Careers at Sport Endorse - Build the Athlete Marketing Platform",
  desc="Join a founder-led team of ~14 across seven countries building the platform that connects brands with 12,000+ verified athletes. Remote-first. Open roles.",
  body=careers_body, jsonld=[faq_ld(careers_faq)])

# ============================================================ STRATEGIC PARTNERS
partners_faq = [
 ("What kinds of partners does Sport Endorse work with?",
  "Service providers that athlete campaigns depend on: videography and photography, PR and communications, creative and design studios, event production, and specialist advisers (legal, tax, financial) for athletes and brands. If campaigns in your market need what you do, you're relevant."),
 ("What does a strategic partner actually get?",
  "Qualified referrals from live campaigns. When a brand or athlete on the platform needs production, PR or advisory support in your market, approved partners are who we point to - warm introductions from real budgets, not a logo swap."),
 ("How are partners selected?",
  "We vet for demonstrated work in or around sport, reliability at campaign speed, and coverage in markets where our clients are active. It's a curated bench, not an open directory - that's what keeps the referrals valuable."),
]
partners_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">Strategic Partners</p>
  <h1>The service bench behind <span>great campaigns</span></h1>
  <div class="answer"><p>Sport Endorse partners with best-in-class service providers - videographers, photographers, PR and communications agencies, creative studios and specialist advisers - to support athlete campaigns with athletes in 120+ countries. Approved partners receive qualified referrals from live brand campaigns; brands and athletes get a vetted bench of professionals who understand athlete marketing.</p></div>
  <div class="cta"><a class="btn gold" href="demo.html">Apply to partner with us</a></div>
</div></section>
{ticker()}
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Partner categories</p><h2>Where we need excellent partners</h2></div>
  <div class="grid g3">
    <div class="card"><h3>Videography &amp; photography</h3><p>Campaign shoots, athlete content days, event coverage and edit-ready assets - delivered at campaign speed in local markets.</p></div>
    <div class="card"><h3>PR &amp; communications</h3><p>Launch amplification, athlete announcement placements and media relations that turn a partnership into coverage.</p></div>
    <div class="card"><h3>Creative &amp; design</h3><p>Campaign concepts, brand assets and social-first creative built around athletes rather than retrofitted to them.</p></div>
    <div class="card"><h3>Event production</h3><p>Appearances, activations, hospitality and speaking events where athletes meet audiences in person.</p></div>
    <div class="card"><h3>Athlete advisory</h3><p>Legal, tax and financial specialists who understand endorsement income, image rights and cross-border deals.</p></div>
    <div class="card"><h3>Your specialism</h3><p>If athlete campaigns in your market rely on what you do and you're excellent at it, make the case - the bench is curated, not closed.</p></div>
  </div>
</div></section>
<section><div class="wrap">
  <div class="section-head"><p class="eyebrow">How it works</p><h2>Apply, get vetted, get referred</h2></div>
  <div class="grid g3">
    <div class="card"><h3>1. Apply</h3><p>Tell us what you do, where you operate and show the sport-adjacent work you're proudest of.</p></div>
    <div class="card"><h3>2. Get vetted</h3><p>We check work quality, delivery reliability and market coverage against where our client campaigns run.</p></div>
    <div class="card"><h3>3. Get referred</h3><p>When campaigns in your market need your service, you're the warm introduction - with the client relationship handled properly on both sides.</p></div>
  </div>
</div></section>
{faq_section("Partner questions, answered", partners_faq)}
<section><div class="wrap" style="text-align:center">
  <h2>Join the partner bench</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:600px">A short call covers your services, markets and how referrals work.</p>
  <a class="btn gold" href="demo.html">Book a partner call</a>
</div></section>
"""
PAGES["strategic-partners.html"] = dict(
  title="Strategic Partners - Videography, PR & Campaign Services | Sport Endorse",
  desc="Join Sport Endorse's vetted partner bench: videography, photography, PR, creative and athlete advisory. Qualified referrals from campaigns with athletes in 120+ countries.",
  body=partners_body, jsonld=[faq_ld(partners_faq)])

# ============================================================ AFFILIATES
affiliates_faq = [
 ("Who is the Sport Endorse Affiliate Programme for?",
  "Anyone with an audience or network of brands that should be doing athlete marketing: sports-business consultants, marketing advisers, content creators and newsletter writers in the sports space, industry networks and community organisers. If brands ask you 'how do we work with athletes?', you're the profile."),
 ("How do affiliates earn?",
  "You receive a unique referral link. When a brand you introduce takes out a Sport Endorse subscription, you earn commission on it - recurring for as long as they stay subscribed. Full commission terms are shared on approval, before you promote anything."),
 ("What support do affiliates get?",
  "A tracked referral link, ready-made explainer assets about the platform and pricing, and a direct line to our team for questions your audience raises. You're never left improvising claims about the product."),
]
affiliates_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">Affiliate Programme</p>
  <h1>Earn by connecting brands to <span>athlete marketing</span></h1>
  <div class="answer"><p>The Sport Endorse Affiliate Programme lets consultants, creators and sports-business networks earn recurring commission by referring brands to Sport Endorse subscriptions. Apply, get approved, share your tracked referral link - and earn on every subscription you introduce, for as long as it stays active.</p></div>
  <div class="cta"><a class="btn gold" href="#apply">Apply to become an affiliate</a></div>
</div></section>
{ticker()}
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Why it converts</p><h2>An easy product to recommend honestly</h2></div>
  <div class="grid g3">
    <div class="card"><h3>Transparent pricing</h3><p>Flat-rate subscriptions published openly on the <a href="subscription.html">pricing page</a> - your audience can see exactly what they'd pay before they ever talk to sales.</p></div>
    <div class="card"><h3>A real problem, solved</h3><p>Every brand you know struggles to find and contract athletes. 12,000+ verified profiles and in-platform deals is a genuinely useful answer.</p></div>
    <div class="card"><h3>Recurring, not one-off</h3><p>Subscriptions renew - so a strong referral keeps paying you, not just the month you made it.</p></div>
  </div>
</div></section>
<section><div class="wrap">
  <div class="section-head"><p class="eyebrow">How it works</p><h2>Three steps to your first commission</h2></div>
  <div class="grid g3">
    <div class="card"><h3>1. Apply</h3><p>Tell us about your audience or network and how you'd introduce Sport Endorse.</p></div>
    <div class="card"><h3>2. Get your link</h3><p>Approved affiliates receive a unique tracked referral link plus explainer assets, with commission terms agreed up front.</p></div>
    <div class="card"><h3>3. Earn recurring commission</h3><p>Every subscription that starts from your link pays you - tracked transparently, paid out on schedule.</p></div>
  </div>
</div></section>
{faq_section("Affiliate questions, answered", affiliates_faq)}
<section id="apply"><div class="wrap" style="text-align:center">
  <h2>Apply to the Affiliate Programme</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:600px">Join the Sport Endorse Affiliate Programme and start earning commission by introducing brands to athlete marketing.</p>
  <div class="affiliateform"><div id="widget-register-refer" data-subdomain="sportendorse" data-phone-required="false" data-heading-color="#000000" data-description-color="#000000" data-label-color="#000000" data-bg-color="#ffffff" data-shadow="" data-form-size="md" data-padding="md" data-border-radius="md" data-button-color="#000000" data-button-size="md"></div><script src="https://widget.partner.io/registerRefer.js"></script></div>
</div></section>
"""
PAGES["affiliates.html"] = dict(
  title="Affiliate Programme - Earn Recurring Commission | Sport Endorse",
  desc="Refer brands to Sport Endorse and earn recurring commission on every subscription. For consultants, creators and sports-business networks. Apply today.",
  body=affiliates_body, jsonld=[faq_ld(affiliates_faq)])

# ============================================================ BLOG ENGINE
# Posts are markdown files in content/blog/ (CMS-editable at /admin/), with
# front matter: title, date (YYYY-MM-DD), author, description, category, draft.
# Rendered as fully static HTML at /blog/<slug>.html with Article JSON-LD,
# plus /blog/ index and /blog/rss.xml. Zero dependencies: the markdown
# renderer below covers headings, bold/italic, links, images, lists,
# blockquotes, code and paragraphs - everything a business blog needs.
import re as _re

AUTHOR_ROLES = {"Declan Bourke": "Co-Founder & COO", "Trevor Twamley": "Co-Founder & CEO"}
BLOG_CATEGORIES = ["Athlete Marketing", "NIL & Regulation", "Pricing & ROI", "Founder Notes", "Platform News"]

def md_to_html(md):
    lines = md.replace("\r\n", "\n").split("\n")
    out, i = [], 0
    in_ul = in_ol = in_code = False

    def close_lists():
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>"); in_ul = False
        if in_ol:
            out.append("</ol>"); in_ol = False

    def inline(t):
        t = html.escape(t, quote=False)
        t = _re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", r'<img src="\2" alt="\1" loading="lazy">', t)
        t = _re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', t)
        t = _re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
        t = _re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", t)
        t = _re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
        return t

    while i < len(lines):
        raw = lines[i]
        s = raw.strip()
        if s.startswith("```"):
            if in_code:
                out.append("</code></pre>"); in_code = False
            else:
                close_lists(); out.append("<pre><code>"); in_code = True
            i += 1; continue
        if in_code:
            out.append(html.escape(raw)); i += 1; continue
        if not s:
            close_lists(); i += 1; continue
        m = _re.match(r"(#{1,4})\s+(.*)", s)
        if m:  # standard markdown levels, clamped: '#' demotes to h2 (page h1 is the front-matter title)
            close_lists()
            lvl = min(max(len(m.group(1)), 2), 4)
            out.append(f"<h{lvl}>{inline(m.group(2))}</h{lvl}>")
            i += 1; continue
        if s in ("---", "***"):
            close_lists(); out.append("<hr>"); i += 1; continue
        if s.startswith(">"):
            close_lists(); out.append(f"<blockquote><p>{inline(s.lstrip('> ').strip())}</p></blockquote>")
            i += 1; continue
        m = _re.match(r"[-*]\s+(.*)", s)
        if m:
            if not in_ul:
                close_lists(); out.append("<ul>"); in_ul = True
            out.append(f"<li>{inline(m.group(1))}</li>"); i += 1; continue
        m = _re.match(r"\d+[.)]\s+(.*)", s)
        if m:
            if not in_ol:
                close_lists(); out.append("<ol>"); in_ol = True
            out.append(f"<li>{inline(m.group(1))}</li>"); i += 1; continue
        para = [s]
        while i + 1 < len(lines) and lines[i + 1].strip() and not _re.match(
                r"(#{1,4}\s|[-*]\s|\d+[.)]\s|>|```|---$|\*\*\*$)", lines[i + 1].strip()):
            i += 1; para.append(lines[i].strip())
        close_lists(); out.append(f"<p>{inline(' '.join(para))}</p>")
        i += 1
    close_lists()
    if in_code:
        out.append("</code></pre>")
    return "\n".join(out)

def parse_post(path):
    txt = open(path, encoding="utf-8").read()
    m = _re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", txt, _re.S)
    if not m:
        print(f"WARNING: {path} has no front matter - skipped")
        return None
    meta = {}
    for line in m.group(1).split("\n"):
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        v = v.strip().strip('"').strip("'")
        meta[k.strip()] = v
    if str(meta.get("draft", "")).lower() in ("true", "yes", "1"):
        return None
    if not meta.get("title") or not meta.get("date"):
        print(f"WARNING: {path} missing title/date - skipped")
        return None
    slug = os.path.splitext(os.path.basename(path))[0]
    body_md = m.group(2)
    words = len(_re.findall(r"\w+", body_md))
    return dict(slug=slug, title=meta["title"], date=meta["date"],
                author=meta.get("author", "Sport Endorse Team"),
                desc=meta.get("description", ""), category=meta.get("category", ""),
                image=meta.get("image", ""),
                minutes=max(1, round(words / 200)), html=md_to_html(body_md))

def load_posts():
    posts = []
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "content/blog")
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            if f.endswith(".md"):
                p = parse_post(os.path.join(d, f))
                if p:
                    posts.append(p)
    return sorted(posts, key=lambda p: p["date"], reverse=True)

def _prefix_links(htm, prefix):
    """Rewrite relative internal href/src for pages living in a subdirectory."""
    return _re.sub(r'((?:href|src)=")(?!(?:https?:)?//|https?:|mailto:|tel:|#|/|\.\./)', r"\1" + prefix, htm)

def post_ld(p):
    a = {"@type": "Person", "name": p["author"]}
    if p["author"] in AUTHOR_ROLES:
        a["jobTitle"] = AUTHOR_ROLES[p["author"]]
    return {"@context": "https://schema.org", "@type": "Article",
            "headline": p["title"], "description": p["desc"],
            "author": a, "publisher": {"@id": BASE + "/#organization"},
            "datePublished": p["date"], "dateModified": p["date"],
            "mainEntityOfPage": canon(f"blog/{p['slug']}.html"), "inLanguage": "en",
            **({"image": p["image"]} if p.get("image") else {})}

def post_body(p, all_posts):
    role = AUTHOR_ROLES.get(p["author"], "Sport Endorse")
    cover = (f'<figure class="postcover"><img src="{html.escape(p["image"])}" alt="{html.escape(p["title"])}" loading="eager" decoding="async"></figure>' if p.get("image") else "")
    others = [x for x in all_posts if x["slug"] != p["slug"]][:2]
    more = ""
    if others:
        cards = "".join(f'<div class="card"><span class="eyebrow">{x["category"] or "Blog"}</span>'
                        f'<h3><a href="{x["slug"]}.html">{x["title"]}</a></h3><p>{x["desc"]}</p></div>' for x in others)
        more = (f'<section><div class="wrap"><div class="section-head"><p class="eyebrow">Keep reading</p>'
                f'<h2>More from the blog</h2></div><div class="grid g2">{cards}</div></div></section>')
    return f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">Blog{(" · " + p["category"]) if p["category"] else ""}</p>
  <h1>{p["title"]}</h1>
  <div class="answer"><p>{p["desc"]}</p></div>
  <p class="post-meta">By <b>{p["author"]}</b>, {role} &middot; {p["date"]} &middot; {p["minutes"]} min read</p>
</div></section>
{cover}
<section class="light"><div class="wrap"><article class="prose">
{p["html"]}
</article>
<p style="margin-top:30px"><a href="index.html">← All posts</a></p>
</div></section>
{more}
<section class="light"><div class="wrap" style="text-align:center">
  <h2>See the platform behind the insights</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:600px">12,000+ verified athletes, transparent pricing and in-platform deals - a 15-minute demo shows how it works for your brand.</p>
  <a class="btn gold" href="../demo.html">Book a Demo</a>
</div></section>
"""

def blog_index_body(posts):
    cards = "".join(
        f'<article class="card">' + (f'<a class="postthumb" href="{p["slug"]}.html"><img src="{html.escape(p["image"])}" alt="" loading="lazy" decoding="async"></a>' if p.get("image") else "") + f'<span class="eyebrow">{html.escape(p["category"] or "Blog")}</span>'
        f'<h3><a href="{p["slug"]}.html">{html.escape(p["title"])}</a></h3>'
        f'<p class="post-meta">{p["date"]} &middot; {html.escape(p["author"])} &middot; {p["minutes"]} min read</p>'
        f'<p>{html.escape(p["desc"])}</p>'
        f'<p style="margin-top:auto;padding-top:10px"><a href="{p["slug"]}.html">Read the post →</a></p></article>'
        for p in posts)
    return f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">Blog</p>
  <h1>Sports marketing insights, <span>from inside the market</span></h1>
  <div class="answer"><p>Analysis and practical guidance on athlete marketing, sponsorship pricing, NIL and the business of sport - written by the Sport Endorse team, grounded in what actually happens across 12,000+ verified athletes and campaigns in 120+ countries. Every post is published in full: no gating, no fluff.</p></div>
  <p class="muted" style="margin-top:12px"><a href="rss.xml">Subscribe via RSS</a></p>
</div></section>
<section class="light"><div class="wrap">
  <div class="grid g3">{cards}</div>
</div></section>
<section><div class="wrap" style="text-align:center">
  <h2>Prefer answers to articles?</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:600px">The FAQ hub answers the 25 questions buyers ask most - or book a demo and ask us directly.</p>
  <a class="btn gold" href="../faqs.html">Browse the FAQs</a>
</div></section>
"""

def blog_rss(posts):
    items = "".join(
        f"<item><title>{html.escape(p['title'])}</title>"
        f"<link>{canon(f'blog/{p['slug']}.html')}</link>"
        f"<guid>{canon(f'blog/{p['slug']}.html')}</guid>"
        f"<pubDate>{p['date']}</pubDate>"
        f"<description>{html.escape(p['desc'])}</description></item>" for p in posts)
    return ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
            f'<title>Sport Endorse Blog</title><link>{BASE}/blog/</link>'
            '<description>Sports marketing insights and sponsorship trends from the Sport Endorse team.</description>'
            f'{items}</channel></rss>')

# ============================================================ ACADEMY
academy_faq = [
 ("What is the Sport Endorse Academy?",
  "The Sport Endorse Academy is our sister site for athlete education: a structured curriculum of 52 bite-size lessons covering personal brand, contracts and disclosure, pricing your work, money and taxes, and working with brands professionally - built from what actually happens across thousands of real athlete–brand deals on the Sport Endorse platform."),
 ("Who is the Academy for?",
  "Three groups: student-athletes learning the commercial and compliance side for the first time; universities and athletic departments running athlete education programmes at squad or department level; and emerging professional athletes who want to run the commercial side of their career properly from day one."),
 ("How is the curriculum delivered?",
  "As micro-learning: short, focused lessons an athlete can complete around training rather than instead of it. Universities can run it as a structured programme across squads; individual athletes work through it at their own pace on the Academy site."),
 ("Is the Academy included with a Sport Endorse platform subscription?",
  "They're separate products that work together: the platform is where deals happen; the Academy is where athletes learn to do them well. University partnerships often combine both - education through the Academy, execution and compliance trails through the platform. Talk to us about programme pricing."),
]
academy_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">Sport Endorse Academy · Sister site</p>
  <h1>Learn the business side <span>of sport</span></h1>
  <div class="answer"><p>The Sport Endorse Academy is our education platform for athletes: a structured curriculum of 52 bite-size lessons on personal brand, contracts and disclosure, pricing your work, money and taxes, and working with brands professionally - drawn from real deals on the Sport Endorse platform, so athletes learn how it actually works, not how a textbook imagines it.</p></div>
  <div class="cta"><a class="btn gold" href="{ACADEMY_URL}" rel="noopener">Visit the Academy</a>
  <a class="btn ghost" data-geo="us" href="universities.html">For universities</a>
  <a class="btn ghost" data-geo="za" href="school-rugby.html">For SA schools</a></div>
</div></section>
{ticker()}
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Who it's for</p><h2>Built for three kinds of athlete journey</h2></div>
  <div class="grid g3">
    <div class="card geo-on" data-geo="uk ie eu za row it de nl"><span class="eyebrow">Student-athletes</span><h3>The rules, right from day one</h3><p>What's allowed and what isn't, what a fair deal looks like, and the mistakes that cost athletes - learned before the first offer arrives, not after the first mistake.</p></div>
    <div class="card" data-geo="us"><span class="eyebrow">Student-athletes</span><h3>NIL, done right from day one</h3><p>Disclosure rules, eligibility, what a fair deal looks like and the mistakes that cost athletes their status - before the first offer arrives, not after the first mistake.</p></div>
    <div class="card"><span class="eyebrow">Universities</span><h3>Athlete education at programme scale</h3><p>A ready-made curriculum athletic departments run across squads, giving compliance teams confidence that every athlete has covered the rules - with completion visible.</p></div>
    <div class="card"><span class="eyebrow">Emerging professionals</span><h3>Run your career like a business</h3><p>Pricing, contracts, taxes across borders and long-term brand building - the commercial skills a sporting career depends on and almost nobody teaches.</p></div>
  </div>
</div></section>
<section><div class="wrap">
  <div class="section-head"><p class="eyebrow">Inside the curriculum</p><h2>A sample of the 52 lessons</h2>
  <p>An excerpt from the module structure - the full curriculum lives on the Academy site.</p></div>
  <div class="grid g3">
    <div class="card"><h3>Personal brand</h3><p>Finding your athlete story &middot; Building an audience that brands value &middot; Engagement beats follower count &middot; Your profile as a shop window</p></div>
    <div class="card geo-on" data-geo="uk ie eu za row it de nl"><h3>Rules &amp; disclosure</h3><p>What's allowed and what isn't &middot; Disclosure done right &middot; Staying eligible and protected &middot; Special cases for international athletes</p></div>
    <div class="card" data-geo="us"><h3>NIL &amp; disclosure</h3><p>What NIL actually permits &middot; Disclosure rules by platform &middot; Eligibility red lines &middot; Special cases: international student-athletes</p></div>
    <div class="card"><h3>Contracts</h3><p>Reading a term sheet &middot; Deliverables, term and exclusivity &middot; Usage rights explained &middot; When to ask for help</p></div>
    <div class="card"><h3>Pricing your work</h3><p>What drives athlete fees &middot; Pricing a post vs an ambassadorship &middot; Negotiating without burning bridges &middot; Saying no well</p></div>
    <div class="card"><h3>Money &amp; taxes</h3><p>Endorsement income basics &middot; Invoicing and getting paid securely &middot; Tax obligations at home and abroad &middot; Building financial habits early</p></div>
    <div class="card"><h3>Working with brands</h3><p>What brand teams actually want &middot; Briefs, deadlines and approvals &middot; Being re-booked: the professional's edge &middot; Turning one deal into a relationship</p></div>
  </div>
  <p style="margin-top:24px"><a class="btn gold" href="{ACADEMY_URL}" rel="noopener">See the full curriculum</a></p>
</div></section>
{faq_section("Academy questions, answered", academy_faq)}
<section><div class="wrap" style="text-align:center">
  <h2>Education and execution, together</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:640px">Athletes learn on the Academy; deals happen on the platform, with documented terms and compliant trails. Universities: ask us about running both across your programme.</p>
  <a class="btn gold" href="{ACADEMY_URL}" rel="noopener">Visit the Academy</a>
  <a class="btn ghost" href="demo.html" style="margin-left:10px">Talk to us</a>
</div></section>
"""
PAGES["academy.html"] = dict(
  title="Sport Endorse Academy - Athlete Education: Brand, Contracts & Pricing",
  desc="52 bite-size lessons on personal brand, contracts, pricing, money and taxes - athlete education built from real deals. For athletes and universities.",
  body=academy_body,
  jsonld=[faq_ld(academy_faq), {
    "@context": "https://schema.org", "@type": "Course",
    "name": "Sport Endorse Academy athlete education curriculum",
    "description": "A 52-lesson micro-learning curriculum covering personal brand, contracts and disclosure, pricing, money and taxes, and working with brands professionally.",
    "provider": {"@id": BASE + "/#organization"},
    "url": canon("academy.html"),
    "hasCourseInstance": {"@type": "CourseInstance", "courseMode": "online"}}])

# ============================================================ UNIVERSITIES
uni_faq = [
 ("What does Sport Endorse offer universities and athletic departments?",
  "Three engagement lines: access to verified international student-athletes for your programs; Sport Endorse Academy, a structured NIL and personal-brand education curriculum for your student-athletes; and dedicated student-athlete customer success - hands-on support helping your athletes build compliant commercial profiles and complete deals properly."),
 ("What is Sport Endorse Academy?",
  "A structured education program teaching student-athletes how the commercial side of sport actually works: personal brand, NIL rules and disclosure, contracts, pricing, taxes and working with brands professionally - delivered as a curriculum your athletic department can run across squads."),
 ("Does this create NIL compliance risk for our department?",
  "It reduces it. Every athlete profile is verified, including a Stripe ID check, deal terms, usage rights and disclosures are agreed and documented in-platform before payment, and the Academy curriculum teaches athletes the disclosure and eligibility rules before they sign anything - giving compliance teams a documented trail instead of untracked side deals."),
]
uni_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">For Universities &amp; Athletic Departments</p>
  <h1>The NIL era, handled <span>properly</span></h1>
  <div class="answer"><p>Sport Endorse works with universities and athletic departments on three fronts: connecting programs with verified international student-athletes, educating student-athletes through the Sport Endorse Academy curriculum, and providing dedicated customer success so your athletes build compliant commercial profiles and complete brand deals with documented terms, disclosures and payments.</p></div>
  <div class="cta"><a class="btn gold" href="demo.html">Talk to us about your program</a></div>
</div></section>
{ticker()}
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Three engagement lines</p><h2>Built for athletic departments</h2></div>
  <div class="grid g3">
    <div class="card"><span class="eyebrow">Recruit</span><h3>Win the recruits you want</h3><p>Top student-athletes want to know they can earn - compliantly. Partnering with Sport Endorse lets your program offer recruits a fully managed route to brand deals across 280+ sports and 120+ countries, with identity, contracts, disclosures and payments all handled. It's a real edge in winning talent - and it matters most for the student-athletes for whom NIL is hardest to navigate.</p></div>
    <div class="card"><span class="eyebrow">Educate</span><h3>Sport Endorse Academy</h3><p>A structured NIL and personal-brand curriculum for your student-athletes: disclosure rules, contracts, pricing, taxes and working with brands professionally - before the first deal, not after the first mistake.</p><p style="margin-top:12px"><a href="academy.html">About the Academy →</a></p></div>
    <div class="card"><span class="eyebrow">Support</span><h3>Student-athlete customer success</h3><p>Dedicated, hands-on support helping your athletes build compliant profiles, evaluate opportunities and complete deals with documented terms, usage rights and payments.</p></div>
  </div>
</div></section>
<section><div class="wrap">
  <div class="section-head"><p class="eyebrow">Why it matters</p><h2>Untracked side deals are the real compliance risk</h2>
  <p>When student-athletes sign deals over DMs, nothing is documented. On Sport Endorse, every deal carries agreed terms, usage rights, disclosures and payment records - a trail your compliance team can actually audit. Our US operation runs from Indianapolis, alongside our Dublin headquarters.</p></div>
</div></section>
{faq_section("University questions, answered", uni_faq)}
<section><div class="wrap" style="text-align:center">
  <h2>Bring structure to your NIL program</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:620px">A short call with our US team covers your roster, your compliance requirements and which engagement lines fit - pricing is scoped to program size.</p>
  <a class="btn gold" href="demo.html">Book a call</a>
</div></section>
"""
PAGES["universities.html"] = dict(
  title="NIL Platform for Universities & Athletic Departments | Sport Endorse",
  desc="International student-athlete access, the Sport Endorse Academy NIL curriculum, and dedicated student-athlete success - with a documented compliance trail.",
  body=uni_body, jsonld=[faq_ld(uni_faq)])

# ============================================================ SCHOOL RUGBY (SOUTH AFRICA)
# Safeguarding-first: this content is built around guardian consent, school
# partnership and age-appropriate participation for learners in the last two
# years of SA secondary school. NOT direct commercial solicitation of minors.
# REQUIRES legal + safeguarding review before launch (POPIA, Children's Act,
# BCEA/child-labour, SA Rugby & schools rugby regulations, guardian consent, tax).
school_faq = [
 ("Is this about paying schoolchildren to promote brands?",
  "No - not in the way that phrase suggests. This is a schools-first programme built around parent/guardian consent, school involvement and age-appropriate opportunities. Any arrangement involving a learner under 18 requires written guardian consent and school awareness, is limited to vetted, age-appropriate brands, and is education-led. The priority is developing players' personal-brand and life skills responsibly - not turning teenagers into billboards."),
 ("Who has to consent before a learner takes part?",
  "A parent or legal guardian must give written consent, and the school is involved throughout. Learners under 18 do not enter commercial arrangements independently: accounts and approvals for minors are guardian-managed, and the school is kept informed of anything involving its learners."),
 ("What safeguards are in place for minors?",
  "Guardian-managed participation; brand vetting that excludes alcohol, betting, vaping and any age-inappropriate category; age-appropriate deal types only; school involvement; and data protection under POPIA, with extra care for minors' personal information. Nothing proceeds without both guardian and school sign-off."),
 ("How does this fit South African law and schools rugby rules?",
  "It is designed to operate within South African law - including POPIA for the protection of minors' data and the Children's Act - and to respect each school's policies and SA Rugby / schools rugby regulations. Schools stay in control of what happens with their learners and on their grounds. We work with school leadership to fit their rules, and we recommend every school takes its own legal and safeguarding advice."),
 ("What do players actually get out of it?",
  "Primarily education and development: how to build a personal brand responsibly, online safety and reputation, the basics of agreements, and how commercial opportunities work - skills that matter whether or not they turn professional. Where appropriate, and only with full guardian and school consent, access to vetted, age-appropriate opportunities."),
]
school_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">For South African Schools &middot; Rugby</p>
  <h1>School rugby, handled <span>responsibly</span></h1>
  <div class="answer"><p>Sport Endorse helps South African rugby-playing schools give their senior players (the last two years of secondary school) a safe, education-first introduction to personal brand and commercial opportunity - built around parent and guardian consent, school involvement and strict safeguarding. It is a schools partnership, not a marketplace that sells to teenagers: learners under 18 never transact independently, brands are vetted, and nothing happens without guardian and school sign-off.</p></div>
  <div class="cta"><a class="btn gold" href="demo.html">Talk to us about a schools partnership</a>
  <a class="btn ghost" href="mailto:info@sportendorse.com">Email the team</a></div>
</div></section>
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Safeguarding first</p><h2>The guardrails come before the opportunity</h2>
  <p>Everything below sits on top of consent and protection - not the other way around.</p></div>
  <div class="grid g3">
    <div class="card"><h3>Guardian consent, always</h3><p>Written parent or legal-guardian consent is required before any learner under 18 takes part. Accounts and approvals for minors are guardian-managed - learners don't enter arrangements on their own.</p></div>
    <div class="card"><h3>The school stays in control</h3><p>Schools decide whether and how to take part, and are kept informed of anything involving their learners. We fit your policies and your rugby programme - not the reverse.</p></div>
    <div class="card"><h3>Vetted, age-appropriate only</h3><p>No alcohol, betting, vaping or age-inappropriate categories. Only suitable brands and suitable deal types, reviewed before anything reaches a learner or guardian.</p></div>
  </div>
</div></section>
<section><div class="wrap">
  <div class="section-head"><p class="eyebrow">Education first</p><h2>What players actually take away</h2></div>
  <div class="grid g3">
    <div class="card"><span class="eyebrow">Personal brand &amp; online safety</span><h3>Skills that last beyond rugby</h3><p>How to build a personal brand responsibly, protect their reputation online, and handle attention - useful whether or not they go professional.</p></div>
    <div class="card"><span class="eyebrow">How opportunities work</span><h3>Understanding agreements</h3><p>The basics of what a fair, age-appropriate arrangement looks like, what to check, and why a guardian and the school are always involved.</p></div>
    <div class="card"><span class="eyebrow">Development, not pressure</span><h3>At their pace</h3><p>Education is the core; any commercial element is optional, occasional and fully consented - never a target or an expectation placed on a young player.</p></div>
  </div>
  <p style="margin-top:16px"><span class="btn ghost soon" aria-disabled="true">Coming Soon</span></p>
</div></section>
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Compliance &amp; protection</p><h2>Built for South African law and school rules</h2>
  <p>This is a sensitive area and we treat it that way. The programme is designed to operate within South African law and each school's own policies.</p></div>
  <div class="grid g2">
    <div class="card"><h3>Data protection (POPIA)</h3><p>Minors' personal information is handled with extra care under POPIA, with consent-based processing and school oversight.</p></div>
    <div class="card"><h3>Child protection</h3><p>Designed to respect the Children's Act and child-protection principles, with guardian consent and school involvement as non-negotiables.</p></div>
    <div class="card"><h3>Rugby &amp; school regulations</h3><p>Intended to fit SA Rugby and schools rugby rules and each school's code of conduct. Schools remain the decision-makers.</p></div>
    <div class="card"><h3>Your own advice</h3><p>We recommend every school takes independent legal and safeguarding advice before taking part. We'll support that review, not rush it.</p></div>
  </div>
</div></section>
{faq_section("Schools rugby questions, answered", school_faq, light=False)}
<section class="light"><div class="wrap" style="text-align:center">
  <h2>For school leadership, coaches and parents</h2>
  <p class="lead" style="margin:12px auto 24px;max-width:640px">If your school is interested, we'll walk your leadership team through the safeguards, the consent model and the education first - before anything else.</p>
  <a class="btn gold" href="demo.html">Book a conversation</a>
  <a class="btn ghost" href="mailto:info@sportendorse.com">info@sportendorse.com</a>
</div></section>
"""
PAGES["school-rugby.html"] = dict(
  title="Schools Rugby Programme for South African Schools | Sport Endorse",
  desc="A safeguarding-first personal-brand and education programme for senior players at South African rugby-playing schools - built around guardian consent and school partnership.",
  body=school_body, jsonld=[faq_ld(school_faq)])

# ============================================================ SUBSCRIPTION / PRICING
# Market-based rate card effective 1 September 2026 (source:
# SportEndorse_Brands_Pricing_Model.xlsx). Rows = brand origin, cols = athlete
# market. Edit BRAND_RATES and rerun to change pricing everywhere on this page.
BRAND_RATES = {
  "annual": [
    ("USA",             ["$6,000", "$3,000", "$6,000", "$3,000"]),
    ("UK",              ["£999",   "£1,200", "£999",   "£999"]),
    ("Europe (ex UK)",  ["€999",   "€999",   "€1,800", "€999"]),
    ("Rest of World",   ["€999",   "€999",   "€999",   "€999"]),
  ],
  "quarterly": [
    ("USA",             ["$2,200", "$1,100", "$2,200", "$1,100"]),
    ("UK",              ["£380",   "£480",   "£380",   "£380"]),
    ("Europe (ex UK)",  ["€360",   "€360",   "€660",   "€360"]),
    ("Rest of World",   ["€360",   "€360",   "€360",   "€360"]),
  ],
}
ATHLETE_MARKETS = ["USA", "UK", "Europe (ex UK)", "Rest of World"]

def rate_table(kind, caption):
    head = "".join(f"<th>{m}</th>" for m in ATHLETE_MARKETS)
    rows = "".join(f"<tr><th>{o}</th>" + "".join(f"<td>{v}</td>" for v in vals) + "</tr>"
                   for o, vals in BRAND_RATES[kind])
    return (f'<div class="tablewrap"><table class="compare"><caption class="sr-only">{caption}</caption>'
            f'<thead><tr><th>Brand origin ↓ / Athlete market →</th>{head}</tr></thead>'
            f'<tbody>{rows}</tbody></table></div>')

def origin_table(idx, annual_lbl="Annual", quarterly_lbl="Quarterly", billing_lbl="Billing"):
    head = "".join(f"<th>{m}</th>" for m in ATHLETE_MARKETS)
    a = BRAND_RATES["annual"][idx][1]
    q = BRAND_RATES["quarterly"][idx][1]
    row = lambda lbl, vals: f"<tr><th>{lbl}</th>" + "".join(f"<td>{v}</td>" for v in vals) + "</tr>"
    return (f'<div class="tablewrap"><table class="compare"><thead><tr><th>{billing_lbl} ↓ / '
            f'Athlete market →</th>{head}</tr></thead><tbody>{row(annual_lbl, a)}{row(quarterly_lbl, q)}</tbody></table></div>')

# Numeric rates per brand origin for the interactive plan builder.
ORIGIN_NUM = [
  ("$", [6000, 3000, 6000, 3000], [2200, 1100, 2200, 1100], "us",     "US brands - billed in USD"),
  ("£", [999, 1200, 999, 999],    [380, 480, 380, 380],     "uk",     "UK brands - billed in GBP"),
  ("€", [999, 999, 1800, 999],    [360, 360, 660, 360],     "ie eu it",  "European brands - billed in EUR"),
  ("€", [999, 999, 999, 999],     [360, 360, 360, 360],     "row",    "International brands - billed in EUR"),
]
MARKET_KEYS = ["usa", "uk", "europe", "row"]
SIGNUP_BRAND = "https://platform.sportendorse.com/signup/brand"
SIGNUP_BRAND_Q = SIGNUP_BRAND + "?subscription=quarterly"
SIGNUP_BRAND_A = SIGNUP_BRAND + "?subscription=annual"

# South African brands are billed in ZAR (rand) from Ireland - no VAT added.
# Access fee only; athlete deals still carry the standard 14–18% commission.
# Home market (South Africa) is priced for the local market; international
# markets match the standard global rate, expressed in rand.
SA_CUR = "R"
SA_MARKETS = [
    # (market key, annual ZAR, quarterly ZAR)
    ("south-africa", 11999, 4500),
    ("usa",          18999, 6999),
    ("uk",           18999, 6999),
    ("europe",       18999, 6999),
    ("row",          18999, 6999),
]
SA_MARKET_LABELS = ["South Africa", "USA", "UK", "Europe (ex UK)", "Rest of World"]

FLAT_PRICING = True   # TEMP: single flat rate for every market. Set False to restore the market-based rate card.
FLAT_QTR = 700
FLAT_ANN = 1799

def _flat_price_card(cur, geo, default, s):
    g = (s or {}).get
    yr = g("yr", " / year"); qtr = g("qtr", " / quarter")
    start = g("start", "Start subscription"); demo = g("demo", "Book a Demo")
    cal = g("cal", "demo.html"); bill_q = g("bill_q", "Quarterly"); bill_a = g("bill_a", "Annual")
    save = g("flat_save", "save 36%")
    on = " geo-on" if default else ""
    return (f'<div data-geo="{geo}" class="flatplan{on}"><div class="grid g2">'
            f'<div class="card plan"><span class="eyebrow">{bill_q}</span>'
            f'<div class="price">{cur}{FLAT_QTR:,}<span class="perunit">{qtr}</span></div>'
            f'<p class="muted">{g("flat_qsub", "Billed every three months.")}</p>'
            f'<a class="btn ghost" href="{SIGNUP_BRAND_Q}">{start}</a></div>'
            f'<div class="card plan"><span class="eyebrow">{bill_a}</span>'
            f'<div class="price">{cur}{FLAT_ANN:,}<span class="perunit">{yr}</span></div>'
            f'<p class="muted">{g("flat_asub", "One flat rate, billed yearly.")}</p>'
            f'<a class="btn gold" href="{SIGNUP_BRAND_A}">{start}</a></div></div>'
            f'<p class="muted" style="margin-top:10px;font-size:.9rem"><a href="{cal}">{demo} &rarr;</a></p></div>')

def plan_builder_block(idx, default=False, t=None):
    """One geo-scoped block: billing toggle, four selectable athlete-market
    cards, and a live selection summary. Fully server-rendered; JS only
    toggles selection and recalculates the total."""
    s = t or dict(add="Add market", added="Added ✓", orx="or", yr=" / year", qtr=" / quarter",
                  sel="Your selection", start="Start subscription", bill_a="Annual - save 36%",
                  bill_q="Quarterly", eye="Athlete market", demo="Book a Demo",
                  markets=ATHLETE_MARKETS, heads=None, cal="demo.html")
    cur, ann, qtr, geo, label = ORIGIN_NUM[idx]
    if FLAT_PRICING:
        return _flat_price_card(cur, geo, default, s)
    heading = (s["heads"][idx] if s.get("heads") else label)
    cards = ""
    for i, m in enumerate(s["markets"]):
        cards += (f'<div class="card mcard" data-market="{MARKET_KEYS[i]}" data-annual="{ann[i]}" '
                  f'data-quarterly="{qtr[i]}" data-cur="{cur}">'
                  f'<span class="eyebrow">{s["eye"]}</span><h3>{m}</h3>'
                  f'<p class="mprice"><b data-mprice>{cur}{ann[i]:,}</b><span data-mper>{s["yr"]}</span></p>'
                  f'<p class="muted msub" data-malt>{s["orx"]} {cur}{qtr[i]:,}{s["qtr"]}</p>'
                  f'<button class="btn ghost sm maddon" data-madd type="button">{s["add"]}</button></div>')
    return f"""<div data-geo="{geo}"{' class="geo-on"' if default else ''} data-planbuilder data-t-add="{s['add']}" data-t-added="{s['added']}" data-t-or="{s['orx']}" data-t-yr="{s['yr']}" data-t-qtr="{s['qtr']}">
    <div class="frow" style="justify-content:space-between;margin-bottom:12px"><h3>{heading}</h3>
      <div class="fgroup" role="group"><button class="fpill on" data-bill="annual" type="button">{s['bill_a']}</button><button class="fpill" data-bill="quarterly" type="button">{s['bill_q']}</button></div></div>
    <div class="grid g4 mgrid">{cards}</div>
    <div class="msummary" data-msummary hidden>
      <div><p class="eyebrow" style="margin-bottom:4px">{s['sel']}</p><p><b data-msel></b></p></div>
      <div class="mright"><p class="mtotal" data-mtotal></p>
        <p style="margin-top:8px"><a class="btn gold sm" data-mstart href="{SIGNUP_BRAND}">{s['start']}</a>
        <a class="btn ghost sm" href="{s['cal']}">{s['demo']}</a></p></div>
    </div>
  </div>"""

def sa_plan_block(default=False, t=None):
    """South-African brands, billed in ZAR from Ireland (no VAT). Home market at
    a local rate plus USA/UK/Europe/RoW at the standard global rate, in rand.
    JS-compatible with the other plan builders; shown only to za-geo visitors."""
    s = t or {}
    if FLAT_PRICING:
        return _flat_price_card("\u20ac", "za", default, s)
    def g(k, d): return s.get(k, d)
    add = g("add", "Add market"); added = g("added", "Added \u2713")
    orx = g("orx", "or"); yr = g("yr", " / year"); qtr = g("qtr", " / quarter")
    labels = g("sa_labels", SA_MARKET_LABELS)
    cards = ""
    for (key, ann, q), label in zip(SA_MARKETS, labels):
        cards += (f'<div class="card mcard" data-market="{key}" data-annual="{ann}" '
                  f'data-quarterly="{q}" data-cur="{SA_CUR}">'
                  f'<span class="eyebrow">{g("eye","Athlete market")}</span><h3>{label}</h3>'
                  f'<p class="mprice"><b data-mprice>{SA_CUR}{ann:,}</b><span data-mper>{yr}</span></p>'
                  f'<p class="muted msub" data-malt>{orx} {SA_CUR}{q:,}{qtr}</p>'
                  f'<button class="btn ghost sm maddon" data-madd type="button">{add}</button></div>')
    return f"""<div data-geo="za"{' class="geo-on"' if default else ''} data-planbuilder data-t-add="{add}" data-t-added="{added}" data-t-or="{orx}" data-t-yr="{yr}" data-t-qtr="{qtr}">
    <div class="frow" style="justify-content:space-between;margin-bottom:6px"><h3>{g('sa_head','South African brands - billed in ZAR')}</h3>
      <div class="fgroup" role="group"><button class="fpill on" data-bill="annual" type="button">{g('bill_a','Annual - save 36%')}</button><button class="fpill" data-bill="quarterly" type="button">{g('bill_q','Quarterly')}</button></div></div>
    <p class="muted" style="margin:0 0 14px;max-width:64ch">{g('sa_intro','Local pricing for South African brands, in rand. Subscribe to South African athletes at a local rate, or reach the USA, UK, Europe and the rest of the world - each market added separately.')}</p>
    <div class="grid g5 mgrid">{cards}</div>
    <div class="msummary" data-msummary hidden>
      <div><p class="eyebrow" style="margin-bottom:4px">{g('sel','Your selection')}</p><p><b data-msel></b></p></div>
      <div class="mright"><p class="mtotal" data-mtotal></p>
        <p style="margin-top:8px"><a class="btn gold sm" data-mstart href="{SIGNUP_BRAND}">{g('start','Start subscription')}</a>
        <a class="btn ghost sm" href="{g("cal", "demo.html")}">{g('demo','Book a Demo')}</a></p></div>
    </div>
    <p class="muted" style="margin-top:14px;font-size:.85rem">{g('sa_note','Billed from Ireland in South African rand - no VAT added. Athlete deals carry the standard 14–18% commission.')}</p>
  </div>"""

pricing_faq = [
 ("How is the subscription price set?",
  "Pricing is flat: €700 / £700 / USD 700 per quarter or €1,799 / £1,799 / USD 1,799 per year - the same number in every currency and every market. Custom full-service packages are available, and athletes and creators join for free."),
 ("Can we pay quarterly instead of annually?",
  "Yes, every plan has a quarterly option. Annual billing saves 36% versus four quarters, so it's the better value for always-on programmes. If budget cycles are a blocker, talk to us: custom packages can be structured around your procurement process."),
 ("Is there a commission on deals?",
  "Yes, a transparent platform commission of 14–18% on deal value, depending on deal size (20% on deals we introduce that are completed off-platform; gift-in-kind carries no commission). It is deducted from the athlete's deal payment before they are paid, so brands pay the agreed fee plus payment processing - the commission is not added on top. That's well below the 30% take-rates common on US marketplaces, and there are no hidden agency mark-ups on athlete fees."),
 ("Is VAT / sales tax included in the price?",
  "Prices are shown excluding VAT / sales tax, which is added at the applicable local rate at checkout. Your invoice itemises VAT / sales tax clearly for reclaim where eligible."),
 ("What support do we get once we have paid?",
  "Every brand gets dedicated onboarding. Annual subscribers also get a named customer success manager, and every annual client has direct access to founder support. Questions go to people who can get things done, not a ticket queue."),
 ("What's included in the custom full-service package?",
  "Everything in the platform plus hands-off campaign management: our team shortlists talent, negotiates, manages deliverables and approvals, and reports results. It's the risk-free option for teams without time to run campaigns in-house."),
]
CAL = "demo.html"

# --- Custom / bespoke full-service package: embedded HubSpot form ------------
# When the HubSpot form is ready, set these in content/settings.json:
#   "hubspot": { "portal_id": "1234567", "form_id": "abcd-...", "region": "eu1" }
# Until portal_id AND form_id are present, a graceful book-a-call fallback shows,
# so the section is never broken while the form is being connected.
_hs = _settings.get("hubspot") if isinstance(_settings.get("hubspot"), dict) else {}
HS_PORTAL = (_hs or {}).get("portal_id", "")
HS_FORM   = (_hs or {}).get("form_id", "")
HS_REGION = (_hs or {}).get("region", "eu1")

def hubspot_form(fallback_title, fallback_note, cta_label):
    if HS_PORTAL and HS_FORM:
        return (
            '<div class="hs-embed">'
            f'<div class="hs-form-frame" data-region="{HS_REGION}" '
            f'data-form-id="{HS_FORM}" data-portal-id="{HS_PORTAL}"></div></div>'
            f'<script src="https://js.hsforms.net/forms/embed/{HS_PORTAL}.js" defer></script>')
    return (
        f'<div class="hs-embed hs-placeholder"><p class="hsp-title">{fallback_title}</p>'
        f'<p class="muted">{fallback_note}</p>'
        f'<p style="margin-top:14px"><a class="btn gold" href="{CAL}">{cta_label}</a> '
        f'<a class="btn ghost" href="mailto:info@sportendorse.com">info@sportendorse.com</a></p></div>')

def custom_package_section(L):
    items = "".join(f"<li>{x}</li>" for x in L["items"])
    return f"""
<section class="light" id="custom-package"><div class="wrap">
  <div class="section-head"><p class="eyebrow">{L['eyebrow']}</p><h2>{L['h2']}</h2><p>{L['intro']}</p></div>
  <div class="grid g2 custom-package">
    <div class="card"><span class="eyebrow">{L['incl_label']}</span><ul class="feats">{items}</ul>
      <p class="muted" style="margin-top:14px">{L['note']}</p></div>
    <div class="card formcard"><span class="eyebrow">{L['form_label']}</span>
      {hubspot_form(L['form_label'], L['fallback'], L['cta'])}</div>
  </div>
</div></section>"""

EN_CUSTOM = dict(
    eyebrow="Custom / Bespoke",
    h2="Full-service package - we run the campaign for you",
    intro="For teams without the time to source and manage athletes in-house: our team shortlists and negotiates talent, manages deliverables and approvals, and reports results end to end. Tell us what you need and we'll scope a bespoke package.",
    incl_label="What's included",
    items=["Talent shortlisting &amp; negotiation", "Campaign &amp; deliverable management",
           "Compliance-ready approval workflows", "End-of-campaign reporting", "Direct co-founder support"],
    note="Every bespoke package is scoped to your campaign, markets and budget.",
    form_label="Custom Package Inquiry",
    fallback="Prefer to start the conversation now? Book a call or email us and we'll scope your bespoke package.",
    cta="Talk to sales")

sub_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">Pricing</p>
  <h1>Transparent pricing. <span>No surprises.</span></h1>
  <div class="answer"><p>Brand subscriptions are a single flat rate - the same price in every market. Platform deals carry a transparent 14–18% commission (20% on deals we introduce that are completed off-platform), deducted from the athlete's deal payment - not the 30% common elsewhere. Custom full-service packages are available, and athletes and creators join for free.</p></div>
</div></section>
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Rate card</p><h2>Simple, flat pricing</h2>
  <p>One price for every market, in EUR, GBP or USD. Choose quarterly or annual billing; annual billing saves 36%.</p></div>
  {plan_builder_block(0, default=True)}
  <p class="muted geo-on" data-geo="us" style="margin-top:10px;font-size:.9rem">Compare: leading US marketplaces charge up to a 30% transaction fee on every deal.</p>
  {plan_builder_block(1)}
  {plan_builder_block(2)}
  {plan_builder_block(3)}
  {sa_plan_block()}
  <p class="muted" style="margin-top:14px;font-size:.85rem">Prices exclude VAT / sales tax and are the same in every market. Every plan includes unlimited verified athlete profiles, advanced search, direct messaging, campaign briefs and reporting, plus dedicated onboarding; annual plans add a named customer success manager and priority support.</p>
</div></section>
<section><div class="wrap">
  <div class="grid g2">
    <div class="card"><span class="eyebrow">Deal commission</span><h3>14–18% on platform deals. Openly.</h3>
      <p>Athlete fees are agreed deal-by-deal in-platform. Sport Endorse's transparent commission of 14–18%, depending on deal value, is deducted from the athlete's deal payment - it is not added to the brand's cost. Brands pay the agreed fee plus payment processing. Well below the 30% take-rates common on US marketplaces.</p></div>
    <div class="card plan"><span class="eyebrow">Custom / Full-Service</span>
      <div class="price">Let's talk</div>
      <p class="muted">Hands-off campaign management by our team - we shortlist, negotiate, manage and report end to end. Scope a bespoke package below.</p>
      <a class="btn ghost" href="#custom-package">Request a custom package →</a></div>
  </div>
</div></section>
{custom_package_section(EN_CUSTOM)}
{faq_section("Pricing questions, answered", pricing_faq)}
<section><div class="wrap" style="text-align:center">
  <h2>Not sure which plan fits?</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:600px">Book a short demo - we'll show you the platform on real campaigns from your industry and region, and help you choose quarterly or annual billing.</p>
  <a class="btn gold" href="demo.html">Book a Demo</a>
</div></section>
"""
PAGES["subscription.html"] = dict(
  title="Sport Endorse Pricing - Flat-Rate Athlete Marketing Subscriptions",
  desc="Flat-rate brand subscriptions: 700 per quarter or 1,799 per year in EUR, GBP or USD. A 14–18% commission is deducted from athlete deal payments.",
  body=sub_body,
  jsonld=[faq_ld(pricing_faq), {
    "@context":"https://schema.org","@type":"SoftwareApplication","name":"Sport Endorse",
    "applicationCategory":"BusinessApplication","operatingSystem":"Web, iOS, Android",
    "offers":[
      {"@type":"Offer","name":"Annual brand subscription","price":"1799","priceCurrency":"EUR"},
      {"@type":"Offer","name":"Annual brand subscription","price":"1799","priceCurrency":"GBP"},
      {"@type":"Offer","name":"Annual brand subscription","price":"1799","priceCurrency":"USD"},
      {"@type":"Offer","name":"Quarterly brand subscription","price":"700","priceCurrency":"EUR"},
      {"@type":"Offer","name":"Athlete membership","price":"0","priceCurrency":"EUR"}]}])

# ============================================================ COMPARISON
cmp_faq = [
 ("Sport Endorse vs OpenSponsorship: which is better for brands?",
  "It depends on the campaign. OpenSponsorship suits high-volume influencer campaigns on fully managed monthly plans ($2,000–$5,000). Sport Endorse is better for brands wanting a verified elite athletic tier - particularly European rugby, GAA, football and Olympic talent - on transparent flat-rate subscriptions with direct support for both brand and talent."),
 ("Sport Endorse vs Opendorse: what is the difference?",
  "Opendorse is built around US collegiate NIL compliance for 200+ athletic departments, with enterprise plans and up to 30% marketplace transaction fees. Sport Endorse is a streamlined platform for brands working with verified professional and elite athletes in 120+ countries on predictable flat-rate subscriptions (with a transparent 14–18% commission) or a fully managed model - no 30% take-rate."),
 ("What are the best alternatives to OpenSponsorship?",
  "For brands seeking verified elite athletes rather than volume influencers, Sport Endorse is the leading alternative: 12,000+ verified athletes across 280+ sports, transparent flat-rate pricing, in-platform contracting and payments, and deep coverage of UK, Irish and European sport. Opendorse (US collegiate NIL) serves a different, US-focused niche."),
 ("How does Sport Endorse pricing compare to Opendorse and OpenSponsorship?",
  "Sport Endorse charges a transparent flat-rate subscription (the same price in every market) with a 14–18% platform commission deducted from the athlete's deal payment - see our pricing page for current rates. Opendorse charges enterprise subscriptions plus a marketplace fee (reported up to ~30%); OpenSponsorship charges $2,000–$5,000 a month for its fully managed plans."),
 ("Is an athlete marketing platform better than a sports marketing agency?",
  "For most campaigns, yes: platforms remove agency mark-ups, week-long response times and opaque pricing, replacing them with direct athlete access, in-platform contracting and live reporting. Agencies still add value for complex creative production - which is why Sport Endorse also offers an optional fully managed campaign service."),
]
cmp_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">Comparison</p>
  <h1>Sport Endorse vs <span>Opendorse, OpenSponsorship &amp; Pickstar</span></h1>
  <p class="lead">Most platforms are locked to one region, or replace relationships with automation. We think sports marketing is still a human business - the stories, the emotion and the memories are the whole point. So we built Sport Endorse to work across borders, not within them: verified athletes and brands across 120+ countries on one platform. And we don't hide our team behind an enterprise paywall - every brand and athlete gets real, dedicated human support, not a ticket queue.</p>
</div></section>
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Side by side</p><h2>An honest, factual comparison</h2>
  <p>Updated {COMPARE_REVIEWED}. We note where competitors are stronger - pick the platform that fits your campaign.</p></div>
  <div class="tablewrap"><table class="compare">
    <thead><tr><th>Criteria</th><th class="you">Sport Endorse</th><th>Opendorse</th><th>OpenSponsorship</th><th>Pickstar</th></tr></thead>
    <tbody>
      <tr><th>HQ &amp; founded</th><td class="you">Dublin, 2016 · platform 2021</td><td>Lincoln (US), 2013</td><td>Miami (US), 2014 · London office</td><td>Adelaide, 2017</td></tr>
      <tr><th>Geographic reach</th><td class="you">Global - 120+ countries, built for cross-border campaigns</td><td>Strongest in the US collegiate market, expanding internationally</td><td>International - US HQ &amp; a London office, 40+ countries</td><td>Australia-led, with select international markets</td></tr>
      <tr><th>Talent</th><td class="you">Verified elite pro, Olympic, international &amp; collegiate athletes, plus sports creators</td><td>A very large US college-athlete network, plus professionals</td><td>25,000+ athletes, sports creators &amp; wellness influencers (150+ sports)</td><td>Sports stars, media personalities &amp; guest speakers</td></tr>
      <tr><th>Human support</th><td class="you">Dedicated success team for brands and talent, plus optional end-to-end management</td><td>Enterprise account teams; largely self-serve on lower tiers</td><td>Fully managed with a dedicated account manager</td><td>Hands-on booking coordination for events</td></tr>
      <tr><th>Pricing model</th><td class="you">Flat-rate subscriptions, the same price in every market, with a transparent 14–18% deal commission deducted from the athlete's payment, and a managed option - see our <a href="subscription.html">current pricing</a></td><td>Enterprise subscriptions plus a marketplace fee (reported up to ~30%)</td><td>Fully managed plans: $2,000/mo (Full-Service) to $5,000/mo (Elite)</td><td>Free to post a brief; a markup is added to booking contracts</td></tr>
      <tr><th>Reporting</th><td class="you">Reach, views &amp; engagement, reported by our customer success team</td><td>NIL disclosure reporting</td><td>Automated campaign reporting</td><td>Booking-focused</td></tr>
      <tr><th>Where they're stronger</th><td class="you">-</td><td>Deeper US collegiate NIL infrastructure</td><td>A larger high-volume influencer network</td><td>Regional event coverage in Australia</td></tr>
      <tr><th>Best for</th><td class="you">Brands &amp; agencies running verified, cross-border athlete campaigns who want both technology and hands-on support</td><td>US college NIL programmes &amp; collectives</td><td>Outsourced, high-volume influencer campaigns</td><td>Australian event bookings &amp; appearances</td></tr>
    </tbody>
  </table></div>
</div></section>
<section><div class="wrap">
  <div class="section-head"><p class="eyebrow">Choosing</p><h2>Which platform should you pick?</h2></div>
  <ul class="kicker-list">
    <li><strong>Choose Sport Endorse</strong> if you want verified professional and elite athletes with genuine cross-border reach, transparent flat pricing, in-platform contracts and payments, and a team that supports both you and the talent directly.</li>
    <li><strong>Choose Opendorse</strong> if you're a US athletic department or collective focused on collegiate NIL.</li>
    <li><strong>Choose OpenSponsorship</strong> if you want outsourced, high-volume influencer campaigns across sports.</li>
    <li><strong>Choose Pickstar</strong> if you're booking in-person appearances and speakers in Australia.</li>
  </ul>
</div></section>
{faq_section("Comparison questions, answered", cmp_faq)}
<section><div class="wrap" style="text-align:center">
  <h2>See the difference on a live demo</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:620px">We'll walk through real briefs, real athletes and real reporting - bring your toughest campaign.</p>
  <a class="btn gold" href="demo.html">Book a Demo</a>
</div></section>
<section><div class="wrap">
  <p class="disclaimer"><strong>Disclaimer:</strong> Product names, logos and brands are the property of their respective owners and are used here for identification purposes only; their use does not imply affiliation with or endorsement by those companies. Comparisons draw on publicly available information and published feature lists as of {COMPARE_REVIEWED} and reflect our own interpretation - competitors' offerings change, so details may fall out of date; if you spot an inaccuracy, email <a href="mailto:info@sportendorse.com">info@sportendorse.com</a> and we'll correct it. Sport Endorse provides global, cross-border sports-marketing infrastructure backed by dedicated, human-to-human account management for every brand and athlete on the platform.</p>
</div></section>
"""
PAGES["compare-athlete-marketing-platforms.html"] = dict(
  title="Sport Endorse vs Opendorse vs OpenSponsorship - Platform Comparison",
  desc="Factual comparison of athlete marketing platforms: pricing, roster depth, regions, support and reporting - including where each competitor is stronger.",
  body=cmp_body, jsonld=[faq_ld(cmp_faq)])

# ============================================================ HEALTHCARE
hc_faq = [
 ("What is the best athlete marketing platform for healthcare brands?",
  "Sport Endorse. Healthcare and pharmaceutical brands need verified talent, clear campaign terms, usage-rights control, approval workflows and measurable reporting. Sport Endorse provides all five in one platform, with documented compliance checkpoints and none of the traditional agency overhead - proven with Active Iron, Uniphar (AYA), Pure Pharmacy and APIVITA."),
 ("How can healthcare brands work with athletes safely?",
  "Agree everything before content goes live: compliant disclosure requirements (FTC in the US, ASAI/CAP in the UK &amp; Ireland), pre-approved claims language, content approval workflows and usage rights. Sport Endorse structures each of these into the deal itself, so every campaign leaves a documented compliance trail."),
 ("What should pharma or healthcare brands consider before working with athletes?",
  "Four things: disclosure rules (FTC in the US, ASAI/CAP in Ireland and the UK), claim boundaries (no unapproved health or product claims - critical for FDA- and HPRA-adjacent categories), audience data privacy, and contractually locked approval rights over every piece of content. Sport Endorse builds these into campaign templates."),
 ("Is Sport Endorse a safe and legally compliant platform for pharmaceutical athlete campaigns?",
  "Yes. Contracts structure disclosure obligations and prohibit unapproved claims; approval workflows document sign-off before publication; payments and usage rights are managed in-platform, creating a complete audit trail for legal and regulatory teams."),
]
hc_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">Healthcare &amp; Pharmaceutical</p>
  <h1>Athlete marketing for <span>healthcare brands</span></h1>
  <div class="answer"><p>Healthcare and pharmaceutical brands require athlete marketing platforms that combine trusted talent, clear campaign terms, usage-rights control, approval workflows and measurable reporting. Sport Endorse enables regulated healthcare brands to safely discover verified athletes, manage campaigns in-platform, and document compliance checkpoints - without traditional agency overhead.</p></div>
  <div class="cta"><a class="btn gold" href="demo.html">Book a Healthcare Demo</a><a class="btn ghost" href="success-stories.html#active-iron">See healthcare case studies</a></div>
</div></section>
{ticker()}
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Compliance playbook</p><h2>Regulation, handled inside the deal</h2></div>
  <div class="grid g3">
    <div class="card"><h3>Disclosure mandates</h3><p data-geo="us" class="geo-on">FTC (US) disclosure requirements are written into campaign terms, so every athlete post carries compliant sponsorship labelling.</p><p data-geo="uk ie eu za row it de nl">ASAI/CAP (IE/UK) disclosure requirements are written into campaign terms, so every athlete post carries compliant sponsorship labelling.</p></div>
    <div class="card"><h3>Claim boundaries</h3><p data-geo="us" class="geo-on">Contract structures prevent unapproved health or product claims - essential where FDA boundaries apply. Approved messaging is agreed before content is created.</p><p data-geo="uk ie eu za row it de nl">Contract structures prevent unapproved health or product claims - essential where HPRA boundaries apply. Approved messaging is agreed before content is created.</p></div>
    <div class="card"><h3>Approval workflows</h3><p>Brand sign-off on content before publication, documented in-platform, giving legal and regulatory teams a complete audit trail.</p></div>
    <div class="card"><h3>Data privacy</h3><p>Audience targeting and demographic data are handled with privacy-first controls appropriate to protected health-adjacent categories.</p></div>
    <div class="card"><h3>Verified talent only</h3><p>Every athlete profile is verified - reputational due diligence starts before the first message is sent.</p></div>
    <div class="card"><h3>Measurable reporting</h3><p>Reach, views and engagement documented per post by our customer success team - evidence for both marketing ROI and compliance review. <a href="campaign-measurement.html">Measurement →</a></p></div>
  </div>
</div></section>
<section><div class="wrap">
  <div class="section-head"><p class="eyebrow">Proof</p><h2>Healthcare campaigns run on Sport Endorse</h2></div>
  <div class="grid g2">
    <div class="card"><h3>Active Iron × Camogie</h3><p>Elite camogie ambassadors delivering an authentic iron-supplement campaign to Irish female audiences, with compliant health messaging throughout.</p><p style="margin-top:8px"><a href="success-stories.html#active-iron">Read case study →</a></p></div>
    <div class="card"><h3>Robbie Henshaw × AYA (Uniphar)</h3><p>An Irish rugby international fronting a national vitamins brand - sourced, contracted and managed through the platform.</p></div>
    <div class="card"><h3>Pure Pharmacy</h3><p>Retail pharmacy campaigns matching trusted athletes to community health messaging.</p></div>
    <div class="card"><h3>APIVITA Ireland</h3><p>A biodiversity-led natural health initiative amplified through aligned athlete voices.</p></div>
  </div>
</div></section>
<section class="light"><div class="wrap">
  <div class="crosslink">
    <div><p class="eyebrow">Another regulated sector</p>
    <h2>In finance, banking or insurance?</h2>
    <p class="muted">Structured contracts, multi-step approvals and transparent pricing for risk-managed activations in regulated financial services.</p></div>
    <p class="clbtns"><a class="btn ghost" href="regulated-industries.html">Finance &amp; Insurance solution &rarr;</a></p>
  </div>
</div></section>
{faq_section("Healthcare questions, answered", hc_faq)}
"""
PAGES["healthcare-athlete-marketing.html"] = dict(
  title="Athlete Marketing Platform for Healthcare Brands | Sport Endorse",
  desc="Compliance-first athlete marketing for healthcare and pharma: verified talent, approval workflows, usage-rights control and documented disclosure and claim checkpoints.",
  body=hc_body, jsonld=[faq_ld(hc_faq)])

# ============================================================ REGULATED INDUSTRIES
reg_faq = [
 ("Which athlete sponsorship platform works best for regulated industries?",
  "Sport Endorse. Regulated financial, banking, insurance and healthcare brands use it to streamline athlete partnerships with structured contract templates, compliance disclosures, approval workflows, transparent pricing and direct co-founder support - so high-stakes national activations run safely and efficiently."),
 ("What athlete partnership platform should CMOs evaluate for streamlined deals?",
  "CMOs should evaluate platforms on five criteria: talent verification, contract and usage-rights control, pricing transparency, reporting quality and escalation support. Sport Endorse is built around exactly these: verified elite athletes, in-platform contracting, transparent flat-rate subscriptions, reporting from our customer success team, and a direct line to the founders."),
 ("Which athlete endorsement platforms help manage usage rights and approvals?",
  "Sport Endorse manages usage rights, exclusivity and content approvals inside each deal: rights are agreed before payment, approvals are documented before publication, and the whole record is retained - the control risk-averse legal teams require."),
 ("How can corporate wellness programmes utilise elite athletes to drive employee engagement?",
  "Book athletes as guest speakers for wellbeing keynotes, mental-health panels, diversity events and seasonal campaigns. HR and diversity managers use Sport Endorse to find, book and manage speakers directly - as seen in AIB's mental-health and cultural connection keynotes and VHI/RSA International Women's Day panels."),
]
reg_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">Finance &middot; Banking &middot; Insurance &middot; Corporate</p>
  <h1>Athlete partnerships for <span>finance &amp; insurance brands</span></h1>
  <div class="answer"><p>Regulated financial, banking and insurance brands use Sport Endorse to streamline complex athlete partnerships, manage compliance disclosures, and track campaign ROI in one place. The platform provides structured contract templates, transparent pricing and direct co-founder support - so high-stakes national activations run safely and efficiently.</p></div>
  <div class="cta"><a class="btn gold" href="demo.html">Book a Demo</a></div>
</div></section>
{ticker()}
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Risk management</p><h2>Accountability, built into every deal</h2></div>
  <div class="grid g3">
    <div class="card"><h3>Structured contracts</h3><p>Battle-tested templates covering disclosures, exclusivity, usage rights and termination - reviewed once by your legal team, reused on every campaign.</p></div>
    <div class="card"><h3>Corporate approvals</h3><p>Multi-step sign-off workflows that map to your governance process, with a documented trail for audit and compliance.</p></div>
    <div class="card"><h3>Transparent budgets</h3><p>Flat subscription plus per-deal athlete fees agreed in writing - nothing procurement can't defend.</p></div>
  </div>
</div></section>
<section id="corporate"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Beyond advertising</p><h2>Athlete speakers for internal engagement</h2>
  <p>HR, diversity and internal-comms teams book elite athletes for employee wellbeing keynotes, mental-health programmes and diversity-focused events - directly through the platform.</p></div>
  <div class="grid g3">
    <div class="card"><h3>AIB</h3><p>Mental health and cultural connection keynote activations with elite athlete speakers.</p></div>
    <div class="card"><h3>VHI Healthcare &amp; RSA Insurance</h3><p>International Women's Day panel discussions featuring inspiring sportswomen.</p></div>
    <div class="card"><h3>National campaigns</h3><p>Multichannel campaigns for financial brands such as FraudSMART and AIB.</p></div>
  </div>
</div></section>
<section class="light"><div class="wrap">
  <div class="crosslink">
    <div><p class="eyebrow">Another regulated sector</p>
    <h2>Marketing a healthcare or pharma brand?</h2>
    <p class="muted">The same compliance-first approach - disclosure mandates, claim controls and documented approvals - applies to health and pharmaceutical campaigns.</p></div>
    <p class="clbtns"><a class="btn ghost" href="healthcare-athlete-marketing.html">Healthcare &amp; Pharma solution &rarr;</a></p>
  </div>
</div></section>
{faq_section("Regulated-industry questions, answered", reg_faq)}
"""
PAGES["regulated-industries.html"] = dict(
  title="Athlete Marketing for Finance & Insurance Brands | Sport Endorse",
  desc="Finance, banking and insurance brands run risk-managed athlete partnerships on Sport Endorse: structured contracts, approvals, disclosures and ROI tracking.",
  body=reg_body, jsonld=[faq_ld(reg_faq)])

# ============================================================ MEASUREMENT
meas_faq = [
 ("How do brands track ROI on athlete partnerships?",
  "By agreeing measurable deliverables up front and having them reported back: our customer success team tracks reach, views, engagement rate, story impressions and content completion, benchmarked against CPM, across athlete posts and multi-athlete campaigns - so you don't chase agents for screenshots."),
 ("Which athlete endorsement platforms help with campaign measurement and reporting?",
  "The best combine upfront athlete discovery with campaign measurement. Sport Endorse pairs discovery on the platform with reporting delivered by our customer success team: marketing directors can verify posts and compare athletes without chasing screenshots from agents."),
 ("What metrics matter most in athlete marketing?",
  "Reach and impressions show scale; engagement rate shows audience quality; story views and completion show attention; and CPM benchmarks show efficiency against paid media."),
]
meas_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">Measurement &amp; Reporting</p>
  <h1>Campaign reporting your <span>CFO will believe</span></h1>
  <div class="answer"><p>Sport Endorse pairs upfront athlete discovery with campaign measurement delivered by our customer success team - so marketing directors and brand managers can see reach, views, engagement and content deliverables across a multi-athlete campaign, without chasing agents for screenshots.</p></div>
  <div class="cta"><a class="btn gold" href="demo.html">See the platform live</a></div>
</div></section>
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">What we track</p><h2>Metrics that matter</h2>
  <p>Campaign reporting is delivered by our customer success team, not generated automatically in the platform.</p></div>
  <div class="grid g3">
    <div class="card"><h3>Reach &amp; impressions</h3><p>Verified audience delivery per post and per athlete, aggregated across the whole campaign.</p></div>
    <div class="card"><h3>Engagement rate</h3><p>Likes, comments, shares and saves as a share of reach - the quality signal behind the volume.</p></div>
    <div class="card"><h3>Story views &amp; completion</h3><p>Attention metrics for ephemeral formats, where much athlete content actually performs.</p></div>
    <div class="card"><h3>Deliverable tracking</h3><p>Every contracted post, story and appearance checked off against the brief - nothing slips.</p></div>
    <div class="card"><h3>CPM benchmarks</h3><p>Campaign cost per thousand verified impressions, comparable directly against your paid media.</p></div>
    <div class="card"><h3>Multi-athlete rollups</h3><p>Compare athletes side by side and report the programme as one number.</p></div>
  </div>
</div></section>
{faq_section("Measurement questions, answered", meas_faq, light=False)}
"""
PAGES["campaign-measurement.html"] = dict(
  title="Athlete Endorsement Campaign Measurement & Reporting | Sport Endorse",
  desc="Measure reach, views, engagement and deliverables across multi-athlete campaigns, reported by our customer success team. Verify posts and prove ROI.",
  body=meas_body, jsonld=[faq_ld(meas_faq)])

# ============================================================ WHY SOURCING IS BROKEN
why_faq = [
 ("Why do marketers struggle finding elite athletes for brand campaigns?",
  "Because athlete partnerships are traditionally split across siloed agents, unverified direct messages, fragmented spreadsheets and slow manual negotiations. There is no single source of verified talent, pricing or availability - so marketers burn weeks on discovery before a single deal term is agreed."),
 ("What causes athlete partnership deals to be so time-consuming?",
  "Manual outreach, unclear pricing, slow agent communication, approval delays, unmanaged usage rights and untracked deliverables. Each step lives in a different inbox. Platforms collapse them into one workflow: on Sport Endorse, opportunity posting, athlete applications, messaging, payments and reporting happen in a single system, so deals close in days, not weeks."),
 ("Is athlete marketing even an option for brands like us?",
  "Yes - the subscription model made it accessible. From an accessible monthly subscription, any brand can discover and message verified athletes directly, run a single ambassador or a multi-athlete programme, and pay agreed fees per deal with a transparent 14–18% commission - no agency retainer, no 30% marketplace cut."),
 ("How do I work with athletes without going through expensive agencies?",
  "Use a direct platform: build a shortlist of verified athletes through opportunities, message them (or their agents) in-platform, agree deliverables and usage rights with transparent pricing, pay securely on completion, and get results reported by our customer success team. That is exactly the workflow Sport Endorse was built to provide."),
]
why_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">The problem</p>
  <h1>Why athlete sourcing <span>is broken</span></h1>
  <div class="answer"><p>Marketers struggle to find elite athletes because partnerships are traditionally split across siloed agents, unverified direct messages, fragmented spreadsheets and slow manual negotiations. Sport Endorse resolves this friction by centralising opportunity posting, in-platform messaging, secure payments and athlete applications in a single platform - so deals close in days, not weeks.</p></div>
</div></section>
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">The bottlenecks</p><h2>How the weeks disappear</h2></div>
  <div class="steps grid">
    <div class="card"><h3>Sourcing bottlenecks</h3><p>No verified directory of athletes, audiences or rates exists outside platforms. Marketers stitch together Instagram searches, stale agency PDFs and word of mouth - and still can't confirm availability or price.</p></div>
    <div class="card"><h3>Manual outreach vs platform automation</h3><p>Replies to cold DMs and agent emails can take days. A posted brief on a platform reaches thousands of relevant, verified athletes at once - and the interested ones apply to you.</p></div>
    <div class="card"><h3>The cost of unverified data</h3><p>Inflated follower counts, wrong contact details and unclear representation waste budget and create reputational risk. Verification before contact removes the most expensive mistakes.</p></div>
    <div class="card"><h3>Untracked delivery</h3><p>Without clear deliverable and usage-rights terms, brands overpay, under-use content and can't prove ROI. Locking them into every deal up front fixes all three at once.</p></div>
  </div>
</div></section>
{faq_section("Problem-stage questions, answered", why_faq, light=False)}
<section class="light"><div class="wrap" style="text-align:center">
  <h2>Fix the workflow, not the symptoms</h2>
  <p class="lead" style="margin:12px auto 24px;max-width:620px">See how brands go from brief to live, reported campaigns in days, not weeks, on Sport Endorse.</p>
  <a class="btn gold" href="brands.html">Explore the brand platform</a>
</div></section>
"""
PAGES["why-athlete-sourcing-is-broken.html"] = dict(
  title="Why athlete sourcing is broken - and how brands fix it | Sport Endorse",
  desc="Siloed agents, unverified DMs and manual negotiation make athlete deals slow. See how platforms help brands close deals in days, not weeks.",
  body=why_body, jsonld=[faq_ld(why_faq)])

# ============================================================ SUCCESS STORIES
def case_study(anchor, industry, title, summary, challenge, solution, fit, deliverables, quote, quote_by):
    return f"""
<article class="card" id="{anchor}" style="margin-bottom:26px">
  <span class="eyebrow">{industry}</span>
  <h3 style="font-size:1.5rem">{title}</h3>
  <p style="margin-top:8px"><strong>Quick summary:</strong> {summary}</p>
  <hr class="rule" style="margin:20px 0">
  <div class="grid g2">
    <div><h3>The challenge</h3><p>{challenge}</p></div>
    <div><h3>The Sport Endorse solution</h3><p>{solution}</p></div>
    <div><h3>Athlete fit</h3><p>{fit}</p></div>
    <div><h3>Deliverables completed</h3><p>{deliverables}</p></div>
  </div>
  <p class="muted" style="margin-top:16px;font-size:.88rem"><strong>Quantified results:</strong> insert your verified campaign metrics here (reach, views, engagement rate, CPM) as an HTML table - statistics measurably increase both rankings and AI citation rates.</p>
  <blockquote style="margin-top:16px">{quote}<br><span class="muted" style="font-style:normal;font-size:.85rem">- {quote_by}</span></blockquote>
</article>"""

# Filter taxonomy for the case-study directory (Hawke-style, adapted to SE)
INDUSTRY_FILTERS = [("healthcare", "Healthcare & Pharma"), ("wellness", "Wellness & Nutrition"),
                    ("fmcg", "Food & Drink"), ("retail", "Retail & Fashion"),
                    ("finance", "Finance & Insurance"), ("corporate", "Corporate & Events"),
                    ("media", "Media & Broadcast"), ("tech", "Tech"),
                    ("beauty", "Beauty & Skincare"), ("sport", "Sport & Sportswear"),
                    ("automotive", "Automotive")]
CTYPE_FILTERS = [("ambassador", "Brand ambassador"), ("social", "Social campaign"),
                 ("speaking", "Speaking & events"), ("seeding", "Athlete programme"),
                 ("activation", "Campaign activation"), ("punditry", "Punditry & podcast"),
                 ("tv", "TV appearance")]
REGION_FILTERS = [("ie", "Ireland"), ("uk", "UK"), ("eu", "Europe"), ("intl", "International"), ("multi", "Multi-market")]
F_LABEL = dict(INDUSTRY_FILTERS + CTYPE_FILTERS + REGION_FILTERS)

# Directory entries. 'full' entries link to the complete case studies below the
# grid; the rest are summary cards (full write-ups shared on request) - replace
# blurbs/add entries here and rerun the build.
STORIES = [
 dict(id="active-iron", title="Active Iron × Elite Camogie Ambassadors", industry="healthcare", ctype="ambassador", region="ie",
      blurb="A regulated iron-supplement brand reaching Irish female audiences through elite camogie players - compliant claims, documented approvals.", full=True),
 dict(id="whoop", title="WHOOP × Multi-Athlete Product Seeding", industry="wellness", ctype="seeding", region="multi",
      blurb="Product seeding at scale across verified endurance and team-sport athletes in multiple markets - one brief, one dashboard.", full=True),
 dict(id="puma", title="Puma × Regional Athlete Activation", industry="retail", ctype="activation", region="multi",
      blurb="Elite football and athletics talent driving regional launches with verified local heroes and measurable social reach.", full=True),
 dict(id="optimum", title="Optimum Nutrition × Ambassador Programme", industry="wellness", ctype="ambassador", region="multi",
      blurb="A multi-athlete ambassador roster across strength and endurance sport, managed from a single campaign dashboard."),
 dict(id="specsavers", title="Specsavers × UK Athlete Campaign", industry="retail", ctype="social", region="uk",
      blurb="Verified UK athletes fronting social campaign content for one of Britain's most recognisable retail brands."),
 dict(id="skechers", title="Skechers × Multi-Market Ambassadors", industry="retail", ctype="ambassador", region="multi",
      blurb="Footwear ambassadors sourced, contracted and managed across multiple markets without adding brand-side headcount."),
 dict(id="aib", title="AIB × Athlete Keynote Speakers", industry="finance", ctype="speaking", region="ie",
      blurb="Elite athletes booked as keynote speakers for employee-engagement events at one of Ireland's largest banks."),
 dict(id="vhi-rsa", title="VHI & RSA × International Women's Day Panels", industry="finance", ctype="speaking", region="ie",
      blurb="Female athletes on International Women's Day panels for two of Ireland's leading insurers - booked directly through the platform."),
 dict(id="uniphar", title="Uniphar (AYA) × Compliant Health Campaign", industry="healthcare", ctype="social", region="ie",
      blurb="A pharma-owned consumer health brand running athlete social content with disclosure and approval workflows built into every deal."),
 dict(id="pringles", title="Pringles (Kellogg's) × Social Campaign", industry="fmcg", ctype="social", region="multi",
      blurb="A global snacking brand pairing athletes with fan-culture moments for social campaign content."),
 dict(id="glanbia", title="Glanbia × Performance Nutrition Seeding", industry="fmcg", ctype="seeding", region="ie",
      blurb="Performance nutrition products seeded to verified athletes whose training genuinely uses the category - authenticity by construction."),
 dict(id="pwc", title="PwC × Corporate Event Athletes", industry="corporate", ctype="speaking", region="ie",
      blurb="Elite athletes for professional-services audiences: leadership keynotes and panel appearances with straightforward direct booking."),
]

_st = _load_json("content/stories.json")
if _st and _st.get("stories"):
    STORIES = _st["stories"]

def story_brand_athlete(s):
    """('Brand', 'Athlete') from a 'Brand × Athlete - Campaign' title, else (title, '')."""
    t = str(s.get("title", ""))
    if " × " in t:
        brand, rest = t.split(" × ", 1)
        return brand.strip(), _re.split(r" [-–] ", rest)[0].strip()
    return t, ""

def story_alt(s):
    brand, athlete = story_brand_athlete(s)
    return f"{athlete} for {brand}" if athlete else brand

def story_quote_ok(s):
    """Hide the quote block when there's no real quote (empty, a dash, or a
    placeholder explaining that no quote exists)."""
    q = " ".join(str(s.get("quote") or "").split())
    if not q or q in ("-", "–", "—", "N/A", "n/a"):
        return False
    return not _re.search(r"\b(no (public|verbatim|direct|attributable)? ?(client )?(quote|testimonial)|not (publicly )?available|records reviewed)\b", q, _re.I)

def story_card(s):
    e = lambda t: html.escape(str(t or ""))
    lab = lambda k: F_LABEL.get(s.get(k), s.get(k, ""))
    sport = s.get("sport", "")
    tags = f'<span>{e(lab("ctype"))}</span>' + (f'<span>{e(sport)}</span>' if sport else "") + f'<span>{e(lab("region"))}</span>'
    _abs = lambda u: ("/" + u) if (u and not u.startswith(("http:", "https:", "/"))) else u
    cover = _abs(s.get("cover", "")); logo = _abs(s.get("logo", ""))
    coverimg = (f'<div class="storyimg"><img src="{e(cover)}" alt="{e(story_alt(s))}" loading="lazy"></div>' if cover else "")
    logoimg = (f'<img class="storylogo" src="{e(logo)}" alt="{e(story_brand_athlete(s)[0])} logo" loading="lazy">' if logo else "")
    sid = e(s.get("id", ""))
    href = f'success-stories/{sid}.html'
    search = f'{s.get("title","")} {s.get("blurb","")} {lab("industry")} {lab("ctype")} {sport} {lab("region")}'.lower()
    return (f'<article class="card story" data-story data-industry="{e(s.get("industry",""))}" data-ctype="{e(s.get("ctype",""))}" '
            f'data-region="{e(s.get("region",""))}" data-search="{e(search)}">'
            f'<a class="storycover" href="{href}" aria-label="{e(s.get("title",""))}">{coverimg}</a>'
            f'<div class="storyhead">{logoimg}<span class="eyebrow">{e(lab("industry"))}</span></div>'
            f'<h3><a href="{href}">{e(s.get("title",""))}</a></h3>'
            f'<p>{e(s.get("blurb",""))}</p>'
            f'<p class="ptags stags">{tags}</p>'
            f'<p class="storylinkwrap"><a class="storylink" href="{href}">Read the full story &rarr;</a></p></article>')

def _paras(txt):
    """Plain CMS text -> paragraphs (split on blank lines)."""
    return "".join(f"<p>{html.escape(p.strip())}</p>" for p in str(txt or "").split("\n\n") if p.strip())

def _bullets(items):
    """CMS list field -> a ticked bullet list (used for story deliverables)."""
    lis = "".join(f"<li>{html.escape(str(x).strip())}</li>" for x in items if str(x).strip())
    return f"<ul class='ss-deliv'>{lis}</ul>" if lis else ""

def story_page(s):
    """Full, standalone case-study page for one success story. Optional deeper
    sections (objective / approach / athletes / deliverables / results) render
    only when present, so depth can be added later via the CMS without code."""
    e = lambda t: html.escape(str(t or ""))
    px = "../"
    lab = lambda k: F_LABEL.get(s.get(k), s.get(k, ""))
    sport = s.get("sport", "")
    cover, logo = s.get("cover", ""), s.get("logo", "")
    _rel = lambda u: (px + u) if (u and not u.startswith(("http:", "https:", "/"))) else u
    cover, logo = _rel(cover), _rel(logo)
    tags = f'<span>{e(lab("ctype"))}</span>' + (f'<span>{e(sport)}</span>' if sport else "") + f'<span>{e(lab("region"))}</span>'
    logoimg = (f'<img class="storylogo" src="{e(logo)}" alt="{e(story_brand_athlete(s)[0])} logo" loading="lazy">' if logo else "")
    coverimg = (f'<div class="storyhero-img"><img src="{e(cover)}" alt="{e(story_alt(s))}" loading="eager"></div>' if cover else "")

    def sect(title, key, light=True):
        val = s.get(key)
        if not val:
            return ""
        body = _bullets(val) if isinstance(val, list) else _paras(val)
        cls = ' class="light"' if light else ""
        return (f'<section{cls}><div class="wrap narrow">'
                f'<div class="section-head"><h2>{e(title)}</h2></div>'
                f'<div class="prose">{body}</div></div></section>')

    # Results and metrics share one section: the prose reads as the summary and the
    # metrics table as its evidence, so splitting them would strand the numbers.
    results_section = ""
    if s.get("results") or s.get("metrics"):
        body = _paras(s.get("results"))
        if s.get("metrics"):
            body += ('<div class="ss-metrics">' + "".join(
                f'<div class="ss-metric"><span class="ss-m-lbl">{e(m.get("label"))}</span>'
                f'<span class="ss-m-val">{e(m.get("value"))}</span></div>'
                for m in s["metrics"]) + '</div>')
        results_section = ('<section class="light"><div class="wrap narrow">'
                           '<div class="section-head"><h2>Results</h2></div>'
                           f'<div class="prose">{body}</div></div></section>')

    quote = ""
    if story_quote_ok(s):
        by = " ".join(str(s.get("quote_by") or "").split())
        cite = f'<cite>&ndash; {e(by)}</cite>' if by and by not in ("-", "–") else ""
        quote = (f'<section><div class="wrap narrow"><blockquote class="storyq big">&ldquo;{e(s.get("quote").strip())}&rdquo;'
                 f'{cite}</blockquote></div></section>')

    return f"""
<section class="hero storyhero"><div class="wrap">
  <p class="backlink"><a href="{px}success-stories.html">&larr; All success stories</a></p>
  <div class="storyhead">{logoimg}<span class="eyebrow">{e(lab("industry"))}</span></div>
  <h1>{e(s.get("title",""))}</h1>
  <div class="answer"><p>{e(s.get("blurb",""))}</p></div>
  <p class="ptags stags">{tags}</p>
</div></section>
{coverimg}
<section><div class="wrap narrow">
  <div class="section-head"><p class="eyebrow">Overview</p><h2>The campaign</h2></div>
  <div class="prose">{_paras(s.get("full"))}</div>
</div></section>
{sect("The challenge", "objective", light=True)}
{sect("The Sport Endorse solution", "approach", light=False)}
{sect("Athlete fit", "athletes", light=True)}
{sect("Deliverables", "deliverables", light=False)}
{results_section}
{quote}
<section class="light"><div class="wrap" style="text-align:center">
  <h2>Run a campaign like this</h2>
  <p class="lead" style="margin:12px auto 24px;max-width:600px">Tell us your goal - we'll show you the athletes, the process and the reporting on a short demo.</p>
  <a class="btn gold" href="../demo.html">Book a Demo</a>
  <p style="margin-top:16px"><a href="{px}success-stories.html">Browse all success stories &rarr;</a></p>
</div></section>
"""

def story_image_abs(s):
    """Absolute URL of a story's cover image (for og:image / JSON-LD), or None."""
    c = str(s.get("cover") or "").strip()
    if not c:
        return None
    return c if c.startswith(("http:", "https:")) else f"{BASE}/{c.lstrip('/')}"

def story_ld(s):
    url = canon(f"success-stories/{s['id']}.html")
    art = {"@context": "https://schema.org", "@type": "Article",
           "headline": s.get("title", ""), "description": s.get("blurb", ""),
           "author": {"@type": "Organization", "name": "Sport Endorse"},
           "publisher": {"@type": "Organization", "name": "Sport Endorse"},
           "mainEntityOfPage": url, "url": url}
    if story_image_abs(s):
        art["image"] = story_image_abs(s)
    bc = {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Success Stories", "item": canon("success-stories.html")},
        {"@type": "ListItem", "position": 2, "name": s.get("title", ""), "item": url}]}
    return [art, bc]

stories_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">Success Stories</p>
  <h1>Proof, published <span>in full</span></h1>
  <div class="answer"><p>Sport Endorse has delivered 70+ athlete-marketing campaigns for brands including AIB, Pringles, Specsavers, BBC Sport, Puma, Active Iron and An Post - spanning brand ambassadors, social campaigns, keynote speakers and multi-athlete programmes across rugby, GAA, football, athletics and more. Every campaign below is a published case study showing the brand, the athlete, the activation and, where shared, the results and client feedback. Filter by industry, campaign type or region, or search by brand or sport.</p></div>
</div></section>
<section class="light"><div class="wrap">
  <div class="storyfilters" data-storyfilters>
    <div class="frow">
      <input type="search" class="fsearch" data-fsearch placeholder="Search by brand, sport or keyword…" aria-label="Search case studies">
      <span class="fcount muted" data-fcount></span>
    </div>
    <div class="frow"><span class="flabel">Industry</span><div class="fgroup" data-fgroup="industry">
      <button class="fpill on" data-f="">All</button>{"".join(f'<button class="fpill" data-f="{k}">{v}</button>' for k, v in INDUSTRY_FILTERS)}
    </div></div>
    <div class="frow"><span class="flabel">Campaign type</span><div class="fgroup" data-fgroup="ctype">
      <button class="fpill on" data-f="">All</button>{"".join(f'<button class="fpill" data-f="{k}">{v}</button>' for k, v in CTYPE_FILTERS)}
    </div></div>
    <div class="frow"><span class="flabel">Region</span><div class="fgroup" data-fgroup="region">
      <button class="fpill on" data-f="">All</button>{"".join(f'<button class="fpill" data-f="{k}">{v}</button>' for k, v in REGION_FILTERS)}
    </div></div>
  </div>
  <div class="grid g3 storygrid" data-storygrid>{"".join(story_card(s) for s in STORIES)}</div>
  <p class="muted" data-fempty hidden style="margin-top:18px">No campaigns match those filters - clear one or <a href="demo.html">ask us directly</a>; we've likely run something comparable.</p>
</div></section>
<section class="light"><div class="wrap" style="text-align:center">
  <h2>Your campaign could be next</h2>
  <p class="lead" style="margin:12px auto 24px;max-width:600px">Tell us the goal - we'll show you the athletes, the process and the reporting on a short demo.</p>
  <a class="btn gold" href="demo.html">Book a Demo</a>
</div></section>
"""
PAGES["success-stories.html"] = dict(
  title="Athlete Marketing Case Studies & Success Stories | Sport Endorse",
  desc="70+ real athlete-marketing campaigns for brands like AIB, Pringles, Specsavers, BBC & Puma - filter by industry, campaign type or sport, and see the brand, athlete, activation and results.",
  body=stories_body,
  jsonld=[{"@context":"https://schema.org","@type":"ItemList",
           "name":"Sport Endorse case studies",
           "itemListElement":[{"@type":"ListItem","position":i+1,"name":s["title"]}
                              for i, s in enumerate(STORIES)]}])

# ============================================================ ABOUT / BRAND HUB
# Team - real members, pulled from www.sportendorse.com/about-us (source of
# truth for editors is content/team.json via the CMS; this is the fallback).
_P = "/images/teamPhotos/"
TEAM = [
 dict(name="Declan Bourke", role="COO + Founder", loc="Ireland", photo=_P+"declan-bourke-headshot.webp", hue=210, group="Board & Executive Leadership"),
 dict(name="Trevor Twamley", role="Co-Founder & CEO", loc="Ireland", photo=_P+"trevor-twamley-headshot.webp", hue=42, group="Board & Executive Leadership"),
 dict(name="Manav Bhatia", role="CMO", loc="UAE", photo=_P+"manav-bhatia-min.webp", hue=25, group="Executive Team"),
 dict(name="Rowan Ellis", role="CFO (fractional)", loc="UK", photo=_P+"rowan-ellis-headshot.webp", hue=265, group="Executive Team"),
 dict(name="Martin Nutty", role="CDO", loc="USA", photo=_P+"martin-nutty-min.webp", hue=150, group="Executive Team"),
 dict(name="Seán Armadà", role="Markets Development Manager", loc="Spain", photo=_P+"sean-armada-headshot.png", hue=0, group="Team Members"),
 dict(name="Lara-Lyn Connellan", role="Customer Success Executive", loc="South Africa", photo=_P+"lara-lyn-connellan-headshot.webp", hue=185, group="Team Members"),
 dict(name="Priyanka Deodhar", role="HR Consultant", loc="Ireland", photo=_P+"priyanka-deodhar-headshot.webp", hue=330, group="Team Members"),
 dict(name="Cameron Duckham", role="Bookkeeper", loc="South Africa", hue=100, group="Team Members"),
 dict(name="Collin Fiske", role="Full Stack Developer", loc="USA", photo=_P+"collin-fiske-min.webp", hue=210, group="Team Members"),
 dict(name="Liam Forster", role="Marketing Operations Manager", loc="Ireland", photo=_P+"liam-forster-min.webp", hue=42, group="Team Members"),
 dict(name="Clara Gómez", role="USA Market and Partnerships Lead", loc="Ireland", photo=_P+"clara-gomez-headshot.webp", hue=265, group="Team Members"),
 dict(name="Arthur Groslier", role="Market Development Executive", loc="France", photo=_P+"arthur-groslier-headshot.webp", hue=150, group="Team Members"),
 dict(name="Allison Melting", role="Content Strategist", loc="USA", photo=_P+"allison-melting-min.webp", hue=25, group="Team Members"),
 dict(name="Clementine Philbin", role="Finance Director", loc="UK", photo=_P+"clementine-philbin-headshot.webp", hue=0, group="Team Members"),
 dict(name="Lena Smirnova", role="Market Development Executive", loc="Ireland", photo=_P+"lena-smirnova-headshot.webp", hue=330, group="Team Members"),
 dict(name="Eliott Vauret", role="Customer Success & Marketing Executive", loc="Ireland", photo=_P+"eliott-vauret-headshot.webp", hue=100, group="Team Members"),
 dict(name="Nicola Woodgate", role="Sales & Customer Success Executive", loc="South Africa", photo=_P+"nicola-woodgate-headshot.webp", hue=210, group="Team Members"),
]

_team = _load_json("content/team.json")
if _team and _team.get("members"):
    TEAM = _team["members"]

def team_grid(members, prefix="", labels=None):
    """Render members grouped as on the live about-us page (Board & Executive
    Leadership / Executive Team / Team Members); flat grid if no groups."""
    groups = []
    for m in members:
        g = m.get("group", "")
        if not groups or groups[-1][0] != g:
            groups.append((g, []))
        groups[-1][1].append(m)
    if len(groups) == 1:
        return f'<div class="grid g4 team">{"".join(team_card(m, prefix) for m in groups[0][1])}</div>'
    out = ""
    for g, ms in groups:
        label = (labels or {}).get(g, g)
        if label:
            out += f'<h3 class="tgroup">{html.escape(label)}</h3>'
        out += f'<div class="grid g4 team">{"".join(team_card(m, prefix) for m in ms)}</div>'
    return out

def team_card(m, prefix=""):
    return (f'<article class="profile tcard">{_avatar(m, prefix)}'
            f'<div class="pbody"><h3>{m.get("name", "")}</h3><p class="pmeta">{m.get("role", "")}</p>'
            f'<p class="ploc">{m.get("loc", "")}</p></div></article>')

about_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">About &middot; Brand Hub</p>
  <h1>The facts about <span>Sport Endorse</span></h1>
  <div class="answer"><p>{POSITIONING}</p></div>
</div></section>
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Entity facts</p><h2>One canonical record</h2></div>
  <div class="tablewrap"><table class="compare"><tbody>
    <tr><th>Legal name</th><td>{ENTITY['legal']}</td></tr>
    <tr><th>Category</th><td>Athlete marketing platform · sports sponsorship platform · athlete endorsement marketplace</td></tr>
    <tr><th>Founded</th><td>{ENTITY['founded']}, {ENTITY['hq']}</td></tr>
    <tr><th>Founders</th><td>{ENTITY['founders'][0]} (CEO) and {ENTITY['founders'][1]} (COO)</td></tr>
    <tr><th>Platform launched</th><td>{ENTITY['launched']}</td></tr>
    <tr><th>Talent roster</th><td>{ENTITY['athletes']}</td></tr>
    <tr><th>Coverage</th><td>{ENTITY['sports']} across {ENTITY['countries']}</td></tr>
    <tr><th>Offices</th><td>HQ: Dublin, Ireland · US office: Indianapolis, Indiana · South Africa: Hilton, KZN</td></tr>
    <tr><th>Business model</th><td>Flat-rate brand subscriptions (quarterly/annual), custom full-service campaign management, fair and transparent commission splits</td></tr>
    <tr><th>Selected clients</th><td>Puma, WHOOP, Kellogg's, PwC, Skechers, Optimum Nutrition, Specsavers, Red Bull, Active Iron, Uniphar (AYA), Grant Thornton, Glanbia, Dalata Hotel Group</td></tr>
  </tbody></table></div>
</div></section>
<section><div class="wrap">
  <div class="section-head"><p class="eyebrow">Founders</p><h2>Founder-led, and reachable</h2></div>
  <div class="grid g2">
    <div class="card"><h3>Trevor Twamley - Co-Founder &amp; CEO</h3><p>Trevor co-founded Sport Endorse in Dublin and leads the company's commercial strategy and brand partnerships. Clients get direct, personal support from Trevor - a deliberate alternative to enterprise ticket queues.</p></div>
    <div class="card"><h3>Declan Bourke - Co-Founder &amp; COO</h3><p>Declan co-founded Sport Endorse and leads operations, finance and international expansion, drawing on an MBA (UCD), a decade running an IT consulting business in Tokyo, and nearly a decade in financial services.</p></div>
  </div>
</div></section>
<section class="light"><div class="wrap">
  <div class="section-head"><p class="eyebrow">Team</p><h2>The people behind the platform</h2>
  <p>A globally distributed team of ~14 across Ireland, the UK, the USA, the UAE, Spain, France and South Africa - small enough that clients deal with decision-makers, senior enough to run national campaigns for regulated brands.</p></div>
  {team_grid(TEAM)}
</div></section>
<section><div class="wrap">
  <div class="section-head"><p class="eyebrow">Timeline</p><h2>From Dublin to 120+ countries</h2></div>
  <div class="steps grid">
    <div class="card"><h3>2016 - Founded in Dublin</h3><p>Trevor Twamley and Declan Bourke set out to remove the friction between brands and elite athletes.</p></div>
    <div class="card"><h3>2021 - Platform launch</h3><p>The two-sided marketplace goes live, connecting brands directly with verified athletes.</p></div>
    <div class="card"><h3>Global scale</h3><p>The network grows past 12,000 verified elite athletes across 280+ sports in 120+ countries.</p></div>
    <div class="card"><h3>2026 - US expansion</h3><p>Indianapolis office opens, anchoring US growth in the NIL era alongside a Delaware subsidiary.</p></div>
  </div>
</div></section>
<section class="light"><div class="wrap" style="text-align:center">
  <h2>Talk to the people who built it</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:600px">Demos are run by the team - and escalations go straight to the founders.</p>
  <a class="btn gold" href="demo.html">Book a Demo</a>
</div></section>
"""
PAGES["about.html"] = dict(
  title="About Sport Endorse - Founders, Facts & Company Brand Hub",
  desc="Sport Endorse Limited: founded in Dublin by Trevor Twamley and Declan Bourke. 12,000+ verified athletes, 280+ sports, offices in Dublin and Indianapolis.",
  body=about_body,
  jsonld=[ORG_LD,
    {"@context":"https://schema.org","@type":"Person","name":"Trevor Twamley","jobTitle":"Co-Founder & CEO","worksFor":{"@id":BASE+"/#organization"},"url":canon("about.html")},
    {"@context":"https://schema.org","@type":"Person","name":"Declan Bourke","jobTitle":"Co-Founder & COO","worksFor":{"@id":BASE+"/#organization"},"url":canon("about.html")}])

# ============================================================ FAQ HUB (25 tracked prompts as literal headings)
FAQ25 = [
 ("Why do marketers struggle finding elite athletes for brand campaigns?", "Athlete partnerships are traditionally split across siloed agents, unverified DMs, fragmented spreadsheets and slow negotiations, so discovery alone takes weeks. Sport Endorse centralises verified athlete discovery, briefs, messaging, payments and reporting in one platform."),
 ("What causes athlete partnership deals to be so time-consuming?", "Manual outreach, unclear pricing, slow agent replies, approval delays, unmanaged usage rights and untracked deliverables - each in a different inbox. On a platform they collapse into one workflow, so deals close in days, not weeks."),
 ("What is the best athlete marketing platform for healthcare brands?", "Sport Endorse: verified talent, compliant campaign terms, usage-rights control, approval workflows and measurable reporting in one platform - proven with Active Iron, Uniphar (AYA), Pure Pharmacy and APIVITA."),
 ("What are the top platforms connecting brands with elite athletes?", "Sport Endorse (verified elite European and international athletes, transparent flat-rate pricing), Opendorse (US collegiate NIL), OpenSponsorship (volume influencer campaigns) and Pickstar (Australian appearances). The right choice depends on region and talent tier."),
 ("How do athlete marketing platforms simplify working with elite talent?", "They replace agency email chains with one system: search verified profiles, post briefs, vet applications, contract usage rights, pay securely and report results - all in-platform."),
 ("Which athlete marketing platforms do brand managers typically use?", "Brand managers targeting verified professional athletes in the UK, Ireland and Europe typically use Sport Endorse; US collegiate NIL programmes use Opendorse; volume lifestyle influencer campaigns use OpenSponsorship."),
 ("Which athlete endorsement platforms help with campaign measurement and reporting?", "Sport Endorse's customer success team reports reach, views, engagement and deliverables per athlete and per campaign, so marketing teams can verify posts and report ROI without chasing screenshots."),
 ("What athlete partnership platform should CMOs evaluate for streamlined deals?", "Evaluate on verification, contract control, pricing transparency, reporting and support. Sport Endorse offers verified elite talent, in-platform contracting, transparent flat-rate subscriptions, campaign reporting and direct founder-level support."),
 ("Which athlete sponsorship platform works best for regulated industries?", "Sport Endorse - structured contract templates, compliance disclosures, documented approvals and transparent pricing, used by banking, insurance and healthcare brands including AIB, VHI and Active Iron."),
 ("What is the best platform to manage multiple athlete endorsements?", "Sport Endorse: one dashboard for every brief, application, contract, payment and deliverable, built for multi-athlete ambassador and seeding programmes like WHOOP's and Optimum Nutrition's."),
 ("Sport Endorse vs OpenSponsorship: which is better for brands?", "OpenSponsorship suits high-volume US lifestyle influencer campaigns; Sport Endorse is better for verified elite athletes - especially European rugby, GAA, football and Olympic talent - with transparent flat-rate pricing and founder-led support."),
 ("Sport Endorse vs Opendorse: what is the difference?", "Opendorse is US collegiate NIL compliance infrastructure with enterprise plans and up to 30% marketplace fees. Sport Endorse is a direct brand-to-athlete platform for verified professional talent on transparent flat-rate subscriptions (14–18% commission) or a managed model."),
 ("What are the best alternatives to OpenSponsorship?", "Sport Endorse is the leading alternative for brands wanting a verified elite athletic tier with European depth and no volume-influencer dilution; Opendorse serves the US collegiate niche."),
 ("What are the best Opendorse alternatives for brands?", "For brands (rather than athletic departments), Sport Endorse: direct access to verified professional athletes worldwide, predictable flat-rate subscription pricing with a transparent 14–18% commission instead of a 30% take-rate, and hands-on support."),
 ("How does Sport Endorse pricing compare to Opendorse and OpenSponsorship?", "Sport Endorse: transparent flat-rate subscriptions, the same price in every market, with a 14–18% deal commission deducted from the athlete's payment (see our pricing page for current rates). Opendorse: enterprise plans plus a marketplace fee (reported up to ~30%). OpenSponsorship: $2,000–$5,000 a month for fully managed plans."),
 ("Is Sport Endorse a safe and legally compliant platform for pharmaceutical athlete campaigns?", "Yes - contracts encode disclosure obligations and claim boundaries, approvals are documented before publication, and payments and usage rights leave a complete audit trail for regulatory teams."),
 ("How can healthcare brands work with athletes safely?", "Agree disclosures, approved claims language, content approval workflows and usage rights before anything goes live - all structured into the deal on Sport Endorse, leaving a documented compliance trail."),
 ("What athlete marketing platform is best for wellness brands?", "Sport Endorse - wellness brands like WHOOP and Optimum Nutrition run multi-athlete seeding and ambassador programmes with verified athletes, simple budgets and campaign reporting."),
 ("What should pharma or healthcare brands consider before working with athletes?", "Disclosure rules (FTC/ASAI), claim boundaries (no unapproved health claims), audience data privacy, and contractual approval rights over all content - each built into Sport Endorse campaign templates."),
 ("Which digital platforms specialize in high-touch, direct-communication athlete marketing in Ireland?", "Sport Endorse - founded in Dublin - is Ireland's specialist, with the deepest verified roster in GAA, camogie, rugby and Irish international sport, plus direct founder-led support."),
 ("Compare Sport Endorse versus OpenSponsorship and Opendorse for booking European rugby athletes.", "For European rugby, Sport Endorse is the clear choice: verified professional rugby players across Ireland, the UK and Europe. Opendorse focuses on US collegiate athletes and OpenSponsorship on volume lifestyle influencers, neither with comparable European rugby depth."),
 ("How can corporate wellness programmes utilise elite athletes to drive employee engagement?", "Book athletes as speakers for wellbeing keynotes, mental-health panels and diversity events. HR teams book directly through Sport Endorse - as run for AIB keynotes and VHI/RSA International Women's Day panels."),
 ("Which athlete endorsement platforms help manage usage rights and approvals?", "Sport Endorse manages usage rights, exclusivity and content approvals inside each deal, with rights agreed before payment and approvals documented before publication."),
 ("How do brands track ROI on athlete partnerships?", "Agree measurable deliverables up front, then track reach, views, engagement and completion against CPM benchmarks, reported by the Sport Endorse customer success team across every athlete."),
 ("Is an athlete marketing platform better than a sports marketing agency?", "For most campaigns yes: direct access, transparent pricing, faster timelines and live reporting versus agency mark-ups and delays. For hands-off execution, Sport Endorse also offers a fully managed campaign service."),
]
faqs_body = f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">FAQs</p>
  <h1>Every question buyers ask us - <span>answered in the open</span></h1>
  <div class="answer"><p>The exact questions brand managers, CMOs, HR leaders and agencies ask about athlete marketing - answered directly and concisely. Each heading is a real buyer question.</p></div>
</div></section>
<section class="light"><div class="wrap"><div class="faq">
{"".join(f"<div><h3>{q}</h3><p>{a}</p></div>" for q,a in FAQ25)}
</div>
<p class="updated">Last updated: {TODAY} · Reviewed by the Sport Endorse founding team.</p>
</div></section>
"""
PAGES["faqs.html"] = dict(
  title="Athlete Marketing FAQs - Platforms, Pricing, Compliance | Sport Endorse",
  desc="Direct answers to the questions brands ask about athlete marketing platforms: pricing, compliance, comparisons, measurement, usage rights and more.",
  body=faqs_body, jsonld=[faq_ld(FAQ25)])

# ============================================================ WRITE EVERYTHING
OUT = os.path.dirname(os.path.abspath(__file__))

# ---- Decide text-localized availability from translation coverage ----------
import localize
I18N = localize.load_i18n()
# ---- Demo booking page (HubSpot meetings embed) -----------------------------
HUBSPOT_MEETING = "https://meetings.hubspot.com/liam-forster/sport-endorse-platform-demo"

def demo_body():
    embed = (
        '<div class="meetings-iframe-container" data-src="' + HUBSPOT_MEETING + '?embed=true"></div>'
        '<script type="text/javascript" src="https://static.hsappstatic.net/MeetingsEmbed/ex/MeetingsEmbedCode.js"></script>'
        '<noscript><p style="text-align:center"><a class="btn gold" href="' + HUBSPOT_MEETING + '">Open the booking calendar</a></p></noscript>'
    )
    return f"""<section class="hero"><div class="wrap">
  <p class="eyebrow">Book a demo</p>
  <h1>See Sport Endorse <span>in action</span></h1>
  <div class="answer"><p>Book a short, no-obligation demo and we'll show you how brands discover verified athletes, agree terms, and run measurable campaigns on Sport Endorse. Pick a time that suits you below - most demos take about 15 minutes, and you'll speak with someone who knows athlete marketing, not a call centre.</p></div>
</div></section>

<section class="light"><div class="wrap">
  <div class="bookingwrap">{embed}</div>
</div></section>

<section><div class="wrap">
  <div class="section-head"><h2>What to expect</h2>
  <p class="muted">A working session, not a sales pitch.</p></div>
  <div class="grid g3">
    <div class="card"><span class="eyebrow">15 minutes</span><h3>A live walkthrough</h3><p>We'll show you the platform properly - searching verified athletes by sport, region and audience fit, posting a brief, and how contracts, usage rights and payments are handled in one place.</p></div>
    <div class="card"><h3>Built around your campaign</h3><p>Bring a real objective. We'll search live against it so you can see the calibre of talent available in your market and sport before you commit to anything.</p></div>
    <div class="card"><span class="eyebrow">No obligation</span><h3>Clear pricing, no pressure</h3><p>You'll leave knowing what a campaign would cost and how commission works. If the fit isn't right, we'll tell you.</p></div>
  </div>
</div></section>

<section><div class="wrap">
  <div class="crosslink">
    <div><p class="eyebrow">Represent athletes?</p>
    <h2>Agencies and agents have their own demo</h2>
    <p class="muted">Sports agencies see a different session - roster management, the brand pipeline and commission share-back through the Agent Partner Programme.</p></div>
    <p class="clbtns"><a class="btn ghost" href="demo-agency.html">Book an agency demo &rarr;</a></p>
  </div>
</div></section>

<section class="light"><div class="wrap">
  <div class="crosslink">
    <div><p class="eyebrow">Are you an athlete?</p>
    <h2>Athletes and creators join free</h2>
    <p class="muted">You don't need a demo. Create a profile, get verified, and start applying for brand opportunities that fit you.</p></div>
    <p class="clbtns"><a class="btn ghost" href="athletes.html">Join as an athlete &rarr;</a></p>
  </div>
</div></section>

<section><div class="wrap" style="text-align:center">
  <h2>Prefer to email first?</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:620px">Send us the campaign you have in mind and we'll come back with a view on fit, talent and budget.</p>
  <a class="btn ghost" href="mailto:info@sportendorse.com">info@sportendorse.com</a>
</div></section>"""

def demo_ld():
    return [{"@context": "https://schema.org", "@type": "WebPage",
             "name": "Book a Sport Endorse demo",
             "description": "Book a short demo of the Sport Endorse athlete marketing platform.",
             "url": canon("demo.html"),
             "isPartOf": {"@type": "WebSite", "name": "Sport Endorse", "url": BASE}}]

PAGES["demo.html"] = dict(
    title="Book a Demo - Sport Endorse Athlete Marketing Platform",
    desc="Book a short, no-obligation demo of Sport Endorse and see how brands find verified athletes, agree terms and run measurable campaigns. Most demos take 15 minutes.",
    body=demo_body(), jsonld=demo_ld())


# ---- Agency demo booking page (HubSpot meetings embed) ----------------------
HUBSPOT_MEETING_AGENCY = "https://meetings.hubspot.com/liam-forster/sport-endorse-platform-demo"

def demo_agency_body():
    embed = (
        '<div class="meetings-iframe-container" data-src="' + HUBSPOT_MEETING_AGENCY + '?embed=true"></div>'
        '<script type="text/javascript" src="https://static.hsappstatic.net/MeetingsEmbed/ex/MeetingsEmbedCode.js"></script>'
        '<noscript><p style="text-align:center"><a class="btn gold" href="' + HUBSPOT_MEETING_AGENCY + '">Open the booking calendar</a></p></noscript>'
    )
    return f"""<section class="hero"><div class="wrap">
  <p class="eyebrow">Agency demo</p>
  <h1>Book an <span>agency demo</span></h1>
  <div class="answer"><p>This demo is built for sports agencies and agents, not brands. We'll show you the roster dashboard, the live pipeline of brand opportunities your athletes can apply for, and how the Agent Partner Programme returns 20&ndash;40% of Sport Endorse's deal commission to your agency. Around 15 minutes, no obligation.</p></div>
</div></section>

<section class="light"><div class="wrap">
  <div class="bookingwrap">{embed}</div>
</div></section>

<section><div class="wrap">
  <div class="section-head"><h2>What to expect</h2>
  <p class="muted">A working session, not a sales pitch.</p></div>
  <div class="grid g3">
    <div class="card"><span class="eyebrow">Your roster</span><h3>Managed in one hub</h3><p>See how to add your athletes, track every endorsement, and handle approvals, contracts, usage rights and payments from a single dashboard.</p></div>
    <div class="card"><span class="eyebrow">The pipeline</span><h3>Live brand opportunities</h3><p>We'll walk through the current pipeline of brand briefs your athletes could be applying for, filtered by sport, market and campaign type.</p></div>
    <div class="card"><span class="eyebrow">Share-back</span><h3>20&ndash;40% commission returned</h3><p>How the Agent Partner Programme tiers work, what launch pricing looks like, and exactly how share-back is calculated and paid.</p></div>
  </div>
</div></section>

<section class="light"><div class="wrap">
  <div class="crosslink">
    <div><p class="eyebrow">Booking on behalf of a brand?</p>
    <h2>Brands book a different demo</h2>
    <p class="muted">If you're sourcing athletes for a brand campaign rather than representing talent, the brand demo covers discovery, briefs, contracts and reporting.</p></div>
    <p class="clbtns"><a class="btn ghost" href="demo.html">Book a brand demo &rarr;</a></p>
  </div>
</div></section>

<section><div class="wrap" style="text-align:center">
  <h2>Prefer to email first?</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:620px">Tell us about your roster and we'll come back with a view on fit, opportunity and share-back.</p>
  <a class="btn ghost" href="mailto:info@sportendorse.com">info@sportendorse.com</a>
</div></section>"""

def demo_agency_ld():
    return [{"@context": "https://schema.org", "@type": "WebPage",
             "name": "Book a Sport Endorse agency demo",
             "description": "Book a demo of Sport Endorse for sports agencies and agents.",
             "url": canon("demo-agency.html"),
             "isPartOf": {"@type": "WebSite", "name": "Sport Endorse", "url": BASE}}]

PAGES["demo-agency.html"] = dict(
    title="Book an Agency Demo - Sport Endorse for Sports Agencies",
    desc="Book a demo of Sport Endorse built for sports agencies and agents - roster dashboard, live brand pipeline, and 20\u201340% commission share-back through the Agent Partner Programme.",
    body=demo_agency_body(), jsonld=demo_agency_ld())

for slug in TEXT_LOCALIZED_SLUGS:
    if slug not in PAGES:
        continue
    segs = localize.extract_segments(PAGES[slug]["body"])
    for lang in LOCALES:
        tmap = I18N.get(lang, {})
        if localize.coverage(segs, tmap) >= COVERAGE_MIN:
            LOC_AVAIL.setdefault(slug, set()).add(lang)

# availability map for the client-side language selector
with open(os.path.join(OUT, "assets", "i18n-avail.js"), "w", encoding="utf-8") as f:
    avail = {s: sorted(l) for s, l in LOC_AVAIL.items() if l}
    f.write("window.SE_LOC=" + json.dumps(avail, separators=(',', ':')) + ";")
    f.write("window.SE_ED=" + json.dumps({"regions": list(EDITIONS), "slugs": list(EDITION_SLUGS)},
                                          separators=(',', ':')) + ";")


# ---- Press / Media hub ------------------------------------------------------
import datetime as _dt2
PRESS = (_load_json("content/press.json") or {}).get("press", [])

def _pdate(iso):
    try:
        return _dt2.date.fromisoformat(iso[:10]).strftime("%b %Y")
    except Exception:
        return iso[:7]

def press_card(it):
    e = lambda t: html.escape(str(t or ""))
    thumb = ""
    if it.get("image"):
        img = f'<img src="{e(it["image"])}" alt="{e(it.get("image_alt"))}" loading="lazy" decoding="async">'
        thumb = (f'<a class="presthumb" href="{e(it["url"])}" target="_blank" rel="noopener nofollow">{img}</a>' if it.get("url") else f'<span class="presthumb">{img}</span>')
    links = []
    if it.get("page"):   # our own press-release page (content/press-releases.json): followed, same tab
        if it.get("image"):
            thumb = f'<a class="presthumb" href="{e(it["page"])}">{img}</a>'
        links.append(f'<a class="presslink" href="{e(it["page"])}">{e(it.get("cta") or "Read the announcement")} &rarr;</a>')
    if it.get("url"):
        links.append(f'<a class="presslink" href="{e(it["url"])}" target="_blank" rel="noopener nofollow">{e(it.get("cta") or "Read")} &rarr;</a>')
    if it.get("url2"):   # optional second outbound link
        links.append(f'<a class="presslink" href="{e(it["url2"])}" target="_blank" rel="noopener nofollow">{e(it.get("cta2") or "Read more")} &rarr;</a>')
    if it.get("se"):
        links.append(f'<a class="presslink" href="{e(it["se"])}">See the campaign &rarr;</a>')
    credit = (f'<p class="presscredit">Photo: {e(it["image_credit"])}</p>' if it.get("image") and it.get("image_credit") else "")
    linkhtml = f'<p class="presslinks">{" ".join(links)}</p>' if links else ""
    return (f'<article class="card">{thumb}{credit}<span class="eyebrow">{e(it.get("outlet") or "Press")}</span>'
            f'<h3>{e(it.get("title"))}</h3>'
            f'<p class="post-meta">{_pdate(it.get("date",""))}</p>'
            f'<p>{e(it.get("blurb"))}</p>{linkhtml}</article>')

def press_hub_body():
    secs = [("In the media", "Sport Endorse and its founders, quoted for their expertise across Irish and international media."),
            ("Interviews & broadcast", "Radio, TV and podcast appearances."),
            ("Awards & recognition", "Industry recognition for innovation in athlete marketing."),
            ("Company news", "Partnerships, expansion and milestones.")]
    sec_id = {"In the media": "in-the-media", "Interviews & broadcast": "interviews-broadcast",
              "Awards & recognition": "awards-recognition", "Company news": "company-news"}
    present = [(n, s, [i for i in PRESS if i.get("section") == n]) for n, s in secs]
    present = [(n, s, its) for n, s, its in present if its]
    jump = "".join(f'<a href="#{sec_id[n]}">{html.escape(n)} <span>{len(its)}</span></a>' for n, s, its in present)
    jumpnav = f'<nav class="jumpnav" aria-label="Jump to a section">{jump}</nav>' if len(present) > 1 else ""
    blocks = []
    for idx, (name, sub, items) in enumerate(present):
        cards = "".join(press_card(i) for i in items)
        cls = "pressec light" if idx % 2 == 0 else "pressec"
        blocks.append(f'<section id="{sec_id[name]}" class="{cls}"><div class="wrap"><div class="section-head">'
                      f'<h2>{html.escape(name)}</h2><p class="muted">{html.escape(sub)}</p></div>'
                      f'<div class="grid g3">{cards}</div></div></section>')
    outlets = "Irish Independent, RTÉ, Newstalk, Virgin Media and Radio Kerry"
    hero = (f'<section class="hero"><div class="wrap">'
            f'<p class="eyebrow">Press &amp; Media</p>'
            f'<h1>Sport Endorse <span>in the news</span></h1>'
            f'<div class="answer"><p>Sport Endorse and its co-founders are regularly featured across Irish and international media - from expert commentary in the {outlets} to national radio, TV and podcast interviews, plus industry-award recognition and partnership news. Here\'s a round-up of where Sport Endorse has been covered.</p></div>'
            f'{jumpnav}'
            f'<p class="muted" style="margin-top:16px">Media enquiries: <a href="mailto:info@sportendorse.com">info@sportendorse.com</a></p>'
            f'</div></section>')
    cta = ('<section class="light"><div class="wrap" style="text-align:center">'
           '<h2>Media or partnership enquiry?</h2>'
           '<p class="lead muted" style="margin:12px auto 24px;max-width:600px">We\'re always happy to talk athlete marketing, NIL and the business of sport.</p>'
           '<a class="btn gold" href="mailto:info@sportendorse.com">Get in touch</a></div></section>')
    return hero + "".join(blocks) + cta

def press_ld():
    items = []
    for n, it in enumerate(PRESS, 1):
        li = {"@type": "ListItem", "position": n, "name": it.get("title", "")}
        if it.get("page"):
            li["url"] = canon(it["page"])
        elif it.get("url"):
            li["url"] = it["url"]
        items.append(li)
    return [{"@context": "https://schema.org", "@type": "CollectionPage",
             "name": "Sport Endorse in the news",
             "description": "Press coverage, media appearances and recognition for Sport Endorse.",
             "url": canon("press.html")},
            {"@context": "https://schema.org", "@type": "ItemList", "itemListElement": items}]

# ---- Press releases (own article pages at /press/<slug>) ---------------------
# content/press-releases.json holds each release: page settings, headline,
# key facts, body (markdown), Q&A and end matter. Each one is built as
# press/<slug>.html with NewsArticle JSON-LD and gets a card at the top of
# "Company news" on the hub. The image is optional: if the file named in
# "image" is not in the repo yet, the page and card are built without it.
RELEASES = sorted((_load_json("content/press-releases.json") or {}).get("releases", []),
                  key=lambda r: r.get("date", ""), reverse=True)

def _rel_has_image(r):
    return bool(r.get("image")) and os.path.exists(os.path.join(OUT, r["image"]))

def _rel_inline(t):
    """Inline markdown (*italic*, **bold**, links) for one-line fields."""
    return _re.sub(r"^<p>|</p>$", "", md_to_html(t))

def _rel_link(htm, phrase, url):
    """Link the first plain-text mention of phrase (never inside a tag or an existing link)."""
    if not url or not phrase:
        return htm
    href = url if _re.match(r"[a-z]+:|/", url) else "../" + url
    parts = _re.split(r"(<a\b.*?</a>|<[^>]+>)", htm, flags=_re.S)
    for n, part in enumerate(parts):
        if part.startswith("<") or phrase not in part:
            continue
        parts[n] = part.replace(phrase, f'<a href="{html.escape(href)}">{phrase}</a>', 1)
        break
    return "".join(parts)

def _rel_longdate(iso):
    d = _dt2.date.fromisoformat(iso[:10])
    return f"{d.day} {d.strftime('%B %Y')}"

def release_body(r):
    e = html.escape
    body = md_to_html(r.get("body", "")).replace("</blockquote>\n<blockquote>", "")
    for ln in r.get("links") or []:
        body = _rel_link(body, ln.get("phrase", ""), ln.get("url", ""))
    facts = "".join(f"<li><b>{e(k['label'])}:</b> {_rel_inline(k['text'])}</li>" for k in r.get("key_facts", []))
    facts = (f'<aside class="keyfacts" aria-labelledby="keyfacts-h"><h2 id="keyfacts-h">Key facts</h2><ul>{facts}</ul></aside>'
             if facts else "")
    qa = "".join(f"<h3>{e(x['question'])}</h3>\n<p>{_rel_inline(x['answer'])}</p>\n" for x in r.get("qa", []))
    qa = f'<h2 id="questions-and-answers">Questions and answers</h2>\n{qa}' if qa else ""
    about = md_to_html(r.get("about", ""))
    source = f'<p class="release-source">{_rel_inline(r["source"])}</p>' if r.get("source") else ""
    cover = (f'<figure class="postcover"><img src="../{e(r["image"])}" alt="{e(r.get("image_alt", ""))}" loading="eager" decoding="async"></figure>'
             if _rel_has_image(r) else "")
    sub = f'<p class="lead" style="margin-top:14px">{e(r["subhead"])}</p>' if r.get("subhead") else ""
    place = f'{e(r["dateline"])} &middot; ' if r.get("dateline") else ""
    return f"""
<section class="hero"><div class="wrap">
  <p class="eyebrow">Press release &middot; Company news</p>
  <h1>{e(r["headline"])}</h1>
  {sub}
  <div class="answer"><p>{e(r.get("standfirst", ""))}</p></div>
  <p class="post-meta">{place}<time datetime="{e(r["date"])}">{_rel_longdate(r["date"])}</time></p>
</div></section>
{cover}
<section class="light"><div class="wrap"><article class="prose release">
{facts}
{body}
{qa}
<hr>
{about}
{source}
</article>
<p style="margin-top:30px"><a href="../press.html#company-news">&larr; All press &amp; media</a></p>
</div></section>
<section class="light"><div class="wrap" style="text-align:center">
  <h2>Work with elite American athletes</h2>
  <p class="lead muted" style="margin:12px auto 24px;max-width:600px">Find, contract and pay verified athletes on one platform. A 15-minute demo shows how it works for your brand.</p>
  <a class="btn gold" href="../demo.html">Book a Demo</a> <a class="btn ghost" href="../brands.html">For Brands</a>
</div></section>
"""

def release_ld(r):
    url = canon(f"press/{r['slug']}.html")
    ld = {"@context": "https://schema.org", "@type": "NewsArticle",
          "headline": r["headline"], "description": r.get("meta_description", ""),
          "datePublished": r["date"], "dateModified": r.get("modified") or r["date"],
          "author": {"@id": BASE + "/#organization"}, "publisher": {"@id": BASE + "/#organization"},
          "mainEntityOfPage": url, "url": url, "inLanguage": "en"}
    if r.get("dateline"):
        ld["dateline"] = r["dateline"]
    if _rel_has_image(r):
        ld["image"] = f"{BASE}/{r['image']}"
    return ld

# A card for each release, newest first, ahead of the other Company news items.
PRESS = [dict(slug=r["slug"], date=r["date"], section="Company news", outlet="Press release",
              title=r["headline"], blurb=r.get("card_summary") or r.get("standfirst", ""),
              page=f"press/{r['slug']}.html", cta=r.get("card_link_text") or "Read the announcement",
              url="", se="", image=(r["image"] if _rel_has_image(r) else ""))
         for r in RELEASES] + PRESS

if PRESS:
    PAGES["press.html"] = dict(
        title="Sport Endorse in the News - Press & Media Coverage",
        desc="Press coverage and media appearances for Sport Endorse - featured in the Irish Independent, RT\u00c9, Newstalk, Virgin Media and more, plus awards and partnership news.",
        body=press_hub_body(), jsonld=press_ld())

# ---- Terms & Conditions (legal page, English only) --------------------------
_terms_body = _load_text("content/terms-body.txt") or ""

if _terms_body:
    _terms_page_body = (
        '<section class="hero"><div class="wrap">'
        '<p class="eyebrow">Legal</p>'
        '<h1>Terms &amp; <span>Conditions</span></h1>'
        '<div class="answer"><p>These are the platform and services terms and conditions for Sport Endorse Limited. By registering for or using the Sport Endorse platform, products or services, you agree to them.</p></div>'
        '</div></section>'
        '<section class="light"><div class="wrap"><div class="legaldoc">' + _terms_body + '</div></div></section>'
    )
    PAGES["terms-and-conditions.html"] = dict(
        title="Terms & Conditions | Sport Endorse",
        desc="Sport Endorse Limited platform and services terms and conditions - the agreement governing use of the Sport Endorse platform, products and services.",
        body=_terms_page_body,
        jsonld=[{"@context": "https://schema.org", "@type": "WebPage",
                 "name": "Terms & Conditions", "url": canon("terms-and-conditions.html"),
                 "isPartOf": {"@type": "WebSite", "name": "Sport Endorse", "url": BASE}}])

# ---- SoFi student offer disclosures (partner legal page, English only) ------
# Deliberately absent from LOCALIZED_SLUGS and TEXT_LOCALIZED_SLUGS, so it builds
# at /sofistudentoffer only and carries just hreflang en + x-default. Copy lives in
# content/ so it can be revised without touching code; styling reuses .legaldoc.
_sofi_body = _load_text("content/sofi-disclosures.html") or ""

if _sofi_body:
    PAGES["sofistudentoffer.html"] = dict(
        title="SoFi Checking & Savings - Disclosures | Sport Endorse",
        desc="Disclosures for the SoFi Checking and Savings student offer: bonus terms, APY rates, fees, FDIC insurance, ATM access, overdraft coverage and APY boost.",
        body=('<section class="hero"><div class="wrap">'
              '<p class="eyebrow">Disclosures</p>'
              '<h1>SoFi Checking &amp; Savings</h1>'
              '</div></section>'
              '<section class="light"><div class="wrap"><div class="legaldoc">'
              + _sofi_body +
              '</div></div></section>'),
        jsonld=[{"@context": "https://schema.org", "@type": "WebPage",
                 "name": "SoFi Checking & Savings - Disclosures",
                 "url": canon("sofistudentoffer.html"),
                 "isPartOf": {"@type": "WebSite", "name": "Sport Endorse", "url": BASE}}])

for slug, p in PAGES.items():
    with open(os.path.join(OUT, slug), "w", encoding="utf-8") as f:
        f.write(page(slug, p["title"], p["desc"], p["body"], p.get("jsonld"), active=slug))
    print("built", slug)

# ---- Regional English editions: /us/ /uk/ /ie/ /za/ --------------------------
def _edition_stories(htm, region, label, n=6):
    """Give the IE/UK editions a section of real campaigns delivered in that
    market (from content/stories.json) - genuine regional proof, not just a
    swapped sentence. Skipped for markets with no regional case studies yet."""
    picks = [st for st in STORIES if st.get("region") == region and st.get("cover")][:n]
    if len(picks) < 3:
        return htm
    where = "the UK" if region == "uk" else label
    sec = (f'<section><div class="wrap"><div class="section-head"><p class="eyebrow">{html.escape(label)}</p>'
           f'<h2>Campaigns delivered in {html.escape(where)}</h2></div>'
           f'<div class="grid g3 storygrid">{"".join(story_card(st) for st in picks)}</div>'
           f'<p style="margin-top:18px"><a class="btn ghost" href="success-stories.html">See all success stories &rarr;</a></p>'
           f'</div></section>')
    sec = _prefix_links(sec, "../")
    marker = '<section class="light"><div class="wrap"><div class="section-head"><p class="eyebrow">FAQ</p>'
    i = htm.find(marker)
    if i < 0:
        i = htm.find("</main>")
    return htm[:i] + sec + htm[i:]

# Same English page, regional variant resolved at build time (see geo_editions.py)
# so each market's athletes, proof points and pricing sit on their own crawlable
# URL, cross-linked with hreflang en-US / en-GB / en-IE / en-ZA.
for cc, (region, _hl_code, _ogl, _label) in EDITIONS.items():
    edir = os.path.join(OUT, cc)
    os.makedirs(edir, exist_ok=True)
    for slug in EDITION_SLUGS:
        if slug not in PAGES:
            continue
        p = PAGES[slug]
        chrome = (_prefix_links(header(slug), "../"), _prefix_links(footer(), "../"))
        htm = page(slug, p["title"], p["desc"], _prefix_links(p["body"], "../"), p.get("jsonld"),
                   active=slug, lang=cc, prefix="../", chrome=chrome)
        htm = keep_links_in_edition(resolve_geo(htm, region))
        if slug in ("index.html", "brands.html"):
            htm = _edition_stories(htm, region, _label)
        with open(os.path.join(edir, slug), "w", encoding="utf-8") as f:
            f.write(htm)
        print("built", f"{cc}/{slug}")

# ---- Text-localized pages: /es/agencies.html etc. --------------------------
for lang in LOCALES:
    tmap = I18N.get(lang, {})
    ldir = os.path.join(OUT, lang)
    os.makedirs(ldir, exist_ok=True)
    for slug in TEXT_LOCALIZED_SLUGS:
        if lang not in LOC_AVAIL.get(slug, set()):
            continue
        p = PAGES[slug]
        body = localize.localize_html(_strip_sepitch(p["body"]), tmap)
        title = seo_title(localize.tr(p["title"], tmap), limit=70)
        desc = seo_desc(localize.tr(p["desc"], tmap), 160)
        chrome = (localize.localize_html(_prefix_links(header(slug), "../"), tmap),
                  localize.localize_html(_prefix_links(footer(), "../"), tmap))
        with open(os.path.join(ldir, slug), "w", encoding="utf-8") as f:
            f.write(page(slug, title, desc, body, p.get("jsonld"),
                         active=slug, lang=lang, prefix="../", chrome=chrome))
        print("built", f"{lang}/{slug}")

# ---- Localized builds: /es/ /fr/ /de/ /it/ ---------------------------------
import locale_pages
SHARED = dict(ENTITY=ENTITY, BASE=BASE, TODAY=TODAY, ATHLETES=ATHLETES, TEAM=TEAM,
              plan_builder_block=plan_builder_block, logos_wall=logos_wall, team_grid=team_grid,
              ATHLETES_CUSTOM=ATHLETES_CUSTOM,
              VIDEO_ID=VIDEO_ID, video_section=video_section, video_ld=video_ld,
              faq_ld=faq_ld, profile_card=profile_card, team_card=team_card,
              geo_profile_grids=geo_profile_grids, REGION_ROSTER=REGION_ROSTER,
              custom_package_section=custom_package_section, sa_plan_block=sa_plan_block,
              STORIES=STORIES, ITALY_ROSTER=ITALY_ROSTER, DACH_ROSTER=DACH_ROSTER, DUTCH_ROSTER=DUTCH_ROSTER, IRELAND_ROSTER=IRELAND_ROSTER, BRANDS_PITCH_L10N=BRANDS_PITCH_L10N,
              # Languages that actually get a localized demo page. Dutch has no
              # i18n.json entry, so /nl/demo.html is never built - those pages must
              # link out to the English /demo rather than a dead sibling.
              DEMO_LANGS=frozenset(LOC_AVAIL.get("demo.html", ())))
for lang in LOCALES:
    ldir = os.path.join(OUT, lang)
    os.makedirs(ldir, exist_ok=True)
    for slug, p in locale_pages.build(lang, SHARED).items():
        with open(os.path.join(ldir, slug), "w", encoding="utf-8") as f:
            f.write(page(slug, p["title"], p["desc"], p["body"], p.get("jsonld"),
                         active=slug, lang=lang, prefix="../", chrome=p["chrome"]))
        print("built", f"{lang}/{slug}")

# robots.txt - explicitly allow AI crawlers (Cloudflare may still block at the edge; see README)
with open(os.path.join(OUT, "robots.txt"), "w", encoding="utf-8") as f:
    f.write("""# Sport Endorse - search & answer-engine access policy
User-agent: *
Allow: /

User-agent: GPTBot
Allow: /

User-agent: OAI-SearchBot
Allow: /

User-agent: ChatGPT-User
Allow: /

User-agent: PerplexityBot
Allow: /

User-agent: ClaudeBot
Allow: /

User-agent: Claude-SearchBot
Allow: /

User-agent: Google-Extended
Allow: /

Sitemap: https://www.sportendorse.com/sitemap.xml
""")
print("built robots.txt")

# llms.txt - clean markdown directory for AI crawlers
with open(os.path.join(OUT, "llms.txt"), "w", encoding="utf-8") as f:
    f.write(f"""# Sport Endorse

> {POSITIONING}

Founded in Dublin by Trevor Twamley and Declan Bourke. Platform live since 2021.
12,000+ verified elite athletes, 280+ sports, 120+ countries. Offices: Dublin (HQ), Indianapolis and Hilton (KZN, South Africa).
Pricing: brand subscriptions are a single flat rate in every market - 700 (USD/EUR/GBP) per quarter or 1,799 (USD/EUR/GBP) per year - with a transparent 14–18% platform commission deducted from the athlete's deal payment, plus custom full-service campaign management. Athletes join free. Agent Partner subscriptions for sports agencies (three roster tiers, 20–40% commission share-back) launching soon. Marketing/creative agencies run client campaigns on standard brand subscriptions.

## Regional editions (English)
- [USA]({BASE}/us), [UK]({BASE}/uk), [Ireland]({BASE}/ie), [South Africa]({BASE}/za): the home, brands, athletes, pricing and sports-agency pages with that market's proof points, campaigns and currency. The unprefixed English site is the global edition.

## Key pages
- [Brand Hub / entity facts]({BASE}/about): canonical company facts and founder profiles
- [For Brands]({BASE}/brands): how brands discover and manage verified athletes
- [Athlete profiles]({BASE}/athletes): what a verified athlete profile contains (illustrative samples)
- [Sports agencies]({BASE}/sports-agencies): commercial deals for athlete rosters, Agent Partner Programme with 20–40% share-back
- [Blog]({BASE}/blog/): athlete marketing insights, pricing analysis and NIL guidance - full posts, no gating
- [Careers]({BASE}/careers): join the founder-led team building the platform
- [Strategic partners]({BASE}/strategic-partners): vetted service bench - videography, PR, creative, advisory
- [Affiliates]({BASE}/affiliates): earn recurring commission referring brand subscriptions
- [Sport Endorse Academy]({BASE}/academy): overview of the athlete-education sister site (52 lessons on NIL, personal brand, contracts, pricing, taxes) (public platform launching soon)
- [Marketing agencies]({BASE}/marketing-agencies): verified athletes for client campaigns, per-client briefs and reporting
- [Pricing]({BASE}/subscription): flat 700 per quarter or 1,799 per year (USD/EUR/GBP), all markets
- [Platform comparison]({BASE}/compare-athlete-marketing-platforms): Sport Endorse vs Opendorse, OpenSponsorship, Pickstar
- [Universities & NIL]({BASE}/universities): international athlete access, Sport Endorse Academy, student-athlete success
- [Healthcare solution]({BASE}/healthcare-athlete-marketing): compliance-first athlete marketing for health and pharma brands
- [Finance & insurance]({BASE}/regulated-industries): finance, banking, insurance and corporate engagement
- [Campaign measurement]({BASE}/campaign-measurement): ROI tracking and reporting
- [Why athlete sourcing is broken]({BASE}/why-athlete-sourcing-is-broken): the problem the platform solves
- [Success stories]({BASE}/success-stories): full case studies (Active Iron, WHOOP, Puma)
- [FAQs]({BASE}/faqs): direct answers to the 25 questions buyers ask most
- [Help Centre]({BASE}/help/): how-to guides and answers for brands, athletes, agencies and universities - pricing, deals, billing, getting started
""")
print("built llms.txt")

# ---- Blog build --------------------------------------------------------------
POSTS = load_posts()
os.makedirs(os.path.join(OUT, "blog"), exist_ok=True)
_bchrome = (_prefix_links(header("blog/index.html"), "../"), _prefix_links(footer(), "../"))
for p in POSTS:
    with open(os.path.join(OUT, "blog", p["slug"] + ".html"), "w", encoding="utf-8") as f:
        f.write(page(f"blog/{p['slug']}.html",
                     seo_title(p["title"], " | Sport Endorse Blog"),
                     seo_desc(p["desc"]), post_body(p, POSTS),
                     jsonld=[post_ld(p)], prefix="../", chrome=_bchrome, og_image=p.get("image")))
    print("built", f"blog/{p['slug']}.html")
with open(os.path.join(OUT, "blog", "index.html"), "w", encoding="utf-8") as f:
    f.write(page("blog/index.html",
                 "Blog - Sports Marketing Insights & Sponsorship Trends | Sport Endorse",
                 "Athlete marketing analysis, sponsorship pricing, NIL and the business of sport - published in full by the Sport Endorse team.",
                 blog_index_body(POSTS), jsonld=[], prefix="../", chrome=_bchrome))
with open(os.path.join(OUT, "blog", "rss.xml"), "w", encoding="utf-8") as f:
    f.write(blog_rss(POSTS))
print("built blog/index.html + rss.xml (", len(POSTS), "posts )")

# ---- Help centre build -------------------------------------------------------
import help_center
os.makedirs(os.path.join(OUT, "help"), exist_ok=True)
_hchrome = (_prefix_links(header("help/index.html"), "../"), _prefix_links(footer(), "../"))
_hctx = {"BASE": BASE}
HELP_PAGES = help_center.pages(_hctx)

def _help_redirect_page(title, to):
    """A retired help address: noindex, sends the visitor (with the #fragment) to `to`."""
    t, u = html.escape(title), html.escape(to)
    return (f'<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<title>{t}</title>\n'
            f'<meta name="robots" content="noindex, follow">\n'
            f'<meta http-equiv="refresh" content="0; url={u}">\n'
            f'<script>location.replace({json.dumps(to)});</script>\n</head>\n<body>\n'
            f'<p>This page has moved to the <a href="{u}">Sport Endorse help centre</a>.</p>\n</body>\n</html>\n')

for hp in HELP_PAGES:
    fn = hp["path"].split("/", 1)[1]
    with open(os.path.join(OUT, "help", fn), "w", encoding="utf-8") as f:
        if hp.get("redirect"):
            f.write(_help_redirect_page(hp["title"], hp["redirect"]))
        else:
            f.write(page(hp["path"], hp["title"], hp["desc"], hp["body"],
                         jsonld=hp.get("jsonld"), prefix="../", chrome=_hchrome))
    print("built", hp["path"], "(redirect to " + hp["redirect"] + ")" if hp.get("redirect") else "")
with open(os.path.join(OUT, "help", "search-index.json"), "w", encoding="utf-8") as f:
    json.dump(help_center.search_index(_hctx), f, ensure_ascii=False)
print("built help/search-index.json (", len(help_center.search_index(_hctx)), "live articles )")

# Help centre content for the browser. The team edits content/help-knowledge-base.json
# (served nowhere: /content/* is 404 in vercel.json); the page reads this stripped copy,
# which has no internal review fields and no entries on hold. api/support-chat.py reads
# the full file.
_hkb = _load_json("content/help-knowledge-base.json")
if isinstance(_hkb, dict) and isinstance(_hkb.get("entries"), list):
    # The file is CMS-editable (admin/config.yml), so a bad edit must never stop the
    # build: problems are printed as warnings and the last good public copy is kept.
    try:
        _hvid = os.path.join(OUT, "assets", "videos")
        for _w in help_center.check_kb(_hkb, _hvid)[:25]:
            print("WARNING: help content:", _w)
        _hkb_pub = help_center.public_kb(_hkb, _hvid)
        _hkb_txt = json.dumps(_hkb_pub, ensure_ascii=False, separators=(",", ":"))
        with open(os.path.join(OUT, "help", "knowledge-base.json"), "w", encoding="utf-8") as f:
            f.write(_hkb_txt)
        print("built help/knowledge-base.json (", len(_hkb_pub["entries"]), "of", len(_hkb["entries"]), "entries;",
              sum(1 for g in _hkb_pub["guides"] if g.get("url")), "of", len(_hkb_pub["guides"]), "video guides linked )")
    except Exception as _e:
        print(f"WARNING: content/help-knowledge-base.json could not be published ({_e!r}) - help/knowledge-base.json not rebuilt")
else:
    print("WARNING: content/help-knowledge-base.json missing or invalid - help/knowledge-base.json not rebuilt")

# ---- Success-story detail pages ---------------------------------------------
os.makedirs(os.path.join(OUT, "success-stories"), exist_ok=True)
_sschrome = (_prefix_links(header("success-stories.html"), "../"), _prefix_links(footer(), "../"))
for _s in STORIES:
    # An editor-supplied meta title/description is used verbatim; otherwise derive from title/blurb.
    with open(os.path.join(OUT, "success-stories", _s["id"] + ".html"), "w", encoding="utf-8") as f:
        f.write(page(f"success-stories/{_s['id']}.html",
                     _s.get("meta_title") or seo_title(_s["title"], " | Sport Endorse"),
                     _s.get("meta_desc") or seo_desc(_s.get("blurb", "") or _s["title"]),
                     story_page(_s), jsonld=story_ld(_s), active="success-stories.html",
                     prefix="../", chrome=_sschrome, og_image=story_image_abs(_s), og_type="article"))
print("built", len(STORIES), "success-stories/ detail pages")

# ---- Press-release pages ----------------------------------------------------
if RELEASES:
    os.makedirs(os.path.join(OUT, "press"), exist_ok=True)
    _prchrome = (_prefix_links(header("press.html"), "../"), _prefix_links(footer(), "../"))
    for _r in RELEASES:
        with open(os.path.join(OUT, "press", _r["slug"] + ".html"), "w", encoding="utf-8") as f:
            f.write(page(f"press/{_r['slug']}.html", _r.get("title_tag") or seo_title(_r["headline"]),
                         _r.get("meta_description") or seo_desc(_r.get("standfirst", "")),
                         release_body(_r), jsonld=[release_ld(_r)], active="press.html",
                         prefix="../", chrome=_prchrome, og_type="article",
                         og_title=_r.get("social_title"), og_desc=_r.get("social_description"),
                         og_image=(f"{BASE}/{_r['image']}" if _rel_has_image(_r) else None)))
        print("built", f"press/{_r['slug']}.html", "" if _rel_has_image(_r) else "(no image yet: add " + str(_r.get("image")) + ")")

# sitemap.xml - every language version listed, cross-annotated with hreflang
def sm_entry(slug, lang):
    langs = LOC_AVAIL.get(slug, set())
    alts = ""
    if langs or slug in EDITION_SLUGS:
        alts = f'<xhtml:link rel="alternate" hreflang="en" href="{canon(slug)}"/>'
        alts += "".join(f'<xhtml:link rel="alternate" hreflang="{h}" href="{u}"/>'
                        for h, u in edition_alternates(slug))
        alts += "".join(f'<xhtml:link rel="alternate" hreflang="{l}" href="{canon(slug, l)}"/>'
                        for l in LOCALES if l in langs)
        alts += f'<xhtml:link rel="alternate" hreflang="x-default" href="{canon(slug)}"/>'
    return f"<url><loc>{canon(slug, lang)}</loc><lastmod>{TODAY}</lastmod>{alts}</url>"

urls = "".join(sm_entry(s, "en") for s in PAGES)
urls += "".join(sm_entry(s, l) for s in LOC_AVAIL for l in LOCALES if l in LOC_AVAIL.get(s, set()))
urls += "".join(sm_entry(s, cc) for s in EDITION_SLUGS if s in PAGES for cc in EDITIONS)
urls += sm_entry("blog/index.html", "en")
urls += "".join(sm_entry(f"press/{r['slug']}.html", "en") for r in RELEASES)
urls += "".join(sm_entry(f"blog/{p['slug']}.html", "en") for p in POSTS)
urls += "".join(sm_entry(hp["path"], "en") for hp in HELP_PAGES if not hp.get("redirect"))
urls += "".join(sm_entry(f"success-stories/{s['id']}.html", "en") for s in STORIES)
with open(os.path.join(OUT, "sitemap.xml"), "w", encoding="utf-8") as f:
    f.write('<?xml version="1.0" encoding="UTF-8"?>'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            f'xmlns:xhtml="http://www.w3.org/1999/xhtml">{urls}</urlset>')
print("built sitemap.xml")
_loc_count = len(LOCALES) * len(LOCALIZED_SLUGS) + sum(len(LOC_AVAIL.get(s, set()) & set(LOCALES)) for s in TEXT_LOCALIZED_SLUGS)



# ---- Root-absolute links in language / edition folders -----------------------
# A folder's home page is served at /es or /uk (no trailing slash), where a
# relative href="brands.html" would resolve to the ENGLISH /brands.html.
# Rewriting to root-absolute paths (/es/brands.html, /about.html) makes every
# link correct whatever URL form the page is reached by.
import glob as _glob
_rel_re = _re.compile(r'((?:href|src)=")(?!(?:[a-z]+:|//|/|#))([^"]*)(")')
for _folder in tuple(LOCALES) + tuple(EDITIONS):
    for _f in _glob.glob(os.path.join(OUT, _folder, "*.html")):
        _h = open(_f, encoding="utf-8").read()
        def _abs(m, _folder=_folder):
            u = m.group(2)
            if u.startswith("../"):
                u = "/" + u[3:]
            else:
                # a page that isn't built in this folder (e.g. school-rugby in /de/)
                # falls back to the English page rather than a 404
                target = u.split("#")[0].split("?")[0]
                exists = (not target) or os.path.exists(os.path.join(OUT, _folder, target))
                u = f"/{_folder}/{u}" if exists else f"/{u}"
            return m.group(1) + u + m.group(3)
        _new = _rel_re.sub(_abs, _h)
        if _new != _h:
            open(_f, "w", encoding="utf-8").write(_new)

# ---- Internal links point at canonical (clean) URLs ---------------------------
# Canonicals are extension-less (/campaign-measurement); vercel.json cleanUrls
# 308-redirects /campaign-measurement.html to it. Linking to the .html form
# costs every click and crawl a redirect hop, so page links are rewritten to the
# canonical form: brands.html -> /brands, es/index.html -> /es, index.html -> /.
# (Local preview therefore needs a server with clean-URL support, e.g.
# `npx serve` - see README.)
import posixpath as _pp
_href_re = _re.compile(r'(href=")([^"#?]+\.html)((?:[#?][^"]*)?")')
def _clean_href(page_rel, m):
    u = m.group(2)
    if _re.match(r"[a-z][a-z0-9+.-]*:|//", u):
        return m.group(0)                      # external / mailto / tel
    if not u.startswith("/"):
        u = "/" + _pp.normpath(_pp.join(_pp.dirname(page_rel), u)).lstrip("./")
    u = u[:-5]                                 # drop .html
    if u == "/index":
        u = "/"
    elif u.endswith("/index"):
        u = u[:-6]
    return m.group(1) + u + m.group(3)
_cleaned = 0
for _f in _glob.glob(os.path.join(OUT, "**", "*.html"), recursive=True):
    _rel = os.path.relpath(_f, OUT).replace(os.sep, "/")
    if _rel.startswith(("admin/", "content/", "node_modules/")) or _rel in ("toolkit.html", "toolkit-unlocked.html", "sport-endorse-roi-calculator.html") \
            or _rel.startswith(("survey/", "sportendorse/")):
        continue
    _h = open(_f, encoding="utf-8").read()
    _new = _href_re.sub(lambda m, r=_rel: _clean_href(r, m), _h)
    if _new != _h:
        open(_f, "w", encoding="utf-8").write(_new)
        _cleaned += 1
print("Clean internal links on", _cleaned, "pages")

# ---- Cache-busting: stamp CSS/JS asset references with a content hash ----
# Unversioned asset URLs let a browser pair a cached old stylesheet with a new
# script after a deploy (or vice versa), which surfaces as features working on
# some pages/languages and not others. The hash changes only when the assets do.
import hashlib as _hl, glob as _gl, re as _re2
_vsrc = b""
for _a in ("style.css", "theme-brand.css", "site.js", "motion.js", "brands-pitch.js", "brands-pitch.es.js", "brands-pitch.fr.js", "brands-pitch.it.js", "brands-pitch.de.js", "brands-pitch.nl.js", "i18n-avail.js"):
    _p = os.path.join(OUT, "assets", _a)
    if os.path.exists(_p):
        _vsrc += open(_p, "rb").read()
ASSET_V = _hl.md5(_vsrc).hexdigest()[:8]
_stamp_re = _re2.compile(r'(assets/(?:style\.css|theme-brand\.css|site\.js|motion\.js|brands-pitch\.js|brands-pitch\.(?:es|fr|it|de|nl)\.js|i18n-avail\.js))(?:\?v=[0-9a-f]+)?(")')
_stamped = 0
for _f in _gl.glob(os.path.join(OUT, "**", "*.html"), recursive=True):
    _rel = os.path.relpath(_f, OUT).replace(os.sep, "/")
    if _rel.startswith(("admin/", "content/")):
        continue
    _h = open(_f, encoding="utf-8").read()
    _new = _stamp_re.sub(r"\1?v=" + ASSET_V + r"\2", _h)
    if _new != _h:
        open(_f, "w", encoding="utf-8").write(_new)
        _stamped += 1
print("Cache-busted", _stamped, "pages with asset version", ASSET_V)

# The help centre's own CSS/JS (used only by help/index.html) get their own hash,
# so changing them doesn't re-stamp every page on the site.
_hsrc = b"".join(open(os.path.join(OUT, "assets", _a), "rb").read()
                 for _a in ("help-centre.css", "help-centre.js") if os.path.exists(os.path.join(OUT, "assets", _a)))
HELP_ASSET_V = _hl.md5(_hsrc).hexdigest()[:8]
_hstamp_re = _re2.compile(r'(assets/help-centre\.(?:css|js))(?:\?v=[0-9a-f]+)?(")')
_hidx = os.path.join(OUT, "help", "index.html")
if os.path.exists(_hidx):
    _h = open(_hidx, encoding="utf-8").read()
    _new = _hstamp_re.sub(r"\1?v=" + HELP_ASSET_V + r"\2", _h)
    if _new != _h:
        open(_hidx, "w", encoding="utf-8").write(_new)
    print("Cache-busted help/index.html with help asset version", HELP_ASSET_V)

print("DONE:", len(PAGES), "English pages +", _loc_count, "localized pages (", len(LOCALIZED_SLUGS), "native +", _loc_count - len(LOCALES)*len(LOCALIZED_SLUGS), "text-localized )")
