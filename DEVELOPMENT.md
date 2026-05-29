# Developing mobileSensor-ha

This is the developer guide. For installation and end-user docs, see [README.md](README.md).

## Overview

**mobileSensor-ha** is a Python 3.12+ [Home Assistant](https://www.home-assistant.io/)
custom integration. All integration code lives under
[custom_components/mobilesensor/](custom_components/mobilesensor/). It bridges the
[mobileSensor](https://github.com/ampersand8/mobileSensor) Android app into Home
Assistant: a mounted phone OCRs a sensor display, pushes readings to HA over a webhook,
and exposes itself as a device with sensor, binary-sensor, switch, button, and camera
entities. There is no compiled artifact — the repository *is* the integration, installed
by HACS or copied into a Home Assistant `custom_components/` directory.

## Prerequisites

- **Python 3.12+** (CI runs the suite on both 3.12 and 3.13).
- **git**.

No Home Assistant install is required to run the tests — the test dependencies pull in
a HA core suitable for the test harness.

## Setting up a dev environment

```bash
git clone https://github.com/ampersand8/mobilesensor-ha
cd mobilesensor-ha

python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install --upgrade pip
pip install -r requirements_test.txt
```

[requirements_test.txt](requirements_test.txt) installs everything needed for
development:

- `homeassistant` — the HA core the integration targets.
- `pytest`, `pytest-asyncio` — test runner with async support.
- `pytest-homeassistant-custom-component` — HA-specific fixtures and the
  `enable_custom_integrations` machinery used in [tests/conftest.py](tests/conftest.py).
- `aioresponses` — mocks the phone's HTTP API in tests.
- `pytest-cov` — coverage reporting (see below).
- `ruff` — linter and formatter.

## Linting and formatting

Configuration lives in [pyproject.toml](pyproject.toml) under `[tool.ruff]`
(line length 100, target `py312`, rule sets `E, F, I, B, UP, SIM, RUF`). These are the
exact commands CI runs ([.github/workflows/tests.yml](.github/workflows/tests.yml)):

```bash
ruff check .            # lint
ruff format --check .   # verify formatting (CI fails if reformatting is needed)
```

To auto-fix locally:

```bash
ruff check --fix .      # apply safe lint fixes
ruff format .           # reformat in place
```

Optional static type checking (config in `[tool.mypy]`, non-strict):

```bash
mypy custom_components/mobilesensor
```

## Running tests

pytest configuration is in [pyproject.toml](pyproject.toml) under
`[tool.pytest.ini_options]` (`testpaths = ["tests"]`, `asyncio_mode = "auto"`, so async
tests need no decorator). A bare `pytest` discovers and runs everything:

```bash
pytest                                       # run the whole suite
pytest -v                                    # verbose, one line per test
pytest tests/test_api.py                     # a single file
pytest tests/test_api.py::test_get_state     # a single test
pytest --tb=short                            # short tracebacks (what CI runs)
```

The suite lives in [tests/](tests/):

| File | Covers |
|---|---|
| [tests/conftest.py](tests/conftest.py) | Shared fixtures; enables loading of custom integrations. |
| [tests/test_api.py](tests/test_api.py) | `MobileSensorApi` HTTP client — auth header, endpoint wrappers, error mapping. |
| [tests/test_config_flow.py](tests/test_config_flow.py) | Config flow: user, zeroconf, reauth, and reconfigure steps. |
| [tests/test_coordinator.py](tests/test_coordinator.py) | `MobileSensorCoordinator` polling and auth/update failure handling. |
| [tests/test_entities.py](tests/test_entities.py) | Entity creation, attributes, and device info. |
| [tests/test_init.py](tests/test_init.py) | Integration setup/unload, webhook registration, webhook URL push. |
| [tests/test_sensor_helpers.py](tests/test_sensor_helpers.py) | OCR text parsing helpers (number extraction, duration parsing). |
| [tests/test_webhook.py](tests/test_webhook.py) | Webhook receiver: payload parsing and dispatcher signalling. |

When adding a feature, add or extend the matching test file.

## Coverage

`pytest-cov` is wired up, and `[tool.coverage.*]` in [pyproject.toml](pyproject.toml)
defaults the measured source to the integration package with branch coverage on:

```bash
# Terminal report with the lines each file is missing
pytest --cov=custom_components/mobilesensor --cov-report=term-missing

# Browsable HTML report at htmlcov/index.html
pytest --cov=custom_components/mobilesensor --cov-report=html
```

## "Building" and local validation

There is no compile/build step — it is a HACS-distributed custom integration. "Build
verification" locally means **lint + format check + tests all pass**:

```bash
ruff check . && ruff format --check . && pytest
```

Two further validations run in CI
([.github/workflows/validate.yml](.github/workflows/validate.yml)) and don't need to be
reproduced locally:

- **hassfest** — Home Assistant's official manifest/structure validator.
- **HACS action** — verifies the repo meets HACS packaging requirements.

To exercise the integration against a real Home Assistant, symlink (or copy) the package
into an HA config dir and restart HA:

```bash
ln -s "$(pwd)/custom_components/mobilesensor" /path/to/ha-config/custom_components/mobilesensor
```

Then add it from **Settings → Devices & Services → Add Integration → mobileSensor**.

## How it works

### Component map

| File | Responsibility |
|---|---|
| [`__init__.py`](custom_components/mobilesensor/__init__.py) | Entry setup/unload; creates the API client and coordinator, registers the webhook, and best-effort pushes the webhook URL to the phone. Forwards setup to the platforms. |
| [`config_flow.py`](custom_components/mobilesensor/config_flow.py) | UI flows: `user` (manual), `zeroconf` (discovery), `reauth` (password changed), and `reconfigure` (address/port/password). |
| [`api.py`](custom_components/mobilesensor/api.py) | `MobileSensorApi` — async HTTP client over the phone's local REST API. Normalises failures into `AuthError` / `ConnectError` / `HttpError`. |
| [`coordinator.py`](custom_components/mobilesensor/coordinator.py) | `MobileSensorCoordinator` — a `DataUpdateCoordinator` that polls `GET /api/state` every 30s (`DEFAULT_SCAN_INTERVAL_SECONDS`). |
| [`entity.py`](custom_components/mobilesensor/entity.py) | Base classes for poll-backed and push-backed entities, plus the shared `DeviceInfo` builder. |
| [`webhook.py`](custom_components/mobilesensor/webhook.py) | Registers a `local_only` HA webhook; parses pushed OCR readings and fans them out via a dispatcher signal. |
| [`sensor.py`](custom_components/mobilesensor/sensor.py), [`binary_sensor.py`](custom_components/mobilesensor/binary_sensor.py), [`switch.py`](custom_components/mobilesensor/switch.py), [`button.py`](custom_components/mobilesensor/button.py), [`camera.py`](custom_components/mobilesensor/camera.py) | The five entity platforms (see `PLATFORMS` in `__init__.py`). |
| [`const.py`](custom_components/mobilesensor/const.py) | Domain, config keys, mDNS service type/TXT keys, dispatcher signal name, scan interval. |
| `manifest.json`, `strings.json`, `translations/` | HA integration metadata and UI/entity translations. |

### The phone's REST API

The app embeds an HTTP server (default port `8080`, optional HTTP Basic auth). `api.py`
wraps each endpoint:

| Method | Endpoint | Purpose |
|---|---|---|
| `get_device()` | `GET /api/device` | Stable identity (device id, name, model, sw version) for HA's device registry. |
| `get_state()` | `GET /api/state` | Runtime state — battery, charging, capture-active, countdown, torch. Polled by the coordinator. |
| `get_config()` / `patch_config()` | `GET` / `POST /api/config` | Read/partial-update persisted config (e.g. the webhook `endpoint`). |
| `start()` / `stop()` | `POST /api/ocr/start` / `/api/ocr/stop` | Start/stop the capture loop. |
| `set_flash(on)` | `POST /api/flash` | Toggle the camera torch. |
| `capture_now()` | `POST /api/capture` | Trigger one immediate OCR capture. |
| (camera) | `GET /stream` | MJPEG stream consumed by the camera entity (`MobileSensorApi.stream_url`). |

A `401` response becomes `AuthError`; timeouts/connection failures become `ConnectError`;
other non-2xx become `HttpError`.

### Inbound — push path (OCR readings)

1. The phone OCRs a frame and `POST`s `{"text": ..., "timestamp": ...}` to the HA webhook.
2. [`webhook.py`](custom_components/mobilesensor/webhook.py) validates the JSON and
   dispatches a `Reading` over the dispatcher signal `mobilesensor_reading_<entry_id>`
   (`SIGNAL_READING` scoped per entry).
3. Push entities (OCR text, extracted value, last-capture timestamp) subscribe to that
   signal and update within ~1s of capture — no polling latency.

### Inbound — poll path (device state)

The coordinator polls `GET /api/state` every 30s. Poll-backed entities (battery,
charging, countdown, capture-active) read from `coordinator.data`. On `AuthError` the
coordinator raises `ConfigEntryAuthFailed`, which kicks off HA's reauth flow; on
connection/HTTP errors it raises `UpdateFailed` so HA retries with backoff.

### Outbound — control

Switches and the button call the API (`start()` / `stop()` / `set_flash()` /
`capture_now()`) and then request a coordinator refresh so HA's state reconciles with
the phone rather than drifting.

### Webhook wiring at setup

During `async_setup_entry`, the integration generates the webhook URL with
`prefer_external=False` (the phone is on the LAN) and, if the phone isn't already
pointed at it, pushes it via `patch_config({"endpoint": ...})`. This is best-effort: a
missing HA URL or an unreachable phone is logged and skipped, never failing setup.

## Continuous integration

Two workflows under [.github/workflows/](.github/workflows/) gate changes:

- **[tests.yml](.github/workflows/tests.yml)** — on every push and PR, across Python
  3.12 and 3.13: `ruff check .`, `ruff format --check .`, then `pytest --tb=short`.
- **[validate.yml](.github/workflows/validate.yml)** — on push, PR, and a weekly
  schedule: hassfest and HACS validation.

Run `ruff check . && ruff format --check . && pytest` before pushing and CI should be green.
