"""Runs the blueprint in a real Home Assistant core (without network)."""
import shutil
from datetime import timedelta
from pathlib import Path

import pytest
from homeassistant.core import callback
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

BLUEPRINT = Path(__file__).parent.parent / "solar_negative_prices.yaml"
HELPER = "input_text.advice"


@pytest.fixture
async def run(hass, tmp_path):
    """Set the sensors, let one quarter pass and return advice, services and notifications."""
    hass.config.config_dir = str(tmp_path)
    target_dir = tmp_path / "blueprints" / "automation" / "solar"
    target_dir.mkdir(parents=True)
    shutil.copy(BLUEPRINT, target_dir / BLUEPRINT.name)
    assert await async_setup_component(hass, "input_text", {"input_text": {"advice": {}}})
    assert await async_setup_component(hass, "persistent_notification", {})
    calls = []
    hass.bus.async_listen("call_service", callback(lambda e: calls.append(e.data)))
    async_mock_service(hass, "switch", "turn_on")
    async_mock_service(hass, "switch", "turn_off")
    clock = [dt_util.utcnow().replace(minute=1, second=0, microsecond=0) + timedelta(hours=1)]
    started = []

    async def _run(inverter="on_off", *, export="-0.05", purchase="0.08", solar="4000",
                     home="300", soc=None, bms=None, unit="W", extra=None):
        for name, value in (("export", export), ("purchase", purchase), ("solar", solar), ("home", home), ("soc", soc)):
            if value is not None:
                attrs = {"unit_of_measurement": unit} if name in ("solar", "home") else {}
                hass.states.async_set(f"sensor.{name}", value, attrs)
        if bms is not None:
            hass.states.async_set("binary_sensor.bms", bms)
        if not started:
            inputs = {"advice_helper": HELPER, "inverter": inverter, "export_price": "sensor.export",
                      "import_price": "sensor.purchase",
                      "action_off": [{"action": "switch.turn_off", "target": {"entity_id": "switch.panels"}}],
                      "action_on": [{"action": "switch.turn_on", "target": {"entity_id": "switch.panels"}}],
                      **(extra or {})}
            if solar is not None:
                inputs["expected_solar"] = "sensor.solar"
            if home is not None:
                inputs["home_consumption"] = "sensor.home"
            if soc is not None:
                inputs["battery_soc"] = "sensor.soc"
            if bms is not None:
                inputs["bms_full"] = "binary_sensor.bms"
            assert await async_setup_component(hass, "automation", {"automation": {
                "alias": "solar", "use_blueprint": {"path": f"solar/{BLUEPRINT.name}", "input": inputs}}})
            await hass.async_block_till_done()
            assert hass.states.get("automation.solar").state == "on"
            started.append(True)
        calls.clear()
        clock[0] += timedelta(minutes=15)
        for minute in range(15):
            async_fire_time_changed(hass, clock[0].replace(second=30, microsecond=600000) + timedelta(minutes=minute))
        await hass.async_block_till_done()
        services = [f"{a['domain']}.{a['service']}" for a in calls]
        notifications = [a["service_data"] for a in calls if a["domain"] == "persistent_notification"]
        return hass.states.get(HELPER).state, services, notifications

    return _run


@pytest.mark.parametrize(("inverter", "values", "expected"), [
    ("on_off", {"export": "0.03"}, "On"),
    ("on_off", {"export": "0"}, "On"),
    # 3.7 kW surplus x 0.05 = 0.185 per hour versus 0.3 kW x 0.08 = 0.024.
    ("on_off", {}, "Switch off"),
    ("on_off", {"solar": "4", "home": "0.3", "unit": "kW"}, "Switch off"),
    # 0.1 kW surplus costs less than importing 1 kW.
    ("on_off", {"solar": "1100", "home": "1000"}, "On"),
    ("on_off", {"solar": "200"}, "On"),
    ("on_off", {"soc": "50", "solar": "2000"}, "On, charging battery"),
    # 1.2 kW surplus costs 0.06; home and battery from the grid 0.224.
    ("on_off", {"soc": "50"}, "On, charging battery"),
    ("on_off", {"soc": "98"}, "Switch off"),
    # The BMS takes priority over the state of charge; without it the latter counts.
    ("on_off", {"soc": "90", "bms": "on"}, "Switch off"),
    ("on_off", {"soc": "90", "bms": "off"}, "On, charging battery"),
    ("on_off", {"soc": "90", "bms": "unavailable"}, "On, charging battery"),
    ("on_off", {"soc": "unavailable", "bms": "on"}, "Switch off"),
    ("on_off", {"soc": "unavailable", "bms": "off"}, "Data missing"),
    ("on_off", {"bms": "on"}, "Switch off"),
    ("on_off", {"bms": "off"}, "On, charging battery"),
    ("on_off", {"bms": "unavailable"}, "Data missing"),
    # Full and negative, but switching off costs more; unless "always".
    ("on_off", {"bms": "on", "solar": "1100", "home": "1000"}, "On"),
    ("on_off", {"bms": "on", "solar": "1100", "home": "1000", "extra": {"when_full": "always"}}, "Switch off"),
    ("on_off", {"soc": "99", "solar": None, "home": None, "extra": {"when_full": "always"}}, "Switch off"),
    ("on_off", {"bms": "on", "export": "0.03", "extra": {"when_full": "always"}}, "On"),
    ("on_off", {"soc": "50", "solar": None, "home": None, "extra": {"when_full": "always"}}, "On, charging battery"),
    ("on_off", {"soc": "50", "extra": {"when_full": "always"}}, "On, charging battery"),
    ("limit", {"soc": "90", "bms": "on"}, "Limit to 0"),
    ("limit", {}, "Limit to 0"),
    ("limit", {"soc": "50"}, "Limit to 0"),
    ("limit", {"soc": "50", "solar": "2000"}, "On, charging battery"),
    ("limit", {"solar": "200"}, "On"),
    ("limit", {"solar": None, "home": None}, "Limit to 0"),
    ("limit", {"solar": None, "home": None, "soc": "50"}, "On, charging battery"),
    ("limit", {"purchase": "unavailable"}, "Limit to 0"),
    ("on_off", {"export": "unavailable"}, "Data missing"),
    ("on_off", {"purchase": "unknown"}, "Data missing"),
    ("on_off", {"solar": None}, "Data missing"),
    ("on_off", {"home": "unavailable"}, "Data missing"),
    ("on_off", {"soc": "unavailable"}, "Data missing"),
])
async def test_advies(run, inverter, values, expected):
    advice, services, notifications = await run(inverter, **values)
    assert advice == f"{expected} (report only)"
    # Only the helper and the notification: nothing is switched.
    assert sorted(services) == ["input_text.set_value", "persistent_notification.create"]
    assert notifications[0]["title"] == f"Solar panels Home: {expected}"
    assert "Nothing was switched." in notifications[0]["message"]


SWITCH = {"operation": "switch"}


async def test_only_reports_when_the_advice_changes(run):
    assert (await run())[0] == "Switch off (report only)"
    assert (await run())[1] == []
    advice, services, _ = await run(export="0.02")
    assert advice == "On (report only)" and "persistent_notification.create" in services


@pytest.mark.parametrize("inverter", ["on_off", "limit"])
async def test_switches_off_and_on_again(run, inverter):
    _, services, notifications = await run(inverter, extra=SWITCH)
    assert "switch.turn_off" in services
    assert "The action has been carried out." in notifications[0]["message"]
    assert (await run())[1] == []
    assert "switch.turn_on" in (await run(export="0.02"))[1]


async def test_missing_data_switches_the_panels_on(run):
    await run(extra=SWITCH)
    advice, services, _ = await run(export="unavailable")
    assert advice == "Data missing" and "switch.turn_on" in services


async def test_no_flapping_when_the_battery_drops_just_below_full(run):
    assert (await run(soc="98", extra=SWITCH))[0] == "Switch off"
    assert (await run(soc="94"))[1] == []
    advice, services, _ = await run(soc="92")
    assert advice == "On, charging battery" and "switch.turn_on" in services


async def test_from_report_to_switch_carries_out_the_advice(run, hass):
    await run(extra=SWITCH)
    hass.states.async_set(HELPER, "Switch off (report only)")
    assert "switch.turn_off" in (await run())[1]


async def test_from_switch_to_report_switches_the_panels_back_on(run, hass):
    await run()
    hass.states.async_set(HELPER, "Switch off")
    _, services, notifications = await run()
    assert "switch.turn_on" in services
    assert "switched back on" in notifications[0]["message"]
    assert (await run())[1] == []


async def test_retries_after_a_failed_action(run, hass):
    broken = {**SWITCH, "action_off": [{"action": "inverter.turn_off"}]}
    advice, services, _ = await run(extra=broken)
    assert advice == "Switching" and "persistent_notification.create" not in services
    succeeded = async_mock_service(hass, "inverter", "turn_off")
    assert (await run())[0] == "Switch off"
    assert len(succeeded) == 1


@pytest.mark.parametrize("operation", ["switch", "report"])
async def test_partly_failed_switch_off_is_reverted(run, hass, operation):
    """The price is positive again before switching off succeeded."""
    if operation == "switch":
        broken = [{"action": "switch.turn_off"}, {"action": "inverter.turn_off"}]
        await run(extra={**SWITCH, "action_off": broken})
        assert hass.states.get(HELPER).state == "Switching"
    else:
        await run(export="0.02")
        hass.states.async_set(HELPER, "Switching")
    advice, services, _ = await run(export="0.02")
    assert advice.startswith("On") and "switch.turn_on" in services


async def test_custom_notify_action(run, hass):
    received = []
    hass.bus.async_listen("my_notification", callback(lambda e: received.append(e.data)))
    await run(extra={"location": "Office", "notify_action": [
        {"event": "my_notification", "event_data": {"text": "{{ title }}"}}]})
    assert received[0]["text"] == "Solar panels Office: Switch off"
