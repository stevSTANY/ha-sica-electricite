# Sica Électricité pour Home Assistant

**[English version](README.en.md)**

<img src="custom_components/sicae_ely/brand/icon.png" width="96" alt="">

Affiche dans Home Assistant les données de ton compte SICAE-ELY, le fournisseur d'électricité : relevés, factures, échéances, consommation par jour et par heure, courbe de charge et puissance quand elles sont publiées.

**Projet personnel, non officiel. Il n'est ni fait, ni soutenu, ni approuvé par SICAE-ELY.**

Disponible dans le Marketplace officiel de Home Assistant :

[![Ouvrir dans le Marketplace de Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevSTANY&repository=ha-sica-electricite&category=integration)
[![Ajouter l'intégration à Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=sicae_ely)

## Ce que ça donne

- index du compteur, consommation de la dernière période, de l'année et sur 12 mois ;
- consommation du dernier jour, des 7 derniers jours et du mois, avec comparaison et coût estimé ;
- index de chaque jour ;
- puissance maximum, moyenne et minimum du dernier jour, part de la puissance souscrite utilisée ;
- courbe de charge par demi-heure, journée type des 30 derniers jours et heure la plus chargée ;
- totaux par mois, saison et année ;
- comparaison avec l'an dernier, prévision de l'année, jour record ;
- factures, solde, prochaine échéance, prix moyen du kWh ;
- tout l'historique dans les statistiques, utilisable dans le tableau de bord Énergie (consommation et coût).

Ce n'est pas du direct : SICAE-ELY publie les mesures d'un jour le lendemain, et seulement pour certaines périodes. Les statistiques vont jusqu'à l'heure quand la courbe de charge existe. Entre deux relevés sans détail, la consommation est répartie à parts égales sur les jours.

Les coûts « estimés » utilisent le prix moyen de tes dernières factures, abonnement compris.

Les mois récents arrivent en quelques minutes. L'historique plus ancien se complète ensuite tout seul, en un à trois jours : le site bloque le compte un moment quand on lit trop de pages d'un coup.

## Installation

**Sica Électricité** est disponible dans le Marketplace officiel de Home Assistant (anciennement HACS). Pas besoin d'ajouter un dépôt personnalisé.

1. Ouvre la page de l'intégration avec ce bouton, puis clique sur **Télécharger** :

   [![Ouvrir dans le Marketplace de Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevSTANY&repository=ha-sica-electricite&category=integration)

   Sans le bouton : ouvre le Marketplace et cherche **Sica Électricité**.
2. Redémarre Home Assistant.
3. Ajoute l'intégration avec ce bouton :

   [![Ajouter l'intégration à Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=sicae_ely)

   Sans le bouton : **Paramètres → Appareils et services → Ajouter une intégration**, puis cherche **Sica Électricité**.
4. Entre l'identifiant et le mot de passe de ton espace client.

Installation à la main, sans le Marketplace : copie le dossier `custom_components/sicae_ely` dans le dossier `custom_components` de ta configuration, redémarre, puis reprends à l'étape 3.

Il faut Home Assistant 2026.3 ou plus récent. Si le mot de passe change, Home Assistant demande le nouveau.

## Vie privée et sécurité

- Les identifiants restent dans ton Home Assistant. Ils ne sont envoyés qu'à l'espace client de SICAE-ELY, sans serveur intermédiaire.
- L'intégration ne fait que lire : le code n'autorise que la connexion, la lecture et la déconnexion. Elle ne modifie ni le compte, ni le contrat, ni le compteur.
- Elle lit le site deux fois par jour.
- Une sauvegarde de Home Assistant contient tes identifiants : ne la partage pas.

## Mentions légales

- À utiliser seulement avec ton propre compte, ou avec l'accord de son titulaire, et dans le respect des conditions de SICAE-ELY.
- « SICAE-ELY » est cité uniquement pour dire à quel service l'intégration se connecte. Le nom et le logo appartiennent à SICAE-ELY. Le logo n'est pas repris ici : l'icône a été dessinée pour ce projet.
- Les valeurs sont données à titre indicatif. Seules les factures du fournisseur font foi.
- Le code est sous licence MIT, sans garantie (voir [LICENSE](LICENSE)). Cette licence ne couvre pas les données du site.

## Tests

```
python tests/run_overview.py
python tests/run_portal_pages.py  # demande aiohttp
pip install pytest-homeassistant-custom-component && pytest
```
