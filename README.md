# handcontrole

Fait défiler un document avec les yeux ou les mains, grâce à la webcam, sans toucher la souris.
Fonctionne sous Windows avec tout logiciel qui réagit à la molette : lecteur PDF, navigateur, Word...

Avec les yeux :

- **Regarde vers le bas de l'écran** : le document descend, de plus en plus vite à mesure que ton regard descend.
- **Regarde tout en haut de l'écran** : le document remonte, le plus vite quand tu regardes la caméra.
- **Lis normalement** entre les deux : rien ne bouge.
- **Regarde ailleurs** que l'écran : rien ne bouge non plus.

Avec une main, gauche ou droite :

- **Pince** le pouce et l'index devant la caméra : tu attrapes la page.
- **Bouge la main** en pinçant : la page la suit, comme sur un téléphone. Main vers le haut, le document descend.
- **Ouvre les doigts** : tu lâches la page. Replace la main et pince à nouveau pour continuer.

Chaque suivi s'active ou se désactive séparément. Quand les deux sont actifs, la main passe avant les yeux, qui
attendent une seconde après que tu as lâché la page.

## Installer et lancer

1. Installe [Python](https://www.python.org/downloads/) 3.10 ou plus récent si tu ne l'as pas.
2. Double-clique sur `lancer.bat`. La première fois, il télécharge ce qu'il faut (quelques minutes).
3. Suis le calibrage : fixe chaque point, cela prend environ 25 secondes. Il est gardé pour les fois suivantes.
4. Ouvre ton document, clique dedans et laisse la souris posée dessus, n'importe où.

## Commandes

| Raccourci | Bouton | Effet |
|---|---|---|
| Ctrl+Alt+P | Pause / Reprendre | Arrête ou reprend le défilement |
| Ctrl+Alt+Y | Yeux : oui / non | Active ou désactive le suivi des yeux |
| Ctrl+Alt+M | Mains : oui / non | Active ou désactive le suivi des mains |
| Ctrl+Alt+R | Recentrer | Corrige un petit décalage (fixe le point au centre) |
| Ctrl+Alt+C | Calibrer | Refait le calibrage, si tu changes de place ou d'éclairage |
| Ctrl+Alt+Q | Quitter | Ferme le programme |

Les boutons − et + du bandeau changent la vitesse des yeux et celle des mains. Tous ces choix sont retenus pour la fois
suivante. Le calibrage ne sert qu'aux yeux : avec les mains seules, il n'est pas demandé.

Pour déplacer le bandeau, fais-le glisser en le tenant ailleurs que sur un bouton. Contre un côté de l'écran il
devient vertical, contre le haut ou le bas il devient horizontal. Sa place est retenue.

**Masquer** réduit le bandeau à un petit bouton ☰, qui se déplace aussi. Clique dessus pour tout réafficher. Sa couleur
indique l'état : vert quand ça défile, orange en pause ou quand quelque chose empêche de défiler.

La jauge du bandeau montre où le programme pense que tu regardes. Les deux traits sont les limites des zones.

## Régler

Le fichier `%APPDATA%\handcontrole\reglages.json` est lu au démarrage. Les hauteurs vont de 0 (haut de l'écran) à 1 (bas).

| Problème | Réglage à changer |
|---|---|
| Descend trop tôt pendant la lecture | augmenter `seuil_bas` (0.60) ou `delai_bas` (0.4 s) |
| Ne descend pas assez facilement | baisser `seuil_bas` |
| Remonte tout seul | baisser `seuil_haut` (0.12) |
| Défile encore quand tu regardes ailleurs | baisser `marge_ecran` (0.15) |
| Affiche « Tu regardes ailleurs » à tort | recentrer, sinon augmenter `marge_ecran` |
| Trop rapide ou trop lent | boutons − et + du bandeau. Pour les yeux, `vitesse_max` (250) et `vitesse_min` (15, au bord de la zone) |
| La page part dans le mauvais sens avec la main | `main_inversee` à `true` |
| Le pincement n'est pas reconnu | augmenter `seuil_pince` (0.35) |
| La page est attrapée sans pincer | baisser `seuil_pince` |
| Un logiciel ne défile pas | `pas_molette` à 120 |
| Mauvaise webcam | `camera` à 1, 2... |

## Limites

- Une webcam ne voit pas quelle ligne tu lis, seulement à peu près quelle partie de l'écran.
- La caméra doit être au-dessus de l'écran principal, et le visage éclairé de face.
- La main doit être visible en entier par la caméra. Une main posée sur le clavier ou la souris ne l'est pas.
- Windows empêche de faire défiler un logiciel lancé en administrateur.

## Vie privée

Les images sont analysées sur le PC, jamais enregistrées ni envoyées. Internet sert seulement à l'installation
et au téléchargement des modèles de détection de Google au premier lancement. MediaPipe est figé en version 0.10.33,
car des versions plus récentes envoient des statistiques d'usage à Google.

## Tests

```
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest
```
