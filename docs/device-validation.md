# Device validation and safety gate

Target: 2022 US Kia EV6 Gen5W, Android 4.4.2, 1920×720 display.
Physically exercised package lineage: `plex.geekd4dlabs.compat-test` `0.1.3`.
Published package: `plex.geekd4dlabs.safe` (SAFE PLEX) `1.2.5`. `1.2.4` was released on 2026-12-27; `1.2.2` and `1.2.3` never were.

`1.2.1` to `1.2.4` have now run on the vehicle; see "2026-12-27" below for
exactly what was checked on each. The other vehicle checks were made on the
`0.1.3` lineage, whose reviewed Plex APK, Park Guard behavior and safety policy
carry forward. Do not read those as checks of the later archives.

Items marked **[owner]** were confirmed by the vehicle owner in the car. Items
without that tag were verified from host tooling or device logs.

The guard script (`package/src/guard/safeplex-guard.sh`) changed after the
published `1.2.1`, in `1.2.2`: no lock, and uninstall ends the guard process. On the
vehicle, `1.2.2` has restarted correctly after a reboot; its uninstall is still
host-tested only (`tests/test_guard_script.py`).

`1.2.3` adds the Wi-Fi-only firewall rule to the guard script. Its tests in
`tests/test_guard_script.py` pass on Linux; the same cases were also tried by hand
on the head unit's shell with stub tools.

`1.2.4` adds the Wi-Fi reminder. See "2026-12-27" for the vehicle. On a stock
Android 4.4.2 emulator, with a stub app under Plex's package name, the reminder
appeared without Wi-Fi, and did not appear with Wi-Fi, with Plex in the background,
or while the guard was blocking Plex.

## Confirmed on the vehicle

Compatibility, while parked:

- [x] Original APK identity and SHA-256 verified
- [x] Patched APK v1 signature verified
- [x] Installs via NEMESIS from a USB stick and launches **[owner]**
- [x] `GET_TASKS` OEM crash eliminated
- [x] Plex account login succeeds using legacy MFA concatenation
- [x] Plex library opens
- [x] Video plays with audio
- [x] Video retains its source aspect ratio
- [x] Playback activity removes the OEM top status bar/inset
- [x] Updated CA bundle removes `libcurl` certificate error 60
- [x] Pausing or stopping playback no longer restores FM radio; `ModeManagerService`
      reports `isAvModePackage : com.plexapp.android` after Stop
- [x] Park → Reverse → Park returns the head unit to its previous source **[owner]**

Park Guard enforcement:

- [x] Park → Reverse stops visible playback
- [x] Park → Drive stops visible playback
- [x] Plex stops working once the car is moving **[owner]**
- [x] Vehicle-service loss terminates a running Plex process, and repeated launch
      attempts remain blocked
- [x] Restoring fresh Park telemetry permits Plex again after the safe-state debounce
- [x] Supervisor restart begins blocked, stops Plex in 2.2 seconds on this head unit,
      then permits relaunch only after fresh Park telemetry debounces

## 2026-12-27: 1.2.1 to 1.2.4 on the vehicle

NEMESIS 1.18.0, `compat=full`. Times are head-unit log timestamps.

`1.2.1`, installed 2026-11-22:

- [x] Guard started once on every boot since install; NEMESIS logged no guard restart
      or failure, and both lock files were valid. The empty-lock bug had not occurred here
- [x] Park → Drive: force-stopped 0.64 s after the gear left Park; an instance that
      Android restarted by itself was dead 1.41 s after the shift **[owner]**
- [x] Return to Park: last block logged 1.45 s later, consistent with the debounce

`1.2.2`, inner ZIP SHA-256
`3e3d851830ed81da9ba924d20f4a8751c0530147e3b0d2fc5a3c710ec4d9bdd0`:

- [x] `nemesis install --update` over `1.2.1` succeeded; the new guard replaced the old
      process without a reboot
- [x] After a reboot: service `running`, one start about 3 s into the boot, state file from
      the current boot with a live guard pid and matching start time
- [x] Park → Drive stops playback **[owner]**; shift-to-stop time not captured
- [x] Park → Reverse stops playback **[owner]**: force-stopped 0.68 s after the gear left
      Park, restarted instance dead after 1.86 s
- [x] Plex plays again after returning to Park **[owner]**
- [x] Launch while already in Drive: two attempts, each process dead within 0.75 s **[owner]**

`1.2.3`, inner ZIP SHA-256
`258d297200ccf2fc82a0d35d0cdd9cd9b2cdd4f3eb27183bf7378f044ef4436b`. Repacked from the
`1.2.2` ZIP above, not built with `tools/build_safe_plex.py`: only `NEMESIS.data` (the
version) and `guard/safeplex-guard.sh` differ. `tools/build_safe_plex.py` has since
produced the same bytes.

- [x] `nemesis install --update` over `1.2.2` succeeded; after a reboot the service was
      `running` with a live guard pid, started about 3 s into the boot
- [x] The guard script created the Wi-Fi-only rule by itself after the reboot, for IPv4 and IPv6
- [x] Wi-Fi off, cellular the default route: 187 Plex packets rejected, 0 Plex bytes on `rmnet*`
- [x] Wi-Fi on: sign-in and playback work **[owner]**; about 46 MB on `wlan0`, 0 Plex bytes on `rmnet*`
- [x] Shift out of Park (Reverse was asked for; the log only shows the gear leaving Park):
      force-stopped 0.66 s later. Plex plays again in Park **[owner]**

- [x] The owner later reported `1.2.3` validated on the car, without listing which
      checks were made **[owner]**

`1.2.4`, inner ZIP SHA-256
`72f9d3a61454335f73f403dd24e200914946e3406d81de7e1e2dc6eb3cce9757`:

- [x] The owner installed the test build and reported that it seems to work fine, without
      listing which checks were made **[owner]**. The published 1.2.4 has the same inner ZIP. `1.2.5` differs from it
      only in `NEMESIS.data` (version, description, models) and the USB `README.txt`

`1.2.5` adds the US 2020 Ioniq EV (`aepeev_us`) as experimental. It has not been
installed on any vehicle, and no SAFE PLEX version has been tried on an Ioniq EV.

Observed:

- FM starts when the guard stops Plex: the head unit restores its previous source. In the
  logged case it tried CarPlay, then Bluetooth streaming, then chose FM1, although nothing
  had been playing **[owner]**.
- Before `1.2.3`, Plex used the car's own cellular links: about 0.6 MB received and 0.1 MB
  sent in one boot. Name lookups are made by the system, not Plex's uid, so the `1.2.3`
  rule does not cover them.
- After opening with Wi-Fi off, Plex later played through a relay ("indirect") and paused.
  Restarting Plex with Wi-Fi on gave a direct connection. The cause was not confirmed. The
  head unit was also losing 10-45% of pings to the hotspot.
- After each stop during playback Android restarted Plex for the activity below the
  player. The `/proc` fallback killed it each time its log was captured.
- `am` needs about 0.62 s to start on this head unit, with or without the NEMESIS 1.17
  wrapper, against a 1 s limit. One force-stop timed out during the `1.2.1` Drive test,
  after Plex had already been killed.
- Unexplained: on `1.2.1`, Plex was force-stopped once at 09:39:02. The guard is suspected
  from the timing, but its log was overwritten and the gear position was not recorded.
  Diagnostic commands were loading the head unit at the time. The Java guard is unchanged
  in `1.2.2` to `1.2.4`.

## Host-verified

- [x] Independent root supervisor starts fail-closed
- [x] Safe policy requires Park, not moving, near-zero finite speed, and unrestricted state
- [x] Safe transition requires a 1.5-second debounce
- [x] Stale, invalid, contradictory, malformed, or unavailable telemetry blocks Plex
- [x] Enforcement repeats once per second while blocked
- [x] Primary enforcement uses `am force-stop com.plexapp.android`
- [x] Bounded timeout falls back to exact package/child-process matching under `/proc`
- [x] Telemetry mapping is fail-closed: any missing or throwing reading reports `-`
      and blocks (16 host cases, including the 0/1 policy-encoding contract)
- [x] Guard jar compiles to a single deterministic `classes.dex`
- [x] NEMESIS descriptor contract: app + root service, correct paths, `restart` mode
- [x] Descriptor satisfies the live parser: `types=` plural, `short-desc` ≤ 64 chars
- [x] Guard script: API 19 + vehicle-framework preflight, a new guard replaces
      the previous one, `cleanup` force-stops Plex and ends the guard process
- [x] NEMESIS package and nested USB archive verify recursively; ZIP bytes deterministic
- [x] Shell scripts ship with LF line endings only
- [x] Packaged Plex APK bytes match the vehicle-tested artifact
- [x] Audio focus holder is process-scoped, so a guard force-stop releases it

## Still outstanding

None of these are known failures; they are unmeasured.

- [ ] Launch while already in Reverse cannot survive (confirmed for Drive on `1.2.2`)
- [ ] Background playback is terminated after shifting out of Park
- [ ] File/deep-link launch is terminated while out of Park
- [ ] Head-unit reboot recovers fail-closed: the guard restart is confirmed on `1.2.2`;
      Plex staying blocked until Park after a reboot is not
- [ ] Park → Drive event-to-stop latency on `1.2.2` (measured for Reverse, and for Drive on `1.2.1`)
- [ ] No unrelated package/process is killed during the physical shift tests
- [ ] Uninstall via NEMESIS stops the guard, force-stops Plex, and removes `/data/local/safe-plex`

## Safety contract

The supervisor starts blocked and permits playback only when fresh, valid
telemetry proves all of the following:

- `gear.park == 1`
- `moving == 0`
- finite absolute speed within a documented near-zero tolerance
- `driving.restricted == 0`

Missing, malformed, contradictory, stale, or unavailable telemetry is unsafe.
Unsafe state must immediately and repeatedly force-stop `com.plexapp.android`,
including its services and exact child processes.

## Telemetry source

Readings come from the head unit's own factory binders — the same services the
EV6 Plex video gate uses:

- `ISystemService.getGearPStatus()` via `/system/framework/automotive.jar`
- `ITM_HSCANService.getCarSpeed(0)` / `IsCarMoving()` via `/system/framework/com.hkmc.ext.hcan.jar`
- `IRegulationManager.getStatus()` via `/system/framework/automotive.jar`

Unanswered readings are reported as `-` and the service cache is dropped, so the
next poll rebinds from scratch.

## Retired

The HMG-API mod (`geekd4dlabs-safe-plex` 0.1.0) and the guarded test identity
`plex.geekd4dlabs.compat-test` (through 0.1.3) were retired at 1.1.0. The
runtime evidence above applies to the unchanged reviewed APK, guard behavior,
guard scripts, and safety policy carried into 1.2.1. It does not establish
physical validation of the 1.2.1 NEMESIS archive, its metadata, or any vehicle
other than the documented EV6.
