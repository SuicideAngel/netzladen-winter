"""Entity suggestions for M. Kaiser's single-inverter Sungrow Modbus package."""

_ENTITIES = {
    # These are registry unique IDs from the package, independent of entity names.
    "battery_soc": ("sensor", "modbus", "sg_battery_level"),
    "min_soc": ("sensor", "modbus", "uid_sg_battery_min_soc"),
    "max_soc": ("sensor", "modbus", "uid_sg_battery_max_soc"),
    "capacity_sensor": ("sensor", "modbus", "uid_battery_capacity_high_precision"),
    "backup_soc": ("sensor", "modbus", "sg_battery_reserved_soc_for_backup"),
    "house_energy": ("sensor", "template", "sg_total_consumed_energy"),
    "pv_energy": ("sensor", "modbus", "sg_total_pv_generation"),
    "grid_import": ("sensor", "modbus", "sg_total_imported_energy"),
    "grid_export": ("sensor", "modbus", "sg_total_exported_energy"),
    "battery_charge": ("sensor", "modbus", "sg_total_battery_charge"),
    "battery_discharge": ("sensor", "modbus", "sg_total_battery_discharge"),
    "charge_limit": ("number", "template", "uid_battery_max_charge_power"),
    "forced_power": ("number", "template", "uid_battery_forced_charge_discharge_power"),
    "max_soc_control": ("number", "template", "uid_battery_max_soc"),
    "ems_control": ("select", "template", "uid_ems_mode"),
    "command_control": ("select", "template", "uid_battery_forced_charge_discharge"),
}


def suggest_entities(registry, states):
    """Suggest registered, enabled entities for the standard single inverter."""
    if any(
        entry.platform == "modbus" and entry.unique_id.startswith("sg_battery_level_inv_")
        for entry in registry.entities.values()
    ):
        return {}

    suggested = {}
    for key, identity in _ENTITIES.items():
        entity_id = registry.async_get_entity_id(*identity)
        if entity_id is not None and not registry.async_get(entity_id).disabled:
            suggested[key] = entity_id
    if "battery_soc" not in suggested:
        return {}

    # The optional register is unsupported on some firmware. The manual capacity
    # remains available when the register has no usable reading.
    if entity_id := suggested.get("capacity_sensor"):
        state = states.get(entity_id)
        try:
            valid_capacity = (
                state is not None and state.attributes.get("unit_of_measurement") == "kWh"
                and 1 <= float(state.state) <= 1000
            )
        except ValueError:
            valid_capacity = False
        if not valid_capacity:
            suggested.pop("capacity_sensor")

    # The reserve register may still hold a nonzero setting with backup mode off.
    backup_mode = registry.async_get_entity_id("switch", "modbus", "sg_backup_mode_switch")
    if backup_mode is None or not states.is_state(backup_mode, "on"):
        suggested.pop("backup_soc", None)

    # The package's template selects read the actual Modbus registers for state.
    for target, readback in (("ems_control", "ems_state"), ("command_control", "command_state")):
        if target in suggested:
            suggested[readback] = suggested[target]
    return suggested
