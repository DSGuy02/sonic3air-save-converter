"""Official format constants, IDs, and lookup tables from Eukaryot/sonic3air."""
from __future__ import annotations

# Official Steam Sonic 3 & Knuckles ROM profile (ConfigurationImpl.cpp)
ROM_FILENAME = "Sonic_Knuckles_wSonic3.bin"
ROM_EXPECTED_SIZE = 0x400000  # 4,194,304 bytes
ROM_EXPECTED_MURMUR2_64 = 0x344983FFCFEFF8CB

# Android package & storage paths (build.gradle & EngineMain.cpp)
ANDROID_PACKAGE_ID = "org.eukaryot.sonic3air"
ANDROID_APP_DATA_PATH = "/sdcard/Android/data/org.eukaryot.sonic3air/files"

# Oxygen Engine PersistentData container (PersistentDataFormat.txt & PersistentData.cpp)
OXY_PDATA_MAGIC = b"OXY.PDATA"
OXY_PDATA_VERSION = 0x0100
OXY_PDATA_MAX_ENTRY_SIZE = 0x100000  # 1 MiB

# Legacy playerprogress.bin container (PlayerProgress.cpp)
PLAYER_PROGRESS_MAGIC = b"S3AIRPGR"
PLAYER_PROGRESS_MIN_VERSION = 0x0100
PLAYER_PROGRESS_VERSION = 0x0101

# GameRecorder / Time Attack recording magic headers (GameRecorder.cpp)
GAMEREC_MAGICS = (b"GRC0", b"GRC1", b"GRC2")

# Oxygen save state magic headers (SaveStateSerializer.cpp)
SAVESTATE_MAGIC_OXYGEN = b"Oxygen_State__\x00"[:15]  # 15 bytes + 1-byte version (1..7)
SAVESTATE_MAGIC_LEGACY = b"AIR Standalone\x00"[:15]
SAVESTATE_MAGIC_GENSX = b"Gensx State 1.0\x00"
SAVESTATE_MAX_VERSION = 7

# SRAM / PersistentData sizes
SRAM_SAVESLOTS_SIZE = 0x50       # 80 bytes (8 slots x 10 bytes)
SRAM_SAVESLOTS_EXT_SIZE = 0x100  # 256 bytes (8 slots x 32 bytes)
SRAM_COMPETITION_SIZE = 0x50     # 80 bytes (5 zones x 16 bytes)
SRAM_BLUESPHERE_SIZE = 0x04      # 4 bytes (u32 BE stage index)
FINISHED_ZONE_ACTS_SIZE = 16     # 4 x u32 LE (all, sonic, tails, knuckles)
SECRETS_SIZE = 4                 # 1 x u32 LE bitmask

# Modern storage/ file routing table (saveslots.lemon, bluespheregame.lemon, PlayerProgress.cpp)
# Maps canonical key name -> storage file stem (without .bin)
CANONICAL_STORAGE_FILE_FOR_KEY: dict[str, str] = {
    "SRAM_Saveslots": "s3air_saveslots",
    "SRAM_SaveslotsExt": "s3air_saveslots",
    "SRAM_CompetitionRecords": "s3air_competitionmode",
    "SRAM_BlueSphereProgress": "s3air_bluesphere",
    "Achievements": "s3air_achievements",
    "Secrets": "s3air_unlocks",
    "FinishedZoneActs": "s3air_unlocks",
    "sram": "legacy_sram",
}

# Character IDs in upper nibble of slot byte +0x02 (defines_global.lemon)
CHARACTER_NAMES: dict[int, str] = {
    0: "Sonic & Tails",
    1: "Sonic",
    2: "Tails",
    3: "Knuckles",
    4: "Knuckles & Tails",
}

# Completion state in slot byte +0x00
SLOT_STATE_NAMES: dict[int, str] = {
    0: "In Progress",
    1: "Clear (No Emeralds)",
    2: "Clear (All Chaos Emeralds)",
    3: "Clear (All Super Emeralds)",
}

# Apparent zone index stored in slot byte +0x03 (saveslots.lemon / SharedDatabase.cpp)
SLOT_ZONE_NAMES: tuple[str, ...] = (
    "Angel Island Zone (AIZ)",
    "Hydrocity Zone (HCZ)",
    "Marble Garden Zone (MGZ)",
    "Carnival Night Zone (CNZ)",
    "IceCap Zone (ICZ)",
    "Launch Base Zone (LBZ)",
    "Mushroom Hill Zone (MHZ)",
    "Flying Battery Zone (FBZ)",
    "Sandopolis Zone (SOZ)",
    "Lava Reef Zone (LRZ)",
    "Hidden Palace Zone (HPZ)",
    "Sky Sanctuary Zone (SSZ)",
    "Death Egg Zone (DEZ)",
    "Doomsday Zone (DDZ)",
    "Completed",
)

# Competition mode zones (0xffffe600 + zone * 0x10)
COMPETITION_ZONES: tuple[str, ...] = (
    "Azure Lake (ALZ)",
    "Balloon Park (BPZ)",
    "Desert Palace (DPZ)",
    "Chrome Gadget (CGZ)",
    "Endless Mine (EMZ)",
)
COMPETITION_CHARS: dict[int, str] = {
    0: "Sonic",
    1: "Tails",
    2: "Knuckles",
}

# Official Achievements (SharedDatabase.h & SharedDatabase.cpp)
ACHIEVEMENTS: dict[int, str] = {
    0x0001: "Attracted to shiny things (300 rings)",
    0x0002: "Double dose of stars (Double invincibility)",
    0x0010: "Old-fashioned life insurance (5 continues)",
    0x0011: "Going Hyper (All 14 emeralds & Hyper form)",
    0x0012: "Score millionaire (1,000,000 points)",
    0x0013: "Electrofishing (Electrocute underwater enemy)",
    0x0020: "Longplay (Beat the game)",
    0x0101: "Bursting through the jungle (AIZ1 Time Attack < 45s)",
    0x0301: "Attracted to giant shiny things (6 giant rings in MGZ1)",
    0x0501: "Greedy snowboarder (50 rings in ICZ1 snowboarding)",
    0x0502: "Once see the sunrise (ICZ1 upper boss with Knuckles)",
    0x0601: "Fluffy fur must not get wet (LBZ2 dry run)",
    0x0701: "Display smasher (18 monitors in MHZ1 with Knuckles)",
    0x0801: "Squirrels on a plane (Free 35 animals in FBZ1)",
    0x0C01: "No touchy (SSZ Mecha Sonic decoys)",
    0x1401: "Is there an exit up there (Top of Glowing Spheres)",
    0x1501: "Jackpot (Slot Machines jackpot)",
    0x1601: "Tidied up the place (Blue Spheres Perfect)",
}

# Official Secrets bit indices in mUnlockedSecrets (SharedDatabase.h)
SECRETS: dict[int, str] = {
    0x00: "Knuckles & Tails Mode",
    0x01: "Sonic Drop Dash",
    0x02: "Debug Mode",
    0x03: "Sonic Super Peel-Out",
    0x04: "Blue Sphere Game",
    0x10: "Level Select",
    0x11: "Sonic & Knuckles Title Screen",
    0x12: "Game Speed Setting",
    0x18: "Doomsday Zone",
}

# Zone/Act bit indices in mFinishedZoneAct: bitNumber = (zoneAndAct >> 7) + (zoneAndAct & 1)
# (Game.cpp::onZoneActCompleted & SharedDatabase.cpp zone internal indices)
FINISHED_ZONE_ACT_BITS: dict[int, str] = {
    0: "AIZ 1",
    1: "AIZ 2",
    2: "HCZ 1",
    3: "HCZ 2",
    4: "MGZ 1",
    5: "MGZ 2",
    6: "CNZ 1",
    7: "CNZ 2",
    8: "FBZ 1",
    9: "FBZ 2",
    10: "ICZ 1",
    11: "ICZ 2",
    12: "LBZ 1",
    13: "LBZ 2",
    14: "MHZ 1",
    15: "MHZ 2",
    16: "SOZ 1",
    17: "SOZ 2",
    18: "LRZ 1",
    19: "LRZ 2",
    20: "SSZ",
    22: "DEZ 1",
    23: "DEZ 2",
    24: "DDZ",
}

# Default build versions for emitted metadata
DEFAULT_VERSION_LEGACY = ("24.02.02.0", 0x24020200)
DEFAULT_VERSION_MODERN_2603 = ("26.03.28.0", 0x26032800)
DEFAULT_VERSION_MODERN_2608 = ("26.08.15.0", 0x26081500)
