"""Apply a plan through selected Home Assistant entities."""

import asyncio
import logging
import math
from decimal import Decimal

from homeassistant.components import persistent_notification
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import CONTROL_OPTIONS, CONTROL_READBACK, CONTROL_TARGETS, DOMAIN
from .planner import finite, grid_charge_power, in_window, price_in_cents, price_periods, price_window

LOGGER = logging.getLogger(__name__)
UNAVAILABLE = (None, "unknown", "unavailable")


def price_from_state(state):
    if state is None:
        return None
    return price_in_cents(state.state, state.attributes.get("unit_of_measurement"))


class BatteryControl:
    """Remember which controls were taken over and release them after a restart."""

    def __init__(self, hass, entry_id, settings):
        self.hass = hass
        self.settings = settings
        self.store = Store(hass, 1, f"{DOMAIN}.control", private=True, atomic_writes=True)
        self.recovery = None
        self.releasing = False
        self.stopping = False
        self.notification = f"{DOMAIN}_{entry_id}_release"

    async def async_load(self):
        self.recovery = await self.store.async_load() or None
        self.releasing = self.recovery is not None

    def state(self, entity_id):
        obj = self.hass.states.get(entity_id)
        return obj.state if obj else None

    def number_scale(self, entity_id, unit):
        obj = self.hass.states.get(entity_id)
        if obj is None or obj.state in UNAVAILABLE:
            raise HomeAssistantError(f"{entity_id} ist nicht verfügbar")
        entity_unit = obj.attributes.get("unit_of_measurement") or unit
        if unit == "W" and entity_unit == "kW":
            return 1000
        if entity_unit != unit:
            raise HomeAssistantError(f"{entity_id} hat eine ungeeignete Einheit")
        return 1

    def number_limits(self, entity_id):
        obj = self.hass.states.get(entity_id)
        attributes = obj.attributes if obj else {}
        minimum, maximum = finite(attributes.get("min")), finite(attributes.get("max"))
        step = finite(attributes.get("step"), minimum=0) or 0
        if minimum is None or maximum is None or maximum < minimum:
            raise HomeAssistantError(f"{entity_id} meldet keinen gültigen Wertebereich")
        return minimum, maximum, step

    def floor_number(self, entity_id, ceiling):
        """Find the highest supported value at or below a power limit."""
        minimum, maximum, step = self.number_limits(entity_id)
        lower = Decimal(str(minimum))
        value = min(Decimal(str(ceiling)), Decimal(str(maximum)))
        if value < lower:
            raise HomeAssistantError(f"{entity_id} erlaubt keinen Wert bis {value:g}")
        if step:
            increment = Decimal(str(step))
            value = lower + ((value - lower) // increment) * increment
        return float(value)

    def prepare_number(self, entity_id, value):
        minimum, maximum, step = self.number_limits(entity_id)
        if not minimum <= value <= maximum:
            raise HomeAssistantError(f"{entity_id} akzeptiert den Sollwert {value:g} nicht")
        if step and not math.isclose((value - minimum) / step, round((value - minimum) / step),
                                     abs_tol=1e-6, rel_tol=0):
            raise HomeAssistantError(f"{entity_id} unterstützt die Schrittweite für {value:g} nicht")

    def prepare_select(self, entity_id, *options):
        obj = self.hass.states.get(entity_id)
        if obj is None or obj.state in UNAVAILABLE or not set(options) <= set(obj.attributes.get("options", [])):
            raise HomeAssistantError(f"{entity_id} bietet die eingestellten Optionen nicht an")

    def matches(self, entity_id, value):
        state = self.state(entity_id)
        if isinstance(value, str):
            return state == value
        actual = finite(state)
        return actual is not None and math.isclose(actual, value, abs_tol=1e-6, rel_tol=0)

    async def async_write(self, entity_id, value):
        domain = entity_id.split(".", 1)[0]
        if isinstance(value, str):
            action, data = "select_option", {"option": value}
            self.prepare_select(entity_id, value)
        else:
            action, data = "set_value", {"value": value}
            self.prepare_number(entity_id, value)
        if self.matches(entity_id, value):
            return
        async with asyncio.timeout(8):
            await self.hass.services.async_call(
                domain, action, {"entity_id": entity_id, **data}, blocking=True,
            )

    async def async_confirm(self, checks):
        try:
            async with asyncio.timeout(12):
                while pending := [entity for entity, value in checks.items()
                                  if not self.matches(entity, value)]:
                    await asyncio.sleep(0.5)
        except TimeoutError as err:
            raise HomeAssistantError(
                f"Wechselrichter bestätigt die Sollwerte nicht: {', '.join(pending)}"
            ) from err

    def price_entity(self):
        if self.settings["tariff_mode"] != "price":
            return None
        entity_id = self.settings.get("price_sensor")
        return self.hass.states.get(entity_id) if entity_id else None

    def current_price(self):
        state = self.price_entity()
        if state is None:
            return None
        age = (dt_util.utcnow() - state.last_reported).total_seconds()
        if not 0 <= age <= self.settings["price_max_age_min"] * 60:
            return None
        return price_from_state(state)

    def is_charging(self):
        return (self.settings["tariff_mode"] == "price" and self.recovery is not None and not self.releasing
                and self.state(self.settings["command_state"]) == self.settings["charge_option"])

    def can_control(self, *, holding=False):
        automation = self.settings.get("interlock_automation")
        now = dt_util.now()
        continuing = holding or self.is_charging()
        if (self.stopping or not self.settings["control_enabled"]
                or not in_window(self.settings, now, self.current_price(), charging=continuing)
                or (automation and self.state(automation) != "off")):
            return False
        if self.settings["tariff_mode"] == "price":
            end, _ = price_window(
                price_periods(self.price_entity(), now), now.timestamp(),
                self.settings["price_limit_ct"], continuing=continuing,
            )
            return end != now.timestamp()
        return True

    async def async_apply(self, command):
        if self.releasing:
            return "idle" if await self.async_release() else "release_pending"
        holding = command == "hold"
        cfg = self.settings
        continuing_hold = (self.recovery is not None
                           and self.state(cfg["ems_state"]) == cfg["forced_mode"]
                           and self.state(cfg["command_state"]) == cfg["stop_option"])
        if command not in ("charge", "hold") or not self.can_control(holding=holding or continuing_hold):
            if self.recovery and not await self.async_release():
                return "release_pending"
            if self.settings["control_enabled"] and command in ("charge", "hold"):
                return "blocked"
            return "idle" if self.settings["control_enabled"] else "preview"

        try:
            charge_w = Decimal(str(grid_charge_power(cfg)))
            limit_scale = self.number_scale(cfg["charge_limit"], "W")
            limit = self.floor_number(cfg["charge_limit"], charge_w / limit_scale)
            power_scale = self.number_scale(cfg["forced_power"], "W")
            power = self.floor_number(cfg["forced_power"], Decimal(str(limit)) * limit_scale / power_scale)
            if power <= 0:
                raise HomeAssistantError("Unter der eingestellten Ladegrenze ist keine positive Zwangsladeleistung möglich")
            self.number_scale(cfg["max_soc_control"], "%")
            self.prepare_number(cfg["forced_power"], 0)
            self.prepare_number(cfg["max_soc_control"], 100)
            self.prepare_select(cfg["ems_control"], cfg["forced_mode"], cfg["normal_mode"])
            self.prepare_select(cfg["command_control"], cfg["charge_option"], cfg["stop_option"])
            if self.recovery is None:
                if (self.state(cfg["ems_state"]) != cfg["normal_mode"]
                        or self.state(cfg["command_state"]) != cfg["stop_option"]
                        or self.state(cfg["ems_control"]) != cfg["normal_mode"]
                        or self.state(cfg["command_control"]) != cfg["stop_option"]):
                    return "blocked"
                old_limit = finite(self.state(cfg["charge_limit"]))
                old_max = finite(self.state(cfg["max_soc_control"]))
                if old_limit is None or old_max is None:
                    return "blocked"
                release_limit = old_limit
                if (storage_charge_w := cfg.get("storage_charge_w")) is not None:
                    storage_limit = Decimal(str(storage_charge_w)) / limit_scale
                    release_limit = min(Decimal(str(old_limit)), storage_limit)
                release_limit = self.floor_number(cfg["charge_limit"], release_limit)
                recovery = {key: cfg[key] for key in (*CONTROL_TARGETS, *CONTROL_READBACK, *CONTROL_OPTIONS)}
                recovery.update(old_limit=old_limit, old_max=old_max, release_limit=release_limit)
                await self.store.async_save(recovery)
                if await self.store.async_load() != recovery:
                    raise HomeAssistantError("Vorherige Wechselrichtereinstellungen konnten nicht gesichert werden")
                self.recovery = recovery
            elif (self.state(cfg["ems_state"]) not in (cfg["forced_mode"], cfg["normal_mode"])
                  or self.state(cfg["command_state"]) not in (cfg["charge_option"], cfg["stop_option"])):
                raise HomeAssistantError("Unerwarteter Betriebszustand am Wechselrichter")

            if holding:
                await self.async_write(cfg["command_control"], cfg["stop_option"])
            limits = {cfg["charge_limit"]: limit, cfg["max_soc_control"]: 100}
            for entity, value in limits.items():
                await self.async_write(entity, value)
            await self.async_confirm(limits)
            if not self.can_control(holding=holding or continuing_hold):
                return "idle" if await self.async_release() else "release_pending"
            await self.async_write(cfg["ems_control"], cfg["forced_mode"])
            await self.async_confirm({cfg["ems_state"]: cfg["forced_mode"]})
            if command == "charge":
                await self.async_write(cfg["forced_power"], power)
                await self.async_confirm({**limits, cfg["forced_power"]: power})
                if not self.can_control(holding=continuing_hold):
                    return "idle" if await self.async_release() else "release_pending"
                await self.async_write(cfg["command_control"], cfg["charge_option"])
                await self.async_confirm({
                    **limits, cfg["forced_power"]: power, cfg["command_state"]: cfg["charge_option"],
                })
            else:
                await self.async_confirm({cfg["command_state"]: cfg["stop_option"]})
            if not self.can_control(holding=holding):
                return "idle" if await self.async_release() else "release_pending"
            return command
        except (HomeAssistantError, TimeoutError, OSError) as err:
            LOGGER.warning("Wechselrichtersteuerung fehlgeschlagen: %s", err)
            if self.recovery and not await self.async_release():
                return "release_pending"
            return "blocked"

    async def async_release(self):
        cfg = self.recovery
        if cfg is None:
            return True
        self.releasing = True
        try:
            # Try each stop action even if another service is temporarily down.
            for key, value in (("command_control", cfg["stop_option"]), ("forced_power", 0),
                               ("ems_control", cfg["normal_mode"])):
                try:
                    await self.async_write(cfg[key], value)
                except (HomeAssistantError, TimeoutError) as err:
                    LOGGER.debug("Freigabe von %s: %s", cfg[key], err)
            await self.async_confirm({
                cfg["ems_state"]: cfg["normal_mode"], cfg["command_state"]: cfg["stop_option"],
                cfg["forced_power"]: 0,
            })
            limits = {
                cfg["charge_limit"]: self.floor_number(
                    cfg["charge_limit"], cfg.get("release_limit", cfg["old_limit"]),
                ),
                cfg["max_soc_control"]: cfg["old_max"],
            }
            for entity, value in limits.items():
                await self.async_write(entity, value)
            await self.async_confirm(limits)
            await self.store.async_remove()
        except (HomeAssistantError, TimeoutError, OSError) as err:
            LOGGER.warning("Freigabe des Wechselrichters steht aus: %s", err)
            persistent_notification.async_create(
                self.hass,
                "Der Wechselrichter konnte noch nicht vollständig freigegeben werden. "
                "Netzladen Winter versucht es erneut. Bitte den Wechselrichterzustand prüfen.",
                title="Netzladen Winter: Freigabe ausstehend", notification_id=self.notification,
            )
            return False
        self.recovery = None
        self.releasing = False
        persistent_notification.async_dismiss(self.hass, self.notification)
        return True
