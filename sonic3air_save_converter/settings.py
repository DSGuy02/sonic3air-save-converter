"""Sonic 3 A.I.R. settings.json parser, detector, and PC <-> Android / Legacy <-> Modern translator."""
from __future__ import annotations

import copy
from typing import Any

from .constants import (
    ANDROID_APP_DATA_PATH,
    DEFAULT_VERSION_LEGACY,
    DEFAULT_VERSION_MODERN_2603,
    DEFAULT_VERSION_MODERN_2608,
    ROM_FILENAME,
)
from .models import ProfileFormat, TargetPlatform

# Official legacy `Filtering` index -> modern `ScreenFilter` mapping (Configuration.cpp:549)
_LEGACY_UPSCALER_INDEX = [1, 1, 1, 2, 3, 3, 3]
_LEGACY_UPSCALER_NAME = ["", "pixel", "xbrz", "hqx"]


def detect_settings_platform(settings: dict[str, Any]) -> str:
    """Heuristically detect whether a settings.json came from PC or Android."""
    rom = str(settings.get("RomPath") or "")
    exe = str(settings.get("GameExePath") or "")
    combined = f"{rom} {exe}".lower()

    if "/android/data/org.eukaryot.sonic3air" in combined or "/storage/emulated/" in combined:
        return "android"
    if (
        ":\\" in rom
        or ":\\" in exe
        or exe.lower().endswith(".exe")
        or "/appdata/" in combined
        or "/home/" in combined
        or "/users/" in combined
    ):
        return "pc"
    return "unknown"


def detect_settings_format(settings: dict[str, Any]) -> ProfileFormat:
    """Detect whether settings.json uses legacy flat, v26.03 nested, or v26.08 nested layout."""
    if isinstance(settings.get("Display"), dict) or isinstance(settings.get("ScreenFilter"), dict):
        return "modern_2608"
    if isinstance(settings.get("Audio"), dict) or isinstance(settings.get("Input"), dict):
        return "modern_2603"
    return "legacy"


def _extract_canonical_settings(src: dict[str, Any]) -> dict[str, Any]:
    """Normalize any S3AIR settings.json (v22/v24 flat, v26.03, or v26.08) into a canonical dict."""
    audio_obj = src.get("Audio") if isinstance(src.get("Audio"), dict) else {}
    display_obj = src.get("Display") if isinstance(src.get("Display"), dict) else {}
    sf_obj = src.get("ScreenFilter") if isinstance(src.get("ScreenFilter"), dict) else {}
    input_obj = src.get("Input") if isinstance(src.get("Input"), dict) else {}

    # Audio
    master_vol = audio_obj.get("MasterVolume", src.get("Volume", 1.0))
    music_vol = audio_obj.get("MusicVolume", src.get("Audio_MusicVolume", 0.8))
    sound_vol = audio_obj.get("SoundVolume", src.get("Audio_SoundVolume", 0.8))
    sample_rate = audio_obj.get("SampleRate", 48000)
    active_soundtrack = audio_obj.get("ActiveSoundtrack", src.get("ActiveSoundtrack", 1))

    # Display
    render_method = display_obj.get("RenderMethod", src.get("RenderMethod", "auto"))
    fullscreen = display_obj.get("Fullscreen", src.get("Fullscreen", 0))
    display_index = display_obj.get("DisplayIndex", src.get("DisplayIndex", 0))
    frame_sync = display_obj.get("FrameSync", src.get("FrameSync", 1))
    upscaling = display_obj.get("Upscaling", src.get("Upscaling", 0))
    backdrop = display_obj.get("Backdrop", src.get("Backdrop", 0))
    perf_display = display_obj.get("PerformanceDisplay", src.get("PerformanceDisplay", 0))
    bg_blur = display_obj.get("BackgroundBlur", src.get("BackgroundBlur", 0))

    # ScreenFilter <-> legacy Filtering
    if sf_obj:
        sf_name = str(sf_obj.get("FilterName", "pixel"))
        sf_pixel = int(sf_obj.get("PixelVariant", 0))
        sf_hqx = int(sf_obj.get("HQxVariant", 0))
        scanlines = int(sf_obj.get("Scanlines", src.get("Scanlines", 0)))
        if sf_name == "xbrz":
            legacy_filtering = 3
        elif sf_name == "hqx":
            legacy_filtering = max(4, min(6, 4 + sf_hqx))
        else:
            legacy_filtering = max(0, min(2, sf_pixel))
    else:
        legacy_filtering = int(src.get("Filtering", 0))
        clamped = legacy_filtering if 0 <= legacy_filtering < len(_LEGACY_UPSCALER_INDEX) else 0
        uidx = _LEGACY_UPSCALER_INDEX[clamped]
        sf_name = _LEGACY_UPSCALER_NAME[uidx]
        sf_pixel = clamped if uidx == 1 else 0
        sf_hqx = (clamped - 4) if uidx == 3 else 0
        scanlines = int(src.get("Scanlines", 0))

    # Input
    pref_gp = [
        input_obj.get(f"PreferredGamepadPlayer{i}", src.get(f"PreferredGamepadPlayer{i}", ""))
        for i in range(1, 5)
    ]
    rumble = [
        input_obj.get(f"ControllerRumblePlayer{i}", src.get(f"ControllerRumblePlayer{i}", 1.0))
        for i in range(1, 5)
    ]
    auto_assign_gp = input_obj.get("AutoAssignGamepadPlayerIndex", src.get("AutoAssignGamepadPlayerIndex", 0))

    # GameServer
    gs = copy.deepcopy(src.get("GameServer")) if isinstance(src.get("GameServer"), dict) else {}
    if gs.get("ServerAddress") == "sonic3air.org":
        gs["ServerAddress"] = "gameserver.sonic3air.org"

    # GameSettings
    game_settings = copy.deepcopy(src.get("GameSettings")) if isinstance(src.get("GameSettings"), dict) else {}

    # Preserve extra/unknown keys (excluding keys we explicitly re-emit)
    known_flat = {
        "RomPath", "GameExePath", "GameVersion", "FailSafeMode", "PlatformFlags", "CleanupSettings",
        "Volume", "Audio_MusicVolume", "Audio_SoundVolume", "ActiveSoundtrack", "Audio",
        "RenderMethod", "UseSoftwareRenderer", "Fullscreen", "DisplayIndex", "FrameSync",
        "Upscaling", "Backdrop", "PerformanceDisplay", "BackgroundBlur", "Display",
        "Filtering", "Scanlines", "ScreenFilter",
        "PreferredGamepadPlayer1", "PreferredGamepadPlayer2", "PreferredGamepadPlayer3", "PreferredGamepadPlayer4",
        "ControllerRumblePlayer1", "ControllerRumblePlayer2", "ControllerRumblePlayer3", "ControllerRumblePlayer4",
        "AutoAssignGamepadPlayerIndex", "Input",
        "VirtualGamepad", "GamepadVisualStyle", "SimulationFrequency", "InstantTimeAttackRestart",
        "GameRecordingMode", "ScriptOptimizationLevel", "GameServer", "GameSettings", "ModSettings",
    }
    extra = {k: copy.deepcopy(v) for k, v in src.items() if k not in known_flat}

    return {
        "src_game_version": str(src.get("GameVersion") or ""),
        "rom_path": str(src.get("RomPath") or ""),
        "fail_safe_mode": bool(src.get("FailSafeMode", False)),
        "platform_flags": int(src.get("PlatformFlags", -1)),
        "master_vol": master_vol,
        "music_vol": music_vol,
        "sound_vol": sound_vol,
        "sample_rate": sample_rate,
        "active_soundtrack": active_soundtrack,
        "render_method": render_method,
        "fullscreen": fullscreen,
        "display_index": display_index,
        "frame_sync": frame_sync,
        "upscaling": upscaling,
        "backdrop": backdrop,
        "perf_display": perf_display,
        "bg_blur": bg_blur,
        "legacy_filtering": legacy_filtering,
        "sf_name": sf_name,
        "sf_pixel": sf_pixel,
        "sf_hqx": sf_hqx,
        "scanlines": scanlines,
        "pref_gp": pref_gp,
        "rumble": rumble,
        "auto_assign_gp": auto_assign_gp,
        "virtual_gamepad": copy.deepcopy(src.get("VirtualGamepad")) if isinstance(src.get("VirtualGamepad"), dict) else None,
        "gamepad_visual_style": src.get("GamepadVisualStyle"),
        "simulation_frequency": src.get("SimulationFrequency"),
        "instant_ta_restart": src.get("InstantTimeAttackRestart", 0),
        "game_recording_mode": src.get("GameRecordingMode", -1),
        "script_opt_level": src.get("ScriptOptimizationLevel", -1),
        "game_server": gs,
        "game_settings": game_settings,
        "mod_settings": copy.deepcopy(src.get("ModSettings")),
        "extra": extra,
    }


def convert_settings_json(
    src_settings: dict[str, Any],
    target_platform: TargetPlatform,
    target_format: ProfileFormat,
    base_target_settings: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Translate settings.json between PC <-> Android and Legacy <-> Modern schemas.

    If `base_target_settings` is provided (e.g., an existing settings.json already on the
    target Android/PC device), platform-specific hardware preferences (RomPath, Display,
    VirtualGamepad, Input preferred gamepads) are preserved from `base_target_settings`,
    while gameplay settings (`GameSettings`, `ActiveSoundtrack`, volumes, `ModSettings`,
    `InstantTimeAttackRestart`) are carried over from `src_settings`.
    """
    c = _extract_canonical_settings(src_settings)
    base_c = _extract_canonical_settings(base_target_settings) if base_target_settings else None
    notes: list[str] = []

    # Official S3AIR settings migration rules (ConfigurationImpl.cpp:151-170)
    src_ver = c["src_game_version"]
    if target_format != "legacy" and src_ver and src_ver < "22.12.17.0":
        if c["game_settings"].get("SETTING_FIX_GLITCHES") == 1:
            c["game_settings"]["SETTING_FIX_GLITCHES"] = 2
            notes.append("Upgraded SETTING_FIX_GLITCHES 1 -> 2 (matching S3AIR >= 22.12.17.0 default).")
    if "SETTING_TIME_ATTACK_GHOSTS" in c["game_settings"]:
        g = int(c["game_settings"]["SETTING_TIME_ATTACK_GHOSTS"])
        c["game_settings"]["SETTING_TIME_ATTACK_GHOSTS"] = 5 if g >= 5 else (3 if g >= 3 else (1 if g >= 1 else 0))

    # Platform-specific field sanitization
    if target_platform == "android":
        rom_path = (base_c["rom_path"] if (base_c and base_c["rom_path"]) else f"{ANDROID_APP_DATA_PATH}/{ROM_FILENAME}")
        fullscreen = 2  # FULLSCREEN_EXCLUSIVE (EngineMain.cpp:504)
        display_index = 0
        render_method = base_c["render_method"] if base_c else "auto"
        virtual_gamepad = (
            base_c["virtual_gamepad"]
            if (base_c and base_c["virtual_gamepad"])
            else {
                "Opacity": 0.80000001192092896,
                "DPadPosX": 0,
                "DPadPosY": 0,
                "DPadSize": 100,
                "ButtonsPosX": 0,
                "ButtonsPosY": 0,
                "ButtonsSize": 100,
                "StartPosX": 0,
                "StartPosY": 0,
                "GameRecPosX": 0,
                "GameRecPosY": 0,
            }
        )
        pref_gp = base_c["pref_gp"] if base_c else ["", "", "", ""]
        if c["rom_path"] and (":\\" in c["rom_path"] or c["rom_path"].lower().endswith(".bin")):
            notes.append(f"Sanitized PC RomPath -> Android path {rom_path!r} (stripped PC-only GameExePath).")
    else:
        # Targeting PC: clear Android-only RomPath so PC auto-discovers its local ROM
        if base_c and base_c["rom_path"]:
            rom_path = base_c["rom_path"]
        elif "/android/data/" in c["rom_path"].lower() or "/storage/emulated/" in c["rom_path"].lower():
            rom_path = ""
            notes.append("Cleared Android RomPath so PC auto-detects its local Sonic_Knuckles_wSonic3.bin.")
        else:
            rom_path = c["rom_path"]
        fullscreen = base_c["fullscreen"] if base_c else 0
        display_index = base_c["display_index"] if base_c else 0
        render_method = base_c["render_method"] if base_c else "auto"
        virtual_gamepad = base_c["virtual_gamepad"] if base_c else c["virtual_gamepad"]
        pref_gp = base_c["pref_gp"] if base_c else ["", "", "", ""]

    if target_format == "legacy":
        game_ver = DEFAULT_VERSION_LEGACY[0]
    elif target_format == "modern_2603":
        game_ver = DEFAULT_VERSION_MODERN_2603[0]
    else:
        game_ver = DEFAULT_VERSION_MODERN_2608[0]

    out: dict[str, Any] = {}
    out.update(c["extra"])
    out["CleanupSettings"] = 0
    out["FailSafeMode"] = c["fail_safe_mode"]
    out["GameVersion"] = game_ver
    out["PlatformFlags"] = -1
    if rom_path:
        out["RomPath"] = rom_path

    if target_format == "legacy":
        out["ActiveSoundtrack"] = c["active_soundtrack"]
        out["Audio_MusicVolume"] = c["music_vol"]
        out["Audio_SoundVolume"] = c["sound_vol"]
        out["Volume"] = c["master_vol"]
        out["RenderMethod"] = render_method
        out["Fullscreen"] = fullscreen
        out["DisplayIndex"] = display_index
        out["FrameSync"] = c["frame_sync"]
        out["Upscaling"] = c["upscaling"]
        out["Backdrop"] = c["backdrop"]
        out["Filtering"] = c["legacy_filtering"]
        out["Scanlines"] = c["scanlines"]
        out["BackgroundBlur"] = c["bg_blur"]
        out["PerformanceDisplay"] = c["perf_display"]
        out["PreferredGamepadPlayer1"] = pref_gp[0]
        out["PreferredGamepadPlayer2"] = pref_gp[1]
        out["AutoAssignGamepadPlayerIndex"] = c["auto_assign_gp"]
    elif target_format == "modern_2603":
        out["Audio"] = {
            "ActiveSoundtrack": c["active_soundtrack"],
            "MasterVolume": c["master_vol"],
            "MusicVolume": c["music_vol"],
            "SoundVolume": c["sound_vol"],
            "SampleRate": c["sample_rate"],
        }
        out["RenderMethod"] = render_method
        out["Fullscreen"] = fullscreen
        out["DisplayIndex"] = display_index
        out["FrameSync"] = c["frame_sync"]
        out["Upscaling"] = c["upscaling"]
        out["Backdrop"] = c["backdrop"]
        out["Filtering"] = c["legacy_filtering"]
        out["Scanlines"] = c["scanlines"]
        out["BackgroundBlur"] = c["bg_blur"]
        out["PerformanceDisplay"] = c["perf_display"]
        out["Input"] = {
            "PreferredGamepadPlayer1": pref_gp[0],
            "PreferredGamepadPlayer2": pref_gp[1],
            "PreferredGamepadPlayer3": pref_gp[2],
            "PreferredGamepadPlayer4": pref_gp[3],
            "ControllerRumblePlayer1": c["rumble"][0],
            "ControllerRumblePlayer2": c["rumble"][1],
            "ControllerRumblePlayer3": c["rumble"][2],
            "ControllerRumblePlayer4": c["rumble"][3],
            "AutoAssignGamepadPlayerIndex": c["auto_assign_gp"],
        }
    else:  # modern_2608
        out["Audio"] = {
            "ActiveSoundtrack": c["active_soundtrack"],
            "MasterVolume": c["master_vol"],
            "MusicVolume": c["music_vol"],
            "SoundVolume": c["sound_vol"],
            "SampleRate": c["sample_rate"],
        }
        out["Display"] = {
            "RenderMethod": render_method,
            "Fullscreen": fullscreen,
            "DisplayIndex": display_index,
            "FrameSync": c["frame_sync"],
            "Upscaling": c["upscaling"],
            "Backdrop": c["backdrop"],
            "PerformanceDisplay": c["perf_display"],
            "BackgroundBlur": c["bg_blur"],
        }
        out["ScreenFilter"] = {
            "FilterName": c["sf_name"],
            "PixelVariant": c["sf_pixel"],
            "HQxVariant": c["sf_hqx"],
            "Scanlines": c["scanlines"],
        }
        out["Input"] = {
            "PreferredGamepadPlayer1": pref_gp[0],
            "PreferredGamepadPlayer2": pref_gp[1],
            "PreferredGamepadPlayer3": pref_gp[2],
            "PreferredGamepadPlayer4": pref_gp[3],
            "ControllerRumblePlayer1": c["rumble"][0],
            "ControllerRumblePlayer2": c["rumble"][1],
            "ControllerRumblePlayer3": c["rumble"][2],
            "ControllerRumblePlayer4": c["rumble"][3],
            "AutoAssignGamepadPlayerIndex": c["auto_assign_gp"],
        }

    if virtual_gamepad is not None:
        out["VirtualGamepad"] = virtual_gamepad
    if c["gamepad_visual_style"] is not None:
        out["GamepadVisualStyle"] = c["gamepad_visual_style"]
    if c["simulation_frequency"] is not None:
        out["SimulationFrequency"] = c["simulation_frequency"]
    out["InstantTimeAttackRestart"] = c["instant_ta_restart"]
    out["GameRecordingMode"] = c["game_recording_mode"]
    out["ScriptOptimizationLevel"] = c["script_opt_level"]
    if c["game_server"]:
        out["GameServer"] = c["game_server"]
    if c["game_settings"]:
        out["GameSettings"] = c["game_settings"]
    if c["mod_settings"] is not None:
        out["ModSettings"] = c["mod_settings"]

    return out, notes
