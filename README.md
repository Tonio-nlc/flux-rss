# Veille

Une veille quotidienne sur la science, la technologie et ce qui change le monde, à lire sur https://tonio-nlc.github.io/flux-rss/

Chaque nuit, le script :

1. lit les 330 sources de `sources.yaml` et écarte les articles promotionnels ;
2. donne à chaque article une note d'impact de 1 à 5 ;
3. regroupe les meilleurs par sujet, sans reprendre ce qui a déjà été traité ;
4. écrit une fiche pour les sujets notés 4 ou 5, et une brève pour les sujets notés 3 ;
5. écrit la vue d'ensemble et le radar investissement, puis publie le site et `feed.xml`.

La géopolitique n'a droit à une fiche que pour un vrai tournant, une seule fois, avec le contexte historique.

## Ajouter ou retirer une source (depuis le téléphone)

1. Ouvre `sources.yaml` sur GitHub et touche le crayon.
2. **Ajouter** : copie une ligne, puis change `name`, `theme`, `type` et l'adresse. `site` suffit, le script cherche le flux tout seul.
3. **Suivre un sujet précis** : mets `query: "mots-clés en anglais"` à la place de l'adresse.
4. **Retirer** : efface la ligne, ou ajoute `active: false`.

Les sources en panne depuis 3 jours sont listées en bas de chaque édition, dans « Coulisses ».

## Régler la veille

Tout est dans `config.yaml` : nombre de fiches, plafonds par domaine, sévérité, titres à écarter, profil de lecture.

## Lancer à la main

Onglet **Actions**, « Digest quotidien », **Run workflow**.
