# RmsPronos
Python 3.11+ sous Linux avec fuseaux horaires installés. Dans le dossier extrait, exécuter dans un terminal privé

    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    python app.py admin
    python app.py admin
    python app.py

Choisir deux e-mails distincts avant l'ouverture des inscriptions et deux mots de passe uniques de 12 caractères minimum. Aucun compte préinstallé. Ouvrir http://localhost:3000/connexion puis /admin. Ne jamais partager la base rms.db. Les sessions sont invalidées à chaque redémarrage.

Les membres s'inscrivent puis demandent une durée dans Abonnements. Une demande ne donne aucun droit. Dans Administration, sélectionner la durée puis Valider pour activer ou prolonger à partir de la date de fin. Chaque validation ajoute la durée choisie. Révoquer coupe l'accès aux prochaines requêtes. Les dates sont en heure de Paris. Les pronostics sont classés par date de rencontre. Aucun paiement, prélèvement ou envoi de mail.

Avant production
- Isoler le port 3000 derrière un proxy HTTPS, lancer avec HTTPS=1 et configurer le proxy pour limiter les requêtes par IP réelle. Sans configuration adaptée le serveur partage la limite de 15 tentatives par 10 minutes entre les clients du proxy.
- Prévoir stockage persistant, sauvegardes chiffrées, audit, mises à jour, double authentification des administrateurs, vérification des adresses et récupération de compte.
- Compléter mentions légales, confidentialité, CGV, conformité locale et contrôle d'âge. La case 18+ est déclarative. Vérifier les conditions de chaque prestataire avant intégration.
- Configurer le domaine final, les URL canoniques, le sitemap et le suivi d'indexation. Seules les pages publiques de présentation visent le référencement.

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

## Motion design
Anime.js 3.2.2 (licence MIT jointe) fonctionne localement. L’intro apparaît à la première visite sur l’accueil dans un nouvel onglet. Le pied de page permet de couper les effets et de suspendre le carrousel. Après réactivation, les effets d’entrée reviennent à la prochaine navigation. La préférence système de réduction des animations est prioritaire. Les données de démonstration de la vidéo ne font pas partie du site.

## Le journal des terrains

L'accueil montre la dernière brève disponible pour chacun des quatre sports.
Sur /actualites, les filtres Football, Tennis, Basket et Hockey fonctionnent
sans JavaScript. Les titres sont reformulés, les résumés sont rédigés pour
RmsPronos et les dessins tactiques sont originaux. Les liens renvoient à la
ligue, à la fédération ou au club qui a publié l'information, sans reprise de
leurs photos ou de leurs articles.

Pour ajouter une brève, éditer data/actualites.json : indiquer le sport
(Foot, Tennis, Basket ou Hockey), la **date de publication** (AAAA-MM-JJ),
le titre, un court résumé original, la source nommée et l'URL HTTPS directe
vers la publication. Vérifier le texte et la date avant de publier.
Les doublons par URL et les dates futures sont ignorés. Si une nouvelle
source est validée, ajouter son domaine à la liste dans editorial.py.
La sélection est éditoriale ; aucun flux externe n'est activé par défaut.
Le site conserve les brèves vérifiées même si une source ne répond plus,
et affichera la date d'origine, pas une fausse date de mise à jour.

L’intro existante est conservée ; on peut la passer au clavier (Échap) ou
au toucher. Le réglage « Désactiver les animations » et la préférence de
réduction du mouvement du navigateur restent prioritaires.
