"""``harddaysengine`` console script (T1.4, T3.6, T4.4, T8.3)."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from harddaysengine import __version__
from harddaysengine.app.config import (
    ConfigError,
    find_adf_images,
    resolve_adf_dir,
    resolve_control_mode,
    resolve_debug_settings,
    resolve_display_settings,
    resolve_save_path,
)
from harddaysengine.app.game import run_game_window, run_headless_session
from harddaysengine.app.input import ControlMode
from harddaysengine.assets.adf import ADFFormatError, DiskSet
from harddaysengine.assets.hd_pack import HdPack
from harddaysengine.assets.hd_pack_schema import HdPackError
from harddaysengine.cli.extract import run_extraction
from harddaysengine.cli.inspect_assets import run_inspector_cli
from harddaysengine.render.presentation import (
    AspectMode,
    CropMode,
    FilterPreset,
    FullscreenMode,
    HdMode,
    ScaleMode,
    SurroundMode,
)
from harddaysengine.sim.rng import DEFAULT_SEED

if TYPE_CHECKING:
    from collections.abc import Sequence

    from harddaysengine.app.debug_dump import DebugDumpSettings
    from harddaysengine.render.presentation import DisplaySettings

REQUIRED_DISK_COUNT = 3


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser for the ``harddaysengine`` command."""
    parser = argparse.ArgumentParser(
        prog="harddaysengine",
        description="Independent Python reimplementation of Moonstone: A Hard Days Knight (1991).",
    )
    parser.add_argument("--version", action="version", version=f"HardDaysEngine {__version__}")
    parser.add_argument(
        "--adf-dir",
        default=None,
        help="directory holding the three original .adf images (default: ./disks)",
    )
    parser.add_argument(
        "--config",
        default="config.toml",
        help="path to the TOML configuration file (default: ./config.toml)",
    )
    parser.add_argument(
        "--list-disks",
        action="store_true",
        help="list the ADF images found in the resolved directory and exit",
    )
    parser.add_argument(
        "--extract-assets",
        action="store_true",
        help="extract ADF assets into --output-dir and write manifest.json",
    )
    parser.add_argument(
        "--output-dir",
        default="build/assets",
        help="destination directory for --extract-assets (default: ./build/assets)",
    )
    parser.add_argument(
        "--inspect-assets",
        action="store_true",
        help="launch the 50 Hz ModernGL Lair Background, Sprite, and Hitbox Inspector",
    )
    parser.add_argument(
        "--cel",
        default=None,
        help="initial cel sprite set name for --inspect-assets (e.g. kn4, troll1)",
    )
    parser.add_argument(
        "--background",
        default=None,
        help="initial Lair or picture background for --inspect-assets (e.g. fol1.t)",
    )
    parser.add_argument(
        "--scale",
        type=int,
        default=None,
        help="initial window size in canvas pixels, 1..8 (default: [display] scale or 3)",
    )
    parser.add_argument(
        "--filter",
        choices=[preset.value for preset in FilterPreset],
        default=None,
        help="presentation preset (default: [display] filter or faithful)",
    )
    parser.add_argument(
        "--scale-mode",
        choices=[mode.value for mode in ScaleMode],
        default=None,
        help="viewport scaling mode (default: [display] scale_mode or integer)",
    )
    parser.add_argument(
        "--aspect",
        choices=[mode.value for mode in AspectMode],
        default=None,
        help="source pixel aspect ratio (default: [display] aspect or square)",
    )
    parser.add_argument(
        "--crop",
        choices=[mode.value for mode in CropMode],
        default=None,
        help="source canvas crop (default: [display] crop or full)",
    )
    parser.add_argument(
        "--fullscreen",
        choices=[mode.value for mode in FullscreenMode],
        default=None,
        help="window fullscreen mode (default: [display] fullscreen or off)",
    )
    parser.add_argument(
        "--vsync",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="enable or disable vertical sync (default: [display] vsync or true)",
    )
    parser.add_argument(
        "--surround",
        choices=[mode.value for mode in SurroundMode],
        default=None,
        help="widescreen side-bar surround fill (default: [display] surround or off)",
    )
    parser.add_argument(
        "--hd-pack",
        default=None,
        metavar="DIR",
        help="external HD asset pack directory (overrides HARDDAYSENGINE_HD_PACK_DIR / config)",
    )
    parser.add_argument(
        "--hd-mode",
        choices=[mode.value for mode in HdMode],
        default=None,
        help="HD pack activation mode: off, auto, or on (default: [display] hd_mode or auto)",
    )
    parser.add_argument(
        "--headless-frames",
        type=int,
        default=None,
        help="render N inspector frames offscreen (requires --inspect-assets)",
    )
    parser.add_argument(
        "--screenshot",
        default=None,
        help="optional PNG path to write the rendered canvas when using --headless-frames",
    )
    parser.add_argument(
        "--play",
        action="store_true",
        help="launch the playable Moonstone game window",
    )
    parser.add_argument(
        "--record",
        default=None,
        help="record deterministic 50 Hz input frames to a JSON replay file",
    )
    parser.add_argument(
        "--replay",
        default=None,
        help="replay deterministic 50 Hz input frames from a JSON replay file",
    )
    parser.add_argument(
        "--headless-ticks",
        type=int,
        default=None,
        help="run N 50 Hz simulation ticks headlessly without opening a window",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="deterministic 32-bit simulation seed",
    )
    parser.add_argument(
        "--control-mode",
        choices=[mode.value for mode in ControlMode],
        default=None,
        help="host control mode: auto, standard, or shared-pad (default: [input] mode or auto)",
    )
    parser.add_argument(
        "--validate-hd-pack",
        default=None,
        metavar="DIR",
        help="validate an external HD asset pack directory and exit",
    )
    parser.add_argument(
        "--debug-dump-dir",
        default=None,
        metavar="DIR",
        help="directory for F12 and crash runtime state snapshots (default: ./debug-dumps)",
    )
    parser.add_argument(
        "--crash-dumps",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="enable or disable crash state snapshots (default: [debug] crash_dumps or true)",
    )
    return parser


def _list_disks(adf_dir: Path) -> int:
    images = find_adf_images(adf_dir)
    print(f"ADF directory: {adf_dir.resolve()}")
    for image in images:
        print(f"  {image.name}")
    print(f"{len(images)} image(s) found; Moonstone needs {REQUIRED_DISK_COUNT}.")
    return 0 if len(images) >= REQUIRED_DISK_COUNT else 1


def _try_load_disks_for_validation(adf_dir: Path) -> DiskSet | None:
    if len(find_adf_images(adf_dir)) < REQUIRED_DISK_COUNT:
        return None
    try:
        return DiskSet.from_directory(adf_dir)
    except ADFFormatError:
        return None


def _validate_hd_pack(pack_dir: Path, adf_dir: Path) -> int:
    disk_set = _try_load_disks_for_validation(adf_dir)
    try:
        pack = HdPack.load(pack_dir)
        report = pack.validate(disk_set=disk_set)
    except HdPackError as exc:
        print(f"HD pack validation failed: {exc}", file=sys.stderr)
        return 1

    cfg = report.config
    disk_note = "yes" if report.checked_against_disks else "no"
    print(
        f"HD pack valid: {cfg.name} v{cfg.version} "
        f"(scale={cfg.scale}x, default_mode={cfg.default_mode.value}, "
        f"fallback={cfg.fallback_filter.value}, disks_checked={disk_note})"
    )
    print(
        f"  overrides: {report.picture_count} picture(s), {report.arena_count} arena(s), "
        f"{report.cel_count} cel(s) ({report.cel_frame_count} frame(s)), "
        f"{report.cycle_frame_count} cycle frame(s)"
    )
    print(
        f"  modes: indexed={report.indexed_count}, rgba={report.rgba_count}, "
        f"masked={report.masked_count}"
    )
    for warning in report.warnings:
        print(f"  warning: {warning}")
    return 0


def _should_launch_game(argv: Sequence[str] | None, args: argparse.Namespace) -> bool:
    if argv is None or len(argv) == 0:
        return True
    return bool(
        args.play
        or args.headless_ticks is not None
        or args.record is not None
        or args.replay is not None
        or args.seed is not None
    )


def _parse_args(parser: argparse.ArgumentParser, argv: Sequence[str] | None) -> argparse.Namespace:
    args = parser.parse_args(argv)
    if args.headless_frames is not None and not args.inspect_assets:
        parser.error("--headless-frames requires --inspect-assets (gameplay uses --headless-ticks)")
    return args


def _dispatch_utility_command(
    args: argparse.Namespace,
    adf_dir: Path,
    display: DisplaySettings,
) -> int | None:
    if args.list_disks:
        return _list_disks(adf_dir)
    if args.validate_hd_pack is not None:
        return _validate_hd_pack(Path(args.validate_hd_pack), adf_dir)
    if args.extract_assets:
        return run_extraction(adf_dir, Path(args.output_dir))
    if args.inspect_assets:
        return run_inspector_cli(
            adf_dir,
            cel_name=args.cel,
            background_name=args.background,
            display=display,
            headless_frames=args.headless_frames,
            screenshot=args.screenshot,
        )
    return None


def _resolve_cli_config(
    args: argparse.Namespace,
) -> tuple[Path, DisplaySettings, Path | None, ControlMode, DebugDumpSettings]:
    config_path = Path(args.config)
    adf_dir = resolve_adf_dir(
        args.adf_dir,
        environ=os.environ,
        config_path=config_path,
        default=Path("disks"),
    )
    display = resolve_display_settings(
        config_path,
        scale=args.scale,
        filter_name=args.filter,
        scale_mode=args.scale_mode,
        aspect=args.aspect,
        crop=args.crop,
        fullscreen=args.fullscreen,
        vsync=args.vsync,
        surround=args.surround,
        hd_pack=args.hd_pack,
        hd_mode=args.hd_mode,
        environ=os.environ,
    )
    save_path = resolve_save_path(config_path)
    control_mode = resolve_control_mode(config_path, cli_mode=args.control_mode)
    debug_settings = resolve_debug_settings(
        config_path,
        cli_dump_dir=args.debug_dump_dir,
        crash_dumps=args.crash_dumps,
        environ=os.environ,
    )
    return adf_dir, display, save_path, control_mode, debug_settings


def _launch_playable(
    parser: argparse.ArgumentParser,
    args: argparse.Namespace,
    *,
    adf_dir: Path,
    display: DisplaySettings,
    save_path: Path | None,
    control_mode: ControlMode,
    debug_settings: DebugDumpSettings,
) -> int:
    record_path = Path(args.record) if args.record is not None else None
    replay_path = Path(args.replay) if args.replay is not None else None
    seed = DEFAULT_SEED if args.seed is None else args.seed

    if args.headless_ticks is not None:
        result = run_headless_session(
            ticks=args.headless_ticks,
            seed=seed,
            record_path=record_path,
            replay_path=replay_path,
            adf_dir=adf_dir,
        )
        print(f"ticks={result.ticks_executed} scene={result.scene.name} hash={result.final_hash}")
        return 0

    hd_pack: HdPack | None = None
    if display.hd_pack_dir is not None:
        try:
            hd_pack = HdPack.load(display.hd_pack_dir)
        except HdPackError as exc:
            parser.error(f"invalid HD pack: {exc}")

    return run_game_window(
        adf_dir,
        display=display,
        seed=seed,
        record_path=record_path,
        replay_path=replay_path,
        save_path=save_path,
        control_mode=control_mode,
        hd_pack=hd_pack,
        debug_settings=debug_settings,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point. Returns the process exit code."""
    parser = build_parser()
    args = _parse_args(parser, argv)
    try:
        adf_dir, display, save_path, control_mode, debug_settings = _resolve_cli_config(args)
    except ConfigError as exc:
        parser.error(str(exc))
    utility_rc = _dispatch_utility_command(args, adf_dir, display)
    if utility_rc is not None:
        return utility_rc
    if not _should_launch_game(argv, args):
        parser.print_help()
        return 0
    return _launch_playable(
        parser,
        args,
        adf_dir=adf_dir,
        display=display,
        save_path=save_path,
        control_mode=control_mode,
        debug_settings=debug_settings,
    )
