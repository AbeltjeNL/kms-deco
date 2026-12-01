# Een ESP32 met ESPHome gebruiken om KMSdeco-kerstverlichting aan te sturen vanuit Home Assistant.

Reverse engineered uit de **KMSdeco v2.9 Android app** en doormiddel van **Andoid BTSnooping**.
>[KMS Deco (10 FUNCTIONS) SMART FLAGPOLE LIGHT](http://www.kmsdeco.com/10-functions-smart-flagpole-light_p0660.html)

## Hoe de app praat

De app maakt **geen** Bluetooth-verbinding (geen GATT, geen services/characteristics). Hij zendt een
*niet-verbindbare BLE-advertentie* uit en de lichtcontroller luistert passief mee. Daarom is er ook
geen terugkoppeling: de lampen melden nooit hun status.

De truc: de controller heeft een goedkope 2,4 GHz-ontvanger (XN297/nRF24-achtig), geen echte BLE-chip.
De app "pre-whitent" de manufacturer data met de BLE-whitening-LFSR voor **kanaal 37** en spiegelt de
bits van het adres. Als de BLE-radio de data daarna zelf whitent, heffen die twee elkaar op en staat er
op de lucht precies een frame dat de 2,4 GHz-ontvanger herkent.

### Advertentie

| Veld | Waarde |
|---|---|
| Type | `ADV_NONCONN_IND`, alle kanalen, geen Flags-AD (moet zo: offset van de whitening) |
| AD-structuur | `18 FF 71 0F` + 21 bytes payload (manufacturer data, company ID `0x0F71`) |
| Duur | app zendt elk commando ±1 s uit |

### Payload (vóór whitening, 33-byte buffer, alleen byte 12..32 wordt verzonden)

| Byte | Inhoud |
|---|---|
| 0..11 | `00` — staan symbool voor PDU-header + AdvA + AD-header, zodat de whitening uitlijnt |
| 12..18 | bit-gespiegeld adres: `71 0F 55 63 5B 16 2C` in volgorde [0,1,2,6,5,4,3] |
| 19 | `CF` |
| 20 | `0C` |
| 21..23 | remote-ID `83 67 19` (**vast in de app, voor iedere telefoon hetzelfde**) |
| 24..25 | `00 00` |
| 26 | pagina: `0` = bediening, `1` = groep instellen (koppelen) |
| 27 | groep-bitmasker (bit0 = groep 1 … bit7 = groep 8) |
| 28 | toetscode (zie hieronder); `0` bij koppelen |
| 29 | `(byte26 + byte27 + byte28) & 0xFF` |
| 30 | `00` |
| 31 | `01` |
| 32 | checksum: som van byte 21..31 (mod 256) |

Daarna: whitening met seed 37 over byte 0..32, en byte 12..32 gaan de lucht in.

### Toetscodes (hoofdscherm van de app)

| Code | Functie | Code | Functie |
|---|---|---|---|
| 1 | AAN | 2 | UIT |
| 3 | 1. Combination | 4 | 2. In waves |
| 5 | 3. Sequential | 6 | 4. Slow glow |
| 7 | 5. Chasing/flash | 8 | 6. Slow fade |
| 9 | 7. Twinkle/flash | 10 | 8. Steady on (A) |
| 11 | 9. Steady on (B) | 12 | 10. Steady on |
| 13..16 | Dimmer stap 0..3 | 17..20 | Snelheid stap 0..3 |
| 21 | Timer 4 u aan | 22 | Timer 6 u aan |
| 23 | Timer 8 u aan | 24 | 6u aan/6u uit (of 3u aan/9u uit) |
| 25 | Timer uit | | |

Koppelen ("Device" → "Device Setting" → Group N): pagina `1`, byte 27 = bit van de groep, toets `0`.
Vermoedelijk werkt dit zoals bij de meeste van deze controllers: stroom eraf en erop, en binnen een paar
seconden de koppelknop indrukken. Standaard stuurt de app groep 1 aan.

> Oudere schermen in de app (`Device1Screen`/`Device2Screen`) gebruiken pagina 1 met een ander
> formaat; die worden in versie 2.9 niet meer getoond en zitten hier niet in.

## Optie A — ESP32 met ESPHome (aanbevolen)

Een gewone HA Bluetooth-proxy kan geen eigen advertenties uitzenden, dus je hebt een (losse) ESP32 nodig.

1. Kopieer de map `esphome/` naar je ESPHome-configmap (of zet `components/` ernaast).
2. Zorg voor `wifi_ssid`, `wifi_password`, `api_encryption_key` en `ota_password` in je `secrets.yaml`.
3. Flash `kerstverlichting.yaml` op een klassieke ESP32 (ESP32-WROOM; C3/S3 werkt ook, pas `board` aan).
4. In HA verschijnen: een **lamp** (aan/uit + helderheid in 4 stappen), selects **Programma**,
   **Snelheid**, **Timer** en een knop **Koppel aan groep 1**.

Meerdere groepen los aansturen? Zet `groups: [1, 2]` om ze samen te sturen, of gebruik
`id(kms).send_key_to(key, mask)` in een eigen lambda.

De status in HA is *optimistisch*: als iemand de afstandsbediening of de app gebruikt, weet HA dat niet.

## Optie B — testen vanaf Linux (bijv. een Raspberry Pi)

```bash
python3 kmsdeco.py on                     # toont alleen de payload
sudo python3 kmsdeco.py on --send         # zendt uit via hcitool (BlueZ)
sudo python3 kmsdeco.py mode3 --send
sudo python3 kmsdeco.py dim2 --send
sudo python3 kmsdeco.py off -g all --send
```

macOS kan dit niet: CoreBluetooth laat geen eigen manufacturer data adverteren.

Pakketten terugvertalen (bijv. wat je ESP32 uitzendt, gezien in nRF Connect):

```bash
python3 kmsdeco.py decode 18ff710f188752d72e336d1f92d054c1ba980825c938fc70a9
# -> page 0, groups 1, key 2, command 'off', checksum_ok True
```

## Gecontroleerd

- Encoder in Python en C++ geeft byte-voor-byte dezelfde output als de originele `BlueSend.send()`
  uit de app (gecompileerd en uitgevoerd met 6 testvectoren).
- **Android HCI-snoop-log** alle 58 KMSdeco-uitzendingen in de log (twee keer de volledige
  reeks: uit, aan, 10 programma's, dimmer 0–3, snelheid 0–3, alle timers, koppelen aan groep 1) zijn
  byte-voor-byte gelijk aan wat deze encoder maakt.
- Wat de app volgens de log precies doet: legacy-advertentie (scannable, niet-verbindbaar), interval
  100–131 ms, alle drie de advertentiekanalen, elke keer een nieuw willekeurig adres, ±1,0 s per commando.
  De ESP32 zendt sneller (20 ms) en non-connectable; dat maakt voor de ontvanger niet uit, want die kijkt
  alleen naar de bits ná het adresveld.
- De lampen zenden niets terug: geen enkel scanresultaat met de KMSdeco-ID. De app scant wel naar
  `0xFFF0`-pakketten (overblijfsel uit de SDK), maar gebruikt die nergens.
- ESPHome-config valideert met ESPHome 2026.11.1 en de firmware compileert.
- Nog niet op de echte lampen getest.
