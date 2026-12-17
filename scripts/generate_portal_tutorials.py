#!/usr/bin/env python3
"""scripts/generate_portal_tutorials.py — the portal pages for the tutorials.

Reasoning:
- The tutorials are written once, as Markdown, and built by scripts/generate_tutorials.py into
  docs/tutorials/*.md with every output produced by running the code. The portal shows the same pages,
  so they are generated from those files here and never edited by hand: `portal/tutorials.html` (the
  index) and one `portal/tutorial-<name>.html` per tutorial, in the look of the existing guide pages.
- Plain files at the portal's top level, because the SEO checks (scripts/sync_portal_seo.py) and the
  tests glob `portal/*.html`. Every page gets the all-pages link block and a sitemap entry from that script.
- No pandoc and no Markdown library: the tutorial pages use a small, fixed subset of Markdown, converted
  here in pure Python so the check runs anywhere the tests run. The converter REFUSES anything it does not
  know (a table, raw HTML, a nested list, and an image in a domain tutorial), so a new construct in a
  tutorial fails the build instead of reaching the portal as broken markup.
- The nine Claude Code pages (docs/tutorials/src/plugin-*.md) are built the same way, as
  `tutorial-plugin-*.html`, and are the only pages allowed images: a screenshot line `![alt](img/<name>.png)`
  becomes a <figure> with the file's own width and height (read from its PNG header, so the page does not
  jump while it loads), and the file is copied from docs/tutorials/img to portal/tutorial-img/ by this
  script, which also checks that the copies are byte-identical and that no copy is left over.
- Everything is HTML-escaped; the only markup in a page is what this script writes. Relative links
  between tutorials become links between portal pages, links into docs/ become GitHub links, and links to
  www.pyvar.com become relative links.

Usage (repo root, standard library only):
    python scripts/generate_portal_tutorials.py            # write the pages, the links block and the sitemap
    python scripts/generate_portal_tutorials.py --check    # fail if a page or the sitemap would change
"""

from __future__ import annotations

import argparse
import html
import re
import shutil
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import sync_portal_seo as seo  # noqa: E402

PORTAL = ROOT / "portal"
DOCS = ROOT / "docs" / "tutorials"
IMG_SRC = DOCS / "img"
IMG_DIR = PORTAL / "tutorial-img"
GITHUB = "https://github.com/fibtecltd/pyvar"
SITE = "https://www.pyvar.com/"
FREE_DAILY = 20  # config.py rate_limit_free_daily; tests/test_portal_tutorials.py pins it

DOMAIN_LABEL = {
    "market-risk": "Market risk",
    "credit-risk": "Credit risk",
    "liquidity": "Liquidity risk",
    "operational": "Operational risk",
    "portfolio": "Portfolio analytics",
    "regulatory": "Regulatory",
    "derivatives": "Derivatives",
    "alm": "ALM",
}
DOMAIN_PAGE = {
    "market-risk": "domain-market-risk.html",
    "credit-risk": "domain-credit-risk.html",
    "liquidity": "domain-liquidity-risk.html",
    "operational": "domain-operational-risk.html",
    "portfolio": "domain-portfolio-analytics.html",
    "regulatory": "domain-regulatory.html",
    "derivatives": "domain-derivatives.html",
    "alm": "domain-alm.html",
}

H2 = '<h2 class="h2" style="margin:48px 0 18px;font-size:clamp(22px,2.4vw,30px)">'
H3 = '<h3 class="h3" style="margin:32px 0 14px;font-size:clamp(18px,2vw,22px)">'
H4 = (
    '<h4 style="font-family:var(--mono);font-size:12px;letter-spacing:.08em;text-transform:uppercase;'
    'color:var(--green);margin:28px 0 10px">'
)
LINK_STYLE = (
    "color:var(--green)"  # the global `a` rule inherits its colour, so links are styled where used
)
P = '<p class="body-md" style="margin:16px 0">'
UL = '<ul class="body-md" style="margin:16px 0 16px 22px;line-height:1.7">'
OL = '<ol class="body-md" style="margin:16px 0 16px 22px;line-height:1.7">'
LI = '<li style="margin:6px 0">'
QUOTE = (
    '<blockquote class="body-md" style="margin:16px 0;padding:12px 18px;border-left:3px solid var(--green);'
    'background:var(--bg2);color:var(--text2)">'
)
PRE = '<pre class="code-block" style="margin:20px 0">'
PRE_OUT = '<pre class="code-block" style="margin:-8px 0 20px;border-left:3px solid var(--green)">'
CODE = (
    '<code style="font-family:var(--mono);color:var(--amber);background:var(--bg3);'
    'padding:2px 6px;border-radius:3px;font-size:0.9em">'
)

FENCE = re.compile(r"^```([A-Za-z0-9_+-]*)\s*$")
IMAGE = re.compile(r"^!\[(.*)\]\(img/([A-Za-z0-9._-]+\.png)\)$")


class Unsupported(ValueError):
    """A Markdown construct the converter does not handle."""


# ── Inline text ──────────────────────────────────────────────────────────────


def link_target(target: str, stems: set[str]) -> tuple[str, bool]:
    """(href, is_external) for a Markdown link target."""
    if match := re.fullmatch(r"([A-Za-z0-9_-]+)\.md", target):
        if match.group(1) not in stems:
            raise Unsupported(f"link to a tutorial that does not exist: {target}")
        return f"tutorial-{match.group(1)}.html", False
    if match := re.fullmatch(r"\.\./([A-Za-z0-9_./-]+\.md)", target):
        return f"{GITHUB}/blob/master/docs/{match.group(1)}", True
    if target.startswith(SITE):
        rest = target[len(SITE) :]
        return (rest or "/"), False
    if target.startswith("https://"):
        return target, True
    raise Unsupported(f"link target not understood: {target}")


def inline(text: str, stems: set[str]) -> str:
    """Code spans, links, bold and italics of one run of text, escaped."""
    spans: list[str] = []

    def keep(match: re.Match[str]) -> str:
        spans.append(f"{CODE}{html.escape(match.group(1), quote=False)}</code>")
        return f"\x00{len(spans) - 1}\x00"

    text = re.sub(r"`([^`\n]+)`", keep, text)
    text = html.escape(text, quote=False)

    def make_link(match: re.Match[str]) -> str:
        href, external = link_target(html.unescape(match.group(2)), stems)
        attrs = ' target="_blank" rel="noopener"' if external else ""
        return f'<a href="{html.escape(href)}"{attrs} style="{LINK_STYLE}">{match.group(1)}</a>'

    text = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", make_link, text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*(?![\s*])(.+?)(?<![\s*])\*(?![\w*])", r"<em>\1</em>", text)
    return re.sub(r"\x00(\d+)\x00", lambda m: spans[int(m.group(1))], text)


def png_size(path: Path) -> tuple[int, int]:
    """(width, height) from the PNG's own header: no imaging library needed."""
    head = path.read_bytes()[:24]
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise Unsupported(f"not a PNG: {path.name}")
    return int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")


def figure(alt: str, name: str) -> str:
    source = IMG_SRC / name
    if not source.is_file():
        raise Unsupported(f"image that does not exist: docs/tutorials/img/{name}")
    if not alt.strip():
        raise Unsupported(f"image with no alt text: {name}")
    width, height = png_size(source)
    return (
        '<figure style="margin:24px 0">'
        f'<img src="tutorial-img/{name}" alt="{html.escape(alt)}" width="{width}" height="{height}" '
        'loading="lazy" style="display:block;max-width:100%;height:auto;background:#fff;'
        'border:1px solid var(--border);border-radius:var(--radius)"/></figure>'
    )


# ── Blocks ───────────────────────────────────────────────────────────────────


def convert(markdown: str, stems: set[str], images: bool = False) -> tuple[str, str]:
    """(the page's H1 text, the HTML of the rest of the document). `images` allows screenshot lines."""
    lines = markdown.split("\n")
    out: list[str] = []
    title = ""
    previous_fence = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip() or line.startswith("<!--"):
            i += 1
            continue
        if fence := FENCE.match(line):
            lang = fence.group(1)
            body: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                body.append(lines[i])
                i += 1
            if i >= len(lines):
                raise Unsupported("a code block is never closed")
            i += 1
            pre = PRE_OUT if lang == "text" and previous_fence == "python" else PRE
            out.append(f"{pre}{html.escape(chr(10).join(body), quote=False)}</pre>")
            previous_fence = lang
            continue
        previous_fence = ""
        if heading := re.match(r"^(#{1,4}) (.+)$", line):
            level, text = len(heading.group(1)), heading.group(2).strip()
            if level == 1:
                if title:
                    raise Unsupported("two level-1 headings")
                title = html.unescape(re.sub(r"<[^>]+>", "", inline(text, stems)))
            else:
                tag = {2: H2, 3: H3, 4: H4}[level]
                out.append(f"{tag}{inline(text, stems)}</h{level}>")
            i += 1
            continue
        if line.startswith("> "):
            quoted: list[str] = []
            while i < len(lines) and lines[i].startswith("> "):
                quoted.append(lines[i][2:])
                i += 1
            out.append(f"{QUOTE}{inline(' '.join(quoted), stems)}</blockquote>")
            continue
        if re.match(r"^(- |\d+\. )", line):
            ordered = bool(re.match(r"^\d+\. ", line))
            marker = re.compile(r"^\d+\. " if ordered else r"^- ")
            items: list[str] = []
            while i < len(lines) and marker.match(lines[i]):
                parts = [marker.sub("", lines[i])]
                i += 1
                while i < len(lines) and lines[i].startswith("  ") and lines[i].strip():
                    if re.match(r"^\s+(- |\d+\. )", lines[i]):
                        raise Unsupported(f"nested list: {lines[i].strip()[:40]}")
                    parts.append(lines[i].strip())
                    i += 1
                items.append(f"{LI}{inline(' '.join(parts), stems)}</li>")
            tag, close = (OL, "</ol>") if ordered else (UL, "</ul>")
            out.append(tag + "".join(items) + close)
            continue
        if line.startswith("|"):
            raise Unsupported("a table")
        if line.startswith("!["):
            shot = IMAGE.match(line) if images else None
            if not shot:
                raise Unsupported("an image")
            out.append(figure(shot.group(1), shot.group(2)))
            i += 1
            continue
        if line.startswith("<") or line.startswith("    "):
            raise Unsupported(f"raw HTML or indented code: {line[:40]!r}")
        paragraph = [line]
        i += 1
        while (
            i < len(lines)
            and lines[i].strip()
            and not FENCE.match(lines[i])
            and not re.match(r"^(#{1,4} |> |- |\d+\. |\||<)", lines[i])
        ):
            paragraph.append(lines[i])
            i += 1
        out.append(f"{P}{inline(' '.join(paragraph), stems)}</p>")
    if not title:
        raise Unsupported("no level-1 heading")
    return title, "\n".join(out)


# ── Pages ────────────────────────────────────────────────────────────────────


def front_matter(text: str) -> dict[str, str]:
    match = re.match(r"\A---\n(.*?)\n---\n", text, re.DOTALL)
    if not match:
        raise Unsupported("no front matter")
    return {
        k.strip(): v.strip()
        for k, _, v in (ln.partition(":") for ln in match.group(1).splitlines())
    }


def _read(plugin_pages: bool) -> list[dict[str, Any]]:
    rows = []
    for src in sorted((DOCS / "src").glob("*.md")):
        if src.name.startswith("plugin-") != plugin_pages:
            continue
        meta = front_matter(src.read_text(encoding="utf-8"))
        rows.append(
            {**meta, "stem": src.stem, "page": (DOCS / src.name).read_text(encoding="utf-8")}
        )
    order = list(DOMAIN_LABEL)
    rows.sort(key=lambda r: (order.index(r["domain"]), r["stem"]))
    return rows


def read_tutorials() -> list[dict[str, Any]]:
    """The sixteen domain tutorials."""
    return _read(False)


def read_plugin_pages() -> list[dict[str, Any]]:
    """The nine Claude Code plugin pages (kind: plugin in their front matter)."""
    return _read(True)


def page_name(stem: str) -> str:
    return f"tutorial-{stem}.html"


def head(title: str, description: str, name: str, extra_style: str = "") -> str:
    full_title = f"{title} — pyvar.com · Fibtec"
    og_title = f"{title} — pyvar.com"
    url = seo.url_of(name)
    d = html.escape(description)
    style = f"<style>\n{extra_style}</style>\n" if extra_style else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/><meta name="viewport" content="width=device-width,initial-scale=1.0"/>
<link rel="icon" type="image/svg+xml" href="favicon.svg"/>
<link rel="icon" type="image/png" sizes="32x32" href="favicon-32.png"/>
<link rel="icon" type="image/png" sizes="16x16" href="favicon-16.png"/>
<link rel="apple-touch-icon" href="apple-touch-icon.png"/>
<link rel="canonical" href="{url}"/>
<title>{html.escape(full_title)}</title>
<meta name="description" content="{d}"/>
<meta property="og:type" content="article"/>
<meta property="og:site_name" content="pyvar.com"/>
<meta property="og:title" content="{html.escape(og_title)}"/>
<meta property="og:description" content="{d}"/>
<meta property="og:url" content="{url}"/>
<meta property="og:image" content="https://www.pyvar.com/og-image.png"/>
<meta property="og:image:type" content="image/png"/>
<meta property="og:image:width" content="2400"/>
<meta property="og:image:height" content="1260"/>
<meta property="og:image:alt" content="pyvar.com: a dot-matrix VaR bell curve with the pyvar.com wordmark"/>
<meta name="twitter:card" content="summary"/>
<meta name="twitter:title" content="{html.escape(og_title)}"/>
<meta name="twitter:description" content="{d}"/>
<meta name="twitter:image" content="https://www.pyvar.com/apple-touch-icon.png"/>
<link rel="stylesheet" href="pyvar.css"/>
{style}</head>
<body>
<script src="pyvar.js"></script>
<script>document.write(buildNav('guides'))</script>
<main>
"""


FOOT = """
</main>
<script>document.write(buildFooter())</script>
<script>
initReveal(); initNav();
</script>
</body>
</html>
"""

CRUMB = (
    '<div class="reveal" style="font-family:var(--mono);font-size:11px;color:var(--dim)">'
    '<a href="/" style="color:var(--dim);text-decoration:none">Fibtec</a> · '
    '<a href="/" style="color:var(--dim);text-decoration:none">pyvar.com</a> · '
    '<a href="guides.html" style="color:var(--dim);text-decoration:none">Guides</a> · '
)


def render_page(row: dict[str, Any], rows: list[dict[str, Any]]) -> str:
    """`rows` is every page on the portal, tutorials and plugin pages, so links between them resolve."""
    stems = {r["stem"] for r in rows}
    is_plugin = row.get("kind") == "plugin"
    title, body = convert(row["page"], stems, images=is_plugin)
    domain = row["domain"]
    siblings = [r for r in rows if r["domain"] == domain and r["stem"] != row["stem"]]
    more = "".join(
        f'<a href="{page_name(r["stem"])}" class="btn-ghost">{html.escape(r["short"])} →</a>'
        for r in siblings
    )
    if is_plugin:
        facts = (
            f"Claude Code plugin: {row['plugin']}",
            f"Level: {row['level']}",
            f"{row['minutes']} minutes",
            f"{row['calls']} calls, and it works with no API key",
        )
    else:
        facts = (
            f"Level: {row['level']}",
            f"{row['minutes']} minutes",
            f"{row['calls']} API calls (a free key allows {FREE_DAILY} a day)",
        )
    pills = " · ".join(html.escape(x) for x in facts)
    kind = "Claude Code tutorial" if is_plugin else "tutorial"
    source = f"{GITHUB}/blob/master/docs/tutorials/src/{row['stem']}.md"
    page = f"""{head(title, row["summary"], page_name(row["stem"]))}
<section class="page-hero">
  <div class="hero-scanlines"></div>
  <div class="hero-grid-lines"></div>
  <div class="container" style="position:relative;z-index:1">
    {CRUMB}<a href="tutorials.html" style="color:var(--dim);text-decoration:none">Tutorials</a></div>
    <div style="margin-top:16px;max-width:820px">
      <div style="font-family:var(--mono);font-size:10px;letter-spacing:.16em;text-transform:uppercase;color:var(--green);margin-bottom:16px"><a href="{DOMAIN_PAGE[domain]}" style="color:inherit;text-decoration:none">{html.escape(DOMAIN_LABEL[domain])}</a> · {kind}</div>
      <h1 class="h1 reveal d1" style="font-size:clamp(28px,4vw,44px)">{html.escape(title)}</h1>
      <p class="body-lg reveal d2" style="margin:24px 0 0">{html.escape(row["summary"])}</p>
      <div class="reveal d2" style="margin-top:20px;font-family:var(--mono);font-size:11px;color:var(--dim)">{pills}</div>
    </div>
  </div>
</section>

<section class="section">
  <div class="container">
    <div class="reveal" style="max-width:760px;margin:0 auto">
{body}
    </div>
  </div>
</section>

<section class="section-dark" style="padding:56px 0;text-align:center">
  <div class="container">
    <div class="label reveal" style="justify-content:center">Keep going</div>
    <h2 class="h2 reveal" style="margin-bottom:28px">More <em>tutorials</em></h2>
    <div style="display:flex;gap:12px;justify-content:center;flex-wrap:wrap" class="reveal">
      {more}
      <a href="tutorials.html" class="btn-ghost">All tutorials →</a>
      <a href="guides.html" class="btn-ghost">Guides →</a>
      <a href="{source}" target="_blank" rel="noopener" class="btn-green">Source on GitHub ↗</a>
    </div>
  </div>
</section>
{FOOT}"""
    return seo.with_block(page)


INDEX_STYLE = """.guide-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:1px;background:var(--border);border:1px solid var(--border);border-radius:var(--radius);overflow:hidden}
.guide-card{background:var(--bg2);padding:28px 26px;transition:background .15s;display:flex;flex-direction:column;height:100%}
.guide-card:hover{background:var(--bg3)}
.guide-eyebrow{font-family:var(--mono);font-size:10px;letter-spacing:.12em;text-transform:uppercase;color:var(--green);margin-bottom:10px}
.guide-title{font-family:var(--sans);font-size:19px;font-weight:600;color:var(--text);margin-bottom:10px;line-height:1.3}
.guide-desc{font-size:13px;font-weight:300;color:var(--text2);line-height:1.6;flex:1}
.guide-cta{margin-top:16px;font-family:var(--mono);font-size:11px;color:var(--blue)}
@media(max-width:768px){.guide-grid{grid-template-columns:1fr}}
"""


def _count_word(n: int) -> str:
    words = "zero one two three four five six seven eight nine ten eleven twelve".split()
    return words[n].capitalize() if n < len(words) else str(n)


def _cards(rows: list[dict[str, Any]], cta: str) -> str:
    cards = []
    for r in rows:
        cards.append(f"""      <a href="{page_name(r["stem"])}" class="guide-card">
        <div class="guide-eyebrow">{html.escape(DOMAIN_LABEL[r["domain"]])} · {html.escape(r["level"])} · {html.escape(r["minutes"])} min</div>
        <div class="guide-title">{html.escape(r["title"])}</div>
        <div class="guide-desc">{html.escape(r["summary"])}</div>
        <div class="guide-cta">{html.escape(r["calls"])} {cta} →</div>
      </a>""")
    return chr(10).join(cards)


def render_index(rows: list[dict[str, Any]], plugin_rows: list[dict[str, Any]]) -> str:
    cards = _cards(rows, "API calls")
    plugin_cards = _cards(plugin_rows, "calls · no key needed")
    description = (
        f"{len(rows)} task-based pyvar tutorials across eight risk domains, each run for real: "
        "the same call over REST, the Python client, a notebook and Claude Code. "
        f"Plus {len(plugin_rows)} Claude Code walk-throughs with screenshots of a real install."
    )
    page = f"""{head("Tutorials", description, "tutorials.html", INDEX_STYLE)}
<section class="page-hero">
  <div class="hero-scanlines"></div>
  <div class="hero-grid-lines"></div>
  <div class="container" style="position:relative;z-index:1">
    {CRUMB}Tutorials</div>
    <div style="max-width:720px;margin-top:16px">
      <div style="font-family:var(--mono);font-size:10px;letter-spacing:.16em;text-transform:uppercase;color:var(--green);margin-bottom:16px">Documentation</div>
      <h1 class="h1 reveal d1">{len(rows)} tutorials, <em>eight domains.</em></h1>
      <p class="body-lg reveal d2" style="margin:24px 0 0">Each one takes a job a risk team actually does, chains the pyvar functions it needs, and ends in something you could hand to a colleague. Every output on these pages was produced by running the code on the page, on synthetic data, and a build fails if a sentence stops being true of the numbers.</p>
    </div>
  </div>
</section>

<section class="section">
  <div class="container">
    <div class="guide-grid reveal">
{cards}
    </div>
    <p class="body-md reveal" style="margin:32px 0 0;max-width:760px">Every tutorial runs on a free API key: the longest makes {max(int(r["calls"]) for r in rows)} calls and a free key allows {FREE_DAILY} a day. You will need Python 3.11 or later and <code style="font-family:var(--mono);color:var(--amber);background:var(--bg3);padding:2px 6px;border-radius:3px;font-size:0.9em">pip install pyvar-client</code>. The pages are built from <a href="{GITHUB}/tree/master/docs/tutorials" target="_blank" rel="noopener" style="{LINK_STYLE}">docs/tutorials</a> by <a href="{GITHUB}/blob/master/scripts/generate_tutorials.py" target="_blank" rel="noopener" style="{LINK_STYLE}">scripts/generate_tutorials.py</a>.</p>
  </div>
</section>

<section class="section" style="padding-top:0">
  <div class="container">
    <div class="label reveal">From Claude Code</div>
    <h2 class="h2 reveal">{_count_word(len(plugin_rows))} more, <em>for Claude Code.</em></h2>
    <p class="body-md reveal" style="margin:16px 0 28px;max-width:760px">The same kind of job, asked in plain English. Each page shows the request to type, the tool call Claude makes and the result it reads back, with screenshots of a real install, and each is checked the same way: the build sends the page's arguments to the real pyvar-mcp server and fails unless the answer equals the Python client's. They need no API key: the plugin runs 30 of the functions with none, a few calls a day.</p>
    <div class="guide-grid reveal">
{plugin_cards}
    </div>
    <p class="body-md reveal" style="margin:32px 0 0;max-width:760px">To try one, type <code style="font-family:var(--mono);color:var(--amber);background:var(--bg3);padding:2px 6px;border-radius:3px;font-size:0.9em">/plugin marketplace add fibtecltd/pyvar</code> and <code style="font-family:var(--mono);color:var(--amber);background:var(--bg3);padding:2px 6px;border-radius:3px;font-size:0.9em">/plugin install pyvar-mcp@pyvar-marketplace</code> into Claude Code. The <a href="guide-claude-plugins.html" style="{LINK_STYLE}">Claude Code plugins guide</a> covers the rest.</p>
  </div>
</section>

<section class="section-dark" style="padding:56px 0;text-align:center">
  <div class="container">
    <div class="label reveal" style="justify-content:center">Keep going</div>
    <h2 class="h2 reveal" style="margin-bottom:28px">The <em>official guides</em></h2>
    <div style="display:flex;gap:12px;justify-content:center;flex-wrap:wrap" class="reveal">
      <a href="guide-rest-api.html" class="btn-ghost">REST API guide →</a>
      <a href="guide-pyvar-client.html" class="btn-ghost">Python SDK guide →</a>
      <a href="guide-pyvar-jupyter.html" class="btn-ghost">Jupyter guide →</a>
      <a href="guide-claude-plugins.html" class="btn-ghost">Claude Code plugins guide →</a>
      <a href="{GITHUB}" target="_blank" rel="noopener" class="btn-green">GitHub ↗</a>
    </div>
  </div>
</section>
{FOOT}"""
    return seo.with_block(page)


def rendered() -> dict[str, str]:
    rows = read_tutorials()
    plugin_rows = read_plugin_pages()
    everything = rows + plugin_rows
    pages = {page_name(r["stem"]): render_page(r, everything) for r in everything}
    pages["tutorials.html"] = render_index(rows, plugin_rows)
    return pages


def images_used(pages: dict[str, str]) -> list[str]:
    """The file names of the screenshots the pages show, sorted."""
    return sorted(
        {m for text in pages.values() for m in re.findall(r'src="tutorial-img/([^"]+)"', text)}
    )


def image_problems(pages: dict[str, str]) -> list[str]:
    """Copies in portal/tutorial-img/ that differ from docs/tutorials/img, are missing, or are left over."""
    used = images_used(pages)
    problems = []
    for name in used:
        copy = IMG_DIR / name
        if not copy.is_file() or copy.read_bytes() != (IMG_SRC / name).read_bytes():
            problems.append(f"out of date: portal/tutorial-img/{name}")
    present = sorted(p.name for p in IMG_DIR.glob("*")) if IMG_DIR.is_dir() else []
    problems += [f"left over: portal/tutorial-img/{n}" for n in present if n not in used]
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--check", action="store_true", help="fail if a page would change")
    args = parser.parse_args()
    pages = rendered()
    stale = [
        n
        for n, text in pages.items()
        if not (PORTAL / n).exists() or (PORTAL / n).read_text(encoding="utf-8") != text
    ]
    pictures = image_problems(pages)
    if args.check:
        for name in stale:
            print(f"out of date: portal/{name}", file=sys.stderr)
        for line in pictures:
            print(line, file=sys.stderr)
        problems = seo.problems()
        for line in problems:
            print(line, file=sys.stderr)
        return 1 if stale or pictures or problems else 0
    for name, text in pages.items():
        (PORTAL / name).write_text(text, encoding="utf-8")
    used = images_used(pages)
    IMG_DIR.mkdir(exist_ok=True)
    for name in used:
        shutil.copyfile(IMG_SRC / name, IMG_DIR / name)
    for left in IMG_DIR.glob("*"):
        if left.name not in used:
            left.unlink()
    seo.sync()
    print(
        f"wrote {len(pages)} pages and {len(used)} images to portal/ and refreshed the links block "
        "and the sitemap"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
