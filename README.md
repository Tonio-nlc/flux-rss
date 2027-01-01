# Veille

Une veille quotidienne sur la science, la technologie et ce qui change le monde, à lire sur https://tonio-nlc.github.io/flux-rss/

Chaque nuit, le script :

1. lit toutes les sources de `sources.yaml` et écarte les articles promotionnels ;
2. donne à chaque article une note d'impact de 1 à 5 ;
3. regroupe les meilleurs par sujet, sans reprendre ce qui a déjà été traité ;
4. écrit une fiche pour les sujets notés 4 ou 5, et une brève pour les sujets notés 3 ;
5. range chaque sujet de fond dans son dossier, pour suivre son évolution dans le temps ;
6. écrit la vue d'ensemble, le radar investissement et la rubrique légère (musique, mode, art, voitures, récits, produits pratiques), plus un bilan de la semaine le dimanche ;
7. publie le site et `feed.xml`.

## Garde-fous contre les erreurs

- L'IA n'a pas le droit d'écrire de mémoire l'état actuel des choses, et les chiffres clés absents des sources sont retirés.
- Le statut boursier vient du registre officiel américain (SEC), jamais de l'IA.
- Une deuxième IA compare chaque fiche à ses sources et corrige les écarts.
- Une nouvelle déjà publique depuis plus de 12 jours est écartée.

L'apparence du site est dans `assets/style.css`.

La géopolitique n'a droit à une fiche que pour un vrai tournant, une seule fois, avec le contexte historique.

## Ajouter ou retirer une source (depuis le téléphone)

1. Ouvre `sources.yaml` sur GitHub et touche le crayon.
2. **Ajouter** : copie une ligne, puis change `name`, `theme`, `type` et l'adresse. `site` suffit, le script cherche le flux tout seul.
3. **Suivre un sujet précis** : mets `query: "mots-clés en anglais"` à la place de l'adresse.
4. **Suivre les études médicales** : mets `pubmed: "recherche PubMed"`.
5. **Retirer** : efface la ligne, ou ajoute `active: false`.

Les sources en panne depuis 3 jours sont listées en bas de chaque édition, dans « Coulisses ».

## Régler la veille

Tout est dans `config.yaml` : nombre de fiches, plafonds par domaine, sévérité, titres à écarter, profil de lecture.

## Lancer à la main

Onglet **Actions**, « Digest quotidien », **Run workflow**.
