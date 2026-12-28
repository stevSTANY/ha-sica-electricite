# Sica Électricité for Home Assistant

**[Version française](README.md)**

<img src="custom_components/sicae_ely/brand/icon.png" width="96" alt="">

Shows the data of your account with SICAE-ELY, a French electricity supplier, in Home Assistant: meter readings, bills, due dates, and daily consumption when it is published.

**Personal, unofficial project. It is not made, supported or approved by SICAE-ELY.**

## What you get

- meter index, consumption for the last period, the year and 12 months;
- comparison with last year, forecast for the year, record day;
- bills, balance, next due date, average price per kWh;
- the full history in the statistics, ready for the Energy dashboard (consumption and cost).

This is not live data: SICAE-ELY publishes one reading per quarter, and daily consumption only for some periods. Between two readings without details, the consumption is spread evenly over the days.

## Installation

With the Marketplace (formerly HACS):

1. Open the Marketplace, menu ⋮ → **Custom repositories**.
2. Paste `https://github.com/stevSTANY/ha-sica-electricite`, type **Integration**, then download **Sica Électricité**.
3. Restart Home Assistant.

Or by hand: copy the `custom_components/sicae_ely` folder into the `custom_components` folder of your configuration, then restart.

Then:

1. Go to **Settings → Devices & services → Add integration** and search for **Sica Électricité**.
2. Enter the login and password of your customer account.

Home Assistant 2026.3 or later is required. If the password changes, Home Assistant asks for the new one.

## Privacy and security

- Your login details stay in your Home Assistant. They are sent only to the SICAE-ELY customer area, with no server in between.
- The integration only reads: the code allows nothing but signing in, reading and signing out. It does not change the account, the contract or the meter.
- It reads the site twice a day.
- A Home Assistant backup contains your login details: do not share it.

## Legal notice

- Use it only with your own account, or with the agreement of its holder, and in line with the terms of SICAE-ELY.
- "SICAE-ELY" is mentioned only to say which service the integration connects to. The name and logo belong to SICAE-ELY. The logo is not reused here: the icon was drawn for this project.
- Values are for information only. Only the bills from the supplier are authoritative.
- The code is under the MIT licence, without warranty (see [LICENSE](LICENSE)). This licence does not cover the data of the site.

## Tests

```
python tests/run_overview.py
pip install pytest-homeassistant-custom-component && pytest
```
