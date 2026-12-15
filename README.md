# Flux RSS intelligent

Chaque matin, ce repo :

1. lit les flux de toutes les sources de `sources.yaml` ;
2. regroupe les articles par sujet, puis garde seulement les sujets couverts par des angles différents (pays et lignes éditoriales) ;
3. écrit une fiche critique par sujet (faits établis, versions en présence, steelman, ce qui trancherait) ;
4. t'envoie le digest par mail et l'archive dans `digests/`.

## Ajouter ou supprimer une source (depuis le téléphone)

1. Ouvre `sources.yaml` sur GitHub, puis touche le crayon (Edit).
2. **Ajouter** : copie une ligne existante et change `name`, `site`, `theme`, `origin` et `line`. Le champ `feed` est facultatif : sans lui, le script trouve le flux tout seul.
3. **Supprimer** : efface la ligne, ou mets `active: false` pour une pause.
4. Commit. La modification sera prise en compte dès le digest suivant.

Les sources dont le flux est introuvable sont listées en bas de chaque digest.

## Régler le digest

Dans `config.yaml`, tu peux régler le nombre de fiches par thème (`quotas`), les règles anti-bulle (`min_sources`, `min_origins`, `min_lines`) et le fournisseur d'IA (`provider: gemini` gratuit, ou `anthropic` payant avec le secret `ANTHROPIC_API_KEY`).

## Lancer à la main

Onglet **Actions** → « Digest quotidien » → **Run workflow**.

## Secrets nécessaires

Dans Settings → Secrets and variables → Actions :

- `GEMINI_API_KEY` (clé gratuite sur aistudio.google.com)
- `RESEND_API_KEY`
- `DIGEST_EMAIL`
