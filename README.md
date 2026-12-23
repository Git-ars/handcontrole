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

Ou en balayant l'air avec un doigt, comme sur un écran tactile :

- **Lève l'index seul**, les autres doigts repliés, et marque un court arrêt devant la caméra.
- **Balaie d'un geste vif** vers le haut pour descendre, vers le bas pour remonter. La page garde de l'élan puis ralentit.
- **Ramène le doigt** aussitôt et recommence : ce retour ne compte pas. Pour changer de sens, attends une seconde.
- **Pince** pour arrêter la page dans son élan.

Chaque suivi s'active ou se désactive séparément. Quand les deux sont actifs, la main passe avant les yeux, qui
attendent une seconde après que tu as lâché la page.

## Installer et lancer

1. Installe [Python](https://www.python.org/downloads/) 3.10 ou plus récent si tu ne l'as pas.
2. Double-clique sur `lancer.bat`. La première fois, il télécharge ce qu'il faut (quelques minutes).
3. L'application s'ouvre, et un raccourci **HandControle** apparaît sur le Bureau : utilise-le les fois suivantes.
4. Suis le calibrage : fixe chaque point, cela prend environ 25 secondes. Il est gardé pour les fois suivantes.
5. Ouvre ton document, clique dedans et laisse la souris posée dessus, n'importe où.

## La fenêtre

- **Ce que voit la caméra** : l'image en miroir, avec tes iris cerclés et le squelette de tes mains. Le trait entre le
  pouce et l'index devient vert quand le programme pense que tu pinces, et toute la main quand tu tiens la page. L'index devient vert quand il est prêt à balayer.
- **Où le programme pense que tu regardes** : un petit écran avec les zones qui font défiler. Les pointillés sont la
  limite au-delà de laquelle tu regardes ailleurs. Le côté gauche ou droit est moins précis que la hauteur.
- **Les réglages** agissent tout de suite et sont retenus. « Réglages par défaut » les remet comme au départ, sans toucher
  au calibrage.

Tu peux réduire la fenêtre pendant que tu lis, le défilement continue. La fermer quitte le programme.

## Mettre à jour

L'application cherche une nouvelle version sur GitHub à chaque lancement et l'affiche en bas de la fenêtre. Rien ne
s'installe sans cliquer sur « Installer et redémarrer ». Les réglages et le calibrage sont gardés.

Pour publier une version : changer `__version__` dans `handcontrole/__init__.py` sur la branche par défaut. Si les tests
passent, GitHub la publie tout seul.

## Commandes

| Raccourci | Bouton | Effet |
|---|---|---|
| Ctrl+Alt+P | Pause / Reprendre | Arrête ou reprend le défilement |
| Ctrl+Alt+Y | Yeux : oui / non | Active ou désactive le suivi des yeux |
| Ctrl+Alt+M | Mains : oui / non | Active ou désactive le suivi des mains |
| Ctrl+Alt+R | Recentrer | Corrige un petit décalage (fixe le point au centre) |
| Ctrl+Alt+C | Calibrer | Refait le calibrage, si tu changes de place ou d'éclairage |
| | Réglages | Affiche la fenêtre |
| Ctrl+Alt+Q | Quitter | Ferme le programme |

Les boutons − et + du bandeau changent la vitesse des yeux et celle des mains (pincement et balayage ensemble). Tous ces choix sont retenus pour la fois
suivante. Le calibrage ne sert qu'aux yeux : avec les mains seules, il n'est pas demandé.

Pour déplacer le bandeau, fais-le glisser en le tenant ailleurs que sur un bouton. Contre un côté de l'écran il
devient vertical, contre le haut ou le bas il devient horizontal. Sa place est retenue.

**Masquer** réduit le bandeau à un petit bouton ☰, qui se déplace aussi. Clique dessus pour tout réafficher. Sa couleur
indique l'état : vert quand ça défile, orange en pause ou quand quelque chose empêche de défiler.

La jauge du bandeau montre où le programme pense que tu regardes. Les deux traits sont les limites des zones.

## Régler

| Problème | Réglage à changer |
|---|---|
| Descend trop tôt pendant la lecture | augmenter « Descendre quand je regarde sous » ou l'attente |
| Ne descend pas assez facilement | baisser « Descendre quand je regarde sous » |
| Remonte tout seul | baisser « Remonter quand je regarde au-dessus de » |
| Défile encore quand tu regardes ailleurs | baisser « Tolérance autour de l'écran » |
| Affiche « Tu regardes ailleurs » à tort | recentrer, sinon augmenter la tolérance |
| Trop rapide ou trop lent | « Vitesse », ou − et + du bandeau |
| La page part dans le mauvais sens avec la main | « Inverser le sens de la main » |
| Un balayage défile trop ou pas assez | « Vitesse en balayant » |
| La page défile quand tu bouges le doigt sans le vouloir | décocher « Balayer avec l'index levé » |
| Le pincement n'est pas reconnu | augmenter « Écart des doigts pour pincer » |
| La page est attrapée sans pincer | baisser « Écart des doigts pour pincer » |
| Un logiciel ne défile pas | « Défiler par crans » |
| Mauvaise webcam | « Caméra » |

Les choix sont dans `%APPDATA%\handcontrole\reglages.json`. S'il est abîmé, le programme remet les
réglages par défaut et garde l'ancien dans `reglages-abime.json`. En cas de problème, `journal.txt`, à côté, contient les
erreurs des derniers lancements.

## Limites

- Une webcam ne voit pas quelle ligne tu lis, seulement à peu près quelle partie de l'écran.
- La caméra doit être au-dessus de l'écran principal, et le visage éclairé de face.
- Une seule main est suivie à la fois, pour réagir plus vite. Si les deux sont visibles, ce n'est pas toujours celle que tu voudrais.
- La main doit être visible en entier par la caméra. Une main posée sur le clavier ou la souris ne l'est pas.
- Windows empêche de faire défiler un logiciel lancé en administrateur.

## Vie privée

Les images sont analysées sur le PC, jamais enregistrées ni envoyées. Internet sert à l'installation, au
téléchargement des modèles de détection de Google et à la recherche de mises à jour sur GitHub. MediaPipe est figé en version 0.10.33,
car des versions plus récentes envoient des statistiques d'usage à Google.

## Tests

```
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest
```

Les versions de tous les outils sont figées dans `requirements.txt`, calculé à partir de `requirements.in`. La commande
pour les mettre à jour est écrite en haut du fichier.
