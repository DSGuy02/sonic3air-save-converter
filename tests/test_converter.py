"""Comprehensive zero-dependency unittest suite for sonic3air-save-converter."""
from __future__ import annotations

import json
import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from sonic3air_save_converter.binary import (
    FormatError,
    inspect_savestate,
    inspect_timeattack_rec,
    murmur2_64a,
    pack_emeralds_word,
    parse_oxy_pdata,
    parse_player_progress_legacy,
    serialize_achievements_payload,
    serialize_oxy_pdata,
    serialize_player_progress_legacy,
    serialize_secrets_payload,
    unpack_emeralds_word,
    verify_rom_file,
)
from sonic3air_save_converter.constants import (
    ANDROID_APP_DATA_PATH,
    ROM_EXPECTED_MURMUR2_64,
    ROM_FILENAME,
)
from sonic3air_save_converter.converter import convert_profile_dir, load_profile_dir
from sonic3air_save_converter.settings import convert_settings_json

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CLI_BIN = PROJECT_ROOT / "bin" / "s3air-convert"
USER_S3AIR_DIR = Path(
    os.environ.get("S3AIR_FIXTURE_DIR", PROJECT_ROOT.parent.parent / "resources" / "Sonic3AIR")
)
HAS_USER_S3AIR = USER_S3AIR_DIR.exists()


class TestBinaryPrimitives(unittest.TestCase):
    def test_oxy_pdata_roundtrip_and_errors(self):
        entries = {"SRAM_Saveslots": b"\x01\x02\x03\x04" * 20, "ModKey": b"hello world"}
        raw = serialize_oxy_pdata(entries)
        self.assertEqual(raw[:9], b"OXY.PDATA")
        self.assertEqual(parse_oxy_pdata(raw), entries)

        with self.assertRaises(FormatError):
            parse_oxy_pdata(b"BAD.MAGIC" + raw[9:])
        with self.assertRaises(FormatError):
            parse_oxy_pdata(raw[:-3])
        with self.assertRaises(FormatError):
            parse_oxy_pdata(raw + b"\x00")

    def test_emerald_bitpacking_matches_fn00da1e(self):
        self.assertEqual(unpack_emeralds_word(0x0000), [0, 0, 0, 0, 0, 0, 0])
        self.assertEqual(unpack_emeralds_word(0x4000), [1, 0, 0, 0, 0, 0, 0])
        self.assertEqual(unpack_emeralds_word(0x5554), [1, 1, 1, 1, 1, 1, 1])
        self.assertEqual(unpack_emeralds_word(0xFFFC), [3, 3, 3, 3, 3, 3, 3])
        mixed = [0, 1, 2, 3, 1, 0, 3]
        self.assertEqual(unpack_emeralds_word(pack_emeralds_word(mixed)), mixed)

    @unittest.skipUnless(
        (USER_S3AIR_DIR / ROM_FILENAME).exists(),
        "Sonic 3 & Knuckles ROM fixture not found (set S3AIR_FIXTURE_DIR)",
    )
    def test_verify_user_rom_murmur2_64a(self):
        rom = USER_S3AIR_DIR / ROM_FILENAME
        ok, msg = verify_rom_file(rom)
        self.assertTrue(ok, msg)
        self.assertEqual(murmur2_64a(rom.read_bytes()), ROM_EXPECTED_MURMUR2_64)


@unittest.skipUnless(HAS_USER_S3AIR, "Sonic 3 A.I.R. save fixture not found (set S3AIR_FIXTURE_DIR)")
class TestUserPcProfileParsing(unittest.TestCase):
    def test_parse_user_pc_profile(self):
        prof = load_profile_dir(USER_S3AIR_DIR)
        self.assertEqual(prof.detected_platform, "pc")
        self.assertEqual(prof.detected_format, "legacy")
        self.assertEqual(prof.detected_game_version, "22.09.10.0")
        self.assertTrue(prof.rom_valid)
        self.assertEqual(len(prof.save_slots), 8)

        # Slot 1: Sonic & Tails, Clear (All Super), 7 Super Emeralds, 34 lives, 9 cont, 22,200 score
        s1 = prof.save_slots[0]
        self.assertFalse(s1.is_empty)
        self.assertEqual(s1.completion_state, 3)
        self.assertEqual(s1.characters, 0)
        self.assertEqual(s1.chaos_emeralds, 7)
        self.assertEqual(s1.super_emeralds, 7)
        self.assertEqual(s1.lives, 34)
        self.assertEqual(s1.continues, 9)
        self.assertEqual(s1.score, 22200)

        # Slot 2: Tails, AIZ, 1 Chaos Emerald
        s2 = prof.save_slots[1]
        self.assertFalse(s2.is_empty)
        self.assertEqual(s2.characters, 2)
        self.assertEqual(s2.chaos_emeralds, 1)
        self.assertEqual(s2.super_emeralds, 0)

        # Slot 3: Knuckles & Tails, AIZ, 1 Chaos Emerald
        s3 = prof.save_slots[2]
        self.assertFalse(s3.is_empty)
        self.assertEqual(s3.characters, 4)
        self.assertEqual(s3.chaos_emeralds, 1)

        # Slots 4-8 empty
        self.assertTrue(all(s.is_empty for s in prof.save_slots[3:]))

        # PlayerProgress
        pp = prof.player_progress
        self.assertIsNotNone(pp)
        self.assertEqual(pp.finished_zone_act, 0x0057FFFF)
        self.assertEqual(pp.finished_zone_act_by_char, [0x0057FFFF, 0, 0])
        self.assertEqual(pp.unlocked_secrets, 0x01000003)
        self.assertEqual(sorted(pp.achievements.keys()), [0x0010, 0x0011, 0x0020, 0x1401, 0x1601])
        self.assertFalse(pp.finished_zone_acts_corrupted_by_v26_bug)


@unittest.skipUnless(HAS_USER_S3AIR, "Sonic 3 A.I.R. save fixture not found (set S3AIR_FIXTURE_DIR)")
class TestBidirectionalConversion(unittest.TestCase):
    def test_pc_legacy_to_android_modern_2603_and_roundtrip_back_to_pc_legacy(self):
        orig = load_profile_dir(USER_S3AIR_DIR)
        with tempfile.TemporaryDirectory() as tmp:
            and_dir = Path(tmp) / "android_v2603"
            pc_rt_dir = Path(tmp) / "pc_legacy_rt"

            # 1. PC Legacy -> Android Modern v26.03
            res1 = convert_profile_dir(USER_S3AIR_DIR, and_dir, target_platform="android", target_format="modern_2603")
            self.assertEqual(res1.warnings, [])
            self.assertTrue((and_dir / "storage/s3air_saveslots.bin").is_file())
            self.assertTrue((and_dir / "storage/s3air_achievements.bin").is_file())
            self.assertTrue((and_dir / "storage/s3air_unlocks.bin").is_file())
            self.assertTrue((and_dir / "storage/legacy_sram.bin").is_file())
            self.assertTrue((and_dir / "settings.json").is_file())
            # PC settings_input.json excluded by default across platforms
            self.assertFalse((and_dir / "settings_input.json").exists())

            # Verify storage/s3air_unlocks.bin has exact 16-byte FinishedZoneActs (NOT corrupted by v26 bug!)
            unlocks = parse_oxy_pdata((and_dir / "storage/s3air_unlocks.bin").read_bytes())
            self.assertEqual(len(unlocks["FinishedZoneActs"]), 16)
            self.assertEqual(struct.unpack("<4I", unlocks["FinishedZoneActs"]), (0x0057FFFF, 0x0057FFFF, 0, 0))
            self.assertEqual(struct.unpack("<I", unlocks["Secrets"])[0], 0x01000003)

            # Verify Android settings.json sanitization & schema upgrade
            and_settings = json.loads((and_dir / "settings.json").read_text())
            self.assertNotIn("GameExePath", and_settings)
            self.assertEqual(and_settings["RomPath"], f"{ANDROID_APP_DATA_PATH}/{ROM_FILENAME}")
            self.assertEqual(and_settings["Fullscreen"], 2)
            self.assertEqual(and_settings["GameServer"]["ServerAddress"], "gameserver.sonic3air.org")
            self.assertEqual(and_settings["GameSettings"]["SETTING_FIX_GLITCHES"], 2)
            self.assertEqual(and_settings["Audio"]["ActiveSoundtrack"], 1)
            self.assertIn("Input", and_settings)

            # Reload converted Android directory
            and_prof = load_profile_dir(and_dir)
            self.assertEqual(and_prof.detected_platform, "android")
            self.assertEqual(and_prof.detected_format, "modern_2603")
            self.assertEqual(and_prof.sram_saveslots, orig.sram_saveslots)
            self.assertEqual(and_prof.sram_saveslots_ext, orig.sram_saveslots_ext)
            self.assertEqual(and_prof.player_progress.finished_zone_act, orig.player_progress.finished_zone_act)
            self.assertEqual(and_prof.player_progress.unlocked_secrets, orig.player_progress.unlocked_secrets)
            self.assertEqual(and_prof.player_progress.achievements, orig.player_progress.achievements)
            self.assertFalse(and_prof.player_progress.finished_zone_acts_corrupted_by_v26_bug)

            # 2. Android Modern v26.03 -> PC Legacy round-trip
            res2 = convert_profile_dir(and_dir, pc_rt_dir, target_platform="pc", target_format="legacy")
            self.assertEqual(res2.warnings, [])
            self.assertTrue((pc_rt_dir / "persistentdata.bin").is_file())
            self.assertTrue((pc_rt_dir / "sram.bin").is_file())
            self.assertTrue((pc_rt_dir / "playerprogress.bin").is_file())
            self.assertFalse((pc_rt_dir / "storage").exists())

            rt_prof = load_profile_dir(pc_rt_dir)
            self.assertEqual(rt_prof.sram_saveslots, orig.sram_saveslots)
            self.assertEqual(rt_prof.sram_saveslots_ext, orig.sram_saveslots_ext)
            self.assertEqual((pc_rt_dir / "sram.bin").read_bytes(), (USER_S3AIR_DIR / "sram.bin").read_bytes())
            self.assertEqual(rt_prof.player_progress.finished_zone_act, orig.player_progress.finished_zone_act)
            self.assertEqual(rt_prof.player_progress.finished_zone_act_by_char, orig.player_progress.finished_zone_act_by_char)
            self.assertEqual(rt_prof.player_progress.unlocked_secrets, orig.player_progress.unlocked_secrets)
            self.assertEqual(rt_prof.player_progress.achievements, orig.player_progress.achievements)

            pc_settings = json.loads((pc_rt_dir / "settings.json").read_text())
            self.assertNotIn("RomPath", pc_settings)  # Cleared Android RomPath
            self.assertEqual(pc_settings["ActiveSoundtrack"], 1)
            self.assertIn("Audio_MusicVolume", pc_settings)

    def test_universal_format_has_both_modern_and_legacy_layers(self):
        with tempfile.TemporaryDirectory() as tmp:
            uni_dir = Path(tmp) / "android_universal"
            convert_profile_dir(USER_S3AIR_DIR, uni_dir, target_platform="android", target_format="universal")
            # Both legacy root files AND modern storage/ files present and consistent
            for rel in (
                "persistentdata.bin",
                "sram.bin",
                "playerprogress.bin",
                "settings.json",
                "storage/s3air_saveslots.bin",
                "storage/s3air_achievements.bin",
                "storage/s3air_unlocks.bin",
                "storage/legacy_sram.bin",
            ):
                self.assertTrue((uni_dir / rel).is_file(), f"Missing {rel}")

            prof = load_profile_dir(uni_dir)
            self.assertEqual(prof.detected_format, "modern_2603")
            self.assertEqual(prof.player_progress.finished_zone_act, 0x0057FFFF)
            self.assertFalse(prof.player_progress.finished_zone_acts_corrupted_by_v26_bug)

    def test_modern_2608_settings_and_merge_preserves_android_virtual_gamepad(self):
        existing_android_settings = {
            "GameVersion": "26.03.28.0",
            "RomPath": "/storage/emulated/0/Android/data/org.eukaryot.sonic3air/files/Sonic_Knuckles_wSonic3.bin",
            "RenderMethod": "opengl-soft",
            "VirtualGamepad": {
                "Opacity": 0.55,
                "DPadPosX": 42,
                "DPadPosY": -18,
                "DPadSize": 115,
                "ButtonsPosX": -30,
                "ButtonsPosY": 12,
                "ButtonsSize": 110,
                "StartPosX": 0,
                "StartPosY": 0,
                "GameRecPosX": 0,
                "GameRecPosY": 0,
            },
        }
        src = json.loads((USER_S3AIR_DIR / "settings.json").read_text())
        src["Filtering"] = 5  # HQx variant 1

        out_2608, _ = convert_settings_json(src, "android", "modern_2608", base_target_settings=existing_android_settings)
        self.assertEqual(out_2608["Display"]["RenderMethod"], "opengl-soft")
        self.assertEqual(out_2608["Display"]["Fullscreen"], 2)
        self.assertEqual(out_2608["ScreenFilter"]["FilterName"], "hqx")
        self.assertEqual(out_2608["ScreenFilter"]["HQxVariant"], 1)
        self.assertEqual(out_2608["VirtualGamepad"]["DPadPosX"], 42)
        self.assertEqual(out_2608["RomPath"], existing_android_settings["RomPath"])

        # Round-trip Filtering back to legacy -> still 5
        out_leg, _ = convert_settings_json(out_2608, "pc", "legacy")
        self.assertEqual(out_leg["Filtering"], 5)

    def test_competition_bluesphere_mods_timeattack_savestates_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "rich_modern"
            leg = Path(tmp) / "rich_legacy"
            rt = Path(tmp) / "rich_modern_rt"
            (src / "storage" / "cool_mod").mkdir(parents=True)
            (src / "timeattack").mkdir(parents=True)
            (src / "savestates").mkdir(parents=True)

            comp_data = bytes(range(80))
            bs_data = struct.pack(">I", 42)  # Stage 43
            mod_payload = b"MOD_SAVE_DATA_1234"

            (src / "storage/s3air_saveslots.bin").write_bytes(
                serialize_oxy_pdata(
                    {
                        "SRAM_Saveslots": (USER_S3AIR_DIR / "sram.bin").read_bytes(),
                        "SRAM_SaveslotsExt": bytes(256),
                    }
                )
            )
            (src / "storage/s3air_competitionmode.bin").write_bytes(
                serialize_oxy_pdata({"SRAM_CompetitionRecords": comp_data})
            )
            (src / "storage/s3air_bluesphere.bin").write_bytes(
                serialize_oxy_pdata({"SRAM_BlueSphereProgress": bs_data})
            )
            (src / "storage/cool_mod/progress.bin").write_bytes(
                serialize_oxy_pdata({"CustomKey": mod_payload})
            )
            # Valid Time Attack GRC2 .rec and Oxygen v7 savestate
            (src / "timeattack/zone01_aiz1_sonic.json").write_text('{"Records":[]}', encoding="utf-8")
            (src / "timeattack/zone01_aiz1_sonic.rec").write_bytes(b"GRC226.03.28.0\x00\x00")
            (src / "savestates/slot0.state").write_bytes(b"Oxygen_State__\x00" + b"\x07" + b"\x00" * 32)

            ok_rec, _ = inspect_timeattack_rec(src / "timeattack/zone01_aiz1_sonic.rec")
            ok_st, _ = inspect_savestate(src / "savestates/slot0.state")
            self.assertTrue(ok_rec)
            self.assertTrue(ok_st)

            # Modern -> Legacy -> Modern round-trip
            convert_profile_dir(src, leg, target_platform="pc", target_format="legacy")
            self.assertEqual(len((leg / "sram.bin").read_bytes()), 84)  # 80B slots + 4B Blue Sphere

            convert_profile_dir(leg, rt, target_platform="android", target_format="modern_2603")
            rt_prof = load_profile_dir(rt)
            self.assertEqual(rt_prof.sram_competition, comp_data)
            self.assertEqual(rt_prof.sram_bluesphere, bs_data)
            self.assertEqual(rt_prof.extra_persistent["persistentdata"]["CustomKey"], mod_payload)
            self.assertEqual(len(rt_prof.timeattack_files), 2)
            self.assertEqual(len(rt_prof.savestate_files), 1)

    def test_detect_and_repair_v26_finished_zone_acts_bug(self):
        """Verify detection & auto-repair of upstream S3AIR v26.03.28.0 PlayerProgress.cpp:161 bug."""
        orig_pp = parse_player_progress_legacy((USER_S3AIR_DIR / "playerprogress.bin").read_bytes())
        ach_bytes = serialize_achievements_payload(orig_pp.achievements)
        sec_bytes = serialize_secrets_payload(orig_pp.unlocked_secrets)

        with tempfile.TemporaryDirectory() as tmp:
            buggy = Path(tmp) / "buggy_v26"
            (buggy / "storage").mkdir(parents=True)
            (buggy / "storage/s3air_achievements.bin").write_bytes(
                serialize_oxy_pdata({"Achievements": ach_bytes})
            )
            # Simulate upstream bug: FinishedZoneActs erroneously contains ach_bytes (44 B instead of 16 B)
            (buggy / "storage/s3air_unlocks.bin").write_bytes(
                serialize_oxy_pdata({"Secrets": sec_bytes, "FinishedZoneActs": ach_bytes})
            )

            # Without backup: detected & flagged cleanly
            p_bad = load_profile_dir(buggy)
            self.assertTrue(p_bad.player_progress.finished_zone_acts_corrupted_by_v26_bug)
            self.assertTrue(any("PlayerProgress.cpp:161" in w for w in p_bad.warnings))

            # With playerprogress.bin.backup (which S3AIR itself leaves behind after migration!): auto-repaired!
            (buggy / "playerprogress.bin.backup").write_bytes(serialize_player_progress_legacy(orig_pp))
            p_fixed = load_profile_dir(buggy)
            self.assertFalse(p_fixed.player_progress.finished_zone_acts_corrupted_by_v26_bug)
            self.assertEqual(p_fixed.player_progress.finished_zone_act, 0x0057FFFF)
            self.assertEqual(p_fixed.player_progress.finished_zone_act_by_char, [0x0057FFFF, 0, 0])


@unittest.skipUnless(HAS_USER_S3AIR, "Sonic 3 A.I.R. save fixture not found (set S3AIR_FIXTURE_DIR)")
class TestCliEndToEnd(unittest.TestCase):
    def test_cli_inspect_convert_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out_android"
            r_insp = subprocess.run(
                [str(CLI_BIN), "inspect", "--json", str(USER_S3AIR_DIR)],
                capture_output=True,
                text=True,
                check=True,
            )
            info = json.loads(r_insp.stdout)
            self.assertEqual(info["detected_platform"], "pc")
            self.assertEqual(info["detected_format"], "legacy")
            self.assertTrue(info["rom_valid"])
            self.assertEqual(len(info["player_progress"]["achievements_unlocked"]), 5)

            r_conv = subprocess.run(
                [str(CLI_BIN), "convert", str(USER_S3AIR_DIR), str(out_dir), "--to", "android", "--format", "modern_2603", "-v"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("storage/s3air_saveslots.bin", r_conv.stdout)
            self.assertIn("storage/s3air_unlocks.bin", r_conv.stdout)

            r_ver = subprocess.run(
                [str(CLI_BIN), "verify", str(USER_S3AIR_DIR), str(out_dir)],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertEqual(r_ver.stdout.count("[OK"), 2)


if __name__ == "__main__":
    unittest.main()
