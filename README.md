# Expiry cam

<img src="docs/bot_avatar.png" alt="Bot avatar: a fridge with eyes and a clock" width="110" align="right">

A handheld scanner that keeps track of expiry dates. Take a photo of the date on a package, scan its
barcode, and a home server reads the date, looks up the product and a Telegram bot reminds you
before it expires.

- **Scanner**: Raspberry Pi 3A+, Camera Module 3, GM67 barcode engine, 1.3" OLED, 2S battery
  (about 21 h idle).
- **Station**: Raspberry Pi 5. Date recognition with PaddleOCR, product names from
  [Open Food Facts](https://world.openfoodfacts.org), everything in SQLite.
- **Telegram bot**: a reminder every morning, the list grouped by urgency, edit dates and names,
  delete products.

![OLED screens](docs/oled_screens.png)

## How it works

```
┌──────────── Scanner (Pi 3A+) ───────────┐        Wi-Fi        ┌──────────── Station (Pi 5) ───────────────────┐
│ trigger click → photo (Camera Module 3) │  POST /image (JPEG) │ server.py  OCR (PaddleOCR) → date             │
│ trigger hold  → barcode (GM67)          │ ──────────────────► │            Open Food Facts → product name     │
│ 1.3" OLED — results and hints           │  POST /barcode      │ expirycam.db (SQLite)                         │
│ 2S battery + ADS1115 — charge level     │ ◄────────────────── │ bot.py     Telegram: reminders, list, edit    │
└─────────────────────────────────────────┘   date / product    └───────────────────────────────────────────────┘
```

1. **Click** the trigger: the scanner takes a photo of the date, the station reads it and the screen
   shows the date and the days left. The photo is only a draft for now.
2. Wrong date? Take the photo again: the new one replaces the draft.
3. **Hold** the trigger: the barcode is read and the product is saved together with its name.
4. Date unreadable? Scan the barcode anyway: the product is saved without a date and the date is
   typed in the bot. Products unknown to Open Food Facts get their name the same way.
5. Every morning at 9:00 the bot lists what expires in the next 3 days.

`07/2027` counts until the last day of the month; a date without a year means the next such day.

## Hardware

| Part | Role |
|---|---|
| Raspberry Pi 3A+ | scanner |
| Raspberry Pi Camera Module 3 | photo of the date (autofocus, mounted upside down) |
| GM67 barcode module | barcode, UART |
| 1.3" OLED, SH1106, I²C | screen |
| Keeppower 2S 18650 3400 mAh, Hailege 2S USB-C charger, Mini560 PRO 5 V buck | power |
| ADS1115 + 100k/47k divider | battery level |
| Raspberry Pi 5 (8 GB) | station |

Full parts list, power diagram, pinout and the KiCad schematic: [hardware/](hardware/README.md).

## Repository

```
scanner/        → ~/expiry_cam on the scanner: app.py, hw/ (camera, GM67, battery), ui/ (OLED),
                  net/ (server client), tools/ (GM67 setup, calibration, battery report), system/
server/         → ~/expiry_cam on the Pi 5: server.py (HTTP API), bot.py (Telegram), core/ (db,
                  dates, products, nightly upkeep), ocr/ (PaddleOCR pipeline, date parser), system/
ocr_research/   dataset tools and the OCR benchmark (see its README)
hardware/       parts list, wiring, KiCad schematic
docs/           images
deploy.sh       copies one part to its Pi and restarts its services
```

## Setup

Code lives on a PC and gets to the Pis with `deploy.sh` (rsync over SSH). It expects two SSH
host aliases in `~/.ssh/config`:

```
Host scanner
    HostName my-beautiful-scanner.local
    User rasient

Host pi5
    HostName my-beautiful-RPi.local
    User rasient
```

```bash
./deploy.sh server               # server/  → pi5, restarts expiry-server + expiry-bot
./deploy.sh scanner              # scanner/ → scanner, restarts expiry-cam
./deploy.sh scanner --dry-run    # only show what would change
```

`deploy.sh` mirrors the folder (files removed from the repo are removed on the device) but never
touches device data: venvs, photos, the database, backups, `bot.env`, the dataset.

### Station (Pi 5)

```bash
./deploy.sh server                                  # on the PC
# on the Pi 5:
cd ~/expiry_cam
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
sudo timedatectl set-timezone Europe/Berlin         # reminders run on local time
sudo system/install.sh                              # services + sudo rule for deploy.sh
```

The services run as the normal user, so PaddleOCR finds the models it downloaded into the home
folder. The API listens on port 8000:

```
GET  /health               {"status": "ok", "ocr_ready": true}
POST /image   (JPEG)       date found → a draft (scan_id); no date → nothing is stored
POST /barcode (JSON)       {"barcode", "scan_id", "no_date"} → saves the product, returns its name
GET  /scans?limit=20       latest records
```

### Telegram bot

1. Create a bot with @BotFather and copy the token. Never commit it.
2. On the Pi 5:
   ```bash
   cd ~/expiry_cam
   cp bot.env.example bot.env && chmod 600 bot.env
   nano bot.env                    # TELEGRAM_TOKEN=...
   .venv/bin/python bot.py         # send /start to the bot: it answers with your chat ID
   ```
3. Put the chat IDs into `TELEGRAM_ALLOWED_IDS` (comma separated; a group has a negative ID),
   `sudo systemctl restart expiry-bot`, then send `/start` once more to subscribe.

| `bot.env` | Default | Meaning |
|---|---|---|
| `TELEGRAM_TOKEN` | — | token from BotFather |
| `TELEGRAM_ALLOWED_IDS` | — | chats that may use the bot |
| `REMIND_TIME` | `09:00` | daily reminder |
| `REMIND_DAYS` | `3` | how many days ahead |
| `REMIND_ONCE` | `1` | `1` = remind once per product, `0` = every day until it expires |
| `TELEGRAM_FORCE_IPV4` | `0` | `1` = talk to Telegram over IPv4 only |

### Scanner (Pi 3A+)

1. Raspberry Pi OS. In `/boot/firmware/config.txt`:
   ```ini
   dtparam=i2c_arm=on
   enable_uart=1
   dtoverlay=disable-bt
   ```
   and free the UART for the GM67 (otherwise a login console sits on it):
   ```bash
   sudo sed -i 's/console=serial0,115200 //' /boot/firmware/cmdline.txt
   sudo systemctl disable --now serial-getty@ttyAMA0.service
   sudo systemctl mask serial-getty@ttyAMA0.service
   ```
2. Packages and venv:
   ```bash
   sudo apt install python3-venv python3-requests python3-serial python3-smbus \
                    python3-gpiozero python3-pil fonts-dejavu-core i2c-tools rsync
   cd ~/expiry_cam
   python3 -m venv --system-site-packages venv
   venv/bin/pip install luma.oled
   ```
   `/usr/sbin/i2cdetect -y 1` must show `3c` (OLED) and `48` (ADS1115).
3. `./deploy.sh scanner` from the PC, then on the scanner `sudo system/install.sh`: the
   `expiry-cam` service (runs as root for GPIO, UART, I²C and power off), the "Safe to switch
   OFF" screen at shutdown and the sudo rule for `deploy.sh`.
4. Configure the GM67 once (host mode, EAN/UPC on, 2D off):
   ```bash
   sudo systemctl stop expiry-cam
   sudo venv/bin/python -m tools.gm67_setup --wake
   sudo venv/bin/python -m tools.gm67_setup --test --wake
   sudo systemctl start expiry-cam
   ```
5. Calibrate the battery measurement with a multimeter on the buck converter input:
   `venv/bin/python -m tools.calibrate`, put the printed `K_CAL` into `config.py`.

Settings are in `scanner/config.py`; the important ones:

| Setting | Meaning |
|---|---|
| `SERVER_URLS` | station addresses, in order: at home, then through Tailscale |
| `K_CAL` | battery calibration factor (`tools.calibrate`) |
| `BATTERY_WARN_V` / `BATTERY_CUTOFF_V` | "LOW BATTERY" at 7.0 V, automatic shutdown at 6.6 V |
| `SCANNER_WAKE_BYTE` | wake the GM67 before each command (this unit falls asleep) |
| `BATTERY_LOG` | discharge test: log the voltage once a minute |

## Using the scanner

| Action | What happens |
|---|---|
| Trigger, click | photo of the date |
| Trigger, hold | scan the barcode while held |
| Power button, hold 3 s | shut down; switch off when "Safe to switch OFF" appears |
| Power button, double press | reboot |
| Rocker switch | `CHARGE` (Pi off, battery charging) / `OFF` / `RUN` |

- Status bar: server connection, a camera icon while a photo waits for its barcode (3 minutes),
  battery level.
- "Already in list · now ×2": the same product with the same date was scanned before. It is
  saved anyway; a mistake is removed in the bot.
- "Fix in Telegram": saved, but the date or the name is missing.
- The screen dims after 1 minute and turns off after 5 (OLED burn-in protection); any press
  wakes it.

## Telegram bot

- `/list`: everything, grouped: ❓ needs info, 🔴 within 3 days, 🟠 within 30 days, 🟡 within
  3 months, 🟢 later. The same product with the same date is one line with ×N.
- "✏️ Edit…" under the list: pick a product, then set its date or name (sent as the next
  message, e.g. `12.03.27` or `03/2027`) or delete it. For ×N there is "Delete duplicates".
- A name you set is remembered for that barcode, so the next scan shows it right away.
- `/soon`: what expires in the next days. `/lang`: Russian or English.
  `/stop` / `/start`: reminders off / on. `/help`: all commands.
- Every night: a database backup, expired products and old photos are removed, products without
  a name are looked up again.

## Away from home

The scanner works anywhere with internet (for example a phone's hotspot) through
[Tailscale](https://tailscale.com); the station stays at home and is never exposed to the
internet.

1. Install Tailscale on both Pis: `curl -fsSL https://tailscale.com/install.sh | sh`, then
   `sudo tailscale up` and open the printed link.
2. In the Tailscale admin console disable key expiry for both.
3. Check on the scanner: `curl http://my-beautiful-rpi:8000/health`. If the station has another
   name in `tailscale status`, change the second address in `SERVER_URLS`.
4. Add the hotspot as a second Wi-Fi network of the scanner, with a lower priority than home:
   ```bash
   sudo nmcli connection add type wifi con-name hotspot ifname wlan0 ssid "HOTSPOT" \
        wifi-sec.key-mgmt wpa-psk wifi-sec.psk "PASSWORD" connection.autoconnect-priority -1
   ```

The scanner uses the home address when it answers and Tailscale otherwise.

## Maintenance

```bash
ssh scanner journalctl -u expiry-cam -f                      # logs
ssh pi5 journalctl -u expiry-server -u expiry-bot -f
rsync -a pi5:expiry_cam/backups/ ~/expiry_cam_backups/      # copy the nightly backups off the SD card
```

- Backups: `~/expiry_cam/backups/` on the Pi 5, one per night, the last 7 are kept. To restore,
  stop both services, copy a backup over `expirycam.db`, delete `expirycam.db-wal` and
  `expirycam.db-shm`, start the services.
- Photos without a product (no date found, replaced drafts) are deleted after 30 days.
- Battery percent comes from a measured discharge curve. To measure it for another battery:
  `BATTERY_LOG = True`, run the scanner from full until it shuts down, then
  `python3 scanner/tools/discharge_report.py battery_log.csv` prints the runtime and a new
  `SOC_TABLE`.

## OCR accuracy

70 of 100 full-size test photos read correctly (median 3.4 s on the Pi 5); dot-matrix print, glare and
diagonal text are the hard cases. Dataset and benchmark: [ocr_research/](ocr_research/README.md).

## License

[MIT](LICENSE)
