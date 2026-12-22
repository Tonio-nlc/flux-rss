# Veille IA

Chaque matin, ce repo :

1. lit les flux de toutes les sources de `sources.yaml` (labos, notes de version, praticiens, communautés, médias tech) ;
2. regroupe les articles par nouveauté et les note de 1 à 5 selon leur impact ;
3. écrit une fiche pour chaque nouveauté à fort impact : ce qui est nouveau, comment s'en servir, premiers retours, limites, angle vidéo, fiabilité ;
4. publie les fiches dans `feed.xml`, un flux RSS que tu lis dans Inoreader, et les archive dans `digests/`.

## Lire dans Inoreader

Dans Inoreader, ajoute un abonnement avec cette adresse :

`https://tonio-nlc.github.io/flux-rss/feed.xml`

(GitHub Pages doit être activé : Settings → Pages → Deploy from a branch → main → / (root) → Save.)

(Le repo doit être public pour qu'Inoreader puisse lire le flux. Tes clés restent privées dans les secrets.)

## Ajouter ou supprimer une source (depuis le téléphone)

1. Ouvre `sources.yaml` sur GitHub, puis touche le crayon (Edit).
2. **Ajouter** : copie une ligne existante et change `name`, `site`, `theme`, `origin` et `line`. Le champ `feed` est facultatif : sans lui, le script trouve le flux tout seul.
3. **Supprimer** : efface la ligne, ou mets `active: false` pour une pause.
4. Commit. La modification sera prise en compte dès le digest suivant.

Les sources dont le flux est introuvable sont listées en bas de chaque digest.

## Régler le digest

- `profil_lecteur` : décris en quelques lignes ce qui t'intéresse ou pas. L'IA s'en sert pour choisir les sujets.
- `quotas` : nombre de fiches par thème.
- `profondeur` : thèmes en fiches longues (700-1000 mots) ou moyennes (400-600). Les autres sont courtes.
- `medias_exclus` : médias jamais utilisés.

Dans `config.yaml`, tu peux régler le nombre de fiches par thème (`quotas`), les règles anti-bulle (`min_sources`, `min_origins`, `min_lines`) et le fournisseur d'IA (`provider: gemini` gratuit, ou `anthropic` payant avec le secret `ANTHROPIC_API_KEY`).

## Lancer à la main

Onglet **Actions** → « Digest quotidien » → **Run workflow**.

## Secrets nécessaires

Dans Settings → Secrets and variables → Actions :

- `GEMINI_API_KEY` (clé gratuite sur aistudio.google.com)
- `RESEND_API_KEY` et `DIGEST_EMAIL` : facultatifs, seulement si tu veux aussi recevoir le digest par mail
