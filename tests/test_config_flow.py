"""Ajout du compte et mot de passe refusé, sans jamais appeler le vrai site."""
from unittest.mock import patch

import pytest
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.sicae_ely import config_flow
from custom_components.sicae_ely.api import SicaeAuthError, SicaeClient, SicaeError
from custom_components.sicae_ely.const import DOMAIN

ACCOUNT = {"username": "utilisateur", "password": "invente"}


@pytest.fixture(autouse=True)
def site():
    with patch.object(SicaeClient, "fetch") as fetch, patch("custom_components.sicae_ely.async_setup_entry", return_value=True):
        yield fetch


async def test_add(hass, site):
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    for error, code in ((SicaeAuthError, "invalid_auth"), (SicaeError, "cannot_connect"), ([[]], "no_contract")):
        site.side_effect = error
        r = await hass.config_entries.flow.async_configure(r["flow_id"], ACCOUNT)
        assert r["errors"] == {"base": code}
    site.side_effect, site.return_value = None, [{}]
    r = await hass.config_entries.flow.async_configure(r["flow_id"], ACCOUNT)
    assert r["type"] is FlowResultType.CREATE_ENTRY and r["title"] == "Sica Électricité" and r["data"] == ACCOUNT
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"}, data=ACCOUNT)
    assert r["reason"] == "already_configured"


async def test_reauth(hass, site):
    entry = MockConfigEntry(domain=DOMAIN, data=ACCOUNT, unique_id="utilisateur")
    entry.add_to_hass(hass)
    r = await entry.start_reauth_flow(hass)
    site.return_value = [{}]
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"password": "nouveau"})
    assert r["reason"] == "reauth_successful" and entry.data["password"] == "nouveau"


async def test_read_only():
    client = SicaeClient(None, "a", "b")
    with pytest.raises(SicaeError):
        await client._post("contrat/modifier", {})
