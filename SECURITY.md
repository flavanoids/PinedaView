# Security policy

## Supported versions

The latest `1.x` release gets security fixes. Older tags do not.

## Reporting a vulnerability

Report privately — **do not open a public issue**:

- GitHub → **Security → Report a vulnerability** on this repo, or
- email the address on the maintainer's GitHub profile.

Include the affected version (`GET /api/health` → `app_version`), the impact, and
minimal reproduction steps. A full working exploit is not needed and is
discouraged.

Expect an acknowledgement within a week and a fix or mitigation plan before any
coordinated public disclosure.

## Threat model

PinedaView is a **LAN appliance**. It assumes the local network is
semi-trusted and ships three optional gates:

| Setting                                                                         | Effect                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                          |
| ------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `api.write_token`                                                               | every `POST` / `PUT` / `PATCH` / `DELETE` (incl. `/api/ingest`) needs `Authorization: Bearer …`. One deliberate exception: `POST /api/photos` stays open so a house guest can scan the photo card's QR and drop a photo in — rotating and deleting photos still needs the token.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `api.admin_token`                                                               | the **admin surface** — `/api/config`, `/api/secrets`, `/api/control`, `/api/setup`, `/api/display`, card settings — needs the bearer token, on reads too. The public surface (view, stream, health, metrics, themes, photo GET, card list) stays open.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `api.pairing`                                                                   | only **paired browsers** get in — anything else gets a pairing page or a 401, so a smart TV, plug or camera on the Wi-Fi can't read photos, camera stills, the calendar or settings. A browser pairs by typing a code shown on the display, or by scanning the photo QR (a link that changes daily); it then holds a 400-day `HttpOnly`, `SameSite=Lax` cookie, renewed on each visit, of which only the SHA-256 is stored. Codes last 3 minutes and 5 wrong tries burn one. Loopback and `api.trusted_networks` (the kiosk's WireGuard tunnel) skip it; `/api/health` and `/mcp` (own tokens) stay open. With an `https://` `api.public_url` (a LAN reverse proxy, docs/OPERATIONS.md), plain-http page loads are redirected there and the cookie is `Secure`. |
| Set `admin_token` on any network where untrusted devices or people are present, |
| or `pairing` when family and guests should keep full use of the menu.           |

**Never reachable from outside the LAN.** Exposing pineda-web to the internet
(a tunnel, port-forward or public reverse proxy) is unsupported, with or
without tokens. `pineda-web-guard.service` enforces this on native installs:
`:8090` answers only loopback, wg0 and private addresses, and tunnel
processes such as cloudflared can't connect to it at all. See
[OPERATIONS.md → Keeping it on the LAN](docs/OPERATIONS.md#keeping-it-on-the-lan).
Outbound data fetches are unaffected.

**Image search pictures** (`GET /api/takeover/images/{id}`) are the one
place the server fetches an address it was handed rather than one it was
configured with. It only fetches the pictures on the collage that's up,
only from public addresses (no private, loopback, link-local or reserved
address, checked on every redirect), only image content, and at most 15 MB.

**Secrets** (API keys) are encrypted at rest with a machine-local key
(`secrets.key`, `chmod 600`) and are never included in any API response or view
model — only their names are listed.

**Outbound geolocation** (the setup wizard's "detect my location") goes over
HTTPS to `ipwho.is`, so the location offered can't be altered on the way.

## The service sandbox

`pineda-web` runs as its own `pineda` account. `pineda-web.service` makes the
whole filesystem read-only except `/var/lib/pineda-web` (`ProtectSystem=strict`,
`NoNewPrivileges`, private `/tmp`), and the packaged drop-in
`pineda-web.service.d/30-hardening.conf` (`packaging/server/pineda-web-hardening.conf`)
takes away everything else it never uses: every capability, devices, setuid,
realtime, namespaces, kernel tunables / modules / logs, the clock and hostname,
socket families other than IPv4/IPv6/Unix/netlink, and system calls outside
systemd's `@system-service` set (they fail with `EPERM`).
`systemd-analyze security pineda-web` rates it 1.8 ("OK"). Restarting the
kiosk and starting the updater go through polkit over D-Bus
(`packaging/server/pineda-restart.rules`), never sudo.

## What's audited

`pnpm audit` (high and up) and `pip-audit` run in CI on every push and pull
request. Dependency versions are pinned; the lockfiles are committed.
Patched `glob` and `minimatch` are forced through `pnpm.overrides`.

The code itself: ruff (with a ratchet to the full rule set), `mypy --strict`
and ESLint's strict type-checked set run in CI, and
`scripts/dev/suppressions.py` fails the build on any new inline `noqa`,
`type: ignore` or `eslint-disable`, so a finding can't be silenced out of
review. Bandit-class checks come from ruff's `S` rules; the few SQL strings it
flags are fixed text with placeholders.

## Known open items

- Three moderate advisories in `vitest` (dev and test only, not in the built
  app) need the vitest 4 upgrade.
- `pineda-restart.rules` lets the `pineda` account reboot the machine it runs
  on. That's what a single-Pi install uses; where the kiosk is a separate
  device (`[control] host` set), reboots go over ssh and the local grant is
  unused, so such a server can drop the `login1.reboot` clause.
- Without an `https://` `api.public_url`, the LAN carries pages and the
  pairing cookie in plain HTTP.
