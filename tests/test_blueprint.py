"""Draait de blueprint in een echte Home Assistant-kern (zonder netwerk)."""
import shutil
from datetime import timedelta
from pathlib import Path

import pytest
from homeassistant.core import callback
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

BLUEPRINT = Path(__file__).parent.parent / "zonnepanelen_negatieve_prijs.yaml"
HELPER = "input_text.advies"


@pytest.fixture
async def draai(hass, tmp_path):
    """Zet de sensoren, laat één kwartier voorbijgaan en geef advies en meldingen."""
    hass.config.config_dir = str(tmp_path)
    doel = tmp_path / "blueprints" / "automation" / "zon"
    doel.mkdir(parents=True)
    shutil.copy(BLUEPRINT, doel / BLUEPRINT.name)
    assert await async_setup_component(hass, "input_text", {"input_text": {"advies": {}}})
    assert await async_setup_component(hass, "persistent_notification", {})
    aanroepen = []
    hass.bus.async_listen("call_service", callback(lambda e: aanroepen.append(e.data)))
    async_mock_service(hass, "switch", "turn_on")
    async_mock_service(hass, "switch", "turn_off")
    klok = [dt_util.utcnow().replace(minute=1, second=0, microsecond=0) + timedelta(hours=1)]
    gestart = []

    async def _draai(omvormer="uitschakelen", *, terug="-0.05", inkoop="0.08", zon="4000",
                     huis="300", soc=None, bms=None, eenheid="W", extra=None):
        for naam, waarde in (("terug", terug), ("inkoop", inkoop), ("zon", zon), ("huis", huis), ("soc", soc)):
            if waarde is not None:
                attrs = {"unit_of_measurement": eenheid} if naam in ("zon", "huis") else {}
                hass.states.async_set(f"sensor.{naam}", waarde, attrs)
        if bms is not None:
            hass.states.async_set("binary_sensor.bms", bms)
        if not gestart:
            invoer = {"advies_helper": HELPER, "omvormer": omvormer, "terugleverprijs": "sensor.terug",
                      "inkoopprijs": "sensor.inkoop",
                      "actie_uit": [{"action": "switch.turn_off", "target": {"entity_id": "switch.panelen"}}],
                      "actie_aan": [{"action": "switch.turn_on", "target": {"entity_id": "switch.panelen"}}],
                      **(extra or {})}
            if zon is not None:
                invoer["verwachte_zon"] = "sensor.zon"
            if huis is not None:
                invoer["verbruik"] = "sensor.huis"
            if soc is not None:
                invoer["batterijlading"] = "sensor.soc"
            if bms is not None:
                invoer["bms_vol"] = "binary_sensor.bms"
            assert await async_setup_component(hass, "automation", {"automation": {
                "alias": "zon", "use_blueprint": {"path": f"zon/{BLUEPRINT.name}", "input": invoer}}})
            await hass.async_block_till_done()
            assert hass.states.get("automation.zon").state == "on"
            gestart.append(True)
        aanroepen.clear()
        klok[0] += timedelta(minutes=15)
        for minuut in range(15):
            async_fire_time_changed(hass, klok[0].replace(second=30, microsecond=600000) + timedelta(minutes=minuut))
        await hass.async_block_till_done()
        diensten = [f"{a['domain']}.{a['service']}" for a in aanroepen]
        meldingen = [a["service_data"] for a in aanroepen if a["domain"] == "persistent_notification"]
        return hass.states.get(HELPER).state, diensten, meldingen

    return _draai


@pytest.mark.parametrize(("omvormer", "waarden", "verwacht"), [
    ("uitschakelen", {"terug": "0.03"}, "Aan"),
    ("uitschakelen", {"terug": "0"}, "Aan"),
    # 3,7 kW over x 0,05 = 0,185 per uur tegen 0,3 kW x 0,08 = 0,024.
    ("uitschakelen", {}, "Uitschakelen"),
    ("uitschakelen", {"zon": "4", "huis": "0.3", "eenheid": "kW"}, "Uitschakelen"),
    # 0,1 kW over kost minder dan 1 kW inkopen.
    ("uitschakelen", {"zon": "1100", "huis": "1000"}, "Aan"),
    ("uitschakelen", {"zon": "200"}, "Aan"),
    ("uitschakelen", {"soc": "50", "zon": "2000"}, "Aan, batterij laden"),
    # 1,2 kW over kost 0,06; huis en batterij van het net 0,224.
    ("uitschakelen", {"soc": "50"}, "Aan, batterij laden"),
    ("uitschakelen", {"soc": "98"}, "Uitschakelen"),
    # Het BMS gaat voor de batterijlading; valt het weg, dan telt de lading.
    ("uitschakelen", {"soc": "90", "bms": "on"}, "Uitschakelen"),
    ("uitschakelen", {"soc": "90", "bms": "off"}, "Aan, batterij laden"),
    ("uitschakelen", {"soc": "90", "bms": "unavailable"}, "Aan, batterij laden"),
    ("uitschakelen", {"soc": "unavailable", "bms": "on"}, "Uitschakelen"),
    ("uitschakelen", {"soc": "unavailable", "bms": "off"}, "Gegevens ontbreken"),
    ("uitschakelen", {"bms": "on"}, "Uitschakelen"),
    ("uitschakelen", {"bms": "off"}, "Aan, batterij laden"),
    ("uitschakelen", {"bms": "unavailable"}, "Gegevens ontbreken"),
    # Vol en negatief, maar uitschakelen is duurder; tenzij "altijd".
    ("uitschakelen", {"bms": "on", "zon": "1100", "huis": "1000"}, "Aan"),
    ("uitschakelen", {"bms": "on", "zon": "1100", "huis": "1000", "extra": {"bij_vol": "altijd"}}, "Uitschakelen"),
    ("uitschakelen", {"soc": "99", "zon": None, "huis": None, "extra": {"bij_vol": "altijd"}}, "Uitschakelen"),
    ("uitschakelen", {"bms": "on", "terug": "0.03", "extra": {"bij_vol": "altijd"}}, "Aan"),
    ("uitschakelen", {"soc": "50", "zon": None, "huis": None, "extra": {"bij_vol": "altijd"}}, "Aan, batterij laden"),
    ("uitschakelen", {"soc": "50", "extra": {"bij_vol": "altijd"}}, "Aan, batterij laden"),
    ("begrenzen", {"soc": "90", "bms": "on"}, "Begrenzen op 0"),
    ("begrenzen", {}, "Begrenzen op 0"),
    ("begrenzen", {"soc": "50"}, "Begrenzen op 0"),
    ("begrenzen", {"soc": "50", "zon": "2000"}, "Aan, batterij laden"),
    ("begrenzen", {"zon": "200"}, "Aan"),
    ("begrenzen", {"zon": None, "huis": None}, "Begrenzen op 0"),
    ("begrenzen", {"zon": None, "huis": None, "soc": "50"}, "Aan, batterij laden"),
    ("begrenzen", {"inkoop": "unavailable"}, "Begrenzen op 0"),
    ("uitschakelen", {"terug": "unavailable"}, "Gegevens ontbreken"),
    ("uitschakelen", {"inkoop": "unknown"}, "Gegevens ontbreken"),
    ("uitschakelen", {"zon": None}, "Gegevens ontbreken"),
    ("uitschakelen", {"huis": "unavailable"}, "Gegevens ontbreken"),
    ("uitschakelen", {"soc": "unavailable"}, "Gegevens ontbreken"),
])
async def test_advies(draai, omvormer, waarden, verwacht):
    advies, diensten, meldingen = await draai(omvormer, **waarden)
    assert advies == f"{verwacht} (alleen gemeld)"
    # Alleen de helper en de melding: er wordt niets geschakeld.
    assert sorted(diensten) == ["input_text.set_value", "persistent_notification.create"]
    assert meldingen[0]["title"] == f"Zonnepanelen Thuis: {verwacht}"
    assert "Er is niets geschakeld." in meldingen[0]["message"]


SCHAKELEN = {"stand": "schakelen"}


async def test_alleen_melden_als_het_advies_verandert(draai):
    assert (await draai())[0] == "Uitschakelen (alleen gemeld)"
    assert (await draai())[1] == []
    advies, diensten, _ = await draai(terug="0.02")
    assert advies == "Aan (alleen gemeld)" and "persistent_notification.create" in diensten


@pytest.mark.parametrize("omvormer", ["uitschakelen", "begrenzen"])
async def test_schakelen_uit_en_weer_aan(draai, omvormer):
    _, diensten, meldingen = await draai(omvormer, extra=SCHAKELEN)
    assert "switch.turn_off" in diensten
    assert "De actie is uitgevoerd." in meldingen[0]["message"]
    assert (await draai())[1] == []
    assert "switch.turn_on" in (await draai(terug="0.02"))[1]


async def test_ontbrekende_gegevens_zetten_de_panelen_aan(draai):
    await draai(extra=SCHAKELEN)
    advies, diensten, _ = await draai(terug="unavailable")
    assert advies == "Gegevens ontbreken" and "switch.turn_on" in diensten


async def test_niet_pendelen_als_de_batterij_net_onder_vol_zakt(draai):
    assert (await draai(soc="98", extra=SCHAKELEN))[0] == "Uitschakelen"
    assert (await draai(soc="94"))[1] == []
    advies, diensten, _ = await draai(soc="92")
    assert advies == "Aan, batterij laden" and "switch.turn_on" in diensten


async def test_van_melden_naar_schakelen_voert_het_advies_uit(draai, hass):
    await draai(extra=SCHAKELEN)
    hass.states.async_set(HELPER, "Uitschakelen (alleen gemeld)")
    assert "switch.turn_off" in (await draai())[1]


async def test_van_schakelen_naar_melden_zet_de_panelen_weer_aan(draai, hass):
    await draai()
    hass.states.async_set(HELPER, "Uitschakelen")
    _, diensten, meldingen = await draai()
    assert "switch.turn_on" in diensten
    assert "weer aangezet" in meldingen[0]["message"]
    assert (await draai())[1] == []


async def test_na_een_mislukte_actie_volgt_een_nieuwe_poging(draai, hass):
    kapot = {**SCHAKELEN, "actie_uit": [{"action": "omvormer.uit"}]}
    advies, diensten, _ = await draai(extra=kapot)
    assert advies == "Bezig met schakelen" and "persistent_notification.create" not in diensten
    gelukt = async_mock_service(hass, "omvormer", "uit")
    assert (await draai())[0] == "Uitschakelen"
    assert len(gelukt) == 1


@pytest.mark.parametrize("stand", ["schakelen", "melden"])
async def test_half_mislukt_uitschakelen_wordt_teruggedraaid(draai, hass, stand):
    """De prijs is weer positief voordat het uitschakelen lukte."""
    if stand == "schakelen":
        kapot = [{"action": "switch.turn_off"}, {"action": "omvormer.uit"}]
        await draai(extra={**SCHAKELEN, "actie_uit": kapot})
        assert hass.states.get(HELPER).state == "Bezig met schakelen"
    else:
        await draai(terug="0.02")
        hass.states.async_set(HELPER, "Bezig met schakelen")
    advies, diensten, _ = await draai(terug="0.02")
    assert advies.startswith("Aan") and "switch.turn_on" in diensten


async def test_eigen_meldactie(draai, hass):
    ontvangen = []
    hass.bus.async_listen("mijn_melding", callback(lambda e: ontvangen.append(e.data)))
    await draai(extra={"locatie": "Kantoor", "meldactie": [
        {"event": "mijn_melding", "event_data": {"tekst": "{{ titel }}"}}]})
    assert ontvangen[0]["tekst"] == "Zonnepanelen Kantoor: Uitschakelen"
