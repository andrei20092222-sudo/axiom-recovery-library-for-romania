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

