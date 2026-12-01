#pragma once

#include "esphome/core/component.h"
#include "esphome/components/esp32_ble/ble.h"

#ifdef USE_ESP32
#include <esp_gap_ble_api.h>
#include <array>
#include <deque>

namespace esphome {
namespace kmsdeco {

using Payload = std::array<uint8_t, 21>;

// Key codes of the KMSdeco app main screen (NewDeviceScreen)
enum Key : uint8_t {
  KEY_ON = 1,
  KEY_OFF = 2,
  KEY_MODE_FIRST = 3,    // 3..12 = mode 1..10
  KEY_DIMMER_FIRST = 13, // 13..16 = dimmer step 0..3
  KEY_SPEED_FIRST = 17,  // 17..20 = speed step 0..3
  KEY_TIMER_4H = 21,
  KEY_TIMER_6H = 22,
  KEY_TIMER_8H = 23,
  KEY_TIMER_CYCLE = 24,  // "6H ON 6H OFF / 3H ON 9H OFF"
  KEY_TIMER_OFF = 25,
};

class KMSDeco : public Component {
 public:
  void setup() override;
  void loop() override;
  void dump_config() override;
  float get_setup_priority() const override { return setup_priority::AFTER_BLUETOOTH; }

  void set_groups(uint8_t mask) { this->groups_ = mask; }
  void set_duration(uint32_t ms) { this->duration_ = ms; }
  void set_interval(uint32_t ms) { this->interval_ = ms; }
  void set_min_duration(uint32_t ms) { this->min_duration_ = ms; }

  void gap_event_handler(esp_gap_ble_cb_event_t event, esp_ble_gap_cb_param_t *param);

  // ---- public API for lambdas ----
  void send_key(uint8_t key) { this->send_key_to(key, this->groups_); }
  void send_key_to(uint8_t key, uint8_t groups);
  void turn_on();
  void turn_off();
  void set_mode(int mode);        // 1..10
  void set_dimmer(int step);      // 0..3
  void set_speed(int step);       // 0..3 (as on the slider in the app)
  void set_timer(int option);     // 0 = off, 1 = 4h, 2 = 6h, 3 = 8h, 4 = 6on/6off|3on/9off
  void pair_group(int group);     // 1..8, "Device Setting" page in the app
  void write_level(float state);  // for a template float output behind a monochromatic light
  bool is_on() const { return this->on_; }

  static Payload build_payload(uint8_t a, uint8_t b, uint8_t c, uint8_t d, uint8_t e = 0);

 protected:
  enum class State : uint8_t { IDLE, CONFIGURING, ADVERTISING, STOPPING };

  void enqueue_(const Payload &p);
  void start_next_();

  uint8_t groups_{0x01};
  uint32_t duration_{1000};
  uint32_t interval_{100};
  uint32_t min_duration_{300};  // a newer command may cut the running one short after this
  esp_ble_adv_params_t adv_params_{};
  std::deque<Payload> queue_;
  State state_{State::IDLE};
  uint32_t state_since_{0};
  bool on_{false};
  int8_t dimmer_{-1};
};

}  // namespace kmsdeco
}  // namespace esphome

#endif
