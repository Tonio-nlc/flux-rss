"""Flux RSS intelligent : collecte → regroupement par sujet → fiches critiques → mail.

Usage :
    python digest.py            # exécution normale (GitHub Actions)
    python digest.py --dry-run  # collecte seule, sans IA ni mail (pour tester les sources)
"""
import hashlib
import json
import os
import re
import sys
import time
import html
import datetime as dt
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin

import feedparser
import markdown
import requests
import yaml

ROOT = Path(__file__).parent
CACHE_FILE = ROOT / "state" / "feeds_cache.json"
DIGEST_DIR = ROOT / "digests"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
HEADERS = {"User-Agent": UA, "Accept-Language": "fr,en;q=0.8"}

THEME_LABELS = {
    "geopolitique": "Géopolitique et conflits",
    "economie": "Économie et commerce international",
    "chine": "Chine",
    "russie": "Russie et espace post-soviétique",
    "tech": "Tech et industrie",
    "science_histoire": "Science et histoire",
    "quotidien": "Vie quotidienne",
    "idees": "Idées et réflexion",
    "serendipite": "Sérendipité",
}

USAGE = {"input": 0, "output": 0}


# ───────────────────────── chargement ─────────────────────────

def load_yaml(name):
    with open(ROOT / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_sources():
    raw = load_yaml("sources.yaml")["sources"]
    out = []
    for s in raw:
        if not s or s.get("active") is False:
            continue
        if s.get("theme") not in THEME_LABELS:
            print(f"! thème inconnu pour {s.get('name')} : {s.get('theme')}")
            continue
        out.append(s)
    return out


def load_cache():
    if CACHE_FILE.exists():
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    return {}


def save_cache(cache):
    CACHE_FILE.parent.mkdir(exist_ok=True)
    CACHE_FILE.write_text(json.dumps(cache, indent=1, ensure_ascii=False), encoding="utf-8")


# ───────────────────────── collecte ─────────────────────────

def http_get(url, timeout=20):
    return requests.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True)


def parse_feed(url):
    try:
        r = http_get(url)
        if r.status_code >= 400:
            return None
        f = feedparser.parse(r.content)
        if f.entries:
            return f
    except Exception:
        pass
    return None


def discover_feed(site):
    """Cherche l'adresse du flux à partir de la page d'accueil du site."""
    candidates = []
    try:
        r = http_get(site)
        if r.status_code < 400:
            for m in re.finditer(r"<link[^>]+>", r.text[:300000], re.I):
                tag = m.group(0)
                if re.search(r"application/(rss|atom)\+xml", tag, re.I):
                    href = re.search(r'href=["\']([^"\']+)', tag, re.I)
                    if href:
                        candidates.append(urljoin(r.url, html.unescape(href.group(1))))
    except Exception:
        pass
    base = site.rstrip("/")
    candidates += [base + p for p in ("/feed", "/feed/", "/rss", "/rss.xml", "/feed.xml",
                                      "/atom.xml", "/index.xml", "/rss/")]
    seen = set()
    for c in candidates:
        if c in seen:
            continue
        seen.add(c)
        if parse_feed(c):
            return c
    return None


def google_news_url(site):
    from urllib.parse import urlparse, quote
    u = urlparse(site)
    target = (u.netloc.replace("www.", "") + u.path).rstrip("/")
    lang = "fr" if any(x in target for x in (".fr", "/fr")) else "en-US"
    gl, ceid = ("FR", "FR:fr") if lang == "fr" else ("US", "US:en")
    return (f"https://news.google.com/rss/search?q={quote('site:' + target)}+when:2d"
            f"&hl={lang}&gl={gl}&ceid={ceid}")


def entry_time(e):
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        t = e.get(key)
        if t:
            return dt.datetime(*t[:6], tzinfo=dt.timezone.utc)
    return None


def clean(text, n=400):
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(re.sub(r"\s+", " ", text)).strip()
    return text[:n]


def collect_source(src, cache, cfg, since):
    name = src["name"]
    url = src.get("feed") or cache.get(name)
    feed = parse_feed(url) if url else None
    if not feed and src.get("site") and not (url or "").startswith("https://news.google.com"):
        found = discover_feed(src["site"])
        if found:
            url, feed = found, parse_feed(found)
    if not feed and src.get("site"):
        # Dernier recours : les articles du site indexés par Google Actualités
        url = google_news_url(src["site"])
        feed = parse_feed(url) or feedparser.parse(b"")   # vide = rien de neuf, pas une panne
    if feed is None:
        return name, None, []
    items = []
    for e in feed.entries:
        t = entry_time(e)
        if t and t < since:
            continue
        if not t and len(items) >= 3:   # sans date : on n'en garde que quelques-uns
            continue
        link = e.get("link")
        title = clean(e.get("title"), 200)
        if not link or not title:
            continue
        items.append({
            "source": name, "theme": src["theme"], "origin": src.get("origin", "?"),
            "line": src.get("line", "?"), "state": bool(src.get("state")),
            "pair": src.get("pair"),
            "title": title, "link": link,
            "summary": clean(e.get("summary") or e.get("description"), 400),
            "time": t.isoformat() if t else None,
        })
        if len(items) >= cfg["max_items_per_source"]:
            break
    return name, url, items


def collect(sources, cfg):
    cache = load_cache()
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=cfg["window_hours"])
    items, broken = [], []
    with ThreadPoolExecutor(max_workers=12) as ex:
        results = list(ex.map(lambda s: collect_source(s, cache, cfg, since), sources))
    for (name, url, its), src in zip(results, sources):
        if url is None:
            broken.append(name)
        else:
            if not src.get("feed") and "news.google.com" not in url:
                cache[name] = url
            items.extend(its)
    save_cache(cache)
    seen, uniq = set(), []
    for it in items:
        key = it["link"].split("?")[0] if "news.google.com" not in it["link"] else it["title"]
        if key not in seen:
            seen.add(key)
            uniq.append(it)
    for i, it in enumerate(uniq):
        it["id"] = i
    return uniq, broken


# ───────────────────────── IA ─────────────────────────

GEMINI = "https://generativelanguage.googleapis.com/v1beta"
_RESOLVED = {}


def gemini_models():
    r = requests.get(f"{GEMINI}/models?pageSize=200",
                     headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=30)
    r.raise_for_status()
    return [m["name"].split("/", 1)[1] for m in r.json().get("models", [])
            if "generateContent" in m.get("supportedGenerationMethods", [])]


def resolve_model(name, role):
    """Si le nom configuré n'existe plus, prend le modèle Flash (ou Flash-Lite) le plus récent."""
    if name in _RESOLVED:
        return _RESOLVED[name]
    try:
        names = gemini_models()
    except Exception:
        return name
    if name in names:
        _RESOLVED[name] = name
        return name
    want_lite = role == "tri"
    cands = [n for n in names if "flash" in n and ("lite" in n) == want_lite
             and not any(x in n for x in ("image", "tts", "audio", "live", "exp"))]
    cands.sort(key=lambda n: [int(x) if x.isdigit() else 0 for x in re.findall(r"\d+", n)], reverse=True)
    choice = cands[0] if cands else name
    print(f"(modèle {name} introuvable, utilisation de {choice})")
    _RESOLVED[name] = choice
    return choice


def call_gemini(model, system, prompt, max_tokens, json_mode):
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.4}}
    if json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"
    r = requests.post(f"{GEMINI}/models/{model}:generateContent", json=body, timeout=150,
                      headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    if r.status_code == 429:
        raise RateLimited(r.text[:200])
    r.raise_for_status()
    data = r.json()
    meta = data.get("usageMetadata", {})
    USAGE["input"] += meta.get("promptTokenCount", 0)
    USAGE["output"] += meta.get("candidatesTokenCount", 0)
    parts = data["candidates"][0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


def call_anthropic(model, system, prompt, max_tokens):
    import anthropic
    msg = anthropic.Anthropic().messages.create(
        model=model, max_tokens=max_tokens, system=system,
        messages=[{"role": "user", "content": prompt}])
    USAGE["input"] += msg.usage.input_tokens
    USAGE["output"] += msg.usage.output_tokens
    return "".join(b.text for b in msg.content if b.type == "text")


FALLBACK = {"on": False}


class RateLimited(Exception):
    pass


def ai(cfg, role, system, prompt, max_tokens, json_mode=False):
    """role = 'tri' ou 'fiches'. Gère les quotas gratuits : attente, puis repli sur le modèle de tri."""
    provider = cfg.get("provider", "gemini")
    if role == "fiches" and FALLBACK.get("on"):
        role = "tri"
    model = cfg["models"][provider][role]
    for attempt in range(6):
        try:
            if provider == "anthropic":
                return call_anthropic(model, system, prompt, max_tokens)
            return call_gemini(resolve_model(model, role), system, prompt, max_tokens, json_mode)
        except RateLimited as e:
            print(f"! quota atteint sur {model} ({e}), pause 65 s…")
            time.sleep(65)
            if attempt >= 1 and role == "fiches":
                model, role = cfg["models"][provider]["tri"], "tri"
                FALLBACK["on"] = True
                print(f"  → repli sur {model} pour le reste du digest")
        except Exception as e:
            print(f"! appel IA échoué ({e}), nouvel essai…")
            time.sleep(20)
            if attempt >= 1 and role == "fiches":
                model, role = cfg["models"][provider]["tri"], "tri"
                FALLBACK["on"] = True
                print(f"  → repli sur {model} pour le reste du digest")
    raise RuntimeError("L'API d'IA ne répond pas.")


def parse_json(text):
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)) if m else {}


CLUSTER_SYSTEM = """Tu es l'éditeur d'un digest d'information exigeant, destiné à un lecteur qui veut \
comprendre le monde en confrontant les sources. Tu reçois une liste d'articles des dernières 24 heures.

Ta tâche :
1. Regroupe les articles qui traitent du MÊME événement ou du même sujet précis (pas juste du même pays).
2. Pour les thèmes geopolitique, economie, chine, russie, tech, science_histoire : retourne les groupes \
importants, y compris ceux à une seule source s'ils sont vraiment significatifs.
3. Pour les thèmes quotidien, idees, serendipite : retourne les articles individuels les plus \
intéressants (6 maximum par thème). Pour quotidien, privilégie les tests, conseils pratiques et produits \
réellement nouveaux ; écarte les promotions, bons plans et rumeurs.
4. Écarte : faits divers sans portée, sport, people, publicité, articles purement promotionnels.
5. Sois exhaustif : vise 25 à 45 sujets au total, tous thèmes confondus. Un même sujet doit réunir TOUS les articles qui en parlent, quelle que soit la source.
6. Note l'importance de 1 à 5 : 5 = événement majeur aux conséquences durables ; 1 = anecdotique.

Réponds UNIQUEMENT en JSON :
{"topics": [{"title": "titre court en français", "theme": "<thème>", "items": [ids], "importance": 1-5}]}"""


def cluster(items, cfg):
    lines = [f'{it["id"]} | {it["theme"]} | {it["source"]} | {it["title"]} | {it["summary"][:160]}'
             for it in items]
    prompt = "Articles (id | thème de la source | source | titre | résumé) :\n" + "\n".join(lines)
    out = ai(cfg, "tri", CLUSTER_SYSTEM, prompt, 16000, json_mode=True)
    topics = parse_json(out).get("topics", [])
    by_id = {it["id"]: it for it in items}
    clean_topics = []
    for t in topics:
        its = [by_id[i] for i in t.get("items", []) if i in by_id]
        if its and t.get("theme") in THEME_LABELS:
            t["articles"] = its
            clean_topics.append(t)
    return clean_topics


def select(topics, cfg):
    multi = set(cfg["multi_source_themes"])
    for t in topics:
        arts = t["articles"]
        t["n_sources"] = len({a["source"] for a in arts})
        t["n_origins"] = len({a["origin"] for a in arts})
        t["n_lines"] = len({a["line"] for a in arts})
        t["multi_ok"] = (t["n_sources"] >= cfg["min_sources"] and t["n_origins"] >= cfg["min_origins"]
                         and t["n_lines"] >= cfg["min_lines"])
        t["score"] = t.get("importance", 1) * 2 + min(t["n_sources"], 6)
    chosen = []
    for theme, quota in cfg["quotas"].items():
        pool = [t for t in topics if t["theme"] == theme]
        if theme in multi:
            pool = [t for t in pool if t["multi_ok"]]
        pool.sort(key=lambda t: t["score"], reverse=True)
        chosen += pool[:quota]
    return chosen


def fetch_text(url, max_words):
    if "news.google.com" in url:
        return ""
    try:
        import trafilatura
        r = http_get(url, timeout=20)
        if r.status_code >= 400:
            return ""
        text = trafilatura.extract(r.text) or ""
        words = text.split()
        return " ".join(words[:max_words])
    except Exception:
        return ""


FICHE_SYSTEM = """Tu écris une fiche d'un digest d'information pour un lecteur exigeant qui veut \
penser par lui-même. Langue : français. Ton : clair, neutre, dense, sans jargon inutile.

RÈGLES ABSOLUES
- Chaque affirmation factuelle est suivie de la source entre crochets : [1], [2]…
- N'utilise QUE ce que disent les sources fournies. Si une info manque, dis-le. N'invente rien.
- Une source marquée « voix d'État » exprime une POSITION OFFICIELLE : écris « selon le gouvernement X » \
ou « position officielle », jamais comme un fait établi.
- Si une source n'a fourni que son titre et son résumé (texte complet indisponible), tiens-en compte.
- Distingue toujours ce qui est établi (confirmé par plusieurs sources indépendantes) de ce qui est affirmé.
- Pas de conclusion moralisatrice, pas d'avis personnel.

FORMAT de chaque fiche (Markdown, 180 à 300 mots, intertitres en gras, aucun titre #)
"""

FORMAT_MULTI = """**En bref** : 2 phrases.
**Ce qui est établi** : les faits sur lesquels les sources concordent.
**Les versions en présence** : qui dit quoi, en nommant la source et son angle.
**Le meilleur argument de chaque côté** : la version la plus solide de chaque thèse (steelman), pas une caricature.
**Autres explications possibles** : 1 ou 2 lectures alternatives plausibles.
**Ce qui trancherait** : la donnée ou l'événement à surveiller pour savoir qui a raison.
**Alerte rhétorique** : seulement si une source utilise un langage chargé, un chiffre sans source ou un sophisme notable (sinon omets cette ligne).
**Ta question** : une question pour que le lecteur examine son propre a priori."""

FORMAT_SINGLE = """**En bref** : 2 phrases.
**L'idée ou l'info clé** : ce qu'il faut retenir, concrètement.
**Ce qui la soutient** : arguments, preuves ou données avancés.
**Limites et objections** : la meilleure objection possible, et ce que la source ne dit pas.
**Ta question** : une question pour aller plus loin."""

FORMAT_PRODUIT = """**En bref** : 2 phrases.
**Ce que ça change concrètement** : pour la vie quotidienne.
**Statut** : « Validé » UNIQUEMENT si la source rapporte un test en laboratoire indépendant ou si deux \
sources concordantes l'ont testé ; sinon « À surveiller » ou « Promesse non vérifiée ». Explique pourquoi.
**Limites** : prix, contraintes, ce qui n'est pas encore prouvé.
**Pour qui** : à qui c'est vraiment utile."""


def prepare(topic, cfg):
    """Récupère les textes et construit la consigne d'une fiche."""
    arts = topic["articles"][:cfg["max_articles_per_fiche"]]
    with ThreadPoolExecutor(max_workers=5) as ex:
        texts = list(ex.map(lambda a: fetch_text(a["link"], cfg["max_words_per_article"]), arts))
    blocks = []
    for i, (a, txt) in enumerate(zip(arts, texts), 1):
        tag = " · voix d'État" if a["state"] else ""
        body = txt if txt else f"(texte complet indisponible) {a['summary']}"
        blocks.append(f"[{i}] {a['source']} ({a['origin']}, {a['line']}{tag})\n"
                      f"Titre : {a['title']}\n{body}")
    pairs = {a["pair"] for a in arts if a.get("pair")} - {a["source"] for a in arts}
    if len(arts) > 1:
        fmt = FORMAT_MULTI
    elif topic["theme"] == "quotidien":
        fmt = FORMAT_PRODUIT
    else:
        fmt = FORMAT_SINGLE
    note = ""
    if pairs:
        note = (f"\nNote : la ou les sources habituellement opposées ({', '.join(pairs)}) n'ont pas "
                "traité ce sujet ; signale en une phrase que le contrepoint manque.")
    topic["_arts"] = arts
    topic["_prompt"] = (f"Sujet : {topic['title']}\n\nFormat attendu :\n{fmt}{note}\n\nSources "
                        "(numérotées pour CETTE fiche uniquement) :\n\n" + "\n\n---\n\n".join(blocks))


def render(topic, text):
    arts = topic["_arts"]
    refs = "\n".join(f"{i}. [{a['source']} — {a['title']}]({a['link']})" for i, a in enumerate(arts, 1))
    angle = ""
    if len(arts) > 1:
        angle = (f"*{topic['n_sources']} sources · {topic['n_origins']} pays · "
                 f"{topic['n_lines']} lignes éditoriales*\n\n")
    return f"### {topic['title']}\n\n{angle}{text.strip()}\n\n<small>\n\n{refs}\n\n</small>\n"


def write_fiches(topics, cfg):
    """Écrit les fiches par paquets pour rester dans les quotas gratuits."""
    with ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(lambda t: prepare(t, cfg), topics))
    size = cfg.get("fiches_per_call", 4)
    out = {}
    for b in range(0, len(topics), size):
        batch = topics[b:b + size]
        prompt = (f"Écris {len(batch)} fiches indépendantes. Commence chaque fiche par une ligne "
                  "exactement de la forme ===FICHE n=== (n = numéro du sujet), sans titre ensuite.\n\n"
                  + "\n\n".join(f"########## SUJET {k} ##########\n{t['_prompt']}"
                                  for k, t in enumerate(batch, 1)))
        try:
            text = ai(cfg, "fiches", FICHE_SYSTEM, prompt, 6000 * len(batch))
        except Exception as e:
            print(f"! paquet de fiches raté : {e}")
            continue
        chunks = re.split(r"^\s*=+\s*FICHE\s*(\d+)\s*=+\s*$", text, flags=re.M)
        found = {int(chunks[i]): chunks[i + 1] for i in range(1, len(chunks) - 1, 2)}
        for k, t in enumerate(batch, 1):
            if found.get(k, "").strip():
                out.setdefault(t["theme"], []).append(render(t, found[k]))
            else:
                print(f"! fiche manquante : {t['title']}")
        if b + size < len(topics):
            time.sleep(cfg.get("pause_between_calls", 15))
    return out


# ───────────────────────── sortie ─────────────────────────

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]


FEED_FILE = ROOT / "feed.xml"
FEED_STATE = ROOT / "state" / "feed_items.json"


def update_feed(fiches_by_theme, broken, cfg, keep_today=False):
    """Publie les fiches comme un flux RSS (feed.xml) à lire dans Inoreader ou n'importe quel lecteur."""
    from email.utils import format_datetime
    old = json.loads(FEED_STATE.read_text(encoding="utf-8")) if FEED_STATE.exists() else []
    now = dt.datetime.now(dt.timezone.utc)
    today = dt.date.today().isoformat()
    new, k = [], 0
    for theme in THEME_LABELS:
        for fiche in fiches_by_theme.get(theme, []):
            first, _, rest = fiche.partition("\n")
            title = first.lstrip("# ").strip()
            link = re.search(r"\]\((https?://[^)]+)\)", rest)
            new.append({"title": f"{THEME_LABELS[theme]} · {title}",
                        "html": markdown.markdown(rest, extensions=["extra"]),
                        "link": link.group(1) if link else "",
                        "guid": f"{today}-" + hashlib.sha1(title.encode()).hexdigest()[:12],
                        "date": format_datetime(now - dt.timedelta(minutes=k))})
            k += 1
    if broken:
        new.append({"title": "Maintenance · sources sans flux trouvé",
                    "html": "<p>À corriger ou retirer dans sources.yaml : " + html.escape(", ".join(broken)) + "</p>",
                    "link": "", "guid": f"{today}-maintenance",
                    "date": format_datetime(now - dt.timedelta(minutes=k + 1))})
    items = (new + [o for o in old if keep_today or not o["guid"].startswith(today)])[:cfg.get("feed_max_items", 200)]
    FEED_STATE.parent.mkdir(exist_ok=True)
    FEED_STATE.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    esc = lambda s: html.escape(s or "", quote=False)
    xml_items = "".join(
        f"<item><title>{esc(i['title'])}</title><link>{esc(i['link'])}</link>"
        f"<guid isPermaLink=\"false\">{esc(i['guid'])}</guid><pubDate>{i['date']}</pubDate>"
        f"<description><![CDATA[{i['html'].replace(']]>', ']]&gt;')}]]></description></item>\n"
        for i in items)
    FEED_FILE.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
        "<title>Flux intelligent</title><link>https://tonio-nlc.github.io/flux-rss/</link>"
        "<description>Digest critique multi-sources</description><language>fr</language>\n"
        + xml_items + "</channel></rss>\n", encoding="utf-8")


def build_digest(fiches_by_theme, n_items, n_sources, broken):
    today = dt.date.today()
    date_fr = f"{today.day} {MOIS[today.month - 1]} {today.year}"
    n_fiches = sum(len(v) for v in fiches_by_theme.values())
    parts = [f"# Digest du {date_fr}\n",
             f"{n_fiches} sujets retenus sur {n_items} articles de {n_sources} sources.\n"]
    for theme in THEME_LABELS:
        if fiches_by_theme.get(theme):
            parts.append(f"\n## {THEME_LABELS[theme]}\n")
            parts += fiches_by_theme[theme]
    if broken:
        parts.append("\n---\n\n**Sources sans flux trouvé** (à corriger dans sources.yaml) : "
                     + ", ".join(broken) + "\n")
    parts.append(f"\n<small>Usage IA : {USAGE['input']:,} tokens en entrée, "
                 f"{USAGE['output']:,} en sortie.</small>\n")
    return date_fr, n_fiches, "\n".join(parts)


EMAIL_CSS = """body{font-family:-apple-system,Segoe UI,Roboto,sans-serif;max-width:680px;margin:auto;
padding:16px;color:#1f2933;line-height:1.55;font-size:16px}h1{font-size:24px}h2{font-size:20px;
color:#2a5d84;border-bottom:1px solid #d9e2ec;padding-bottom:4px;margin-top:32px}h3{font-size:17px;
margin-bottom:4px}small{color:#616e7c;font-size:13px}a{color:#2a5d84}"""


def send_email(subject, md_text):
    key, to = os.environ.get("RESEND_API_KEY"), os.environ.get("DIGEST_EMAIL")
    if not key or not to:
        print("(pas de clé Resend ou d'adresse : mail non envoyé)")
        return
    body = markdown.markdown(md_text, extensions=["extra"])
    page = f"<html><head><style>{EMAIL_CSS}</style></head><body>{body}</body></html>"
    r = requests.post("https://api.resend.com/emails",
                      headers={"Authorization": f"Bearer {key}"},
                      json={"from": "Flux RSS <onboarding@resend.dev>", "to": [to],
                            "subject": subject, "html": page}, timeout=30)
    print("Mail :", r.status_code, r.text[:200])


def main():
    if "--rebuild-feed" in sys.argv:      # régénère feed.xml depuis state/, sans collecte ni IA
        update_feed({}, [], load_yaml("config.yaml"), keep_today=True)
        return
    dry = "--dry-run" in sys.argv
    cfg = load_yaml("config.yaml")
    sources = load_sources()
    print(f"{len(sources)} sources actives")
    items, broken = collect(sources, cfg)
    print(f"{len(items)} articles collectés, {len(broken)} sources sans flux : {broken}")
    if dry:
        per = {}
        for it in items:
            per[it["source"]] = per.get(it["source"], 0) + 1
        for name, n in sorted(per.items(), key=lambda x: -x[1]):
            print(f"  {n:3d}  {name}")
        return
    if not items:
        print("Aucun article : arrêt.")
        return
    topics = cluster(items, cfg)
    chosen = select(topics, cfg)
    print(f"{len(topics)} sujets détectés, {len(chosen)} retenus")
    fiches_by_theme = write_fiches(chosen, cfg)
    date_fr, n, md_text = build_digest(fiches_by_theme, len(items), len(sources) - len(broken), broken)
    DIGEST_DIR.mkdir(exist_ok=True)
    (DIGEST_DIR / f"{dt.date.today().isoformat()}.md").write_text(md_text, encoding="utf-8")
    update_feed(fiches_by_theme, broken, cfg)
    send_email(f"{cfg['email_subject_prefix']} du {date_fr} — {n} sujets", md_text)


if __name__ == "__main__":
    main()
