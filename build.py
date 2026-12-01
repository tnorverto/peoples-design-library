"""Build The People's Design Library website from the Google Sheet.

Downloads the spreadsheet as a zipped web page (the only export that keeps
EVERY hyperlink, including several per cell), parses each sheet's HTML,
detects section headers by their background colour, captures the
Tips & Tricks sidebars, and injects everything into shell.html
to produce index.html.

Usage:  python build.py             (downloads from SHEET_ID)
        python build.py export.zip  (uses a local zip instead)
        python build.py folder/     (uses an already-unzipped folder)
"""
import io, json, os, re, sys, zipfile, urllib.request
from pathlib import Path
from urllib.parse import urlparse, quote
from bs4 import BeautifulSoup

SHEET_ID = "13GStMRQfbn5glWVkUPqFtW1oovyKhMDdRKD3m5cstBg"
EXPORT_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=zip"

# (html file name, display name, call-number code, spine color)
COLLECTIONS = [
    ("GRAPHIC   GENERAL DESIGN", "Graphic & General Design", "GD", "#2E6E7E"),
    ("VIDEO   ANIMATION   SOUND", "Video, Animation & Sound", "VA", "#7A4E8C"),
    ("ARCHITECTURE   3D", "Architecture & 3D", "AR", "#B07A2A"),
    ("AI   SOFTWARE   PLUGINS", "AI, Software & Plugins", "AI", "#3D6B35"),
    ("TUTORIALS", "Tutorials", "TU", "#34518F"),
    ("EXTRAS", "Extras", "EX", "#A8502F"),
]

SECTION_RENAME = {
    "SOUND DESIGN / ENGEENEERING": "SOUND DESIGN / ENGINEERING",
    "PERSONAL RECCOMENDATIONS ⬇️⬇️⬇️": "PERSONAL RECOMMENDATIONS",
}

EXCLUDE_SECTIONS = {"UNETHICAL TOOLS"}   # never published to the site

FIRE = re.compile("\U0001F525+")
PIRATE = re.compile("\U0001F3F4\u200d\u2620\ufe0f|\u200d")
WS = re.compile(r"\s+")
TIPS_RE = re.compile(r"^Tips\s*&\s*tricks!?\s*[-–—:]?\s*", re.I)
# bold sheet lines that are advice, not category names — parsed as tips
# (the durable convention is prefixing the cell with "Tips & tricks -")
TIP_LINES = {
    "framework to come up with ideas that stick",
    "proffessionally designed offer to keep customers",
    "professionally designed offer to keep customers",
}
KW_RE = re.compile(r"keyword|jargon|grammar", re.I)
PAT_RE = re.compile(r"^(Types of .+ Patterns|Historic Wallpapers)\s*:?\s*$", re.I)
COUNTRY_FLAGS = [
    (r"Italy|Italian", "🇮🇹"), (r"Spain|Spanish", "🇪🇸"), (r"France|French", "🇫🇷"),
    (r"Germany|German\b", "🇩🇪"), (r"Netherlands|Holland|Dutch", "🇳🇱"),
    (r"Denmark|Danish", "🇩🇰"), (r"Sweden|Swedish|Sweeden", "🇸🇪"), (r"Norway|Norwegian", "🇳🇴"),
    (r"Finland|Finnish", "🇫🇮"), (r"Iceland", "🇮🇸"),
    (r"\bUK\b|England|Britain|United Kingdom|Scotland", "🇬🇧"),
    (r"\bUSA\b|\bUS\b|United States", "🇺🇸"),
    (r"Portugal|Portuguese", "🇵🇹"), (r"Poland|Polish", "🇵🇱"), (r"Switzerland|Swiss", "🇨🇭"),
    (r"Austria(?!lia)", "🇦🇹"), (r"Belgium|Belgian", "🇧🇪"), (r"Ireland|Irish", "🇮🇪"),
    (r"Greece|Greek", "🇬🇷"), (r"Japan\b|Japanese", "🇯🇵"), (r"China\b|Chinese", "🇨🇳"),
    (r"India\b|Indian", "🇮🇳"), (r"Turkey|Turkish", "🇹🇷"), (r"Iran\b|Persia\b|Persian", "🇮🇷"),
    (r"Moro?cc?o|Moroccan|Morroco", "🇲🇦"), (r"Egypt", "🇪🇬"), (r"Mexico|Mexican", "🇲🇽"),
    (r"Brazil|Brasil", "🇧🇷"), (r"Peru\b|Peruvian", "🇵🇪"), (r"Bolivia", "🇧🇴"), (r"Chile\b", "🇨🇱"),
    (r"Argentina", "🇦🇷"), (r"Canada|Canadian", "🇨🇦"), (r"Australia\b", "🇦🇺"),
    (r"Russia\b", "🇷🇺"), (r"Ukraine", "🇺🇦"), (r"Georgia\b", "🇬🇪"), (r"Armenia", "🇦🇲"),
    (r"Azerbaijan|\bAzer\b", "🇦🇿"), (r"Kazakh?stan|Kazajstan", "🇰🇿"),
    (r"Uzbekistan|\bUzbe\b", "🇺🇿"), (r"Tajikistan|\bTajiki\b", "🇹🇯"),
    (r"Nepal", "🇳🇵"), (r"Pakistan", "🇵🇰"), (r"Myanmar|\bMyanm\b", "🇲🇲"),
    (r"Thailand|Thai\b", "🇹🇭"), (r"Vietnam|\btnam\b", "🇻🇳"), (r"Korea\b|Korean", "🇰🇷"),
    (r"Cc?zech", "🇨🇿"), (r"Hungary", "🇭🇺"), (r"Romania|Rumania", "🇷🇴"), (r"Croatia", "🇭🇷"),
    (r"Israel", "🇮🇱"), (r"Nigeria", "🇳🇬"), (r"Indonesia", "🇮🇩"), (r"Singapore", "🇸🇬"),
    (r"Taiwan", "🇹🇼"), (r"Slovenia", "🇸🇮"), (r"Estonia", "🇪🇪"),
    # countries that show up in the collections but had no flag yet
    (r"\bCuba\b|Cuban", "🇨🇺"), (r"Puerto\s*Ric", "🇵🇷"), (r"Jamaica", "🇯🇲"),
    (r"Haiti", "🇭🇹"), (r"Colombia", "🇨🇴"), (r"Ecuador", "🇪🇨"),
    (r"Uruguay", "🇺🇾"), (r"Costa Rica", "🇨🇷"),
    (r"Senegal", "🇸🇳"), (r"\bMali\b|Malian", "🇲🇱"), (r"\bNiger\b", "🇳🇪"),
    (r"Cameroon", "🇨🇲"), (r"South Africa", "🇿🇦"), (r"Zimbabwe", "🇿🇼"),
    (r"Algeria", "🇩🇿"), (r"Ghana", "🇬🇭"), (r"Ethiopia", "🇪🇹"),
    (r"\bCongo\b", "🇨🇬"), (r"Western Sahara", "🇪🇭"),
    (r"New\s*Ze[a]?land", "🇳🇿"), (r"Serbia", "🇷🇸"), (r"Lithuania", "🇱🇹"),
    (r"Bulgaria", "🇧🇬"), (r"Belarus", "🇧🇾"), (r"Mongolia", "🇲🇳"),
    (r"Cambodia", "🇰🇭"), (r"Palestine", "🇵🇸"), (r"Lebanon", "🇱🇧"),
    (r"\bSyria\b|Syrian", "🇸🇾"),
]
COUNTRY_FLAGS = [(re.compile(p, re.I), f) for p, f in COUNTRY_FLAGS]

def flags_for(*texts):
    out = []
    for t in texts:
        if not t:
            continue
        for rx, f in COUNTRY_FLAGS:
            if f not in out and rx.search(t):
                out.append(f)
    return "".join(out[:4])


# ---------------------------------------------------------------- download
def download(path="sheet_export.zip"):
    print("Downloading sheet (web page export)…")
    req = urllib.request.Request(EXPORT_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=180) as r, open(path, "wb") as f:
        f.write(r.read())
    return path


def load_htmls(src):
    """Return {basename: html_text} from a zip file or folder."""
    out = {}
    p = Path(src)
    if p.is_dir():
        for f in p.glob("*.html"):
            out[f.stem] = f.read_text(encoding="utf-8", errors="replace")
    else:
        with zipfile.ZipFile(src) as z:
            for name in z.namelist():
                if name.lower().endswith(".html"):
                    out[Path(name).stem] = z.read(name).decode("utf-8", errors="replace")
    return out


# ---------------------------------------------------------------- helpers
def css_classes(html):
    return {m.group(1): m.group(2) for m in re.finditer(r"\.(s\d+)\{([^}]+)\}", html)}


def expand_grid(table):
    """Yield (row_index, col_index, td) with rowspan/colspan resolved."""
    occupied = {}  # (r, c) -> True for cells shadowed by spans
    for ri, tr in enumerate(table.find_all("tr")):
        ci = 0
        for td in tr.find_all(["td", "th"]):
            while occupied.pop((ri, ci), None):
                ci += 1
            rs = int(td.get("rowspan", 1) or 1)
            cs = int(td.get("colspan", 1) or 1)
            yield ri, ci, cs, td
            for dr in range(rs):
                for dc in range(cs):
                    if dr or dc:
                        occupied[(ri + dr, ci + dc)] = True
            ci += cs


def clean_text(t):
    return WS.sub(" ", PIRATE.sub("", t)).strip()


# bold lines that are notes, not headings: piracy warnings, the AI token legend, "ViewPort ❌ / Render ✔️" tips
NOT_HEADING = re.compile(r"^Pirated downloads|🪙|❌|✔️")


def clean_section(s):
    s = SECTION_RENAME.get(s, s)
    s = WS.sub(" ", FIRE.sub("", s)).strip().rstrip(":").strip()   # keep the pirate flag visible
    return s or "General"


def clean_name(n):
    pick = bool(FIRE.search(n))
    n = clean_text(FIRE.sub("", n)).strip(" -–—:").strip()
    if len(n) > 110:
        n = n[:110].rsplit(" ", 1)[0] + "…"
    return n, pick


def domain(u):
    try:
        d = urlparse(u).netloc.lower()
        return d[4:] if d.startswith("www.") else d
    except Exception:
        return ""


def link_title(u):
    """Readable name for a link the sheet left bare: the video title for YouTube,
    owner/repo for GitHub, the thread title for Reddit, @handle / post / reel for Instagram."""
    p = urlparse(u)
    d, parts = domain(u), [x for x in p.path.split("/") if x]
    try:
        if d in ("youtube.com", "m.youtube.com", "youtu.be"):
            q = "https://www.youtube.com/oembed?format=json&url=" + quote(u, safe="")
            with urllib.request.urlopen(q, timeout=10) as r:
                return clean_name(json.load(r).get("title", ""))[0]
    except Exception:
        pass
    if d == "github.com" and len(parts) >= 2:
        return f"{parts[0]}/{parts[1]}"
    if d == "reddit.com" and "comments" in parts and len(parts) > parts.index("comments") + 2:
        t = parts[parts.index("comments") + 2].replace("_", " ")
        return t[:1].upper() + t[1:]
    if d == "instagram.com" and parts:
        kind = {"p": "Instagram post", "reel": "Instagram reel", "reels": "Instagram reel", "tv": "Instagram video"}
        if parts[0] in kind:
            return kind[parts[0]]
        return "@" + parts[0]
    return ""


def good_href(h):
    return isinstance(h, str) and h.startswith(("http://", "https://"))


VARIANT_RE = re.compile(r"\d{1,4}|[A-Za-z]{1,2}")

def split_multilink(td, anchors, text):
    """Group a multi-anchor cell into main links, folding bare numbers/years/tiny
    labels ("1885", "2", "IG") into the preceding named link as extra links.
    Returns list of (name, url, alts) and a leftover note for single-main cells."""
    prefix = cell_prefix(td)
    mains = []
    for a in anchors:
        t = clean_text(a.get_text(" ", strip=True))
        if re.match(r"https?://", t):
            t = domain(a["href"]) or t
        url = a["href"].strip()
        is_variant = bool(t == "" or VARIANT_RE.fullmatch(t))
        if is_variant and mains:
            mains[-1][2].append([t or str(len(mains[-1][2]) + 2), url])
        elif is_variant and not mains and prefix:
            mains.append([prefix, url, []])
        else:
            name = f"{prefix} {t}".strip() if prefix else (t or domain(url))
            mains.append([name, url, []])
    if not mains:                       # all variants, no prefix: keep them separate
        mains = [[clean_text(a.get_text(" ", strip=True)) or domain(a["href"]), a["href"].strip(), []] for a in anchors]
    note = ""
    if len(mains) == 1:
        residual = text
        if prefix:
            residual = residual.replace(prefix, "", 1)
        for a in anchors:
            at = clean_text(a.get_text(" ", strip=True))
            if at:
                residual = residual.replace(at, "", 1)
        note = clean_text(re.sub(r"[/,]", " ", residual)).strip(" -–—:/").strip()
    return mains, note


def cell_prefix(td):
    """Text appearing before the first <a> in the cell."""
    first = td.find("a")
    if first is None:
        return ""
    parts = []
    for el in td.descendants:
        if el is first:
            break
        if isinstance(el, str):
            parts.append(el)
    return clean_text("".join(parts))


# ---------------------------------------------------------------- parsing
def parse_sheet(col_i, html):
    """Return (entries, tips). entries: (section, subheader, name, url, note)."""
    css = css_classes(html)

    def bg(td):
        cls = (td.get("class") or [None])[0]
        m = re.search(r"background-color:(#\w+)", css.get(cls or "", ""))
        c = m.group(1).lower() if m else None
        return None if c in (None, "#ffffff", "#fff") else c

    def is_bold(td):
        cls = (td.get("class") or [None])[0]
        return "font-weight:bold" in css.get(cls or "", "")

    def has_border_bottom(td):
        # the curator underlines column headers; artist/tool links never carry this border
        cls = (td.get("class") or [None])[0]
        return "border-bottom" in css.get(cls or "", "")

    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table") or soup

    cells = list(expand_grid(table))
    plain = {}                # (row, col) -> text of non-link, non-colored cells
    desc = {}                 # (row, col) -> text of any non-colored cell (the title left of a bare link)
    for ri, ci, span, td in cells:
        t = clean_text(td.get_text(" ", strip=True))
        if t and not td.find("a") and not bg(td):
            plain[(ri, ci)] = t
        if t and not bg(td) and not re.match(r"https?://", t):   # description cells may carry their own links
            desc[(ri, ci)] = clean_text(t.replace("🏴‍☠️", "").replace("🏴", "")).strip(" /")

    entries, tips = [], []
    ctx = []                  # (row, section, sub) of main-column links, for spatial tip matching
    col_section = {}          # col -> section name
    col_sub = {}              # col -> subheader
    global_hdr = None         # last full-width header: cells right of it on ITS OWN ROW keep the old sections

    def cur_section(ri, ci):
        if global_hdr and ri == global_hdr["row"] and ci > global_hdr["end"]:
            return global_hdr["prev"].get(ci) or global_hdr["prev"].get("_global") or "General"
        return col_section.get(ci) or col_section.get("_global") or "General"

    def cur_sub(ri, ci):
        if global_hdr and ri == global_hdr["row"] and ci > global_hdr["end"]:
            return global_hdr["prev_sub"].get(ci)
        return col_sub.get(ci)
    tip_state = {}            # col -> {"title","body","links","last"}
    kw = None                 # active keyword-library zone
    bz = None                 # active furnishing-brands zone
    pz = None                 # active patterns/archives zone
    title_seen = False

    def close_tip(c):
        st = tip_state.pop(c, None)
        if st and (st["body"] or st["links"]):
            tips.append(st)

    for ri, ci, span, td in cells:
        text = clean_text(td.get_text(" ", strip=True))
        if not text:
            continue
        cols = range(ci, ci + span)

        if kw and ri - kw["last"] > 8:
            kw = None
        if bz and ri - bz["last"] > 10:
            bz = None
        if pz and ri - pz["last"] > 6:
            pz = None

        # ---- colored cell → sheet title (first) or section header
        if bg(td):
            if kw and (ci + span - 1) >= kw["col"]:
                kw = None
            if bz and (ci + span - 1) >= bz["col"]:
                bz = None
            if pz and (ci + span - 1) >= pz["col"]:
                pz = None
            if not title_seen:
                title_seen = True
                continue
            section = clean_section(WS.sub(" ", td.get_text(" ", strip=True)).strip())
            for c in list(tip_state):
                if c in cols or (span >= 3 and ci <= 3):
                    close_tip(c)
            if span >= 3 and ci <= 3:          # full-width: applies everywhere
                global_hdr = {"row": ri, "end": ci + span - 1,
                              "prev": dict(col_section), "prev_sub": dict(col_sub)}
                col_section = {c: section for c in set(list(col_section) + list(cols))}
                col_section["_global"] = section
                col_sub = {}
            else:                               # column-scoped header
                for c in cols:
                    col_section[c] = section
                    col_sub.pop(c, None)
            continue

        # ---- tips capture (keyword libraries get their own zone instead)
        if TIPS_RE.match(text):
            close_tip(ci)
            kw = None
            if bz and ci >= bz["col"]:
                bz = None
            rest = clean_text(TIPS_RE.sub("", text)).rstrip(":").strip()
            if KW_RE.search(rest):
                kw = {"title": rest.title() if rest.isupper() else rest,
                      "col": ci, "sub": None, "last": ri}
            else:
                tip_state[ci] = {"c": col_i, "t": rest or "Tip", "row": ri,
                                 "body": [], "links": [], "last": ri}
            continue

        # ---- librarian-flagged tip lines (no "Tips & tricks" prefix in the sheet)
        if clean_text(text).rstrip(":").strip().lower() in TIP_LINES:
            close_tip(ci)
            tip_state[ci] = {"c": col_i, "t": clean_text(text).rstrip(":").strip(), "row": ri,
                             "body": [], "links": [], "last": ri}
            continue

        # ---- patterns & archives zone (Historic Wallpapers, Types of X Patterns)
        if is_bold(td) and not bg(td) and PAT_RE.match(text):
            block = re.sub(r"^Types of\s+", "", text).rstrip(":").strip()
            pz = {"col": ci, "block": block, "colhead": {}, "last": ri}
            continue
        if pz and ci >= pz["col"]:
            pz["last"] = ri
            anchors = [a for a in td.find_all("a") if good_href(a.get("href"))]
            if anchors:
                block, ch = pz["block"], pz["colhead"].get(ci)
                short = re.sub(r"\s*Patterns\s*$", "", block).strip() or block
                if block.lower().startswith("historic wallpapers"):
                    sub = "Archive Catalogues · Wallpapers"
                elif ch and "archive" in ch.lower() and "catalogue" in ch.lower():
                    sub = f"Archive Catalogues · {short}"
                elif ch:
                    sub = f"Types of Patterns · {short}: {ch}"
                else:
                    sub = f"Types of Patterns · {short}"
                raw = td.get_text(" ", strip=True)
                cellfire = " 🔥" if FIRE.search(raw) else ""
                cellpir = 1 if "\U0001F3F4" in raw else 0
                if len(anchors) == 1:
                    a = anchors[0]
                    atext = clean_text(a.get_text(" ", strip=True))
                    note = ""
                    nm = atext or text
                    if atext and len(text) > len(atext):
                        note = clean_text(text.replace(atext, "", 1)).strip(" -–—:/").strip()
                    entries.append(("📜 Patterns & Archives", sub, nm + cellfire, a["href"].strip(), note, cellpir))
                else:
                    mains, mnote = split_multilink(td, anchors, text)
                    for nm, url, alts in mains:
                        entries.append(("📜 Patterns & Archives", sub, nm + cellfire, url, mnote if len(mains) == 1 else "", cellpir, alts))
            elif is_bold(td):
                pz["colhead"][ci] = clean_text(text).rstrip(":").strip()
            continue

        # ---- furnishing-brands zone (parallel sidebar of brand blocks)
        if is_bold(td) and not bg(td) and text.upper().startswith("FURNISHING BRANDS"):
            bz = {"col": ci, "block": None, "minor": None, "colhead": {}, "last": ri}
            kw = None
            continue
        if bz and ci >= bz["col"]:
            bz["last"] = ri
            anchors = [a for a in td.find_all("a") if good_href(a.get("href"))]
            if anchors:
                grp = bz["colhead"].get(ci) or bz["minor"]
                sub = bz["block"] or grp or "Brands"
                if bz["block"] and grp:
                    sub = f'{bz["block"]} · {grp}'
                raw = td.get_text(" ", strip=True)
                cellfire = " 🔥" if FIRE.search(raw) else ""
                cellpir = 1 if "\U0001F3F4" in raw else 0
                if len(anchors) == 1:
                    a = anchors[0]
                    atext = clean_text(a.get_text(" ", strip=True))
                    note = ""
                    nm = atext or text
                    if atext and len(text) > len(atext):
                        note = clean_text(text.replace(atext, "", 1)).strip(" -–—:/").strip()
                    entries.append(("🛋️ Furnishing Brands", sub, nm + cellfire, a["href"].strip(), note, cellpir))
                else:
                    mains, mnote = split_multilink(td, anchors, text)
                    for nm, url, alts in mains:
                        entries.append(("🛋️ Furnishing Brands", sub, nm + cellfire, url, mnote if len(mains) == 1 else "", cellpir, alts))
            elif is_bold(td):
                head = clean_text(text.split("(")[0]).strip()
                if head and head == head.upper() and len(head) >= 4 and ":" not in head:
                    bz["block"] = head.title()  # major block: FURNITURE, LIGHT, ACOUSTIC… (legend may share the cell)
                    bz["minor"] = None
                    bz["colhead"] = {}
                elif text.startswith("(") or ": Has " in text or text.startswith("🏛") or not head:
                    pass                       # legend cells
                elif text.rstrip().endswith(":"):
                    bz["colhead"][ci] = clean_text(text).rstrip(":").strip()
                else:
                    bz["minor"] = clean_text(text)  # mixed-case group inside a block
            else:
                # non-bold ALL-CAPS titles (some block headers are styled with borders, not bold)
                head = clean_text(text.split("(")[0]).strip()
                if head and head == head.upper() and len(head) >= 6 and ":" not in head and not head.startswith("("):
                    bz["block"] = head.title()
                    bz["minor"] = None
                    bz["colhead"] = {}
            continue

        # ---- keyword-library zone: everything in its columns becomes a Keywords entry
        if kw and ci >= kw["col"]:
            kw["last"] = ri
            anchors = [a for a in td.find_all("a") if good_href(a.get("href"))]
            if anchors:
                sub = kw["sub"] or kw["title"]
                raw = td.get_text(" ", strip=True)
                cellfire = " 🔥" if FIRE.search(raw) else ""
                cellpir = 1 if "\U0001F3F4" in raw else 0
                if len(anchors) == 1:
                    entries.append(("🔤 Keywords", sub, text + cellfire, anchors[0]["href"].strip(), "", cellpir))
                else:
                    mains, mnote = split_multilink(td, anchors, text)
                    for nm, url, alts in mains:
                        entries.append(("🔤 Keywords", sub, nm + cellfire, url, mnote if len(mains) == 1 else "", cellpir, alts))
            elif is_bold(td):
                kw["sub"] = clean_text(text).rstrip(":").strip() or None
            continue
        if ci in tip_state:
            st = tip_state[ci]
            if ri - st["last"] > 6 or is_bold(td):
                close_tip(ci)
            else:
                st["last"] = ri
                links = [a for a in td.find_all("a") if good_href(a.get("href"))]
                st["body"].append(text)          # keep the full sentence, links included
                for a in links:
                    st["links"].append([clean_text(a.get_text(" ", strip=True)) or domain(a["href"]), a["href"].strip()])
                continue

        # ---- bold "Genre:" sub-header that happens to carry a link (e.g. a genre playlist).
        # Without this, the whole cell reads as an item and the column keeps the STALE header,
        # so everything below inherits the wrong sub (Reggae artists filed under Soul, etc.).
        # A tool with a description ("Type Trials - Test your font:") is not a header, hence " - ".
        _t = text.rstrip()
        if (col_i != 4                                   # TUTORIALS has its own column layout
                and is_bold(td) and has_border_bottom(td)
                and td.find("a", href=True) and len(text) < 45
                and " - " not in text
                and (_t.endswith(":") or ":" not in _t)):  # "Label: link" cells are items, not headers
            head_txt = clean_text(text).rstrip(":").strip()
            if head_txt:
                for c in cols:
                    col_sub[c] = head_txt
                sec_h = cur_section(ri, ci)
                for a in td.find_all("a"):
                    if good_href(a.get("href")):
                        entries.append((sec_h, head_txt, head_txt, a["href"].strip(), "", 0, [], ri))
                continue

        # ---- link cells → entries
        anchors = [a for a in td.find_all("a") if good_href(a.get("href"))]
        if anchors:
            sec = cur_section(ri, ci)
            sub = cur_sub(ri, ci)
            if ci <= 4:
                ctx.append((ri, sec, sub or ""))
            raw = td.get_text(" ", strip=True)
            cellfire = " 🔥" if FIRE.search(raw) else ""
            cellpir = 1 if "🏴" in raw else 0
            tut_col = col_i == 4 and ci == 4    # TUTORIALS: sub-category | description | link(s)
            if len(anchors) == 1:
                a = anchors[0]
                atext = clean_text(a.get_text(" ", strip=True))
                note = ""
                if re.match(r"https?://", text):   # raw-URL cell: title sits to the left
                    left = (desc if tut_col else plain).get((ri, ci - 1))
                    left2 = plain.get((ri, ci - 2))
                    if left:
                        name = left
                        if left2:
                            sub = left2
                    else:
                        name = domain(a["href"]) or text
                else:
                    name = atext or text
                    if atext and len(text) > len(atext):
                        note = clean_text(text.replace(atext, "", 1)).strip(" -–—:/()").strip()
                        if note.lower() == name.lower():
                            note = ""
                        elif len(name) <= 3 and len(note) > 3:   # anchor was just "1" etc.
                            name, note = f"{note} {name}", ""
                entries.append((sec, sub, name + cellfire, a["href"].strip(), note, cellpir, [], ri))
            else:
                left = desc.get((ri, ci - 1)) if tut_col and not cell_prefix(td) else None   # "Reddit: 1 / 2" names itself
                left2 = plain.get((ri, ci - 2))
                bare = all(re.match(r"https?://", t) or VARIANT_RE.fullmatch(t) or not t
                           for t in (clean_text(a.get_text(" ", strip=True)) for a in anchors))
                if left and bare:   # "url / url" or "1 / 2 / 3" next to its description: one item, extra links
                    urls = [a["href"].strip() for a in anchors]
                    entries.append((sec, left2 or sub, left + cellfire, urls[0], "", cellpir,
                                    [[str(n + 2), u] for n, u in enumerate(urls[1:])], ri))
                    continue
                mains, mnote = split_multilink(td, anchors, text)
                for name, url, alts in mains:
                    if left and name == domain(url):   # a bare URL among named links takes the row's description
                        name = left
                    entries.append((sec, left2 or sub if left else sub, name + cellfire, url, mnote if len(mains) == 1 else "", cellpir, alts, ri))
        elif is_bold(td):
            if td.find("a", href=re.compile(r"^#")) and not has_border_bottom(td):
                continue                       # bold "see also" jump to another part of the sheet (real headings are underlined)
            if NOT_HEADING.search(text):
                continue                       # warnings, legends and one-line tips written in bold
            for c in cols:
                col_sub[c] = clean_text(text).rstrip(":").strip()

    for c in list(tip_state):
        close_tip(c)
    for t in tips:
        row = t.get("row", 0)
        best = None
        for (ri, sec, sub) in ctx:
            key = (abs(ri - row), 0 if sub else 1, 0 if ri <= row else 1)
            if best is None or key < best[0]:
                best = (key, sec, sub)
        if best:
            t["ctx_sec"], t["ctx_sub"] = best[1], best[2]
    return entries, tips


def parse_support(html):
    soup = BeautifulSoup(html, "lxml")
    url = None
    for a in soup.find_all("a", href=True):
        if "buymeacoffee" in a["href"]:
            url = a["href"]
            break
    m = re.search(r"Coffee counter:?\s*([0-9]+)", soup.get_text(" ", strip=True))
    return {"url": url or "https://buymeacoffee.com/freedesigntools",
            "count": int(m.group(1)) if m else None}


def bmc_supporters():
    """Live supporter count from Buy Me a Coffee.
    1) the official API, when a BMC_TOKEN secret is set (buymeacoffee.com -> Settings -> API -> create token);
    2) otherwise the public page (Buy Me a Coffee often blocks automated readers, so this may fail).
    Returns an int, or None to keep the spreadsheet's 'Coffee counter'."""
    token = os.environ.get("BMC_TOKEN", "").strip()
    if token:
        try:
            req = urllib.request.Request("https://developers.buymeacoffee.com/api/v1/supporters?page=1",
                                         headers={"Authorization": "Bearer " + token, "User-Agent": "pdl-build"})
            with urllib.request.urlopen(req, timeout=20) as r:
                total = json.loads(r.read().decode("utf-8")).get("total")
            if isinstance(total, int):
                print(f"  Buy Me a Coffee: {total} supporters (API)")
                return total
        except Exception as e:
            print(f"  (Buy Me a Coffee API not reachable: {e})")
    try:
        req = urllib.request.Request("https://buymeacoffee.com/freedesigntools",
                                     headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"})
        with urllib.request.urlopen(req, timeout=20) as r:
            m = re.search(r"([0-9][0-9,.]*)\s+supporters?", r.read().decode("utf-8", "replace"), re.I)
        if m:
            n = int(re.sub(r"[^0-9]", "", m.group(1)))
            print(f"  Buy Me a Coffee: {n} supporters (public page)")
            return n
    except Exception as e:
        print(f"  (Buy Me a Coffee page not readable: {e}) — using the sheet's Coffee counter")
    return None


# ---------------------------------------------------------------- build
def previous_urls():
    """URLs from the previous build: local index.html, or the live site (PREV_URL env)."""
    import os
    html = None
    try:
        html = Path("index.html").read_text(encoding="utf-8")
    except Exception:
        pass
    if html is None and os.environ.get("PREV_URL"):
        try:
            req = urllib.request.Request(os.environ["PREV_URL"], headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=60) as r:
                html = r.read().decode("utf-8", errors="replace")
        except Exception as e:
            print(f"  (no previous build reachable: {e})")
    if not html:
        return None
    m = re.search(r"window\.LIB=(\{.*?\});", html, re.S)
    if not m:
        return None
    try:
        prev = json.loads(m.group(1))
        return {it[4] for it in prev.get("items", []) if len(it) > 4 and it[4]}
    except Exception:
        return None


def header_rows(html, names):
    """Sheet row number of each plain-text header in `names` (a cell whose whole text is the name).
    Used for the 3D printing block, whose sub-headers are not coloured, so they can't be found
    like normal section headers — and must not be hard-coded, because rows move as the sheet grows."""
    found = {}
    if not html:
        return found
    for tr in BeautifulSoup(html, "lxml").find_all("tr"):
        th = tr.find("th")
        r = th.get_text(strip=True) if th else ""
        if not r.isdigit():
            continue
        for td in tr.find_all("td"):
            t = WS.sub(" ", td.get_text(" ", strip=True)).strip().upper()
            if t in names and t not in found:
                found[t] = int(r)
    return found


def build(src):
    prev = previous_urls()
    htmls = load_htmls(src)
    # where the 3D printing block switches from Inspiration to Tutorials to Models (see print_bucket)
    p_rows = header_rows(htmls.get("ARCHITECTURE   3D"), {"3D PRINT TUTORIALS", "3D PRINT MODELS"})
    tut_row = p_rows.get("3D PRINT TUTORIALS", 962)
    mod_row = p_rows.get("3D PRINT MODELS", 982)
    print(f"  3D printing block: Tutorials from row {tut_row}, Models from row {mod_row}"
          + ("" if len(p_rows) == 2 else "  (! header not found — using old fallback rows)"))
    sections, sec_lookup, items, all_tips, seen = [], {}, [], [], {}
    item_rows = []

    for col_i, (fname, disp, code, color) in enumerate(COLLECTIONS):
        if fname not in htmls:
            print(f"  ! Tab not found in export: {fname!r} — skipped")
            continue
        entries, tips = parse_sheet(col_i, htmls[fname])
        all_tips.extend(tips)
        n0 = len(items)
        for sec, sub, name, url, note, pir, *rest in entries:
            if (sec or "").strip().upper() in EXCLUDE_SECTIONS:
                continue
            alts = rest[0] if rest else []
            entry_row = rest[1] if len(rest) > 1 else None
            key = (col_i, sec)
            if key not in sec_lookup:
                sec_lookup[key] = len(sections)
                sections.append({"c": col_i, "n": sec})
            name, pick = clean_name(name)
            if not name:
                continue
            if sub:
                sub = clean_text(FIRE.sub("", sub)).rstrip(":").strip()
                if len(sub) > 60 and "(" in sub:
                    sub = sub.split("(")[0].strip()
                if len(sub) > 60:
                    sub = sub[:60].rsplit(" ", 1)[0] + "…"
            dedupe = (col_i, name.lower(), url)
            if dedupe in seen:
                # duplicate main — but merge in any alt links it carries that we don't already have
                if alts:
                    twin = seen[dedupe]
                    if len(twin) <= 8:
                        twin.append([])
                    have = {twin[4]} | {u for _, u in twin[8]}
                    for l, u in alts:
                        if u not in have:
                            twin[8].append([clean_text(FIRE.sub("", l)), u]); have.add(u)
                continue
            note = clean_text(FIRE.sub("", note or ""))
            # pricing markers move out of the note text and into flag bits (8 freemium, 16 paid)
            pricing = 0
            if re.search(r"not\s+free", note, re.I):
                pricing = 16
                note = re.sub(r"[\s\-–—:,(]*not\s+free[!.)]*[\s\-–—:,)]*", " ", note, flags=re.I).strip(" -–—:,/")
            elif re.search(r"freemium", note, re.I):
                pricing = 8
                note = re.sub(r"[\s\-–—:,(]*freemium[!.)]*[\s\-–—:,)]*", " ", note, flags=re.I).strip(" -–—:,/")
            if not pricing and sub and re.search(r"not\s*free", sub, re.I):
                pricing = 16               # the whole group is labelled Not Free in the sheet
            if len(note) > 140:
                note = note[:140].rsplit(" ", 1)[0] + "…"
            fl = flags_for(name, note)
            if fl:
                note = (note + " " + fl).strip()   # flag sits at the right end of the text
            flags = (1 if pick else 0) | (2 if pir else 0) | pricing
            if prev is not None and url not in prev:
                flags |= 4                     # new since the previous build
            row = [col_i, sec_lookup[key], sub or "", name, url, domain(url), flags, note]
            if alts:
                row.append([[clean_text(FIRE.sub("", l)), u] for l, u in alts])
            seen[dedupe] = row
            items.append(row)
            item_rows.append(entry_row)
        print(f"  {disp}: {len(items)-n0} links, {len(tips)} tips, "
              f"{sum(1 for s in sections if s['c']==col_i)} sections")

    # tidy URL-named leftovers: drop if the same link already has a proper name, else use its domain
    named = {(i[0], i[4]) for i in items if not re.match(r"https?://", i[3])}
    tidied, tidied_rows = [], []
    for i, rw in zip(items, item_rows):
        if re.match(r"https?://", i[3]):
            if (i[0], i[4]) in named:
                continue
            i[3] = i[5] or i[3]
        tidied.append(i)
        tidied_rows.append(rw)
    items = tidied
    item_rows = tidied_rows
    for i in items:                      # bare links ("instagram.com", "1"): give them a readable name
        if i[3] == i[5] or re.fullmatch(r"\d{1,3}", i[3]):
            i[3] = link_title(i[4]) or i[3]

    # drop sections that ended up empty and remap indices
    used = {i[1] for i in items}
    remap, kept = {}, []
    for si, s in enumerate(sections):
        if si in used:
            remap[si] = len(kept)
            kept.append(s)
    sections = kept
    for i in items:
        i[1] = remap[i[1]]
    sec_lookup = {k: remap[v] for k, v in sec_lookup.items() if v in remap}

    support = parse_support(htmls["MENU"]) if "MENU" in htmls else {"url": "https://buymeacoffee.com/freedesigntools", "count": None}
    live = bmc_supporters()
    if live is not None:
        support["count"] = live

    # attach each tip to a section or subcategory: fuzzy title match, else Inspiration
    def norm(s):
        return re.sub(r"[^A-Z0-9 ]", "", s.upper()).strip()

    # candidate targets: every section, and every (section, sub) pair, per collection
    sub_pairs = {}
    for it in items:
        if it[2]:
            sub_pairs.setdefault(it[0], set()).add((it[1], it[2]))

    def match_target(tip):
        tn = norm(tip["t"])
        best, best_len = None, 0
        for si, s in enumerate(sections):
            if s["c"] != tip["c"]:
                continue
            sn = norm(s["n"])
            if sn and (sn == tn or (len(tn) >= 5 and tn in sn) or (len(sn) >= 5 and sn in tn)):
                if len(sn) + 1 > best_len:          # sections win ties: safer default
                    best, best_len = (si, ""), len(sn) + 1
        for si, sub in sub_pairs.get(tip["c"], ()):
            bn = norm(sub)
            if bn and (bn == tn or (len(tn) >= 5 and tn in bn) or (len(bn) >= 5 and bn in tn)):
                if len(bn) > best_len:
                    best, best_len = (si, sub), len(bn)
        if best:
            return best[0], best[1], True
        for pat in ("INSPIRATION", "USEFUL", "MISC", "EXTRA"):
            for si, s in enumerate(sections):
                if s["c"] == tip["c"] and pat in s["n"].upper():
                    return si, "", False
        for si, s in enumerate(sections):
            if s["c"] == tip["c"]:
                return si, "", False
        return 0, "", False

    tip_rows, by_title, by_ctx = [], 0, 0
    for t in all_tips:
        if (t.get("ctx_sec") or "").strip().upper() in EXCLUDE_SECTIONS or (t.get("t") or "").strip().upper() in EXCLUDE_SECTIONS:
            continue
        si, sub, hit = match_target(t)
        if hit:
            by_title += 1
        elif t.get("ctx_sec") and (t["c"], t["ctx_sec"]) in sec_lookup:
            si, sub = sec_lookup[(t["c"], t["ctx_sec"])], t.get("ctx_sub", "")
            by_ctx += 1
        tip_rows.append({"c": t["c"], "s": si, "sub": sub, "t": t["t"], "b": t["body"], "l": t["links"], "row": t.get("row")})
    print(f"  tips: {by_title} placed by title, {by_ctx} by spreadsheet position, "
          f"{len(tip_rows)-by_title-by_ctx} fell back to Inspiration")

    # ---- category cleanup transforms ----
    def ensure_section(c_old, name):
        key = (c_old, name)
        if key not in sec_lookup:
            sec_lookup[key] = len(sections)
            sections.append({"c": c_old, "n": name})
        return sec_lookup[key]

    # (a) split POSTERS / ZINES; continents become "The New Yorker Style Magazine Covers"
    pz = sec_lookup.get((0, "POSTERS / ZINES"))
    if pz is not None:
        pos = ensure_section(0, "POSTERS")
        zin = ensure_section(0, "ZINES")
        NY = {"Europe", "Italy", "Americas", "Asia", "Spain", "Oceania", "Middle East", "Africa", "North America", "South America"}
        for i in items:
            if i[1] != pz:
                continue
            if i[2].upper() == "ZINES":
                i[1], i[2] = zin, ""
            else:
                i[1] = pos
                if i[2] in NY:
                    i[2] = "The New Yorker Style Magazine Covers · " + i[2]
        for t in tip_rows:
            if t["s"] == pz:
                t["s"] = pos

    # (b) fold all AR texture sections into one hierarchical TEXTURES section
    TEX_MAP = {
        "TEXTURES - PLAIN-NO MAPS": "Plain (No Maps)",
        "TEXTURES W/MAPS - 3D MODELING": "With Maps (3D)",
        "TEXTURES - WORLD / TERRAIN DISPLACEMENTS": "Terrain Displacements",
        "VDM BRUSHES / TEXTURES": "VDM Brushes",
        "TEXTURE CREATION / CHECKERS": "Creation / Checkers",
        "TEXTURES - LIGHT / SHADOWS / GOBOS / CAUSTICS": "Light / Gobos / Caustics",
        "APERTURE MAPS / BOKEH TEXTURES": "Aperture / Bokeh",
    }
    tex_old = {sec_lookup[(2, n)]: b for n, b in TEX_MAP.items() if (2, n) in sec_lookup}
    if tex_old:
        tex = ensure_section(2, "TEXTURES")
        for i in items:
            if i[1] in tex_old:
                block = tex_old[i[1]]
                i[2] = block + (" · " + i[2] if i[2] else "")
                i[1] = tex
        for t in tip_rows:
            if t["s"] in tex_old:
                block = tex_old[t["s"]]
                t["sub"] = block + (" · " + t["sub"] if t.get("sub") else "")
                t["s"] = tex

    # (c) promote 3D printing into its own three sections (routed to a new collection below)
    def print_kw(sub):
        u = (sub or "").upper()
        if re.search(r"INSPIRATION|IDEAS|PINTEREST|MINIATURE", u):
            return "3D Print Inspiration"
        if re.search(r"TUTORIAL|SMOOTH|TIPS|\+|ELECTROPLAT|WOODWORKING", u):
            return "3D Print Tutorials"
        if re.search(r"MODEL|STL|GRIDFINITY", u):
            return "3D Print Assets"
        return None

    def print_bucket(row, sub, prefer_sub=False):
        if prefer_sub:
            k = print_kw(sub)
            if k:
                return k
        if row is not None:                     # sheet row ranges, from the header rows found above
            if row < tut_row:
                return "3D Print Inspiration"
            if row < mod_row:
                return "3D Print Tutorials"
            return "3D Print Assets"
        return print_kw(sub) or "3D Print Assets"

    p_old = [sec_lookup[k] for k in ((2, "3D PRINTING"), (2, "3D PRINTING IDEAS")) if k in sec_lookup]
    if p_old:
        p_secs = {n: ensure_section(2, n) for n in ("3D Print Inspiration", "3D Print Tutorials", "3D Print Assets")}
        for idx, i in enumerate(items):
            if i[1] in p_old:
                i[1] = p_secs[print_bucket(item_rows[idx], i[2])]
                if (i[2] or "").strip().upper() in ("3D PRINT TUTORIALS", "3D PRINT MODELS"):
                    i[2] = ""                   # the block header itself is not a sub-category
        for t in tip_rows:
            if t["s"] in p_old:
                t["s"] = p_secs[print_bucket(t.get("row"), (t.get("sub") or "") + " " + t["t"], prefer_sub=True)]

    # (c1) music genre families: nest related genres under one accordion group
    # World Music = only the region/continent genres (per the spreadsheet's own grouping);
    # cuisine-style genres (Cumbia, Flamenco, Salsa…) stay as their own top-level genres.
    MUSIC_GROUPS = {
        "Jazz": ["Instrumental Jazz", "Vocal Jazz", "Nu-Jazz", "Jazz Rap", "House Jazz"],
        "Funk": ["Funk / Disco", "Nu-Funk"],
        "World Music": ["Africa", "Americas", "Brasil", "Europe",
                        "Middle East / Arab / Persian / Kurdish",
                        "Northern / Eastern / South Eastern Asia",
                        "Western / Central / Southern Asia"],
    }
    music_secs = {si for si, s in enumerate(sections) if s["n"] == "MUSIC"}
    genre_parent = {sub: parent for parent, subs in MUSIC_GROUPS.items() for sub in subs}
    for i in items:
        if i[1] in music_secs and i[2] in genre_parent:
            i[2] = genre_parent[i[2]] + " · " + i[2]
    for t in tip_rows:
        if t["s"] in music_secs and t.get("sub") in genre_parent:
            t["sub"] = genre_parent[t["sub"]] + " · " + t["sub"]

    # (c2) "Typography (Historical / Archive)" becomes a sub-group of Typography
    for i in items:
        if i[2] == "Typography (Historical / Archive)":
            i[2] = "Typography · Historical / Archive"
    for t in tip_rows:
        if t.get("sub") == "Typography (Historical / Archive)":
            t["sub"] = "Typography · Historical / Archive"

    # (d) explicit tip relocations
    TIP_MOVES = [
        (re.compile(r"^LUTS?\b", re.I), "LOG LUTS"),
        (re.compile(r"^CREATING SEAMLESS TEXTURES$", re.I), "📜 Patterns & Archives"),
    ]
    for t in tip_rows:
        for rx, target in TIP_MOVES:
            if rx.match(t["t"]):
                key = (sections[t["s"]]["c"], target)
                if key in sec_lookup:
                    t["s"], t["sub"] = sec_lookup[key], ""
    # the Community Boards tip belongs to the Inspiration section itself, not its Logos sub
    for t in tip_rows:
        if (t["t"].strip().upper().startswith("FINDING INSPIRATION IN COMMUNITY BOARDS")
                and sections[t["s"]]["n"] == "GRAPHIC/GENERAL DESIGN INSPIRATION"):
            t["sub"] = ""

    # (e) prune sections emptied by the transforms
    used = {i[1] for i in items}
    remap2, kept2 = {}, []
    for si, s in enumerate(sections):
        if si in used:
            remap2[si] = len(kept2)
            kept2.append(s)
    sections = kept2
    for i in items:
        i[1] = remap2[i[1]]
    for t in tip_rows:
        t["s"] = remap2.get(t["s"], 0)
    sec_lookup = {k: remap2[v] for k, v in sec_lookup.items() if v in remap2}

    # split "AI, Software & Plugins" into three collections by section name
    OUT_COLLECTIONS = [
        ("Graphic & General Design", "GD", "#2E6E7E"),
        ("Video, Animation & Sound", "VA", "#7A4E8C"),
        ("Architecture & 3D", "AR", "#B07A2A"),
        ("3D Printing", "PR", "#A5527E"),
        ("Tools & AI", "TA", "#2E9E5B"),   # the "AI, Software & Plugins" sheet tab, as one collection
        ("Tutorials", "TU", "#34518F"),
        ("Extras", "EX", "#A8502F"),
        ("Music", "MU", "#8C3E64"),
    ]
    OLD_TO_NEW = {0: 0, 1: 1, 2: 2, 3: 4, 4: 5, 5: 6}
    PRINT_SECTIONS = {"3D Print Inspiration", "3D Print Tutorials", "3D Print Assets"}

    # music sections get their own top-level "Music" collection (index 7)
    MUSIC_SECTIONS = ["MUSIC", "SPOTIFY PLAYLISTS", "YOUTUBE MUSIC CHANNELS", "FREE MUSIC WEBSITES / APPS"]

    for s in sections:
        if s["n"] in PRINT_SECTIONS:
            s["c"] = 3
        elif s["n"].upper() in MUSIC_SECTIONS:
            s["c"] = 7
        else:
            s["c"] = OLD_TO_NEW[s["c"]]

    # reorder the music sections so the drawer lists them in the intended order
    music_rank = {n: k for k, n in enumerate(MUSIC_SECTIONS)}
    new_order = [si for si, s in enumerate(sections) if s["c"] != 7]
    new_order += sorted([si for si, s in enumerate(sections) if s["c"] == 7],
                        key=lambda si: music_rank.get(sections[si]["n"].upper(), 99))
    remap3 = {old: new for new, old in enumerate(new_order)}
    sections = [sections[old] for old in new_order]
    for i in items:
        i[1] = remap3[i[1]]
    for t in tip_rows:
        t["s"] = remap3[t["s"]]

    for i in items:
        i[0] = sections[i[1]]["c"]
    for t in tip_rows:
        t["c"] = sections[t["s"]]["c"]

    # Cooking → three buckets: Recipe Websites, Youtube Cooking Channels, IG Cooking Channels.
    # The old Instagram sub-genres (In English, Vegan, Fast Food…) are kept, nested under IG.
    cook_idx = next((i for i, s in enumerate(sections) if s["n"].strip().upper() == "COOKING"), None)
    if cook_idx is not None:
        for it in items:
            if it[1] != cook_idx:
                continue
            sub, dom = it[2] or "", (it[5] or "").lower()
            if "youtu" in dom or sub == "Youtube Cooking Channels":
                it[2] = "Youtube Cooking Channels"
            elif sub == "Recipe Websites":
                it[2] = "Recipe Websites"
            else:
                genre = re.sub(r"\s*IG(\s+Cooking)?\s+Channels$", "", sub, flags=re.I).strip()
                it[2] = "IG Cooking Channels · " + genre if genre else "IG Cooking Channels"

    # music videos whose owners block playback on other websites (YouTube error 150/101) or that are gone (100):
    # listed in music_blocked.json (from a playback scan); flag 32 keeps them out of PDL Radio
    try:
        blocked = set(json.loads(Path("music_blocked.json").read_text(encoding="utf-8")).get("ids", []))
    except Exception:
        blocked = set()
    if blocked:
        yt = re.compile(r"(?:[?&]v=|youtu\.be/|youtube\.com/(?:embed|shorts|live)/)([\w-]{11})")
        n_bl = 0
        for it in items:
            m = yt.search(it[4] or "")
            if m and m.group(1) in blocked:
                it[6] |= 32
                n_bl += 1
        print(f"  {n_bl} music videos marked as not playable on other sites (music_blocked.json)")

    out = {
        "collections": [{"name": n, "c": None, "code": c, "color": col} for n, c, col in OUT_COLLECTIONS],
        "sections": sections,
        "items": items,
        "tips": [{k: v for k, v in t.items() if k != "row"} for t in tip_rows],
        "support": support,
    }
    for co in out["collections"]:
        del co["c"]
    data_js = "window.LIB=" + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";"
    data_js = re.sub(r"</(script)", r"<\\/\1", data_js, flags=re.I)

    shell = Path("shell.html").read_text(encoding="utf-8")
    # user settings live in config.json so shell.html updates never wipe them
    cfg = {}
    try:
        cfg = json.loads(Path("config.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    gc = str(cfg.get("goatcounter", "") or "")
    db = str(cfg.get("votes_db", "") or "")
    if "PASTE" in db or db.startswith("__"):
        db = ""
    fb = cfg.get("firebase")
    fb_json = json.dumps(fb, separators=(",", ":")) if isinstance(fb, dict) and fb.get("apiKey") else "null"
    shell = shell.replace("__GOATCOUNTER__", gc).replace("__VOTES_DB__", db)
    shell = shell.replace('"__FIREBASE__"', fb_json)
    Path("index.html").write_text(shell.replace("__DATA__", data_js), encoding="utf-8")
    print(f"Built index.html — {len(items)} resources, {len(sections)} sections, "
          f"{sum(i[6] & 1 for i in items)} staff picks, {sum(1 for i in items if i[6] & 2)} pirate-flagged, "
          f"{sum(1 for i in items if i[6] & 4)} new since last build, {len(all_tips)} tips")


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else download()
    build(src)
