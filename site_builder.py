"""Construit le site de lecture à partir de digests/AAAA-MM-JJ.json.

- index.html            : l'édition la plus récente
- jours/AAAA-MM-JJ.html : une page par jour (les pages d'avant la version 2 sont gardées telles quelles)
- dossiers.html, sources.html, archives.html
L'apparence est dans assets/style.css, le comportement dans assets/page.js.
"""
import datetime as dt
import html
import json
import re
from pathlib import Path

import markdown

from digest import (AUDIT_FILE, DOSSIERS_FILE, MOIS, PREUVES, SECTIONS, STADES, THEMES, TYPES, date_fr, load_yaml,
                    read_json)

ROOT = Path(__file__).parent
DIGESTS, JOURS, ASSETS = ROOT / "digests", ROOT / "jours", ROOT / "assets"
JOURS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
ICONES = json.loads((ASSETS / "icones.json").read_text(encoding="utf-8"))
CSS, JS = (ASSETS / "style.css").read_text(encoding="utf-8"), (ASSETS / "page.js").read_text(encoding="utf-8")

# Une teinte par domaine : on reconnaît le sujet avant même de lire.
TEINTES = {"ia": 262, "quantique": 292, "puces": 232, "robots": 205, "sante": 352, "bio": 150, "corps": 14,
           "physique": 188, "maths": 322, "espace": 245, "energie": 36, "terre": 120, "passe": 26, "societe": 200,
           "regulation": 215, "invest": 166, "monde": 2,
           "Musique": 322, "Mode": 262, "Art": 14, "Récit": 36, "Voiture": 215}
DEHORS = 'target="_blank" rel="noopener noreferrer"'
esc = html.escape


def ico(nom):
    return f'<svg class="i" viewBox="0 0 24 24" aria-hidden="true">{ICONES[nom]}</svg>'


def teinte(t):
    return f'style="--h:{TEINTES[t] if isinstance(t, str) else t}"'


def page(title, body, prefix="", onglet="", script=""):
    nav = "".join(f'<a href="{prefix}{u}"{" class=on aria-current=page" if o == onglet else ""}>{ico(o)}{t}</a>' for o, u, t in (
        ("jour", "index.html", "Aujourd'hui"), ("dossiers", "dossiers.html", "Dossiers"), ("archives", "archives.html", "Archives")))
    police = f'@font-face{{font-family:Bricolage;src:url({prefix}assets/bricolage.woff2) format("woff2");font-weight:200 800;font-display:swap}}'
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Veille">
<meta name="theme-color" content="#ffffff" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#101215" media="(prefers-color-scheme: dark)">
<link rel="apple-touch-icon" href="{prefix}icon.png">
<link rel="alternate" type="application/rss+xml" title="Veille" href="{prefix}feed.xml">
<title>{esc(title)}</title><style>{police}{CSS}</style></head>
<body>{body}<nav class="onglets" aria-label="Navigation">{nav}</nav>{f'<script>{script}</script>' if script else ''}</body></html>
"""


def href(url):
    return esc(url) if url.startswith(("https://", "http://")) else "#"


def ext(s):
    return f'<a class="ext" href="{href(s["lien"])}" {DEHORS}>{esc(s["nom"])}{ico("lien")}</a>'


def minutes(f):
    return max(1, round(sum(len(t.split()) for t in f["parties"].values()) / 220))


def rendu(texte):
    """Markdown simple ; les numéros de source deviennent discrets."""
    h = markdown.markdown(texte, extensions=["sane_lists"]).replace("<ul>", '<ul class="pt">').replace("<ol>", '<ol class="pt">')
    return re.sub(r"\s*\[(\d+(?:, \d+)*)\]", r'&nbsp;<span class="n">\1</span>', h)


def traits(n, maxi):
    return "".join('<i class="on"></i>' if i < n else "<i></i>" for i in range(maxi))


def carte(f, une=False):
    cle = ""
    if f["chiffres"]:
        c = f["chiffres"][0]
        cle = f'<div class="cle"><b>{esc(c["valeur"])}</b><span>{esc(c["legende"]).replace("-", "&#8209;")}</span></div>'
    pied = [f"<span>{minutes(f)} min</span>"]
    if f["preuve"]:
        pied.append(f'<span><span class="pr" aria-hidden="true">{traits(f["preuve"], 3)}</span>{PREUVES[f["preuve"]].capitalize()}</span>')
    if f["fil"]:
        pied.append("<span>Suite d'une histoire</span>")
    elif f.get("hors_radar"):
        pied.append("<span>Hors radar</span>")
    return (f'<a class="f{" une" if une else ""}" href="#{f["id"]}" {teinte(f["theme"])}>{cle}<h3>{esc(f["title"])}</h3>'
            f'<p class="acc">{esc(f["accroche"])}</p><div class="pied">{"".join(pied)}</div></a>')


def frise(f, iso):
    if not f["fil"]:
        return ""
    lis = "".join(f'<li><time>{date_fr(e["date"])}</time>{esc(e["texte"])} <a href="{href(e["lien"])}" {DEHORS}>{esc(e["nom"])}</a></li>'
                  for e in f["fil"])
    return (f'<section><h2>Le fil de l\'histoire</h2><ol class="frise">{lis}'
            f'<li class="auj"><time>{date_fr(iso)}</time>{esc(f["title"])}</li></ol></section>')


def lecture(f, iso, prefix):
    corps = ""
    for k, titre in SECTIONS.items():
        if k not in f["parties"] or k == "fiabilite":
            continue
        txt = rendu(f["parties"][k])
        if k == "comprendre":
            corps += f'<section class="enc"><h2>{ico("idee")}{titre}</h2>{txt}</section>'
        elif k == "invest":
            ents = "".join(f'<li>{esc(c["nom"])}' + (f' <small>{esc(c["code"])}{", " + esc(c["place"]) if c["place"] else ""}</small>'
                                                    if c["code"] else "") + "</li>" for c in f["cotations"])
            if ents:
                ents = (f'<ul class="ent">{ents}</ul><p class="note">Le code boursier s\'affiche quand la société figure au registre '
                        "américain des sociétés cotées (SEC). Sans code : cotée ailleurs, ou pas cotée.</p>")
            corps += f"<section><h2>{titre}</h2>{txt}{ents}</section>"
        else:
            corps += f"<section><h2>{titre}</h2>{txt}</section>"
        if k == "faits":
            corps += frise(f, iso)
    if f.get("liens"):
        rel = "".join(f'<li><a href="{(prefix + "jours/" + x["date"] + ".html") if x["date"] else ""}#{x["id"]}"><span><b>{esc(x["title"])}</b>'
                      f'<small>{esc(x["pourquoi"])}</small></span>{ico("suite")}</a></li>' for x in f["liens"])
        corps += f'<section class="rel"><h2>À relier avec</h2><ul>{rel}</ul></section>'
    nums = "".join(f'<div><b>{esc(c["valeur"])}</b><span>{esc(c["legende"])}</span></div>' for c in f["chiffres"])
    etat = ""
    for nom, val, noms, maxi in (("Où ça en est", f["stade"], STADES, 6), ("Solidité", f["preuve"], PREUVES, 3)):
        if val:
            etat += f'<div><span>{nom}<b>{noms[val].capitalize()}</b></span><div class="jauge" aria-hidden="true">{traits(val, maxi)}</div></div>'
    refs = "".join(f'<li><a href="{href(s["lien"])}" {DEHORS}>{esc(s["nom"])}</a>, '
                   f'{esc(TYPES.get(s["type"], s["type"]).replace("SOURCE INTÉRESSÉE", "source intéressée"))}<br>{esc(s["titre"])}</li>' for s in f["sources"])
    fiab = re.sub("</?p>", "", rendu(f["parties"].get("fiabilite", "")))
    return (f'<article class="lec" id="l-{f["id"]}" {teinte(f["theme"])}><div class="haut"><a class="ret" href="#">{ico("retour")}Retour</a>'
            f'<p class="dom">{ico(f["theme"])}{esc(THEMES[f["theme"]])}</p><h1>{esc(f["title"])}</h1><p class="acc">{esc(f["accroche"])}</p></div>'
            + (f'<div class="nums">{nums}</div>' if nums else "") + (f'<div class="etat">{etat}</div>' if etat else "")
            + f'<div class="txt">{corps}</div><details class="src" open><summary>Sources et fiabilité</summary>'
            + (f'<p class="note" style="margin:0 0 14px">{fiab}</p>' if fiab else "")
            + f'<ol>{refs}</ol></details><a class="gros" href="#">{ico("retour")}Retour à l\'édition</a></article>')


def section(ident, icone, titre, contenu, t, sous=""):
    return (f'<section class="sec" id="{ident}" {teinte(t)}><header><span class="tuile">{ico(icone)}</span><div><h2>{titre}</h2>'
            f'{f"<p>{sous}</p>" if sous else ""}</div></header>{contenu}</section>')


def render(ed, prefix=""):
    d = dt.date.fromisoformat(ed["date"])
    fiches, breves = ed["fiches"], ed["breves"]
    par_id, ids_f = {x["id"]: x for x in fiches + breves}, {f["id"] for f in fiches}
    blocs, barre = "", ""

    def ajoute(ident, icone, titre, contenu, t, sous="", court=""):
        nonlocal blocs, barre
        blocs += section(ident, icone, titre, contenu, t, sous)
        barre += f'<a href="#{ident}" {teinte(t)}>{ico(icone)}{court or titre}</a>'

    ess = ""
    for e in ed.get("essentiel") or []:
        x = par_id.get(e["sujet"])
        if x and x["id"] in ids_f:
            ess += f'<a href="#{x["id"]}" {teinte(x["theme"])}><span class="tuile">{ico(x["theme"])}</span><span>{esc(e["ligne"])}</span>{ico("suite")}</a>'
    for t in dict.fromkeys([f["theme"] for f in fiches] + [b["theme"] for b in breves]):    # dans l'ordre d'importance du jour
        cartes = "".join(carte(f, f is fiches[0]) for f in fiches if f["theme"] == t)
        contenu = f'<div class="grille">{cartes}</div>' if cartes else ""
        contenu += "".join(f'<details class="br"><summary><span>{esc(b["title"])}</span>{ico("suite")}</summary><div>{esc(b["resume"])}<br>'
                           f'{ext(b["sources"][0])}</div></details>' for b in breves if b["theme"] == t)
        ajoute(f"d-{t}", t, esc(THEMES[t]), contenu, t)
    radar = ""
    for r in ed.get("radar") or []:
        x = par_id.get(r["sujet"])
        if x:
            lien = f'<a class="ext" href="#{x["id"]}">Lire la fiche{ico("suite")}</a>' if x["id"] in ids_f else ext(x["sources"][0])
            radar += (f'<li {teinte(x["theme"])}><span class="g">{ico(x["theme"])}{esc(THEMES[x["theme"]])}</span><h3>{esc(r["signal"])}</h3>'
                      + (f'<p>À suivre : {esc(r["a_suivre"])}</p>' if r["a_suivre"] else "") + f"{lien}</li>")
    if radar:
        ajoute("d-radar", "radar", "Radar investissement", f'<ul class="glisse">{radar}</ul>', "invest", "Des pistes à creuser, pas des conseils d'achat", "Radar")
    if ed.get("produits"):
        lis = "".join(f'<li><span class="tuile">{ico(c["genre"])}</span><div><h3>{esc(c["title"])}</h3><p>{esc(c["resume"])}'
                      f'{" Bémol : " + esc(c["bemol"]) if c.get("bemol") else ""}</p>{ext(c["source"])}</div></li>' for c in ed["produits"])
        ajoute("d-produits", "produits", "Produits pratiques", f'<ul class="prod">{lis}</ul>', 188, court="Produits")
    if ed.get("culture"):
        lis = "".join(f'<li {teinte(c["genre"])}><span class="g">{ico(c["genre"])}{esc(c["genre"])}</span><h3>{esc(c["title"])}</h3>'
                      f'<p>{esc(c["resume"])}</p>{ext(c["source"])}</li>' for c in ed["culture"])
        ajoute("d-humain", "humain", "Côté humain", f'<ul class="glisse">{lis}</ul>', 340, "Musique, mode, art, voitures, récits")
    sem = ed.get("semaine") or ""
    if sem:
        lis = "".join(f'<li><h3>{esc(t["titre"])}</h3><p>{esc(t["texte"])}</p>' + "".join(
            f'<a href="{prefix}jours/{x["date"]}.html#{x["id"]}">{esc(x["title"])}</a>' for x in t["sujets"]) + "</li>" for t in sem["tendances"])
        lis += "".join(f"<li><h3>{titre}</h3><p>{esc(sem[k])}</p></li>" for titre, k in (
            ("Ce qui contredit les idées reçues", "contredit"), ("La question de la semaine", "question")) if sem[k])
        sem = section("d-semaine", "archives", "Le bilan de la semaine", f'<ul class="sem">{lis}</ul>', 215)
    st = ed["stats"]
    nc = st.get("corrections", 0)
    infos = (f'<details class="infos"><summary>Coulisses de cette édition</summary><p>{st["articles"]} articles lus dans {st["sources"]} sources. '
             "Les fiches sont écrites par une IA (Gemini) à partir des sources citées, puis comparées à ces sources par une deuxième IA"
             f'{f" ({nc} corrections aujourd" + chr(39) + "hui)" if nc > 1 else ""}. Une erreur reste possible : ouvre la source avant une décision importante.</p>'
             + (f'<p>Sources en panne depuis 3 jours ou plus : {esc(", ".join(st["pannes"]))}.</p>' if st["pannes"] else "")
             + (f'<p>{esc(ed["note"])}</p>' if ed.get("note") else "")
             + f'<p><a href="{prefix}sources.html">Bilan des sources</a></p></details>')
    body = (f'<main class="wrap"><div class="liste"><header class="top"><h1>{JOURS_FR[d.weekday()].capitalize()} {d.day} {MOIS[d.month - 1]}</h1>'
            f'<p>{len(fiches)} fiches et {len(breves)} brèves, {sum(minutes(f) for f in fiches)} min si tu lis tout</p></header>'
            + (f'<nav class="ess" aria-label="L\'essentiel">{ess}</nav>' if ess else "") + sem
            + f'<nav class="bar" aria-label="Domaines">{barre}</nav>{blocs}{infos}</div>'
            + "".join(lecture(f, ed["date"], prefix) for f in fiches) + "</main>")
    return page(f"Veille du {date_fr(ed['date'])}", body, prefix, "" if prefix else "jour", JS)


def ecrire(nom, titre, contenu, sous="", onglet=""):
    tete = f'<header class="top" style="margin-bottom:22px"><h1>{titre}</h1>{f"<p>{sous}</p>" if sous else ""}</header>'
    (ROOT / nom).write_text(page(titre, f'<main class="wrap">{tete}{contenu}</main>', onglet=onglet), encoding="utf-8")


def page_dossiers():
    noms, data, blocs, vides = load_yaml("config.yaml").get("dossiers", {}), read_json(DOSSIERS_FILE, {}), "", []
    for k, nom in sorted(noms.items(), key=lambda kv: data[kv[0]][0]["date"] if data.get(kv[0]) else "", reverse=True):
        es, titre = data.get(k) or [], nom.partition(" : ")[0]
        if not es:
            vides.append(titre)
            continue
        fil = ""
        for e in es:
            bits = [date_fr(e["date"])] + ([STADES[e["stade"]]] if e["stade"] else []) + ([PREUVES[e["preuve"]]] if e["preuve"] else [])
            ref = (f'<a href="jours/{e["date"]}.html#{e["id"]}">Lire la fiche</a>' if e["fiche"] else f'<a href="{href(e["lien"])}" {DEHORS}>{esc(e["nom"])}</a>')
            fil += f'<li><time>{esc(", ".join(bits))}</time><b>{esc(e["title"])}</b>{esc(e["resume"])} {ref}</li>'
        blocs += (f'<details class="dos" id="{k}"><summary><h2>{esc(titre)}</h2><p>{len(es)} étape{"s" if len(es) > 1 else ""}, dernière le '
                  f'{date_fr(es[0]["date"])}</p></summary><ol class="frise">{fil}</ol></details>')
    if vides:
        blocs += f'<p class="note">Rien encore sur : {esc(", ".join(vides))}.</p>'
    ecrire("dossiers.html", "Dossiers", blocs, "Chaque grand sujet, du plus récent au plus ancien", "dossiers")


def page_sources():
    audit, body = read_json(AUDIT_FILE, {}), ""
    for mois in sorted(audit, reverse=True)[:2]:
        m = audit[mois]
        utiles = sorted((n for n in m if m[n][2]), key=lambda n: (-m[n][2], -m[n][1]))[:40]
        bruit = sorted((n for n in m if m[n][0] >= 40 and not m[n][1]), key=lambda n: -m[n][0])
        rows = "".join(f"<tr><td>{esc(n)}</td><td>{m[n][0]}</td><td>{m[n][1]}</td><td>{m[n][2]}</td></tr>" for n in utiles)
        y, mm = mois.split("-")
        body += (f'<section style="margin-bottom:30px"><h2>{MOIS[int(mm) - 1].capitalize()} {y}</h2><table><tr><th>Source</th><th>Lus</th><th>Retenus</th><th>Publiés</th></tr>{rows}</table>'
                 + (f'<p class="note">Beaucoup d\'articles lus mais aucun retenu, à retirer peut-être : {esc(", ".join(bruit))}.</p>' if bruit else "") + "</section>")
    ecrire("sources.html", "Sources", body, "Celles qui apportent vraiment quelque chose, et celles qui font du bruit")


def build_site():
    JOURS.mkdir(exist_ok=True)
    editions = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in DIGESTS.glob("????-??-??.json")}
    rows = []
    for iso in sorted({p.stem for p in DIGESTS.glob("????-??-??.md")} | set(editions), reverse=True):
        if iso in editions:
            (JOURS / f"{iso}.html").write_text(render(editions[iso], prefix="../"), encoding="utf-8")
            n = len(editions[iso]["fiches"])
        else:
            n = len(re.findall(r"^### ", (DIGESTS / f"{iso}.md").read_text(encoding="utf-8"), re.M))
        rows.append(f'<li><a href="jours/{iso}.html">{date_fr(iso)}<span>{n} fiches</span></a></li>')
    if editions:
        (ROOT / "index.html").write_text(render(editions[max(editions)]), encoding="utf-8")
    page_dossiers()
    page_sources()
    ecrire("archives.html", "Archives", f'<ul class="jrs">{"".join(rows)}</ul>', onglet="archives")


if __name__ == "__main__":
    build_site()
