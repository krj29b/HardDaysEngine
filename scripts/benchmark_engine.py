"""Run reproducible HardDaysEngine performance benchmarks from the repository root."""

from __future__ import annotations

import argparse
import gc
import json
import os
import subprocess
import sys
from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns, sleep
from typing import TYPE_CHECKING

from scripts.bench_limits import set_affinity, set_memory_limit
from scripts.bench_metrics import distribution, environment, overhead
from scripts.bench_report import compare, markdown

if TYPE_CHECKING:
    from collections.abc import Callable

    from harddaysengine.app.game import GameSession
    from harddaysengine.app.input import ReplayRecording
    from harddaysengine.assets.adf import DiskSet
    from harddaysengine.render.presentation import DisplaySettings
    from scripts.bench_display import Presentation
    from scripts.bench_workloads import Samples


def positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return number


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--adf-dir", type=Path, help="run the full original-disk campaign route")
    cli.add_argument(
        "--backend", choices=("headless", "standalone", "egl", "window"), default="headless"
    )
    cli.add_argument(
        "--filter",
        choices=("faithful", "scanlines", "crt", "smooth", "scalefx"),
        default="faithful",
    )
    cli.add_argument("--scaling", choices=("integer", "sharp-bilinear", "fit"), default="integer")
    cli.add_argument("--fullscreen", choices=("off", "desktop", "exclusive"), default="off")
    cli.add_argument("--scale", type=positive, choices=range(1, 9), default=3)
    cli.add_argument("--vsync", action=argparse.BooleanOptionalAction, default=True)
    cli.add_argument("--fps-cap", type=positive)
    cli.add_argument("--hd-pack", type=Path)
    cli.add_argument("--gpu-timers", action="store_true", help="separate offscreen GPU timing pass")
    cli.add_argument(
        "--audio", action="store_true", help="enable headless PCM during startup/replay"
    )
    cli.add_argument(
        "--ticks", type=positive, default=2000, help="synthetic replay and stress ticks"
    )
    cli.add_argument("--warmup", type=positive, default=120, help="warm-up ticks")
    cli.add_argument("--repeats", type=positive, default=3)
    cli.add_argument(
        "--soak-replays", type=positive, help="in-process replay cycles for RSS tracking"
    )
    cli.add_argument(
        "--constraint-label", default="none", help="describe externally applied limits"
    )
    cli.add_argument("--cpu-count", type=positive, help="restrict worker CPU affinity")
    cli.add_argument(
        "--memory-limit-mib",
        type=positive,
        help="limit Windows process commit or Linux virtual address space",
    )
    cli.add_argument(
        "--storage-cold-first",
        action="store_true",
        help="label first launch as storage-cold after external cache preparation",
    )
    cli.add_argument("--baseline", type=Path, help="compare with a matching results.json")
    cli.add_argument("--output", type=Path, default=Path("build/benchmark"))
    cli.add_argument("--worker-start", type=int, help=argparse.SUPPRESS)
    return cli


def validate(cli: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if (args.fps_cap or args.fullscreen != "off") and args.backend != "window":
        cli.error("--fps-cap and fullscreen modes require --backend window")
    if args.fps_cap and args.vsync:
        cli.error("--fps-cap requires --no-vsync to avoid changing refresh-locked tick pacing")
    if args.gpu_timers and args.backend not in ("standalone", "egl"):
        cli.error("--gpu-timers requires an offscreen GL backend")
    if args.hd_pack and args.backend == "headless":
        cli.error("--hd-pack requires a GL backend")
    if args.soak_replays and args.backend != "headless":
        cli.error("--soak-replays requires --backend headless")


def startup_run(
    resources: ExitStack,
    args: argparse.Namespace,
    samples: Samples,
) -> tuple[DiskSet | None, Presentation | None]:
    from scripts.bench_workloads import profile_decoders, startup

    presentation = None
    with ExitStack() as stack:
        profile_decoders(stack, samples)
        disks, game, audio = startup(samples, args.adf_dir, with_audio=args.audio)
        if audio is not None:
            stack.callback(audio.close)
        if args.backend != "headless":
            from scripts.bench_display import Presentation

            presentation = Presentation(resources, samples, settings(args), args.backend)
            presentation.first_frame(game, samples)
        ready = perf_counter_ns()
        for _ in range(5):
            samples.resident("idle")
            sleep(0.02)
    samples.timings["startup/process_to_ready"].append(ready - args.worker_start)
    return disks, presentation


def settings(args: argparse.Namespace) -> DisplaySettings:
    from harddaysengine.render.presentation import (
        DisplaySettings,
        FilterPreset,
        FullscreenMode,
        ScaleMode,
    )

    return DisplaySettings(
        scale=args.scale,
        filter=FilterPreset(args.filter),
        scale_mode=ScaleMode(args.scaling),
        fullscreen=FullscreenMode(args.fullscreen),
        vsync=args.vsync,
        hd_pack_dir=args.hd_pack,
    )


def runtime(
    args: argparse.Namespace,
    disks: DiskSet | None,
    samples: Samples,
    display: Presentation | None,
) -> dict[str, object]:
    from harddaysengine.app.audio import AudioEngine
    from harddaysengine.app.game import GameSession
    from scripts.bench_workloads import Samples, campaign_replay, replay_run

    replay, checkpoints = campaign_replay(disks, args.ticks)
    with ExitStack() as stack:

        def new_game() -> GameSession:
            audio = AudioEngine(headless=True) if args.audio else None
            if audio is not None:
                stack.callback(audio.close)
            return GameSession(
                seed=replay.seed, players=replay.players, disk_set=disks, audio=audio
            )

        expected = replay_run(disks, replay, checkpoints, Samples())
        result = (
            play_headless(new_game, replay, samples, args.warmup)
            if display is None
            else play_display(display, args, new_game, replay, samples)
        )
    if result["final_hash"] != expected:
        raise RuntimeError("benchmarked replay diverged from the reference replay")
    return result | {"replay_ticks": len(replay.frames), "checkpoint_count": len(checkpoints)}


def play_headless(
    new_game: Callable[[], GameSession],
    replay: ReplayRecording,
    samples: Samples,
    warmup: int,
) -> dict[str, object]:
    from scripts.bench_workloads import replay_tick

    game = new_game()
    for frame in replay.frames[:warmup]:
        game.step_tick(frame)
    if game.audio is not None:
        game.audio.close()
    game = new_game()
    for index, frame in enumerate(replay.frames, 1):
        replay_tick(game, frame, samples, index)
    return {"final_hash": game.state_hash()}


def play_display(
    display: Presentation,
    args: argparse.Namespace,
    new_game: Callable[[], GameSession],
    replay: ReplayRecording,
    samples: Samples,
) -> dict[str, object]:
    from scripts.bench_display import offscreen, window_run

    if args.backend == "window":
        return window_run(display, new_game(), replay, samples, args.warmup, args.fps_cap or 0)
    return offscreen(display, new_game, replay, samples, args.warmup, args.gpu_timers)


def soak(args: argparse.Namespace, disks: DiskSet | None) -> list[dict[str, int | None]]:
    from scripts.bench_workloads import Samples, campaign_replay, replay_run

    replay, checkpoints = campaign_replay(disks, args.ticks)
    samples = Samples()
    series = []
    start = perf_counter_ns()
    for index in range(args.soak_replays):
        replay_run(disks, replay, checkpoints, Samples())
        gc.collect()
        series.append(
            {
                "cycle": index + 1,
                "elapsed_ns": perf_counter_ns() - start,
                "rss_bytes_after_gc": samples.resident("soak"),
            }
        )
    return series


def worker(args: argparse.Namespace) -> dict[str, object]:
    # This timestamp includes launcher overhead before Python reaches the worker.
    entered = perf_counter_ns()
    limits = {
        "worker_cpu_affinity": set_affinity(args.cpu_count) if args.cpu_count else None,
        "worker_memory_limit_type": (
            set_memory_limit(args.memory_limit_mib) if args.memory_limit_mib else None
        ),
    }
    limit_applied = perf_counter_ns()
    from scripts.bench_workloads import Samples, asset_microbenchmark, stress_run

    samples = Samples()
    samples.timings["startup/launcher_and_python"].append(entered - args.worker_start)
    samples.timings["startup/engine_imports"].append(perf_counter_ns() - limit_applied)
    if args.cpu_count or args.memory_limit_mib:
        samples.timings["startup/apply_constraints"].append(limit_applied - entered)
    with ExitStack() as resources:
        disks, display = startup_run(resources, args, samples)
        result = runtime(args, disks, samples, display)
        samples.resident("runtime_end")
    asset_microbenchmark(samples)
    result["stress_hashes"] = {
        str(jobs): stress_run(samples, args.ticks, args.warmup, jobs) for jobs in (2, 10)
    }
    if args.soak_replays:
        result["soak"] = soak(args, disks)
    return result | samples.report() | limits | {"measurement_overhead": overhead()}


def fingerprints(args: argparse.Namespace) -> dict[str, list[str]]:
    roots = {"adf": args.adf_dir, "hd_pack": args.hd_pack}
    fingerprints = {}
    for key, path in roots.items():
        if path is not None:
            files = (
                [entry for entry in path.iterdir() if entry.suffix.lower() == ".adf"]
                if key == "adf"
                else path.rglob("*")
            )
            fingerprints[key] = sorted(
                sha256(file.read_bytes()).hexdigest() for file in files if file.is_file()
            )
    return fingerprints


def suite(args: argparse.Namespace, argv: list[str]) -> dict[str, object]:
    runs = []
    for index in range(args.repeats):
        launch = perf_counter_ns()
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "scripts.benchmark_engine",
                *argv,
                "--worker-start",
                str(launch),
            ],
            text=True,
            capture_output=True,
            check=False,
            env=os.environ | {"PYGAME_HIDE_SUPPORT_PROMPT": "1"},
        )
        if proc.returncode:
            raise RuntimeError(f"benchmark worker {index + 1} failed\n{proc.stdout}{proc.stderr}")
        result = json.loads(proc.stdout)
        result["startup_cache_condition"] = (
            ("operator_prepared_storage_cold" if args.storage_cold_first else "uncontrolled_first")
            if index == 0
            else "warm_cache_candidate"
        )
        runs.append(result)
    for key in ("final_hash", "stress_hashes"):
        if any(run[key] != runs[0][key] for run in runs):
            raise RuntimeError(f"{key} diverged across repeats")
    excluded = {"baseline", "output", "worker_start", "storage_cold_first"}
    config = {key: value for key, value in vars(args).items() if key not in excluded}
    config.update(adf_dir=args.adf_dir is not None, hd_pack=args.hd_pack is not None)
    warm = [run["timings_ns"]["startup/process_to_ready"]["mean"] for run in runs[1:]]
    return {
        "schema_version": 1,
        "environment": environment(),
        "configuration": config,
        "asset_fingerprints": fingerprints(args),
        "runs": runs,
        "warm_candidate_startup_ns": distribution(warm),
    }


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    cli = parser()
    args = cli.parse_args(argv)
    validate(cli, args)
    if args.worker_start is not None:
        print(json.dumps(worker(args)))
        return 0
    report = suite(args, argv)
    if args.baseline is not None:
        report["regression"] = compare(
            json.loads(args.baseline.read_text(encoding="utf-8")), report
        )
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (args.output / "report.md").write_text(markdown(report), encoding="utf-8")
    print(args.output.resolve())
    return int(bool(report.get("regression")))


if __name__ == "__main__":
    raise SystemExit(main())
