# Contributing

Thank you for helping improve HA Admin MCP. This is an early self-hosted
project, so small, well-tested changes are especially valuable.

## Development setup

Use Python 3.13:

```bash
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements-dev.txt
```

Run the local checks before opening a pull request:

```bash
.venv/bin/ruff format --check .
.venv/bin/ruff check .
.venv/bin/mypy app scripts
.venv/bin/pytest -q
docker build -t ha-admin-mcp:test .
```

Use `.venv/bin/ruff format .` to apply the project's Python formatting.

## Tests

Unit tests and mocked Home Assistant tests must not require credentials.

The integration tests marked `integration` are read-only. Run them only against
a Home Assistant instance you are authorised to inspect:

```bash
export HA_INTEGRATION_URL='http://homeassistant:8123'
export HA_INTEGRATION_TOKEN='your-test-token'
.venv/bin/pytest -q -m integration
unset HA_INTEGRATION_TOKEN
```

The live acceptance script is intentionally excluded from normal tests because
it mutates the isolated AI automation file. Use it only after reviewing the
script and only against a disposable or backed-up test instance.

Never control a physical device as part of an automated test.

## Pull requests

- Keep changes focused and preserve the automation-isolation and rollback
  boundaries.
- Add or update tests for behaviour changes.
- Update README, architecture and changelog documentation where relevant.
- Use British English in user-facing documentation.
- Do not add telemetry, hosted-service dependencies or access to the Docker
  socket.
- Do not weaken the non-root, read-only, dropped-capability container defaults.
- Do not include generated backups, audit logs or Home Assistant configuration.
- Explain any change to mutation, authentication or validation behaviour in the
  pull request description.

## Credentials and private information

Never put a real Home Assistant token, MCP bearer token, API key, private key,
cookie, private hostname or household information in:

- commits
- tests or fixtures
- screenshots
- GitHub Issues
- pull requests
- CI logs

Use `example.com`, documentation address ranges and obvious placeholders.
Rotate a credential immediately if it is exposed.

## Security reports

Do not open a public issue for a vulnerability. Follow
[SECURITY.md](SECURITY.md) and use GitHub private vulnerability reporting.
