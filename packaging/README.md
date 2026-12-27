<!-- SPDX-License-Identifier: Apache-2.0 -->

# packaging/

Files that get **installed onto a machine**, grouped by where they end up.
Each unit or script has its install commands in its header comment, and
[`scripts/install.sh`](../scripts/install.sh) installs the common ones for you.
Installed copies don't follow the repo, so moving a file here never breaks a
running host. Reinstall the file to pick up a change.

## `deb/`: the `.deb` / `.rpm`

| File                                                                     | Installed as                                                        |
| ------------------------------------------------------------------------ | ------------------------------------------------------------------- |
| [`nfpm.yaml`](deb/nfpm.yaml)                                             | the package manifest (`scripts/dev/build-package.sh`, release CI)   |
| [`pineda-web.wrapper`](deb/pineda-web.wrapper)                           | `/usr/bin/pineda-web` → `/opt/pineda-web/venv/bin/pineda-web`       |
| [`postinstall.sh`](deb/postinstall.sh)                                   | creates the `pineda` user and state dir, polkit rule, enables units |
| [`preremove.sh`](deb/preremove.sh), [`postremove.sh`](deb/postremove.sh) | stop and disable units; data is left in place                       |

## `server/`: the machine running pineda-web

| File                                                                                                                                 | Installed as                                    | Purpose                                                                                     |
| ------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------- | ------------------------------------------------------------------------------------------- |
| [`pineda-web.service`](server/pineda-web.service)                                                                                    | systemd unit                                    | the server, as the hardened `pineda` user                                                   |
| [`pineda-web-guard.service`](server/pineda-web-guard.service), [`.nft`](server/pineda-web-guard.nft)                                 | unit + `/etc/pineda-web/guard.nft`              | `:8090` answers the LAN, wg0 and localhost only                                             |
| [`cloudflared-pineda-web-guard.conf`](server/cloudflared-pineda-web-guard.conf)                                                      | cloudflared drop-in                             | tunnels can never reach the dashboard                                                       |
| [`pineda-restart.rules`](server/pineda-restart.rules)                                                                                | `/etc/polkit-1/rules.d/49-pineda-web.rules`     | phone-menu restart buttons and the updater, via polkit                                      |
| [`pineda-update.service`](server/pineda-update.service) + [`.timer`](server/pineda-update.timer)                                     | units                                           | install updates nightly at 03:30 (and from Settings)                                        |
| [`pineda-update-check.service`](server/pineda-update-check.service) + [`.timer`](server/pineda-update-check.timer)                   | units                                           | look for updates every 5 min                                                                |
| [`pineda-update.sudoers`](server/pineda-update.sudoers)                                                                              | `/etc/sudoers.d/pineda-update`                  | lets `pineda` start the updater                                                             |
| [`pineda-clock-render.service`](server/pineda-clock-render.service), [`pineda-clock-prep.service`](server/pineda-clock-prep.service) | units, by `scripts/ops/install-clock-render.sh` | optional: draw the Photo Clock as video for a Pi ([CLOCK_VIDEO.md](../docs/CLOCK_VIDEO.md)) |
| [`pineda-standby-sync.service`](server/pineda-standby-sync.service) + [`.timer`](server/pineda-standby-sync.timer)                   | units (primary only)                            | keep the standby's state in step                                                            |

## `kiosk/`: the device showing the dashboard

| File                                                                                                                                             | Installed as                                  | Purpose                                                     |
| ------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------- | ----------------------------------------------------------- |
| [`pineda-kiosk.service`](kiosk/pineda-kiosk.service)                                                                                             | systemd unit (`scripts/install.sh kiosk`)     | cage + Chromium full-screen on tty1                         |
| [`pineda-kiosk-launch.sh`](kiosk/pineda-kiosk-launch.sh)                                                                                         | `/usr/local/bin/pineda-kiosk-launch`          | restore the saved screen direction, then start Chromium     |
| [`pineda-control-wrapper.sh`](kiosk/pineda-control-wrapper.sh)                                                                                   | forced ssh command                            | the only things a split-host server may run on the kiosk    |
| [`pineda-failover.sh`](kiosk/pineda-failover.sh), [`.service`](kiosk/pineda-failover.service), [`.nginx.conf`](kiosk/pineda-failover.nginx.conf) | via `scripts/ops/install-kiosk-failover.sh`   | follow whichever server (primary/standby) is up             |
| [`pineda-airplay-bridge.service`](kiosk/pineda-airplay-bridge.service)                                                                           | unit                                          | shairport-sync metadata → MQTT for Now-playing              |
| [`pineda-video-mirror.service`](kiosk/pineda-video-mirror.service)                                                                               | unit                                          | local mirror of music-video clips                           |
| [`pineda-voice-fallback.py`](kiosk/pineda-voice-fallback.py), [`.service`](kiosk/pineda-voice-fallback.service)                                  | `/usr/local/bin/pineda-voice-fallback` + unit | timers, alarms and the time when the voice servers are down |
