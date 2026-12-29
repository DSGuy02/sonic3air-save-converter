"""Exact binary parsers, serializers, and validators for Sonic 3 A.I.R. files."""
from __future__ import annotations

import struct
from pathlib import Path

from .constants import (
    FINISHED_ZONE_ACTS_SIZE,
    GAMEREC_MAGICS,
    OXY_PDATA_MAGIC,
    OXY_PDATA_MAX_ENTRY_SIZE,
    OXY_PDATA_VERSION,
    PLAYER_PROGRESS_MAGIC,
    PLAYER_PROGRESS_MIN_VERSION,
    PLAYER_PROGRESS_VERSION,
    ROM_EXPECTED_MURMUR2_64,
    ROM_EXPECTED_SIZE,
    SAVESTATE_MAGIC_GENSX,
    SAVESTATE_MAGIC_LEGACY,
    SAVESTATE_MAGIC_OXYGEN,
    SAVESTATE_MAX_VERSION,
    SECRETS_SIZE,
    SRAM_SAVESLOTS_EXT_SIZE,
    SRAM_SAVESLOTS_SIZE,
)
from .models import PlayerProgressData, SaveSlot


class FormatError(ValueError):
    """Raised when a Sonic 3 A.I.R. binary file has an invalid signature, version, or length."""


def murmur2_64a(data: bytes, seed: int = 0) -> int:
    """Exact MurmurHash64A matching librmx `rmx::getMurmur2_64` (fixed seed 0)."""
    m = 0xC6A4A7935BD1E995
    mask = 0xFFFFFFFFFFFFFFFF
    r = 47
    h = (seed ^ ((len(data) * m) & mask)) & mask
    n8 = (len(data) // 8) * 8

    for (k,) in struct.iter_unpack("<Q", data[:n8]):
        k = (k * m) & mask
        k ^= k >> r
        k = (k * m) & mask
        h ^= k
        h = (h * m) & mask

    rem = data[n8:]
    if rem:
        for i in range(len(rem) - 1, -1, -1):
            h ^= rem[i] << (i * 8)
        h = (h * m) & mask

    h ^= h >> r
    h = (h * m) & mask
    h ^= h >> r
    return h


def verify_rom_file(rom_path: Path) -> tuple[bool, str]:
    """Verify a Sonic_Knuckles_wSonic3.bin ROM against official S3AIR size & Murmur2-64 checksum."""
    data = rom_path.read_bytes()
    if len(data) != ROM_EXPECTED_SIZE:
        return False, f"Invalid ROM size {len(data):,} B (expected {ROM_EXPECTED_SIZE:,} B)"
    # Official ConfigurationImpl overwrites byte 0x2001f0 = 0x4a before checking (if needed)
    csum = murmur2_64a(data)
    if csum == ROM_EXPECTED_MURMUR2_64:
        return True, f"Valid S3&K ROM (Murmur2-64=0x{csum:016x})"
    patched = bytearray(data)
    patched[0x2001F0] = 0x4A
    csum_patched = murmur2_64a(bytes(patched))
    if csum_patched == ROM_EXPECTED_MURMUR2_64:
        return True, f"Valid S3&K ROM after 0x2001f0=0x4a patch (Murmur2-64=0x{csum_patched:016x})"
    return False, f"ROM checksum mismatch: got 0x{csum:016x}, expected 0x{ROM_EXPECTED_MURMUR2_64:016x}"


# ---------------------------------------------------------------------------
# OXY.PDATA v0x0100 (persistentdata.bin and storage/*.bin)
# ---------------------------------------------------------------------------


def parse_oxy_pdata(data: bytes) -> dict[str, bytes]:
    """Parse an Oxygen Engine OXY.PDATA v1.0 container into an ordered {key: raw_bytes} dict."""
    if len(data) < 15:
        raise FormatError(f"OXY.PDATA file too short ({len(data)} bytes).")
    if data[:9] != OXY_PDATA_MAGIC:
        raise FormatError(f"Invalid OXY.PDATA magic {data[:9]!r} (expected {OXY_PDATA_MAGIC!r}).")
    version, count = struct.unpack_from("<HI", data, 9)
    if version != OXY_PDATA_VERSION:
        raise FormatError(f"Unsupported OXY.PDATA format version 0x{version:04x} (expected 0x{OXY_PDATA_VERSION:04x}).")
    if count > 0x10000:
        raise FormatError(f"OXY.PDATA entry count {count} exceeds engine limit 0x10000.")

    pos = 15
    entries: dict[str, bytes] = {}
    for idx in range(count):
        if pos + 4 > len(data):
            raise FormatError(f"Truncated OXY.PDATA key length at entry {idx}.")
        (klen,) = struct.unpack_from("<I", data, pos)
        pos += 4
        if pos + klen + 4 > len(data):
            raise FormatError(f"Truncated OXY.PDATA key/size at entry {idx}.")
        key = data[pos : pos + klen].decode("utf-8", errors="replace")
        pos += klen
        (dlen,) = struct.unpack_from("<I", data, pos)
        pos += 4
        if dlen > OXY_PDATA_MAX_ENTRY_SIZE:
            raise FormatError(f"OXY.PDATA entry {key!r} size {dlen} exceeds 1 MiB limit.")
        if pos + dlen > len(data):
            raise FormatError(f"Truncated OXY.PDATA payload for key {key!r} (need {dlen} B, have {len(data) - pos} B).")
        entries[key] = data[pos : pos + dlen]
        pos += dlen

    if pos != len(data):
        raise FormatError(f"Unexpected {len(data) - pos} trailing byte(s) after OXY.PDATA entries.")
    return entries


def serialize_oxy_pdata(entries: dict[str, bytes]) -> bytes:
    """Serialize an ordered {key: raw_bytes} dict into exact OXY.PDATA v0x0100 binary format."""
    buf = bytearray()
    buf.extend(OXY_PDATA_MAGIC)
    buf.extend(struct.pack("<HI", OXY_PDATA_VERSION, len(entries)))
    for key, payload in entries.items():
        if len(payload) > OXY_PDATA_MAX_ENTRY_SIZE:
            raise FormatError(f"OXY.PDATA entry {key!r} exceeds 1 MiB engine limit.")
        key_bytes = key.encode("utf-8")
        buf.extend(struct.pack("<I", len(key_bytes)))
        buf.extend(key_bytes)
        buf.extend(struct.pack("<I", len(payload)))
        buf.extend(payload)
    return bytes(buf)


# ---------------------------------------------------------------------------
# PlayerProgress: Legacy S3AIRPGR (playerprogress.bin) & Modern storage/ payloads
# ---------------------------------------------------------------------------


def parse_achievements_payload(data: bytes) -> dict[int, int]:
    """Parse serialized `PlayerAchievementsData` (`u32 count` + `count * (u32 id, u32 state)`)."""
    if len(data) < 4:
        raise FormatError(f"Achievements payload too short ({len(data)} B).")
    (count,) = struct.unpack_from("<I", data, 0)
    expected = 4 + count * 8
    if len(data) != expected:
        raise FormatError(f"Achievements payload length {len(data)} != expected {expected} (count={count}).")
    out: dict[int, int] = {}
    pos = 4
    for _ in range(count):
        aid, state = struct.unpack_from("<II", data, pos)
        pos += 8
        out[aid] = state
    return out


def serialize_achievements_payload(achievements: dict[int, int]) -> bytes:
    """Serialize `PlayerAchievementsData` (sorted by achievement ID, matching std::map order)."""
    items = sorted(achievements.items())
    buf = bytearray(struct.pack("<I", len(items)))
    for aid, state in items:
        buf.extend(struct.pack("<II", aid & 0xFFFFFFFF, state & 0xFFFFFFFF))
    return bytes(buf)


def parse_secrets_payload(data: bytes) -> int:
    if len(data) != SECRETS_SIZE:
        raise FormatError(f"Secrets payload must be 4 bytes, got {len(data)}.")
    return struct.unpack("<I", data)[0]


def serialize_secrets_payload(secrets_mask: int) -> bytes:
    return struct.pack("<I", secrets_mask & 0xFFFFFFFF)


def parse_finished_zone_acts_payload(data: bytes) -> tuple[int, list[int]]:
    if len(data) != FINISHED_ZONE_ACTS_SIZE:
        raise FormatError(f"FinishedZoneActs payload must be 16 bytes, got {len(data)}.")
    all_mask, s_mask, t_mask, k_mask = struct.unpack("<4I", data)
    return all_mask, [s_mask, t_mask, k_mask]


def serialize_finished_zone_acts_payload(all_mask: int, by_char: list[int]) -> bytes:
    c = (list(by_char) + [0, 0, 0])[:3]
    return struct.pack("<4I", all_mask & 0xFFFFFFFF, c[0] & 0xFFFFFFFF, c[1] & 0xFFFFFFFF, c[2] & 0xFFFFFFFF)


def parse_player_progress_legacy(data: bytes) -> PlayerProgressData:
    """Parse legacy `playerprogress.bin` (`S3AIRPGR` v0x0100 or v0x0101)."""
    if len(data) < 34:
        raise FormatError(f"playerprogress.bin too short ({len(data)} B).")
    if data[:8] != PLAYER_PROGRESS_MAGIC:
        raise FormatError(f"Invalid playerprogress.bin magic {data[:8]!r} (expected {PLAYER_PROGRESS_MAGIC!r}).")
    fver, gver, fin_all, fin_s, fin_t, fin_k, secrets = struct.unpack_from("<H6I", data, 8)
    if fver < PLAYER_PROGRESS_MIN_VERSION:
        raise FormatError(f"Unsupported playerprogress.bin version 0x{fver:04x}.")
    pos = 34
    achievements: dict[int, int] = {}
    if fver >= 0x0101:
        achievements = parse_achievements_payload(data[pos:])
    elif pos != len(data):
        raise FormatError(f"Unexpected trailing bytes in v0x0100 playerprogress.bin ({len(data) - pos} B).")

    return PlayerProgressData(
        format_version=fver,
        game_version=gver,
        finished_zone_act=fin_all,
        finished_zone_act_by_char=[fin_s, fin_t, fin_k],
        unlocked_secrets=secrets,
        achievements=achievements,
    )


def serialize_player_progress_legacy(progress: PlayerProgressData) -> bytes:
    """Serialize unified `PlayerProgressData` into legacy `playerprogress.bin` (`S3AIRPGR` v0x0101)."""
    buf = bytearray()
    buf.extend(PLAYER_PROGRESS_MAGIC)
    buf.extend(struct.pack("<HI", PLAYER_PROGRESS_VERSION, progress.game_version & 0xFFFFFFFF))
    buf.extend(serialize_finished_zone_acts_payload(progress.finished_zone_act, progress.finished_zone_act_by_char))
    buf.extend(serialize_secrets_payload(progress.unlocked_secrets))
    buf.extend(serialize_achievements_payload(progress.achievements))
    return bytes(buf)


def parse_player_progress_modern(
    achievements_bytes: bytes | None,
    secrets_bytes: bytes | None,
    finished_bytes: bytes | None,
    game_version: int = 0x26032800,
) -> PlayerProgressData:
    """Parse modern `storage/s3air_achievements.bin` + `storage/s3air_unlocks.bin` payloads.

    Also detects the upstream Sonic 3 A.I.R. v26.03.28.0 bug (`PlayerProgress.cpp:161`)
    where `PlayerProgress::save()` accidentally writes `serializeAchievements` into
    the `"FinishedZoneActs"` key instead of `serializeFinishedZoneActs`.
    """
    achievements = parse_achievements_payload(achievements_bytes) if achievements_bytes else {}
    secrets = parse_secrets_payload(secrets_bytes) if secrets_bytes else 0
    fin_all = 0
    fin_by_char = [0, 0, 0]
    corrupted = False

    if finished_bytes is not None:
        # Detect upstream v26 bug: if FinishedZoneActs == Achievements payload OR length != 16
        if achievements_bytes is not None and finished_bytes == achievements_bytes and len(finished_bytes) != 0:
            corrupted = True
        elif len(finished_bytes) != FINISHED_ZONE_ACTS_SIZE:
            corrupted = True
        else:
            fin_all, fin_by_char = parse_finished_zone_acts_payload(finished_bytes)

    return PlayerProgressData(
        format_version=PLAYER_PROGRESS_VERSION,
        game_version=game_version,
        finished_zone_act=fin_all,
        finished_zone_act_by_char=fin_by_char,
        unlocked_secrets=secrets,
        achievements=achievements,
        finished_zone_acts_corrupted_by_v26_bug=corrupted,
    )


# ---------------------------------------------------------------------------
# Save Slots (SRAM_Saveslots 80 B + SRAM_SaveslotsExt 256 B)
# ---------------------------------------------------------------------------


def unpack_emeralds_word(word: int) -> list[int]:
    """Unpack 16-bit S3&K emerald word (7 x 2-bit states in bits 15..2, matching fn00da1e)."""
    states: list[int] = []
    d0 = word & 0xFFFF
    for _ in range(7):
        d0 = ((d0 << 2) & 0xFFFF) | (d0 >> 14)
        states.append(d0 & 0x03)
    return states


def pack_emeralds_word(states: list[int]) -> int:
    """Pack 7 emerald states (0..3) into big-endian S3&K 16-bit emerald word (bits 15..2)."""
    word = 0
    for i in range(7):
        st = states[i] & 0x03 if i < len(states) else 0
        word |= st << (14 - i * 2)
    return word


def default_empty_saveslots() -> bytes:
    """Return 80-byte default empty SRAM_Saveslots (each slot starts with 0x80, lives=3)."""
    buf = bytearray(SRAM_SAVESLOTS_SIZE)
    for i in range(8):
        buf[i * 10] = 0x80
        buf[i * 10 + 8] = 3
    return bytes(buf)


def parse_save_slots(saveslots: bytes, saveslots_ext: bytes | None = None) -> list[SaveSlot]:
    """Decode all 8 Data Select save slots from 80-byte SRAM_Saveslots + optional 256-byte ext."""
    if len(saveslots) < SRAM_SAVESLOTS_SIZE:
        raise FormatError(f"SRAM_Saveslots too short ({len(saveslots)} B, need {SRAM_SAVESLOTS_SIZE} B).")
    ext = saveslots_ext if (saveslots_ext and len(saveslots_ext) >= SRAM_SAVESLOTS_EXT_SIZE) else bytes(SRAM_SAVESLOTS_EXT_SIZE)

    slots: list[SaveSlot] = []
    for i in range(8):
        raw = saveslots[i * 10 : (i + 1) * 10]
        raw_ext = ext[i * 32 : (i + 1) * 32]
        state, rand_base, char_ss, zone, giant_rings, emeralds_raw, lives, continues = struct.unpack(">BBBBHHBB", raw)
        (score_div_10,) = struct.unpack_from(">I", raw_ext, 0)
        is_empty = (state & 0x80) != 0
        slots.append(
            SaveSlot(
                index=i,
                raw_slot=raw,
                raw_ext=raw_ext,
                is_empty=is_empty,
                completion_state=state & 0x03,
                random_base=rand_base,
                characters=(char_ss >> 4) & 0x0F,
                next_special_stage=char_ss & 0x0F,
                zone=zone,
                giant_rings_mask=giant_rings,
                emeralds_raw=emeralds_raw,
                emerald_states=unpack_emeralds_word(emeralds_raw),
                lives=lives,
                continues=continues,
                score=score_div_10 * 10,
            )
        )
    return slots


def inspect_timeattack_rec(path: Path) -> tuple[bool, str]:
    """Validate a Time Attack .rec header (GRC0/GRC1/GRC2 + 10-byte build string)."""
    data = path.read_bytes()
    if len(data) < 14:
        return False, "too short"
    magic = data[:4]
    if magic not in GAMEREC_MAGICS:
        return False, f"unknown magic {magic!r}"
    build = data[4:14].decode("ascii", errors="replace")
    return True, f"{magic.decode('ascii')} (build {build})"


def inspect_savestate(path: Path) -> tuple[bool, str]:
    """Validate an Oxygen/GensX save state header."""
    data = path.read_bytes()
    if len(data) < 16:
        return False, "too short"
    if data[:15] == SAVESTATE_MAGIC_OXYGEN:
        ver = data[15]
        ok = 1 <= ver <= SAVESTATE_MAX_VERSION
        return ok, f"Oxygen_State v{ver}"
    if data[:15] == SAVESTATE_MAGIC_LEGACY:
        return True, f"AIR Standalone v{data[15]}"
    if data[:16] == SAVESTATE_MAGIC_GENSX:
        return True, "Gensx State 1.0"
    return False, f"unrecognized header {data[:16]!r}"
