"""Runs the forecast blueprint in a real Home Assistant core (without network)."""
import json
import math
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from homeassistant.setup import async_setup_component

BLUEPRINT = Path(__file__).parent.parent / "solar_forecast_negative_prices.yaml"
SENSOR = "sensor.solar_forecast_with_negative_prices"
TZ = ZoneInfo("Europe/Amsterdam")
QUARTER = timedelta(minutes=15)


def grid(day, step=QUARTER, days=2):
    """Aware local starts from midnight, in absolute time."""
    first = datetime(*day, tzinfo=TZ)
    t, end = first.timestamp(), (first + timedelta(days=days)).timestamp()
    while t < end:
        yield datetime.fromtimestamp(t, TZ)
        t += step.total_seconds()


def curve(t, peak):
    hour = t.hour + t.minute / 60
    return round(peak * max(0.0, math.sin((hour - 5) / 17 * math.pi)), 1) if 5 <= hour <= 22 else 0.0


def prices(day, export, days=2, imp=0.10):
    return {"forecast": [{"start_date": t, "end_date": t + QUARTER, "return_price": export(t),
                          "price_tax_included": {"amount": round(imp * 1e7)}} for t in grid(day, days=days)]}


@pytest.fixture
def sensor(hass, tmp_path, freezer):
    async def _run(attrs, price, *, day=(2027, 6, 15), at=(0, 0), extra=None, other=None):
        await hass.config.async_set_time_zone("Europe/Amsterdam")
        hass.config.config_dir = str(tmp_path)
        target = tmp_path / "blueprints" / "template" / "solar"
        target.mkdir(parents=True)
        shutil.copy(BLUEPRINT, target / BLUEPRINT.name)
        freezer.move_to(datetime(*day, *at, tzinfo=TZ))
        inputs = {"solar_forecast": [f"sensor.roof{i}" for i in range(len(attrs))],
                  "price_sensor": "sensor.price", **(extra or {})}
        if other:
            inputs["other_forecast"] = ["sensor.other"]
        assert await async_setup_component(hass, "template", {"template": [{
            "name": "Solar forecast with negative prices", "unique_id": "x",
            "use_blueprint": {"path": f"solar/{BLUEPRINT.name}", "input": inputs}}]})
        await hass.async_block_till_done()
        if price is not None:
            hass.states.async_set("sensor.price", "0.1", price)
        if other:
            hass.states.async_set("sensor.other", "1", other)
        for i, a in enumerate(attrs):
            hass.states.async_set(f"sensor.roof{i}", "unavailable" if a is None else "1", a or {})
        await hass.async_block_till_done()
        return hass.states.get(SENSOR)
    return _run


def helios(day=(2027, 6, 15), peak=10000, days=7):
    return {"forecast": [{"datetime": t.isoformat(), "watts": curve(t, peak), "p10": None, "p90": None}
                         for t in grid(day, days=days)]}


def energy(state, first=0, last=24, date=15):
    return sum(p["energy_kwh"] for p in state.attributes["solar_forecast_periods"]
               if (s := datetime.fromisoformat(p["start"])).day == date and first <= s.hour < last)


def total(day, peak, first=0, last=24):
    return sum(curve(t, peak) for t in grid(day, days=1) if first <= t.hour < last) / 4000


ALWAYS = {"rule": "always"}
DAY = (2027, 6, 15)


def midday(t):
    return -0.05 if 12 <= t.hour < 15 else 0.05


async def test_positive_prices_change_nothing(sensor):
    s = await sensor([helios()], prices(DAY, lambda t: 0.05), extra=ALWAYS)
    assert float(s.state) == pytest.approx(total(DAY, 10000), abs=0.01)
    assert s.attributes["removed_today_kwh"] == 0


async def test_always_removes_exactly_the_negative_hours(sensor):
    s = await sensor([helios()], prices(DAY, midday), extra=ALWAYS)
    lost = total(DAY, 10000, 12, 15)
    assert float(s.state) == pytest.approx(total(DAY, 10000) - lost, abs=0.01)
    assert energy(s, 12, 15) == 0 and energy(s, 11, 12) > 0
    # Zero hours stay in the list.
    assert sum(12 <= datetime.fromisoformat(p["start"]).hour < 15
               for p in s.attributes["solar_forecast_periods"]) == 24
    assert s.attributes["removed_tomorrow_kwh"] == pytest.approx(lost, abs=0.01)


async def test_zero_price_keeps_the_sun(sensor):
    s = await sensor([helios()], prices(DAY, lambda t: 0.0), extra=ALWAYS)
    assert s.attributes["removed_today_kwh"] == 0


@pytest.mark.parametrize(("peak", "price", "off"), [
    # use = 2.9 kW, import 0.10: off above 2.9 + 2.9 * 0.10 / 0.05 = 8.7 kW.
    (8000, -0.05, False), (12000, -0.05, True), (12000, -0.01, False)])
async def test_calculate_follows_the_other_blueprint(sensor, peak, price, off):
    s = await sensor([helios(peak=peak)], prices(DAY, lambda t: price if t.hour == 13 else 0.1))
    assert (energy(s, 13, 14) == 0) is off


async def test_calculate_subtracts_panels_that_stay_on(sensor):
    # The other panels cover the 1 kW at home: off above 2 kW instead of 4 kW (without charging).
    s = await sensor([helios(peak=3000)], prices(DAY, lambda t: -0.1 if t.hour == 13 else 0.1),
                     extra={"home_consumption": 1000, "charge_power": 500}, other=helios(peak=1100))
    assert energy(s, 13, 14) == pytest.approx(total(DAY, 1100, 13, 14), abs=0.01)


async def test_unknown_prices_keep_the_sun(sensor):
    s = await sensor([helios()], prices(DAY, lambda t: -0.05, days=1), extra=ALWAYS)
    assert energy(s) == 0
    assert energy(s, date=16) == pytest.approx(total(DAY, 10000), abs=0.02)


@pytest.mark.parametrize("price", [None, {}, {"forecast": [{"start_date": "x"}]}])
async def test_missing_prices_keep_the_sun(sensor, price):
    s = await sensor([helios()], price, extra=ALWAYS)
    assert float(s.state) == pytest.approx(total(DAY, 10000), abs=0.01)


async def test_missing_roof_makes_the_sensor_unavailable(sensor):
    assert (await sensor([helios(), None], prices(DAY, midday))).state == "unavailable"


async def test_two_roofs_and_panels_that_stay_on(sensor):
    s = await sensor([helios(), helios(peak=4000)], prices(DAY, midday), extra=ALWAYS, other=helios(peak=2000))
    assert energy(s, 12, 15) == pytest.approx(total(DAY, 2000, 12, 15), abs=0.01)
    assert energy(s, 8, 12) == pytest.approx(total(DAY, 16000, 8, 12), abs=0.02)


async def test_remaining_only_counts_from_now(sensor):
    s = await sensor([helios()], prices(DAY, lambda t: 0.1), at=(13, 7))
    rest = total(DAY, 10000, 14) + sum(curve(datetime(2027, 6, 15, 13, m), 10000) for m in (15, 30, 45)) / 4000
    rest += curve(datetime(2027, 6, 15, 13, 0), 10000) / 4000 * 8 / 15
    assert float(s.state) == pytest.approx(rest, abs=0.005)


def solcast(step, key):
    return {key: [{"period_start": t, "pv_estimate": curve(t, 10)} for t in grid(DAY, step, 1)]}


@pytest.mark.parametrize("attrs", [
    solcast(timedelta(minutes=30), "detailedForecast"),
    {**solcast(timedelta(hours=1), "detailedHourly"), **solcast(timedelta(minutes=30), "detailedForecast")},
    solcast(timedelta(hours=1), "detailedHourly"),
    {"watts": {}, "wh_period": {t.isoformat(): curve(t, 10000) for t in grid(DAY, timedelta(hours=1), 1)}},
    {"solar_forecast_periods": [{"start": t.isoformat(), "end": (t + QUARTER).isoformat(),
                                 "energy_kwh": curve(t, 10000) / 4000} for t in grid(DAY, days=1)]}])
async def test_other_forecast_integrations(sensor, attrs):
    s = await sensor([attrs], prices(DAY, midday), extra=ALWAYS)
    expected = total(DAY, 10000) - total(DAY, 10000, 12, 15)
    assert float(s.state) == pytest.approx(expected, rel=0.02)
    assert energy(s, 12, 15) == 0


@pytest.mark.parametrize("day", [(2027, 3, 28), (2027, 10, 31)])
async def test_clock_changes(sensor, day):
    attrs, price = helios(day, 9000, 2), prices(day, midday)
    s = await sensor([attrs], price, day=day, extra=ALWAYS)
    assert energy(s, 12, 15, day[2]) == 0
    assert float(s.state) == pytest.approx(total_day(attrs, day) - total_day(attrs, day, 12, 15), abs=0.01)


def total_day(attrs, day, first=0, last=24):
    return sum(p["watts"] for p in attrs["forecast"]
               if (t := datetime.fromisoformat(p["datetime"])).day == day[2] and first <= t.hour < last) / 4000


async def test_attributes_fit_in_the_recorder(sensor):
    s = await sensor([helios()], prices(DAY, midday), extra=ALWAYS)
    assert len(json.dumps(dict(s.attributes), separators=(",", ":"))) < 16384
