# Sica Électricité pour Home Assistant

**[English version](README.en.md)**

<img src="custom_components/sicae_ely/brand/icon.png" width="96" alt="">

Affiche dans Home Assistant les données de ton compte SICAE-ELY, le fournisseur d'électricité : relevés, factures, échéances et consommation par jour quand elle est publiée.

**Projet personnel, non officiel. Il n'est ni fait, ni soutenu, ni approuvé par SICAE-ELY.**

## Ce que ça donne

- index du compteur, consommation de la dernière période, de l'année et sur 12 mois ;
- comparaison avec l'an dernier, prévision de l'année, jour record ;
- factures, solde, prochaine échéance, prix moyen du kWh ;
- tout l'historique dans les statistiques, utilisable dans le tableau de bord Énergie (consommation et coût).

Ce n'est pas du direct : SICAE-ELY publie un relevé par trimestre, et la consommation par jour seulement pour certaines périodes. Entre deux relevés sans détail, la consommation est répartie à parts égales sur les jours.

## Installation

1. Copie le dossier `custom_components/sicae_ely` dans le dossier `custom_components` de ta configuration Home Assistant.
2. Redémarre Home Assistant.
3. Va dans **Paramètres → Appareils et services → Ajouter une intégration**, cherche **Sica Électricité**.
4. Entre l'identifiant et le mot de passe de ton espace client.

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
pip install pytest-homeassistant-custom-component && pytest
```
