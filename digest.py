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
    "sante": "Santé",
    "voyage": "Voyage et mobilité",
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


LAST_SEARCH = {"links": []}
SEARCH_STATS = {"demandée": 0, "refusée": 0, "utilisée": 0}


def call_gemini(model, system, prompt, max_tokens, json_mode, search=False):
    body = {"systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": max_tokens, "temperature": 0.4}}
    if json_mode:
        body["generationConfig"]["responseMimeType"] = "application/json"
    if search:
        body["tools"] = [{"google_search": {}}]
    r = requests.post(f"{GEMINI}/models/{model}:generateContent", json=body, timeout=180,
                      headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    if search:
        SEARCH_STATS["demandée"] += 1
    if search and r.status_code in (400, 403, 429):
        SEARCH_STATS["refusée"] += 1
        SEARCH_STATS["dernier_refus"] = f"{r.status_code} {r.text[:160]}"
        # recherche web refusée sur ce modèle ou quota de recherche épuisé : on refait sans
        print(f"(recherche web indisponible : {r.status_code}, fiche écrite sans)")
        return call_gemini(model, system, prompt, max_tokens, json_mode, search=False)
    if r.status_code == 429:
        raise RateLimited(r.text[:200])
    r.raise_for_status()
    data = r.json()
    LAST_SEARCH["links"] = []
    gm = data["candidates"][0].get("groundingMetadata", {}) if data.get("candidates") else {}
    for ch in gm.get("groundingChunks", []):
        web = ch.get("web") or {}
        if web.get("uri"):
            LAST_SEARCH["links"].append((web.get("title") or "source web", web["uri"]))
    if LAST_SEARCH["links"]:
        SEARCH_STATS["utilisée"] += 1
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


def ai(cfg, role, system, prompt, max_tokens, json_mode=False, search=False):
    """role = 'tri' ou 'fiches'. Gère les quotas gratuits : attente, puis repli sur le modèle de tri."""
    provider = cfg.get("provider", "gemini")
    if role == "fiches" and FALLBACK.get("on"):
        role = "tri"
    model = cfg["models"][provider][role]
    for attempt in range(6):
        try:
            if provider == "anthropic":
                return call_anthropic(model, system, prompt, max_tokens)
            return call_gemini(resolve_model(model, role), system, prompt, max_tokens, json_mode, search)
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


CLUSTER_SYSTEM = """Tu es le rédacteur en chef d'un digest qui ne garde que le SIGNAL, pas le bruit. \
Tu reçois les articles des dernières 24 heures, le profil du lecteur et les sujets déjà traités ces derniers jours.

ÉTAPE 1 — REGROUPER
Regroupe les articles qui traitent du MÊME événement ou de la MÊME information précise. Un sujet réunit TOUS \
les articles qui en parlent. Ne fusionne JAMAIS des informations distinctes sous une étiquette générale : deux \
infos différentes = deux sujets. Le titre nomme l'événement précis (qui, quoi, où), pas une catégorie.

ÉTAPE 2 — NOTER L'IMPACT (de 1 à 5), sans complaisance
5 = change la donne : décision, rupture ou révélation qui modifie durablement un rapport de force, un marché, \
une règle, une technologie ou ce que le lecteur peut faire (accord majeur, nouvelle loi, sanction, \
krach, percée scientifique confirmée, changement de cap d'une grande puissance).
4 = développement réellement nouveau et important, avec des conséquences au-delà de la journée, ou info \
directement exploitable par le lecteur (opportunité, risque, décision à prendre).
3 = notable mais sans conséquence claire ; bon pour une brève.
2 = suite routinière d'une histoire en cours : une frappe de plus, un bilan de plus, une déclaration \
attendue, un incident sans effet sur la trajectoire. C'est du BRUIT, même si c'est grave et même si \
le thème intéresse le lecteur.
1 = anecdotique, local, people, fait divers.
Un sujet déjà traité ces derniers jours ne vaut 4 ou 5 QUE s'il y a un développement nouveau qui change \
la situation. Le thème ne donne aucun point : la guerre en Ukraine ou le Proche-Orient n'ont pas de place \
réservée. Un jour sans rien de majeur sur un thème = aucun sujet à 4 sur ce thème.

ÉTAPE 3 — POUR CHAQUE SUJET
- "theme" : geopolitique, economie, chine, russie, tech, science_histoire, sante, voyage, quotidien, idees, serendipite
- "impact" : 1 à 5
- "pourquoi" : une phrase qui dit ce que ça change concrètement (vide si impact ≤ 2)
- "resume" : une phrase factuelle qui résume l'info
- "recherche" : 3 à 6 mots-clés EN ANGLAIS pour retrouver d'autres articles sur ce sujet
Règles par thème :
- quotidien : uniquement ce qui peut concrètement servir au lecteur (argent, droits, logement, santé \
pratique, outils testés). Ce qui ne concerne qu'une autre région ou d'autres personnes = impact 1.
- voyage : visas, exemptions, PVT, visas nomades, règles d'entrée, résidence et citoyenneté, fiscalité \
des expatriés, vrais bons plans de vols au départ de la France. Le reste = impact 1.
- serendipite : du créatif et du stimulant (art, design, architecture, inventions, idées étonnantes). Note \
son intérêt intellectuel de 1 à 5. Pas de nécrologie ni d'actualité.
- idees : essais et débats de fond ; note leur pouvoir d'éclairer l'actualité.
Écarte partout : faits divers, sport, people, publicité. Vise 25 à 45 sujets au total.

Réponds UNIQUEMENT en JSON :
{"topics": [{"title": "...", "theme": "...", "items": [ids], "impact": 1-5, "pourquoi": "...", \
"resume": "...", "recherche": "..."}]}"""


def cluster(items, cfg):
    lines = [f'{it["id"]} | {it["theme"]} | {it["source"]} | {it["title"]} | {it["summary"][:160]}'
             for it in items]
    recent = load_recent()
    recent_txt = "\n".join(f"- {r['date']} : {r['title']}" for r in recent) or "(aucun)"
    prompt = (f"Profil du lecteur :\n{cfg.get('profil_lecteur', '')}\n\n"
              f"Sujets déjà traités ces derniers jours :\n{recent_txt}\n\n"
              "Articles (id | thème de la source | source | titre | résumé) :\n" + "\n".join(lines))
    out = ai(cfg, "tri", CLUSTER_SYSTEM, prompt, 16000, json_mode=True)
    topics = parse_json(out).get("topics", [])
    by_id = {it["id"]: it for it in items}
    clean_topics = []
    for t in topics:
        its = [by_id[i] for i in t.get("items", []) if i in by_id]
        if its and t.get("theme") in THEME_LABELS:
            t["articles"] = its
            t["importance"] = int(t.get("impact", t.get("importance", 1)) or 1)
            clean_topics.append(t)
    return clean_topics


RECENT_FILE = ROOT / "state" / "recent_topics.json"


def load_recent():
    if not RECENT_FILE.exists():
        return []
    limit = (dt.date.today() - dt.timedelta(days=7)).isoformat()
    return [r for r in json.loads(RECENT_FILE.read_text(encoding="utf-8")) if r["date"] >= limit]


def save_recent(chosen):
    today = dt.date.today().isoformat()
    old = [r for r in load_recent() if r["date"] != today]
    new = [{"date": today, "title": t["title"]} for t in chosen]
    RECENT_FILE.parent.mkdir(exist_ok=True)
    RECENT_FILE.write_text(json.dumps(new + old, ensure_ascii=False, indent=1), encoding="utf-8")


def select(topics, cfg):
    """Classement global par impact. Les quotas par thème sont des plafonds, jamais des cases à remplir."""
    multi = set(cfg["multi_source_themes"])
    seuils = cfg.get("importance_min", {})
    seuil_global = seuils.get("defaut", 4)
    for t in topics:
        arts = t["articles"]
        t["n_sources"] = len({a["source"] for a in arts})
        t["n_origins"] = len({a["origin"] for a in arts})
        t["n_lines"] = len({a["line"] for a in arts})
        t["multi_ok"] = (t["n_sources"] >= cfg["min_sources"] and t["n_origins"] >= cfg["min_origins"]
                         and t["n_lines"] >= cfg["min_lines"])
        t["score"] = t["importance"] * 10 + min(t["n_sources"], 8)
    eligible = []
    for t in topics:
        if t["importance"] < seuils.get(t["theme"], seuil_global):
            continue
        if t["theme"] in multi and not t["multi_ok"] and t["importance"] < 5:
            continue
        eligible.append(t)
    eligible.sort(key=lambda t: t["score"], reverse=True)
    chosen, per_theme = [], {}
    for t in eligible:
        cap = cfg["quotas"].get(t["theme"], 1)
        if per_theme.get(t["theme"], 0) >= cap or len(chosen) >= cfg.get("max_fiches", 10):
            continue
        chosen.append(t)
        per_theme[t["theme"]] = per_theme.get(t["theme"], 0) + 1
    ids = {id(t) for t in chosen}
    breves = [t for t in topics if id(t) not in ids and t["importance"] >= cfg.get("breves_impact_min", 3)
              and t["theme"] not in ("serendipite",)]
    breves.sort(key=lambda t: t["score"], reverse=True)
    return chosen, breves[:cfg.get("max_breves", 12)]


def google_news_search(query, lang="en"):
    """Couverture complémentaire gratuite : titres et extraits d'autres médias sur le même sujet."""
    from urllib.parse import quote
    hl, gl, ceid = ("fr", "FR", "FR:fr") if lang == "fr" else ("en-US", "US", "US:en")
    url = f"https://news.google.com/rss/search?q={quote(query)}+when:3d&hl={hl}&gl={gl}&ceid={ceid}"
    f = parse_feed(url)
    return f.entries if f else []


def enrich(topic, cfg):
    q = (topic.get("recherche") or "").strip()
    if not q:
        return []
    excl = cfg.get("medias_exclus", [])
    known = {a["source"].lower() for a in topic["articles"]}
    extra, seen = [], set()
    for e in google_news_search(q, "en") + google_news_search(q, "fr"):
        src = (e.get("source") or {}).get("title", "") if isinstance(e.get("source"), dict) else ""
        title = clean(e.get("title"), 200)
        if not src or src.lower() in known or src in seen:
            continue
        if any(x.split(".")[0] in src.lower().replace(" ", "") for x in excl):
            continue
        seen.add(src)
        extra.append(f"- {src} : {title}")
        if len(extra) >= cfg.get("couverture_complementaire", 10):
            break
    return extra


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


FICHE_SYSTEM = """Tu écris un article d'un digest d'information pour un lecteur exigeant qui veut \
se faire sa propre idée. Langue : français. Tu tutoies le lecteur. Ton : clair, précis, vivant, \
sans remplissage ni jargon inutile. Écris en paragraphes rédigés (pas de liste à puces sauf pour \
les versions en présence), intertitres en gras, aucun titre #.

RÈGLES ABSOLUES
- Les faits sur l'événement lui-même viennent des sources fournies, suivis de leur numéro : [1], [2]…
- La « couverture complémentaire » donne les titres d'autres médias sur le sujet : sers-t'en pour \
repérer d'autres angles et les mentionner en nommant le média, sans inventer ce que dit l'article.
- N'invente jamais de chiffre, de prix, de date ni de citation. Ne prétends jamais avoir vérifié \
quelque chose que tu n'as pas vu.
- Pour le CONTEXTE (historique, acteurs, enjeux), tu peux t'appuyer sur des connaissances générales \
solides et largement admises, mais jamais pour inventer un chiffre, une citation ou un fait récent.
- Une source marquée « voix d'État » exprime une POSITION OFFICIELLE : écris « selon le gouvernement X », \
jamais comme un fait établi.
- Distingue toujours ce qui est confirmé par plusieurs sources indépendantes de ce qui est seulement affirmé.
- Développe chaque position avec ses vrais arguments, assez pour que le lecteur puisse juger lui-même. \
Pas de conclusion moralisatrice, pas d'avis personnel.
"""

FORMAT_LONG = """Longueur : 800 à 1100 mots. Structure :
**En bref** : 3 ou 4 phrases sur ce qui se passe.
**Pourquoi ça compte** : ce que ça change vraiment, pour qui, à quel horizon ; qui y gagne, qui y perd. \
Si en réalité ça ne change pas grand-chose, dis-le franchement.
**Contexte** : d'où vient la situation, les acteurs, leurs intérêts, ce qui s'est passé avant. \
C'est la partie qui permet de comprendre ; ne répète pas l'En bref.
**Les faits** : ce qui s'est passé précisément, avec dates, chiffres et déclarations. Signale ce qui \
est confirmé et ce qui ne l'est pas.
**Les versions en présence** : une puce par acteur ou camp, avec son raisonnement développé et la source.
**Le meilleur argument de chaque côté** : la version la plus solide de chaque thèse (steelman), en \
quelques phrases chacune, pas une caricature.
**Angles morts et autres lectures** : ce que les sources ne disent pas, et 1 ou 2 explications alternatives.
**Ce qui trancherait** : les données ou événements à surveiller pour savoir qui a raison.
**Pistes à creuser** : les opportunités ou les risques que ça peut ouvrir (secteurs, marchés, métiers, \
pays, compétences, décisions personnelles), présentés comme des pistes à vérifier, pas comme des conseils. \
Omets cette partie s'il n'y en a pas de sérieuse.
**Alerte rhétorique** : seulement si une source use d'un langage chargé, d'un chiffre sans source ou \
d'un sophisme notable (sinon omets cette partie).
**Ta question** : une question pour que tu examines ton propre a priori."""

FORMAT_MOYEN = """Longueur : 400 à 600 mots. Structure :
**En bref** : 2 ou 3 phrases.
**Pourquoi ça compte** : ce que ça change concrètement, et pour qui.
**Contexte** : ce qu'il faut savoir pour comprendre.
**L'idée ou les faits clés** : développés, avec les preuves ou données avancées.
**Objections et limites** : la meilleure objection possible, et ce que la source ne dit pas.
**Ta question** : une question pour aller plus loin."""

FORMAT_VOYAGE = """Longueur : 250 à 450 mots. Structure :
**En bref** : 2 phrases.
**Ce qui change concrètement** : conditions, dates d'entrée en vigueur, coûts, durées, pour qui \
(précise toujours si ça s'applique aux ressortissants français ou européens).
**Ce que ça t'ouvre** : l'opportunité concrète pour un jeune Français qui voyage, étudie ou veut s'installer.
**Pièges et limites** : conditions cachées, risques, ce qui n'est pas encore confirmé.
**À vérifier** : si ta recherche web a trouvé la page officielle (gouvernement, ambassade, consulat) qui \
confirme, dis-le et nomme-la. Sinon écris « Non vérifié » et indique où vérifier. N'affirme JAMAIS une \
confirmation que tu n'as pas vue. Si la source est un cabinet ou un vendeur de services (citoyenneté par \
investissement, fiscalité offshore), signale son intérêt commercial.
Si le sujet est un bon plan de vol annoncé par une source : prix, aéroport, dates et validité, en 4 ou 5 \
phrases au total. Ne donne JAMAIS d'estimation de prix ou d'itinéraire de ton propre chef."""

FORMAT_COURT_PRATIQUE = """Longueur : 150 à 250 mots. Structure :
**En bref** : 2 phrases.
**Ce que ça change pour toi** : concrètement, au quotidien.
**Statut** : « Validé » UNIQUEMENT si un test en laboratoire indépendant ou deux sources concordantes \
le confirment ; sinon « À surveiller » ou « Promesse non vérifiée ». Dis pourquoi.
**Limites** : prix, contraintes, ce qui n'est pas encore prouvé."""

FORMAT_COURT_CREATIF = """Longueur : 120 à 220 mots. Structure :
**En bref** : 2 phrases.
**Pourquoi c'est intéressant** : ce que ça a de surprenant, de beau ou de stimulant.
**Pour aller plus loin** : une piste (œuvre, idée, lecture) si elle découle naturellement du sujet."""


def depth(theme, cfg):
    d = cfg.get("profondeur", {})
    for level in ("long", "moyen"):
        if theme in d.get(level, []):
            return level
    return "court"


def prepare(topic, cfg):
    """Récupère les textes et construit la consigne d'une fiche."""
    level = "moyen" if topic["theme"] == "voyage" else depth(topic["theme"], cfg)
    n_max = cfg["max_articles_per_fiche"] if level == "long" else 4
    arts = topic["articles"][:n_max]
    words = cfg["max_words_per_article"] if level != "court" else 500
    with ThreadPoolExecutor(max_workers=6) as ex:
        texts = list(ex.map(lambda a: fetch_text(a["link"], words), arts))
    blocks = []
    for i, (a, txt) in enumerate(zip(arts, texts), 1):
        tag = " · voix d'État" if a["state"] else ""
        body = txt if txt else f"(texte complet indisponible) {a['summary']}"
        blocks.append(f"[{i}] {a['source']} ({a['origin']}, {a['line']}{tag})\n"
                      f"Titre : {a['title']}\n{body}")
    pairs = {a["pair"] for a in arts if a.get("pair")} - {a["source"] for a in arts}
    if topic["theme"] == "voyage":
        fmt = FORMAT_VOYAGE
    elif level == "long":
        fmt = FORMAT_LONG
    elif level == "moyen":
        fmt = FORMAT_MOYEN
    elif topic["theme"] == "serendipite":
        fmt = FORMAT_COURT_CREATIF
    else:
        fmt = FORMAT_COURT_PRATIQUE
    note = ""
    if pairs:
        note = (f"\nNote : la ou les sources habituellement opposées ({', '.join(pairs)}) n'ont pas "
                "traité ce sujet ; cherche leur point de vue si possible, sinon signale que le contrepoint manque.")
    if topic.get("pourquoi"):
        note += f"\nNote de la rédaction sur l'enjeu : {topic['pourquoi']}"
    topic["_arts"] = arts
    topic["_level"] = level
    extra = enrich(topic, cfg) if level != "court" else []
    if extra:
        note += "\n\nCouverture complémentaire (titres d'autres médias sur ce sujet) :\n" + "\n".join(extra)
    topic["_prompt"] = (f"Sujet : {topic['title']}\n\n{fmt}{note}\n\nSources "
                        "(numérotées pour cet article) :\n\n" + "\n\n---\n\n".join(blocks))


def render(topic, text, extra=()):
    arts = topic["_arts"]
    refs = "\n".join(f"{i}. [{a['source']} — {a['title']}]({a['link']})" for i, a in enumerate(arts, 1))
    seen, more = set(), []
    for title, uri in extra:
        if title not in seen:
            seen.add(title)
            more.append(f"- [{title}]({uri})")
    if more:
        refs += "\n\n**Recherche complémentaire** :\n\n" + "\n".join(more[:8])
    angle = ""
    if len(arts) > 1:
        angle = (f"*{topic['n_sources']} sources · {topic['n_origins']} pays · "
                 f"{topic['n_lines']} lignes éditoriales*\n\n")
    text = re.sub(r"^\s*={2,}.*?={2,}\s*$", "", text.strip(), flags=re.M).strip()
    return f"### {topic['title']}\n\n{angle}{text}\n\n<small>\n\n{refs}\n\n</small>\n"


def write_fiches(topics, cfg):
    """Une fiche par appel : plus long, avec recherche web pour les sujets de fond."""
    with ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(lambda t: prepare(t, cfg), topics))
    tokens = {"long": 9000, "moyen": 5000, "court": 2500}
    out = {}
    for k, t in enumerate(topics):
        search = cfg.get("recherche_web", False) and t["_level"] != "court"
        try:
            LAST_SEARCH["links"] = []
            text = ai(cfg, "fiches", FICHE_SYSTEM, t["_prompt"], tokens[t["_level"]], search=search)
        except Exception as e:
            print(f"! fiche ratée ({t['title']}) : {e}")
            continue
        excl = cfg.get("medias_exclus", [])
        links = [(ti, u) for ti, u in LAST_SEARCH["links"] if not any(x in ti.lower() for x in excl)]
        if text.strip():
            out.setdefault(t["theme"], []).append(render(t, text, links))
        else:
            print(f"! fiche vide : {t['title']}")
        if k + 1 < len(topics):
            time.sleep(cfg.get("pause_between_calls", 13))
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


def build_digest(fiches_by_theme, n_items, n_sources, broken, chosen=(), breves=()):
    today = dt.date.today()
    date_fr = f"{today.day} {MOIS[today.month - 1]} {today.year}"
    n_fiches = sum(len(v) for v in fiches_by_theme.values())
    parts = [f"# Digest du {date_fr}\n",
             f"{n_fiches} sujets à fort impact retenus sur {n_items} articles de {n_sources} sources.\n"]
    top = [t for t in chosen if t.get("pourquoi")][:3]
    if top:
        parts.append("\n## À retenir aujourd'hui\n")
        parts += [f"- **{t['title']}** — {t['pourquoi']}" for t in top]
    for theme in THEME_LABELS:
        if fiches_by_theme.get(theme):
            parts.append(f"\n## {THEME_LABELS[theme]}\n")
            parts += fiches_by_theme[theme]
    if breves:
        parts.append("\n## Les autres infos en bref\n")
        for t in breves:
            a = t["articles"][0]
            parts.append(f"- **{t['title']}** — {t.get('resume', '')} [{a['source']}]({a['link']})")
    parts.append("\n---\n")
    if broken:
        parts.append("\n**Sources sans flux trouvé** (à corriger dans sources.yaml) : "
                     + ", ".join(broken) + "\n")
    parts.append(f"\n<small>Recherche web : {SEARCH_STATS}</small>\n")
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
    if "--rebuild-site" in sys.argv:      # régénère le site depuis digests/, sans collecte ni IA
        from site_builder import build_site
        build_site()
        return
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
    chosen, breves = select(topics, cfg)
    print(f"{len(topics)} sujets détectés, {len(chosen)} retenus, {len(breves)} brèves")
    fiches_by_theme = write_fiches(chosen, cfg)
    save_recent(chosen)
    date_fr, n, md_text = build_digest(fiches_by_theme, len(items), len(sources) - len(broken), broken,
                                       chosen, breves)
    DIGEST_DIR.mkdir(exist_ok=True)
    (DIGEST_DIR / f"{dt.date.today().isoformat()}.md").write_text(md_text, encoding="utf-8")
    update_feed(fiches_by_theme, broken, cfg)
    from site_builder import build_site
    build_site()
    send_email(f"{cfg['email_subject_prefix']} du {date_fr} — {n} sujets", md_text)


if __name__ == "__main__":
    main()
