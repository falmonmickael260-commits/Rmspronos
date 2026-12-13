# Mise en service de RmsPronos

## Essai local

Utiliser Python 3.11 ou plus récent sur Linux avec les fuseaux horaires IANA installés. Depuis la racine du site, dans un terminal privé, exécuter les commandes suivantes.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
export BIND_HOST=127.0.0.1
python app.py admin
python app.py
```

La commande `admin` crée un administrateur. Sur une installation neuve, la répéter avant le lancement pour ajouter un second rédacteur avec une adresse distincte. Choisir un mot de passe unique de 12 à 256 caractères pour chacun. Aucun identifiant n’est livré. Ouvrir <http://localhost:3000/connexion> puis <http://localhost:3000/admin>. Les tests Flask utilisent leurs propres bases temporaires.

## Déploiement et mise à jour

1. Arrêter l’ancienne instance et sauvegarder séparément le code et les bases hors ligne. Vérifier la restauration sur une copie. Conserver les données dans un dossier persistant hors de `static/`, accessible uniquement au compte système dédié au site.
2. Préparer l’environnement Python sur la nouvelle version. Configurer les variables suivantes dans le gestionnaire de services ou de secrets. L’application lit les variables du processus. Un fichier `.env` seul ne suffit pas.
3. Vérifier que `DATABASE` pointe sur le bon fichier avant le premier démarrage. Si le fichier manque, SQLite crée une base vide. L’application complète le schéma et les index au démarrage sans effacer les anciens pronostics, comptes ou suivis. Utiliser une seule instance Waitress avec un disque local.
4. Démarrer `python app.py` sous supervision avec le dossier du site comme répertoire de travail. Placer Waitress derrière un proxy HTTPS. Fermer son port à Internet. L’exemple ci-dessous suppose un proxy sur la même machine.
5. Contrôler le parcours de connexion, le journal, les abonnements, la confidentialité des pronostics et la lecture de la bankroll. Vérifier les URL du sitemap, les images de partage et l’absence d’erreurs dans les journaux. Pour revenir en arrière, arrêter le service et restaurer ensemble la version et les sauvegardes correspondantes.

| Variable | Exemple ou valeur par défaut |
| --- | --- |
| `DATABASE` | `/srv/rms/data/rms.db`. Par défaut `rms.db` dans le répertoire de travail. |
| `NEWS_DB` | `/srv/rms/data/news.db`. Par défaut `news.db` à côté de la base principale. Utiliser un fichier distinct et le sauvegarder également. |
| `SITE_URL` | `https://sport.example`, à remplacer par le domaine exact, sans chemin. Active les cookies sécurisés, HSTS et la validation de l’hôte. |
| `HTTPS` | `1` derrière HTTPS. Le réglage reste disponible sans `SITE_URL`. |
| `SECRET_KEY` | Secret stable facultatif, au moins 32 caractères aléatoires. Le générer avec `python -c "import secrets; print(secrets.token_hex(32))"` dans un terminal privé. Par défaut, la clé change au redémarrage, ce qui invalide les sessions. |
| `BIND_HOST` et `PORT` | `127.0.0.1` et `3000` derrière un proxy local. Par défaut l’écoute se fait sur `0.0.0.0:3000`. |
| `TRUSTED_PROXY` | `127.0.0.1` si le proxy unique se connecte depuis cette IP et remplace `X-Forwarded-For`. Sans réglage, les clients d’un proxy partagent la limite de 15 tentatives de connexion ou inscription sur 10 minutes. |
| `NEWS_AUTO` | `0` pour arrêter la veille automatique en arrière-plan. Les articles vérifiés restent consultables. |
| `NEWS_FEEDS` | Chemin absolu du fichier privé des flux additionnels autorisés. Voir la documentation éditoriale. |

Exemple de bloc Nginx pour le serveur HTTPS du domaine choisi, après configuration des certificats et redirection des accès HTTP.

```nginx
location / {
    client_max_body_size 9m;
    proxy_pass http://127.0.0.1:3000;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_cache off;
}
```

Ajouter une limitation des requêtes en amont et rejeter tout autre nom d’hôte au proxy. Vérifier que `/robots.txt` déclare le bon `/sitemap.xml`. Sans `SITE_URL`, les liens absolus sont produits uniquement sur les hôtes locaux reconnus. Les pages HTML personnalisées sont exclues du cache. Les ressources versionnées sont réutilisables un an. Redémarrer le service à chaque changement des fichiers statiques, y compris les bannières MP4 facultatives.

## Exploitation

- La veille récupère des sujets. La rédaction valide le titre, la date et le résumé avant publication dans **Administration → Actualités**. Une indisponibilité du flux ne doit pas conduire à supprimer `news.db`. Le lot livré dans `news_seed.json` sert également de repli.
- Conserver les sauvegardes chiffrées, les clés, les bases et les fichiers de configuration hors du dépôt. Surveiller les erreurs applicatives, le stockage et les mises à jour des dépendances.
- Avant ouverture commerciale, compléter les mentions légales, la politique de confidentialité et les conditions de vente. Évaluer les obligations liées aux jeux d’argent dans les pays visés. L’âge reste déclaré par l’utilisateur. Le site ne prélève aucun paiement et ne place aucun pari. La validation des adresses, la récupération par e-mail et l’authentification multifacteur restent à intégrer ou à assurer par un service adapté.

## Migration de la galerie

Lors de la première mise à jour d’une base V5 sur Railway avec chemin absolu, l’application crée et vérifie une copie SQLite locale avant l’ajout de la table des tickets. Pour le chemin de production actuel, il s’agit de `/data/rms.db.before-tickets`. Cette copie contient les données personnelles présentes lors de la migration. Protéger le volume, appliquer la politique de conservation et prévoir une sauvegarde indépendante du volume. La copie locale ne permet pas de récupérer un volume perdu. Pour revenir au code V5, la table supplémentaire est ignorée. Une restauration de la copie ferait perdre les changements ultérieurs.
