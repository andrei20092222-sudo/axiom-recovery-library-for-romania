# Romania edition notes

This fork keeps everything in the upstream library, including the US manuals, and adds the following.

## Defaults for Romania

| Setting | Value |
| --- | --- |
| Wi-Fi regulatory country | `RO` (`config.env.example`, and the image builder's `--country` default) |
| Timezone | `Europe/Bucharest`, set through cloud-init on first boot |
| Offline map | Romania, Moldova and the border areas (`content/romania-region.geojson`, `romania.pmtiles`) |
| Portal | 112 emergency card, Romanian quick-jump buttons on the map |
| Optional Wikipedia | Romanian Wikipedia is in the Kiwix list as a non-required entry. Check the exact file name on download.kiwix.org if it does not download. |

## Shutting down

There are two ways to power the Pi off cleanly, so you never have to pull the plug.

**Portal button.** The footer of the home page has **Power options**, with Shut down and Restart. Both ask for confirmation. If `POWER_PIN` is set in `config.env`, the PIN is asked too, and five wrong PINs lock the control for a minute. Without a PIN, anyone connected to the Wi-Fi can use it after the confirmation step.

The control is a small helper (`prepper-power-serve`) that listens on 127.0.0.1 only and runs a fixed `systemctl poweroff` or `systemctl reboot`. nginx forwards `/api/power` to it. It refuses requests that are not JSON or that come from another site.

**Physical button.** Wire a momentary push button between **GPIO3 (pin 5)** and **GND (pin 6)**. A press shuts the Pi down, and a press while it is halted wakes it. This uses the standard `dtoverlay=gpio-shutdown` line, which the installer adds to `config.txt` unless `POWER_BUTTON=false`. GPIO3 is also the I2C clock line, so do not use I2C devices on the Pi itself with this button. To use another pin, change the line to `dtoverlay=gpio-shutdown,gpio_pin=21` (pin 40); a button on that pin shuts down but cannot wake the Pi.

After a shutdown, wait about 30 seconds, until the green light stops flashing, before removing power.

## Building a Romania image

Install the builder's dependencies once: `pip install pyfatfs passlib`.

```
python tools/build_autoinstall_image.py \
  --base-image raspios-base.img \
  --output-image axiom-ro-256.img \
  --builder-zip prepper-builder.zip \
  --project-dir . \
  --credentials-file credentials.txt \
  --profile sd256
```

The country now defaults to `RO`. The credentials file contains the generated hotspot and administrator passwords, so keep it somewhere safe.

## Editing an existing image instead

After flashing a released image and before the first boot, open its boot partition and replace `prepper-autoinstall/prepper-builder.zip` with a zip of this repository. The zip must contain one top-level folder named `prepper-image-builder`. In `prepper-autoinstall/prepper-config.env`, set `WIFI_COUNTRY=RO`. To set a PIN or turn off the physical button, add `POWER_PIN=...` or `POWER_BUTTON=false` there.

## 256 GB drive: what is included

On the `sd256` profile this fork installs Wiktionary and Wikiversity (the upstream
256 GB edition leaves them out). Survivor Library is still excluded: its Kiwix file
is about 205 GB on its own.

The upstream U.S. and Puerto Rico place catalog (about 9 GiB) is skipped by default
because it contains no Romanian places. Set `INSTALL_LANDMARKS=true` in
`prepper-config.env` to download it anyway. The Romania map needs only a few GiB,
so the map step now asks for 10 GiB free instead of 64 GiB.


## Tinkerer references, Toolbox and My files

**Reference collections.** The `full`, `sd512` and `sd256` profiles also try to download Arduino, Raspberry Pi and 3D printing Stack Exchange archives and DevDocs for Python, C, C++ and Bash. They are optional. If a file name does not exist on download.kiwix.org, that row is logged and skipped.

**Toolbox** (`/toolbox/` on the portal, `/srv/prepper-library/toolbox` on the drive). At the end of the first-boot download the Pi fetches the latest releases of PrusaSlicer, Arduino IDE 2, esptool, Raspberry Pi Imager, the Meshtastic firmware and Android app, and Raspberry Pi OS Lite 64-bit. The list is `content/toolbox-manifest.csv` (columns: kind, category, source, include regex, exclude regex, max size in MiB, description). Add or remove rows there. A row that finds no matching file is skipped and never stops the install. `SOURCES.txt` in the toolbox folder records where each file came from. Arduino IDE alone cannot compile for ESP32 offline: install the ESP32 board package once while you have internet.

**My files** (`/srv/prepper-library/my-files`). A folder for your own installers, PDFs and photos. Nothing in this project ever deletes or rewrites it.

- Add files with SFTP (WinSCP, FileZilla) as user `prepper` to `box.local` or `10.10.10.1`, or with `scp`.
- The portal page `/my-files/` is switched off by default, because anyone on the Wi-Fi could browse your photos. To switch it on, set `MY_FILES_PASSWORD=` (8-64 characters) in `prepper-config.env`. The page then asks for user `files` and that password. The portal shows the "My files" card only when the page is switched on. It finds out through `/my-files-status` (204 = on, 404 = off), never by requesting `/my-files/` itself, because a request that answers "login required" makes the browser pop up a login box on every page load.
- The drive is a single copy. Keep a backup of anything you cannot replace somewhere else as well.

## Seeing what failed

The portal home page shows a "Items that did not download" box whenever the last run skipped or failed something, with a Required or Optional tag and the error message. It covers the Kiwix archives, the manuals and the toolbox. It disappears when a later run finishes without failures. The same information is in `/var/lib/prepper-library/kiwix-result.json`, `documents-result.json` and `toolbox-result.json`, and in `sudo journalctl -u prepper-content-download.service`.

An optional item that fails does not stop the install and is not retried by itself. To retry after fixing a name in `/etc/prepper-library/kiwix-manifest.csv` (or the documents or toolbox list), run `sudo /usr/local/sbin/prepper-download-all sd256`. Finished files are skipped.


## Maintenance box

The portal footer has a **Maintenance** button next to **Power options**. It offers three fixed tasks, each with a confirm step and the same PIN as the power buttons (`POWER_PIN`):

- **Retry downloads** runs the downloader again for your edition (`CONTENT_PROFILE`). Verified files are kept; only missing or failed items are fetched. It uses `prepper-retry.service`, so it works even after the first install is marked complete.
- **Restart search server** restarts `prepper-kiwix.service`.
- **Show download log** shows the last 80 lines of the download log as plain text.

There is no free-form console on purpose. Editing a list file (for example `/etc/prepper-library/kiwix-manifest.csv`) still needs SSH as `prepper`.

## Datasheets

The toolbox also collects about 60 datasheets into `datasheets-power`, `datasheets-mcu`, `datasheets-radio`, `datasheets-parts` and `datasheets-sensors` (LM2596, XL4015, MT3608, TP4056, IP5306, BQ25895, ACS712, TL431, ESP32 and ESP32-S2, Arduino Uno and Mega, ATmega328P, RP2040 and the Pico boards, Si473x, TEA5767 and RDA5807M radios, SX1276, common MOSFETs, transistors, diodes and logic chips, MPU-6050, BME280, SGP30, SSD1306). Most links are manufacturer PDFs. A row in `toolbox-manifest.csv` may list several addresses separated by spaces: the first one that gives a real PDF wins, the others are fallbacks (distributor or school copies). If a manufacturer blocks the download, the fallback is tried automatically; only when every address fails does the part show up in the failure box. These datasheets are downloaded on the first boot, not shipped in the zip.

**Reference folder** (`/toolbox/reference/`). Four "Off-Grid Electronics Archive" PDFs (power and batteries, microcontroller pinouts and boot modes, discretes and passives, sensors and RF) are shipped inside the zip, so they are on the box even when every download fails. Read `READ-ME-FIRST-ERRATA.txt` in the same folder first: it lists four corrections (2N2222 and PN2222A pinouts differ, BS170 is not pinned like the 2N7000, the LiFePO4 0% voltage is loose, the XL4015 bare-chip pin order is unconfirmed).

- Links for TI, ST and the Raspberry Pi pages for RP2040, Pico W, RP2350 and Pi 3B+ come from the vendors' usual address patterns and were not confirmed. Some manufacturers also refuse automated downloads. Anything that fails shows in the portal's download report.
- The downloader refuses a ".pdf" that is not actually a PDF (for example an "access denied" page).
- For any part that is missing, drop the PDF into `/srv/prepper-library/my-files` over SFTP. To add more, put a `url` row in `/etc/prepper-library/toolbox-manifest.csv` (kind, category, address, empty, empty, max size in MiB, description) and press Retry downloads in the Maintenance box.

