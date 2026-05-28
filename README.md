# mobileSensor — Home Assistant integration

<img src="icon.png" alt="mobileSensor icon" width="100" align="right">

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![GitHub Release](https://img.shields.io/github/v/release/ampersand8/mobileSensor-ha?sort=semver)](https://github.com/ampersand8/mobileSensor-ha/releases)
[![License](https://img.shields.io/github/license/ampersand8/mobileSensor-ha.svg)](LICENSE)
[![Validate](https://github.com/ampersand8/mobileSensor-ha/actions/workflows/validate.yml/badge.svg)](https://github.com/ampersand8/mobileSensor-ha/actions/workflows/validate.yml)
[![Tests](https://github.com/ampersand8/mobileSensor-ha/actions/workflows/tests.yml/badge.svg)](https://github.com/ampersand8/mobileSensor-ha/actions/workflows/tests.yml)

A custom Home Assistant integration for the **[mobileSensor](https://github.com/ampersand8/mobileSensor)** Android app.
A mounted phone OCRs a sensor display and pushes readings to Home Assistant.
With this integration, the phone appears as a real HA device with sensor,
camera, switch, and button entities — no manual webhook setup, no automations
needed to get started.

## Features

- **Zeroconf discovery** — the phone advertises itself on the LAN and HA
  finds it automatically.
- **Push updates** — every OCR reading hits a HA webhook the integration
  generates during setup; entities update within a second of capture.
- **Polled state** — battery, charging, countdown, and "is capturing"
  status are pulled every 30 seconds.
- **Two-way control** — switches to start/stop the capture loop and the
  flash (state-backed from the phone), a button to trigger a one-off
  capture, and a live MJPEG camera view of the phone.
- **Self-healing auth** — change the app password and HA prompts you to
  re-authenticate; no need to delete and re-add. Address and password are
  also editable via **Reconfigure**.

## Installation (HACS)

This is a **custom** repository — it is not (yet) in the default HACS store, so add it manually:

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=ampersand8&repository=mobileSensor-ha&category=integration)

1. In HACS, open **Integrations** → ⋯ → **Custom repositories**.
2. Add `https://github.com/ampersand8/mobileSensor-ha` as an **Integration** repo.
3. Install **mobileSensor** and restart Home Assistant.
4. **Settings → Devices & Services → Add Integration → mobileSensor**.
   If your phone is on the same LAN with the app running and "Remote
   control" enabled, it should appear under **Discovered**.

## Setup

You need the [mobileSensor app](https://github.com/ampersand8/mobileSensor) **0.2.0 or
newer** installed on a phone with **Remote control** enabled in its
settings. A password is optional but recommended.

The config flow will:

1. Probe the phone for its device ID and model.
2. Generate a webhook URL inside HA.
3. Push that URL to the phone so OCR readings stream into HA from now on.

After setup, a device named after your phone appears in Settings → Devices
with the entities below.

## Entities created

| Entity | Type | Notes |
|---|---|---|
| `sensor.<phone>_text` | Sensor | Last OCR text. Updates on every capture (push). |
| `sensor.<phone>_value` | Sensor | First number extracted from the text. Useful for graphs. |
| `sensor.<phone>_last_capture` | Sensor (timestamp) | When the most recent reading arrived. |
| `sensor.<phone>_battery` | Sensor (battery %) | Phone battery, polled every 30s. |
| `sensor.<phone>_countdown` | Sensor (duration) | Seconds until next capture. |
| `binary_sensor.<phone>_active` | Binary sensor | Capture loop running. |
| `binary_sensor.<phone>_charging` | Binary sensor | Phone is charging. |
| `binary_sensor.<phone>_rooted` | Binary sensor | Diagnostic — direct sysfs charging available. |
| `switch.<phone>_capture_loop` | Switch | Start/stop the OCR scheduler. |
| `switch.<phone>_flash` | Switch | Turn the camera torch on or off. |
| `button.<phone>_capture_now` | Button | Take one OCR reading immediately. |
| `camera.<phone>` | Camera | Live MJPEG view from the phone's camera. |

## Troubleshooting

- **Phone not discovered**: confirm Remote control is enabled in the app and
  that HA and the phone are on the same VLAN. mDNS rarely crosses subnets.
  Use **Add Integration → mobileSensor → Configure manually** and type the
  phone's IP and port (default `8080`).
- **Password changed (401)**: HA notices and starts a **re-authentication**
  prompt — just enter the new password. You don't need to delete the device.
  To change the phone's address as well, use the integration's
  **Reconfigure** option.
- **Readings stop arriving**: check the app's console (in the app or via
  the embedded web UI at `http://<phone-ip>:8080/`). The phone needs to
  reach HA's URL. Set HA's **internal URL** (Settings → System → Network) to
  one the phone can resolve on the LAN — the integration prefers that URL when
  it auto-points the phone at the webhook. If no URL is configured, the
  integration logs a warning and you can set the endpoint manually in the app.

## Development

Contributing or hacking on the integration? See [DEVELOPMENT.md](DEVELOPMENT.md) for
how to set up a dev environment, lint, run the tests and coverage, and an overview of
how the integration works internally.

### Running the tests locally

You need **Python 3.14+**. From the repo root:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install --upgrade pip
pip install -r requirements_test.txt
```

Then run exactly what CI runs:

```bash
ruff check .            # lint
ruff format --check .   # formatting
pytest --tb=short       # test suite
```

If all three pass locally, the [Tests workflow](.github/workflows/tests.yml) should be
green too. See [DEVELOPMENT.md](DEVELOPMENT.md) for running single tests, coverage
reports, and auto-fixing lint issues.

## License

MIT — see [LICENSE](LICENSE).
