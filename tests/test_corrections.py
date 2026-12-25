"""Catching up after a restart, corrections, turn order and entity ids."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
import pytest

from custom_components.dishwasher_duty.const import CONF_PERSONS, DOMAIN

from .conftest import SENSOR, feed, setup_integration

ALICE, BOB, CAROL = "person.alice", "person.bob", "person.carol"


async def _run_cycle(hass) -> None:
    for state in ("Run", "Finished"):
        hass.states.async_set(SENSOR, state)
        await hass.async_block_till_done()


async def _assign(hass, **data) -> None:
    await hass.services.async_call(DOMAIN, "assign_cycle", data, blocking=True)


@pytest.mark.parametrize(("live", "cycles"), [("finished", 1), ("run", 0), ("inactive", 0)])
async def test_programme_ended_while_not_loaded(hass, live, cycles):
    """The sensor already says "finished" at setup: that cycle must count once."""
    entry = await setup_integration(hass)
    hass.states.async_set(SENSOR, "run")
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.states.async_set(SENSOR, live)
    for _ in range(2):
        await setup_integration(hass, entry=entry)
        assert entry.runtime_data.total_cycles == cycles
        assert entry.runtime_data.claim_open is bool(cycles)
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_finished_sensor_on_first_setup_is_no_cycle(hass):
    entry = await setup_integration(hass, sensor_state="finished")
    assert entry.runtime_data.total_cycles == 0


async def test_assign_forgotten_cycle(hass):
    """Nobody pressed the button before the next programme started."""
    entry = await setup_integration(hass)
    await _run_cycle(hass)
    hass.states.async_set(SENSOR, "Run")
    await hass.async_block_till_done()
    cycle = entry.runtime_data.cycles[0]
    assert cycle["status"] == "unclaimed"

    await _assign(hass, persons=[ALICE, "bob"])
    assert cycle["credits"] == {ALICE: 0.5, BOB: 0.5}
    assert cycle["claimed_at"] == cycle["finished_timestamp"]
    assert float(hass.states.get("sensor.dishwasher_duty_alice").state) == 0.5

    # Wrong person: replace, then nobody at all.
    await _assign(hass, persons=CAROL, cycle_id=cycle["cycle_id"])
    assert cycle["credits"] == {CAROL: 1.0}
    await _assign(hass)
    assert (cycle["status"], cycle["credits"], cycle["claimed_at"]) == ("unclaimed", {}, None)


async def test_assign_open_cycle_closes_it(hass):
    entry = await setup_integration(hass)
    await _run_cycle(hass)
    await entry.runtime_data.async_claim(ALICE)
    await _assign(hass, persons=[BOB])
    assert entry.runtime_data.claim_open is False
    assert entry.runtime_data._unsub_timer is None
    assert entry.runtime_data.cycles[0]["credits"] == {BOB: 1.0}


async def test_assign_errors(hass):
    entry = await setup_integration(hass)
    with pytest.raises(ServiceValidationError) as err:
        await _assign(hass, persons=[ALICE])
    assert err.value.translation_key == "cycle_not_found"
    await _run_cycle(hass)
    with pytest.raises(ServiceValidationError) as err:
        await _assign(hass, persons=[ALICE, "person.stranger"])
    assert err.value.translation_key == "person_not_authorised"
    assert entry.runtime_data.cycles[0]["claimers"] == []


async def test_turn_order(hass, freezer):
    hass.states.async_set(CAROL, "home", {"friendly_name": "Carol C."})
    entry = await setup_integration(hass)
    coordinator = entry.runtime_data
    state = hass.states.get("sensor.dishwasher_duty_next_up")
    assert state.state == "Alice"  # nobody has credits: configured order

    for person in (ALICE, BOB):
        await _run_cycle(hass)
        await _assign(hass, persons=[person])
        freezer.tick(timedelta(hours=1))
    state = hass.states.get("sensor.dishwasher_duty_next_up")
    assert state.state == "Carol C."
    assert state.attributes["person"] == CAROL
    assert state.attributes["credits_last_30_days"] == {CAROL: 0.0, ALICE: 1.0, BOB: 1.0}

    # Outside the window only the date of the last claim counts.
    freezer.tick(timedelta(days=31))
    assert coordinator.turn_order() == [(CAROL, 0.0), (ALICE, 0.0), (BOB, 0.0)]


async def test_credit_sensor_announces_a_real_reset(hass):
    await setup_integration(hass)
    await _run_cycle(hass)
    await _assign(hass, persons=[ALICE])
    attributes = hass.states.get("sensor.dishwasher_duty_alice").attributes
    assert attributes["state_class"] == "total"
    assert "last_reset" not in attributes
    await hass.services.async_call(DOMAIN, "reset_statistics", {"person": ALICE}, blocking=True)
    assert hass.states.get("sensor.dishwasher_duty_alice").attributes["last_reset"]
    assert "last_reset" not in hass.states.get("sensor.dishwasher_duty_bob").attributes


async def test_entity_ids_do_not_depend_on_the_language(hass):
    """The documented ids also apply to new entries on a German system."""
    hass.config.language = "de"
    entry = await setup_integration(hass, **{CONF_PERSONS: [ALICE, "person.anna_lena"]})
    registry = er.async_get(hass)
    ids = {e.entity_id for e in er.async_entries_for_config_entry(registry, entry.entry_id)}
    assert ids == {
        "binary_sensor.dishwasher_duty_claimable",
        "button.dishwasher_duty_claim_alice",
        "button.dishwasher_duty_claim_anna_lena",
        "sensor.dishwasher_duty_alice",
        "sensor.dishwasher_duty_anna_lena",
        "sensor.dishwasher_duty_next_up",
        "sensor.dishwasher_duty_total_cycles",
    }
    button = hass.states.get("button.dishwasher_duty_claim_anna_lena")
    assert button.name == "Dishwasher Duty Anna Lena hat ausgeräumt"


async def test_existing_entity_ids_are_kept(hass):
    entry = await setup_integration(hass)
    registry = er.async_get(hass)
    registry.async_update_entity(
        "binary_sensor.dishwasher_duty_claimable",
        new_entity_id="binary_sensor.dishwasher_duty_claimbar",
    )
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("binary_sensor.dishwasher_duty_claimbar") is not None
    assert hass.states.get("binary_sensor.dishwasher_duty_claimable") is None


async def test_history_is_deleted_with_the_entry(hass, hass_storage):
    entry = await setup_integration(hass)
    await feed(entry.runtime_data, "Run", "Finished")
    await entry.runtime_data._store.async_save(entry.runtime_data._build_storage_data())
    assert f"{DOMAIN}.{entry.entry_id}" in hass_storage
    await hass.config_entries.async_remove(entry.entry_id)
    assert f"{DOMAIN}.{entry.entry_id}" not in hass_storage
