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
        # Advertising interval (Android LOW_LATENCY is ~100 ms; faster is more reliable).
        cv.Optional(CONF_INTERVAL, default="20ms"): cv.All(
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
    request_bluetooth()
