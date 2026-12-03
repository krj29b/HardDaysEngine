# HardDaysEngine

[![CI](https://github.com/krj29b/HardDaysEngine/actions/workflows/ci.yml/badge.svg)](https://github.com/krj29b/HardDaysEngine/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/krj29b/HardDaysEngine)](https://github.com/krj29b/HardDaysEngine/releases)
[![PyPI](https://img.shields.io/pypi/v/harddaysengine)](https://pypi.org/project/harddaysengine/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Play *Moonstone: A Hard Days Knight* on modern systems with your original Amiga disks.
Choose a knight, explore the overworld, and enter lairs for real-time sword fights. Play solo or
take turns on the map with up to four local players.

**[Download for Windows (x64 / x86)](https://github.com/krj29b/HardDaysEngine/releases)** | [Screenshots](#screenshots) | [Controls](#controls) | [Run from source](#run-from-source)

## Screenshots

| Red Dragon (`crt` preset) | Knight duel (`smooth` preset) |
| --- | --- |
| ![Red Dragon breathing fire in combat with CRT preset][shot-dragon-crt] | ![Red and Blue knights duelling in the glen with Smooth preset][shot-duel-smooth] |

*Captured at 4× integer scale (`playfield` crop) from original Amiga disks in HardDaysEngine (`crt` and `smooth` presets). Screenshots are shown solely to illustrate the engine; no game data is included in this repository.*

[shot-dragon-crt]: https://github.com/user-attachments/assets/748a6395-e492-4ec4-b0b1-2625c37b6d7e
[shot-duel-smooth]: https://github.com/user-attachments/assets/2b1e69a7-ac0c-406f-ab3f-7adf9f715a2c

## Play on Windows

You need the three original Amiga `.adf` disk images and an OpenGL 3.3 graphics driver.
The Windows build includes Python and the engine's libraries.

1. Open a release with a Windows build. Under **Assets**, download `HardDaysEngine-Windows-x64.zip`
   for 64-bit Windows or `HardDaysEngine-Windows-x86.zip` for 32-bit Windows if available.
2. Extract the whole ZIP and copy your three disk images into its `disks` folder.
3. Double-click `HardDaysEngine.exe` and press Enter at the title screen.

## Bring Your Own Amiga Disks

This repository contains **no game data**. Place your three original Amiga disk images (901,120-byte `.adf` files, any filenames) into `./disks/`, or specify their location using:

1. `--adf-dir <path>`
2. `HARDDAYSENGINE_ADF_DIR` environment variable
3. `adf_dir = "<path>"` in `config.toml`

Never commit `.adf` images or anything extracted from them.

## Optional Campaign Saves

Add the following to `config.toml` to enable saving and loading:

```toml
[gameplay]
save_load = true
```

Press **F8** in the main menu to load, or on the overworld to save or load. Use **Up/Down** or **W/S**
to choose, **Enter** to select and **Esc** to close the panel. Saves use one slot,
`campaign-save.json`, beside the selected config file. Saving again replaces that slot.
Loading resumes the saved turn. The option defaults to `false`.

## Controls

At the title, press Space or Enter to open the menu. `W`/`S` selects a row; `A`/`D` on the
player-count row chooses 1–4 humans. Select Start, then choose portraits with `A`/`D`
and confirm each with Space or Enter. All human players share the same unified keyboard layout
on their turn, regardless of whether gamepads are connected.

| Context | Active player keys |
|---|---|
| Move on the map / move a sheet or town pointer | `W` / `A` / `S` / `D` |
| Enter a nearby place or lair / select a pointer region | `Space` or `Enter` |
| Choose a row when several map destinations overlap | `1`–`9` |
| Status on the map | `Left Ctrl` |
| End the current map turn | `Tab` |
| Fight | `W` / `A` / `S` / `D` + `Space`; direction selects the sword move, guard or dagger throw (`S` + `Space` breaks free when grabbed/hung) |
| 2-player duel (`PVP` / `Practice`) — 2nd knight | `Arrow keys` (move) + `Right Shift` (fire) |
| Pause map or combat | `P` |
| Continue a message or Next Day | Press and release `Space` or `Enter` |
| Leave a sheet or town | Move the pointer to its close/Exit region and confirm |
| Quit the campaign to farewell on the map | `Shift+Q` |
| Toggle Classic vs. External HD pack (not recorded in replays) | `F7` |
| Cycle filter preset (not recorded in replays) | `F9` (`Shift+F9` backwards) |
| Open live display preview | `F10` |
| Toggle fullscreen (not recorded in replays) | `F11` or `Alt+Enter` |
| Save runtime debug state snapshot — no ADF data (not recorded in replays) | `F12` |

Practice uses two human knights (`WASD + Space` vs. `Arrows + Right Shift`). All nine creature handlers, loot, shops, services,
place callers and the original ending are implemented; playing the campaign requires the original disks.

### Gamepad Controls & Control Modes

| Gamepad input | Action |
|---|---|
| D-pad or Left stick | Move on the map, move pointers, choose fight moves |
| Button 0 (A) | Fire, confirm menus/dialogs, skip intro |
| Button 1 (B) | Open status sheet on the map / secondary action |
| Button 2 (X) | End current map turn / weapon switch |
| Button 7 (Start) | Pause map or combat / confirm |

HardDaysEngine supports configurable host control modes via `--control-mode` or `[input] mode` in `config.toml` (CLI wins over config; replay compatibility is unchanged):

| Mode | Behaviour |
|---|---|
| `auto` *(default)* | Switches dynamically as gamepads are connected or removed: uses `shared-pad` whenever **exactly 1 gamepad** is connected, and `standard` when 0 or 2+ gamepads are connected. |
| `standard` | Static per-slot gamepad routing: gamepad slots 0–3 map to players 1–4, merged with the unified keyboard on the active player (and `Arrows + Right Shift` for the 2nd knight in duels). |
| `shared-pad` | Pass-the-pad mode: the connected gamepad always follows the active human knight across menus, overworld, towns, sheets, services, and fights, merged with the unified keyboard (`WASD + Space`, `Left Ctrl`, `Tab`, `P`, `1`–`9`, `Shift+Q`). In two-human duels (`PVP` and `Practice`), the **duel initiator** uses the gamepad + `WASD + Space` and the **second knight** uses **`Arrow keys` + `Right Shift` (fire)**. |

For detailed router behaviour, controller compatibility notes, and USB vs Bluetooth troubleshooting with `harddaysengine-input-diagnostics`, see [docs/INPUT_AND_DIAGNOSTICS.md](docs/INPUT_AND_DIAGNOSTICS.md).

## Run from Source

```powershell
uv sync                                  # install runtime + dev dependencies (Python 3.12)
uv run harddaysengine --list-disks          # verify your three .adf images are detected
uv run harddaysengine                       # launch the game (default 3x scale)
```

Useful CLI flags:

- `--scale <N>`: initial window size, 1..8 canvas pixels per pixel (default `3`)
- `--filter faithful|scanlines|crt|smooth|scalefx`: presentation preset (default `faithful`, crisp pixels without effects)
- `--scale-mode integer|sharp-bilinear|fit`: viewport scaling mode (default `integer`)
- `--aspect square|pal`: source pixel shape (default `square`; `pal` gives 4:3 on the full 320x256 frame)
- `--crop full|playfield`: show the full 320x256 PAL canvas or crop to the 320x200 playfield (default `full`)
- `--fullscreen off|desktop|exclusive`: start windowed, borderless desktop fullscreen, or exclusive fullscreen (default `off`)
- `--vsync` / `--no-vsync`: enable or disable vertical sync (default `true`; `--no-vsync` presents once per 50 Hz tick)
- `--surround off|blur|solid`: decorative widescreen side-bar fill (default `off`)
- `--hd-pack <DIR>`: external HD asset pack directory (overrides `HARDDAYSENGINE_HD_PACK_DIR` and `[display] hd_pack_dir`)
- `--hd-mode off|auto|on`: HD asset pack activation mode (default `auto`: active whenever a pack directory is configured)
- `--control-mode auto|standard|shared-pad`: host gamepad routing mode (default `[input] mode` or `auto`)
- `--debug-dump-dir <DIR>`: output folder for `F12` and automatic crash state snapshots (overrides `HARDDAYSENGINE_DEBUG_DUMP_DIR` and `[debug] dump_dir`, default `./debug-dumps`)
- `--crash-dumps` / `--no-crash-dumps`: enable or disable automatic crash state snapshots on unhandled errors (default `[debug] crash_dumps` or `true`)

Display and input settings can also live in `config.toml` (CLI flags win; unknown keys are an error):

```toml
[input]
mode = "auto"               # auto, standard, shared-pad

[debug]
# dump_dir = "debug-dumps"  # folder for F12 / crash JSON snapshots (no ADF data)
crash_dumps = true          # write crash-dump-*.json on unhandled exceptions

[display]
scale = 4
filter = "crt"
scale_mode = "integer"
aspect = "square"
crop = "full"
fullscreen = "off"
vsync = true
crt_mask = "aperture"       # aperture, shadow, none
crt_mask_strength = 0.25    # 0.0..1.0
crt_scanlines = 0.65        # 0.0..1.0
crt_curvature = 0.08        # 0.0..0.3 (0 disables curvature and corner mask)
crt_bloom = 0.22            # 0.0..1.0 (0 disables bloom)
surround = "off"            # off, blur, solid
surround_brightness = 0.28  # 0.0..1.0 (blur mode)
surround_color = "#101014"  # #RRGGBB (solid mode)
# hd_pack_dir = "path/to/my-hd-pack"
hd_mode = "auto"            # off, auto, on
```

Press **F10** while playing to open the live display preview. Use **Up/Down** or **W/S** to choose a setting
and **Left/Right** or **A/D** to change it. Select `crt` to adjust scanlines, mask pattern and strength,
curvature, and bloom, or toggle **HD mode** when an HD pack is loaded (**F7** toggles Classic ↔ HD
instantly without opening the menu). **Enter** applies the settings for the current session. **Esc**
or **F10** discards the preview. **F11** still toggles fullscreen.

Presentation presets (`--filter` or `F9` / `Shift+F9` at runtime; all presets run strictly after the palette lookup and never affect simulation or replay hashes):

| Preset | Look |
|---|---|
| `faithful` *(default)* | Even, crisp pixels at the selected aspect and scale mode with no effects |
| `scanlines` | Crisp pixels with output-grid scanlines (no non-integer moiré banding) |
| `crt` | Linear-light intensity-widening scanline beams, aperture/shadow phosphor mask, optional barrel curvature + rounded bezel, and separable bloom |
| `smooth` | 4× xBR-style edge-directed upscaler preserving 90° corners and dithered textures across palette cycling |
| `scalefx` | Multi-pass 3× ScaleFX edge-resolving upscaler handling 45°, 2:1, and 3:1 slopes while preserving 90° corners, thin 1px details, and dithered textures |

- `--inspect-assets`: launch the 50 Hz ModernGL Lair Background, Sprite, and Hitbox Inspector (`--cel kn4 --background fol1.t`; supports `--hd-pack <DIR>` and live `F7` Classic ↔ HD preview with scaled `collide.hit` wireframes)
- `--extract-assets`: unpack ADF assets into `--output-dir` (default `./build/assets`) with `manifest.json`
- `--inspect-assets --headless-frames <N>` renders `N` inspector frames offscreen using OpenGL 3.3 (in Classic or HD mode when `--hd-pack` is given). Add `--screenshot <file.png>` to save the final frame.
- `--headless-ticks <N>` runs `N` gameplay simulation ticks without opening a window and prints the final scene and state hash.
- `uv run harddaysengine-input-diagnostics --output build/input.jsonl`: standalone SDL input diagnostics for inspecting connected keyboards, mice, raw joysticks, and mapped game controllers (no game window or disks required). See [docs/INPUT_AND_DIAGNOSTICS.md](docs/INPUT_AND_DIAGNOSTICS.md) for current router details and USB vs Bluetooth controller comparison steps.

## External HD Asset Packs

HardDaysEngine supports optional user-supplied **2× / 3× / 4× HD asset packs** (see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) §14 and ADR-010) composited on the GPU in OpenGL 3.3 without ever touching the deterministic 50 Hz simulation or replay hashes. Unreplaced assets fall back automatically to the original disk art, so partial packs work cleanly.

```powershell
# 1. Generate a ready-to-paint HD pack scaffold from your local disks into build/
uv run harddaysengine-extract --hd-template --output-dir build/my-hd-pack

# 2. Validate pack.toml, dimensions, color modes, masks, and anchor bounds
uv run harddaysengine --validate-hd-pack build/my-hd-pack

# 3. Preview HD art + scaled collide.hit hitboxes in the inspector (F7 toggles Classic <-> HD)
uv run harddaysengine-inspect --hd-pack build/my-hd-pack --cel kn4 --background fol1.t

# 4. Play with the HD pack (F7 toggles Classic <-> HD at any time; F10 opens Display Preview)
uv run harddaysengine --hd-pack build/my-hd-pack

# 5. Generate side-by-side Classic vs. HD visual QA contact sheets into build/audit/
uv run python scripts/audit_shots.py --hd-pack build/my-hd-pack --hitboxes
```

Pack resolution priority: `--hd-pack <DIR>` > `HARDDAYSENGINE_HD_PACK_DIR` > `[display] hd_pack_dir` in `config.toml`. HD packs live outside this repository; never commit extracted templates or copyrighted game art.

## Architecture

HardDaysEngine is an independent Python reimplementation of the 1991 Amiga game. It runs a deterministic 50 Hz simulation in Python 3.12+ and uses ModernGL and `pygame-ce` for presentation. The codebase is organized into strict unidirectional layers (`cli -> app -> render -> assets -> sim`):

- **Simulation (`src/harddaysengine/sim/`)**: deterministic 50 Hz integer/fixed-point kernel (persistent combat jobs and handlers, pixel map, turn scheduler, sheets and places, palette FX, PRNG). No floats, no wall clock, no `random`, no I/O.
- **Assets (`src/harddaysengine/assets/`)**: reads original Amiga `.adf` disk images (OFS) at runtime, unpacks RNC1/LZSS streams, and decodes pictures, cels, `collide.hit` attack sets, `.t` arena layouts, `program`/`mog` hunk tables, and audio banks.
- **Render (`src/harddaysengine/render/`)**: ModernGL (OpenGL 3.3 core) `320x256` virtual canvas, indexed palette textures, presentation presets (`faithful`, `scanlines`, `crt`, `smooth`, `scalefx`) with optional widescreen surround, and debug hitbox overlay.
- **App & CLI (`src/harddaysengine/app/`, `src/harddaysengine/cli/`)**: `pygame-ce` window host, 50 Hz fixed-timestep loop, keyboard/gamepad input, audio mixer, and CLI entry points.

## Development & Verification

See the [engine benchmarking guide](docs/BENCHMARKING.md) for reproducible runtime,
memory, display, and software input-latency measurements.

```powershell
uv run python scripts/quality_gate.py    # ruff format/lint, Pyrefly, import-linter, radon, unref, deptry, pytest
uv run pytest -m "not adf and not gl"    # unit tests needing neither disks nor OpenGL
uv run pytest -m adf                     # integration tests against your local ./disks/*.adf
uv run pytest -m gl                      # ModernGL rendering tests
uv run python scripts/verify_campaign.py                              # input-only campaign replay + reviewed checkpoints
uv run python scripts/audit_shots.py --present crt --size 1920x1080  # per-preset presentation contact sheets into build/audit/
```

The campaign command writes `build/campaign/replay.json`, `verification.json` (checkpoint
and final SHA-256 state hashes), and `campaign.png`. It selects four human knights, walks
into a lair, wins with starting equipment, takes loot, buys a potion in Highwood, and advances
the day and moon. It replays the saved inputs in a fresh session and verifies every checkpoint;
rendering must leave those hashes unchanged. This is one integration route, alongside the
separate creature, place, ending and audio tests. Generated game-derived files stay in `build/`.
Use `--adf-dir <path>` or `--out-dir <path>` to change the command's paths.

See [AGENTS.md](AGENTS.md) for contributor/agent rules and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [docs/DECISIONS.md](docs/DECISIONS.md) for technical documentation.

## Acknowledgements

HardDaysEngine is a homage to *Moonstone: A Hard Days Knight* and to the people who created it,
above all Rob Anderson, and to Mindscape, who published it in 1991. This project exists out of
admiration for their work and aims to keep the game playable on modern systems for players who own
the original Amiga disks.

Thanks also to the wider Amiga preservation and retro-computing community for documenting classic
Amiga file systems, graphics formats, and audio hardware over the decades, and to the brave
playtesters who test builds, report bugs, and share controller diagnostics.

## License

MIT License — see [LICENSE](LICENSE).

*Moonstone: A Hard Days Knight* is (c) 1991 Mindscape / Rob Anderson. This license covers the `harddaysengine` source code only, not the original game or any data extracted from it.

This is an independent, unofficial fan project. It is not affiliated with, endorsed by, or sponsored by Mindscape, Rob Anderson, or any current rights holder of *Moonstone*. All trademarks belong to their respective owners; the game's title is used only to describe compatibility. You must own the original game to use this software.
