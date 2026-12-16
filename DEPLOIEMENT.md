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

La commande `admin` crée un administrateur. Sur une installation neuve, la répéter avant le lancement pour ajouter un second rédacteur avec une adresse distincte. Choisir un mot de passe unique de 7 à 256 caractères pour chacun. Aucun identifiant n’est livré. Ouvrir <http://localhost:3000/connexion> puis <http://localhost:3000/admin>. Les tests Flask utilisent leurs propres bases temporaires.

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

## Vérification des adresses

Dans Brevo, valider l’expéditeur et activer les e-mails transactionnels. Créer une clé API dédiée à RmsPronos. Dans Railway, ouvrir les variables du service de production, enregistrer les valeurs suivantes puis appliquer les changements.

| Nom | Valeur |
| --- | --- |
| `MAIL_FROM` | L’adresse validée dans Brevo, sans nom ni chevrons. |
| `BREVO_API_KEY` | La clé API Brevo, conservée dans les secrets Railway. |
| `SITE_URL` | L’origine HTTPS publique exacte, sans chemin. |

L’application utilise l’API HTTPS de Brevo. Les secrets ne vont ni dans le dépôt, ni dans les journaux, ni dans les messages d’assistance. Désactiver le suivi des clics pour les liens de vérification. Vérifier la réception sur une adresse contrôlée et la conservation de la partie après le signe #. L’e-mail contient aussi le lien complet à copier. Les tests du dépôt simulent l’envoi.

Sans configuration complète, seule la préinscription est ouverte. Une demande non envoyée expire en 48 heures. Le serveur lancé par `python app.py` traite les demandes en attente dès le démarrage puis toutes les minutes. Vérifier le journal transactionnel Brevo en cas de non-réception. Un refus HTTP est signalé sans données personnelles dans les journaux de l’application.

Chaque envoi crée un lien aléatoire valable une heure. Seule son empreinte est conservée dans SQLite. Un nouvel envoi réussi remplace le précédent. Les demandes sont limitées à un envoi par minute et quatre essais par demande. La visite du lien ne suffit pas à créer un compte. Le choix du mot de passe et la confirmation de majorité consomment le lien dans une transaction unique. Aucun compte antérieur n’est marqué comme vérifié par la migration.

## Proxy HTTPS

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

- Le journal relève les sources toutes les 15 minutes. La rédaction peut retirer ou enrichir les brèves automatiques dans **Administration → Actualités**. Voir [le fonctionnement du journal](NEWS.md). Une indisponibilité du flux ne doit pas conduire à supprimer `news.db`. Le lot livré dans `news_seed.json` sert également de repli.
- Conserver les sauvegardes chiffrées, les clés, les bases et les fichiers de configuration hors du dépôt. Surveiller les erreurs applicatives, le stockage et les mises à jour des dépendances.
- Avant ouverture commerciale, compléter les mentions légales, la politique de confidentialité et les conditions de vente. Évaluer les obligations liées aux jeux d’argent dans les pays visés. L’âge reste déclaré par l’utilisateur. Le site ne prélève aucun paiement et ne place aucun pari. La récupération par e-mail et l’authentification multifacteur restent à intégrer ou à assurer par un service adapté.

## Migration de la galerie

Lors de la première mise à jour d’une base V5 sur Railway avec chemin absolu, l’application crée et vérifie une copie SQLite locale avant l’ajout de la table des tickets. Pour le chemin de production actuel, il s’agit de `/data/rms.db.before-tickets`. Cette copie contient les données personnelles présentes lors de la migration. Protéger le volume, appliquer la politique de conservation et prévoir une sauvegarde indépendante du volume. La copie locale ne permet pas de récupérer un volume perdu. Pour revenir au code V5, la table supplémentaire est ignorée. Une restauration de la copie ferait perdre les changements ultérieurs.

## Invitations privées de l’équipe

La page privée `/invitation` permet à deux membres de l’équipe de créer leur propre compte administrateur. Les invitations sont liées chacune à une adresse précise. L’activation est indépendante de Brevo. Les droits restent actifs après expiration du code. Pour un profil existant, le mot de passe actuel est obligatoire. Une ancienne session membre ne reçoit jamais les droits administrateur.

La variable serveur `RMS_TEAM_INVITES` contient au maximum deux entrées séparées par une virgule. Chaque entrée comporte une échéance Unix en secondes, le caractère `:` et l’empreinte SHA-256 de l’adresse normalisée en minuscules, d’un octet nul et du code aléatoire en majuscules sans espaces ni tirets. Seules les empreintes sont enregistrées. Désactiver les invitations restantes en retirant cette variable. L’activation enregistre l’empreinte consommée dans la base. Les rôles ne dépendent ensuite plus de cette variable.

Le minimum demandé est de 7 caractères pour tous les profils. Pour les deux comptes d’administration, privilégier deux mots de passe longs, uniques et générés dans un gestionnaire.
