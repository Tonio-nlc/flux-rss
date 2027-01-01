"""Construit le site de lecture à partir de digests/AAAA-MM-JJ.json.

- index.html            : l'édition la plus récente
- jours/AAAA-MM-JJ.html : une page par jour (les pages d'avant la version 2 sont gardées telles quelles)
- dossiers.html         : l'historique de chaque dossier suivi
- sources.html          : quelles sources servent vraiment, mois par mois
- archives.html         : la liste de toutes les éditions
"""
import html
import json
import re
from pathlib import Path

import markdown

from digest import AUDIT_FILE, DOSSIERS_FILE, MOIS, PREUVES, STADES, THEMES, TYPES, date_fr, load_yaml, read_json

ROOT = Path(__file__).parent
DIGESTS = ROOT / "digests"
JOURS = ROOT / "jours"
JOURS_FR = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]

# Une teinte par domaine, utilisée partout pour le repérer d'un coup d'œil.
TEINTES = {"ia": 262, "quantique": 292, "puces": 232, "robots": 205, "sante": 352, "bio": 150, "corps": 18,
           "physique": 190, "maths": 322, "espace": 245, "energie": 42, "terre": 120, "passe": 30, "societe": 200,
           "regulation": 215, "invest": 168, "monde": 0}

CSS = """
:root{--bg:#f4f5f7;--card:#fff;--fg:#15181d;--soft:#454c57;--muted:#626a77;--line:#dfe2e8;--l:36%;--tint:95%}
@media(prefers-color-scheme:dark){:root{--bg:#0e1013;--card:#171a1f;--fg:#eceef1;--soft:#c0c6cf;--muted:#949dab;--line:#282d35;--l:72%;--tint:17%}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--fg);font:17px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif}
a{color:inherit}
.wrap{max-width:700px;margin:0 auto;padding:0 16px calc(56px + env(safe-area-inset-bottom))}
header{padding:calc(22px + env(safe-area-inset-top)) 0 4px}
h1{font-size:31px;line-height:1.12;letter-spacing:-.022em;margin:0 0 6px;font-weight:760}
.meta{color:var(--muted);font-size:14px;margin:0}
.vue{font-size:18px;line-height:1.58;margin:18px 0 6px}
section{scroll-margin-top:60px}
h2{font-size:21px;letter-spacing:-.012em;margin:38px 0 10px;line-height:1.25}
.bar{position:sticky;top:0;z-index:5;background:var(--bg);margin:14px -16px 10px;padding:calc(8px + env(safe-area-inset-top)) 16px 8px;display:flex;gap:8px;overflow-x:auto;scrollbar-width:none;border-bottom:1px solid var(--line)}
.bar::-webkit-scrollbar{display:none}
.bar button{flex:none;font:600 14px/1 inherit;font-family:inherit;color:var(--soft);background:var(--card);border:1px solid var(--line);border-radius:999px;padding:0 14px;min-height:44px}
.bar button[aria-pressed=true]{background:var(--fg);color:var(--bg);border-color:var(--fg)}
.c{--h:220;background:var(--card);border:1px solid var(--line);border-radius:14px;margin:0 0 10px;scroll-margin-top:72px}
.c>summary{list-style:none;cursor:pointer;padding:15px 16px 14px}
.c>summary::-webkit-details-marker{display:none}
.dom{color:hsl(var(--h) 55% var(--l));font-size:13px;font-weight:650}
.c h3{font-size:19px;line-height:1.28;letter-spacing:-.01em;margin:4px 0 6px}
.why{color:var(--soft);font-size:16px;line-height:1.48;margin:0 0 9px}
.facts{display:flex;flex-wrap:wrap;gap:4px 14px;color:var(--muted);font-size:13px;line-height:1.5}
.facts b{color:hsl(var(--h) 55% var(--l));font-weight:650}
.lu>summary h3{color:var(--muted);font-weight:600}
.body{padding:2px 16px 16px;border-top:1px solid var(--line);overflow-wrap:break-word}
.body p{margin:14px 0}.body ul,.body ol{padding-left:21px;margin:14px 0}.body li{margin:6px 0}
.etapes{display:flex;gap:4px;margin:16px 0 6px}.etapes i{height:5px;flex:1;border-radius:3px;background:var(--line)}
.etapes i.on{background:hsl(var(--h) 55% var(--l))}
.cap{font-size:13.5px;color:var(--muted);margin:0 0 4px}
.src{background:hsl(var(--h) 30% var(--tint));border-radius:10px;padding:11px 14px;font-size:14.5px;line-height:1.45;margin-top:18px}
.src ol{margin:6px 0 0;padding-left:20px}.src li{margin:7px 0}.src span{color:var(--muted)}
.close{display:block;width:100%;min-height:44px;margin-top:12px;font:600 15px/1 inherit;font-family:inherit;color:var(--soft);background:none;border:1px solid var(--line);border-radius:10px}
.list{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:2px 16px;margin:0;list-style:none}
.list li{padding:13px 0;border-top:1px solid var(--line);font-size:16px;line-height:1.48}.list li:first-child{border-top:0}
.list strong{display:block;line-height:1.35;margin-bottom:2px}
.list .s{color:var(--muted);font-size:14px}.list .dom{display:block;margin-bottom:2px}
.list a{text-decoration-color:var(--muted);text-underline-offset:3px}
.nav{display:flex;flex-wrap:wrap;gap:2px 20px;margin:10px 0 0;font-size:15px}.nav a{display:inline-flex;align-items:center;min-height:44px;color:var(--soft);text-underline-offset:3px;text-decoration-color:var(--muted)}
.sem p{margin:4px 0 6px}.sem li a{font-size:14px;color:var(--soft);display:block;padding:5px 0}
.fil{list-style:none;margin:0;padding:0 0 0 18px;border-left:2px solid var(--line)}.fil li{position:relative;padding:0 0 18px;font-size:16px;line-height:1.48}
.fil li::before{content:"";position:absolute;left:-24px;top:7px;width:10px;height:10px;border-radius:50%;background:hsl(215 55% var(--l))}
.fil strong{display:block;line-height:1.35}.fil .s{color:var(--muted);font-size:14px}
table{width:100%;border-collapse:collapse;font-size:15px}td,th{padding:9px 4px;border-top:1px solid var(--line);text-align:right;font-variant-numeric:tabular-nums}td:first-child,th:first-child{text-align:left}th{font-size:13px;color:var(--muted);font-weight:600;border:0}
.days a{display:flex;justify-content:space-between;gap:12px;padding:5px 0;text-decoration:none}.days span{color:var(--muted);font-size:14px}
footer{color:var(--muted);font-size:14px;margin-top:38px}footer details{margin-top:10px}
footer summary{min-height:32px;cursor:pointer}
:focus-visible{outline:3px solid hsl(215 80% 55%);outline-offset:2px}
[hidden]{display:none!important}
"""

JS = """
(function(){
  var K='veille-lus',lus={};
  try{lus=JSON.parse(localStorage.getItem(K))||{}}catch(e){}
  var cards=[].slice.call(document.querySelectorAll('details.c'));
  cards.forEach(function(d){
    if(lus[d.id])d.classList.add('lu');
    d.addEventListener('toggle',function(){
      if(!d.open)return;
      lus[d.id]=Date.now();
      var k=Object.keys(lus);if(k.length>600)k.sort(function(a,b){return lus[a]-lus[b]}).slice(0,200).forEach(function(x){delete lus[x]});
      try{localStorage.setItem(K,JSON.stringify(lus))}catch(e){}
    });
    var b=d.querySelector('.close');
    if(b)b.addEventListener('click',function(){d.open=false;d.classList.add('lu');d.scrollIntoView({block:'start'})});
  });
  var btns=[].slice.call(document.querySelectorAll('.bar button'));
  btns.forEach(function(b){b.addEventListener('click',function(){
    var t=b.dataset.t;
    btns.forEach(function(x){x.setAttribute('aria-pressed',x===b)});
    document.querySelectorAll('[data-d]').forEach(function(e){e.hidden=!!t&&e.dataset.d!==t});
    document.querySelectorAll('[data-bloc]').forEach(function(s){
      s.hidden=s.dataset.bloc==='leger'?!!t:s.dataset.bloc==='radar'?!!t&&t!=='invest':!s.querySelector('[data-d]:not([hidden])')});
    var bar=document.querySelector('.bar');
    if(bar.getBoundingClientRect().top<=0)window.scrollTo(0,bar.offsetTop-8>0?document.getElementById('debut').offsetTop-70:0);
  })});
  function ouvrir(){var d=document.getElementById(location.hash.slice(1));if(d&&d.tagName==='DETAILS'){d.hidden=false;d.open=true;d.scrollIntoView()}}
  window.addEventListener('hashchange',ouvrir);if(location.hash)ouvrir();
})();
"""

esc = html.escape


def page(title, body, prefix="", script=""):
    return f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Veille">
<meta name="theme-color" content="#f4f5f7" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#0e1013" media="(prefers-color-scheme: dark)">
<link rel="apple-touch-icon" href="{prefix}icon.png">
<link rel="alternate" type="application/rss+xml" title="Veille" href="{prefix}feed.xml">
<title>{esc(title)}</title><style>{CSS}</style></head>
<body><div class="wrap">{body}</div>{f'<script>{script}</script>' if script else ''}</body></html>
"""


def link(s, text):
    url = s["lien"] if s["lien"].startswith(("https://", "http://")) else "#"
    return f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{esc(text)}</a>'


def minutes(text):
    return max(1, round(len(text.split()) / 220))


def card(f):
    t, st = f["theme"], f["stade"]
    facts = [f'<b>{"Impact majeur" if f["impact"] >= 5 else "Avancée solide"}</b>', f"<span>{minutes(f['texte'])} min</span>",
             f"<span>{len(f['sources'])} source{'s' if len(f['sources']) > 1 else ''}</span>"]
    if st:
        facts.append(f"<span>Stade : {STADES[st]}</span>")
    if f.get("preuve"):
        facts.append(f"<span>{PREUVES[f['preuve']].capitalize()}</span>")
    if f.get("hors_radar"):
        facts.append("<span>Hors radar</span>")
    if f.get("niveau") == "court":
        facts.append("<span>À confirmer</span>")
    etapes = (f'<div class="etapes" aria-hidden="true">{"".join('<i class="on"></i>' if i <= st else "<i></i>" for i in STADES)}</div>'
              f'<p class="cap">Stade {st} sur 6 : {STADES[st]}</p>') if st else ""
    refs = "".join(f"<li>{link(s, s['nom'])} <span>({esc(TYPES.get(s['type'], s['type']).replace('SOURCE INTÉRESSÉE', 'source intéressée'))})</span>"
                   f"<br>{esc(s['titre'])}</li>" for s in f["sources"])
    return (f'<details class="c" id="{f["id"]}" data-d="{t}" style="--h:{TEINTES[t]}"><summary>'
            f'<span class="dom">{esc(THEMES[t])}</span><h3>{esc(f["title"])}</h3>'
            f'<p class="why">{esc(f["pourquoi"] or f["resume"])}</p><div class="facts">{"".join(facts)}</div></summary>'
            f'<div class="body">{etapes}{markdown.markdown(f["texte"], extensions=["sane_lists"])}'
            f'<div class="src"><strong>Sources</strong><ol>{refs}</ol></div>'
            f'<button class="close" type="button">Fermer la fiche</button></div></details>')


def render(ed, prefix=""):
    import datetime as dt
    d = dt.date.fromisoformat(ed["date"])
    present = [t for t in THEMES if any(x["theme"] == t for x in ed["fiches"] + ed["breves"])]
    bar = ('<button type="button" data-t="" aria-pressed="true">Tout</button>'
           + "".join(f'<button type="button" data-t="{t}" aria-pressed="false">{esc(THEMES[t])}</button>' for t in present))
    by_id = {x["id"]: x for x in ed["fiches"] + ed["breves"]}
    ids_fiches = {f["id"] for f in ed["fiches"]}
    radar = ""
    for r in ed["radar"]:
        x = by_id.get(r["sujet"])
        if not x:
            continue
        ref = (f'<a href="#{x["id"]}">Lire la fiche</a>' if x["id"] in ids_fiches
               else link(x["sources"][0], x["sources"][0]["nom"]))
        suivre = f' <span class="s">À suivre : {esc(r["a_suivre"])}</span>' if r["a_suivre"] else ""
        radar += f'<li style="--h:{TEINTES[x["theme"]]}"><span class="dom">{esc(THEMES[x["theme"]])}</span>{esc(r["signal"])}{suivre} {ref}</li>'
    if radar:
        radar = (f'<section data-bloc="radar"><h2>Radar investissement</h2><ul class="list">{radar}</ul>'
                 '<p class="cap" style="margin-top:8px">Des pistes à creuser, pas des conseils d\'achat.</p></section>')
    breves = "".join(
        f'<li data-d="{b["theme"]}" style="--h:{TEINTES[b["theme"]]}"><span class="dom">{esc(THEMES[b["theme"]])}</span>'
        f'<strong>{esc(b["title"])}</strong>{esc(b["resume"])} {link(b["sources"][0], b["sources"][0]["nom"])}</li>'
        for t in THEMES for b in ed["breves"] if b["theme"] == t)
    culture = "".join(f'<li><span class="s">{esc(c["genre"])}</span><strong>{esc(c["title"])}</strong>{esc(c["resume"])} '
                      f'{link(c["source"], c["source"]["nom"])}</li>' for c in ed.get("culture") or [])
    if culture:
        culture = f'<section data-bloc="leger"><h2>Côté humain : musique, mode, art, récits</h2><ul class="list">{culture}</ul></section>'
    sem = ed.get("semaine")
    if sem:
        lis = "".join(f'<li><strong>{esc(t["titre"])}</strong><p>{esc(t["texte"])}</p>'
                      + "".join(f'<a href="{prefix}jours/{x["date"]}.html#{x["id"]}">{esc(x["title"])}</a>' for x in t["sujets"])
                      + "</li>" for t in sem["tendances"])
        for titre, cle in (("Ce qui contredit les idées reçues", "contredit"), ("La question de la semaine", "question")):
            if sem[cle]:
                lis += f"<li><strong>{titre}</strong>{esc(sem[cle])}</li>"
        sem = f'<section class="sem" data-bloc="leger"><h2>Le bilan de la semaine</h2><ul class="list">{lis}</ul></section>'
    st = ed["stats"]
    infos = (f"<p>Écrit par : {esc(', '.join(f'{m} ({n})' for m, n in st['modeles'].items()))}.</p>"
             + (f"<p>Sources en panne depuis 3 jours ou plus : {esc(', '.join(st['pannes']))}.</p>" if st["pannes"] else
                "<p>Aucune source en panne depuis plus de 3 jours.</p>"))
    n_min = sum(minutes(f["texte"]) for f in ed["fiches"])
    body = (f'<header><h1>{JOURS_FR[d.weekday()].capitalize()} {d.day} {MOIS[d.month - 1]}</h1>'
            f'<p class="meta">{len(ed["fiches"])} fiches ({n_min} min) et {len(ed["breves"])} brèves, '
            f'tirées de {st["articles"]} articles et {st["sources"]} sources</p>'
            f'</header>'
            + (f'<p class="vue">{esc(ed["vue"])}</p>' if ed["vue"] else "")
            + (sem or "")
            + f'<nav class="bar" aria-label="Filtrer par domaine">{bar}</nav>'
            f'<section id="debut" data-bloc="fiches">{"".join(card(f) for f in ed["fiches"])}</section>{radar}'
            + (f'<section data-bloc="breves"><h2>En bref</h2><ul class="list">{breves}</ul></section>' if breves else "")
            + culture
            + f'<footer><nav class="nav"><a href="{prefix}dossiers.html">Dossiers suivis</a>'
            f'<a href="{prefix}archives.html">Éditions précédentes</a><a href="{prefix}sources.html">Bilan des sources</a></nav>'
            f'<details><summary>Coulisses de cette édition</summary>{infos}</details></footer>')
    return page(f"Veille du {date_fr(ed['date'])}", body, prefix, JS)


def page_dossiers():
    noms, data, blocs, vides = load_yaml("config.yaml").get("dossiers", {}), read_json(DOSSIERS_FILE, {}), "", []
    for k, nom in sorted(noms.items(), key=lambda kv: data[kv[0]][0]["date"] if data.get(kv[0]) else "", reverse=True):
        es = data.get(k) or []
        titre, _, detail = nom.partition(" : ")
        if not es:
            vides.append(titre)
            continue
        fil = ""
        for e in es:
            bits = [date_fr(e["date"])] + ([f"stade : {STADES[e['stade']]}"] if e["stade"] else []) + ([PREUVES[e["preuve"]]] if e["preuve"] else [])
            ref = (f'<a href="jours/{e["date"]}.html#{e["id"]}">Lire la fiche</a>' if e["fiche"] else link(e, e["nom"]))
            fil += f'<li><span class="s">{esc(", ".join(bits))}</span><strong>{esc(e["title"])}</strong>{esc(e["resume"])} {ref}</li>'
        blocs += (f'<details class="c" id="{k}"><summary><h3>{esc(titre)}</h3><p class="why">{esc(detail.capitalize())}</p>'
                  f'<div class="facts"><span>{len(es)} étape{"s" if len(es) > 1 else ""}</span><span>Dernière : {date_fr(es[0]["date"])}</span></div>'
                  f'</summary><div class="body"><ul class="fil" style="margin-top:18px">{fil}</ul></div></details>')
    reste = f'<p class="cap" style="margin-top:16px">Rien encore sur : {esc(", ".join(vides))}.</p>' if vides else ""
    body = ('<header><h1>Dossiers suivis</h1><p class="meta">Ce que la veille a publié sur chaque sujet de fond, du plus récent au plus ancien.</p>'
            f'<nav class="nav"><a href="index.html">Retour à la dernière édition</a></nav></header>{blocs}{reste}')
    (ROOT / "dossiers.html").write_text(page("Dossiers suivis", body), encoding="utf-8")


def page_sources():
    audit, body = read_json(AUDIT_FILE, {}), ""
    for mois in sorted(audit, reverse=True)[:2]:
        m = audit[mois]
        utiles = sorted((n for n in m if m[n][2]), key=lambda n: (-m[n][2], -m[n][1]))[:40]
        bruit = sorted((n for n in m if m[n][0] >= 20 and not m[n][1]), key=lambda n: -m[n][0])
        rows = "".join(f"<tr><td>{esc(n)}</td><td>{m[n][0]}</td><td>{m[n][1]}</td><td>{m[n][2]}</td></tr>" for n in utiles)
        y, mm = mois.split("-")
        body += (f'<h2>{MOIS[int(mm) - 1].capitalize()} {y}</h2><div class="list"><table><tr><th>Source</th><th>Lus</th><th>Retenus</th><th>Publiés</th></tr>{rows}</table></div>'
                 + (f'<p class="cap" style="margin-top:12px">Beaucoup d\'articles lus mais aucun retenu, à retirer peut-être : {esc(", ".join(bruit))}.</p>' if bruit else ""))
    body = ('<header><h1>Bilan des sources</h1><p class="meta">Celles qui apportent vraiment quelque chose, et celles qui font du bruit.</p>'
            f'<nav class="nav"><a href="index.html">Retour à la dernière édition</a></nav></header>{body}')
    (ROOT / "sources.html").write_text(page("Bilan des sources", body), encoding="utf-8")


def build_site():
    JOURS.mkdir(exist_ok=True)
    editions = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in DIGESTS.glob("????-??-??.json")}
    days = sorted({p.stem for p in DIGESTS.glob("????-??-??.md")} | set(editions), reverse=True)
    rows = []
    for iso in days:
        if iso in editions:
            ed = editions[iso]
            (JOURS / f"{iso}.html").write_text(render(ed, prefix="../"), encoding="utf-8")
            n = len(ed["fiches"])
        else:
            n = len(re.findall(r"^### ", (DIGESTS / f"{iso}.md").read_text(encoding="utf-8"), re.M))
        rows.append(f'<li class="days"><a href="jours/{iso}.html">{date_fr(iso)}<span>{n} fiches</span></a></li>')
    if editions:
        (ROOT / "index.html").write_text(render(editions[max(editions)]), encoding="utf-8")
    page_dossiers()
    page_sources()
    body = ('<header><h1>Éditions précédentes</h1><nav class="nav"><a href="index.html">Retour à la dernière édition</a></nav></header>'
            f'<ul class="list" style="margin-top:16px">{"".join(rows)}</ul>')
    (ROOT / "archives.html").write_text(page("Éditions précédentes", body), encoding="utf-8")


if __name__ == "__main__":
    build_site()
