# Solar panels at negative export prices

Blueprint for Home Assistant (2024.10 or newer). Every quarter of an hour it
decides whether the panels stay on, are limited or are switched off when exporting
costs money. Every location uses the same blueprint with its own settings.

## Installation

1. Import the blueprint:

   [![Import blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FJonavdBrink%2Fzonnepanelen-negatieve-prijs%2Fblob%2Fmain%2Fsolar_negative_prices.yaml)

   If the button does not work, paste the link to the YAML file under **Settings →
   Automations & scenes → Blueprints → Import blueprint**.
2. Create a helper of the type **Text** for each location.
3. Create an automation from the blueprint and fill in the sensors and the two actions.
4. Turn off your old automation. Two automations on the same inverter work against
   each other.
5. Start with **Report only**, then move to **Switch and report**.

## Decision rules

| Situation | Advice |
|---|---|
| Export price is 0 or higher | On |
| Negative price, home and battery take all solar power | On / On, charging battery |
| Negative price, solar surplus, inverter can limit | Limit to 0 |
| Negative price, solar surplus, inverter can only be on or off | Switch off if exporting costs more than importing the energy for the home and the battery |
| A required sensor is missing | Data missing: panels on |

## Battery and BMS

Connect the **battery state of charge**, an entity that shows that the **BMS**
considers the battery full, or both. If the BMS reports full, that takes priority.

A full battery alone is no reason to switch the panels off: at a price of 0 or
higher they stay on. If the price is negative and the inverter can only be on or
off, you choose:

- **Only off when that is cheaper** (default): using your own solar power is often
  worth more than what exporting costs.
- **Always off**: nothing is calculated.

## Good to know

- Switching only happens when the advice changes. If you switch the panels
  yourself, they stay that way until the next change of advice.
- If an action fails, the helper shows *Switching* and a new attempt follows a
  quarter of an hour later.
- If Home Assistant or the automation is off while the panels are off, they stay
  off. Switch them on yourself in that case.
- Only the consumption at the moment of the decision counts. If yours varies a lot,
  use a helper with the average.
- If you have other panels that this automation does not switch, use a template
  sensor for the consumption: home consumption minus the expected power of those
  panels, with a minimum of 0.

## Testing

`pytest tests -o asyncio_mode=auto` with `pytest-homeassistant-custom-component`.
