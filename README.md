# Sonic 3 A.I.R. Save Converter (PC ↔ Android & Legacy ↔ Modern)

A zero-dependency Python library and CLI tool (`s3air-convert`) that **bidirectionally converts, inspects, verifies, and syncs** *Sonic 3 A.I.R. (Angel Island Revisited)* save profiles between **PC (Windows / Linux / macOS)** and **Android (`org.eukaryot.sonic3air`)**, across **all three official save schema generations**:

- **Legacy (`v22.x` – `v24.02.02.0-stable`):** Flat root `persistentdata.bin`, `sram.bin`, `playerprogress.bin`, flat `settings.json`.
- **Modern Stable (`v24.12.05.0` – `v26.03.28.0-stable`):** Split `storage/*.bin` (`OXY.PDATA` v0x0100) + `settings.json` with nested `Audio` and `Input` objects.
- **Modern `v26.08+` (`HEAD`):** Split `storage/*.bin` + `settings.json` with nested `Audio`, `Input`, `Display`, and `ScreenFilter` objects.
- **Universal (`--format universal`):** Emits both modern `storage/*.bin` and legacy flat root files + backward-compatible `settings.json`, loading cleanly on **every S3AIR version from v22.09 through v26.08+**!

## Why Not Just Copy-Paste Files?

Auditing the official `Eukaryot/sonic3air` C++ and LemonScript source code revealed four concrete traps with naive copy-paste between PC and Android:

1. **Legacy Flat (`v22–v24.02`) vs. Modern Split `storage/` (`v24.12+ / v26.03+`):**
   - Newer Android/PC builds store progress in `storage/s3air_saveslots.bin`, `storage/s3air_achievements.bin`, `storage/s3air_unlocks.bin`, `storage/s3air_competitionmode.bin`, `storage/s3air_bluesphere.bin`, and `storage/legacy_sram.bin`.
   - If the destination device has already created `storage/`, dropping root `persistentdata.bin` / `playerprogress.bin` / `sram.bin` into the folder is **silently ignored**.
   - Conversely, older `v22–v24.02` builds cannot read `storage/*.bin` at all when converting Android → older PC.
2. **Upstream Bug Bypass (`PlayerProgress.cpp:161` in `v26.03.28.0-stable` & `HEAD`):**
   - When Sonic 3 A.I.R. v26.03 auto-migrates a legacy `playerprogress.bin` via `PlayerProgress::save(true)`, line 161 mistakenly writes `mAchievements.serializeAchievements()` into the `"FinishedZoneActs"` key of `storage/s3air_unlocks.bin` instead of `mUnlocks.serializeFinishedZoneActs()`, corrupting Act Select zone unlocks!
   - `s3air-convert` directly writes the exact 16-byte `FinishedZoneActs` payload into `storage/s3air_unlocks.bin`, **preventing the corruption**, and can also detect and auto-repair already-corrupted `storage/s3air_unlocks.bin` files when a backup `playerprogress.bin` is present.
3. **Platform-Specific `settings.json` & `settings_input.json` Sanitization:**
   - Sanitizes Windows `RomPath` (`C:\...`) and PC-only `GameExePath` when converting to Android (and clears `/storage/emulated/...` Android paths when converting to PC).
   - Updates deprecated `sonic3air.org` → `gameserver.sonic3air.org` and applies the official `SETTING_FIX_GLITCHES` `1 → 2` migration for pre-`22.12.17.0` settings.
   - Preserves Android touch overlay (`VirtualGamepad`) and excludes PC keyboard/XInput `settings_input.json` unless `--include-input` is explicitly passed.
4. **Full Profile Verification:**
   - Decodes all 8 Data Select save slots (characters, apparent zone, Chaos/Super Emeralds via `fn00da1e` MSB-first 2-bit bitpacking, Giant Rings mask, lives, continues, score), all 18 achievements, all 9 serialized secrets, and all 24 Act Select finished-zone bits.
   - Verifies `Sonic_Knuckles_wSonic3.bin` against the engine's exact size (`4,194,304 B`) and MurmurHash64A checksum (`0x344983ffcfeff8cb`), plus Time Attack `.rec` (`GRC0..2`) and Save State (`Oxygen_State__` v1–7) headers.

## Quick Start

```bash
# Inspect any Sonic 3 A.I.R. save directory (PC or Android, legacy or modern)
./bin/s3air-convert inspect "/path/to/Sonic3AIR"

# Convert PC -> Android (modern v26.03.28.0 storage/ format, default)
./bin/s3air-convert convert "/path/to/PC/Sonic3AIR" ./converted_android --to android --format modern_2603

# Convert PC -> Android (universal format: works on BOTH v22-v24.02 AND v24.12+/v26+)
./bin/s3air-convert convert "/path/to/PC/Sonic3AIR" ./converted_android_universal --to android --format universal

# Convert Android (modern storage/) -> PC (legacy v22-v24.02 or modern v26+)
./bin/s3air-convert convert ./pulled_android ./converted_pc --to pc --format legacy
./bin/s3air-convert convert ./pulled_android ./converted_pc_v26 --to pc --format modern_2603

# Verify one or more save directories
./bin/s3air-convert verify ./converted_android

# Push directly to a connected Android device via adb (with automatic backup)
./bin/s3air-convert adb-push ./converted_android

# Pull saves from a connected Android device via adb
./bin/s3air-convert adb-pull ./pulled_android
```

## Save Data Locations by Platform

| Platform | Path |
|---|---|
| **Android** (`org.eukaryot.sonic3air`) | `/sdcard/Android/data/org.eukaryot.sonic3air/files/` |
| **Windows PC** | `%APPDATA%\Sonic3AIR\` (or local `./savedata/` in portable mode) |
| **Linux PC** | `~/.local/share/Sonic3AIR/` |
| **macOS** | `~/Library/Application Support/Sonic3AIR/` |

*(Tip: Pass `--include-rom` when converting for a fresh Android install so `Sonic_Knuckles_wSonic3.bin` is included right beside your save data and auto-detected on launch.)*

## Running Tests

Zero external dependencies:

```bash
python3 -m unittest discover -s tests -v
```
