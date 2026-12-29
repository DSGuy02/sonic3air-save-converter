"""Bidirectional Sonic 3 A.I.R. save profile loader & converter (PC <-> Android, Legacy <-> Modern)."""
from __future__ import annotations

import copy
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from .binary import (
    FormatError,
    default_empty_saveslots,
    inspect_savestate,
    inspect_timeattack_rec,
    parse_oxy_pdata,
    parse_player_progress_legacy,
    parse_player_progress_modern,
    parse_save_slots,
    serialize_achievements_payload,
    serialize_finished_zone_acts_payload,
    serialize_oxy_pdata,
    serialize_player_progress_legacy,
    serialize_secrets_payload,
    verify_rom_file,
)
from .constants import (
    CANONICAL_STORAGE_FILE_FOR_KEY,
    DEFAULT_VERSION_LEGACY,
    DEFAULT_VERSION_MODERN_2603,
    DEFAULT_VERSION_MODERN_2608,
    ROM_FILENAME,
    SRAM_BLUESPHERE_SIZE,
    SRAM_COMPETITION_SIZE,
    SRAM_SAVESLOTS_EXT_SIZE,
    SRAM_SAVESLOTS_SIZE,
)
from .models import PlayerProgressData, ProfileFormat, Sonic3AirProfile, TargetPlatform
from .settings import convert_settings_json, detect_settings_format, detect_settings_platform


class ConversionError(ValueError):
    """Raised when a Sonic 3 A.I.R. save directory cannot be converted."""


@dataclass
class ConversionResult:
    source_profile: Sonic3AirProfile
    output_dir: Path
    target_platform: TargetPlatform
    target_format: ProfileFormat
    files_written: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _version_str_to_uint32(ver_str: str | None, fallback: int) -> int:
    if not ver_str:
        return fallback
    parts = ver_str.strip().split(".")
    if len(parts) != 4:
        return fallback
    try:
        vals = [int(p, 16) for p in parts]
        return ((vals[0] & 0xFF) << 24) | ((vals[1] & 0xFF) << 16) | ((vals[2] & 0xFF) << 8) | (vals[3] & 0xFF)
    except ValueError:
        return fallback


def load_profile_dir(path: str | Path) -> Sonic3AirProfile:
    """Load and parse a Sonic 3 A.I.R. AppData directory (legacy flat OR modern storage/)."""
    root = Path(path)
    if not root.is_dir():
        raise FormatError(f"Save profile directory not found: {root}")

    notes: list[str] = []
    warnings: list[str] = []

    # 1. Settings JSON (optional, also gives platform + version hints)
    settings_json = None
    detected_platform: Literal["pc", "android", "unknown"] = "unknown"
    detected_game_version: str | None = None
    settings_fmt: ProfileFormat | None = None
    settings_path = root / "settings.json"
    if settings_path.is_file():
        try:
            settings_json = json.loads(settings_path.read_text(encoding="utf-8-sig"))
            detected_platform = detect_settings_platform(settings_json)  # type: ignore[assignment]
            detected_game_version = settings_json.get("GameVersion")
            settings_fmt = detect_settings_format(settings_json)
        except Exception as exc:
            warnings.append(f"Could not parse settings.json ({exc}); continuing with binary save files.")

    settings_input_raw = (root / "settings_input.json").read_bytes() if (root / "settings_input.json").is_file() else None

    # 2. Detect modern `storage/` vs legacy flat root files
    storage_dir = root / "storage"
    has_storage = storage_dir.is_dir() and any(storage_dir.rglob("*.bin"))
    if has_storage:
        detected_format: ProfileFormat = "modern_2608" if settings_fmt == "modern_2608" else "modern_2603"
    else:
        detected_format = "legacy"

    # Collect all persistent data entries from storage/ (preferred) and root persistentdata.bin (fallback)
    sram_saveslots: bytes | None = None
    sram_saveslots_ext: bytes | None = None
    sram_competition: bytes | None = None
    sram_bluesphere: bytes | None = None
    legacy_sram_raw: bytes | None = None
    extra_persistent: dict[str, dict[str, bytes]] = {}

    mod_ach_bytes: bytes | None = None
    mod_sec_bytes: bytes | None = None
    mod_fin_bytes: bytes | None = None

    def _ingest_pdata(stem: str, entries: dict[str, bytes], allow_override: bool = True) -> None:
        nonlocal sram_saveslots, sram_saveslots_ext, sram_competition, sram_bluesphere
        nonlocal legacy_sram_raw, mod_ach_bytes, mod_sec_bytes, mod_fin_bytes
        for key, payload in entries.items():
            if key == "SRAM_Saveslots":
                if allow_override or sram_saveslots is None:
                    sram_saveslots = payload
            elif key == "SRAM_SaveslotsExt":
                if allow_override or sram_saveslots_ext is None:
                    sram_saveslots_ext = payload
            elif key == "SRAM_CompetitionRecords":
                if allow_override or sram_competition is None:
                    sram_competition = payload
            elif key == "SRAM_BlueSphereProgress":
                if allow_override or sram_bluesphere is None:
                    sram_bluesphere = payload
            elif key == "sram" and stem == "legacy_sram":
                if allow_override or legacy_sram_raw is None:
                    legacy_sram_raw = payload
            elif key == "Achievements" and stem == "s3air_achievements":
                if allow_override or mod_ach_bytes is None:
                    mod_ach_bytes = payload
            elif key == "Secrets" and stem == "s3air_unlocks":
                if allow_override or mod_sec_bytes is None:
                    mod_sec_bytes = payload
            elif key == "FinishedZoneActs" and stem == "s3air_unlocks":
                if allow_override or mod_fin_bytes is None:
                    mod_fin_bytes = payload
            else:
                bucket = extra_persistent.setdefault(stem, {})
                if allow_override or key not in bucket:
                    bucket[key] = payload

    # Read modern storage/*.bin first (highest priority, matching PersistentData::loadFromBasePath)
    if has_storage:
        for bin_file in sorted(storage_dir.rglob("*.bin")):
            rel_stem = bin_file.relative_to(storage_dir).with_suffix("").as_posix()
            entries = parse_oxy_pdata(bin_file.read_bytes())
            _ingest_pdata(rel_stem, entries, allow_override=True)
        notes.append(f"Loaded modern storage/ layout from {storage_dir}.")

    # Read root persistentdata.bin (primary in legacy; fallback/unmigrated keys in mixed folders)
    root_pd = root / "persistentdata.bin"
    if root_pd.is_file():
        entries = parse_oxy_pdata(root_pd.read_bytes())
        _ingest_pdata("persistentdata", entries, allow_override=not has_storage)
        if has_storage:
            notes.append("Also inspected root persistentdata.bin (storage/ entries took precedence).")

    # Read root sram.bin (legacy fallback if SRAM_Saveslots not already loaded, matching saveslots.lemon)
    root_sram = root / "sram.bin"
    if root_sram.is_file():
        raw_sram = root_sram.read_bytes()
        if legacy_sram_raw is None:
            legacy_sram_raw = raw_sram
        if sram_saveslots is None and len(raw_sram) >= SRAM_SAVESLOTS_SIZE:
            sram_saveslots = raw_sram[:SRAM_SAVESLOTS_SIZE]
            notes.append("Loaded Data Select save slots from legacy sram.bin.")
        if sram_bluesphere is None and len(raw_sram) >= SRAM_SAVESLOTS_SIZE + SRAM_BLUESPHERE_SIZE:
            bs = raw_sram[SRAM_SAVESLOTS_SIZE : SRAM_SAVESLOTS_SIZE + SRAM_BLUESPHERE_SIZE]
            if any(bs):
                sram_bluesphere = bs

    # Fallback from storage/legacy_sram.bin if s3air_saveslots didn't exist
    if sram_saveslots is None and legacy_sram_raw is not None and len(legacy_sram_raw) >= SRAM_SAVESLOTS_SIZE:
        sram_saveslots = legacy_sram_raw[:SRAM_SAVESLOTS_SIZE]
        notes.append("Recovered Data Select save slots from storage/legacy_sram.bin.")

    # 3. PlayerProgress: modern storage/ takes precedence (matching PlayerProgress::load())
    player_progress: PlayerProgressData | None = None
    if mod_ach_bytes is not None or mod_sec_bytes is not None or mod_fin_bytes is not None:
        gver = _version_str_to_uint32(detected_game_version, DEFAULT_VERSION_MODERN_2603[1])
        player_progress = parse_player_progress_modern(mod_ach_bytes, mod_sec_bytes, mod_fin_bytes, game_version=gver)
        if player_progress.finished_zone_acts_corrupted_by_v26_bug:
            warnings.append(
                "Detected corrupted 'FinishedZoneActs' inside storage/s3air_unlocks.bin "
                "(known upstream Sonic 3 A.I.R. v26.03.28.0 bug in PlayerProgress.cpp:161). "
                "Attempting recovery from playerprogress.bin / playerprogress.bin.backup if present."
            )
            for cand_name in ("playerprogress.bin", "playerprogress.bin.backup"):
                cand = root / cand_name
                if cand.is_file():
                    try:
                        legacy_pp = parse_player_progress_legacy(cand.read_bytes())
                        player_progress.finished_zone_act = legacy_pp.finished_zone_act
                        player_progress.finished_zone_act_by_char = list(legacy_pp.finished_zone_act_by_char)
                        player_progress.finished_zone_acts_corrupted_by_v26_bug = False
                        notes.append(f"Auto-repaired FinishedZoneActs from {cand_name}!")
                        break
                    except FormatError:
                        pass
    else:
        pp_path = root / "playerprogress.bin"
        if pp_path.is_file():
            player_progress = parse_player_progress_legacy(pp_path.read_bytes())

    # Decode Data Select save slots if present
    save_slots = parse_save_slots(sram_saveslots, sram_saveslots_ext) if sram_saveslots else []

    # 4. Scan auxiliary portable assets (timeattack/, savestates/, mods/, ROM)
    ta_dir = root / "timeattack"
    timeattack_files = sorted(p.relative_to(root) for p in ta_dir.rglob("*") if p.is_file()) if ta_dir.is_dir() else []
    for rel in timeattack_files:
        if rel.suffix.lower() == ".rec":
            ok, msg = inspect_timeattack_rec(root / rel)
            if not ok:
                warnings.append(f"Time Attack recording {rel} failed header validation: {msg}")

    ss_dir = root / "savestates"
    savestate_files = sorted(p.relative_to(root) for p in ss_dir.rglob("*") if p.is_file()) if ss_dir.is_dir() else []
    for rel in savestate_files:
        if rel.suffix.lower() == ".state":
            ok, msg = inspect_savestate(root / rel)
            if not ok:
                warnings.append(f"Save state {rel} failed header validation: {msg}")

    mods_dir = root / "mods"
    mod_entries = sorted(p.relative_to(root) for p in mods_dir.iterdir()) if mods_dir.is_dir() else []

    rom_path = root / ROM_FILENAME if (root / ROM_FILENAME).is_file() else None
    rom_valid: bool | None = None
    if rom_path is not None:
        rom_valid, rom_msg = verify_rom_file(rom_path)
        if rom_valid:
            notes.append(rom_msg)
        else:
            warnings.append(rom_msg)

    if (
        sram_saveslots is None
        and player_progress is None
        and not extra_persistent
        and settings_json is None
        and not timeattack_files
        and not savestate_files
    ):
        raise FormatError(f"No Sonic 3 A.I.R. save files found in {root}.")

    return Sonic3AirProfile(
        source_path=root,
        detected_format=detected_format,
        detected_platform=detected_platform,
        detected_game_version=detected_game_version,
        sram_saveslots=sram_saveslots,
        sram_saveslots_ext=sram_saveslots_ext,
        sram_competition=sram_competition,
        sram_bluesphere=sram_bluesphere,
        legacy_sram_raw=legacy_sram_raw,
        save_slots=save_slots,
        player_progress=player_progress,
        extra_persistent=extra_persistent,
        settings_json=settings_json,
        settings_input_raw=settings_input_raw,
        timeattack_files=timeattack_files,
        savestate_files=savestate_files,
        mod_entries=mod_entries,
        rom_path=rom_path,
        rom_valid=rom_valid,
        notes=notes,
        warnings=warnings,
    )


def convert_profile_dir(
    input_dir: str | Path,
    output_dir: str | Path,
    target_platform: Literal["auto", "pc", "android"] = "auto",
    target_format: Literal["auto", "legacy", "modern_2603", "modern_2608", "universal"] = "auto",
    include_settings: bool = True,
    include_input_settings: bool = False,
    include_rom: bool = False,
    include_mods: bool = False,
    include_timeattack: bool = True,
    include_savestates: bool = True,
    merge_target_settings_path: str | Path | None = None,
) -> ConversionResult:
    """Convert a Sonic 3 A.I.R. save directory between PC <-> Android and Legacy <-> Modern.

    Supported `target_format` modes:
      - `modern_2603` (default for `auto`): Split `storage/*.bin` + v26.03.28.0 nested Audio/Input settings.json.
      - `modern_2608`: Split `storage/*.bin` + v26.08+ nested Audio/Input/Display/ScreenFilter settings.json.
      - `legacy`: Flat root `persistentdata.bin`, `sram.bin`, `playerprogress.bin` + flat settings.json (v22.x-v24.02).
      - `universal`: Emits BOTH modern `storage/*.bin` (with clean FinishedZoneActs & legacy_sram.bin) AND
        legacy root files + backward-compatible flat settings.json so the folder loads cleanly on EVERY
        S3AIR release (v22.09 through v26.08+).
    """
    profile = load_profile_dir(input_dir)
    out_root = Path(output_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    resolved_platform: TargetPlatform
    if target_platform == "auto":
        resolved_platform = "pc" if profile.detected_platform == "android" else "android"
    else:
        resolved_platform = target_platform

    emit_legacy = target_format in ("legacy", "universal")
    emit_modern = target_format in ("auto", "modern_2603", "modern_2608", "universal")
    resolved_format: ProfileFormat = (
        "legacy"
        if target_format in ("legacy", "universal")
        else ("modern_2608" if target_format == "modern_2608" else "modern_2603")
    )

    files_written: list[str] = []
    notes = list(profile.notes)
    warnings = list(profile.warnings)

    def _write_bytes(rel: str, data: bytes) -> None:
        dst = out_root / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        files_written.append(rel)

    # 1. Core Save Slots, Competition, Blue Sphere, PlayerProgress, & Mod PersistentData
    if emit_legacy:
        # Legacy flat layout (v22.09.10.0 .. v24.02.02.0-stable)
        merged_pd: dict[str, bytes] = {}
        if profile.sram_saveslots_ext is not None:
            merged_pd["SRAM_SaveslotsExt"] = profile.sram_saveslots_ext
        elif profile.sram_saveslots is not None:
            merged_pd["SRAM_SaveslotsExt"] = bytes(SRAM_SAVESLOTS_EXT_SIZE)

        if profile.sram_saveslots is not None:
            merged_pd["SRAM_Saveslots"] = profile.sram_saveslots
        if profile.sram_competition is not None:
            merged_pd["SRAM_CompetitionRecords"] = profile.sram_competition
        if profile.sram_bluesphere is not None:
            merged_pd["SRAM_BlueSphereProgress"] = profile.sram_bluesphere

        for stem, entries in profile.extra_persistent.items():
            for key, payload in entries.items():
                if key in merged_pd:
                    warnings.append(f"Duplicate persistent key {key!r} from storage/{stem}.bin skipped in legacy merge.")
                else:
                    merged_pd[key] = payload

        if merged_pd:
            _write_bytes("persistentdata.bin", serialize_oxy_pdata(merged_pd))

        # Keep sram.bin synchronized with SRAM_Saveslots (+ optional 4-byte Blue Sphere tail)
        if profile.sram_saveslots is not None:
            sram_out = bytearray(profile.sram_saveslots[:SRAM_SAVESLOTS_SIZE])
            if profile.sram_bluesphere is not None and len(profile.sram_bluesphere) == SRAM_BLUESPHERE_SIZE:
                sram_out.extend(profile.sram_bluesphere)
            _write_bytes("sram.bin", bytes(sram_out))
        elif profile.legacy_sram_raw is not None:
            _write_bytes("sram.bin", profile.legacy_sram_raw)

        if profile.player_progress is not None:
            pp = copy.deepcopy(profile.player_progress)
            pp.game_version = DEFAULT_VERSION_LEGACY[1]
            _write_bytes("playerprogress.bin", serialize_player_progress_legacy(pp))

    if emit_modern:
        # Modern split `storage/*.bin` layout (v24.12.05.0 .. v26.03.28.0-stable & v26.08+)
        storage_dir = out_root / "storage"
        storage_dir.mkdir(parents=True, exist_ok=True)

        if profile.sram_saveslots is not None or profile.sram_saveslots_ext is not None:
            slots_entries: dict[str, bytes] = {
                "SRAM_Saveslots": profile.sram_saveslots or default_empty_saveslots(),
                "SRAM_SaveslotsExt": profile.sram_saveslots_ext or bytes(SRAM_SAVESLOTS_EXT_SIZE),
            }
            _write_bytes("storage/s3air_saveslots.bin", serialize_oxy_pdata(slots_entries))

        if profile.sram_competition is not None:
            _write_bytes(
                "storage/s3air_competitionmode.bin",
                serialize_oxy_pdata({"SRAM_CompetitionRecords": profile.sram_competition[:SRAM_COMPETITION_SIZE]}),
            )

        if profile.sram_bluesphere is not None:
            _write_bytes(
                "storage/s3air_bluesphere.bin",
                serialize_oxy_pdata({"SRAM_BlueSphereProgress": profile.sram_bluesphere[:SRAM_BLUESPHERE_SIZE]}),
            )

        if profile.player_progress is not None:
            pp = profile.player_progress
            _write_bytes(
                "storage/s3air_achievements.bin",
                serialize_oxy_pdata({"Achievements": serialize_achievements_payload(pp.achievements)}),
            )
            unlocks_entries = {
                "Secrets": serialize_secrets_payload(pp.unlocked_secrets),
                "FinishedZoneActs": serialize_finished_zone_acts_payload(
                    pp.finished_zone_act, pp.finished_zone_act_by_char
                ),
            }
            _write_bytes("storage/s3air_unlocks.bin", serialize_oxy_pdata(unlocks_entries))
            notes.append(
                "Wrote storage/s3air_unlocks.bin with clean 16-byte FinishedZoneActs "
                "(avoids S3AIR v26.03.28.0 legacy migration bug in PlayerProgress.cpp:161)."
            )

        if profile.legacy_sram_raw is not None:
            _write_bytes("storage/legacy_sram.bin", serialize_oxy_pdata({"sram": profile.legacy_sram_raw}))
        elif target_format == "universal" and profile.sram_saveslots is not None:
            # Prevents v26 from renaming root sram.bin -> sram.bin.backup on launch
            _write_bytes("storage/legacy_sram.bin", serialize_oxy_pdata({"sram": profile.sram_saveslots[:SRAM_SAVESLOTS_SIZE]}))

        # Preserve any mod/custom persistent data files in storage/
        for stem, entries in profile.extra_persistent.items():
            if not entries:
                continue
            safe_stem = stem.strip("/\\")
            if ".." in Path(safe_stem).parts:
                warnings.append(f"Skipped unsafe persistent storage path {stem!r}.")
                continue
            _write_bytes(f"storage/{safe_stem}.bin", serialize_oxy_pdata(entries))

    # 2. settings.json (translated & sanitized for target platform & format)
    if include_settings and profile.settings_json is not None:
        base_target = None
        if merge_target_settings_path is not None and Path(merge_target_settings_path).is_file():
            base_target = json.loads(Path(merge_target_settings_path).read_text(encoding="utf-8-sig"))
        converted_settings, s_notes = convert_settings_json(
            profile.settings_json,
            target_platform=resolved_platform,
            target_format=resolved_format,
            base_target_settings=base_target,
        )
        notes.extend(s_notes)
        _write_bytes("settings.json", (json.dumps(converted_settings, indent="\t", sort_keys=True) + "\n").encode("utf-8"))

    # 3. settings_input.json (off by default across platforms so PC keyboard bindings don't overwrite Android controls)
    if include_input_settings and profile.settings_input_raw is not None:
        _write_bytes("settings_input.json", profile.settings_input_raw)

    # 4. Portable auxiliary folders (Time Attack, Save States, Mods, ROM)
    src_root = profile.source_path
    assert src_root is not None

    if include_timeattack:
        for rel in profile.timeattack_files:
            dst = out_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_root / rel, dst)
            files_written.append(rel.as_posix())

    if include_savestates:
        for rel in profile.savestate_files:
            dst = out_root / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_root / rel, dst)
            files_written.append(rel.as_posix())

    if include_mods:
        for rel in profile.mod_entries:
            src_item = src_root / rel
            dst_item = out_root / rel
            if src_item.is_dir():
                if dst_item.exists():
                    shutil.rmtree(dst_item)
                shutil.copytree(src_item, dst_item)
            else:
                dst_item.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_item, dst_item)
            files_written.append(rel.as_posix())

    if include_rom and profile.rom_path is not None:
        dst_rom = out_root / ROM_FILENAME
        shutil.copy2(profile.rom_path, dst_rom)
        files_written.append(ROM_FILENAME)

    return ConversionResult(
        source_profile=profile,
        output_dir=out_root,
        target_platform=resolved_platform,
        target_format=resolved_format,
        files_written=files_written,
        notes=notes,
        warnings=warnings,
    )
