#!/usr/bin/env python3
"""
Builds whatalgomissed.com from the files in content/ into _site/.
No dependencies — plain Python 3. Run:  python3 build.py
"""
import os, re, json, shutil, html, datetime
from collections import defaultdict, Counter

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "_site")
SITE_URL = "https://whatalgomissed.com"
import json as _json
try:
    FRAMES = _json.load(open(__import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)),"content","frames.json"),encoding="utf-8"))
except FileNotFoundError:
    FRAMES = {}
try:  # TMDB stills and posters fetched by scripts/tmdb_fetch.py
    TMDB = _json.load(open(__import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)),"content","tmdb.json"),encoding="utf-8"))
except FileNotFoundError:
    TMDB = {}
import hashlib as _h
CSS_V = _h.md5(open(__import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)),"assets","style.css"),"rb").read()).hexdigest()[:8]
SITE_NAME = "What Algo Missed"
CF_BEACON = "02d54d6d37374701a4b0e12e45d52850"  # Cloudflare Web Analytics (cookieless)
LETTERBOXD = "https://letterboxd.com/nikolitso/"
INSTAGRAM = "https://www.instagram.com/whatalgomissed/"
BLUESKY = "https://bsky.app/profile/whatalgomissed.bsky.social"

# ───────────────────────── helpers ─────────────────────────

def esc(s):
    return html.escape(str(s if s is not None else ""), quote=True)

def slugify(t):
    t = str(t).lower()
    t = (t.replace("ά", "α").replace("έ", "ε").replace("ή", "η").replace("ί", "ι")
          .replace("ό", "ο").replace("ύ", "υ").replace("ώ", "ω"))
    t = re.sub(r"[^\w\s-]", "", t, flags=re.U)
    return re.sub(r"[\s_-]+", "-", t).strip("-")

def stars(r):
    try:
        r = float(r)
    except (TypeError, ValueError):
        return ""
    return "★" * int(r) + ("½" if r % 1 else "")

# ── tiny YAML-frontmatter reader (covers what the editor writes) ──

def _scalar(v):
    v = v.strip()
    if v == "" or v in ("~", "null"):
        return None
    if v[0] == '"' and v[-1] == '"' and len(v) >= 2:
        try:
            return json.loads(v)
        except Exception:
            return v[1:-1]
    if v[0] == "'" and v[-1] == "'" and len(v) >= 2:
        return v[1:-1].replace("''", "'")
    if v in ("true", "false"):
        return v == "true"
    if re.fullmatch(r"-?\d+", v):
        return int(v)
    if re.fullmatch(r"-?\d+\.\d+", v):
        return float(v)
    return v

def _flow_list(v):
    inner = v.strip()[1:-1].strip()
    if not inner:
        return []
    items, cur, qch = [], "", None
    for ch in inner:
        if qch:
            cur += ch
            if ch == qch:
                qch = None
        elif ch in "\"'":
            qch = ch; cur += ch
        elif ch == ",":
            items.append(cur); cur = ""
        else:
            cur += ch
    items.append(cur)
    return [_scalar(i) for i in items if i.strip()]

def parse_frontmatter(text):
    text = text.replace("\r\n", "\n")
    if not text.startswith("---"):
        return {}, text
    parts = text.split("\n---", 1)
    head = parts[0][3:].strip("\n")
    body = parts[1].split("\n", 1)[1] if len(parts) > 1 and "\n" in parts[1] else ""
    data, lines, i = {}, head.split("\n"), 0
    while i < len(lines):
        line = lines[i]
        m = re.match(r"^([A-Za-z0-9_]+):\s*(.*)$", line)
        if not m:
            i += 1; continue
        key, val = m.group(1), m.group(2)
        if val in ("|", "|-", ">", ">-", "|+", ">+"):
            block = []
            i += 1
            while i < len(lines) and (lines[i].startswith(" ") or lines[i] == ""):
                block.append(lines[i].strip()); i += 1
            data[key] = ("\n" if val.startswith("|") else " ").join(block).strip()
            continue
        if val.strip() == "":
            items = []
            i += 1
            while i < len(lines) and re.match(r"^\s*-\s", lines[i] + " "):
                items.append(_scalar(re.sub(r"^\s*-\s?", "", lines[i]))); i += 1
            data[key] = items if items else None
            continue
        if val.strip().startswith("[") and val.strip().endswith("]"):
            data[key] = _flow_list(val)
        else:
            data[key] = _scalar(val)
        i += 1
    return data, body.strip()

def as_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return [str(x).strip() for x in v if x is not None and str(x).strip()]
    return [s.strip() for s in str(v).split(",") if s.strip()]

# ── tiny markdown renderer ──

def md_inline(t):
    t = esc(t)
    t = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)\)", r'<img src="\2" alt="\1" loading="lazy">', t)
    t = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"__(.+?)__", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"<em>\1</em>", t)
    t = re.sub(r"(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])", r"<em>\1</em>", t)
    t = t.replace("  \n", "<br>").replace("\\\n", "<br>")
    return t

def md(text):
    if not text:
        return ""
    text = text.replace("\r\n", "\n").strip()
    if re.match(r"^\s*<(p|div|h\d|ul|ol|blockquote|figure)[\s>]", text):
        return text  # already HTML (editor in HTML mode)
    out = []
    for block in re.split(r"\n\s*\n", text):
        b = block.strip()
        if not b:
            continue
        if b.startswith("<"):
            out.append(b); continue
        h = re.match(r"^(#{1,4})\s+(.*)$", b)
        if h:
            n = len(h.group(1)) + 1
            out.append(f"<h{n}>{md_inline(h.group(2))}</h{n}>"); continue
        if all(re.match(r"^\s*[-*]\s", l) for l in b.split("\n")):
            items = "".join("<li>" + md_inline(re.sub(r"^\s*[-*]\s", "", l)) + "</li>" for l in b.split("\n"))
            out.append(f"<ul>{items}</ul>"); continue
        if all(l.startswith(">") for l in b.split("\n")):
            inner = "\n".join(re.sub(r"^>\s?", "", l) for l in b.split("\n"))
            out.append(f"<blockquote><p>{md_inline(inner)}</p></blockquote>"); continue
        out.append(f"<p>{md_inline(b)}</p>")
    return "\n".join(out)

def plain(text, n=None):
    t = re.sub(r"<[^>]+>", "", md(text))
    t = html.unescape(re.sub(r"\s+", " ", t)).strip()
    if n and len(t) > n:
        t = t[: n - 1].rsplit(" ", 1)[0] + "…"
    return t

def first_sentence(text, n=220):
    t = plain(text)
    s = re.split(r"(?<=[.!?])\s", t)[0]
    return s if len(s) <= n else plain(text, n)

def youtube_id(v):
    if not v:
        return None
    v = str(v).strip()
    m = re.search(r"(?:v=|youtu\.be/|embed/|shorts/|vi/)([A-Za-z0-9_-]{11})", v)
    if m:
        return m.group(1)
    return v if re.fullmatch(r"[A-Za-z0-9_-]{11}", v) else None

# ───────────────────────── load content ─────────────────────────

def load_dir(path):
    items = []
    d = os.path.join(ROOT, path)
    if not os.path.isdir(d):
        return items
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".md"):
            continue
        with open(os.path.join(d, fn), encoding="utf-8") as fh:
            meta, body = parse_frontmatter(fh.read())
        meta["_file"] = fn
        meta["_slug"] = slugify(meta.get("slug") or fn[:-3])
        meta["body"] = body
        items.append(meta)
    return items

LISTS = sorted(load_dir("content/lists"), key=lambda l: (l.get("order") or 99, l.get("title", "")))
for l in LISTS:
    l["slug"] = l["_slug"]
LIST_BY_NAME = {l["title"].strip().lower(): l for l in LISTS}

FILMS = []
for f in load_dir("content/films"):
    if f.get("draft") is True or not f.get("title"):
        continue
    f["slug"] = f["_slug"]
    try:
        f["year"] = int(f.get("year") or 0)
    except ValueError:
        f["year"] = 0
    try:
        f["rating"] = float(f.get("rating") or 0)
    except ValueError:
        f["rating"] = 0.0
    f["lists"] = as_list(f.get("lists"))
    f["festivals"] = as_list(f.get("festivals"))
    f["awards"] = as_list(f.get("awards"))
    f["actors"] = [a.strip() for a in as_list(f.get("actors")) if a.strip()]
    f["country"] =str(f.get("country") or "").strip()
    f["countries"] = [c.strip() for c in re.split(r"[/,·]", f["country"]) if c.strip()]
    f["decade"] = f"{f['year'] // 10 * 10}s" if f["year"] else ""
    f["must_see"] = f["rating"] >= 4.5
    f["yt"] = youtube_id(f.get("trailer"))
    img = (f.get("image") or "").strip() if isinstance(f.get("image"), str) else ""
    if img:
        f["img"] = img; f["img_fb"] = img
    elif f["yt"]:
        fr = FRAMES.get(f["slug"], {})
        f["img_yt"] = fr.get("yt") or f["yt"]
        f["frame_card"] = int(fr.get("card", 1)); f["frame_still"] = int(fr.get("still", 2))
        f["nocrop"] = fr.get("crop") is False
        f["img"] = f"https://i.ytimg.com/vi/{f['img_yt']}/maxres{f['frame_card']}.jpg" + ("#own" if f["nocrop"] else "")
        f["img_fb"] = f"https://i.ytimg.com/vi/{f['img_yt']}/hq{f['frame_card']}.jpg"
    else:
        f["img"] = f["img_fb"] = "/assets/placeholder.svg"
    # Sharp TMDB still beats the trailer frame (an uploaded image still wins)
    bd = (TMDB.get(f["slug"]) or {}).get("backdrop")
    if bd and not img:
        f["img"] = bd
        if not f["yt"]:
            f["img_fb"] = bd
    f["added"] = str(f.get("added") or "2000-01-01")
    f["url"] = f"/films/{f['slug']}/"
    f["excerpt"] = first_sentence(f["body"])
    FILMS.append(f)

def by_year(fs):
    return sorted(fs, key=lambda f: (-f["year"], -f["rating"], f["title"]))

def by_rating(fs):
    return sorted(fs, key=lambda f: (-f["rating"], -f["year"], f["title"]))

def by_added(fs):
    return sorted(fs, key=lambda f: (f["added"], f["year"], f["rating"]), reverse=True)

FILMS = by_year(FILMS)

_used_covers = {slugify(str(l.get("cover")).strip()) for l in LISTS if l.get("cover")}
for l in sorted(LISTS, key=lambda l: 0 if l.get("cover") else 1):
    l["films"] = by_year([f for f in FILMS if l["title"].lower() in [x.lower() for x in f["lists"]]])
    l["url"] = f"/lists/{l['slug']}/"
    # cover: top-rated film with a trailer frame (no uploaded posters, which often carry title text),
    # and never the same film on two list covers
    ranked = by_rating(l["films"])
    _cv = str(l.get("cover") or "").strip()
    chosen = [f for f in l["films"] if _cv and (f["slug"] == _cv or f["title"].lower() == _cv.lower() or f["slug"] == slugify(_cv))]
    pool = chosen or [f for f in ranked if f["yt"] and not (f.get("image") or "").strip() and f["slug"] not in _used_covers] \
        or [f for f in ranked if f["slug"] not in _used_covers] or ranked
    hero = pool[:1]
    if hero:
        _used_covers.add(hero[0]["slug"])
    l["img"], l["img_fb"] = (hero[0]["img"], hero[0]["img_fb"]) if hero else ("/assets/placeholder.svg",) * 2

COUNTRIES = defaultdict(list)
DECADES = defaultdict(list)
FESTIVALS = defaultdict(list)
DIRECTORS = defaultdict(list)
ACTORS = defaultdict(list)
for f in FILMS:
    for a in f["actors"]:
        ACTORS[a].append(f)
    if f.get("director"):
        DIRECTORS[str(f["director"]).strip()].append(f)
    for c in f["countries"]:
        COUNTRIES[c].append(f)
    if f["decade"]:
        DECADES[f["decade"]].append(f)
    for fe in f["festivals"]:
        FESTIVALS[fe].append(f)
MUST_SEE = by_rating([f for f in FILMS if f["must_see"]])

# ───────────────────────── templates ─────────────────────────

NAV = [("Films", "/films/"), ("Lists", "/lists/"), ("Best Of", "/best-of/"), ("Browse", "/browse/"),
       ("Film Finder", "/finder/"), ("By Year", "/by-year/"), ("Awards", "/awards/"), ("About", "/about/")]

def layout(title, body, path, desc="", image=None, extra_head="", dark_hero=False):
    full_title = title if title and title.startswith(SITE_NAME) else (f"{title} — {SITE_NAME}" if title else SITE_NAME)
    desc = desc or "A personal map of world cinema — Greek, Italian, Danish, Iranian, Middle Eastern and beyond. Curated lists with a write-up and a trailer for every film."
    image = image or (SITE_URL + "/assets/og.jpg")
    if image.startswith("/"):
        image = SITE_URL + image
    nav = "".join(
        f'<a href="{u}"{" aria-current=page" if path.startswith(u) else ""}>{n}</a>' for n, u in NAV)
    year = datetime.date.today().year
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(full_title)}</title>
<meta name="description" content="{esc(desc)}">
<link rel="canonical" href="{SITE_URL}{path}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{esc(SITE_NAME)}">
<meta property="og:title" content="{esc(title or SITE_NAME)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:image" content="{esc(image)}">
<meta property="og:url" content="{SITE_URL}{path}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esc(title or SITE_NAME)}">
<meta name="twitter:description" content="{esc(desc)}">
<meta name="twitter:image" content="{esc(image)}">
<link rel="icon" href="/assets/favicon.svg" type="image/svg+xml">
<link rel="icon" href="/assets/favicon-32.png" sizes="32x32" type="image/png">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png">
<link rel="alternate" type="text/plain" href="/llms.txt" title="llms.txt">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=Playfair+Display:ital,wght@0,400;0,700;0,800;1,400;1,700&family=Source+Serif+4:ital,opsz,wght@0,8..60,300;0,8..60,400;0,8..60,600;1,8..60,400&display=swap" rel="stylesheet">
<link rel="stylesheet" href="/assets/style.css?v={CSS_V}">
<script defer src="https://static.cloudflareinsights.com/beacon.min.js" data-cf-beacon='{{"token": "{CF_BEACON}"}}'></script>
<script>function fbimg(i,e){{if(i.dataset.done)return;if(e||(i.naturalWidth&&i.naturalWidth<=120)){{i.dataset.done=1;i.src=i.dataset.fb;}}}}</script>
{extra_head}
</head>
<body{' class="has-dark-hero"' if dark_hero else ''}>
<header class="site-head">
  <div class="wrap head-inner">
    <a class="logo" href="/"><svg class="logo-mark" viewBox="0 0 64 64" width="30" height="30" aria-hidden="true" focusable="false"><rect width="64" height="64" rx="10" fill="#0e0d0b"/><g fill="#ece4d4" opacity=".35"><circle cx="18" cy="18" r="4"/><circle cx="32" cy="18" r="4"/><circle cx="46" cy="18" r="4"/><circle cx="18" cy="32" r="4"/><circle cx="32" cy="32" r="4"/><circle cx="46" cy="32" r="4"/><circle cx="18" cy="46" r="4"/><circle cx="32" cy="46" r="4"/></g><circle cx="49" cy="49" r="5.5" fill="#d4ad4a"/></svg><span>What Algo <em>Missed</em></span></a>
    <button class="menu-btn" aria-label="Menu" onclick="document.body.classList.toggle('menu-open')"><span></span><span></span></button>
    <nav class="nav">{nav}<a class="nav-ig" href="/ig/"{" aria-current=page" if path.startswith("/ig/") else ""} title="Films posted on Instagram" aria-label="Instagram"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true" focusable="false"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4.2"/><circle cx="17.4" cy="6.6" r="1.1" fill="currentColor" stroke="none"/></svg><span>Instagram</span></a><a class="nav-ig" href="/bsky/"{" aria-current=page" if path.startswith("/bsky/") else ""} title="Films posted on Bluesky" aria-label="Bluesky"><svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true" focusable="false"><path d="M12 10.8c-1.087-2.114-4.046-6.053-6.798-7.995C2.566.944 1.561 1.266.902 1.565.139 1.908 0 3.08 0 3.768c0 .69.378 5.65.624 6.479.815 2.736 3.713 3.66 6.383 3.364-3.912.58-7.387 2.005-2.83 7.078 5.013 5.19 6.87-1.113 7.823-4.308.953 3.195 2.05 9.271 7.733 4.308 4.267-4.308 1.172-6.498-2.74-7.078 2.67.297 5.568-.628 6.383-3.364.246-.828.624-5.79.624-6.478 0-.69-.139-1.861-.902-2.206-.659-.298-1.664-.62-4.3 1.24C16.046 4.748 13.087 8.687 12 10.8Z"/></svg><span>Bluesky</span></a></nav>
  </div>
</header>
<main>
{body}
</main>
<footer class="site-foot">
  <div class="wrap foot-inner">
    <div>
      <div class="foot-logo">What Algo Missed</div>
      <p class="foot-note">A personal map of world cinema. The write-ups are my own; the ratings are the ones I give on <a href="{LETTERBOXD}">Letterboxd</a>.</p>
      <p class="foot-note"><a href="mailto:contact@whatalgomissed.com">contact@whatalgomissed.com</a> · <a href="{INSTAGRAM}" rel="me">Instagram</a> · <a href="{BLUESKY}" rel="me">Bluesky</a></p>
    </div>
    <nav class="foot-nav">{nav}<a href="{LETTERBOXD}">Letterboxd</a></nav>
  </div>
  <div class="wrap foot-base">Film images from <a href="https://www.themoviedb.org/" style="color:inherit">TMDB</a>. This product uses the TMDB API but is not endorsed or certified by TMDB.</div>
</footer>
</body>
</html>"""

def img_tag(src, fb, alt="", cls="", eager=False):
    if "ytimg.com" not in src or src.endswith("#own"):
        cls = (cls + " own").strip()   # uploaded stills: show whole frame, no logo/subtitle crop
    return (f'<img class="{cls}" src="{esc(src)}" data-fb="{esc(fb)}" alt="{esc(alt)}" width="1280" height="720" '
            f'{"" if eager else "loading=lazy "}decoding="async" onload="fbimg(this)" onerror="fbimg(this,1)">')

def card(f, show_list=True, note=""):
    lst = f["lists"][0] if f["lists"] and show_list else ""
    data = (f'data-title="{esc(f["title"].lower())} {esc((f.get("original_title") or "").lower())} {esc(str(f.get("director") or "").lower())} {esc(" ".join(f["actors"]).lower())}" '
            f'data-lists="{esc("|".join(slugify(x) for x in f["lists"]))}" '
            f'data-country="{esc("|".join(slugify(c) for c in f["countries"]))}" '
            f'data-decade="{esc(f["decade"])}" data-year="{f["year"]}" data-rating="{f["rating"]}" data-added="{esc(f["added"])}"')
    badge = '<span class="badge">Must see</span>' if f["must_see"] else ""
    return f"""<a class="card" href="{f['url']}" {data}>
  <div class="card-img">{img_tag(f['img'], f['img_fb'], f['title'])}{badge}</div>
  <div class="card-body">
    <div class="card-meta">{esc(f['country'])} · {f['year']}</div>
    <h3 class="card-title">{esc(f['title'])}</h3>
    {f'<div class="card-award">{esc(note)}</div>' if note else ''}
    <div class="card-foot"><span class="stars">{stars(f['rating'])}</span>{f'<span class="card-list">{esc(lst)}</span>' if lst else ''}</div>
  </div>
</a>"""

def grid(films, show_list=True, cls=""):
    return f'<div class="grid {cls}">' + "\n".join(card(f, show_list) for f in films) + "</div>"

def page_head(kicker, title, sub="", count=None, intro_html="", extra=""):
    cnt = f'<div class="ph-count">{count} film{"s" if count != 1 else ""}</div>' if count is not None else ""
    return f"""<section class="page-head">
  <div class="wrap">
    <div class="kicker">{esc(kicker)}</div>
    <h1 class="ph-title">{title}</h1>
    {f'<p class="ph-sub">{esc(sub)}</p>' if sub else ''}
    {cnt}
    {f'<div class="ph-intro prose">{intro_html}</div>' if intro_html else ''}
    {extra}
  </div>
</section>"""

def chip(label, url, n=None, strong=False):
    c = f' <span class="chip-n">{n}</span>' if n is not None else ""
    return f'<a class="chip{" chip-strong" if strong else ""}" href="{url}">{esc(label)}{c}</a>'

# ───────────────────────── page builders ─────────────────────────

pages = {}  # path -> html

def write(path, content):
    # keep the contact address as plain text: Cloudflare's email obfuscation skips anything inside email_off
    content = re.sub(r'(<a href="mailto:[^"]+">[^<]*</a>)', r"<!--email_off-->\1<!--/email_off-->", content)
    pages[path] = content

def country_url(c): return f"/country/{slugify(c)}/"
def decade_url(d): return f"/decade/{d}/"
def festival_url(fe): return f"/festival/{slugify(fe)}/"
def ascii_slug(t):
    t = str(t).translate(str.maketrans({"ð": "d", "Ð": "d", "þ": "th", "Þ": "th", "ø": "o", "Ø": "o", "æ": "ae", "Æ": "ae",
                                        "ß": "ss", "ł": "l", "Ł": "l", "ı": "i", "đ": "d", "Đ": "d"}))
    t = "".join(ch for ch in __import__("unicodedata").normalize("NFKD", t) if not __import__("unicodedata").combining(ch))
    return slugify(t.encode("ascii", "ignore").decode())
def director_url(d): return f"/director/{ascii_slug(d)}/"
def director_link(f):
    d = str(f.get("director") or "").strip()
    return f'<a href="{director_url(d)}">{esc(d)}</a>' if d else ""
def actor_url(a): return f"/actor/{ascii_slug(a)}/"
def list_url(name):
    l = LIST_BY_NAME.get(name.lower())
    return l["url"] if l else f"/lists/{slugify(name)}/"

# ── home ──
def build_home():
    hero_film = MUST_SEE[0] if MUST_SEE else (FILMS[0] if FILMS else None)
    countries = len(COUNTRIES)
    hero_bg = img_tag(hero_film["img"], hero_film["img_fb"], hero_film["title"], "hero-bg", eager=True) if hero_film else ""
    list_cards = "\n".join(f"""<a class="list-card" href="{l['url']}">
  <div class="list-img">{img_tag(l['img'], l['img_fb'], l['title'])}</div>
  <div class="list-body">
    <div class="list-n">{len(l['films'])} films</div>
    <h3>{esc(l['title'])}</h3>
    <p>{esc(l.get('tagline') or '')}</p>
  </div>
</a>""" for l in LISTS if l["films"])
    recent = by_added(FILMS)[:8]
    art = next(iter(load_articles()), None)
    promo = f"""<section class="section section-dark art-promo">
  <div class="wrap finder-promo">
    <div>
      <div class="kicker">{esc(art.get('kicker') or 'Article')}</div>
      <h2>{esc(art['title'])}</h2>
      <p>{esc(art.get('subtitle') or '')}</p>
    </div>
    <div class="promo-btns"><a class="btn btn-gold" href="{art['url']}">Read the list</a>
    <a class="btn btn-ghost" href="/best-of/">All years</a></div>
  </div>
</section>""" if art else ""
    body = f"""<section class="hero">
  {hero_bg}
  <div class="hero-shade"></div>
  <div class="wrap hero-inner">
    <div class="rule"></div>
    <div class="kicker">World cinema · Curated film by film</div>
    <h1 class="hero-title">Great films, chosen with care.</h1>
    <p class="hero-sub">Some films take years to find you. These are worth the search: a personal map of world cinema, with a write-up and a trailer for every film.</p>
    <div class="hero-stats"><span><b>{len(FILMS)}</b> films</span><span><b>{countries}</b> countries</span><span><b>{len([l for l in LISTS if l['films']])}</b> lists</span></div>
    <div class="hero-cta"><a class="btn btn-gold" href="/finder/">Find your next film</a><a class="btn btn-ghost" href="/films/">Browse all films</a></div>
  </div>
</section>

{promo}
<section class="section">
  <div class="wrap">
    <div class="sec-head"><h2>The Lists</h2><a href="/lists/">All lists →</a></div>
    <div class="list-grid">{list_cards}</div>
  </div>
</section>

<section class="section section-alt">
  <div class="wrap">
    <div class="sec-head"><h2>Recently added</h2><a href="/films/">All {len(FILMS)} films →</a></div>
    {grid(recent)}
  </div>
</section>

<section class="section">
  <div class="wrap">
    <div class="sec-head"><h2>Must See</h2><a href="/must-see/">All {len(MUST_SEE)} →</a></div>
    {grid(MUST_SEE[:8])}
  </div>
</section>

<section class="section section-dark">
  <div class="wrap finder-promo">
    <div>
      <div class="kicker">Six questions</div>
      <h2>Don't know what to watch tonight?</h2>
      <p>Answer six quick questions about your mood and get three films chosen for tonight.</p>
    </div>
    <a class="btn btn-gold" href="/finder/">Start the Film Finder</a>
  </div>
</section>"""
    faq = site_faq()
    if faq:
        items = "".join(f'<details class="faq-item"><summary>{esc(q)}</summary><div class="prose">{md(a)}</div></details>'
                        for q, a in faq)
        body += f"""
<section class="section">
  <div class="wrap narrow">
    <div class="sec-head"><h2>Questions</h2><a href="/about/">About the site →</a></div>
    <div class="faq">{items}</div>
  </div>
</section>"""
    ld = [{"@context": "https://schema.org", "@type": "WebSite", "name": SITE_NAME, "url": SITE_URL + "/",
           "description": "A personal map of world cinema: curated lists with a write-up and a trailer for every film.",
           "inLanguage": "en",
           "author": {"@type": "Person", "name": "Antonis Nikolitsopoulos"},
           "publisher": {"@id": SITE_URL + "/#org"}},
          {"@context": "https://schema.org", "@type": "Organization", "@id": SITE_URL + "/#org", "name": SITE_NAME,
           "url": SITE_URL + "/", "logo": SITE_URL + "/assets/logo-512.png",
           "founder": {"@type": "Person", "name": "Antonis Nikolitsopoulos", "url": SITE_URL + "/about/"},
           "email": "contact@whatalgomissed.com", "sameAs": [LETTERBOXD, INSTAGRAM, BLUESKY]},
          {"@context": "https://schema.org", "@type": "ItemList", "name": "Recently added",
           "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": SITE_URL + f["url"], "name": f["title"]}
                               for i, f in enumerate(recent)]}]
    if faq:  # the About page shows the same questions; Google wants one FAQ markup, so it lives here
        ld.append({"@context": "https://schema.org", "@type": "FAQPage",
                   "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": plain(md(a), 1000)}}
                                  for q, a in faq]})
    extra ="".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in ld)
    write("/", layout(f"{SITE_NAME} — World Cinema Beyond Hollywood", body, "/", extra_head=extra, dark_hero=True))

# ── film pages ──
X_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/></svg>'


def share_x(f):
    import urllib.parse
    d = f" by {f['director']}" if f.get("director") else ""
    text = f"{f['title']} ({f['year']}){d}"
    return "https://x.com/intent/post?" + urllib.parse.urlencode({"text": text, "url": SITE_URL + f["url"], "via": "nikolitso"})


def build_film(f):
    lists_links = " ".join(chip(x, list_url(x), strong=True) for x in f["lists"])
    tags = []
    for c in f["countries"]:
        tags.append(chip(c, country_url(c)))
    if f["decade"]:
        tags.append(chip(f["decade"], decade_url(f["decade"])))
    for fe in f["festivals"]:
        tags.append(chip(fe, festival_url(fe)))
    if f["must_see"]:
        tags.append(chip("Must See", "/must-see/"))
    awards = "".join(f"<li>{esc(a)}</li>" for a in f["awards"])
    trailer = ""
    if f["yt"]:
        yurl = f"https://www.youtube.com/watch?v={f['yt']}"
        trailer = f"""<p class="trailer-link"><a href="{yurl}" target="_blank" rel="noopener">▶ Watch the trailer</a></p>"""
    trailer += f'<p class="share-row" data-owner hidden><a class="share-x" href="{esc(share_x(f))}" target="_blank" rel="noopener">{X_ICON}Share on X</a></p><script>(function(){{try{{var k="owner";if(location.hash==="#me")localStorage.setItem(k,"1");if(location.hash==="#notme")localStorage.removeItem(k);if(localStorage.getItem(k)==="1")document.querySelectorAll("[data-owner]").forEach(function(e){{e.hidden=false}});}}catch(e){{}}}})();</script>'
    # related: same first list, closest rating, excluding self
    rel = []
    if f["lists"]:
        l = LIST_BY_NAME.get(f["lists"][0].lower())
        if l:
            rel = [x for x in by_rating(l["films"]) if x["slug"] != f["slug"]][:3]
    rel_html = ""
    if rel:
        rel_html = f"""<section class="section section-alt"><div class="wrap">
  <div class="sec-head"><h2>More from {esc(f['lists'][0])}</h2><a href="{list_url(f['lists'][0])}">See the list →</a></div>
  {grid(rel, cls='grid-3')}
</div></section>"""
    orig = f'<div class="fh-orig">{esc(f["original_title"])}</div>' if f.get("original_title") else ""
    ld = {
        "@context": "https://schema.org", "@type": "Review",
        "itemReviewed": {"@type": "Movie", "name": f["title"], "dateCreated": str(f["year"]),
                          "director": {"@type": "Person", "name": f.get("director") or ""},
                          "actor": [{"@type": "Person", "name": a} for a in f["actors"]],
                          "image": f["img_fb"] if f["img_fb"].startswith("http") else SITE_URL + f["img_fb"]},
        "author": {"@type": "Person", "name": "Antonis Nikolitsopoulos"},
        "reviewRating": {"@type": "Rating", "ratingValue": f["rating"], "bestRating": 5, "worstRating": 0.5},
        "reviewBody": plain(f["body"]),
    }
    # Faded-backdrop hero: the TMDB still when we have one, else the trailer frame
    backdrop = f["img"]
    hero_open = f"""<section class="film-hero lb">
  <div class="lb-backdrop">{img_tag(backdrop, f['img_fb'], f['title'], 'fh-img', eager=True)}</div>
  <div class="wrap fh-inner lb-inner">"""
    poster = (TMDB.get(f["slug"]) or {}).get("poster")
    poster_html = (f'<img class="lb-poster" src="{esc(poster)}" width="500" height="750" alt="{esc(f["title"])} poster">'
                   if poster else "")
    body = f"""<article>
{hero_open}
    <div class="lb-head{' has-poster' if poster else ''}">
    {poster_html}
    <div class="lb-text">
    <div class="kicker">{' · '.join(esc(x) for x in f['lists'])}</div>
    <h1 class="fh-title">{esc(f['title'])}</h1>
    {orig}
    <div class="fh-meta"><span>{director_link(f)}</span><span>{esc(f['country'])}</span><span>{f['year']}</span><span class="stars">{stars(f['rating'])}</span></div>
    </div>
    </div>
  </div>
</section>
<div class="wrap film-layout">
  <div class="film-main">
    <div class="prose review">{md(f['body'])}</div>
    {trailer}
  </div>
  <aside class="film-side">
    <dl class="facts">
      <dt>Director</dt><dd>{director_link(f) or '—'}</dd>
      {f'<dt>Starring</dt><dd><div class="chips">{"".join(chip(a, actor_url(a)) for a in f["actors"])}</div></dd>' if f["actors"] else ''}
      <dt>Country</dt><dd>{' / '.join(f'<a href="{country_url(c)}">{esc(c)}</a>' for c in f['countries']) or '—'}</dd>
      <dt>Year</dt><dd><a href="{decade_url(f['decade'])}">{f['year']}</a></dd>
      <dt>My rating</dt><dd class="stars big">{stars(f['rating'])}</dd>
    </dl>
    {f'<div class="side-block"><div class="side-label">Awards</div><ul class="awards">{awards}</ul></div>' if awards else ''}
    <div class="side-block"><div class="side-label">In the lists</div><div class="chips">{lists_links}</div></div>
    <div class="side-block"><div class="side-label">Filed under</div><div class="chips">{''.join(tags)}</div></div>
  </aside>
</div>
</article>
{rel_html}"""
    extra = f'<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>'
    desc = f"{f['title']} ({f['year']}, {f.get('director') or ''}) — {f['excerpt']}"
    share_img = SITE_URL + f["img"] if f["img"].startswith("/assets/backdrops/") else f["img_fb"]
    write(f["url"], layout(f"{f['title']} ({f['year']})", body, f["url"], plain(desc, 300), share_img, extra, dark_hero=True))

# ── category pages ──
def build_category(kicker, title, path, films, sub="", intro_html="", sort=by_year, extra=""):
    body = page_head(kicker, esc(title), sub, len(films), intro_html, extra) + \
        f'<section class="section"><div class="wrap">{grid(sort(films))}</div></section>'
    write(path, layout(title, body, path, sub or f"{title}: {len(films)} films with write-ups and trailers."))

def build_lists():
    for l in LISTS:
        link = ""
        if l.get("link"):
            lab = "Watch on Cinobo" if "cinobo" in l["link"] else "View on Letterboxd"
            link = f'<a class="btn btn-ghost-dark" href="{esc(l["link"])}" target="_blank" rel="noopener">{lab} ↗</a>'
        title = l["title"] + (f" — {l['subtitle']}" if l.get("subtitle") else "")
        body = page_head("The List", esc(l["title"]) + (f' <em>{esc(l["subtitle"])}</em>' if l.get("subtitle") else ""),
                         l.get("tagline") or "", len(l["films"]), md(l["body"]), link) + \
            f'<section class="section"><div class="wrap">{grid(l["films"], show_list=False)}</div></section>'
        write(l["url"], layout(title, body, l["url"], plain(l.get("tagline") or l["body"], 200), l["img_fb"]))
    cards = "\n".join(f"""<a class="list-card" href="{l['url']}">
  <div class="list-img">{img_tag(l['img'], l['img_fb'], l['title'])}</div>
  <div class="list-body"><div class="list-n">{len(l['films'])} films</div><h3>{esc(l['title'])}</h3><p>{esc(l.get('tagline') or '')}</p></div>
</a>""" for l in LISTS if l["films"])
    body = page_head("Curated", "The Lists", "Every list began as a private obsession.") + \
        f'<section class="section"><div class="wrap"><div class="list-grid">{cards}</div></div></section>'
    write("/lists/", layout("The Lists", body, "/lists/"))

def build_taxonomies():
    for c, fs in COUNTRIES.items():
        build_category("Country", c, country_url(c), fs)
    for d, fs in DECADES.items():
        build_category("Decade", d, decade_url(d), fs)
    for d, fs in DIRECTORS.items():
        build_category("Director", d, director_url(d), fs, f"{len(fs)} film{'s' if len(fs) != 1 else ''} by {d} in this collection.")
    for a, fs in ACTORS.items():
        build_category("Actor", a, actor_url(a), fs, f"{len(fs)} film{'s' if len(fs) != 1 else ''} with {a} in this collection.")
    for fe, fs in FESTIVALS.items():
        build_category("Festivals & Awards", fe, festival_url(fe), fs, f"Films recognised at {fe}.", sort=by_year)
    build_category("Start here", "Must See", "/must-see/", MUST_SEE,
                   "My highest-rated films — four and a half stars and above.", sort=by_rating)


AWARD_GROUPS = [
    ("oscars", "Oscars & Golden Globes", r"^Oscar\b(?! Nominat)|^\d+ Oscar Nominations · Won|^\d+ Academy Awards|Golden Globe"),
    ("cannes", "Cannes", r"Cannes|Palme|Caméra"),
    ("berlin", "Berlin", r"Berlin|Bear|Teddy"),
    ("venice", "Venice", r"Venice"),
    ("thessaloniki", "Thessaloniki", r"Thessaloniki"),
    ("festivals", "Festivals worldwide", r"Sundance|Tribeca|Toronto|TIFF|BFI|Jerusalem|Pula|Karlovy|San Sebasti|Locarno|Göteborg"),
    ("national", "National film awards", r"."),
]
_NOT_WIN = r"Nominat|Nominee|Selection|Official|Opening Film|Submission|Entry|Co-production|Guinness|Budapest|Critics' Week|Directors' Fortnight"

def is_award_win(s):
    parts = [p.strip() for p in s.split("·")]
    if any(re.search(r"\bWon\b|^\d+ Wins?$", p) for p in parts):
        return True
    if any(re.match(r"^\d+ .*Awards?$", p) and "Nominat" not in p for p in parts):
        return True
    if re.search(_NOT_WIN, s) or s.strip() in ("Cannes · Un Certain Regard", "Un Certain Regard · Cannes"):
        return False
    return True

def build_awards():
    groups = {k: [] for k, _, _ in AWARD_GROUPS}
    winners = set()
    for f in FILMS:
        for a in f["awards"]:
            if not is_award_win(a):
                continue
            for k, _, rx in AWARD_GROUPS:
                if re.search(rx, a):
                    if all(g[0]["slug"] != f["slug"] for g in groups[k]):
                        groups[k].append((f, a))
                    winners.add(f["slug"]); break
    chips = "".join(f'<a class="chip" href="#{k}">{esc(n)}<span class="chip-n">{len(groups[k])}</span></a>'
                    for k, n, _ in AWARD_GROUPS if groups[k])
    secs = ""; si = 0
    for k, n, _ in AWARD_GROUPS:
        items = groups[k]
        if not items:
            continue
        si += 1
        items.sort(key=lambda x: (-x[0]["year"], -x[0]["rating"], x[0]["title"]))
        cards = "\n".join(card(f, True, a) for f, a in items)
        secs += f"""<section class="section{' section-alt' if si % 2 == 0 else ''}" id="{k}">
  <div class="wrap">
    <div class="sec-head"><h2>{esc(n)}</h2><span class="sec-n">{len(items)} film{'s' if len(items) != 1 else ''}</span></div>
    <div class="grid">{cards}</div>
  </div>
</section>"""
    body = page_head("Recognition", "Awards", "", len(winners),
                     "<p>Films in this collection that took home a prize: from the Palme d'Or and the Oscars to the national academies that know their own cinema best.</p>",
                     f'<div class="chips">{chips}</div>') + secs
    write("/awards/", layout("Awards", body, "/awards/", "Award-winning world cinema: Oscars, Cannes, Berlin, Venice and national film awards."))
    return len(winners)

def build_browse():
    def section(h, items):
        return f'<div class="browse-sec"><div class="side-label">{h}</div><div class="chips">{"".join(items)}</div></div>'
    lists = [chip(l["title"], l["url"], len(l["films"]), True) for l in LISTS if l["films"]]
    countries = [chip(c, country_url(c), len(fs)) for c, fs in sorted(COUNTRIES.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
    decades = [chip(d, decade_url(d), len(fs)) for d, fs in sorted(DECADES.items(), reverse=True)]
    fests = [chip(fe, festival_url(fe), len(fs)) for fe, fs in sorted(FESTIVALS.items(), key=lambda kv: -len(kv[1]))]
    body = page_head("Browse", "Find a film your way", "By list, by country, by decade, by festival.") + f"""
<section class="section"><div class="wrap narrow">
  <a class="must-banner" href="/must-see/"><span class="kicker">Start here</span><span class="mb-title">Must See — {len(MUST_SEE)} films →</span></a>
  {section("The Lists", lists)}
  {section("By Country", countries)}
  {section("By Decade", decades)}
  {section("Festivals & Awards", fests)}
  <a class="must-banner alt" href="/finder/"><span class="kicker">Not sure?</span><span class="mb-title">Take the Film Finder →</span></a>
</div></section>"""
    write("/browse/", layout("Browse", body, "/browse/"))

def build_instagram():
    """/ig/: the link-in-bio page. Films posted on Instagram, newest first, each linking to its review."""
    p = os.path.join(ROOT, "content", "instagram_posted.json")
    posted = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []
    by_slug = {f["slug"]: f for f in FILMS}
    films = [by_slug[s] for s in reversed(posted)
             if s in by_slug and os.path.exists(os.path.join(ROOT, "assets", "instagram", s + ".jpg"))]
    tiles = "".join(
        f'<a class="ig-tile" href="{f["url"]}"><img src="/assets/instagram/{f["slug"]}.jpg" '
        f'alt="{esc(f["title"])} ({f["year"]}), directed by {esc(str(f.get("director") or ""))}" width="1080" height="1350" '
        f'loading="{"eager" if i < 6 else "lazy"}" decoding="async"><span class="ig-cap">{esc(f["title"])} →</span></a>'
        for i, f in enumerate(films))
    # articles with a carousel come first, shown with their cover slide
    tiles = "".join(
        f'<a class="ig-tile" href="{a["url"]}"><img src="/assets/instagram/{a["_slug"]}/{a["_slug"]}-01.jpg" '
        f'alt="{esc(a["title"])}" width="1080" height="1350" loading="eager" decoding="async">'
        f'<span class="ig-cap">{esc(a.get("kicker") or a["title"])} →</span></a>'
        for a in load_articles() if os.path.exists(os.path.join(ROOT, "assets", "instagram", a["_slug"], a["_slug"] + "-01.jpg"))) + tiles
    empty = '<p class="ph-sub">The first films are on their way. Meanwhile, start with the <a href="/must-see/">Must See</a> list.</p>'
    body = page_head("From Instagram", "Tap a film to read the review",
                     "Every film posted on @whatalgomissed, newest first, with the full write-up and trailer one tap away.",
                     extra=f'<p class="ph-follow"><a class="btn btn-gold" href="{INSTAGRAM}" rel="me">Follow on Instagram</a></p>') + f"""
<section class="section"><div class="wrap">
  {f'<div class="ig-grid">{tiles}</div>' if films else empty}
  <p class="ig-more"><a class="btn" href="/">Explore all {len(FILMS)} films</a>
  <a class="btn" href="{INSTAGRAM}" rel="me">Follow @whatalgomissed</a>
  <a class="btn" href="{BLUESKY}" rel="me">Follow on Bluesky</a></p>
</div></section>"""
    write("/ig/", layout("From Instagram", body, "/ig/",
                         "Films posted on Instagram by @whatalgomissed, each linking to the full review and trailer."))

def build_bluesky():
    """/bsky/: films posted on Bluesky, newest first, each linking to its review."""
    p = os.path.join(ROOT, "content", "bluesky_posted.json")
    posted = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []
    by_slug = {f["slug"]: f for f in FILMS}
    films = [by_slug[s] for s in reversed(posted)
             if s in by_slug and os.path.exists(os.path.join(ROOT, "assets", "backdrops", s + ".jpg"))]
    tiles = "".join(
        f'<a class="ig-tile bsky-tile" href="{f["url"]}"><img src="/assets/backdrops/{f["slug"]}.jpg" '
        f'alt="{esc(f["title"])} ({f["year"]}), directed by {esc(str(f.get("director") or ""))}" width="1280" height="720" '
        f'loading="{"eager" if i < 6 else "lazy"}" decoding="async"><span class="ig-cap">{esc(f["title"])} · {f["year"]} →</span></a>'
        for i, f in enumerate(films))
    empty = '<p class="ph-sub">The first films are on their way. Meanwhile, start with the <a href="/must-see/">Must See</a> list.</p>'
    body = page_head("From Bluesky", "Tap a film to read the review",
                     "Every film posted on Bluesky, newest first, with the full write-up and trailer one tap away.",
                     extra=f'<p class="ph-follow"><a class="btn btn-gold" href="{BLUESKY}" rel="me">Follow on Bluesky</a></p>') + f"""
<section class="section"><div class="wrap">
  {f'<div class="ig-grid bsky-grid">{tiles}</div>' if films else empty}
  <p class="ig-more"><a class="btn" href="/">Explore all {len(FILMS)} films</a>
  <a class="btn" href="{BLUESKY}" rel="me">Follow on Bluesky</a>
  <a class="btn" href="{INSTAGRAM}" rel="me">Follow on Instagram</a></p>
</div></section>"""
    write("/bsky/", layout("From Bluesky", body, "/bsky/",
                         "Films posted on Bluesky by What Algo Missed, each linking to the full review and trailer."))

def build_all_films():
    lists_opts = "".join(f'<option value="{l["slug"]}">{esc(l["title"])}</option>' for l in LISTS if l["films"])
    c_opts = "".join(f'<option value="{slugify(c)}">{esc(c)} ({len(fs)})</option>' for c, fs in sorted(COUNTRIES.items()))
    d_opts = "".join(f'<option value="{d}">{d}</option>' for d in sorted(DECADES, reverse=True))
    filters = f"""<div class="filters" id="filters">
  <input type="search" id="q" placeholder="Search title or director…" aria-label="Search">
  <select id="fl" aria-label="List"><option value="">All lists</option>{lists_opts}</select>
  <select id="fc" aria-label="Country"><option value="">All countries</option>{c_opts}</select>
  <select id="fd" aria-label="Decade"><option value="">All decades</option>{d_opts}</select>
  <select id="fs" aria-label="Sort"><option value="year">Newest first</option><option value="old">Oldest first</option><option value="rating">Highest rated</option><option value="added">Recently added</option></select>
  <div class="f-count"><span id="n">{len(FILMS)}</span> films</div>
</div>"""
    script = """<script>
(function(){
 var g=document.querySelector('#all .grid'),cards=[].slice.call(g.children),$=function(i){return document.getElementById(i)};
 var p=new URLSearchParams(location.search);['q','fl','fc','fd','fs'].forEach(function(k){if(p.get(k))$(k).value=p.get(k)});
 function run(){var q=$('q').value.trim().toLowerCase(),l=$('fl').value,c=$('fc').value,d=$('fd').value,s=$('fs').value,n=0;
  cards.sort(function(a,b){var A=a.dataset,B=b.dataset;
   if(s==='rating')return B.rating-A.rating||B.year-A.year;
   if(s==='old')return A.year-B.year;
   if(s==='added')return (B.added>A.added?1:B.added<A.added?-1:0)||B.year-A.year;
   return B.year-A.year||B.rating-A.rating;});
  cards.forEach(function(e){var D=e.dataset,ok=(!q||D.title.indexOf(q)>-1)&&(!l||('|'+D.lists+'|').indexOf('|'+l+'|')>-1)&&(!c||('|'+D.country+'|').indexOf('|'+c+'|')>-1)&&(!d||D.decade===d);
   e.style.display=ok?'':'none';if(ok)n++;g.appendChild(e);});
  $('n').textContent=n;$('empty').style.display=n?'none':'block';
  var u=new URLSearchParams();['q','fl','fc','fd','fs'].forEach(function(k){if($(k).value&&!(k==='fs'&&$(k).value==='year'))u.set(k,$(k).value)});
  history.replaceState(null,'',location.pathname+(u.toString()?'?'+u:''));}
 ['q','fl','fc','fd','fs'].forEach(function(k){$(k).addEventListener('input',run)});run();
})();
</script>"""
    body = page_head("The Archive", "All Films", "Every film on the site, with a write-up and a trailer.", None, "", filters) + \
        f'<section class="section" id="all"><div class="wrap">{grid(FILMS)}<p id="empty" class="empty">No films match — try fewer filters.</p></div></section>' + script
    write("/films/", layout("All Films", body, "/films/"))

def build_by_year():
    years = defaultdict(list)
    for f in FILMS:
        years[f["year"]].append(f)
    out = []
    for y in sorted(years, reverse=True):
        rows = "".join(f"""<a class="yr-row" href="{f['url']}"><span class="stars">{stars(f['rating'])}</span><span class="yr-title">{esc(f['title'])}</span><span class="yr-country">{esc(f['country'])}</span></a>""" for f in by_rating(years[y]))
        out.append(f'<div class="yr-block" id="y{y}"><h2 class="yr">{y}</h2>{rows}</div>')
    jump = "".join(f'<a href="#y{y}">{y}</a>' for y in sorted(years, reverse=True))
    body = page_head("Chronology", "Films by Year", "Ranked by rating within each year.", len(FILMS), "", f'<div class="yr-jump">{jump}</div>') + \
        f'<section class="section"><div class="wrap narrow">{"".join(out)}</div></section>'
    write("/by-year/", layout("Films by Year", body, "/by-year/"))

FINDER_JUDGED = ("mood", "theme", "intensity", "pace", "protagonist")
FINDER_DEFAULTS = {"mood": [], "theme": [], "intensity": ["medium"], "pace": ["any"], "protagonist": ["any"]}
FINDER_REGIONS = {
    "south": {"Italy", "Greece", "Spain", "Portugal", "Cyprus", "Croatia", "Serbia", "Bosnia and Herzegovina", "Slovenia", "Malta"},
    "north": {"Denmark", "Iceland", "Norway", "Sweden", "Finland", "Faroe Islands"},
    "middle-east": {"Iran", "Palestine", "Israel", "Lebanon", "Syria", "Jordan", "Iraq", "Egypt", "Morocco", "Tunisia", "Saudi Arabia"},
}

def finder_auto(f):
    """Region, era and recognition come from the film's own country, year and awards."""
    first = f["countries"][0] if f["countries"] else ""
    region = next((r for r, cs in FINDER_REGIONS.items() if first in cs), "world")
    era = ["recent" if f["year"] >= 2015 else "classic", "any"]
    wins = " | ".join(f["awards"] + f["festivals"])
    rec = []
    if re.search(r"Cannes|Palme|Caméra", " | ".join(a for a in f["awards"] if is_award_win(a))):
        rec.append("cannes")
    if re.search(r"Oscar|Academy Award", wins):
        rec.append("oscar")
    if not re.search(r"Cannes|Palme|Caméra|Oscar|Academy Award|Berlin|Bear|Venice|Golden Globe|BAFTA", wins):
        rec.append("hidden")
    return {"region": [region], "era": era, "recognition": rec + ["any"]}

def build_finder():
    path = os.path.join(ROOT, "content", "finder.json")
    tpl_path = os.path.join(ROOT, "finder_template.html")
    if not (os.path.exists(path) and os.path.exists(tpl_path)):
        return
    tags = {d.get("film"): d for d in json.load(open(path, encoding="utf-8"))}
    data = []
    for f in FILMS:  # every film is in the finder; finder.json / film fields only add the judgement tags
        d = dict(tags.get(f["slug"]) or {})
        for k in FINDER_JUDGED:  # tags set on the film itself (Pages CMS) win over finder.json
            if as_list(f.get(f"finder_{k}")):
                d[k] = as_list(f.get(f"finder_{k}"))
        rec = {k: v for k, v in d.items() if k != "film"}
        for k, v in finder_auto(f).items():
            rec.setdefault(k, v)
        for k, v in FINDER_DEFAULTS.items():
            rec.setdefault(k, v)
        if "strangers" in [x.lower() for x in f["lists"]] and "migration" not in rec["theme"]:
            rec["theme"] = rec["theme"] + ["migration"]  # the Strangers list is the immigration theme
        rec.update(title=f["title"], director=f.get("director") or "", year=f["year"], country=f["country"],
                   award=(f["awards"][0] if f["awards"] else ""), rating=f["rating"], desc=plain(f["body"], 420), url=f["url"],
                   img=f["img"], fb=f["img_fb"])
        data.append(rec)
    tpl = open(tpl_path, encoding="utf-8").read().replace("__FINDER_DATA__", json.dumps(data, ensure_ascii=False))
    body = page_head("Film Finder", "Find your next film", "Six questions. Three films, chosen for tonight.") + \
        f'<section class="section finder"><div class="wrap">{tpl}</div></section>'
    write("/finder/", layout("Film Finder", body, "/finder/"))

def build_pages():
    for p in load_dir("content/pages"):
        path = f"/{p['_slug']}/"
        body = page_head("", esc(p.get("title") or ""), p.get("subtitle") or "") + \
            f'<section class="section"><div class="wrap narrow prose about">{md(p["body"])}</div></section>'
        write(path, layout(p.get("title") or "", body, path, plain(p["body"], 200)))

def site_faq():
    """The '### Question' blocks on the About page, as (question, answer markdown). Shown on home and About."""
    p = next((p for p in load_dir("content/pages") if p["_slug"] == "about"), None)
    if not p:
        return []
    found = re.findall(r"^###\s+(.+?)\s*\n(.*?)(?=^#{2,3}\s|\Z)", p["body"].replace("\r\n", "\n"), re.M | re.S)
    return [(q.strip(), a.strip()) for q, a in found if a.strip()]

# ── articles (content/articles/*.md) ──
# A "## film: slug" heading becomes a ranked film entry; the films count down to number 1.
# `archive: true` marks a list for an earlier year: it never takes the homepage banner.
# Drafts (draft: true) are only built when the DRAFTS environment variable is set.
def load_articles():
    arts = [a for a in load_dir("content/articles") if a.get("title") and (a.get("draft") is not True or os.environ.get("DRAFTS"))]
    by_slug = {f["slug"]: f for f in FILMS}
    for a in arts:
        a["url"] = f"/{a['_slug']}/"
        a["blocks"] = []  # (film or None, text)
        for i, part in enumerate(re.split(r"^## film:", a["body"].replace("\r\n", "\n"), flags=re.M)):
            if i == 0:
                a["blocks"].append((None, part.strip())); continue
            slug, _, text = part.partition("\n")
            m = re.search(r"^## ", text, re.M)  # an ordinary heading ends the film entry
            a["blocks"].append((by_slug[slug.strip()], (text[:m.start()] if m else text).strip()))
            if m:
                a["blocks"].append((None, text[m.start():].strip()))
        a["films"] = [f for f, _ in a["blocks"] if f]
        cover = by_slug.get(str(a.get("cover") or "").strip()) or a["films"][-1]
        a["img"], a["img_fb"] = cover["img"], cover["img_fb"]
    return sorted(arts, key=lambda a: (not a.get("archive"), str(a.get("date") or ""), a["_slug"]), reverse=True)

def best_of_years():
    """The yearly lists (best-of-2026, best-of-2025, ...), newest year first."""
    return sorted((a for a in load_articles() if re.fullmatch(r"best-of-\d{4}", a["_slug"])), key=lambda a: a["_slug"], reverse=True)

def build_best_of():
    years = best_of_years()
    cards = "\n".join(f"""<a class="list-card" href="{a['url']}">
  <div class="list-img">{img_tag(a['img'], a['img_fb'], '')}</div>
  <div class="list-body"><div class="list-n">Top {len(a['films'])}</div><h3>{a['_slug'][-4:]}</h3><p>{esc(re.sub(r'^Five films, ranked[.] ', '', a.get('subtitle') or ''))}</p></div>
</a>""" for a in years)
    body = page_head("Year by year", "Best Of", "My five favourite films of every year, counted down to number one.") + \
        f'<section class="section"><div class="wrap"><div class="list-grid">{cards}</div></div></section>'
    write("/best-of/", layout("Best Of: the best films of every year", body, "/best-of/",
                              f"The best world cinema of every year from {years[-1]['_slug'][-4:]} to {years[0]['_slug'][-4:]}: five favourites a year, ranked, with a review and a trailer for each."))

def build_articles():
    if best_of_years():
        build_best_of()
    for a in load_articles():
        n, out = len(a["films"]), []
        for f, text in a["blocks"]:
            if not f:
                out.append(f'<div class="wrap narrow prose art-text">{md(text)}</div>'); continue
            trailer = f'<a href="https://www.youtube.com/watch?v={f["yt"]}" target="_blank" rel="noopener">▶ Trailer</a>' if f["yt"] else ""
            out.append(f"""<section class="wrap art-film" id="n{n}">
  <a class="art-img" href="{f['url']}" tabindex="-1" aria-hidden="true">{img_tag(f['img'], f['img_fb'], '')}</a>
  <div class="art-body">
    <div class="art-head"><span class="art-n">{n}</span><div>
      <h2><a href="{f['url']}">{esc(f['title'])}</a></h2>
      <div class="card-meta">{esc(f.get('director') or '')} · {esc(f['country'])} · {f['year']}</div>
      <span class="stars">{stars(f['rating'])}</span></div></div>
    <div class="prose">{md(text)}</div>
    <p class="art-links"><a href="{f['url']}">Read the review</a>{trailer}</p>
  </div>
</section>""")
            n -= 1
        years = best_of_years()
        i = next((i for i, o in enumerate(years) if o["url"] == a["url"]), None)
        near = [] if i is None else years[max(i - 1, 0):i] + years[i + 1:i + 2]  # the year after and the year before
        more = "".join(f' <a class="btn" href="{o["url"]}">{esc(o.get("kicker") or o["title"])}</a>' for o in near)
        more += ' <a class="btn" href="/best-of/">All years</a>' if years else ""
        body = f"""<article>{page_head(a.get("kicker") or "Article", esc(a["title"]), a.get("subtitle") or "")}
<div class="article">{"".join(out)}
<div class="wrap narrow art-end"><a class="btn btn-gold" href="/must-see/">All my Must See films</a>{more}</div></div></article>"""
        img = SITE_URL + a["img"] if a["img"].startswith("/") else a["img_fb"]
        ld = [{"@context": "https://schema.org", "@type": "Article", "headline": a["title"], "image": img,
               "datePublished": str(a.get("date") or ""), "url": SITE_URL + a["url"], "inLanguage": "en",
               "author": {"@type": "Person", "name": "Antonis Nikolitsopoulos", "url": SITE_URL + "/about/"},
               "publisher": {"@type": "Organization", "name": SITE_NAME, "url": SITE_URL + "/"}},
              {"@context": "https://schema.org", "@type": "ItemList", "name": a["title"], "itemListOrder": "https://schema.org/ItemListOrderAscending",
               "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": SITE_URL + f["url"], "name": f["title"]}
                                   for i, f in enumerate(reversed(a["films"]))]}]
        extra = "".join(f'<script type="application/ld+json">{json.dumps(x, ensure_ascii=False)}</script>' for x in ld)
        write(a["url"], layout(a["title"], body, a["url"], a.get("description") or "", img, extra))

def build_404():
    body = page_head("404", "This reel is missing", "The page you were looking for isn't here.") + \
        '<section class="section"><div class="wrap"><p><a class="btn btn-gold" href="/films/">Browse all films</a></p></div></section>'
    write("/404.html", layout("Not found", body, "/404.html"))

# ───────────────────────── write site ─────────────────────────

def main():
    if os.path.exists(OUT):
        shutil.rmtree(OUT)
    os.makedirs(OUT)
    build_home(); build_all_films(); build_lists(); build_taxonomies(); build_browse()
    build_by_year(); build_finder(); build_pages(); build_articles(); build_404(); build_awards(); build_instagram(); build_bluesky()
    for f in FILMS:
        build_film(f)
    for path, content in pages.items():
        fp = os.path.join(OUT, path.strip("/"), "index.html") if not path.endswith(".html") else os.path.join(OUT, path.strip("/"))
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        with open(fp, "w", encoding="utf-8") as fh:
            fh.write(content)
    # static files
    for src in ("static", "assets"):
        s = os.path.join(ROOT, src)
        if os.path.isdir(s):
            shutil.copytree(s, os.path.join(OUT, "" if src == "static" else "assets"), dirs_exist_ok=True)
    # sitemap + robots + redirects
    today = datetime.date.today().isoformat()
    urls = "".join(f"<url><loc>{SITE_URL}{p}</loc><lastmod>{today}</lastmod></url>" for p in sorted(pages) if not p.endswith(".html"))
    open(os.path.join(OUT, "sitemap.xml"), "w").write(f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>')
    open(os.path.join(OUT, "robots.txt"), "w").write(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}/sitemap.xml\n# Site summary for AI assistants: {SITE_URL}/llms.txt\n")
    # llms.txt: a plain-text map of the site for AI assistants (llmstxt.org)
    llms = [f"# {SITE_NAME}", "",
            f"> A personal map of world cinema by Antonis Nikolitsopoulos: {len(FILMS)} films from outside Hollywood, "
            "each with a personal review, a rating and a trailer, organised into curated lists.", "",
            "Ratings are the author's own, on a 5-star scale. Films rated 4.5 or higher are marked Must See.", "",
            "## Lists"]
    llms += [f"- [{l['title']}]({SITE_URL}{l['url']}): {l.get('subtitle') or l.get('tagline') or ''} ({len(l['films'])} films)"
             for l in LISTS if l["films"]]
    llms += ["", "## Explore",
             f"- [All films]({SITE_URL}/films/): every film, searchable by title, director and actor",
             f"- [Must See]({SITE_URL}/must-see/): the highest-rated films",
             f"- [Awards]({SITE_URL}/awards/): films that won at Cannes, Berlin, Venice, Thessaloniki, the Oscars and more",
             f"- [Film Finder]({SITE_URL}/finder/): six questions that recommend three films",
             f"- [Best Of]({SITE_URL}/best-of/): five favourite films of every year, ranked",
             f"- [By year]({SITE_URL}/by-year/): films by release year",
             f"- [About]({SITE_URL}/about/): who writes the site and why",
             *[f"- [{a['title']}]({SITE_URL}{a['url']}): {a.get('description') or ''}" for a in load_articles()],
             "", "## Contact", "- contact@whatalgomissed.com",
             "", "## Films"]
    llms += [f"- [{f['title']} ({f['year']})]({SITE_URL}{f['url']}): {f.get('director') or ''}, {f['country']}. "
             f"Rated {f['rating']:g}/5. {plain(f.get('logline') or f['excerpt'], 200)}" for f in by_year(FILMS)]
    open(os.path.join(OUT, "llms.txt"), "w", encoding="utf-8").write("\n".join(llms) + "\n")
    # RSS feed of recently added films
    from email.utils import format_datetime
    def _rfc(d):
        try:
            y, m, dd = (int(x) for x in d[:10].split("-"))
            return format_datetime(datetime.datetime(y, m, dd, 9, 0, tzinfo=datetime.timezone.utc))
        except Exception:
            return format_datetime(datetime.datetime.now(datetime.timezone.utc))
    items = "".join(
        f"<item><title>{esc(f['title'])} ({f['year']})</title><link>{SITE_URL}{f['url']}</link>"
        f"<guid>{SITE_URL}{f['url']}</guid><pubDate>{_rfc(f['added'])}</pubDate>"
        f"<description>{esc(f['excerpt'])}</description></item>"
        for f in by_added(FILMS)[:20])
    open(os.path.join(OUT, "feed.xml"), "w", encoding="utf-8").write(
        f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>What Algo Missed</title>'
        f'<link>{SITE_URL}/</link><description>World cinema, chosen with care</description>{items}</channel></rss>')
    redirects = {
        "/feed": "/feed.xml",
        "/danish-cinema-a-personal-map/": "/lists/danish-cinema/",
        "/italia-bel-paese-brutte-storie/": "/lists/italian-cinema/",
        "/iranian-cinema-against-the-wall/": "/lists/iranian-cinema/",
        "/ellada-greek-cinema/": "/lists/greek-cinema/",
        "/middle-eastern-cinema/": "/lists/middle-eastern-cinema/",
        "/europa-european-cinema/": "/lists/europa/",
        "/world-cinema/": "/lists/world-cinema/",
        "/the-game-is-never-just-the-game/": "/lists/sport-cinema/",
        "/cinobo-whats-worth-watching/": "/lists/world-cinema/",
        "/lists/on-cinobo/": "/lists/world-cinema/",
        "/lists/the-other-shore/": "/lists/strangers/",
        "/norden-nordic-cinema/": "/lists/nordic-cinema/",
        "/film-finder/": "/finder/",
        "/films-by-year/": "/by-year/",
        "/tag/*": "/browse/",
    }
    open(os.path.join(OUT, "_redirects"), "w").write("\n".join(f"{a} {b} 301" for a, b in redirects.items()) + "\n")
    print(f"Built {len(pages)} pages · {len(FILMS)} films · {len(LISTS)} lists · {len(COUNTRIES)} countries → _site/")

if __name__ == "__main__":
    main()
