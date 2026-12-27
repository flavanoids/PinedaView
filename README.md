<div align="center">

# PinedaView

**Turn an old tablet, phone or a Raspberry Pi screen into a calm wall display.**<br>
Clock, weather, radar, calendar, photos and what's playing, served from one small box on your network.

[![CI](https://github.com/flavanoids/PinedaView/actions/workflows/ci.yml/badge.svg)](https://github.com/flavanoids/PinedaView/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/flavanoids/PinedaView)](https://github.com/flavanoids/PinedaView/releases)

<img src="docs/assets/dashboard.png" alt="The dashboard: a large clock, an hourly weather chart, a quote and radar" width="860">

</div>

## Install

```bash
git clone https://github.com/flavanoids/PinedaView && cd PinedaView
scripts/install.sh
```

The installer checks the machine, offers Docker, a system service, a .deb/.rpm
package or pipx, shows its plan and asks before changing anything. Then open
`http://<server>:8090` on any screen; a two-minute setup wizard does the rest.
No config file to edit. Every method by hand: [docs/INSTALL.md](docs/INSTALL.md).

## What's on it

- **Cards:** clock (nine faces), weather, forecast, radar, air quality,
  severe-weather alerts, moon, calendar (Google and Apple), photos, now
  playing, countdowns and timers, on this day, a daily quote, news.
- **Photo Clock:** your photos full screen with the time in liquid glass
  numerals, and people cut out in front of it. The time keeps off faces.
  Christmas glass and string lights when you want them, and with a GPU in the
  server, [photos that move in depth on a Raspberry Pi](docs/CLOCK_VIDEO.md).
- **Themes:** ten built in, or make your own, with night colours at sunset.
- **Set up from a phone:** scan the QR on a card to connect a calendar, add
  photos or change settings.
- **Wall kiosk:** a Raspberry Pi with a screen boots straight into it
  (`scripts/install.sh kiosk`), with a standby server it can fail over to.
- **Your own cards:** a card is a folder with a manifest; drop it in `cards/`.
  [docs/CARD_SDK.md](docs/CARD_SDK.md)
- **Voice and automation:** an HTTP API, server-sent events, and an MCP
  server, so assistants like [Antigua](https://github.com/flavanoids/antigua-assistant)
  can put timers, pictures and maps on screen.

<img src="docs/assets/menu.png" alt="The phone menu: themes and clock styles" width="860">

## How it's built

One Python process (FastAPI) serves the API and the built Svelte client, on
amd64 or arm64. Data comes from free, keyless sources where possible
(Open-Meteo, RainViewer, NWS). Screens are just browsers, installable as an app.
[docs/README.md](docs/README.md) has the rest: operations, API, decisions.

## Contributing

[CONTRIBUTING.md](CONTRIBUTING.md). `pnpm -w run check` runs every lint, type
check and test for both halves.

## License

[Apache-2.0](LICENSE)
