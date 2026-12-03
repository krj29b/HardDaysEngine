# Architectural Decision Records

Baseline architectural decisions for HardDaysEngine `1.0.0`.

## ADR-001: Runtime-Only Asset Decoding (Zero Embedded Game Data)

- **Status:** Accepted
- **Context:** The engine must interoperate with original Amiga disk images without redistributing protected graphics, audio, scripts, or gameplay tables.
- **Decision:** No original game assets, palettes, text strings, sound banks, or tuning tables are embedded in source code or tests. All binary containers (OFS/ADF volumes, LZSS/RNC1 streams, planar pictures, cels, arena layouts, hit sets, audio banks, modules, and runtime tables) are decoded at launch from user-supplied disk images under `assets/`.
- **Consequences:** Unit tests run exclusively on synthetic fixtures; real-disk integration tests are gated behind the `adf` marker and require local user disks.

## ADR-002: Five-Layer Architecture and Pure Integer 50 Hz Simulation Core

- **Status:** Accepted
- **Context:** Combat timing, overworld movement, AI decisions, and replay verification require exact cross-platform determinism independent of host frame rates or floating-point rounding.
- **Decision:** The codebase enforces a strict five-layer dependency direction (`cli -> app -> render -> assets -> sim`) verified by `.importlinter` and AST tests. `sim/` is the bottom layer, ticks at exactly 50.00 Hz (one PAL VBL) using pure integer and fixed-width arithmetic (`u8`/`u16`/`u32`, `s8`/`s16`/`s32`, truncating division), and forbids floating-point math, wall-clock calls, `random`, and I/O. Slower scene cadence uses integer tick divisors inside `sim/`. `render/` receives a `moderngl.Context` from `app/` and never imports `pygame`.
- **Consequences:** All randomness flows through explicit seeded `Rng` state, `sim/` stays importable standalone, and presentation/audio layers operate strictly as read-only consumers of simulation state.

## ADR-003: Self-Contained Headless Asset Layer and Fail-Fast Executable Loaders

- **Status:** Accepted
- **Context:** Asset extraction, validation, and HD template generation must run reliably in headless CI on Linux and Windows using only permissive dependencies, while executable table loaders must never silently misread unsupported disk revisions.
- **Decision:** All binary parsers under `src/harddaysengine/assets/` are implemented directly in Python using only permissive runtime dependencies (`numpy`, `Pillow`, `pydantic`) and import nothing from `render/` or `app/`. Executable loaders validate section CRC-32 checksums, surrounding instruction patterns, and Hunk relocations (via `MogCode`, `ProgramCode`, and bounded `StoreRun` walkers) before extracting operands or tables; any mismatch raises `MogVersionError` immediately rather than guessing or falling back to embedded defaults.
- **Consequences:** Extraction, manifest generation, HD pack validation, and tests run headlessly under a clean permissive dependency tree, and unsupported disk revisions fail loudly at load time.

## ADR-004: Decoupled Domain Model, Explicit AI State Machines, and Isolated Combat VM

- **Status:** Accepted
- **Context:** Disk-loaded animation and encounter scripts address actor fields by numeric byte offset, while gameplay and AI rules require maintainable domain structures free of cross-slot state leakage or out-of-bounds table reads.
- **Decision:** Gameplay logic under `sim/` uses typed actor fields, named stat/cooldown accessors, range-bounded decoded tables, and explicit `IntEnum` AI state machines. Byte-offset script access (`$A8`, `$C8`, `$CC`) and initial disk-record defaults are isolated inside a dedicated script-field adapter at the VM boundary. Each combat job owns isolated attack and hurt contact lists and receives a fresh work block for secondary script passes; contact masks enforce strict frame bounds and consistent mirrored coordinates. Pooled combat actors are zeroed on allocation, and trajectory slots are released whenever their owning job or actor terminates.
- **Consequences:** Domain code stays decoupled from binary layouts and free of cross-slot interference while remaining fully interoperable with user-supplied disk scripts.

## ADR-005: 320x256 Virtual Canvas and Render-Pure Retained Compositing

- **Status:** Accepted
- **Context:** Original pictures are 320x200 while PAL presentation targets a 320x256 canvas. Fight scripts emit ordered draw lists with per-draw mirror snapshots and permanent background stamps that would break if re-sorted by Y or reapplied on every host render call.
- **Decision:** The virtual canvas is fixed at `320x256` (`CANVAS_WIDTH = 320`, `CANVAS_HEIGHT = 256`) with the `320x200` game viewport centered at `GAME_OFFSET_Y = 28` (leaving 28-pixel top/bottom borders for optional HUD/debug overlays). `render/fight.py` consumes each tick's ordered draw list once into a retained indexed frame and a separately stamped background. Rendering uploads the completed frame with the active palette and never advances simulation, timers, or palette clocks.
- **Consequences:** Visual output is independent of host render rate, and pixel contracts are verifiable in synthetic tests without OpenGL or original disks.

## ADR-006: VBL-Driven Cutscene Generators and Integer 12-bit Palette State

- **Status:** Accepted
- **Context:** Intro and ending sequences nest frame loops, timed waits, wipes, and mid-pass script callbacks tied to 50 Hz PAL VBLs, while palette transitions (fades, color cycles, warning ramps, flashes) must stay deterministic and pixel-free inside `sim/`.
- **Decision:** Intro and ending sequences are decoded from `program` into immutable step plans (`IntroPlan`, `EndingPlan`) and executed one PAL VBL per `.advance()` call by Python generators (`IntroRun`, `EndingRun`) targeting pixel-agnostic `Protocol` canvases (`IntroCanvas`, `EndingCanvas`). All palette effects operate purely on 12-bit `$0RGB` integer arrays inside `sim/` (`PaletteFxState`, `ProgramPalette`, `MapColors`); expansion to 8-bit RGB happens strictly at presentation or export boundaries.
- **Consequences:** Cutscenes, wipes, and palette animations are snapshot-hashable and verifiable headlessly without opening a window, while permanent background stamps persist across scene buffers.

## ADR-007: Decoupled Audio Events, Event-Level Synthesis, and SDL Callback Ring

- **Status:** Accepted
- **Context:** Gameplay determinism requires sound-picker randomness and trigger ordering to match even in headless runs, while per-VBL `pygame.mixer.Sound` queueing drops or starves audio chunks when 50 Hz ticks meet 60 Hz display frames.
- **Decision:** Simulation code (`sim/sound.py`) never touches audio devices or sample buffers; it runs deterministic pickers on the shared `Rng` and emits one ordered `SoundRequest` stream (`PLAY`, `FIXED`, `RELEASE`, `START`). The host audio layer (`app/`) owns runtime sample-bank loading and symbolic slot relocation, an event-level four-channel Amiga Paula synthesizer (`app/synth.py`, `app/sound_front.py`, `app/paula.py`), and `.cmp`/MOD playback on the same renderer. Rendered PCM feeds a thread-safe ring buffer (`app/audio_stream.py`) drained by a `pygame._sdl2.audio.AudioDevice` callback at the exact render rate (`allowed_changes=0`).
- **Consequences:** Headless and audible runs execute the exact same deterministic PCM pipeline with zero simulation feedback and underrun-free playback on 60 Hz displays. Because `pygame._sdl2.audio` is an underscored module, `pygame-ce` upgrades are verified directly against `tests/unit/test_audio_stream.py`.

## ADR-008: Host Input Routing, Control Modes, and Fade/Edge Gating

- **Status:** Accepted
- **Context:** Local multi-player sessions with one gamepad need turn-following pad assignment without leaking inputs between knights, and level-polled fire buttons held across scene transitions or blocking fades would accidentally trigger menu, sheet, or village actions.
- **Decision:**
  1. `InputRouter` retains open joystick handles keyed by SDL instance ID so player slots remain stable while connected and new devices take the first free slot.
  2. `ControlMode` (`auto`, `standard`, `shared-pad`, configurable via `[input] mode` and `--control-mode`) lives strictly in `app/` above `InputFrame`. `auto` resolves to `shared-pad` whenever exactly one gamepad is connected, routing the pad (merged with P1 keyboard backup) to the active turn slot and splitting 2-human duels cleanly between the gamepad (initiator) and `WASD + Space` (defender).
  3. Scene, sheet, and overworld entry fades pass neutral input while fading, and transitions into menus, Practice returns, or the overworld latch held `fire`/`confirm` until release (`_map_fire_latch` is included in state hashes and campaign checkpoints).
- **Consequences:** `sim/`, `ReplayRecording`, and cross-mode replay hashes remain identical regardless of control mode, and held gamepad buttons never misfire on screen transitions.

## ADR-009: Opt-In GPU Presentation Presets and Live Display Preview

- **Status:** Accepted
- **Context:** Modern displays require aspect-locked scaling and optional pixel-art or CRT filters without disturbing the 320x256 indexed pixel output or simulation timing.
- **Decision:** Presentation is everything after the palette lookup of the 320x256 indexed canvas; it lives in `render/` (with window modes and refresh pacing in `app/`), never mutates simulation state, and rejects temporal frame blending/interpolation. `faithful` (crisp, aspect-correct pixels) is the default. Optional presets (`scanlines`, `crt`, `smooth`, `scalefx`) are opt-in via `[display]`, CLI, `F9`, or the `F10` live preview overlay drawn over the running scene. `PostProcessChain` exposes the cropped original RGB canvas (`u_orig_tex`) to multi-pass shaders such as the independent GLSL 330 core ScaleFX 3x shader implemented from published mathematical specifications.
- **Consequences:** Every preset yields identical replay hashes and bounded VRAM usage, and display settings can be tuned live over active gameplay.

## ADR-010: External HD Asset Packs and Parallel GPU HD Compositor

- **Status:** Accepted
- **Context:** Higher-resolution user-supplied art packs (offline upscales or hand-painted replacements) cannot run through the 320x256 `uint8` buffer without losing alpha blending, resolution, and Amiga 32-color palette effects.
- **Decision:** Provide an opt-in external HD pack system (`assets/hd_pack.py`, `schema_version = 1`, `pack.toml`, `pictures/`, `arenas/`, `cels/`), a 1x template exporter (`harddaysengine-extract --hd-template`), and a parallel OpenGL 3.3 GPU HD compositor (`render/hd_compositor.py`) with `F7` live Classic/HD toggling. Packs support `indexed`, `rgba` (with `<asset>__<variant>` overrides and live palette tinting), and `masked` (diffuse RGBA + 8-bit `.mask.png` slot recoloring) modes at uniform integer scales (`2..8`), with strict TOML validation and path-containment checks rejecting symlink/traversal escapes. Unreplaced 1x assets fall back cleanly in exact 2.5D draw order, permanent fight stamps render once into a retained HD background FBO, and all hitboxes, hurtboxes, obstacles, and replay hashes remain anchored strictly to the original disk geometry.
- **Consequences:** Classic mode stays the default with zero gameplay divergence between Classic and HD modes, and GPU memory stays bounded via a lazy LRU texture cache.

## ADR-011: Versioned Campaign Saves (`v3`) and Deterministic Replay Hashing

- **Status:** Accepted
- **Context:** Campaign saves and headless audit runs must restore exact simulation state across sessions and platforms without corrupting active games on invalid files.
- **Decision:** Campaign persistence lives in `app/campaign_save.py` using a strict Pydantic schema (`CampaignCheckpoint`, `version = 3`) capturing full integer simulation state: ordered roster, actors, inventories, lairs, calendar, PRNG state, palette clocks, encounter metadata, `_map_fire_latch`, and per-job combat/overworld state. Runtime asset references are rebuilt from user disks on load. Files are validated in a fresh session before swapping the active game and written atomically. Interactive save/load uses the `F8` panel when `[gameplay] save_load = true`, handled before gameplay input sampling.
- **Consequences:** Incompatible state-layout changes require an explicit schema version bump, invalid save files cannot disrupt an active session, and campaign checkpoints match headless replay hashes.

## ADR-012: Isolated Input Diagnostics and Zero-Game-Data Runtime Snapshots

- **Status:** Accepted
- **Context:** Troubleshooting hardware gamepad quirks or runtime crashes requires structured telemetry that users can share publicly without leaking copyrightable Amiga disk data.
- **Decision:**
  1. Provide a standalone `harddaysengine-input-diagnostics` console tool (`cli/input_diagnostics.py`, `app/input_diagnostics.py`) isolated from `sim/`, `render/`, `assets/`, OpenGL, audio, and disk loading. It tracks `Joystick` and optional `Controller` handles strictly by SDL instance ID and emits bounded (`--max-records`), flushed UTF-8 JSON Lines (`schema_version: 1`) coalescing continuous axis noise while preserving threshold crossings and causal order.
  2. Provide read-only `F12` on-demand snapshots and automatic unhandled-exception crash dumps in `app/debug_dump.py` (`--debug-dump-dir`, `--crash-dumps`). Snapshots are built strictly via an explicit allowlist (`contains_adf_data: false`, `schema_version: 1`) containing environment/GL/SDL metadata, a 60-frame input ring, non-reversible `program`/`mog` SHA-256 fingerprints, and numeric/enum simulation state — excluding all disk bytes, asset filenames, decoded strings, tables, palettes, pixels, and PCM samples.
- **Consequences:** Users can safely attach diagnostic logs and crash dumps to public bug reports without perturbing replay hashes or exposing original disk content.

## ADR-013: Unified Tag Release Pipeline and Self-Auditing Windows Portable Builds

- **Status:** Accepted
- **Context:** Publishing PyPI packages and Windows portable archives from separate manual workflows risks source drift, and frozen Windows bundles must ship complete third-party license notices for all redistributed Python and native libraries.
- **Decision:** `.github/workflows/publish.yml` validates that `v<version>` tags match both package version declarations, runs the full quality gate, builds Python sdists/wheels (published via PyPI Trusted Publisher) and x64/x86 PyInstaller Windows portable ZIPs from the exact same commit, and verifies extracted archives before release publication. `scripts/build_windows.py` walks transitive runtime dependencies solely from `harddaysengine` (excluding build-only packages and passing `--exclude-module setuptools` and `--exclude-module pkg_resources`), embeds `LICENSE.txt`, `NOTICE.txt`, and a dynamically generated `THIRD_PARTY_LICENSES.txt` containing mandatory FTL, IJG, and LGPL-2.1 notices plus full native DLL license texts, and fails the build on any uncovered DLL in `_internal/` or empty license section.
- **Consequences:** PyPI and GitHub Releases always ship identical verified source, and Windows portable bundles self-audit against dependency and license regressions on every build.

## ADR-014: Parallel Quality Gate and Automated Repository Hygiene

- **Status:** Accepted
- **Context:** A multi-layer engine with ~2,000 tests needs fast, strict static and runtime verification in both local development and CI without inline rule suppressions.
- **Decision:** Development and CI target Python 3.12 (`.python-version = 3.12`, `requires-python >= 3.12`). `scripts/quality_gate.py` executes seven static checks concurrently via `ThreadPoolExecutor` (`ruff format --check`, `ruff check`, `pyrefly`, `lint-imports`, `radon cc` failing on rank >= C, `unref src tests scripts`, and `deptry src`), halting immediately on any failure, then runs `pytest -n auto --dist worksteal -m "not gl"` with Python 3.12 `core = "sysmon"` coverage. Inline suppressions (`# noqa`, `# type: ignore`) are forbidden, and automated unit tests enforce both architectural layer boundaries and repository hygiene across `src/`, `tests/`, and `docs/`.
- **Consequences:** Full local and CI verification stays fast (~1–2 minutes even with real-disk suites) while catching typing, complexity, dead-code, dependency-drift, and boundary regressions automatically.

## ADR-015: Unified Turn-Following Keyboard Layout

- **Status:** Accepted (supersedes the per-slot keyboard and 1-pad duel keyboard split in ADR-008)
- **Context:** Four separate static keyboard layouts (`Arrows`, `WASD`, `IJKL`, `Numpad`) and a mode-dependent duel keyboard split forced players to remember different keys depending on portrait slot and gamepad count, while unshifted `Q`/`E`/`Space` overworld shortcuts collided with `WASD` movement and `Space` confirm.
- **Decision:**
  1. Across all `ControlMode` values (`auto`, `standard`, `shared-pad`), `InputRouter` routes one unified keyboard layout (`PRIMARY_KEY_BINDINGS`: `WASD` movement, `Space` fire/confirm, `Enter` confirm, `Left Ctrl` map status, `Tab` end turn, `P` pause) to `targets.primary`, and routes `DUEL_SECOND_PLAYER_BINDINGS` (`Arrow keys` movement, `Right Shift` fire, `P` pause) to `targets.duel_opponent` during 2-human duels (`PVP_DUEL` and `Practice`).
  2. `ControlMode` governs gamepad routing only (`standard`: pads `0..3` to slots `0..3`; `shared-pad`: pad `0` to `targets.primary`), merged with the unified keyboard on `targets`. Pause from any active slot forwards to slot 0.
  3. Live `InputFrame.key` extraction keeps digits `1`–`9` and requires `Shift+Q` to quit on the overworld, removing live `E` and `Space` key-code extraction while `GameSession` retains replay compatibility for recorded `frame.key` values. Host overlays (`F8` save menu and `F10` display preview) accept both `Arrows` and `WASD`.
- **Consequences:** Every player uses the exact same keyboard controls regardless of turn order or connected gamepads, accidental overworld turn-end/quit/status triggers beside `WASD` are eliminated, and `sim/`, `ReplayRecording`, and replay hashes remain unchanged.
