# Gnirehtet Windows installer

Build happens in `.github/workflows/release.yml` on every push to `master`.
Each run publishes a release tagged `v2.5.1.<run_number>` containing `Gnirehtet-Setup-2.5.1.<run_number>.exe`.

The installer bundles: the GUI (`Gnirehtet.exe`), the relay (`gnirehtet-core.exe`),
the helper app (`gnirehtet.apk`), and `adb.exe` with its two DLLs.

Keep `versionCode 9` in `app/build.gradle` in sync with `REQUIRED_APK_VERSION_CODE` in `relay-rust/src/main.rs`.
