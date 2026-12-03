"""Offscreen throughput and SDL window timing using the engine presentation paths."""

from __future__ import annotations

from time import perf_counter_ns
from typing import TYPE_CHECKING

import moderngl
import pygame
from scripts.bench_metrics import frame_stats
from scripts.bench_workloads import Samples, replay_tick

from harddaysengine.app.game import GameSession, _init_pygame_gl_window
from harddaysengine.app.hd_host import HdHostPresenter
from harddaysengine.app.loop import TICK_NS, RefreshPacer
from harddaysengine.assets.hd_pack import HdPack
from harddaysengine.render.renderer import HardDaysRenderer
from harddaysengine.render.scene import SceneRenderer, default_bitmap_font
from harddaysengine.render.viewport import initial_window_size

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import ExitStack

    from harddaysengine.app.input import ReplayRecording
    from harddaysengine.render.presentation import DisplaySettings


class Presentation:
    def __init__(
        self,
        stack: ExitStack,
        samples: Samples,
        settings: DisplaySettings,
        backend: str,
    ) -> None:
        pack_path = settings.hd_pack_dir
        pack = (
            samples.measure("startup/hd_manifest", lambda: HdPack.load(pack_path))
            if (pack_path is not None)
            else None
        )
        self.hd = HdHostPresenter(pack)
        self.settings = settings
        self.windowed = backend == "window"
        self.size = initial_window_size(settings)
        self.refresh = 0
        if self.windowed:
            stack.callback(pygame.quit)
            window, self.ctx = samples.measure(
                "startup/gl_context", lambda: _init_pygame_gl_window(settings, self.hd)
            )
            self.size = pygame.display.get_window_size()
            self.refresh = window.get_refresh_rate()
        else:
            options = {} if backend == "standalone" else {"backend": backend}
            self.ctx = samples.measure(
                "startup/gl_context",
                lambda: moderngl.create_standalone_context(require=330, **options),
            )
        stack.callback(self.ctx.release)
        stack.callback(self.hd.release)
        samples.resident("gl_context")
        self.renderer = samples.measure("startup/renderer", lambda: HardDaysRenderer(self.ctx))
        stack.callback(self.renderer.release)
        self.scene = samples.measure("startup/scene_renderer", lambda: SceneRenderer(self.renderer))
        stack.callback(self.scene.release)
        self.font = default_bitmap_font()
        self.target = self.make_target(stack)
        self.hd_frames = 0

    def make_target(self, stack: ExitStack) -> moderngl.Framebuffer | None:
        if self.windowed:
            return None
        texture = self.ctx.texture(self.size, 4)
        stack.callback(texture.release)
        target = self.ctx.framebuffer(color_attachments=[texture])
        stack.callback(target.release)
        return target

    def draw(self, game: GameSession) -> None:
        compositor = self.hd.ensure_active(self.ctx, enabled=self.settings.hd_enabled)
        tex = self.hd.render_session_hd(game, compositor) if compositor is not None else None
        self.hd_frames += tex is not None
        if tex is None:
            game.render_to_scene(self.scene, self.font)
        scale = self.hd.scale if tex is not None else 1
        if self.target is None:
            self.renderer.present_to_screen(
                (0, 0, *self.size), settings=self.settings, hd_tex=tex, hd_scale=scale
            )
        else:
            self.renderer.present_to_framebuffer(
                self.target, self.size, settings=self.settings, hd_tex=tex, hd_scale=scale
            )

    def info(self) -> dict[str, object]:
        return {
            "size": self.size,
            "refresh_hz_reported_by_sdl": self.refresh,
            "hd_composited_frames": self.hd_frames,
            "hd_pack": self.settings.hd_pack_dir is not None,
            "hd_scale": self.hd.scale,
            "sdl": pygame.get_sdl_version(),
            "gl": {key: self.ctx.info[key] for key in ("GL_VENDOR", "GL_RENDERER", "GL_VERSION")},
        }

    def first_frame(self, game: GameSession, samples: Samples) -> None:
        def finish() -> None:
            self.draw(game)
            if self.windowed:
                pygame.display.flip()
            self.ctx.finish()

        samples.measure("startup/first_frame_complete", finish)
        samples.resident("first_frame_complete")


def offscreen(
    display: Presentation,
    new_game: Callable[[], GameSession],
    replay: ReplayRecording,
    samples: Samples,
    warmup: int,
    gpu: bool,
) -> dict[str, object]:
    warm_game = new_game()
    for frame in replay.frames[:warmup]:
        warm_game.step_tick(frame)
        display.draw(warm_game)
    display.ctx.finish()
    game = new_game()
    start = previous = perf_counter_ns()
    intervals: list[int] = []
    for index, frame in enumerate(replay.frames, 1):
        replay_tick(game, frame, samples, index)
        samples.measure("render/cpu_submit", lambda: display.draw(game))
        end = perf_counter_ns()
        intervals.append(end - previous)
        previous = end
    samples.measure("render/offscreen_queue_tail", display.ctx.finish)
    completed = perf_counter_ns() - start
    if gpu:
        gpu_pass(display, new_game(), replay, samples)
    return {
        "final_hash": game.state_hash(),
        "offscreen_frame_intervals_ns": intervals,
        "offscreen_frame_stats": frame_stats(intervals, TICK_NS),
        "offscreen_completed_fps": len(intervals) * 1e9 / completed,
        **display.info(),
    }


def gpu_pass(
    display: Presentation,
    game: GameSession,
    replay: ReplayRecording,
    samples: Samples,
) -> None:
    """Run elapsed queries in a separate pass so query readback cannot distort CPU FPS."""
    for frame in replay.frames:
        game.step_tick(frame)
        query = display.ctx.query(time=True)
        with query:
            display.draw(game)
        elapsed = samples.measure("render/gpu_query_readback", lambda query=query: query.elapsed)
        if 0 < elapsed < 0xFFFFFFFF:
            samples.timings["render/gpu_elapsed"].append(elapsed)
        else:
            samples.timings["render/gpu_invalid_query"].append(elapsed)


class InputProbe:
    """Marker enqueued through SDL alongside a known replay input."""

    def __init__(self) -> None:
        self.event_type = pygame.event.custom_type()
        self.enqueued: int | None = None
        self.received: int | None = None
        self.replay_index: int | None = None

    def poll(self, tick: int) -> None:
        if tick >= 0 and tick % 13 == 0 and self.enqueued is None:
            self.enqueued = perf_counter_ns()
            if not pygame.event.post(pygame.event.Event(self.event_type, replay_index=tick)):
                raise RuntimeError("SDL rejected the benchmark latency marker")
        for event in pygame.event.get():
            if event.type == self.event_type:
                self.received = perf_counter_ns()
                self.replay_index = event.replay_index
            elif event.type == pygame.QUIT:
                raise RuntimeError("benchmark window closed")

    def consume(self, samples: Samples, start: int, tick: int) -> tuple[int, int] | None:
        posted = self.enqueued
        index = self.replay_index
        if posted is None or self.received is None or index is None:
            return None
        if index != tick:
            raise RuntimeError(f"SDL delivered replay input for tick {index}, expected {tick}")
        samples.timings["latency/sdl_queue"].append(self.received - posted)
        samples.timings["latency/enqueue_to_tick_start"].append(start - posted)
        self.enqueued = self.received = None
        self.replay_index = None
        return posted, index


def window_run(
    display: Presentation,
    game: GameSession,
    replay: ReplayRecording,
    samples: Samples,
    warmup: int,
    cap: int,
) -> dict[str, object]:
    pacer = RefreshPacer(refresh_hz=display.refresh, vsync=display.settings.vsync)
    probe = InputProbe()
    period = 1_000_000_000 // cap if cap else 0
    previous = perf_counter_ns()
    last_flip = previous
    last_measured_flip = None
    intervals: list[int] = []
    tick = -warmup
    while tick < len(replay.frames):
        probe.poll(tick)
        now = perf_counter_ns()
        step = pacer.step(now - previous)
        previous = now
        posted, completed = window_ticks(game, replay, samples, probe, tick, step.ticks)
        tick += min(step.ticks, len(replay.frames) - tick)
        if step.should_present:
            wait_ms = (last_flip + period - perf_counter_ns()) // 1_000_000
            if period and wait_ms > 0:
                pygame.time.wait(wait_ms)
            last_flip = window_frame(display, game, samples, posted, completed, tick > 0)
            if tick > 0:
                if last_measured_flip is not None:
                    intervals.append(last_flip - last_measured_flip)
                last_measured_flip = last_flip
        elif not display.settings.vsync:
            pygame.time.wait(1)
    vsync_hz = display.refresh if display.settings.vsync else 50
    reference = min(cap, vsync_hz) if cap and vsync_hz else cap or vsync_hz or 50
    return {
        "frame_intervals_ns": intervals,
        "frame_stats": frame_stats(intervals, 1_000_000_000 // reference),
        "final_hash": game.state_hash(),
        **display.info(),
    }


def window_ticks(
    game: GameSession,
    replay: ReplayRecording,
    samples: Samples,
    probe: InputProbe,
    tick: int,
    count: int,
) -> tuple[int | None, int | None]:
    posted, completed = None, None
    for index in range(tick, min(tick + count, len(replay.frames))):
        if index < 0:
            # Warm the display without consuming any measured replay input or state.
            continue
        event = probe.consume(samples, perf_counter_ns(), index)
        if event is None:
            replay_tick(game, replay.frames[index], samples, index + 1)
        else:
            posted, event_index = event
            completed = replay_tick(game, replay.frames[event_index], samples, index + 1)
    return posted, completed


def window_frame(
    display: Presentation,
    game: GameSession,
    samples: Samples,
    posted: int | None,
    completed: int | None,
    measured: bool,
) -> int:
    start = perf_counter_ns()
    display.draw(game)
    submitted = perf_counter_ns()
    pygame.display.flip()
    flipped = perf_counter_ns()
    if measured:
        samples.timings["render/cpu_submit"].append(submitted - start)
        samples.timings["render/swap_call"].append(flipped - submitted)
    if completed is not None and posted is not None:
        samples.timings["latency/tick_end_to_draw_start"].append(start - completed)
        samples.timings["latency/tick_end_to_submit"].append(submitted - completed)
        samples.timings["latency/enqueue_to_swap_return"].append(flipped - posted)
    return flipped
