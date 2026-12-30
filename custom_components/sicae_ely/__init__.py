"""Intégration SICAE-ELY : relevés, factures et échéances de l'espace client, sans serveur intermédiaire."""
from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import SicaeConfigEntry, SicaeCoordinator, stores

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: SicaeConfigEntry) -> bool:
    coordinator = SicaeCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: SicaeConfigEntry) -> None:
    """Efface les mesures gardées sur le disque."""
    for store in stores(hass, entry.entry_id):
        await store.async_remove()


async def async_unload_entry(hass: HomeAssistant, entry: SicaeConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
