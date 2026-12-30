"""Constantes de l'intégration SICAE-ELY."""
from datetime import timedelta

DOMAIN = "sicae_ely"
# SICAE publie les mesures d'un jour le lendemain : deux lectures par jour suffisent.
UPDATE_INTERVAL = timedelta(hours=12)
