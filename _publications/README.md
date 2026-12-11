# Publications pages for danames.com

Everything under `/publications/` on the site, plus `/sitemap.xml`, is generated from the
files in this folder. Jekyll (GitHub Pages) skips folders whose names start with an
underscore, so nothing in `_publications/` is published.

| File | What it is |
|---|---|
| `papers.toml` | All paper metadata and text: one `[[paper]]` entry per paper |
| `paper.template.html` | Layout of a paper page |
| `index.template.html` | Layout of the publications index |
| `style.css` | Stylesheet, copied to `publications/style.css` |
| `build.py` | Generates the pages and the sitemap |

## Rebuild

    python3 _publications/build.py

Needs Python 3.11 or newer. Pillow (`pip install pillow`) is optional; it is used for the
1200 x 630 social preview images and for figure dimensions. The script prints a warning for
anything that needs attention (missing PDF, draft summary, long title or description, PDF
over 5 MB). Commit the generated files: GitHub Pages serves them as they are.

Do not edit `publications/**/index.html`, `publications/style.css` or `sitemap.xml` by hand.
The next build overwrites them.

## Preview locally

    python3 -m http.server 8000

Run it from the repository root, then open <http://localhost:8000/publications/>.

## Add a paper

1. Pick a slug (lower case, hyphens). It becomes the URL and is permanent once published.
2. Make the folder `publications/<slug>/` and put two files in it:
   - the publisher's final PDF, unmodified, named `ames-<year>-<slug>.pdf`
     (first author's family name and year). Google Scholar requires the PDF to sit in the
     same folder as its page and prefers files under 5 MB.
   - one figure from the paper, for example `figure-1.png` or `figure-1.jpg`, about
     1600 px wide. Check the licence first: CC BY allows cropping and resizing; for
     CC BY-NC-ND use the figure exactly as published.
3. Copy an existing `[[paper]]` block in `papers.toml` and fill it in. Take the title,
   authors (in published order), dates and abstract from Crossref
   (`https://api.crossref.org/works/<DOI>`) or the paper itself. Do not type them from
   memory. The abstract must be the published abstract, word for word.
4. Write the `summary` (150 to 300 words, plain language, not a copy of the abstract),
   the `key_points`, the `description` (under 160 characters) and the one-sentence `blurb`
   for the index page. Leave `summary_approved = false` until the text has been reviewed;
   the page shows a "Draft summary" note while it is false.
5. List related papers by slug in `related`, on both the new paper and the older ones.
6. Run `python3 _publications/build.py`, preview, and commit.

The build sorts papers newest first by `date_published` and adds the new page to the
index and the sitemap.

## Notes on particular fields

- `short_title` is used in the browser `<title>` when the full title plus " | Dan Ames"
  would pass about 65 characters.
- `year` is the year printed in the reference, the BibTeX and the journal line.
  `date_published` is the actual publication date (used for sorting and structured data).
  They differ when a journal dates the volume in the year after the article came out
  online. In that case also set `citation_date`, `online_date` and `date_note`; see the
  *Environmental Modelling & Software* entry.
- `journal_meta` overrides the journal name in the Google Scholar tag only, to match the
  publisher's own metadata.
- `[[paper.author]]` entries must be in published order. Mark Dan with
  `is_site_owner = true` so his name links to the home page.
- `links` (optional): a list of `{ label = "...", url = "..." }` shown under "Related".
  Only link data, code or talks that the paper itself names.
- `[[sitemap_extra]]` at the top of `papers.toml` holds pages that are not generated here
  (the home page and the presentations page). Update their `lastmod` by hand.
