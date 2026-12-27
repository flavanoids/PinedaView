<!-- SPDX-License-Identifier: Apache-2.0 -->

# scripts/

Run everything from the repo root.

| Path                                                             | Where it runs                                     | What it does                                                                                                 |
| ---------------------------------------------------------------- | ------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| [`install.sh`](install.sh)                                       | the server or kiosk                               | Guided install, uninstall and status; kiosk and auto-updater add-ons ([docs/INSTALL.md](../docs/INSTALL.md)) |
| **dev/**                                                         |                                                   | _building and checking the repo_                                                                             |
| [`dev/stage-web.sh`](dev/stage-web.sh)                           | a checkout                                        | Build the web client and stage it into `core/src/pinedaview/webroot` so a wheel, image or package bundles it |
| [`dev/build-package.sh`](dev/build-package.sh)                   | a checkout (target arch)                          | Build `/opt/pineda-web/venv` and produce `.deb` + `.rpm` in `dist/` with nfpm                                |
| [`dev/new-card.sh`](dev/new-card.sh)                             | a checkout                                        | Scaffold a card folder under `cards/` ([docs/CARD_SDK.md](../docs/CARD_SDK.md))                              |
| [`dev/export-openapi.py`](dev/export-openapi.py)                 | a checkout                                        | Regenerate `packages/protocol/openapi.json`; `--check` fails if it's stale                                   |
| [`dev/check-spdx.mjs`](dev/check-spdx.mjs)                       | CI, `pnpm check`                                  | Every source file carries an SPDX header                                                                     |
| [`dev/check-links.mjs`](dev/check-links.mjs)                     | CI, `pnpm check`                                  | Every relative link in the Markdown docs resolves                                                            |
| [`dev/tabular-figures.py`](dev/tabular-figures.py)               | a checkout                                        | Make a font's figures equally wide, as the Photo Clock needs                                                 |
| [`holiday-lights/`](holiday-lights/render.sh)                    | a checkout, with Blender                          | Re-render the Christmas string lights                                                                        |
| **ops/**                                                         |                                                   | _running a deployment_                                                                                       |
| [`ops/pineda-update.sh`](ops/pineda-update.sh)                   | server, as `/usr/local/bin/pineda-update`         | Check / install `origin/main`, rebuild, restart, roll back on a failed health check                          |
| [`ops/test-update-pipeline.sh`](ops/test-update-pipeline.sh)     | server checkout                                   | Diagnose the update pipeline: git auth, units, status file                                                   |
| [`ops/deploy-local-and-kiosk.sh`](ops/deploy-local-and-kiosk.sh) | server checkout                                   | Rebuild the client into the installed venv, restart, reload the kiosk (`--kiosk-only` just reloads)          |
| [`ops/sync-standby.sh`](ops/sync-standby.sh)                     | primary, as `/usr/local/sbin/pineda-sync-standby` | Two-way state sync with the standby server ([OPERATIONS.md](../docs/OPERATIONS.md#standby-server))           |
| [`ops/install-kiosk-failover.sh`](ops/install-kiosk-failover.sh) | server checkout → kiosk (ssh)                     | Put nginx + `pineda-failover` on the kiosk so it follows whichever server is up                              |
| [`ops/install-clock-render.sh`](ops/install-clock-render.sh)     | a server with a GPU                               | Install the optional clock video services ([CLOCK_VIDEO.md](../docs/CLOCK_VIDEO.md))                         |
| [`ops/screenshot-kiosk.sh`](ops/screenshot-kiosk.sh)             | any machine → kiosk (ssh)                         | Grab a `grim` screenshot of the kiosk                                                                        |

`deploy-local-and-kiosk.sh` at the top level is a one-line shim. Copies of
`pineda-update` installed before the `ops/` move still call that path to reload
the kiosk after an update. Remove the shim once every host has reinstalled
`pineda-update` (`scripts/install.sh updater`, or
`sudo install -m 755 scripts/ops/pineda-update.sh /usr/local/bin/pineda-update`).

Files under `packaging/` are installed onto machines. Files here are run from
the checkout. See [`../packaging/README.md`](../packaging/README.md).
