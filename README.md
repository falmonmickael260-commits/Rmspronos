# RmsPronos · Studio V5

Site multipage en français, avec un journal public, des pronostics gratuits et réservés, un espace de suivi et une administration partagée. Les deux formules coûtent 6,99 € pour un mois et 19,99 € pour trois mois. L’équipe valide les droits manuellement. Aucun moyen de paiement n’est installé.

- [Installation, sauvegardes et déploiement](DEPLOIEMENT.md)
- [Veille et validation des actualités](NEWS.md)
- [Sources des 20 articles initiaux](SOURCES.md)
- [Activation des bannières animées facultatives](bannieres/README.md)

## Essai local

Python 3.11+ sous Linux avec fuseaux horaires installés. Dans le dossier extrait, exécuter dans un terminal privé

    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    python app.py admin
    python app.py admin
    python app.py

Choisir deux e-mails distincts avant l'ouverture des inscriptions et deux mots de passe uniques de 12 caractères minimum. Aucun compte préinstallé. Ouvrir http://localhost:3000/connexion puis /admin. Ne jamais partager la base rms.db. Sans SECRET_KEY stable, les sessions sont invalidées à chaque redémarrage.

Depuis **Créer mon profil**, les nouveaux membres confirment leur adresse avec le lien reçu par e-mail, puis choisissent leur mot de passe et un pseudo privé facultatif. Le lien expire après une heure. Voir [le réglage de Brevo](DEPLOIEMENT.md#vérification-des-adresses). Sans service configuré, les demandes sont conservées au maximum 48 heures en attente d’envoi. Les anciens profils conservent leur accès.

Les membres inscrits demandent une durée dans Abonnements. Une demande ne donne aucun droit. Dans Administration, sélectionner la durée puis Valider pour activer ou prolonger à partir de la date de fin. Chaque validation ajoute la durée choisie. Révoquer coupe l'accès aux prochaines requêtes. Les dates sont en heure de Paris. Les pronostics sont classés par date de rencontre. Aucun paiement ni prélèvement.

## Avant production
- Isoler le port 3000 derrière un proxy HTTPS, lancer avec HTTPS=1 et configurer le proxy pour limiter les requêtes par IP réelle. Sans configuration adaptée le serveur partage la limite de 15 tentatives par 10 minutes entre les clients du proxy.
- Prévoir stockage persistant, sauvegardes chiffrées, audit, mises à jour, double authentification des administrateurs, vérification des adresses et récupération de compte.
- Compléter mentions légales, confidentialité, CGV, conformité locale et contrôle d'âge. La case 18+ est déclarative. Vérifier les conditions de chaque prestataire avant intégration.
- Renseigner SITE_URL avec le domaine HTTPS final, contrôler les URL canoniques et le sitemap. Seuls l’accueil, le journal, les rubriques et les abonnements sont indexables.

Pour programmer le compte à rebours, cocher Pari du jour sur une publication. Le sport et l’heure sont publics le jour du match (Paris) jusqu’au coup d’envoi. Une seule sélection par date. Pour la retirer, décocher et publier à nouveau.

Pour diffuser une analyse gratuitement sur l’accueil, cocher Prono public gratuit. Toutes les publications cochées restent visibles, même après le match. Pour retirer un prono public, le modifier, décocher cette option puis publier.

## Travailler à deux
1. Ouvrir Administration. Choisir la rubrique dans le tableau de bord ou utiliser Publier ici depuis une rubrique VIP. Le sport filtré et la rubrique sont repris automatiquement.
2. Saisir le match, l’horaire de Paris et l’analyse. La compétition, le choix et la cote sont facultatifs. Les cotes acceptent la virgule ou le point.
3. Vérifier la fiche dans Aperçu mobile. La case Prono public gratuit est désactivée par défaut. La case Pari du jour pilote le compte à rebours. Le texte est consultable dès publication selon la visibilité choisie.
4. Enregistrer un brouillon avec au moins un titre pour le partager uniquement avec les administrateurs. Penser à enregistrer avant de quitter la page. Pour le retrouver, cliquer sur Brouillons puis Reprendre. Dépublier retire immédiatement la publication des nouvelles consultations.
5. Dans Publications, chercher par match et filtrer par rubrique ou résultat. Choisir le résultat puis Valider. L’adresse affichée est celle du dernier rédacteur. En cas de conflit, la dernière version enregistrée reste intacte et la saisie non enregistrée doit être reprise.
6. Dans Abonnés, rechercher le membre et contrôler la durée avant de confirmer l’activation ou la révocation.

## Mise à jour
Sauvegarder la base hors ligne avant mise à jour. Réutiliser la base existante avec la variable DATABASE pointant vers son chemin absolu. Les champs supplémentaires sont créés au démarrage. Les anciens pronostics conservent leur visibilité.

Ma bankroll est accessible depuis Mon compte ou Pronostics avec un accès actif. Le premier montant enregistré reste la référence de départ. Le membre peut corriger son solde disponible ou effacer sa bankroll et son suivi. Les calculs utilisent le solde courant et arrondissent au centime inférieur. Le pourcentage facultatif saisi par la rédaction s’affiche sur les fiches en attente pour les abonnés actifs. Les soldes sont stockés en base et ne figurent pas dans le tableau administrateur.
La gestion de bankroll est intégrée directement au profil Mon compte des abonnés actifs. L’écart compare le solde saisi au montant initial, sans distinguer dépôts, retraits ou résultats.

## Suivi individuel
Avec un abonnement actif et une bankroll, ouvrir une fiche en attente, choisir « J’ai suivi ce pari », saisir les montants réellement joués puis ajouter au suivi. Une seule entrée par pronostic et par compte. Aucun pari réel ni paiement. La mise est réservée immédiatement. Un gain rapporte la mise multipliée par la cote, arrondie au centime, un pari annulé rend la mise et une perte ne rend rien. Le solde disponible comprend le résultat net et exclut les mises en attente.
Dans Mon compte, ouvrir Historique et résultats. Le mode Automatique reprend les corrections de la rédaction. Un résultat personnel reste prioritaire jusqu'au retour en mode Automatique. Le taux de réussite est le nombre de gains divisé par le nombre de gains et pertes. Retirer un suivi annule son effet comptable. Une correction après utilisation des gains peut rendre le solde négatif. La suppression de la bankroll efface tout le suivi.

Accueil · Les résultats du jour défilent toutes les 4,5 secondes dès deux résultats. Jour de la rencontre en heure de Paris. Les noms, sports, horaires, rubriques et résultats sont publics après validation et début du match, y compris pour les VIP. Les statistiques agrègent toutes les publications clôturées, hors brouillons. En cas de correction, les chiffres changent au prochain chargement.

## Création et animation

Le site sert localement GSAP et ScrollTrigger 3.13.0 sous [licence standard GreenSock](https://gsap.com/standard-license/). Les polices sont Anton, DM Sans, Barlow Condensed et Yellowtail. Les licences figurent à la racine du projet. Les portraits sportifs et les illustrations du journal ont été générés pour cette création. Ce sont des illustrations génériques. Elles ne documentent pas les rencontres citées dans les articles.

L’introduction apparaît une seule fois à l’ouverture de l’accueil dans un onglet. Le pied de page permet de la revoir et de désactiver les animations. La préférence système de réduction des animations est prioritaire. Sur mobile, balayer le visuel ou toucher le nom d’un sport pour changer d’affiche.

## Tests

Les tests s’exécutent sur des bases temporaires. Après installation des dépendances de l’application, les commandes suivantes vérifient le serveur puis les parcours Chromium avec et sans animations.

```sh
python -m unittest discover -s tests -v
python -m pip install playwright
python -m playwright install chromium
python tests/smoke_browser.py
python tests/smoke_browser.py --motion
```

Le contrôle couvre la veille simulée, la modération, les droits d’accès, les publications, les résultats et le budget. Les mesures de terrain des Core Web Vitals et les essais sur appareils physiques restent à faire sur le domaine final.

## Mur des gagnants

- Dans **Mon compte → Mes tickets**, ajouter une photo fixe JPEG, WebP ou PNG de 8 Mo et 18 Mpx maximum. Renseigner la cote et le résultat. Le pronostic associé est facultatif. Le lien avec le pronostic n’est jamais exposé sur le mur et n’affecte pas la bankroll.
- Masquer manuellement les données personnelles et codes en dessinant des rectangles sur la photo. Vérifier le tracé avant envoi. Le serveur retire les métadonnées et applique les masques de façon irréversible. L’image originale n’est pas archivée. Vérifier les informations sensibles aussi sur les photos privées.
- L’ajout et le partage sont réservés aux abonnés actifs et à l’équipe. Le propriétaire garde la possibilité de retirer ou supprimer ses photos après expiration. Une photo publiée peut avoir été copiée par un visiteur avant son retrait.
- Seuls les gagnants proposés volontairement sont éligibles. Dans **Administration → Tickets**, ouvrir chaque proposition pour en vérifier le contenu, compléter le masquage, confirmer et publier ou refuser. Les membres de l’équipe peuvent publier directement leurs propres tickets depuis leur profil.
- La sélection publique affiche jusqu’à 24 photos. Les photos mises à la une sont prioritaires. Le défilement commence à deux photos, avec pause, navigation tactile et agrandissement. La préférence de réduction des animations est respectée.
- Les images réencodées et leurs miniatures sont stockées dans la base principale. Pour préserver le volume de 500 Mo, la galerie est limitée à 160 Mio de photos au total, 12 photos par membre et 60 par administrateur. Surveiller la capacité et adapter ces limites avant de changer de volume.
