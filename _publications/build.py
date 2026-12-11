#!/usr/bin/env python3
"""Build the publications pages for danames.com.

Reads   _publications/papers.toml          (all paper metadata and text)
        _publications/paper.template.html  (one paper page)
        _publications/index.template.html  (the publications index)
        _publications/style.css            (shared stylesheet)
Writes  publications/index.html
        publications/style.css
        publications/<slug>/index.html     (one per paper)
        publications/<slug>/og-image.png   (1200 x 630 social preview, from the figure)
        sitemap.xml

Run from anywhere:   python3 _publications/build.py
Needs Python 3.11+ (for tomllib). Pillow is optional and only used for the social
preview images and for the width/height of figures.

The PDF and the figure for each paper are NOT generated. Put them in
publications/<slug>/ by hand (see README.md). A paper whose PDF is missing still
builds: its page links to the publisher and carries no citation_pdf_url.
"""
from __future__ import annotations

import datetime
import html
import json
import re
import sys
import tomllib
from pathlib import Path
from string import Template

try:
    from PIL import Image
except ImportError:  # the pages still build without Pillow
    Image = None

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "publications"
TODAY = datetime.date.today().isoformat()
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]

warnings: list[str] = []


def warn(msg: str) -> None:
    warnings.append(msg)


def esc(text) -> str:
    return html.escape(str(text), quote=True)


def long_date(iso: str) -> str:
    y, m, d = (int(x) for x in iso.split("-"))
    return f"{d} {MONTHS[m - 1]} {y}"


def paragraphs(text: str) -> str:
    parts = [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    return "\n".join(f"      <p>{esc(' '.join(p.split()))}</p>" for p in parts)


def full_name(a: dict) -> str:
    return f"{a['given']} {a['family']}"


def initials(given: str) -> str:
    return " ".join(f"{part[0]}." for part in given.replace(".", " ").split())


def json_ld(data: dict) -> str:
    text = json.dumps(data, ensure_ascii=False, indent=2)
    return text.replace("</", "<\\/")


def write_if_changed(path: Path, text: str) -> bool:
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


# --------------------------------------------------------------------------- images

def image_size(path: Path):
    if Image is None or not path.exists():
        return None
    with Image.open(path) as im:
        return im.size


def make_og_image(figure: Path, out: Path) -> None:
    """Place the whole figure, uncropped, on a white 1200 x 630 canvas."""
    if Image is None:
        if not out.exists():
            warn(f"Pillow not installed: {out.relative_to(ROOT)} was not created.")
        return
    if out.exists() and out.stat().st_mtime >= figure.stat().st_mtime:
        return
    canvas_w, canvas_h, margin = 1200, 630, 40
    with Image.open(figure) as im:
        im = im.convert("RGBA")
        scale = min((canvas_w - 2 * margin) / im.width, (canvas_h - 2 * margin) / im.height)
        size = (max(1, round(im.width * scale)), max(1, round(im.height * scale)))
        im = im.resize(size, Image.LANCZOS)
        canvas = Image.new("RGB", (canvas_w, canvas_h), "white")
        canvas.paste(im, ((canvas_w - size[0]) // 2, (canvas_h - size[1]) // 2), im)
        canvas.save(out, optimize=True)


# --------------------------------------------------------------------------- citation text

def journal_line(p: dict) -> str:
    bits = [f"<i>{esc(p['journal'])}</i>", f"vol. {esc(p['volume'])}"]
    if p.get("issue"):
        bits.append(f"iss. {esc(p['issue'])}")
    bits.append(f"art. {esc(p['article_number'])}")
    bits.append(str(p["year"]))
    line = ", ".join(bits)
    if p.get("date_note"):
        line += f" ({esc(p['date_note'])})"
    return line


def reference(p: dict) -> str:
    """One formatted reference, as HTML."""
    names = [f"{a['family']}, {initials(a['given'])}" for a in p["author"]]
    if len(names) == 1:
        authors = names[0]
    else:
        authors = ", ".join(names[:-1]) + ", & " + names[-1]
    vol = esc(p["volume"])
    if p.get("issue"):
        vol += f"({esc(p['issue'])})"
    doi_url = f"https://doi.org/{p['doi']}"
    return (f"{esc(authors)} ({p['year']}). {esc(p['title'])}. "
            f"<i>{esc(p['journal'])}</i>, <i>{vol}</i>, {esc(p['article_number'])}. "
            f"<a href=\"{esc(doi_url)}\">{esc(doi_url)}</a>")


def bibtex(p: dict) -> str:
    authors = " and ".join(f"{a['family']}, {a['given']}" for a in p["author"])
    fields = [
        ("author", authors),
        ("title", "{" + p["title"] + "}"),
        ("journal", p["journal"].replace("&", r"\&")),
        ("year", str(p["year"])),
        ("volume", p["volume"]),
    ]
    if p.get("issue"):
        fields.append(("number", p["issue"]))
    fields += [
        ("pages", p["article_number"]),
        ("doi", p["doi"]),
        ("url", f"https://doi.org/{p['doi']}"),
    ]
    body = ",\n".join(f"  {k:<8}= {{{v}}}" for k, v in fields)
    return f"@article{{{p['bibkey']},\n{body}\n}}"


# --------------------------------------------------------------------------- paper page

def page_title(p: dict, suffix: str) -> str:
    title = p["title"] if len(p["title"]) + len(suffix) <= 65 else p["short_title"]
    full = title + suffix
    if len(full) > 67:
        warn(f"{p['slug']}: <title> is {len(full)} characters; shorten short_title.")
    return full


def build_paper(p: dict, site: dict, by_slug: dict, tpl: Template) -> str:
    base = site["base_url"]
    folder = OUT / p["slug"]
    url = f"{base}/publications/{p['slug']}/"
    doi_url = f"https://doi.org/{p['doi']}"
    pdf_path = folder / p["pdf"]
    has_pdf = pdf_path.exists()
    pdf_url = url + p["pdf"]
    if not has_pdf:
        warn(f"{p['slug']}: PDF missing ({pdf_path.relative_to(ROOT)}). "
             "Page links to the publisher only and has no citation_pdf_url.")
    elif pdf_path.stat().st_size > 5 * 1024 * 1024:
        warn(f"{p['slug']}: PDF is {pdf_path.stat().st_size / 1048576:.1f} MB; "
             "Google Scholar's guideline is 5 MB per file.")

    fig = p.get("figure")
    fig_path = folder / fig["file"] if fig else None
    has_fig = bool(fig_path and fig_path.exists())
    if fig and not has_fig:
        warn(f"{p['slug']}: figure missing ({fig_path.relative_to(ROOT)}).")
    og_image_url = base + site["index_image"]
    if has_fig:
        make_og_image(fig_path, folder / "og-image.png")
        if (folder / "og-image.png").exists():
            og_image_url = url + "og-image.png"

    title = page_title(p, f" | {site['author_short']}")
    if len(p["description"]) >= 160:
        warn(f"{p['slug']}: description is {len(p['description'])} characters (limit 159).")
    n_words = len(p["summary"].split())
    if not 150 <= n_words <= 300:
        warn(f"{p['slug']}: summary is {n_words} words (target 150 to 300).")
    if not p.get("summary_approved"):
        warn(f"{p['slug']}: summary is still a DRAFT (summary_approved = false).")

    # ---- head: Google Scholar (Highwire Press) tags
    meta = [("citation_title", p["title"])]
    meta += [("citation_author", f"{a['family']}, {a['given']}") for a in p["author"]]
    meta.append(("citation_publication_date",
                 p.get("citation_date") or p["date_published"].replace("-", "/")))
    if p.get("online_date"):
        meta.append(("citation_online_date", p["online_date"].replace("-", "/")))
    meta.append(("citation_journal_title", p.get("journal_meta", p["journal"])))
    meta += [("citation_issn", issn) for issn in p.get("issn", [])]
    meta.append(("citation_volume", p["volume"]))
    if p.get("issue"):
        meta.append(("citation_issue", p["issue"]))
    meta.append(("citation_firstpage", p["article_number"]))
    meta.append(("citation_doi", p["doi"]))
    if has_pdf:
        meta.append(("citation_pdf_url", pdf_url))
    meta.append(("citation_abstract_html_url", url))
    scholar_tags = "\n".join(f'<meta name="{k}" content="{esc(v)}">' for k, v in meta)

    # ---- head: JSON-LD
    authors_ld = []
    for a in p["author"]:
        person = {"@type": "Person", "name": full_name(a),
                  "givenName": a["given"], "familyName": a["family"]}
        same = [a["orcid"]] if a.get("orcid") else []
        if a.get("is_site_owner"):
            same.append(base + "/")
            person["url"] = base + "/"
        if same:
            person["sameAs"] = same
        authors_ld.append(person)
    periodical = {"@type": "Periodical", "name": p["journal"], "publisher": p["publisher"]}
    if p.get("issn"):
        periodical["issn"] = p["issn"]
    part_of = {"@type": "PublicationVolume", "volumeNumber": p["volume"], "isPartOf": periodical}
    if p.get("issue"):
        part_of = {"@type": "PublicationIssue", "issueNumber": p["issue"], "isPartOf": part_of}
    ld = {
        "@context": "https://schema.org",
        "@type": "ScholarlyArticle",
        "@id": url + "#article",
        "headline": p["title"],
        "name": p["title"],
        "author": authors_ld,
        "datePublished": p["date_published"],
        "isPartOf": part_of,
        "pagination": p["article_number"],
        "identifier": doi_url,
        "sameAs": doi_url,
        "license": p["license_url"],
        "isAccessibleForFree": True,
        "inLanguage": "en",
        "abstract": p["abstract"],
        "keywords": p["keywords"],
        "url": url,
        "mainEntityOfPage": url,
        "image": og_image_url,
    }
    if has_pdf:
        ld["encoding"] = {"@type": "MediaObject", "contentUrl": pdf_url,
                          "encodingFormat": "application/pdf"}

    # ---- body pieces
    author_bits = []
    for a in p["author"]:
        name = esc(full_name(a))
        author_bits.append(f'<a href="/">{name}</a>' if a.get("is_site_owner") else name)
    buttons = []
    if has_pdf:
        buttons.append(f'<a class="btn primary" href="{esc(p["pdf"])}">Read the paper (PDF)</a>')
        buttons.append(f'<a class="btn" href="{esc(doi_url)}">Publisher version (DOI)</a>')
    else:
        buttons.append(f'<a class="btn primary" href="{esc(doi_url)}">Publisher version (DOI)</a>')
    buttons.append('<a class="btn" href="#cite">Cite</a>')

    draft_note = ""
    if not p.get("summary_approved"):
        draft_note = ('      <p class="draft-note">Draft summary, not yet reviewed by the author.</p>\n')

    figure_html = ""
    if has_fig:
        size = image_size(fig_path)
        dims = f' width="{size[0]}" height="{size[1]}"' if size else ""
        figure_html = (
            '    <section class="card">\n'
            '      <figure>\n'
            f'        <a href="{esc(fig["file"])}"><img src="{esc(fig["file"])}" alt="{esc(fig["alt"])}"{dims} loading="lazy"></a>\n'
            f'        <figcaption><b>Figure {fig["number"]}.</b> {esc(fig["caption"])}\n'
            f'          <span class="credit">{esc(fig["credit"])}</span></figcaption>\n'
            '      </figure>\n'
            '    </section>\n')

    related = []
    for slug in p.get("related", []):
        other = by_slug.get(slug)
        if other is None:
            warn(f"{p['slug']}: related slug '{slug}' not found.")
            continue
        related.append(f'        <li><a href="/publications/{esc(slug)}/">{esc(other["title"])}</a> '
                       f'({esc(other["journal"])}, {other["year"]})</li>')
    for link in p.get("links", []):
        related.append(f'        <li><a href="{esc(link["url"])}">{esc(link["label"])}</a></li>')
    related.append('        <li><a href="/publications/">All publications</a></li>')

    licence = (f'This article is open access under the '
               f'<a rel="license" href="{esc(p["license_url"])}">{esc(p["license_name"])}</a> licence.')
    if p.get("license_note"):
        licence += " " + esc(p["license_note"])
    if p.get("copyright"):
        licence += " " + esc(p["copyright"])

    return tpl.substitute(
        title=esc(title),
        description=esc(p["description"]),
        url=esc(url),
        scholar_tags=scholar_tags,
        og_title=esc(p["title"]),
        og_image=esc(og_image_url),
        og_image_alt=esc(fig["alt"]) if has_fig else esc(p["title"]),
        date_published=esc(p["date_published"]),
        json_ld=json_ld(ld),
        h1=esc(p["title"]),
        authors=", ".join(author_bits),
        journal_line=journal_line(p),
        published_line=f"Published {long_date(p['date_published'])}",
        doi=esc(p["doi"]),
        doi_url=esc(doi_url),
        buttons="\n        ".join(buttons),
        abstract=paragraphs(p["abstract"]),
        draft_note=draft_note,
        summary=paragraphs(p["summary"]),
        key_points="\n".join(f"        <li>{esc(k)}</li>" for k in p["key_points"]),
        figure=figure_html,
        reference=reference(p),
        bibtex=esc(bibtex(p)),
        related="\n".join(related),
        licence=licence,
    )


# --------------------------------------------------------------------------- index page

def build_index(papers: list, site: dict, tpl: Template) -> str:
    base = site["base_url"]
    url = f"{base}/publications/"
    items, ld_items = [], []
    for i, p in enumerate(papers, 1):
        purl = f"/publications/{p['slug']}/"
        names = [full_name(a) for a in p["author"]]
        links = []
        if (OUT / p["slug"] / p["pdf"]).exists():
            links.append(f'<a href="{esc(purl + p["pdf"])}">PDF</a>')
        links.append(f'<a href="https://doi.org/{esc(p["doi"])}">DOI: {esc(p["doi"])}</a>')
        items.append(
            '      <li class="card pub">\n'
            f'        <h2><a href="{esc(purl)}">{esc(p["title"])}</a></h2>\n'
            f'        <p class="authors">{esc(", ".join(names))}</p>\n'
            f'        <p class="journal">{journal_line(p)}</p>\n'
            f'        <p>{esc(p["blurb"])}</p>\n'
            f'        <p class="links">{" &middot; ".join(links)}</p>\n'
            '      </li>')
        ld_items.append({
            "@type": "ListItem", "position": i,
            "item": {"@type": "ScholarlyArticle", "name": p["title"],
                     "url": base + purl, "datePublished": p["date_published"],
                     "sameAs": f"https://doi.org/{p['doi']}"}})
    ld = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "@id": url,
        "url": url,
        "name": "Publications by Dan Ames",
        "description": site["index_description"],
        "inLanguage": "en",
        "about": {"@type": "Person", "name": site["author_name"],
                  "alternateName": site["author_short"], "url": base + "/",
                  "sameAs": [site["author_orcid"], site["scholar_url"], site["researchgate_url"]]},
        "mainEntity": {"@type": "ItemList", "numberOfItems": len(papers),
                       "itemListElement": ld_items},
    }
    if len(site["index_description"]) >= 160:
        warn(f"index: description is {len(site['index_description'])} characters (limit 159).")
    return tpl.substitute(
        title=esc(site["index_title"]),
        description=esc(site["index_description"]),
        url=esc(url),
        og_image=esc(base + site["index_image"]),
        json_ld=json_ld(ld),
        intro=esc(" ".join(site["index_intro"].split())),
        items="\n".join(items),
        scholar_url=esc(site["scholar_url"]),
        orcid_url=esc(site["author_orcid"]),
        researchgate_url=esc(site["researchgate_url"]),
    )


# --------------------------------------------------------------------------- sitemap

def build_sitemap(entries: list) -> str:
    rows = ['<?xml version="1.0" encoding="UTF-8"?>',
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for url, lastmod in entries:
        rows += ["  <url>", f"    <loc>{esc(url)}</loc>", f"    <lastmod>{lastmod}</lastmod>", "  </url>"]
    rows.append("</urlset>")
    return "\n".join(rows) + "\n"


def old_lastmods(path: Path) -> dict:
    if not path.exists():
        return {}
    text = path.read_text(encoding="utf-8")
    return dict(re.findall(r"<loc>([^<]+)</loc>\s*<lastmod>([^<]+)</lastmod>", text))


# --------------------------------------------------------------------------- main

def main() -> int:
    data = tomllib.loads((HERE / "papers.toml").read_text(encoding="utf-8"))
    site = data["site"]
    papers = sorted(data["paper"], key=lambda p: p["date_published"], reverse=True)
    by_slug = {p["slug"]: p for p in papers}
    if len(by_slug) != len(papers):
        sys.exit("Duplicate slug in papers.toml")
    paper_tpl = Template((HERE / "paper.template.html").read_text(encoding="utf-8"))
    index_tpl = Template((HERE / "index.template.html").read_text(encoding="utf-8"))
    base = site["base_url"]
    previous = old_lastmods(ROOT / "sitemap.xml")

    def lastmod(url: str, changed: bool) -> str:
        return TODAY if changed or url not in previous else previous[url]

    write_if_changed(OUT / "style.css", (HERE / "style.css").read_text(encoding="utf-8"))

    paper_entries = []
    for p in papers:
        changed = write_if_changed(OUT / p["slug"] / "index.html",
                                   build_paper(p, site, by_slug, paper_tpl))
        url = f"{base}/publications/{p['slug']}/"
        paper_entries.append((url, lastmod(url, changed)))
        print(f"{'wrote    ' if changed else 'unchanged'} publications/{p['slug']}/index.html")

    changed = write_if_changed(OUT / "index.html", build_index(papers, site, index_tpl))
    index_url = f"{base}/publications/"
    print(f"{'wrote    ' if changed else 'unchanged'} publications/index.html")

    extra = [(e["url"], e["lastmod"]) for e in data.get("sitemap_extra", [])]
    home = [e for e in extra if e[0] == base + "/"]
    rest = [e for e in extra if e[0] != base + "/"]
    entries = home + [(index_url, lastmod(index_url, changed))] + paper_entries + rest
    changed = write_if_changed(ROOT / "sitemap.xml", build_sitemap(entries))
    print(f"{'wrote    ' if changed else 'unchanged'} sitemap.xml")

    if warnings:
        print("\nWarnings:")
        for w in warnings:
            print("  - " + w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
