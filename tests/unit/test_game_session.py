"""End-to-end deterministic game session, input router, and replay tests (T8.3)."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import patch
from weakref import ReferenceType, ref

import numpy as np
import pygame

from harddaysengine.app.audio import AudioEngine
from harddaysengine.app.game import GameScene, GameSession, run_headless_session
from harddaysengine.app.input import (
    InputFrame,
    InputRouter,
    PlayerInput,
    ReplayRecording,
    load_replay,
    save_replay,
)
from harddaysengine.app.intro_player import assemble_stile_panorama
from harddaysengine.cli.main import main
from harddaysengine.sim.overworld import scan
from harddaysengine.sim.types import KnightId
from tests.unit.ai_map_setup import AI_RULES
from tests.unit.map_setup import KINDS, RULES
from tests.unit.turn_setup import TURN_RULES

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

    from harddaysengine.sim.ai_map_state import MapAiRules
    from harddaysengine.sim.map_rules import MapRules
    from harddaysengine.sim.turn_rules import TurnRules


def _frame_p1(
    *,
    dx: int = 0,
    dy: int = 0,
    fire: bool = False,
    secondary: bool = False,
    weapon_switch: bool = False,
    run: bool = False,
    confirm: bool = False,
    pause: bool = False,
    skip_intro: bool = False,
) -> InputFrame:
    return InputFrame(
        players={
            KnightId.RED: PlayerInput(
                dx=dx,
                dy=dy,
                fire=fire,
                secondary=secondary,
                weapon_switch=weapon_switch,
                run=run,
                confirm=confirm,
                pause=pause,
                skip_intro=skip_intro,
            )
        }
    )


def test_input_router_unified_keyboard_headless() -> None:
    router = InputRouter(init_joysticks=False)
    router.process_pygame_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_d))
    router.process_pygame_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
    router.process_pygame_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LCTRL))
    router.process_pygame_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB))
    router.process_pygame_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_p))

    frame1 = router.sample_frame()
    assert frame1.for_player(KnightId.RED).dx == 1
    assert frame1.for_player(KnightId.RED).fire is True
    assert frame1.for_player(KnightId.RED).confirm is True
    assert frame1.for_player(KnightId.RED).secondary is True
    assert frame1.for_player(KnightId.RED).weapon_switch is True
    assert frame1.for_player(KnightId.RED).pause is True
    assert frame1.for_player(KnightId.BLUE) == PlayerInput()
    assert frame1.for_player(KnightId.GREEN) == PlayerInput()
    assert frame1.for_player(KnightId.YELLOW) == PlayerInput()

    # Edge-triggered confirm/weapon_switch/pause clear on next sample while held inputs remain.
    frame2 = router.sample_frame()
    assert frame2.for_player(KnightId.RED).dx == 1
    assert frame2.for_player(KnightId.RED).fire is True
    assert frame2.for_player(KnightId.RED).secondary is True
    assert frame2.for_player(KnightId.RED).confirm is False
    assert frame2.for_player(KnightId.RED).weapon_switch is False
    assert frame2.for_player(KnightId.RED).pause is False

    # Enter also triggers confirm on the active player.
    router.process_pygame_event(pygame.event.Event(pygame.KEYUP, key=pygame.K_d))
    router.process_pygame_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN))
    frame3 = router.sample_frame()
    assert frame3.for_player(KnightId.RED).dx == 0
    assert frame3.for_player(KnightId.RED).confirm is True


def test_input_router_joystick_events_and_deadzone() -> None:
    router = InputRouter(init_joysticks=False)
    router.process_pygame_event(pygame.event.Event(pygame.JOYAXISMOTION, joy=1, axis=0, value=0.2))
    router.process_pygame_event(pygame.event.Event(pygame.JOYAXISMOTION, joy=1, axis=1, value=-0.8))
    router.process_pygame_event(pygame.event.Event(pygame.JOYBUTTONDOWN, joy=1, button=0))

    frame1 = router.sample_frame()
    p2 = frame1.for_player(KnightId.BLUE)
    assert p2.dx == 0
    assert p2.dy == -1
    assert p2.fire is True
    assert p2.confirm is True

    router.process_pygame_event(pygame.event.Event(pygame.JOYHATMOTION, joy=1, value=(1, 0)))
    router.process_pygame_event(pygame.event.Event(pygame.JOYBUTTONUP, joy=1, button=0))
    frame2 = router.sample_frame()
    assert frame2.for_player(KnightId.BLUE).dx == 1
    assert frame2.for_player(KnightId.BLUE).fire is False


def test_input_router_keeps_joystick_open_and_reuses_slot_after_disconnect(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Joystick:
        def __init__(self, instance_id: int) -> None:
            self.instance_id = instance_id

        def get_instance_id(self) -> int:
            return self.instance_id

    opened: list[ReferenceType[Joystick]] = []
    instance_ids = iter((42, 71))

    def open_joystick(device_index: int) -> Joystick:
        assert device_index == 0
        joystick = Joystick(next(instance_ids))
        opened.append(ref(joystick))
        return joystick

    monkeypatch.setattr(pygame.joystick, "get_init", lambda: True)
    monkeypatch.setattr(pygame.joystick, "get_count", lambda: 1)
    monkeypatch.setattr(pygame.joystick, "Joystick", open_joystick)
    router = InputRouter(init_joysticks=True)
    assert opened[0]() is not None

    router.process_pygame_event(
        pygame.event.Event(pygame.JOYBUTTONDOWN, instance_id=42, joy=3, button=0)
    )
    assert router.sample_frame().for_player(KnightId.RED).fire

    router.process_pygame_event(pygame.event.Event(pygame.JOYDEVICEREMOVED, instance_id=42))
    assert opened[0]() is None
    assert router.sample_frame().for_player(KnightId.RED) == PlayerInput()

    router.process_pygame_event(pygame.event.Event(pygame.JOYDEVICEADDED, device_index=0))
    assert opened[1]() is not None
    router.process_pygame_event(
        pygame.event.Event(pygame.JOYHATMOTION, instance_id=71, value=(1, 0))
    )
    assert router.sample_frame().for_player(KnightId.RED) == PlayerInput(dx=1)


def test_replay_serialization_roundtrip(tmp_path: Path) -> None:
    rec = ReplayRecording(
        seed=0xCAFE_BABE,
        players=(KnightId.RED, KnightId.BLUE),
        frames=(
            _frame_p1(confirm=True),
            _frame_p1(dx=1, fire=True),
        ),
    )
    path = tmp_path / "sample.replay.json"
    save_replay(path, rec)
    loaded = load_replay(path)
    assert loaded == rec


def _build_scripted_campaign_frames() -> list[InputFrame]:
    """Script title, menu and map navigation without original disk assets."""
    frames: list[InputFrame] = []
    # Tick 0: Title -> Knight Select
    frames.append(_frame_p1(confirm=True))
    # Tick 1: Knight Select (keep 1 knight) -> Overworld
    frames.append(_frame_p1(confirm=True))
    # Missing original assets must not fabricate navigation or encounters.
    frames.append(_frame_p1(dx=1))
    frames.append(_frame_p1())
    frames.append(_frame_p1(dx=1))
    frames.append(_frame_p1(confirm=True))
    # Continue the input stream; real-disk combat has separate host replay tests.
    for tick in range(180):
        if tick < 70:
            frames.append(_frame_p1(dx=1, run=True))
        elif tick % 20 == 0:
            frames.append(_frame_p1(dx=1, fire=True))
        else:
            frames.append(_frame_p1(dx=0, fire=False))
    return frames


def test_campaign_navigation_and_replay_determinism_without_disks(tmp_path: Path) -> None:
    # Missing assets are deterministic for every replay seed.
    chosen_seed = 7
    probe = GameSession(seed=chosen_seed, start_scene=GameScene.OVERWORLD)
    # Probe navigation without inventing a replacement map.
    probe.step_tick(_frame_p1(dx=1))
    probe.step_tick(_frame_p1())
    probe.step_tick(_frame_p1(dx=1))
    probe.step_tick(_frame_p1(confirm=True))

    script = _build_scripted_campaign_frames()
    replay_path = tmp_path / "campaign.json"

    run1 = run_headless_session(
        ticks=len(script),
        seed=chosen_seed,
        frames=script,
        record_path=replay_path,
    )
    run2 = run_headless_session(
        replay_path=replay_path,
    )

    assert run1.ticks_executed == len(script)
    assert run2.ticks_executed == len(script)
    assert run1.final_hash == run2.final_hash
    assert run1.session.overworld.rules is None
    assert run1.session.last_status == "ORIGINAL DISKS REQUIRED"
    assert run1.scene in (GameScene.OVERWORLD, GameScene.COMBAT)


def test_menu_roster_and_overworld_pause() -> None:
    session = GameSession(seed=101, start_scene=GameScene.TITLE)
    session.step_tick(_frame_p1(confirm=True))
    assert session.scene == GameScene.KNIGHT_SELECT

    session.step_tick(_frame_p1(dx=1))
    assert session.selected_player_count == 2
    session.step_tick(_frame_p1(dx=-1))
    assert session.selected_player_count == 1
    session.step_tick(_frame_p1(confirm=True))
    assert session.scene == GameScene.OVERWORLD

    # Pause toggles cleanly without advancing simulation state.
    session.step_tick(_frame_p1(pause=True))
    assert session.paused is True
    session.step_tick(_frame_p1(confirm=True))
    assert session.overworld.total_turns == 0
    session.step_tick(_frame_p1(pause=True))
    assert session.paused is False


def test_cli_headless_record_and_replay(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    replay_file = tmp_path / "cli_replay.json"
    rc1 = main(
        [
            "--headless-ticks",
            "12",
            "--seed",
            "4242",
            "--record",
            str(replay_file),
        ]
    )
    out1 = capsys.readouterr().out.strip()
    assert rc1 == 0
    assert replay_file.is_file()

    rc2 = main(
        [
            "--headless-ticks",
            "12",
            "--replay",
            str(replay_file),
        ]
    )
    out2 = capsys.readouterr().out.strip()
    assert rc2 == 0
    assert out1 == out2


def test_assemble_stile_panorama_vertical_scroll() -> None:
    pic_a = np.full((200, 320), 3, dtype=np.uint8)
    pic_c = np.full((200, 320), 7, dtype=np.uint8)
    pic_b = np.full((200, 320), 11, dtype=np.uint8)
    words = [0] * 160 + [80] * 160 + [160] * 160
    pano = assemble_stile_panorama(words, (pic_a, pic_c, pic_b))
    assert pano.shape == (1200, 320)
    assert int(pano[0, 0]) == 3
    assert int(pano[450, 0]) == 7
    assert int(pano[1100, 0]) == 11


def test_knight_pick_routes_p1_input_and_edge_triggers_fire() -> None:
    session = GameSession(seed=7, start_scene=GameScene.KNIGHT_SELECT)
    session.knight_pick_active = True
    session.knight_pick_slot = 0  # SIR RICHARD -> KnightId.BLUE

    # Holding fire on two consecutive ticks only confirms once.
    session.selected_player_count = 2
    session.step_tick(_frame_p1(fire=True))
    assert session.picked_knights == [KnightId.BLUE]
    assert session.scene == GameScene.KNIGHT_SELECT
    session.step_tick(_frame_p1(fire=True))
    assert session.picked_knights == [KnightId.BLUE]

    # Single-player pick starts OVERWORLD and routes P1 (RED slot) input to BLUE knight.
    session2 = GameSession(seed=7, start_scene=GameScene.KNIGHT_SELECT)
    session2.knight_pick_active = True
    session2.knight_pick_slot = 0
    session2.step_tick(_frame_p1(confirm=True))
    assert session2.scene == GameScene.OVERWORLD
    assert session2.players == (KnightId.BLUE,)
    assert session2.overworld.current_knight_id == KnightId.BLUE

    session2.overworld.install(RULES, KINDS, 7)
    while session2.palette_fx.is_fading:
        session2.step_tick(_frame_p1())
    x = session2.overworld.current_actor.map_x
    session2.step_tick(_frame_p1(dx=1))
    session2.step_tick(_frame_p1(dx=1))
    assert session2.overworld.current_actor.map_x == x + 1
    assert session2.overworld.spent == 1


def test_status_and_proximity_location_transitions() -> None:
    session = GameSession(seed=1, start_scene=GameScene.OVERWORLD)
    session.overworld.install(RULES, KINDS, 1)
    session.step_tick(_frame_p1(secondary=True))
    session.step_tick(_frame_p1(secondary=True))
    assert session.scene == GameScene.OVERWORLD
    assert session.last_status == "ORIGINAL DISKS REQUIRED FOR SHEETS"
    actor = session.overworld.current_actor
    actor.map_x = actor.map_y = 50
    scan(session.overworld)
    session.step_tick(_frame_p1(confirm=True))
    session.step_tick(_frame_p1(confirm=True))
    assert session.scene == GameScene.OVERWORLD
    assert session.town_screen is None
    assert session.last_status == "ORIGINAL DISKS REQUIRED FOR TOWNS"
    assert session.overworld.day == 0


def test_game_over_resets_to_menu_and_music() -> None:
    calls: list[str] = []

    class _FakeBundle:
        def get_intro_player(self) -> None:
            return None

        def get_map_rules(self) -> MapRules:
            return RULES

        def get_turn_rules(self) -> TurnRules:
            return TURN_RULES

        def get_ai_map_rules(self) -> MapAiRules:
            return AI_RULES

        def get_test_picture(self, index: int) -> None:
            return None

        def load_title_music(self) -> None:
            calls.append("title")
            return None

    session = GameSession(
        seed=5,
        start_scene=GameScene.OVERWORLD,
        audio=AudioEngine(headless=True),
    )
    with patch.object(session, "asset_bundle", _FakeBundle()):
        session.overworld.game_over = True
        session.overworld.turn_rules = None
        session.step_tick(_frame_p1())
        assert session.scene == GameScene.GAME_OVER

        session.step_tick(_frame_p1(confirm=True))
        assert session.scene == GameScene.KNIGHT_SELECT
        assert session.overworld.game_over is False
        assert "title" in calls
        assert session.palette_fx.is_fading
        palette = session.palette_fx.snapshot()
        session.step_tick(_frame_p1())
        assert session.palette_fx.snapshot() != palette

        session.overworld.turn_rules = None
        session.scene = GameScene.GAME_OVER
        session.step_tick(_frame_p1(fire=True))
        assert session.scene == GameScene.KNIGHT_SELECT
        assert calls.count("title") == 2


def test_intro_skip_input() -> None:
    session = GameSession(seed=3, start_scene=GameScene.TITLE)
    session.step_tick(_frame_p1(skip_intro=True))
    assert session.scene == GameScene.KNIGHT_SELECT


def test_held_gamepad_fire_skips_only_the_intro() -> None:
    session = GameSession(start_scene=GameScene.TITLE)
    router = InputRouter()
    fire_down = pygame.event.Event(pygame.JOYBUTTONDOWN, joy=0, button=0)

    router.process_pygame_event(fire_down)
    session.step_tick(router.sample_frame())
    for _ in range(3):
        session.step_tick(router.sample_frame())
    assert session.scene == GameScene.KNIGHT_SELECT

    router.process_pygame_event(pygame.event.Event(pygame.JOYBUTTONUP, joy=0, button=0))
    session.step_tick(router.sample_frame())
    router.process_pygame_event(fire_down)
    session.step_tick(router.sample_frame())
    assert session.scene == GameScene.OVERWORLD


def test_held_gamepad_fire_starts_campaign_without_triggering_overworld_arrival() -> None:
    session = GameSession(seed=7, start_scene=GameScene.KNIGHT_SELECT)
    session.knight_pick_active = True
    session.knight_pick_slot = 0
    router = InputRouter(init_joysticks=False)
    fire_down = pygame.event.Event(pygame.JOYBUTTONDOWN, joy=0, button=0)
    fire_up = pygame.event.Event(pygame.JOYBUTTONUP, joy=0, button=0)

    router.process_pygame_event(fire_down)
    session.step_tick(router.sample_frame())
    assert session.scene == GameScene.OVERWORLD
    assert session.palette_fx.is_fading

    session.overworld.install(RULES, KINDS, 7)
    actor = session.overworld.current_actor
    actor.map_x = actor.map_y = 50
    scan(session.overworld)

    for _ in range(60):
        session.step_tick(router.sample_frame())
    assert not session.palette_fx.is_fading
    assert session.scene == GameScene.OVERWORLD
    assert session.last_status != "ORIGINAL DISKS REQUIRED FOR TOWNS"
    assert session.overworld.spent == 0

    router.process_pygame_event(fire_up)
    session.step_tick(router.sample_frame())
    router.process_pygame_event(fire_down)
    session.step_tick(router.sample_frame())
    session.step_tick(router.sample_frame())
    assert session.last_status == "ORIGINAL DISKS REQUIRED FOR TOWNS"


def test_map_key_translation_and_replay_roundtrip() -> None:
    router = InputRouter(init_joysticks=False)
    # Digits 1-9 pass through directly
    router.process_pygame_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_3))
    frame = router.sample_frame()
    assert frame.key == ord("3")
    assert InputFrame.from_dict(frame.to_dict()) == frame
    assert router.sample_frame().key == 0
    router.process_pygame_event(pygame.event.Event(pygame.KEYUP, key=pygame.K_3))

    # Plain Q, E, and Space must not emit map-key shortcuts next to WASD
    for ignored in (pygame.K_q, pygame.K_e, pygame.K_SPACE):
        router.process_pygame_event(pygame.event.Event(pygame.KEYDOWN, key=ignored))
        assert router.sample_frame().key == 0
        router.process_pygame_event(pygame.event.Event(pygame.KEYUP, key=ignored))

    # Shift+Q emits uppercase 'Q' (both via mod flag and held Shift key)
    router.process_pygame_event(
        pygame.event.Event(pygame.KEYDOWN, key=pygame.K_q, mod=pygame.KMOD_SHIFT)
    )
    shift_q = router.sample_frame()
    assert shift_q.key == ord("Q")
    assert InputFrame.from_dict(shift_q.to_dict()) == shift_q
    assert router.sample_frame().key == 0
    router.process_pygame_event(pygame.event.Event(pygame.KEYUP, key=pygame.K_q))

    router.process_pygame_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LSHIFT))
    router.process_pygame_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_q))
    assert router.sample_frame().key == ord("Q")
    router.process_pygame_event(pygame.event.Event(pygame.KEYUP, key=pygame.K_q))
    router.process_pygame_event(pygame.event.Event(pygame.KEYUP, key=pygame.K_LSHIFT))

    assert InputFrame.from_dict({"players": {}}).key == 0
