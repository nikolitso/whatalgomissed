"""Make the Instagram carousel (1080x1350 slides) for a ranked article in content/articles.

Usage: python scripts/article_carousel.py best-of-2026 [out folder]
The article's front matter supplies `slides`: "slug | one line" per film, in countdown order, with an optional
third part for the crop (0 = left edge of the still, 1 = right edge). Instagram's API allows 10 pictures, so with 10 films the first two share a slide.
"""
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from instagram_card import CREAM, DARK, GOLD, H, MUTED, OUT, ROOT, W, draw_stars, font, mark, wrap  # noqa: E402
from share_on_x import field  # noqa: E402

SERIF, ITALIC, MONO = "PlayfairDisplay[wght].ttf", "PlayfairDisplay-Italic[wght].ttf", "IBMPlexMono-Medium.ttf"


def still(slug, w, h, fade, focus=.5):
    im = Image.open(ROOT / "assets" / "backdrops" / f"{slug}.jpg").convert("RGB")
    s = max(w / im.width, h / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    left, top = round((im.width - w) * focus), (im.height - h) // 2
    im = im.crop((left, top, left + w, top + h))
    g = Image.new("L", (1, fade))
    for i in range(fade):
        g.putpixel((0, i), round(255 * (i / (fade - 1)) ** 1.5))
    im.paste(Image.new("RGB", (w, fade), DARK), (0, h - fade), g.resize((w, fade)))
    return im


def footer(d, right):
    d.line([(72, H - 110), (W - 72, H - 110)], fill=(42, 39, 34), width=2)
    mark(d, 66, H - 92, 56)
    f, base = font(SERIF, 30, 700), H - 54
    d.text((132, base), "What Algo ", font=f, fill=CREAM, anchor="ls")
    d.text((132 + d.textlength("What Algo ", font=f), base), "Missed", font=font(ITALIC, 30, 400), fill=GOLD, anchor="ls")
    d.text((W - 72, base), right, font=font(MONO, 22), fill=MUTED, anchor="rs")


def film(slug):
    fm = (ROOT / "content" / "films" / f"{slug}.md").read_text(encoding="utf-8").replace("\r\n", "\n").split("\n---", 1)[0]
    return {"slug": slug, "title": field(fm, "title"), "director": field(fm, "director"),
            "country": field(fm, "country").replace("/", ", "), "rating": float(field(fm, "rating"))}


def fit(d, text, width, size, smallest, lines):
    while True:
        f = font(SERIF, size, 700)
        w = wrap(d, text, f, width)
        if len(w) <= lines or size <= smallest:
            return f, w, size
        size -= 4


def cover(kicker, title, films, n):
    """A wall of stills, 3x3 for a top 10 and 2x2 for a top 5 (number 1 is left out, so the cover doesn't give it away)."""
    img = Image.new("RGB", (W, H), DARK)
    gap = 6
    cols = 3 if len(films) >= 9 else 2
    cw, ch = (W - gap * (cols - 1)) // cols, (762 - gap * (cols - 1)) // cols
    for i, (f, focus) in enumerate(films[:cols * cols]):
        img.paste(still(f["slug"], cw, ch, 2, focus), (i % cols * (cw + gap), i // cols * (ch + gap)))
    d = ImageDraw.Draw(img)
    d.text((72, 806), kicker.upper(), font=font(MONO, 30), fill=GOLD)
    f, lines, size = fit(d, title, W - 144, 88, 60, 3)
    y = 852
    for ln in lines:
        d.text((72, y), ln, font=f, fill=CREAM)
        y += round(size * 1.12)
    d.text((72, y + 18), f"My top {n}, counted down. Swipe.", font=font(ITALIC, 36, 400), fill=MUTED)
    footer(d, "whatalgomissed.com")
    return img


def single(n, f, line, focus):
    img = Image.new("RGB", (W, H), DARK)
    img.paste(still(f["slug"], W, 800, 260, focus), (0, 0))
    d = ImageDraw.Draw(img)
    nf = font(SERIF, 210, 800)
    d.text((66, 985), str(n), font=nf, fill=GOLD, anchor="ls")
    x = 72 + round(d.textlength(str(n), font=nf)) + 34
    tf, lines, size = fit(d, f["title"], W - 72 - x, 72, 46, 2)
    y = 838 if len(lines) == 1 else 796
    for ln in lines:
        d.text((x, y), ln, font=tf, fill=CREAM)
        y += round(size * 1.1)
    d.text((x, y + 12), f"{f['director']} · {f['country']}", font=font(MONO, 23), fill=MUTED)
    draw_stars(img, x, y + 74, f["rating"], 15)
    lf = font(ITALIC, 38, 400)
    y = max(1052, y + 124)
    for ln in wrap(d, line, lf, W - 144):
        d.text((72, y), ln, font=lf, fill=CREAM)
        y += 52
    footer(d, "whatalgomissed.com")
    return img


def double(items):
    img = Image.new("RGB", (W, H), DARK)
    for i, (n, f, focus) in enumerate(items):
        top = i * 618
        img.paste(still(f["slug"], W, 450, 170, focus), (0, top))
        d = ImageDraw.Draw(img)
        nf = font(SERIF, 130, 800)
        d.text((68, top + 558), str(n), font=nf, fill=GOLD, anchor="ls")
        x = 72 + round(d.textlength(str(n), font=nf)) + 28
        d.text((x, top + 440), f["title"], font=font(SERIF, 60, 700), fill=CREAM)
        d.text((x, top + 526), f"{f['director']} · {f['country']}", font=font(MONO, 22), fill=MUTED)
        draw_stars(img, x, top + 580, f["rating"], 13)
    footer(ImageDraw.Draw(img), "whatalgomissed.com")
    return img


def main():
    slug, out = sys.argv[1], Path(sys.argv[2]) if len(sys.argv) > 2 else OUT / sys.argv[1]
    fm = (ROOT / "content" / "articles" / f"{slug}.md").read_text(encoding="utf-8").replace("\r\n", "\n").split("\n---", 1)[0]
    block = re.search(r"^slides:\n((?:  - .*\n?)+)", fm, re.M)[1]
    rows = [([p.strip() for p in m.split("|")] + [".5"])[:3] for m in re.findall(r'^  - "(.*)"$', block, re.M)]
    total = len(rows)
    ranked = [(total - i, film(s), line, float(x)) for i, (s, line, x) in enumerate(rows)]
    slides = [cover(field(fm, "kicker"), field(fm, "title"), [(f, x) for _, f, _, x in ranked[:-1]], total)]
    if total == 10:
        slides.append(double([(n, f, x) for n, f, _, x in ranked[:2]]))
        ranked = ranked[2:]
    slides += [single(n, f, line, x) for n, f, line, x in ranked]
    out.mkdir(parents=True, exist_ok=True)
    for i, s in enumerate(slides, 1):
        s.save(out / f"{slug}-{i:02d}.jpg", quality=90)
    print(f"{len(slides)} slides in {out}")


if __name__ == "__main__":
    main()
