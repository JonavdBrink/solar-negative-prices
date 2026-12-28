# Zonnepanelen bij negatieve terugleverprijs

Blueprint voor Home Assistant (2024.10 of nieuwer). Hij beslist elk kwartier of
de panelen aan blijven, begrensd worden of uit gaan als terugleveren geld kost.
Elke locatie gebruikt dezelfde blueprint met eigen instellingen.

## Installeren

1. Importeer de blueprint:

   [![Blueprint importeren](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FJonavdBrink%2Fzonnepanelen-negatieve-prijs%2Fblob%2Fmain%2Fzonnepanelen_negatieve_prijs.yaml)

   Lukt de knop niet, plak dan de link naar het YAML-bestand bij **Instellingen →
   Automatiseringen en scènes → Blueprints → Blueprint importeren**.
2. Maak per locatie een helper van het type **Tekst**.
3. Maak een automatisering met de blueprint en vul de sensoren en de twee acties in.
4. Zet je oude automatisering uit. Twee automatiseringen op dezelfde omvormer
   werken elkaar tegen.
5. Begin met de stand **Alleen melden** en ga daarna naar **Schakelen en melden**.

## Beslisregel

| Situatie | Advies |
|---|---|
| Terugleverprijs is 0 of hoger | Aan |
| Prijs negatief, huis en batterij nemen alle zon op | Aan / Aan, batterij laden |
| Prijs negatief, zon over, omvormer kan begrenzen | Begrenzen op 0 |
| Prijs negatief, zon over, omvormer kan alleen aan of uit | Uitschakelen als terugleveren meer kost dan het verbruik en het laden van de batterij inkopen |
| Een nodige sensor ontbreekt | Gegevens ontbreken: panelen aan |

## Batterij en BMS

Koppel de **batterijlading**, een entiteit die aangeeft dat het **BMS** de
batterij vol vindt, of allebei. Meldt het BMS vol, dan gaat dat voor.

Een volle batterij is op zichzelf geen reden om de panelen uit te zetten: bij een
prijs van 0 of hoger blijven ze aan. Is de prijs negatief en kan de omvormer
alleen aan of uit, dan kies je zelf:

- **Alleen uit als dat goedkoper is** (standaard): eigen verbruik van de zon is
  vaak meer waard dan wat terugleveren kost.
- **Altijd uit**: er wordt niets gerekend.

## Goed om te weten

- Er wordt alleen geschakeld als het advies verandert. Zet je de panelen zelf om,
  dan blijft dat zo tot het volgende nieuwe advies.
- Mislukt een actie, dan staat de helper op *Bezig met schakelen* en volgt een
  kwartier later een nieuwe poging.
- Staat Home Assistant of de automatisering uit terwijl de panelen uit zijn, dan
  blijven ze uit. Zet ze dan zelf aan.
- Alleen het verbruik op het moment van beslissen telt. Schommelt dat veel,
  gebruik dan een helper met het gemiddelde.

## Testen

`pytest tests -o asyncio_mode=auto` met `pytest-homeassistant-custom-component`.
