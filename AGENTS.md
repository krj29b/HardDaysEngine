# AGENTS.md: onboarding for AI coding agents

You are working on **HardDaysEngine**, an independent Python reimplementation of *Moonstone: A Hard
Days Knight* (Mindscape, 1991, Amiga). It has a deterministic 50 Hz integer simulation core and a
ModernGL + `pygame-ce` presentation layer. This file is the **entry point for every agent session**.
Read it fully before touching code. (`GEMINI.md` only points here.)

## 1. Read in this order

1. `AGENTS.md` (this file): rules and workflow.
2. [docs/DECISIONS.md](docs/DECISIONS.md): baseline architectural decision records (`ADR-001` through
   `ADR-014`). Don't contradict an ADR without adding a new one that supersedes it.
3. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): the architecture, binary format, and timing
   specification. Implementation is written **from this document** and verified against the test
   suite.

## 2. Session protocol (follow every time)

1. **Clarify scope.** Confirm the user's request and identify the affected layers and modules.
2. **Study the spec.** Read the relevant section of [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and
   any governing ADR in [docs/DECISIONS.md](docs/DECISIONS.md). If the spec is missing or ambiguous,
   extend it first from the current codebase and requirements, then implement.
3. **Implement with tests.** Satisfy every requirement and cover new or changed behaviour with tests.
4. **Verify.** Run `uv run python scripts/quality_gate.py`. Every gate must pass: ruff format,
   ruff lint (McCabe ≤ 10), Pyrefly, import-linter, radon (no function graded C or
   worse), unref, deptry, pytest.
5. **Record lasting invariants.** Add a new ADR to [docs/DECISIONS.md](docs/DECISIONS.md) (starting
   at `ADR-015`) only for lasting architectural invariants or when superseding an existing ADR.
6. **Commit.** Use short, purely technical commit messages, one logical change per commit where
   practical.

## 3. Hard rules

### Legal and provenance (ADR-001)
- **Never commit game data.** That covers `*.adf`, and anything extracted from the disks: pictures,
  cels, PNG exports, audio, modules, hunk executables, tables, and fixtures derived from real
  disks. `.gitignore` covers `disks/` and `build/`, but you're still responsible.
- **Runtime data loading.** Never paste byte tables, strings, scripts, or palettes from original
  executables into source. Original tables (animation, timing, AI, audio, UI) are **read at
  runtime** from the user's own `program` / `mog` files on their `.adf` disks.
- Tests that need real disks use `@pytest.mark.adf` and the `adf_dir` fixture, which skips when no
  disks are found. CI tests use **synthetic** ADF images built in `tests/fixtures/`.

### Determinism (`src/harddaysengine/sim/`)
- **No floats.** Integers only; fixed point where needed. Wrap to 16 or 32 bits explicitly where
  the simulation rules specify fixed-width wrapping.
- **Truncating integer division.** Use the integer arithmetic helpers in `sim/` for truncating
  division, modulo, and fixed-width wrapping rather than Python floor division `//`.
- **No `random`, `time`, `datetime`, `pathlib`, `os` or any I/O** in `sim/`. Use the simulation PRNG.
  Everything advances in 50 Hz ticks (one PAL VBL per tick).
- Preserve the deterministic **order** of entity updates and PRNG draws.
- These rules are enforced by `.importlinter` and `tests/unit/test_layering.py`.

### Layering (`.importlinter`)
`cli -> app -> render -> assets -> sim`. A layer may import only layers to its right.
- `sim` imports no framework, no I/O module, and no other `harddaysengine` layer.
- `assets` never imports `pygame` or `moderngl`, so it runs headless in CI.
- `render` never imports `pygame`. It receives a `moderngl.Context` from `app`.

### No rigour theatre
- Never write `pass`, `TODO`, `...` bodies, placeholder returns, or `# type: ignore` /
  `# noqa` just to silence a gate. Every function is a complete implementation. If something
  can't be implemented yet, don't add it.
- Never weaken a gate config to make it pass. Fix the code, or propose an ADR and ask the user.

### Performance
- **No per-pixel Python loops at runtime.** Use numpy or a shader. Decoding at extraction time may
  loop when the data is small, but prefer numpy for bitplane conversion.

### Code quality
- Python 3.12+, fully typed (checked by Pyrefly), ruff clean, `dataclass(slots=True, frozen=True)` for
  decoded records.
- When implementing behaviour described in the spec, cite the spec section in the docstring,
  for example `"""Picture loader (ARCHITECTURE.md §4.2)."""`.

## 4. Commands

```powershell
uv sync                                  # install deps (Python 3.12, see .python-version)
uv run python scripts/quality_gate.py    # the full gate (with coverage); must be green before DONE
uv run pytest -q tests/unit/test_foo.py  # fast, low-output iteration (no coverage table)
uv run pytest -q -m "not adf and not gl" # tests needing neither disks nor OpenGL
uv run pytest -q -m adf                  # tests needing the real disks
uv run lint-imports                      # layering contracts only
uv run harddaysengine --version
uv run harddaysengine --list-disks
```

Use `uv run pytest -q` for iterative test runs (`addopts` defaults to `--tb=short` without
coverage to keep context compact); coverage is enforced by `scripts/quality_gate.py`.

ADF location, in priority order: `--adf-dir`, then the `HARDDAYSENGINE_ADF_DIR` environment variable,
then `adf_dir =` in `config.toml`, then `./disks/`.

## 5. When stuck

- Work solely from `docs/ARCHITECTURE.md`, `src/`, and `tests/`.
- If behaviour is underspecified or ambiguous, document the clarified rule in `docs/ARCHITECTURE.md`
  and cover it with unit/integration tests.
- You'd need to change architecture → stop, write a `PROPOSED` ADR in [docs/DECISIONS.md](docs/DECISIONS.md) (starting at `ADR-015`), and ask
  the user.
