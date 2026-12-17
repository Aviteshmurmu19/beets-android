# Moto G4 Plus — Stage 3A Smoke Test Guide

**Active device: Moto G4 Plus (Android 7, `armeabi-v7a`, Phone 1) only.**
Phones 2–5 physical testing is **POSTPONED** — do not claim or require them.

Use the `legacyV7a` debug APK (`app-legacyV7a-debug.apk`, Python 3.11,
`armeabi-v7a`) from the GitHub Actions `beets-android-legacyV7a-debug`
artifact. The `modern` debug APK (`arm64-v8a`/`x86_64`, Python 3.13) is for
future devices; its `lib/arm64-v8a/*.so` alignment is gated in CI.

**Phone etiquette:** one agent uses the phone at a time over Tailscale
(`phone-ssh`); post "phone: using by <agent>" and "phone: released by <agent>"
in `TEAM_CHAT.md`. Debug APK install requires the owner's tap on the device.

## Preconditions
- All Stage 3A PRs (#1–#10) are merged to `main` (Python `beets_bridge`
  Tasks 2–4, Android/CI Tasks 5–8, diagnostics, untagged Find Matches fix,
  Android 7 ISRG trust + error-reporting fix), and the `main` CI run is green.
- Download the `beets-android-legacyV7a-debug` artifact from that run and
  extract `app-legacyV7a-debug.apk`. Builds after `2bd47f3` include the bundled
  Let's Encrypt ISRG Root X1/X2 trust anchors (`res/raw/isrg_root_*.pem` +
  `res/xml/network_security_config.xml`) needed to download cover art on
  Android 7.0.
- Prepare a disposable album copy on the phone under
  `/storage/emulated/0/Music/To_Convert` (include at least one `.m4a` with
  existing synced lyrics and ISRC, plus one `.flac` for cover clearing).
  Note: the 2026-12-17 Moto G4 smoke only had a tagless 9-MP3 Thriller album
  folder; `.m4a` lyrics/ISRC and `.flac` checks remain device-unverified and
  are covered by unit tests. Tagless files need an album-like folder name or
  filename track/title hints (`01. Title.mp3` / `01 - Title.mp3`); arbitrary
  tagless singles with non-album names cannot be identified without tags/URL.

## 6-step hardware checklist

1. **Install and launch**
   - Push the APK (`phone-push /sdcard/Download app-legacyV7a-debug.apk`) or
     copy it to the device; tap the APK to install (allow unknown sources on
     this debug build when prompted).
   - Open **Beets Android Smoke**. Confirm the Device & Permission card shows
     SDK 24, ABI `armeabi-v7a`, Flavor `legacyV7a`.

2. **Grant storage access**
   - Tap **Grant storage access** and allow runtime storage access (Android 7
     uses `LEGACY_RUNTIME` mode: `WRITE_EXTERNAL_STORAGE`).
   - Return to the app and confirm `Storage access: GRANTED`.

3. **Run Offline Self-Test**
   - Tap **Run Offline Self-Test**.
   - Confirm the JSON shows `"ok": true` and `checks` all `true`:
     `assign_items`, `levenshtein_cjk`, `atomic_m4a_roundtrip`.
   - Record `page_size` (expect 4096 on this device), Python version (`3.11.x`),
     and shim paths (`numpy`, `lap`, `jellyfish`, `yaml`).

4. **Live Folder Smoke Test + lock-screen survival**
   - Enter folder `/storage/emulated/0/Music/To_Convert`; optionally paste a
     MusicBrainz `https://musicbrainz.org/release/<uuid>` URL.
   - Tap **Find Matches**; wait for the top candidate summary (album — artist,
     year, track count).
   - Tap **Apply in Foreground Service**. Immediately lock the screen or switch
     to another app for at least 30 seconds so the Foreground Service + partial
     WakeLock path is exercised.
   - Unlock and confirm progress/completion JSON shows `tagged` paths and no
     unexpected `errors`; confirm no `.*.tmp` leftovers in the album folder.
   - Check `coverStatus`: with network + ISRG roots it should read
     `downloaded raw=… B -> jpeg=… B` (existing embedded art is preserved by
     `overwrite_cover=false`/`if_empty=True`); on success `Service State`/
     `Last Error`/`Error Stack Trace` stay `(none)`, while failures now
     populate `error`/`errorStackTrace` and the UI red error section.
   - Optional cancellation check: run Apply again on a copy and tap **Cancel**
     mid-write; confirm `cancelled: true` and remaining files were not modified.

5. **Verify tags and MediaStore refresh**
   - Open Namida or Poweramp and rescan/refresh; confirm updated title, artist,
     album, track/year, cover art, and MusicBrainz IDs appear without manual
     file-browser copy. (2026-12-17 smoke: MediaStore scan requested for 9
     paths; on-device raw ID3v2.4 probe verified title/artist/album/track/
     date/MBIDs and preserved 77,317 B APIC; visual player check optional.)
   - Inspect one previously tagged `.m4a`: synced lyrics (`©lyr`), ISRC, and
     replaygain fields must still be present; confirm the 6 MusicBrainz
     freeform atoms were written.
   - FLAC cover clearing (`mf.art = None` then `save()`, avoiding the
     `mediafile 0.18.0` `PICTURE`-block bug) is covered by the Python unit tests
     only in Stage 3A (there is no UI control for it); on device, apply to a
     `.flac` track and confirm tags and artwork remain readable in
     Namida/Poweramp.

6. **Copy Diagnostics and report**
   - Tap **Copy Diagnostics**; this copies the Markdown report to the
     clipboard and writes the same report on device to
     `/storage/emulated/0/Android/data/com.beetsandroid/files/diagnostics/latest.md`
     (external app files dir, pullable over `phone-ssh`) and
     `filesDir/diagnostics/latest.md` (internal copy). A persistent timestamped
     service log is kept at `filesDir/logs/service.log`; the Python bridge log
     is at `cacheDir/beets_bridge/logs/bridge.jsonl`. The report includes the
     service log tail, Python bridge log tail, full error stack trace, cover
     fetch/downscale status, MediaStore status, and directory/free-space info.
   - Pull the on-device diagnostics file with `phone-ssh` and archive it:
     `phone-ssh 'cat /sdcard/Android/data/com.beetsandroid/files/diagnostics/latest.md'`
     (same path as `/storage/emulated/0/Android/data/com.beetsandroid/files/diagnostics/latest.md`).
     If the external path is unreadable from Termux, fall back to logcat below.
   - Paste the Markdown report into `TEAM_CHAT.md` (or save to the handover
     folder) with PASS/FAIL per step.
   - Diagnostics are also persisted automatically after every action
     (success or failure), so `latest.md` reflects the last completed action
     even if the UI is closed.
   - On failure, capture logcat from the phone over Tailscale (no `adb` is used;
     Termux provides `/usr/bin/logcat`):
     `phone-ssh 'logcat -d -s BeetsTaggingService python.stdout python.stderr | tail -n 200'`
     and include the verbatim error excerpt in `reports/latest-status.md`.
   - Post "phone: released by <agent>" when done.

## Postponed scope
- Phones 2–5 physical testing (Android 10/15/16, `arm64-v8a`): **POSTPONED**.
- Stage 3B (full multi-screen tagger UI, SAF/Google Play, signed releases,
  ffmpeg) is out of scope for this smoke test.
