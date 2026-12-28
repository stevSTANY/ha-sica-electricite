"""Constantes de l'intégration SICAE-ELY."""
from datetime import timedelta

DOMAIN = "sicae_ely"
# SICAE ne publie qu'un relevé par trimestre : deux lectures par jour suffisent largement.
UPDATE_INTERVAL = timedelta(hours=12)
