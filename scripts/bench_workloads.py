"""Reproducible benchmark workloads using public engine tick and render boundaries."""

from __future__ import annotations

import hashlib
import struct
from collections import defaultdict
from dataclasses import dataclass, field
from functools import wraps
from time import perf_counter_ns
from typing import TYPE_CHECKING
from unittest.mock import patch

from scripts.bench_metrics import distribution, memory

from harddaysengine.app.audio import AudioEngine
from harddaysengine.app.campaign_audit import CampaignAudit
from harddaysengine.app.game import GameSession
from harddaysengine.app.input import InputFrame, PlayerInput, ReplayRecording
from harddaysengine.app.loop import TICK_NS
from harddaysengine.assets import arena, audio, cel, picture
from harddaysengine.assets.adf import DiskSet
from harddaysengine.assets.lzss import compress_lzss_literals, decompress_lzss
from harddaysengine.sim.actor import Actor
from harddaysengine.sim.fight import IDLE_OBJECT_TYPE, Fight, FightConstants
from harddaysengine.sim.fight_script import CelShape, FrameShape, HitShape, ScriptImage
from harddaysengine.sim.types import KnightId

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import ExitStack
    from pathlib import Path

SEED = 0x2468ACE1
NEUTRAL = InputFrame()


@dataclass(slots=True)
class Samples:
    timings: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))
    rss: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))
    peak_rss: dict[str, int] = field(default_factory=dict)

    def measure[T](self, key: str, action: Callable[[], T]) -> T:
        start = perf_counter_ns()
        result = action()
        self.timings[key].append(perf_counter_ns() - start)
        return result

    def resident(self, key: str) -> int | None:
        current, peak = memory()
        if current is not None:
            self.rss[key].append(current)
        if peak is not None:
            self.peak_rss[key] = peak
        return current

    def report(self) -> dict[str, object]:
        tick_groups = {
            key: sum(value > TICK_NS for value in values)
            for key, values in self.timings.items()
            if key.startswith(("tick/", "transition/"))
        }
        return {
            "timings_ns": {key: distribution(values) for key, values in self.timings.items()},
            "ticks_over_20_ms": tick_groups,
            "rss_bytes": {key: distribution(values) for key, values in self.rss.items()},
            "lifetime_peak_rss_bytes_at_last_sample": self.peak_rss,
        }


def decode_probe[T](
    samples: Samples, key: str, fn: Callable[..., T], *, sample_rss: bool = True
) -> Callable[..., T]:
    @wraps(fn)
    def measured(*args: object, **kwargs: object) -> T:
        result = samples.measure(key, lambda: fn(*args, **kwargs))
        if sample_rss:
            samples.resident(key)
        return result

    return measured


def profile_decoders(stack: ExitStack, samples: Samples) -> None:
    """Time the decompressor aliases used by runtime binary decoders."""
    for module in (arena, audio, cel, picture):
        fn = module.decompress_lzss
        stack.enter_context(
            patch.object(module, "decompress_lzss", decode_probe(samples, "startup/lzss", fn))
        )
    stack.enter_context(
        patch.object(
            audio, "decompress_rnc1", decode_probe(samples, "startup/rnc1", audio.decompress_rnc1)
        )
    )
    stack.enter_context(
        patch.object(
            DiskSet,
            "read_file",
            decode_probe(samples, "startup/adf_file_reads", DiskSet.read_file, sample_rss=False),
        )
    )


def synthetic_replay(ticks: int) -> ReplayRecording:
    confirm = InputFrame(players={KnightId.RED: PlayerInput(confirm=True)})
    movement = tuple(
        InputFrame(players={KnightId.RED: PlayerInput(dx=dx, dy=dy)})
        for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1))
    )
    frames = {10: confirm, 40: confirm}
    return ReplayRecording(
        SEED,
        (KnightId.RED,),
        tuple(frames.get(i, movement[(i // 25) % 4] if i >= 60 else NEUTRAL) for i in range(ticks)),
    )


def campaign_replay(disks: DiskSet | None, ticks: int) -> tuple[ReplayRecording, dict[int, str]]:
    if disks is None:
        return synthetic_replay(ticks), {}
    audit = CampaignAudit(disks)
    checkpoints = {}
    for _ in audit.run():
        checkpoints[audit.session.tick_count] = audit.session.state_hash()
    return audit.recording(), checkpoints


def startup(
    samples: Samples, adf_dir: Path | None, *, with_audio: bool
) -> tuple[DiskSet | None, GameSession, AudioEngine | None]:
    samples.resident("before_assets")
    disks = (
        samples.measure("startup/adf_mount", lambda: DiskSet.from_directory(adf_dir))
        if adf_dir is not None
        else None
    )
    samples.resident("after_adf_mount")
    engine_audio = (
        samples.measure("startup/audio_init", lambda: AudioEngine(headless=True))
        if (with_audio)
        else None
    )
    try:
        game = samples.measure(
            "startup/session_init",
            lambda: GameSession(
                seed=SEED,
                players=tuple(KnightId) if disks is not None else (KnightId.RED,),
                disk_set=disks,
                audio=engine_audio,
            ),
        )
        samples.resident("session_initialized")
        samples.measure("startup/first_tick", lambda: game.step_tick(NEUTRAL))
        samples.resident("after_first_tick")
    except BaseException:
        if engine_audio is not None:
            engine_audio.close()
        raise
    return disks, game, engine_audio


def replay_tick(game: GameSession, frame: InputFrame, samples: Samples, index: int) -> int:
    before = game.scene
    start = perf_counter_ns()
    game.step_tick(frame)
    end = perf_counter_ns()
    after = game.scene
    elapsed = end - start
    samples.timings["tick/all"].append(elapsed)
    samples.timings[f"tick/{before.name}"].append(elapsed)
    if before != after:
        transition = f"transition/{before.name}->{after.name}"
        samples.timings[transition].append(elapsed)
        samples.resident(transition)
    if index % 50 == 0:
        samples.resident(f"gameplay/{after.name}")
    return end


def replay_run(
    disks: DiskSet | None, recording: ReplayRecording, checkpoints: dict[int, str], samples: Samples
) -> str:
    game = GameSession(seed=recording.seed, players=recording.players, disk_set=disks)
    for index, frame in enumerate(recording.frames, 1):
        replay_tick(game, frame, samples, index)
        if index in checkpoints and game.state_hash() != checkpoints[index]:
            raise RuntimeError(f"replay diverged at tick {index}")
    return game.state_hash()


def asset_microbenchmark(samples: Samples) -> None:
    payload = bytes(range(256)) * 125
    encoded = compress_lzss_literals(payload)
    for _ in range(10):
        if samples.measure("asset_microbench/lzss", lambda: decompress_lzss(encoded)) != payload:
            raise RuntimeError("synthetic decoder output diverged")


def make_stress_fight(jobs: int) -> Fight:
    """Run separate body and weapon draws for every occupied script job."""
    shape = FrameShape(16, 16, (0xFFFF,) * 16)
    cels = {
        "body": CelShape("body", (shape,), None),
        "blade": CelShape("blade", (shape,), (HitShape(4, 4, ((1, 1),)),)),
    }
    draw = struct.pack(">BBbBhBBbBh", 0, 0, 0, 0, 0, 4, 0, 0, 0, 0)
    fight = Fight(
        ScriptImage(bytes(2) + (draw + b"\xff\xfe") * 32 + b"\xff\xff", {}),
        cels,
        {1: ("body", "blade")},
        [Actor() for _ in KnightId],
        Actor(),
        FightConstants(35, 0xFFFF),
    )
    for _ in range(jobs):
        fight.spawn_actor(2, 1, (40, 0, 100), 0, IDLE_OBJECT_TYPE)
    return fight


def stress_run(samples: Samples, ticks: int, warmup: int, jobs: int) -> str:
    fight = make_stress_fight(jobs)
    digest = hashlib.sha256()
    for tick in range(ticks + warmup):
        if tick % 32 == 0 and tick:
            for job in fight.engine.jobs[:jobs]:
                fight.restart_job(job.owner, 2)
        start = perf_counter_ns()
        frame = fight.step(tick)
        elapsed = perf_counter_ns() - start
        if tick >= warmup:
            samples.timings[f"tick/combat_vm_{jobs}_jobs"].append(elapsed)
            digest.update(repr(frame).encode())
    return digest.hexdigest()
