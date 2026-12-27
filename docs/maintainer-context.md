# SAFE PLEX maintainer context

This checkpoint is the durable handoff for future Hermes chats and maintainers.
Use the repository history and current release assets for exact bytes and hashes.

## Project

- Repository: private GitHub repository `geekd4d-labs/safe-plex`
- Local path: `/opt/data/projects/Ev6/safe-plex`
- Package ID: `plex.geekd4dlabs.safe`
- Current package release: `1.2.5`
- GitHub release: `https://github.com/geekd4d-labs/safe-plex/releases/tag/v1.2.5`
- NEMESIS Package Store submission has **not** been performed.
- Keep the repository private unless Ryan explicitly authorizes a visibility
  change.

## Current release state

`v1.2.5` is the current GitHub release. Its APK, guard and scripts are
byte-identical to 1.2.4, which the owner ran on the EV6; only
`NEMESIS.data` and the USB README differ.

Published hashes:

- Store upload `plex.geekd4dlabs.safe-1.2.5.zip`:
  `77d408c297c7c60608fe6aaeecec8f11e7ba1de690acdc1c5d02a749af9c662d`
- USB installer `safe-plex-1.2.5-usb.zip`:
  `e6e8fceb12daabf8db8bd46e14437ce71f1c78323eb0762741670c272d671296`

The Store upload is the **inner** ZIP with `NEMESIS.data` at its root. The USB
ZIP is for installing/testing in a vehicle.

## Marketplace descriptor decisions

`package/src/NEMESIS.data` intentionally contains (`version=1.2` and `favicon` were
added after the published 1.2.1 assets, which are still descriptor 1.1 with no icon):

```ini
version=1.2
id=plex.geekd4dlabs.safe
name=SAFE PLEX
type=application,service
types=application,service
package-version=1.2.5
depends=!plex.geekd4dlabs.compat-test
os=CVEV.USA.0000.V015.012.260507
models=cvev_us,neev_us,neev23_us,aepeev_us
favicon=res/icon.png
```

- `favicon` needs descriptor 1.2 (NEMESIS 1.17+). `package/src/res/icon.svg` is the
  source of the PNG; it is original artwork and must not use Plex logos.
- Descriptor `version=1.2` is the NEMESIS metadata schema, not the SAFE PLEX
  package version.
- Keep canonical `type=` and the identical legacy `types=` fallback.
- Exact EV6 firmware `CVEV.USA.0000.V015.012.260507` is full/green.
- Other `cvev_us` firmware and US Ioniq 5 `neev_us` / `neev23_us` are
  partial/yellow and experimental.
- Other model families are incompatible/red.
- The conflict prevents coexistence with the retired compatibility-test package.
- The concise `detailed-desc` must retain fail-closed Park Guard, experimental
  Ioniq 5, and parked-use warnings. Ryan explicitly requested that it omit
  `0.1.3 runtime` and `archive is not vehicle-installed` wording.

## Changes after 1.2.4

- 1.2.5: adds US 2020 Ioniq EV `aepeev_us` as
  partial/experimental, at Ryan's request. The id is inferred from the device name
  `wp_daudioplus_aepeev_us` seen in other Gen5W projects, by analogy with
  `wp_daudioplus_cvev_us`; no SAFE PLEX run on that car confirms it yet.

## Changes from 1.2.1 to 1.2.4

1.2.4 was released on 2026-12-27; 1.2.2 and 1.2.3 never were.

- Store icon and descriptor 1.2 (see above).
- Guard script: the lock is gone. An empty lock file after a power loss kept the
  guard from starting, NEMESIS disabled the service after 5 tries, and Plex ran
  unguarded. Never let bookkeeping stop the guard from starting.
- Uninstall now ends the guard process. NEMESIS kills the service's shell after
  200 ms, so the shell cannot do it; `cleanup` does. A plain service stop leaves
  the guard running on purpose.
- 1.2.3: the guard script limits Plex to Wi-Fi (`wlan0`) with an iptables chain,
  `safeplex_net`, matched on Plex's uid. On 2026-12-27 Plex was seen using the
  car's cellular links. A firewall failure must never stop the guard.
- 1.2.4: a toast tells the user when Plex is on screen without Wi-Fi. The guard
  script starts `WifiNotice` in a process of its own, never inside the guard. It
  counts any `wlan0` route in `/proc/net/route` as connected, so Wi-Fi without
  internet shows nothing.
- Updating from 1.2.1 or earlier runs the old uninstall script, which leaves the
  old guard running until a reboot. It only blocks Plex; restart after updating.

## Safety boundary

Never weaken these rules:

- Start blocked and require positive proof of Park.
- Require Park, not moving, finite near-zero speed, and unrestricted state.
- Missing, throwing, malformed, contradictory, stale, or unreadable factory
  telemetry blocks Plex.
- Match only `com.plexapp.android` and its colon-suffixed child processes.
- Plausible values with different vehicle-specific semantics cannot be detected
  automatically; every new vehicle/firmware needs physical Park/Reverse/Drive
  validation.

The APK and guard behavior descend from the `compat-test` 0.1.3 runtime lineage
physically exercised on Ryan's 2022 US Kia EV6. The owner has
run the exact 1.2.4 inner archive on that car and reports that it works, without a
list of checks; `docs/device-validation.md` says what was measured on which
version. Preserve that distinction in README, validation records, and release
notes, but not in the concise Store long description.

## Documentation decisions

- The top-level `README.md` says the head unit must connect to Wi-Fi through
  NEMESIS Manager before Plex can sign in or stream.
- `package/README.txt` covers Wi-Fi since 1.2.4.
- A repository README-only correction gets committed and pushed without a
  package version bump or rebuilt release.

## Verification already completed

For the earlier 1.2.1 candidate:

- `python3 tools/test_all.py` passed.
- Two full builds produced byte-identical inner and USB archives.
- The current upstream NEMESIS `make_nemesis_package.py` accepted the emitted
  inner package.
- Published assets were downloaded and compared byte-for-byte with the local
  build.
- Published `NEMESIS.data` was read back and checked for the concise description.

## Remaining work before Store submission

1. Connect the EV6/head unit over ADB.
2. Run `nemesis pkg-info` against the exact inner candidate and require parsed
   metadata plus `compat=full`.
3. Install, use, and uninstall the exact 1.2.5 candidate on the head unit.
4. Physically verify Park -> Reverse/Drive blocks or stops Plex, then Park allows
   it again only after the normal debounce.
5. Verify uninstall restores the unit and removes Plex, the guard service, and
   `/data/local/safe-plex`.
6. Record the evidence in `docs/device-validation.md`.
7. Submit to the NEMESIS Package Store only after Ryan explicitly authorizes it.

Ioniq 5 remains experimental until owner reports confirm factory-call behavior
and physical gear-state enforcement. Do not turn those reports into a full
support claim without sufficient evidence.

## Build and recovery commands

```bash
cd /opt/data/projects/Ev6/safe-plex
python3 tools/test_all.py
python3 tools/build_safe_plex.py

gh release view v1.2.5
gh release download v1.2.5 --dir /path/to/verification-directory
```

For a package-changing release, build twice and compare both
`dist/plex.geekd4dlabs.safe.zip` and `dist/safe-plex-<version>-usb.zip`. Inspect
the emitted nested descriptor, not just the source template. After publishing,
verify branch SHA, tag SHA, release target, all asset digests, and downloaded
bytes before reporting success.
