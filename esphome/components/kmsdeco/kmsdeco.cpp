#include "kmsdeco.h"
#include "esphome/core/log.h"
#include "esphome/core/hal.h"

#ifdef USE_ESP32

namespace esphome {
namespace kmsdeco {

static const char *const TAG = "kmsdeco";

static const uint16_t COMPANY_ID = 0x0F71;
static const uint8_t PREAMBLE[8] = {0x71, 0x0F, 0x55, 0x63, 0x5B, 0x16, 0x2C, 0xCF};  // "yinDaoMa"
static const uint8_t REMOTE_ID[3] = {0x83, 0x67, 0x19};                              // "macMa"
static const size_t MAX_QUEUE = 8;

static uint8_t rev8(uint8_t b) {
  uint8_t r = 0;
  for (int i = 0; i < 8; i++) {
    r = (r << 1) | (b & 1);
    b >>= 1;
  }
  return r;
}

// Port of BlueSend.whitening_init/whitening_output/whitening_decode (7-bit LFSR, BLE whitening)
static void whiten(uint8_t *buf, size_t len, uint8_t seed) {
  uint8_t reg[7];
  reg[0] = 1;
  for (int i = 1; i < 7; i++)
    reg[i] = (seed >> (6 - i)) & 1;
  for (size_t i = 0; i < len; i++) {
    uint8_t out = 0;
    for (int bit = 0; bit < 8; bit++) {
      uint8_t fb = reg[3] ^ reg[6];
      reg[3] = reg[2];
      reg[2] = reg[1];
      reg[1] = reg[0];
      reg[0] = reg[6];
      reg[6] = reg[5];
      reg[5] = reg[4];
      reg[4] = fb;
      out |= (((buf[i] >> bit) & 1) ^ reg[0]) << bit;
    }
    buf[i] = out;
  }
}

Payload KMSDeco::build_payload(uint8_t a, uint8_t b, uint8_t c, uint8_t d, uint8_t e) {
  uint8_t p[33] = {0};
  static const uint8_t order[7] = {0, 1, 2, 6, 5, 4, 3};
  for (int i = 0; i < 7; i++)
    p[12 + i] = rev8(PREAMBLE[order[i]]);
  p[19] = 0xCF;
  p[20] = 0x0C;
  p[21] = REMOTE_ID[0];
  p[22] = REMOTE_ID[1];
  p[23] = REMOTE_ID[2];
  p[26] = a;
  p[27] = b;
  p[28] = c;
  p[29] = d;
  p[30] = e;
  p[31] = 1;
  uint8_t sum = 0;
  for (int i = 21; i < 32; i++)
    sum += p[i];
  p[32] = sum;
  // bytes 0..11 stand in for PDU header + AdvA + AD header, so the whitening stream lines up
  whiten(p, 33, 37);
  Payload out;
  for (int i = 0; i < 21; i++)
    out[i] = p[12 + i];
  return out;
}

void KMSDeco::setup() {
  uint16_t units = static_cast<uint16_t>(this->interval_ / 0.625f);
  this->adv_params_ = {};
  this->adv_params_.adv_int_min = units;
  this->adv_params_.adv_int_max = units;
  this->adv_params_.adv_type = ADV_TYPE_NONCONN_IND;
  this->adv_params_.own_addr_type = BLE_ADDR_TYPE_PUBLIC;
  this->adv_params_.peer_addr_type = BLE_ADDR_TYPE_PUBLIC;
  this->adv_params_.channel_map = ADV_CHNL_ALL;
  this->adv_params_.adv_filter_policy = ADV_FILTER_ALLOW_SCAN_ANY_CON_ANY;
}

void KMSDeco::dump_config() {
  ESP_LOGCONFIG(TAG, "KMSdeco christmas lights:");
  ESP_LOGCONFIG(TAG, "  Group mask: 0x%02X", this->groups_);
  ESP_LOGCONFIG(TAG, "  Duration: %u ms (min %u ms), interval: %u ms", (unsigned) this->duration_,
                (unsigned) this->min_duration_, (unsigned) this->interval_);
}

void KMSDeco::enqueue_(const Payload &p) {
  if (!this->queue_.empty() && this->queue_.back() == p)
    return;
  if (this->queue_.size() >= MAX_QUEUE) {
    // drop the oldest *waiting* command; the front one may be on air right now
    if (this->state_ != State::IDLE && this->queue_.size() > 1) {
      this->queue_.erase(this->queue_.begin() + 1);
    } else {
      this->queue_.pop_front();
    }
  }
  this->queue_.push_back(p);
}

void KMSDeco::send_key_to(uint8_t key, uint8_t groups) {
  ESP_LOGD(TAG, "Key %u -> groups 0x%02X", key, groups);
  this->enqueue_(build_payload(0, groups, key, (uint8_t) (groups + key)));
}

void KMSDeco::turn_on() {
  this->on_ = true;
  this->send_key(KEY_ON);
}

void KMSDeco::turn_off() {
  this->on_ = false;
  this->send_key(KEY_OFF);
}

void KMSDeco::set_mode(int mode) {
  if (mode < 1 || mode > 10)
    return;
  this->on_ = true;
  this->send_key(KEY_MODE_FIRST + mode - 1);
}

void KMSDeco::set_dimmer(int step) {
  if (step < 0 || step > 3)
    return;
  this->dimmer_ = step;
  this->send_key(KEY_DIMMER_FIRST + step);
}

void KMSDeco::set_speed(int step) {
  if (step < 0 || step > 3)
    return;
  this->send_key(KEY_SPEED_FIRST + step);
}

void KMSDeco::set_timer(int option) {
  static const uint8_t keys[5] = {KEY_TIMER_OFF, KEY_TIMER_4H, KEY_TIMER_6H, KEY_TIMER_8H, KEY_TIMER_CYCLE};
  if (option < 0 || option > 4)
    return;
  this->send_key(keys[option]);
}

void KMSDeco::pair_group(int group) {
  if (group < 1 || group > 8)
    return;
  uint8_t bit = 1 << (group - 1);
  ESP_LOGI(TAG, "Assigning lights to group %d", group);
  this->enqueue_(build_payload(1, bit, 0, (uint8_t) (1 + bit)));
}

void KMSDeco::write_level(float state) {
  if (state <= 0.0f) {
    if (this->on_)
      this->turn_off();
    return;
  }
  if (!this->on_)
    this->turn_on();
  int step = state <= 0.25f ? 0 : state <= 0.5f ? 1 : state <= 0.75f ? 2 : 3;
  if (step != this->dimmer_)
    this->set_dimmer(step);
}

void KMSDeco::start_next_() {
  const Payload &p = this->queue_.front();
  uint8_t adv[31];
  adv[0] = 3 + p.size();  // length of: type + company id + payload
  adv[1] = 0xFF;          // manufacturer specific data, must be the first AD structure (no Flags!)
  adv[2] = COMPANY_ID & 0xFF;
  adv[3] = COMPANY_ID >> 8;
  for (size_t i = 0; i < p.size(); i++)
    adv[4 + i] = p[i];
  esp_err_t err = esp_ble_gap_config_adv_data_raw(adv, 4 + p.size());
  if (err != ESP_OK) {
    ESP_LOGE(TAG, "esp_ble_gap_config_adv_data_raw failed: %s", esp_err_to_name(err));
    this->queue_.pop_front();
    return;
  }
  this->state_ = State::CONFIGURING;
  this->state_since_ = millis();
}

void KMSDeco::loop() {
  uint32_t now = millis();
  switch (this->state_) {
    case State::IDLE:
      if (!this->queue_.empty() && esp32_ble::global_ble != nullptr && esp32_ble::global_ble->is_active())
        this->start_next_();
      break;
    case State::ADVERTISING:
      // Like the app: a new command replaces the running one (after a few packets went out)
      if (now - this->state_since_ >= this->duration_ ||
          (this->queue_.size() > 1 && now - this->state_since_ >= this->min_duration_)) {
        esp_ble_gap_stop_advertising();
        if (!this->queue_.empty())
          this->queue_.pop_front();
        this->state_ = State::STOPPING;
        this->state_since_ = now;
      }
      break;
    case State::CONFIGURING:
    case State::STOPPING:
      if (now - this->state_since_ > 1000) {  // missed GAP event, recover
        ESP_LOGW(TAG, "GAP event timeout, resetting");
        if (this->state_ == State::CONFIGURING && !this->queue_.empty())
          this->queue_.pop_front();
        this->state_ = State::IDLE;
      }
      break;
  }
}

void KMSDeco::gap_event_handler(esp_gap_ble_cb_event_t event, esp_ble_gap_cb_param_t *param) {
  switch (event) {
    case ESP_GAP_BLE_ADV_DATA_RAW_SET_COMPLETE_EVT:
      if (this->state_ == State::CONFIGURING) {
        esp_err_t err = esp_ble_gap_start_advertising(&this->adv_params_);
        if (err != ESP_OK)
          ESP_LOGE(TAG, "esp_ble_gap_start_advertising failed: %s", esp_err_to_name(err));
      }
      break;
    case ESP_GAP_BLE_ADV_START_COMPLETE_EVT:
      if (this->state_ == State::CONFIGURING) {
        if (param->adv_start_cmpl.status != ESP_BT_STATUS_SUCCESS) {
          ESP_LOGE(TAG, "Advertising start failed (%d)", param->adv_start_cmpl.status);
          this->queue_.pop_front();
          this->state_ = State::IDLE;
        } else {
          this->state_ = State::ADVERTISING;
          this->state_since_ = millis();
        }
      }
      break;
    case ESP_GAP_BLE_ADV_STOP_COMPLETE_EVT:
      if (this->state_ == State::STOPPING)
        this->state_ = State::IDLE;
      break;
    default:
      break;
  }
}

}  // namespace kmsdeco
}  // namespace esphome

#endif
