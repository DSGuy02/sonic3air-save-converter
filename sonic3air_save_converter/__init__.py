"""Bidirectional Sonic 3 A.I.R. save data converter (PC <-> Android, Legacy <-> Modern)."""
from __future__ import annotations

__version__ = "1.0.0"

from .binary import (
    FormatError,
    murmur2_64a,
    parse_oxy_pdata,
    parse_player_progress_legacy,
    parse_save_slots,
    serialize_oxy_pdata,
    serialize_player_progress_legacy,
    verify_rom_file,
)
from .converter import (
    ConversionError,
    ConversionResult,
    convert_profile_dir,
    load_profile_dir,
)
from .models import (
    CompetitionZoneRecord,
    PlayerProgressData,
    ProfileFormat,
    SaveSlot,
    Sonic3AirProfile,
    TargetPlatform,
)

__all__ = [
    "__version__",
    "FormatError",
    "ConversionError",
    "ConversionResult",
    "CompetitionZoneRecord",
    "PlayerProgressData",
    "ProfileFormat",
    "SaveSlot",
    "Sonic3AirProfile",
    "TargetPlatform",
    "murmur2_64a",
    "parse_oxy_pdata",
    "serialize_oxy_pdata",
    "parse_player_progress_legacy",
    "serialize_player_progress_legacy",
    "parse_save_slots",
    "verify_rom_file",
    "load_profile_dir",
    "convert_profile_dir",
]
