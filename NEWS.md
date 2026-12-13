# Veille et publication des actualités

Le journal présente le football, le tennis, le basket et le hockey sur glace. La sélection livrée dans [news_seed.json](news_seed.json) a été vérifiée le 13 décembre 2026. Le détail des contrôles figure dans [SOURCES.md](SOURCES.md).

## Publier depuis l’administration

1. Ouvrir **Administration → Actualités**. La veille recueille les titres et les liens en arrière-plan. Au premier chargement, revenir sur la page après quelques secondes. Une période sans sujet admissible peut laisser cette liste vide.
2. Choisir **Vérifier la source**. Lire la publication originale. Contrôler sa langue, sa discipline, son auteur, ses faits et sa date initiale. En cas d’ambiguïté, de doublon éditorial ou de lien inaccessible, choisir **Écarter**.
3. Relever le jour de publication en heure de Paris. La date de détection par GDELT peut différer de la date de parution. Le champ reste donc vide pour cette source.
4. Reformuler fidèlement le titre en français (10 à 150 caractères) et rédiger un résumé original (40 à 400 caractères). Vérifier les noms, les scores et les dates avant de choisir **Publier l’article**. L’affichage change dès la prochaine consultation.

Le site associe les illustrations locales à la discipline. Il ne récupère ni photos, ni descriptifs, ni texte intégral des éditeurs dans sa base. La détection par mots-clés sert au tri. Seule la relecture permet de confirmer les faits, la langue et le classement. Les sources web ne sont jamais publiées sans décision d’un administrateur.

## Collecte et droits

Le flux actif est [GDELT Article List](https://data.gdeltproject.org/gdeltv3/gal/feed.rss). Sa [documentation](https://blog.gdeltproject.org/announcing-the-gdelt-article-list-rss-feed/) décrit une fenêtre glissante de quinze minutes. Les [conditions de The GDELT Project](https://www.gdeltproject.org/about.html#termsofuse) autorisent notamment l’usage commercial des données du projet avec attribution et lien. Conserver le crédit vers [The GDELT Project](https://www.gdeltproject.org/) dans le journal et l’administration. Ces conditions ne confèrent aucun droit sur les textes et images des journaux cités.

Le serveur interroge le flux de GDELT, sans parcourir les pages des éditeurs. Une liste de domaines francophones ou de rubriques en français, des indices linguistiques et la détection des sports limitent les propositions. La couverture dépend des publications indexées pendant la fenêtre de collecte.

Aucun flux direct de presse n’est activé par défaut. Pour en ajouter, vérifier les droits de veille, de stockage et d’utilisation commerciale auprès de l’éditeur. Voir par exemple les [conditions de franceinfo](https://www.franceinfo.fr/cgu.html). Définir ensuite `NEWS_FEEDS` avec le chemin absolu d’un fichier JSON privé, hors du dossier statique et du dépôt. Il contient un tableau de dix objets au maximum. Chaque objet associe `url` à l’adresse HTTPS du flux autorisé et `authorized` au booléen `true`. Le serveur n’accepte que les domaines de `OUTLETS` dans [news.py](news.py), un flux RSS 2.0 UTF-8 déclarant le français et des liens issus du même domaine. Les redirections sont refusées. Éviter les secrets dans les URL.

## Exploitation

| Variable | Comportement |
| --- | --- |
| `NEWS_DB` | Base SQLite distincte des comptes. Par défaut, `news.db` dans le même dossier que `DATABASE`. Prévoir un volume persistant privé avec droit d’écriture et sauvegardes. |
| `NEWS_AUTO` | Par défaut, la première consultation de l’accueil, du journal ou de la veille démarre une collecte en arrière-plan, au plus une fois par quart d’heure. La valeur `0` coupe ce lancement automatique. |
| `NEWS_FEEDS` | Chemin facultatif de la configuration des flux supplémentaires autorisés. |

Pour une veille régulière même sans visites, définir `NEWS_AUTO=0` sur le serveur et exécuter `python3 news.py` toutes les quinze minutes depuis le répertoire du projet, avec les mêmes variables et le même compte système. Cette commande respecte le délai entre deux collectes, partagé entre processus. Si aucun flux ne répond, la commande signale l’échec et les publications restent intactes.

Les propositions sont dédoublonnées par lien et titre normalisé. Les 40 plus récentes sont visibles dans l’administration. Les propositions non traitées expirent après sept jours. Le filtre des refus conserve la clé de dédoublonnage pendant soixante jours après la détection. Les articles publiés restent en base. Le journal réunit les dernières publications validées et la sélection locale, par jour décroissant, avec douze entrées maximum par discipline. En cas d’indisponibilité de la base, seule la sélection locale reste visible.

## Vérification

Depuis le dossier du projet, lancer les tests isolés sans réseau.

```sh
python3 -m unittest discover -s tests -p test_news.py -v
```

Le contrôle réel du 13 décembre 2026 a fourni deux propositions de Ligue 1. Elles sont restées dans une base de test séparée. Le volume de résultats varie selon le moment de consultation.
