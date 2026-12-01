"""ESPHome external component: KMSdeco / com.ruixin.led2020 christmas lights (BLE advertising)."""
import esphome.codegen as cg
from esphome.components import esp32_ble
from esphome.components.esp32 import request_bluetooth
from esphome.components.esp32_ble import CONF_BLE_ID
import esphome.config_validation as cv
from esphome.const import CONF_ID

AUTO_LOAD = ["esp32_ble"]
DEPENDENCIES = ["esp32"]
CODEOWNERS = []

CONF_GROUPS = "groups"
CONF_DURATION = "duration"
CONF_INTERVAL = "interval"
CONF_MIN_DURATION = "min_duration"

kmsdeco_ns = cg.esphome_ns.namespace("kmsdeco")
KMSDeco = kmsdeco_ns.class_("KMSDeco", cg.Component)

CONFIG_SCHEMA = cv.Schema(
    {
        cv.GenerateID(): cv.declare_id(KMSDeco),
        cv.GenerateID(CONF_BLE_ID): cv.use_id(esp32_ble.ESP32BLE),
        # Group(s) this controller talks to (1..8), like "Group Choice" in the app.
        cv.Optional(CONF_GROUPS, default=[1]): cv.All(
            cv.ensure_list(cv.int_range(min=1, max=8)), cv.Length(min=1)
        ),
        # How long each command is broadcast. The app uses 1000 ms.
        cv.Optional(CONF_DURATION, default="1000ms"): cv.All(
            cv.positive_time_period_milliseconds,
            cv.Range(min=cv.TimePeriod(milliseconds=100), max=cv.TimePeriod(seconds=5)),
        ),
        # A newer command cuts the running one short after this time (the app does it instantly).
        cv.Optional(CONF_MIN_DURATION, default="300ms"): cv.All(
            cv.positive_time_period_milliseconds,
            cv.Range(min=cv.TimePeriod(milliseconds=50), max=cv.TimePeriod(seconds=5)),
        ),
        # Advertising interval. 100 ms matches the app; at 20 ms the lights react to on/off
        # only when the burst ends.
        cv.Optional(CONF_INTERVAL, default="100ms"): cv.All(
            cv.positive_time_period_milliseconds,
            cv.Range(min=cv.TimePeriod(milliseconds=20), max=cv.TimePeriod(milliseconds=200)),
        ),
    }
).extend(cv.COMPONENT_SCHEMA)

FINAL_VALIDATE_SCHEMA = esp32_ble.validate_variant


async def to_code(config):
    var = cg.new_Pvariable(config[CONF_ID])
    parent = await cg.get_variable(config[CONF_BLE_ID])
    esp32_ble.register_gap_event_handler(parent, var)
    await cg.register_component(var, config)

    mask = 0
    for g in config[CONF_GROUPS]:
        mask |= 1 << (g - 1)
    cg.add(var.set_groups(mask))
    cg.add(var.set_duration(config[CONF_DURATION].total_milliseconds))
    cg.add(var.set_interval(config[CONF_INTERVAL].total_milliseconds))
    cg.add(var.set_min_duration(config[CONF_MIN_DURATION].total_milliseconds))
    request_bluetooth()
