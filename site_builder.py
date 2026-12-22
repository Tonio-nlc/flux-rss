"""Construit le site du digest (GitHub Pages) à partir des fichiers digests/AAAA-MM-JJ.md.

- index.html          : le digest le plus récent
- jours/AAAA-MM-JJ.html : un digest par jour
- archives.html       : la liste de tous les digests
"""
import html
import re
from pathlib import Path

import markdown

ROOT = Path(__file__).parent
DIGESTS = ROOT / "digests"
JOURS = ROOT / "jours"

CSS = """
:root{--bg:#fbfaf7;--fg:#1f2328;--muted:#6b6f76;--line:#e6e2da;--accent:#2a5d84;--card:#fff;--chip:#eef3f7}
@media (prefers-color-scheme:dark){:root{--bg:#121315;--fg:#e8e6e1;--muted:#9a9ea5;--line:#2a2c30;--accent:#8ab8e0;--card:#1a1b1e;--chip:#22262c}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%;scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--fg);font:17px/1.65 Georgia,"Iowan Old Style","Times New Roman",serif}
.wrap{max-width:720px;margin:0 auto;padding:20px 18px 80px}
header.top{font-family:-apple-system,system-ui,sans-serif;margin-bottom:22px}
header.top .kicker{color:var(--muted);font-size:13px;letter-spacing:.06em;text-transform:uppercase}
header.top h1{font-size:30px;line-height:1.2;margin:4px 0 6px}
header.top .meta{color:var(--muted);font-size:14px}
nav.toc{font-family:-apple-system,system-ui,sans-serif;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 16px;margin:18px 0 28px}
nav.toc h2{font-size:13px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em;margin:12px 0 6px}
nav.toc h2:first-child{margin-top:0}
nav.toc a{display:block;color:var(--fg);text-decoration:none;padding:6px 0;border-top:1px solid var(--line);font-size:15px;line-height:1.35}
nav.toc h2+a{border-top:0}
nav.toc .len{color:var(--muted);font-size:12px;white-space:nowrap}
section.theme>h2{font-family:-apple-system,system-ui,sans-serif;font-size:13px;color:var(--accent);text-transform:uppercase;letter-spacing:.08em;margin:40px 0 0;padding-top:10px;border-top:2px solid var(--accent)}
article{padding:18px 0 26px;border-bottom:1px solid var(--line)}
article h3{font-family:-apple-system,system-ui,sans-serif;font-size:23px;line-height:1.25;margin:6px 0 8px}
.angle{font-family:-apple-system,system-ui,sans-serif;display:inline-block;background:var(--chip);color:var(--muted);font-size:12.5px;padding:3px 9px;border-radius:999px;margin-bottom:10px}
article p{margin:0 0 14px}
article strong{font-family:-apple-system,system-ui,sans-serif;font-size:.92em}
article ul{padding-left:20px;margin:0 0 14px}article li{margin-bottom:8px}
details{font-family:-apple-system,system-ui,sans-serif;font-size:14px;margin-top:6px;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:8px 12px}
details summary{cursor:pointer;color:var(--muted)}
details ol,details ul{padding-left:20px;margin:8px 0}details li{margin-bottom:6px;line-height:1.4}
a{color:var(--accent)}
.back{font-family:-apple-system,system-ui,sans-serif;font-size:13px;display:inline-block;margin-top:10px;color:var(--muted);text-decoration:none}
footer{font-family:-apple-system,system-ui,sans-serif;color:var(--muted);font-size:13px;margin-top:36px}
footer a{color:var(--muted)}
.box{font-family:-apple-system,system-ui,sans-serif;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:6px 16px 4px;margin:0 0 22px}
.box h2{font-size:13px;color:var(--accent);text-transform:uppercase;letter-spacing:.06em;margin:12px 0 4px}
.box ul{list-style:none;padding:0;margin:0}.box li{padding:10px 0;border-top:1px solid var(--line);font-size:15px;line-height:1.45}
.box li:first-child{border-top:0}.box a{color:var(--fg)}.box li a[href^="#"]{text-decoration:none}
.box.top{border-left:4px solid var(--accent)}
.days a{display:block;padding:12px 0;border-bottom:1px solid var(--line);text-decoration:none;color:var(--fg);font-family:-apple-system,system-ui,sans-serif}
.days .n{color:var(--muted);font-size:13px}
"""

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]


def date_fr(iso):
    y, m, d = iso.split("-")
    return f"{int(d)} {MOIS[int(m) - 1]} {y}"


def page(title, body, prefix=""):
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Veille IA">
<meta name="theme-color" content="#fbfaf7" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#121315" media="(prefers-color-scheme: dark)">
<link rel="apple-touch-icon" href="{prefix}icon.png">
<title>{html.escape(title)}</title><style>{CSS}</style></head>
<body><div class="wrap">{body}</div></body></html>
"""


def md(text):
    return markdown.markdown(text, extensions=["extra"])


def parse_digest(text):
    """Découpe un digest Markdown en thèmes et fiches."""
    head, _, rest = text.partition("\n## ")
    intro = re.sub(r"^# .*\n", "", head).strip()
    themes = []
    footer = ""
    for chunk in ("## " + rest).split("\n## ") if rest else []:
        chunk = chunk.removeprefix("## ")
        name, _, body = chunk.partition("\n")
        if "\n---" in body:
            body, _, tail = body.partition("\n---")
            footer += tail
        fiches = []
        for f in body.split("\n### ")[1:]:
            title, _, content = f.partition("\n")
            refs = ""
            if "<small>" in content:
                content, _, refs = content.partition("<small>")
                refs = refs.split("</small>")[0]
            angle = ""
            m = re.match(r"\s*\*([^*\n]+sources[^*\n]*)\*\s*\n", content)
            if m:
                angle, content = m.group(1), content[m.end():]
            fiches.append({"title": title.strip(), "angle": angle, "body": content.strip(),
                           "refs": refs.strip()})
        raw = body.split("\n### ")[0].strip()
        themes.append({"name": name.strip(), "fiches": fiches, "raw": raw})
    if not footer:
        m = re.search(r"\n(<small>Recherche web.*)$", text, re.S)
        footer = m.group(1) if m else ""
    return intro, themes, footer


def render_day(iso, text, prefix=""):
    intro, themes, footer = parse_digest(text)
    toc, sections, k = [], [], 0
    anchors, n = {}, 0
    for th in themes:
        for f in th["fiches"]:
            n += 1
            anchors[f["title"]] = f"f{n}"
    top_box, end_box = "", ""
    for th in themes:
        if th["fiches"] or not th["raw"]:
            continue
        raw = th["raw"]
        for title, aid in anchors.items():
            raw = raw.replace(f"**{title}**", f"[**{title}**](#{aid})")
        box = f'<div class="box{" top" if "retenir" in th["name"] else ""}"><h2>{html.escape(th["name"])}</h2>{md(raw)}</div>'
        if "retenir" in th["name"]:
            top_box += box
        else:
            end_box += box
    for th in themes:
        if not th["fiches"]:
            continue
        toc.append(f"<h2>{html.escape(th['name'])}</h2>")
        arts = []
        for f in th["fiches"]:
            k += 1
            aid = f"f{k}"
            words = len(re.sub(r"<[^>]+>", " ", f["body"]).split())
            minutes = max(1, round(words / 230))
            toc.append(f'<a href="#{aid}">{html.escape(f["title"])} <span class="len">· {minutes} min</span></a>')
            refs = f'<details><summary>Sources</summary>{md(f["refs"])}</details>' if f["refs"] else ""
            angle = f'<div class="angle">{html.escape(f["angle"])}</div>' if f["angle"] else ""
            arts.append(f'<article id="{aid}"><h3>{html.escape(f["title"])}</h3>{angle}'
                        f'{md(f["body"])}{refs}<a class="back" href="#top">↑ Sommaire</a></article>')
        sections.append(f'<section class="theme"><h2>{html.escape(th["name"])}</h2>{"".join(arts)}</section>')
    body = (f'<header class="top" id="top"><div class="kicker">Veille IA</div>'
            f'<h1>{date_fr(iso).capitalize()}</h1><div class="meta">{html.escape(intro)}</div></header>'
            f'{top_box}<nav class="toc">{"".join(toc)}</nav>{"".join(sections)}{end_box}'
            f'<footer><p><a href="{prefix}archives.html">Toutes les veilles</a></p>'
            f'<details><summary>Infos techniques</summary>{md(footer)}</details></footer>')
    return page(f"Veille IA du {date_fr(iso)}", body, prefix)


def build_site():
    JOURS.mkdir(exist_ok=True)
    files = sorted(DIGESTS.glob("????-??-??.md"), reverse=True)
    if not files:
        return
    rows = []
    for i, p in enumerate(files):
        iso, text = p.stem, p.read_text(encoding="utf-8")
        (JOURS / f"{iso}.html").write_text(render_day(iso, text, prefix="../"), encoding="utf-8")
        if i == 0:
            (ROOT / "index.html").write_text(render_day(iso, text), encoding="utf-8")
        n = len(re.findall(r"^### ", text, re.M))
        rows.append(f'<a href="jours/{iso}.html">{date_fr(iso).capitalize()} <span class="n">· {n} fiches</span></a>')
    body = ('<header class="top"><div class="kicker">Veille IA</div><h1>Toutes les veilles</h1>'
            '<div class="meta"><a href="index.html">← Dernière veille</a></div></header>'
            f'<div class="days">{"".join(rows)}</div>')
    (ROOT / "archives.html").write_text(page("Toutes les veilles", body), encoding="utf-8")


if __name__ == "__main__":
    build_site()
