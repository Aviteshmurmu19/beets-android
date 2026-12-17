# AGENTS.md — app/ (read root AGENTS.md first)

Scope: Android Gradle module (`app/`) — Kotlin + Jetpack Compose Material 3 +
Chaquopy 17.2.0 two-flavor Smoke APK. All tagging logic lives in
`python/beets_bridge/`; Kotlin is thin OS/UI plumbing only.

## Rules
- **No Python logic in UI.** `MainActivity.kt`/Compose observes state and sends
  service intents; `beets_bridge.api` is called only from the single-threaded
  `TaggingForegroundService` worker.
- **Flavors** (`flavorDimensions += "abi"`): `modern` Python `3.13`
  (`arm64-v8a`, `x86_64`) and `legacyV7a` Python `3.11` (`armeabi-v7a`).
  Chaquopy `17.2.0`; `minSdk = 24`, `compileSdk = 36`, `targetSdk = 36`.
- **Dependencies** come from `gradle/libs.versions.toml` only; Renovate caps
  `com.chaquo.python` to `<18.0.0`. Never hard-code Chaquopy/SDK versions in
  build files outside the catalog.
- **Zero-native Python:** Chaquopy pip uses `--extra-index-url
  https://aviteshmurmu19.github.io/beets-android-wheels/shims/simple/` alongside
  PyPI/chaquo.com (shims `numpy/lap/jellyfish/PyYAML` resolve from the shims
  index; transitive pure deps resolve normally); `beets==2.15.0`/`loguru`; never
  replace with `--index-url`; no native wheel compilation in this repo.
- **Manifest (API 24–36):** `INTERNET`, `WAKE_LOCK`, `POST_NOTIFICATIONS`,
  `FOREGROUND_SERVICE`, `FOREGROUND_SERVICE_DATA_SYNC`, `WRITE_EXTERNAL_STORAGE`
  (`maxSdkVersion="29"`), `READ_EXTERNAL_STORAGE` (`maxSdkVersion="32"`),
  `READ_MEDIA_AUDIO`, `MANAGE_EXTERNAL_STORAGE`; `<application
  android:requestLegacyExternalStorage="true" android:name=".BeetsApp">`;
  service `android:foregroundServiceType="dataSync"`.
- **Foreground Service:** single-threaded executor, partial WakeLock with
  timeout always released in `finally:`, `startForeground` type `dataSync` on
  API 29+/34+, `beets_bridge.api.init_bridge(cacheDir)` once, cancel flag, then
  `MediaStoreNotifier.scanPaths()` after successful writes.
- **Cover downscale:** two-pass `BitmapFactory`, power-of-2 `inSampleSize`,
  scale to `<=1200×1200`, JPEG quality 88, recycle bitmaps (2 GB Moto G4).
- **Headless rule:** never run Gradle/JDK/Android SDK/emulator in Colab/local;
  edits + JVM tests + APK builds run on GitHub Actions `ubuntu-latest`.
- **16 KB APK gate:** every `lib/arm64-v8a/*.so` needs `PT_LOAD p_align >= 0x4000`.
- **Device scope:** Moto G4 Plus (Android 7 `v7a`, `legacyV7a` APK) only;
  Phones 2–5 postponed. Debug APK install needs owner tap.
- **Secrets:** no keystores, tokens, or private keys in repo/logs/artifacts.
