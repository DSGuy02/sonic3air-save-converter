"""Typed data models for Sonic 3 A.I.R. save profiles, slots, progress, and settings."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

TargetPlatform = Literal["pc", "android"]
ProfileFormat = Literal["legacy", "modern_2603", "modern_2608"]


@dataclass
class SaveSlot:
    """Decoded Sonic 3 & Knuckles / S3AIR Data Select save slot (10 B + 32 B ext)."""

    index: int                     # 0..7 (displayed as Slot 1..8)
    raw_slot: bytes                # 10 bytes (big-endian 68k format)
    raw_ext: bytes                 # 32 bytes (big-endian 68k format; u32[0] = score/10)
    is_empty: bool
    completion_state: int          # 0=in progress, 1=clear, 2=all chaos, 3=all super
    random_base: int               # S3AIR global.game_random_base
    characters: int                # 0..4
    next_special_stage: int        # 0..15
    zone: int                      # 0..14 (apparent zone order)
    giant_rings_mask: int          # u16 bitmask
    emeralds_raw: int              # u16 packed 7 x 2-bit states in bits 15..2
    emerald_states: list[int]      # 7 values: 0=none, 1=chaos, 2=traded, 3=super
    lives: int
    continues: int
    score: int                     # Displayed score (raw_ext u32 * 10)

    @property
    def chaos_emeralds(self) -> int:
        return sum(1 for s in self.emerald_states if s >= 1)

    @property
    def super_emeralds(self) -> int:
        return sum(1 for s in self.emerald_states if s == 3)


@dataclass
class CompetitionZoneRecord:
    """Decoded Competition Mode record for one zone (16 bytes at 0xffffe600 + zone*0x10)."""

    zone_index: int                # 0..4 (ALZ, BPZ, DPZ, CGZ, EMZ)
    times_raw: tuple[int, int, int]
    chars_raw: tuple[int, int, int]


@dataclass
class PlayerProgressData:
    """Unified representation of PlayerProgress (both legacy playerprogress.bin and modern storage/)."""

    format_version: int = 0x0101
    game_version: int = 0x26032800
    finished_zone_act: int = 0
    finished_zone_act_by_char: list[int] = field(default_factory=lambda: [0, 0, 0])
    unlocked_secrets: int = 0
    achievements: dict[int, int] = field(default_factory=dict)
    finished_zone_acts_corrupted_by_v26_bug: bool = False


@dataclass
class Sonic3AirProfile:
    """Complete parsed representation of a Sonic 3 A.I.R. AppData / save directory."""

    source_path: Path | None
    detected_format: ProfileFormat
    detected_platform: Literal["pc", "android", "unknown"]
    detected_game_version: str | None = None

    # Core save binaries
    sram_saveslots: bytes | None = None        # 80 B (SRAM_Saveslots / sram.bin[0:80])
    sram_saveslots_ext: bytes | None = None    # 256 B (SRAM_SaveslotsExt)
    sram_competition: bytes | None = None      # 80 B (SRAM_CompetitionRecords)
    sram_bluesphere: bytes | None = None       # 4 B (SRAM_BlueSphereProgress)
    legacy_sram_raw: bytes | None = None       # Raw sram.bin or storage/legacy_sram.bin["sram"]

    # Decoded views
    save_slots: list[SaveSlot] = field(default_factory=list)
    player_progress: PlayerProgressData | None = None

    # Arbitrary/mod persistent data: dict[storage_stem, dict[key, bytes]]
    # (Excludes canonical S3AIR keys managed above.)
    extra_persistent: dict[str, dict[str, bytes]] = field(default_factory=dict)

    # JSON configurations
    settings_json: dict[str, Any] | None = None
    settings_input_raw: bytes | None = None

    # Auxiliary portable directories/files (relative paths under source_path)
    timeattack_files: list[Path] = field(default_factory=list)
    savestate_files: list[Path] = field(default_factory=list)
    mod_entries: list[Path] = field(default_factory=list)
    rom_path: Path | None = None
    rom_valid: bool | None = None

    # Diagnostics gathered while loading
    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
