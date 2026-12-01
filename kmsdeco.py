#!/usr/bin/env python3
"""KMSdeco BLE-advertising protocol.

Reverse engineered from KMSdeco 2.9 (com.ruixin.led2020.blue.BlueSend).
The app does NOT connect over GATT. It broadcasts a non-connectable BLE
advertisement whose manufacturer data (company id 0x0F71) is pre-whitened so
that, after the BLE radio applies its own channel-37 whitening, the bits on air
form a 2.4 GHz frame for the cheap XN297-style receiver in the light controller.
"""
import argparse, shutil, subprocess, sys, time

COMPANY_ID = 0x0F71                     # 3953, little-endian on air: 71 0F
PREAMBLE = bytes([0x71, 0x0F, 0x55, 0x63, 0x5B, 0x16, 0x2C, 0xCF])  # "yinDaoMa"
REMOTE_ID = bytes([0x83, 0x67, 0x19])   # "macMa" (fixed in the app, identical for every phone)

# Key codes used by the main screen (NewDeviceScreen)
KEYS = {
    "on": 1, "off": 2,
    "combination": 3, "in_waves": 4, "sequential": 5, "slow_glow": 6,
    "chasing_flash": 7, "slow_fade": 8, "twinkle_flash": 9,
    "steady_on_a": 10, "steady_on_b": 11, "steady_on": 12,
    # dimmer 0..3 -> 13..16, speed 0..3 -> 17..20
    "timer_4h": 21, "timer_6h": 22, "timer_8h": 23,
    "timer_6on6off_3on9off": 24, "timer_off": 25,
}
MODES = ["combination", "in_waves", "sequential", "slow_glow", "chasing_flash",
         "slow_fade", "twinkle_flash", "steady_on_a", "steady_on_b", "steady_on"]


def _rev8(b: int) -> int:
    return int(f"{b & 0xFF:08b}"[::-1], 2)


def _whiten(buf: bytearray, seed: int) -> None:
    """Exact port of BlueSend.whitening_init/whitening_output/whitening_decode."""
    reg = [1] + [(seed >> (6 - i)) & 1 for i in range(1, 7)]
    for i in range(len(buf)):
        out = 0
        for bit in range(8):
            fb = reg[3] ^ reg[6]
            reg[3], reg[2], reg[1], reg[0] = reg[2], reg[1], reg[0], reg[6]
            reg[6], reg[5], reg[4] = reg[5], reg[4], fb
            out |= (((buf[i] >> bit) & 1) ^ reg[0]) << bit
        buf[i] = out


def build_payload(a: int, b: int, c: int = 0, d: int = 0, e: int = 0) -> bytes:
    """BlueSend.send(a, b, c, d, e) -> 21-byte manufacturer payload (after company id)."""
    p = bytearray(33)
    for i, j in enumerate((0, 1, 2, 6, 5, 4, 3)):
        p[12 + i] = _rev8(PREAMBLE[j])
    p[19] = 0xCF
    p[20] = 0x0C
    p[21:24] = REMOTE_ID
    p[24] = p[25] = 0
    p[26], p[27], p[28], p[29], p[30] = (x & 0xFF for x in (a, b, c, d, e))
    p[31] = 1
    p[32] = sum(p[21:32]) & 0xFF
    _whiten(p, 37)               # bytes 0..11 stand in for PDU header + AdvA + AD header
    return bytes(p[12:33])


def control(key: int, groups: int = 0x01) -> bytes:
    """Control page: key code to the selected group bitmask (bit0 = Group1 ... bit7 = Group8)."""
    return build_payload(0, groups, key, (0 + groups + key) & 0xFF)


def assign_group(group: int) -> bytes:
    """'Device Setting' page: put a light into group 1..8 (pairing, see README)."""
    bit = 1 << (group - 1)
    return build_payload(1, bit, 0, (1 + bit) & 0xFF)


def decode(payload: bytes) -> dict:
    """Reverse of build_payload: 21-byte payload (or full adv data) -> fields + checks."""
    if len(payload) == 25 and payload[:4] == bytes([0x18, 0xFF, 0x71, 0x0F]):
        payload = payload[4:]
    if len(payload) != 21:
        raise ValueError("expected 21-byte payload or 25-byte adv data")
    ks = bytearray(33)
    _whiten(ks, 37)
    raw = bytes(a ^ b for a, b in zip(payload, ks[12:]))   # raw[i] == buffer[12 + i]
    page, groups, key = raw[14], raw[15], raw[16]
    names = {v: n for n, v in KEYS.items()}
    names.update({13 + i: f"dim{i}" for i in range(4)})
    names.update({17 + i: f"speed{i}" for i in range(4)})
    return {
        "page": page, "groups": groups, "key": key,
        "command": (names.get(key, "?") if page == 0 else f"pair (group mask 0x{groups:02x})"),
        "remote_id": raw[9:12].hex(),
        "checksum_ok": raw[17] == (page + groups + key) & 0xFF and raw[20] == sum(raw[9:20]) & 0xFF,
        "header_ok": payload[:9] == build_payload(0, 0)[:9],
    }


def adv_data(payload: bytes) -> bytes:
    """Full legacy advertising data: a single manufacturer-specific AD structure, no Flags."""
    body = bytes([0xFF, COMPANY_ID & 0xFF, COMPANY_ID >> 8]) + payload
    return bytes([len(body)]) + body


def _hci(*args):
    subprocess.run(["hcitool", "-i", HCI_DEV, "cmd", *args], check=True, stdout=subprocess.DEVNULL)


HCI_DEV = "hci0"


def broadcast_linux(payload: bytes, seconds: float = 1.0) -> None:
    """Send via raw HCI on Linux/BlueZ (needs root and hcitool). Same 1 s burst as the app."""
    if not shutil.which("hcitool"):
        sys.exit("hcitool not found (apt install bluez / bluez-deprecated)")
    data = adv_data(payload)
    data = data + bytes(31 - len(data))
    _hci("0x08", "0x000a", "00")                                   # adv off
    # interval 0x20 (20 ms), ADV_NONCONN_IND(3), random addr(1), channel map: all(7)
    _hci("0x08", "0x0006", "20", "00", "20", "00", "03", "00", "00",
         "00", "00", "00", "00", "00", "00", "07", "00")
    _hci("0x08", "0x0008", f"{len(adv_data(payload)):02x}", *[f"{x:02x}" for x in data])
    _hci("0x08", "0x000a", "01")                                   # adv on
    time.sleep(seconds)
    _hci("0x08", "0x000a", "00")


def main():
    global HCI_DEV
    ap = argparse.ArgumentParser(description="KMSdeco christmas light controller")
    ap.add_argument("command", help="on|off|mode1..mode10|<mode name>|dim0..3|speed0..3|"
                                     "timer_4h|timer_6h|timer_8h|timer_6on6off_3on9off|timer_off|pair1..8|decode")
    ap.add_argument("hex", nargs="*", help="payload(s) for 'decode'")
    ap.add_argument("-g", "--groups", default="1", help="group(s) to control, e.g. 1 or 1,3 or all")
    ap.add_argument("--send", action="store_true", help="broadcast via hcitool (Linux, root)")
    ap.add_argument("--hci", default="hci0")
    ap.add_argument("--seconds", type=float, default=1.0)
    a = ap.parse_args()
    HCI_DEV = a.hci
    groups = 0xFF if a.groups == "all" else sum(1 << (int(g) - 1) for g in a.groups.split(","))
    cmd = a.command.lower()
    if cmd == "decode":
        sys.exit("usage: kmsdeco.py decode <hex> [<hex> ...]") if not a.hex else None
        for h in a.hex:
            print(h, "->", decode(bytes.fromhex(h.replace(":", "").replace(" ", ""))))
        return
    if cmd.startswith("pair"):
        payload = assign_group(int(cmd[4:]))
    else:
        if cmd.startswith("mode") and cmd[4:].isdigit():
            key = 2 + int(cmd[4:])
        elif cmd.startswith("dim"):
            key = 13 + int(cmd[3:])
        elif cmd.startswith("speed"):
            key = 17 + int(cmd[5:])
        else:
            key = KEYS[cmd]
        payload = control(key, groups)
    print("manufacturer 0x%04X payload: %s" % (COMPANY_ID, payload.hex()))
    print("raw adv data            : %s" % adv_data(payload).hex())
    if a.send:
        broadcast_linux(payload, a.seconds)


if __name__ == "__main__":
    main()
