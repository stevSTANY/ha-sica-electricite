# Sica Électricité for Home Assistant

**[Version française](README.md)**

<img src="custom_components/sicae_ely/brand/icon.png" width="96" alt="">

Shows the data of your account with SICAE-ELY, a French electricity supplier, in Home Assistant: meter readings, bills, due dates, plus daily and hourly consumption, load curve and power when they are published.

**Personal, unofficial project. It is not made, supported or approved by SICAE-ELY.**

Available in the official Home Assistant Marketplace:

[![Open in the Home Assistant Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevSTANY&repository=ha-sica-electricite&category=integration)
[![Add the integration to Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=sicae_ely)

## What you get

- meter index, consumption for the last period, the year and 12 months;
- consumption of the last day, the last 7 days and the month, with comparison and estimated cost;
- meter index of each day;
- highest, average and lowest power of the last day, share of the subscribed power used;
- half-hourly load curve, typical day over the last 30 days and busiest hour;
- totals by month, season and year;
- comparison with last year, forecast for the year, record day;
- bills, balance, next due date, average price per kWh;
- the full history in the statistics, ready for the Energy dashboard (consumption and cost).

This is not live data: SICAE-ELY publishes the data of a day on the next day, and only for some periods. The statistics are hourly when the load curve exists. Between two readings without details, the consumption is spread evenly over the days.

"Estimated" costs use the average price of your latest bills, subscription included.

Recent months arrive within minutes. The older history then fills in by itself over one to three days: the site blocks the account for a while when too many pages are read at once.

## Installation

**Sica Électricité** is available in the official Home Assistant Marketplace (formerly HACS). You don't need to add a custom repository.

1. Open the integration's page with this button, then click **Download**:

   [![Open in the Home Assistant Marketplace](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevSTANY&repository=ha-sica-electricite&category=integration)

   Without the button: open the Marketplace and search for **Sica Électricité**.
2. Restart Home Assistant.
3. Add the integration with this button:

   [![Add the integration to Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=sicae_ely)

   Without the button: **Settings → Devices & services → Add integration**, then search for **Sica Électricité**.
4. Enter the login and password of your customer account.

To install by hand, without the Marketplace: copy the `custom_components/sicae_ely` folder into the `custom_components` folder of your configuration, restart, then continue from step 3.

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
python tests/run_portal_pages.py  # needs aiohttp
pip install pytest-homeassistant-custom-component && pytest
```
