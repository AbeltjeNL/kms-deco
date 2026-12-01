# Using an ESP32 with ESPHome to control KMSdeco christmas lights from Home Assistant.

Reverse engineered from the **KMSdeco v2.9 Android app** and using **Android BTSnooping**.
>[KMS Deco (10 FUNCTIONS) SMART FLAGPOLE LIGHT](http://www.kmsdeco.com/10-functions-smart-flagpole-light_p0660.html)

## How the app talks

The app does **not** make a Bluetooth connection (no GATT, no services/characteristics). It broadcasts a
*non-connectable BLE advertisement* and the light controller listens passively. That is also why there is
no feedback: the lights never report their state.

The trick: the controller has a cheap 2.4 GHz receiver (XN297/nRF24-like), not a real BLE chip. The app
"pre-whitens" the manufacturer data with the BLE whitening LFSR for **channel 37** and bit-reverses the
address. When the BLE radio then applies its own whitening, the two cancel out and what goes over the air
is exactly a frame the 2.4 GHz receiver recognises.

### Advertisement

| Field | Value |
|---|---|
| Type | `ADV_NONCONN_IND`, all channels, no Flags AD (required: whitening offset) |
| AD structure | `18 FF 71 0F` + 21-byte payload (manufacturer data, company ID `0x0F71`) |
| Duration | the app broadcasts each command for ~1 s |

### Payload (before whitening, 33-byte buffer, only bytes 12..32 are transmitted)

| Byte | Content |
|---|---|
| 0..11 | `00` — placeholders for PDU header + AdvA + AD header, so the whitening lines up |
| 12..18 | bit-reversed address: `71 0F 55 63 5B 16 2C` in order [0,1,2,6,5,4,3] |
| 19 | `CF` |
| 20 | `0C` |
| 21..23 | remote ID `83 67 19` (**hard-coded in the app, identical for every phone**) |
| 24..25 | `00 00` |
| 26 | page: `0` = control, `1` = group setup (pairing) |
| 27 | group bitmask (bit0 = group 1 … bit7 = group 8) |
| 28 | key code (see below); `0` when pairing |
| 29 | `(byte26 + byte27 + byte28) & 0xFF` |
| 30 | `00` |
| 31 | `01` |
| 32 | checksum: sum of bytes 21..31 (mod 256) |

Then: whitening with seed 37 over bytes 0..32, and bytes 12..32 go on air.

### Key codes (app main screen)

| Code | Function | Code | Function |
|---|---|---|---|
| 1 | ON | 2 | OFF |
| 3 | 1. Combination | 4 | 2. In waves |
| 5 | 3. Sequential | 6 | 4. Slow glow |
| 7 | 5. Chasing/flash | 8 | 6. Slow fade |
| 9 | 7. Twinkle/flash | 10 | 8. Steady on (A) |
| 11 | 9. Steady on (B) | 12 | 10. Steady on |
| 13..16 | Dimmer step 0..3 | 17..20 | Speed step 0..3 |
| 21 | Timer 4 h on | 22 | Timer 6 h on |
| 23 | Timer 8 h on | 24 | 6 h on/6 h off (or 3 h on/9 h off) |
| 25 | Timer off | | |

Pairing ("Device" → "Device Setting" → Group N): page `1`, byte 27 = the group's bit, key `0`.
Probably works like most of these controllers: power-cycle the lights and press the pair button within a
few seconds. By default the app controls group 1.

> Older screens in the app (`Device1Screen`/`Device2Screen`) use page 1 with a different format; they
> are no longer shown in version 2.9 and are not included here.

## Option A — ESP32 with ESPHome (recommended)

A regular HA Bluetooth proxy cannot broadcast its own advertisements, so you need a (dedicated) ESP32.

1. Copy the `esphome/` folder into your ESPHome config folder (or put `components/` next to it).
2. Make sure `wifi_ssid`, `wifi_password`, `api_encryption_key` and `ota_password` are in your `secrets.yaml`.
3. Flash `kerstverlichting.yaml` to a classic ESP32 (ESP32-WROOM; C3/S3 also work, adjust `board`).
4. In HA you get: a **light** (on/off + brightness in 4 steps), selects **Programma** (mode),
   **Snelheid** (speed), **Timer** and a button **Koppel aan groep 1** (pair to group 1).

Control several groups? Set `groups: [1, 2]` to control them together, or use
`id(kms).send_key_to(key, mask)` in your own lambda.

The state in HA is *optimistic*: if someone uses the remote or the app, HA won't know.

## Option B — testing from Linux (e.g. a Raspberry Pi)

```bash
python3 kmsdeco.py on                     # only prints the payload
sudo python3 kmsdeco.py on --send         # broadcasts via hcitool (BlueZ)
sudo python3 kmsdeco.py mode3 --send
sudo python3 kmsdeco.py dim2 --send
sudo python3 kmsdeco.py off -g all --send
```

macOS can't do this: CoreBluetooth does not allow advertising custom manufacturer data.

Decoding packets (e.g. what your ESP32 broadcasts, as seen in nRF Connect):

```bash
python3 kmsdeco.py decode 18ff710f188752d72e336d1f92d054c1ba980825c938fc70a9
# -> page 0, groups 1, key 2, command 'off', checksum_ok True
```

## Verified

- The Python and C++ encoders produce byte-for-byte the same output as the original `BlueSend.send()`
  from the app (compiled and run with 6 test vectors).
- **Android HCI snoop log** all 58 KMSdeco broadcasts in the log (the full sequence twice:
  off, on, 10 modes, dimmer 0–3, speed 0–3, all timers, pairing to group 1) are byte-for-byte identical
  to what this encoder produces.
- What the app does according to the log: legacy advertisement (scannable, non-connectable), interval
  100–131 ms, all three advertising channels, a new random address each time, ~1.0 s per command.
  The ESP32 broadcasts faster (20 ms) and non-connectable; this makes no difference to the receiver,
  which only looks at the bits after the address field.
- The lights send nothing back: not a single scan result with the KMSdeco ID. The app does scan for
  `0xFFF0` packets (a leftover from the SDK), but never uses them.
- The ESPHome config validates with ESPHome 2026.11.1 and the firmware compiles.
- Tested and working on a ESP32-WROOM32 but the board has to share Wi-Fi / Bluetooth and results in some lag with ON / OFF. Effects are working smooth and properly.
