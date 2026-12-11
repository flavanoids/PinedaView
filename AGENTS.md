# Notes for coding agents

Read [CONTRIBUTING.md](CONTRIBUTING.md) first; it applies to you too. The short
version:

- **Docs ship with the code.** A change to an endpoint updates
  [docs/API.md](docs/API.md) and `packages/protocol/openapi.json`
  (`scripts/dev/export-openapi.py`); a new setting updates
  `core/config.example.toml` and [docs/INSTALL.md](docs/INSTALL.md); packaging
  or units update INSTALL.md and [docs/OPERATIONS.md](docs/OPERATIONS.md); a
  design choice gets an entry in [docs/DECISIONS.md](docs/DECISIONS.md). Anything
  a user would notice goes in [CHANGELOG.md](CHANGELOG.md) under Unreleased.
- **Every source file starts with an SPDX line** (`Apache-2.0`).
- **Run the whole gate before you say you're done:** `pnpm -w run check`
  (lint, types, tests for both the server and the web client).
- **Commits** follow Conventional Commits (`feat:`, `fix:`, `docs:` …).
