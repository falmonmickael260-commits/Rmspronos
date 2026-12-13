# Bandeau au-dessus du menu

Les deux exemples durent 7,2 secondes en boucle, sans son. La version ordinateur mesure 1 920 × 120 px. La version mobile mesure 780 × 144 px et s’affiche jusqu’à 700 px de largeur.

Pour les afficher, copier les deux fichiers dans le dossier `static` à la racine du site, puis redémarrer le service.

```sh
cp bannieres/banner.mp4 bannieres/banner-mobile.mp4 static/
```

Le site détecte les fichiers au démarrage. Il affiche la version ordinateur seule si la version mobile manque. Pour masquer le bandeau, déplacer les deux fichiers hors de `static` puis redémarrer.

Pour remplacer la création, conserver les noms, exporter en MP4 H.264 et garder le contenu important à distance du bouton de pause, à droite. Le bandeau est décoratif. Toute information essentielle doit aussi figurer en texte dans la page. La vidéo reste en pause lorsque la réduction des animations est activée.
