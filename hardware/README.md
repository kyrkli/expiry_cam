# Hardware

Schematic: [`kicad_schematic/schematic.pdf`](kicad_schematic/schematic.pdf) (KiCad project in
the same folder; wiring only, no PCB).

## Station

Raspberry Pi 5 (8 GB) with the Active Cooler, the official 27 W USB-C power supply and an A2
microSD card.

## Scanner parts

| Part | Model | Note |
|---|---|---|
| Computer | Raspberry Pi 3A+ | 5 GHz Wi-Fi, full-size CSI connector for Camera Module 3 |
| Storage | 64 GB A2 microSD | |
| Camera | Raspberry Pi Camera Module 3 (IMX708) | autofocus; mounted upside down, so photos use `--rotation 180` |
| Barcode | GM67 UART module | 3.3 V logic, 9600 baud |
| Screen | 1.3" OLED 128×64, SH1106, I²C | address `0x3C` |
| Buttons | 2 push buttons | trigger (click = photo, hold = barcode), power (hold = shut down, double = reboot) |
| Battery | Keeppower 2S1P 18650, 3400 mAh, with BMS | 7.2 V nominal, 8.4 V full |
| Charger | Hailege 2S USB-C boost charger, 8.4 V CC/CV | |
| Buck converter | Mini560 PRO, 5 V | powers the Pi through a micro-USB plug |
| Battery monitor | ADS1115 + 100 kΩ / 47 kΩ divider (1 %) + 100 nF | address `0x48` |
| Switch | KCD3 rocker, ON-OFF-ON | `CHARGE` / `OFF` / `RUN` |
| Case | 3D-printed pistol grip | camera and GM67 at the front, battery in the handle |

## Power
The Pi is physically off while charging. Measured runtime with an idle scanner: about 21 h.

## Pinout (BCM / physical pin)

| Signal | GPIO | Pin | Goes to |
|---|---|---|---|
| Power button | GPIO23 | 16 | button → GND (internal pull-up) |
| Trigger | GPIO24 | 18 | button → GND (internal pull-up) |
| I²C SDA | GPIO2 | 3 | OLED + ADS1115 |
| I²C SCL | GPIO3 | 5 | OLED + ADS1115 |
| UART TX | GPIO14 | 8 | → GM67 RX |
| UART RX | GPIO15 | 10 | ← GM67 TX |
| 3.3 V / GND | | 1, 17 / 6, 9 | OLED and ADS1115 |

## Notes

- Solder the I²C wiring: thin wires in lever clamps caused display errors (`Errno 5`).
- Keep one set of pull-ups on the I²C bus: the ones on the ADS1115 board were removed.
- The UART must be free for the GM67: `dtoverlay=disable-bt` and no serial console
  ([scanner setup](../README.md#scanner-pi-3a)).
