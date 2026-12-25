"""Base entity for Dishwasher Duty."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import slugify

from .const import DOMAIN
from .coordinator import DishwasherDutyCoordinator, person_key


def person_label(person: str) -> str:
    """Return a readable name from the entity id (``person.anna_lena`` -> Anna Lena)."""
    return person_key(person).replace("_", " ").title()


class DishwasherDutyEntity(CoordinatorEntity[DishwasherDutyCoordinator]):
    """Base class for Dishwasher Duty entities.

    Entity names are "<device name> <translated entity name>". The device is
    named after the config entry title ("Dishwasher Duty" for the first
    dishwasher). New entities get ``<platform>.<slug of the title>_<suffix>`` in
    every language; existing ids are kept by the entity registry.
    """

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: DishwasherDutyCoordinator,
        platform: Platform,
        key: str,
        object_suffix: str | None = None,
    ) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self.entity_id = f"{platform}.{slugify(entry.title)}_{object_suffix or key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Dishwasher Duty",
            model="Dishwasher unload tracker",
            entry_type=DeviceEntryType.SERVICE,
        )


class DishwasherDutyPersonEntity(DishwasherDutyEntity):
    """Base class for entities that belong to one person."""

    def __init__(
        self,
        coordinator: DishwasherDutyCoordinator,
        platform: Platform,
        prefix: str,
        person: str,
        object_suffix: str,
    ) -> None:
        super().__init__(coordinator, platform, f"{prefix}_{person_key(person)}", object_suffix)
        self._person = person
        self._attr_translation_placeholders = {"person": person_label(person)}
