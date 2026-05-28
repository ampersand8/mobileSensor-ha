# Contributing

Thanks for your interest in improving the mobileSensor Home Assistant integration!

## Reporting bugs and requesting features

Please open an [issue](https://github.com/ampersand8/mobileSensor-ha/issues) using the
provided templates. Include your Home Assistant version, the integration version, and
relevant logs — and scrub anything sensitive (IP addresses, the Remote control
password, webhook IDs) before posting.

## Working on the code

Development setup, linting, running the tests and coverage, and an overview of how the
integration is structured live in **[DEVELOPMENT.md](DEVELOPMENT.md)**.

In short, before opening a pull request make sure CI will be green:

```bash
ruff check .            # lint
ruff format --check .   # formatting
pytest --tb=short       # test suite
```

## Pull requests

- Branch off `main` and keep changes focused.
- Add or update tests for behavior changes.
- Keep `manifest.json`'s `version` and the matching release tag in sync (see below).

## Releases

Releases are cut as GitHub Releases with a semver tag (e.g. `v0.5.0`) that matches the
`version` in [`manifest.json`](custom_components/mobilesensor/manifest.json). HACS serves
installs from these releases.

By contributing you agree that your contributions are licensed under the
[MIT License](LICENSE).
