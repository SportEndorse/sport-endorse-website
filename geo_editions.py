"""Regional English editions (/us/, /uk/, /ie/, /za/).

The English root pages carry every regional variant in the markup
(`data-geo="..."` blocks) and site.js shows the one that matches the visitor.
That is fine for people, but Google crawls mostly from the US, so it only ever
indexes one variant. The editions fix that: each one is a separate URL whose
HTML has the regional variant resolved at build time - non-matching blocks are
removed, matching ones are made visible - and the whole cluster is tied
together with hreflang (en-US, en-GB, en-IE, en-ZA + en/x-default root).

Only pages whose content genuinely differs by region get an edition (see
EDITION_SLUGS); near-identical country copies would just be folded together by
Google as duplicates.
"""
import re
from html.parser import HTMLParser

# folder -> (region code used by data-geo/site.js, hreflang, og:locale, label)
EDITIONS = {
    "us": ("us", "en-US", "en_US", "USA"),
    "uk": ("uk", "en-GB", "en_GB", "UK"),
    "ie": ("ie", "en-IE", "en_IE", "Ireland"),
    "za": ("za", "en-ZA", "en_ZA", "South Africa"),
}

# Pages with substantive regional differences (hero proof lines, rosters,
# pricing / currency, agency tiers). Add a slug here once it has real
# region-specific content.
EDITION_SLUGS = ("index.html", "brands.html", "athletes.html",
                 "subscription.html", "sports-agencies.html")

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
        "meta", "param", "source", "track", "wbr"}


class _GeoScanner(HTMLParser):
    """Records the [start, end) offsets of every element carrying data-geo."""

    def __init__(self, text):
        super().__init__(convert_charrefs=False)
        self.text = text
        self.line_off = [0]
        for m in re.finditer("\n", text):
            self.line_off.append(m.end())
        self.stack = []      # [tag, geo_or_None, start_offset, starttag_text]
        self.found = []      # (start, starttag_end, end, geo)

    def _off(self):
        line, col = self.getpos()
        return self.line_off[line - 1] + col

    def handle_starttag(self, tag, attrs):
        start = self._off()
        raw = self.get_starttag_text() or ""
        geo = dict(attrs).get("data-geo")
        if tag in VOID:
            if geo is not None:
                self.found.append((start, start + len(raw), start + len(raw), geo))
            return
        self.stack.append([tag, geo, start, len(raw)])

    def handle_startendtag(self, tag, attrs):
        start = self._off()
        raw = self.get_starttag_text() or ""
        geo = dict(attrs).get("data-geo")
        if geo is not None:
            self.found.append((start, start + len(raw), start + len(raw), geo))

    def handle_endtag(self, tag):
        off = self._off()
        end = self.text.index(">", off) + 1
        # pop to the matching open tag (tolerates sloppy nesting like <p> auto-close)
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                for t, geo, s, ln in self.stack[i:][::-1]:
                    if geo is not None:
                        self.found.append((s, s + ln, end if t == tag else end, geo))
                del self.stack[i:]
                break


def resolve_geo(html_text, region):
    """Return html_text with data-geo blocks resolved for one region:
    matching blocks become visible (class geo-on), the rest are deleted."""
    sc = _GeoScanner(html_text)
    sc.feed(html_text)
    sc.close()
    # outermost-first; skip anything nested inside a block already removed
    blocks = sorted(set(sc.found), key=lambda b: (b[0], -b[2]))
    edits = []          # (start, end, replacement)
    removed_until = -1
    for start, tag_end, end, geo in blocks:
        if start < removed_until:
            continue
        if region in geo.split():
            tag = html_text[start:tag_end]
            if re.search(r'\bclass="', tag):
                if not re.search(r'class="[^"]*\bgeo-on\b', tag):
                    tag = re.sub(r'\bclass="', 'class="geo-on ', tag, count=1)
            else:
                tag = tag[:-1].rstrip("/").rstrip() + ' class="geo-on">' if not tag.endswith("/>") \
                    else tag[:-2].rstrip() + ' class="geo-on"/>'
            edits.append((start, tag_end, tag))
        else:
            edits.append((start, end, ""))
            removed_until = end
    out, pos = [], 0
    for start, end, rep in sorted(edits):
        if start < pos:
            continue
        out.append(html_text[pos:start])
        out.append(rep)
        pos = end
    out.append(html_text[pos:])
    # any surviving geo-on that belongs to another region was removed above;
    # strip stray default geo-on from blocks that no longer exist is not needed.
    return "".join(out)


def keep_links_in_edition(html_text):
    """Inside /xx/, links to other edition pages stay in the edition
    (../brands.html -> brands.html); everything else keeps its ../ prefix."""
    pat = "|".join(re.escape(s) for s in EDITION_SLUGS)
    return re.sub(r'(href=")\.\./(' + pat + r')(?=["#?])', r"\1\2", html_text)
