# Journal sportif automatique

Avec `python app.py`, une tâche en arrière-plan démarre avec le serveur et relève les sources toutes les 15 minutes, même sans visite. Au premier démarrage ou après une coupure de plus de 30 minutes, le serveur tente aussi de récupérer les liens récents dans les archives GDELT des deux dernières heures. La dernière vérification ayant joint au moins une source apparaît en heure de Paris. Elle peut réussir sans qu’une nouvelle actualité soit disponible. Le contenu d’un onglet visible est vérifié toutes les deux minutes. Le site conserve le sport sélectionné et évite de remplacer une liste qui contient le lien actif.

L’accueil montre la dernière actualité de chaque sport. Le journal regroupe jusqu’à 12 entrées par discipline, de la plus récente à la plus ancienne. Les filtres permettent de consulter séparément le football, le tennis, le basket et le hockey sur glace.

## Sources et tri

- Les liens de presse proviennent du [flux RSS de GDELT](https://data.gdeltproject.org/gdeltv3/gal/feed.rss). Le serveur utilise une liste de domaines, des indices linguistiques et la discipline détectée. Un sujet récent, daté, classé sans ambiguïté et conforme aux filtres est affiché avec son titre et un lien direct vers le média. La mention « Repéré le » indique la date du flux, qui peut différer de la première publication. Les descriptifs et les images du média ne sont pas repris. Les titres en attente de relecture restent privés.
- Les brèves de résultats sont générées en français à partir des scores marqués comme terminés dans les tableaux publics ESPN. Les compétitions suivies sont la Ligue 1, la Premier League, la Ligue des champions, la NBA, la NHL et les simples des circuits ATP et WTA. La date est celle du début du match en heure de Paris. Chaque collecte retient jusqu’à trois pages récentes par compétition, avec un résultat par page. En tennis, un même lien peut donc correspondre au dernier match terminé du tournoi. Une correction peut mettre à jour une brève automatique. Le site ne modifie aucun pronostic, résultat de pari ou mouvement de bankroll.
- Les articles publiés par l’équipe et [la sélection locale](news_seed.json) restent disponibles. Les illustrations sont celles du site. Les doublons sont filtrés par adresse et par titre normalisé.

La couverture dépend des sources. Le point d’accès ESPN est public, sans garantie de stabilité. La [documentation de GDELT](https://blog.gdeltproject.org/announcing-the-gdelt-article-list-rss-feed/) décrit une fenêtre glissante de quinze minutes. Conserver les liens et crédits. Les [conditions de GDELT](https://www.gdeltproject.org/about.html#termsofuse) ne s’étendent pas aux contenus des éditeurs. Vérifier les droits de diffusion commerciale auprès des fournisseurs avant une exploitation payante.

## Administration

Dans **Administration → Actualités**, les éléments visibles sont regroupés sous **En ligne automatiquement**. Ouvrir un élément pour vérifier sa source, le retirer ou publier une version rédigée par l’équipe. Les autres sujets sont regroupés dans **À vérifier avant publication**. Pour un article rédigé, contrôler la date initiale à la source, saisir un titre de 10 à 150 caractères et un résumé original de 40 à 400 caractères en français.

Le retrait est pris en compte à la prochaine lecture. Un refus est mémorisé pendant 60 jours à compter du repérage. Les propositions non traitées expirent après 7 jours et les brèves automatiques après 14 jours. Les articles de la rédaction restent en base. Une indisponibilité ponctuelle des sources laisse le journal consultable.

## Configuration

| Variable | Comportement |
| --- | --- |
| `NEWS_DB` | Base SQLite distincte des comptes, par défaut `news.db` à côté de `DATABASE`. Prévoir un volume persistant privé avec droit d’écriture et sauvegardes. |
| `NEWS_AUTO` | La valeur `0` coupe la collecte en arrière-plan. Un serveur WSGI qui importe le module sans appeler `run()` peut démarrer `news.start()` ou utiliser la collecte à la première visite. |
| `NEWS_FEEDS` | Chemin facultatif d’un fichier JSON privé pour les flux supplémentaires autorisés. |

Pour ajouter des flux dont les droits de diffusion ont été vérifiés, fournir un tableau de dix objets au maximum. Chaque objet associe `url` à une adresse HTTPS et `authorized` au booléen `true`. Les domaines sont limités à la liste de [news.py](news.py). Les flux RSS 2.0 doivent être en UTF-8 et déclarer le français. Les liens doivent appartenir au même domaine. Aucune redirection HTTP n’est suivie.

La commande `python news.py` exécute une collecte ponctuelle et respecte le même délai SQLite. Les tests isolés se lancent avec `python -m unittest discover -s tests -v`.
