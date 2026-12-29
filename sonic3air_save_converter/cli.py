"""Command-line interface for sonic3air-save-converter."""
from __future__ import annotations

import argparse
import datetime
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

from . import __version__
from .binary import FormatError
from .constants import (
    ACHIEVEMENTS,
    ANDROID_APP_DATA_PATH,
    ANDROID_PACKAGE_ID,
    CHARACTER_NAMES,
    FINISHED_ZONE_ACT_BITS,
    SECRETS,
    SLOT_STATE_NAMES,
    SLOT_ZONE_NAMES,
)
from .converter import ConversionError, convert_profile_dir, load_profile_dir


def _find_adb() -> str | None:
    found = shutil.which("adb")
    if found:
        return found
    for cand in (
        "/opt/android-sdk/platform-tools/adb",
        str(Path.home() / "Android/Sdk/platform-tools/adb"),
        str(Path.home() / ".android/sdk/platform-tools/adb"),
        "/usr/local/bin/adb",
    ):
        if Path(cand).is_file():
            return cand
    return None


def _decode_zone_acts(mask: int) -> list[str]:
    return [name for bit, name in sorted(FINISHED_ZONE_ACT_BITS.items()) if mask & (1 << bit)]


def _decode_secrets(mask: int) -> list[str]:
    return [name for bit, name in sorted(SECRETS.items()) if mask & (1 << bit)]


def _cmd_inspect(args: argparse.Namespace) -> int:
    profile = load_profile_dir(args.path)

    slots_info = []
    for s in profile.save_slots:
        if s.is_empty:
            slots_info.append({"slot": s.index + 1, "empty": True})
        else:
            zname = SLOT_ZONE_NAMES[s.zone] if s.zone < len(SLOT_ZONE_NAMES) else f"Zone 0x{s.zone:02X}"
            slots_info.append(
                {
                    "slot": s.index + 1,
                    "empty": False,
                    "state": SLOT_STATE_NAMES.get(s.completion_state, f"0x{s.completion_state:02X}"),
                    "character": CHARACTER_NAMES.get(s.characters, f"0x{s.characters:X}"),
                    "zone": zname,
                    "chaos_emeralds": s.chaos_emeralds,
                    "super_emeralds": s.super_emeralds,
                    "emeralds_raw": f"0x{s.emeralds_raw:04X}",
                    "lives": s.lives,
                    "continues": s.continues,
                    "score": s.score,
                    "next_special_stage": s.next_special_stage,
                }
            )

    pp_info = None
    if profile.player_progress is not None:
        pp = profile.player_progress
        unlocked_ach = [
            {"id": f"0x{aid:04X}", "state": st, "name": ACHIEVEMENTS.get(aid, f"Achievement 0x{aid:04X}")}
            for aid, st in sorted(pp.achievements.items())
            if st != 0
        ]
        pp_info = {
            "game_version": f"0x{pp.game_version:08X}",
            "finished_zone_act_mask": f"0x{pp.finished_zone_act:08X}",
            "finished_zone_acts_count": len(_decode_zone_acts(pp.finished_zone_act)),
            "finished_by_char_masks": [f"0x{m:08X}" for m in pp.finished_zone_act_by_char],
            "unlocked_secrets_mask": f"0x{pp.unlocked_secrets:08X}",
            "unlocked_secrets": _decode_secrets(pp.unlocked_secrets),
            "achievements_unlocked": unlocked_ach,
            "finished_zone_acts_corrupted_by_v26_bug": pp.finished_zone_acts_corrupted_by_v26_bug,
        }

    bs_stage = None
    if profile.sram_bluesphere and len(profile.sram_bluesphere) == 4:
        bs_stage = struct.unpack(">I", profile.sram_bluesphere)[0] + 1

    payload = {
        "path": str(profile.source_path),
        "detected_platform": profile.detected_platform,
        "detected_format": profile.detected_format,
        "detected_game_version": profile.detected_game_version,
        "has_saveslots": profile.sram_saveslots is not None,
        "has_saveslots_ext": profile.sram_saveslots_ext is not None,
        "has_competition_records": profile.sram_competition is not None,
        "bluesphere_stage": bs_stage,
        "save_slots": slots_info,
        "player_progress": pp_info,
        "extra_persistent_files": {k: list(v.keys()) for k, v in profile.extra_persistent.items()},
        "has_settings_json": profile.settings_json is not None,
        "has_settings_input_json": profile.settings_input_raw is not None,
        "timeattack_files": len(profile.timeattack_files),
        "savestate_files": len(profile.savestate_files),
        "mod_entries": len(profile.mod_entries),
        "rom_present": profile.rom_path is not None,
        "rom_valid": profile.rom_valid,
        "notes": profile.notes,
        "warnings": profile.warnings,
    }

    if args.json:
        print(json.dumps(payload, indent=2))
        return 0

    print(f"Directory:      {profile.source_path}")
    print(
        f"Detected:       platform={profile.detected_platform} | format={profile.detected_format} | "
        f"game_version={profile.detected_game_version or '(unknown)'}"
    )
    if profile.rom_path is not None:
        print(f"Base ROM:       {profile.rom_path.name} ({'VALID' if profile.rom_valid else 'INVALID'})")
    print(f"Config files:   settings.json={'yes' if profile.settings_json else 'no'}, settings_input.json={'yes' if profile.settings_input_raw else 'no'}")
    print(
        f"Auxiliary:      timeattack={len(profile.timeattack_files)} file(s), "
        f"savestates={len(profile.savestate_files)} file(s), mods={len(profile.mod_entries)} item(s)"
    )

    if slots_info:
        print("\nData Select Save Slots:")
        for s in slots_info:
            if s["empty"]:
                print(f"  Slot {s['slot']}: [Empty]")
            else:
                print(
                    f"  Slot {s['slot']}: {s['state']} | {s['character']} | {s['zone']} | "
                    f"Emeralds: {s['chaos_emeralds']} Chaos / {s['super_emeralds']} Super | "
                    f"Lives={s['lives']} Cont={s['continues']} Score={s['score']:,}"
                )

    if pp_info:
        print("\nPlayer Progress:")
        print(
            f"  Finished Acts:  {pp_info['finished_zone_acts_count']} act(s) "
            f"(all={pp_info['finished_zone_act_mask']}, S/T/K={pp_info['finished_by_char_masks']})"
        )
        if pp_info["finished_zone_acts_corrupted_by_v26_bug"]:
            print("  WARNING:        FinishedZoneActs corrupted by S3AIR v26.03.28.0 bug (PlayerProgress.cpp:161)!")
        print(f"  Secrets ({len(pp_info['unlocked_secrets'])}):   {', '.join(pp_info['unlocked_secrets']) or '(none)'}")
        print(f"  Achievements ({len(pp_info['achievements_unlocked'])}):")
        for a in pp_info["achievements_unlocked"]:
            print(f"    - [{a['id']}] {a['name']}")

    if bs_stage is not None:
        print(f"\nBlue Sphere:    Stage {bs_stage}")
    if profile.extra_persistent:
        print(f"\nExtra/Mod Data: { {k: list(v.keys()) for k, v in profile.extra_persistent.items()} }")

    for w in profile.warnings:
        print(f"WARNING: {w}", file=sys.stderr)
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    ok_all = True
    for d in args.dirs:
        p = Path(d)
        try:
            prof = load_profile_dir(p)
            active_slots = sum(1 for s in prof.save_slots if not s.is_empty)
            n_ach = len(prof.player_progress.achievements) if prof.player_progress else 0
            bug = bool(prof.player_progress and prof.player_progress.finished_zone_acts_corrupted_by_v26_bug)
            status = "WARN_V26BUG" if bug else ("WARN" if prof.warnings else "OK")
            if bug:
                ok_all = False
            print(
                f"[{status:11s}] {p} (plat={prof.detected_platform}, fmt={prof.detected_format}, "
                f"slots={active_slots}/8, achievements={n_ach}, rom={'OK' if prof.rom_valid else ('BAD' if prof.rom_valid is False else 'none')})"
            )
            for w in prof.warnings:
                print(f"              WARNING: {w}", file=sys.stderr)
        except Exception as exc:
            ok_all = False
            print(f"[INVALID    ] {p} -> {exc}", file=sys.stderr)
    return 0 if ok_all else 1


def _cmd_convert(args: argparse.Namespace) -> int:
    res = convert_profile_dir(
        args.input_dir,
        args.output_dir,
        target_platform=args.to,
        target_format=args.format,
        include_settings=not args.no_settings,
        include_input_settings=args.include_input,
        include_rom=args.include_rom,
        include_mods=args.include_mods,
        include_timeattack=not args.no_timeattack,
        include_savestates=not args.no_savestates,
        merge_target_settings_path=args.merge_settings,
    )
    # Re-load output directory to verify structural integrity!
    verified = load_profile_dir(res.output_dir)
    active_slots = sum(1 for s in verified.save_slots if not s.is_empty)
    n_ach = len(verified.player_progress.achievements) if verified.player_progress else 0

    print(
        f"Converted {args.input_dir} ({res.source_profile.detected_platform}/{res.source_profile.detected_format}) "
        f"-> {res.output_dir} ({res.target_platform}/{args.format})"
    )
    print(f"  Verified: {active_slots}/8 active save slot(s), {n_ach} achievement(s), {len(res.files_written)} file(s) written:")
    for rel in res.files_written:
        print(f"    - {rel}")
    if args.verbose:
        for n in res.notes:
            print(f"  NOTE: {n}")
    for w in res.warnings:
        print(f"  WARNING: {w}", file=sys.stderr)
    return 0


def _cmd_adb_push(args: argparse.Namespace) -> int:
    adb = _find_adb()
    if not adb:
        print("Error: adb executable not found on PATH or standard SDK locations.", file=sys.stderr)
        return 1
    src_dir = Path(args.source_dir)
    if not src_dir.is_dir():
        print(f"Error: source directory does not exist: {src_dir}", file=sys.stderr)
        return 1

    # Check connected device
    dev_out = subprocess.run([adb, "devices"], capture_output=True, text=True, check=True).stdout
    devs = [ln for ln in dev_out.splitlines()[1:] if "\tdevice" in ln]
    if not devs:
        print("Error: no Android device connected via adb.", file=sys.stderr)
        return 1

    # Optional backup before pushing
    if args.backup_dir:
        bk = Path(args.backup_dir)
        bk.mkdir(parents=True, exist_ok=True)
        subprocess.run([adb, "pull", f"{ANDROID_APP_DATA_PATH}/.", str(bk)], check=False)
        print(f"Backed up existing device files to {bk}")

    subprocess.run([adb, "shell", "am", "force-stop", ANDROID_PACKAGE_ID], check=False)
    subprocess.run([adb, "shell", "mkdir", "-p", f"{ANDROID_APP_DATA_PATH}/storage"], check=True)
    for item in sorted(src_dir.rglob("*")):
        if not item.is_file():
            continue
        rel = item.relative_to(src_dir).as_posix()
        remote = f"{ANDROID_APP_DATA_PATH}/{rel}"
        parent = str(Path(remote).parent).replace("\\", "/")
        subprocess.run([adb, "shell", "mkdir", "-p", parent], check=True)
        subprocess.run([adb, "push", str(item), remote], check=True)
    print(f"Pushed converted profile from {src_dir} -> {ANDROID_APP_DATA_PATH}")
    return 0


def _cmd_adb_pull(args: argparse.Namespace) -> int:
    adb = _find_adb()
    if not adb:
        print("Error: adb executable not found on PATH or standard SDK locations.", file=sys.stderr)
        return 1
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run([adb, "pull", f"{ANDROID_APP_DATA_PATH}/.", str(out_dir)], check=True)
    print(f"Pulled Android Sonic 3 A.I.R. files to {out_dir}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="s3air-convert",
        description="Bidirectional Sonic 3 A.I.R. save converter & inspector (PC <-> Android, Legacy v22-v24 <-> Modern v24.12+/v26+).",
    )
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    # inspect
    p_insp = sub.add_parser("inspect", help="Inspect a Sonic 3 A.I.R. save directory (legacy or modern storage/).")
    p_insp.add_argument("path", help="Path to Sonic3AIR AppData / files directory")
    p_insp.add_argument("--json", action="store_true", help="Emit JSON output")
    p_insp.set_defaults(func=_cmd_inspect)

    # verify
    p_ver = sub.add_parser("verify", help="Verify structure, ROM checksum, and integrity of one or more save directories.")
    p_ver.add_argument("dirs", nargs="+", help="Save directory path(s) to verify")
    p_ver.set_defaults(func=_cmd_verify)

    # convert
    p_conv = sub.add_parser("convert", help="Convert a Sonic 3 A.I.R. save directory (PC <-> Android, Legacy <-> Modern).")
    p_conv.add_argument("input_dir", help="Source Sonic3AIR save directory")
    p_conv.add_argument("output_dir", help="Destination directory for converted save profile")
    p_conv.add_argument(
        "--to",
        choices=["auto", "android", "pc"],
        default="auto",
        help="Target platform (default: auto-flip pc <-> android)",
    )
    p_conv.add_argument(
        "--format",
        choices=["auto", "modern_2603", "modern_2608", "legacy", "universal"],
        default="auto",
        help=(
            "Target save schema: modern_2603 (v26.03.28.0 stable storage/, default), "
            "modern_2608 (v26.08+ nested Display/ScreenFilter), "
            "legacy (v22.x-v24.02 flat files), or universal (works on ALL versions v22-v26+)"
        ),
    )
    p_conv.add_argument("--no-settings", action="store_true", help="Do not write settings.json")
    p_conv.add_argument("--include-input", action="store_true", help="Also copy settings_input.json (off by default across platforms)")
    p_conv.add_argument("--include-rom", action="store_true", help="Also copy verified Sonic_Knuckles_wSonic3.bin ROM")
    p_conv.add_argument("--include-mods", action="store_true", help="Also copy mods/ folder contents")
    p_conv.add_argument("--no-timeattack", action="store_true", help="Skip copying timeattack/ records & ghosts")
    p_conv.add_argument("--no-savestates", action="store_true", help="Skip copying savestates/")
    p_conv.add_argument("--merge-settings", help="Optional target device settings.json to preserve VirtualGamepad/Display/RomPath")
    p_conv.add_argument("-v", "--verbose", action="store_true", help="Print detailed conversion notes")
    p_conv.set_defaults(func=_cmd_convert)

    # adb-push
    p_push = sub.add_parser("adb-push", help="Push a converted save directory to a connected Android device via adb.")
    p_push.add_argument("source_dir", help="Local converted save directory to push")
    p_push.add_argument(
        "--backup-dir",
        default=f"device_backup_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}",
        help="Backup existing device files here before pushing (pass '' to skip)",
    )
    p_push.set_defaults(func=_cmd_adb_push)

    # adb-pull
    p_pull = sub.add_parser("adb-pull", help="Pull Sonic 3 A.I.R. save files from a connected Android device via adb.")
    p_pull.add_argument("output_dir", help="Local directory to store pulled device files")
    p_pull.set_defaults(func=_cmd_adb_pull)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (FormatError, ConversionError, FileNotFoundError, subprocess.CalledProcessError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
