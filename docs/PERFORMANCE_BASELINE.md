# Performance baseline

The measurements below are from December 3, 2026 on Windows 10 build 19045,
Python 3.12.9, a Core i5-4460 with four logical CPUs and 31.9 GiB of reported
physical RAM. The GL tests selected an NVIDIA GeForce GTX 970 with driver 560.94.
The benchmark ran from a dirty working tree based on engine revision
`5ff3d9471bb9bb89abbbcf4039c16bce7b7e6b73`. The working-tree changes were
limited to the benchmark harness, tests, and documentation.

The baseline uses three fresh workers per configuration. Timing percentiles below
are the median of worker percentiles. Maxima and budget misses cover all workers.
The [benchmark guide](BENCHMARKING.md) explains the workload and commands.

## Synthetic headless

```powershell
uv run python -m scripts.benchmark_engine --output build/benchmark-baseline/synthetic
```

| Workload | Samples | Mean ms | Median ms | P95 ms | P99 ms | Max ms | Over 20 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Replay with title, selection and overworld | 6,000 | 0.0093 | 0.0075 | 0.0097 | 0.0676 | 0.5613 | 0 |
| Combat VM with 2 jobs | 6,000 | 0.0176 | 0.0150 | 0.0232 | 0.0605 | 2.6823 | 0 |
| Combat VM with 10 jobs | 6,000 | 0.2555 | 0.2333 | 0.3936 | 0.5643 | 22.5896 | 1 |

Idle RSS averaged 56.6 MiB and overworld samples averaged 56.8 MiB.
The lifetime high-water mark by the end of replay was 57.0 MiB.
The 10-job test showed an isolated 20 ms budget miss. Its cause is unknown.

The first launch took 1,668 ms and later launches had a median of 2,047 ms.
Filesystem cache state was uncontrolled. The median child import phase was
1,389 ms, followed by launcher and Python overhead at 274 ms. Asset-free
session construction took 0.206 ms.

## Original-disk campaign with headless PCM

```powershell
uv run python -m scripts.benchmark_engine --adf-dir disks --audio --soak-replays 50 --output build/benchmark-baseline/campaign
```

| Tick group | Samples | Mean ms | Median ms | P95 ms | P99 ms | Max ms | Over 20 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Campaign total | 6,285 | 0.4013 | 0.1499 | 0.4553 | 0.7257 | 258.67 | 13 |
| Overworld entry scene | 1,374 | 0.5799 | 0.2241 | 0.5477 | 1.1432 | 136.07 | 6 |
| Combat entry scene | 3,060 | 0.1781 | 0.1098 | 0.4570 | 0.6816 | 33.95 | 1 |

Every over-budget campaign tick changed scenes. Ranked by the median cost of each
transition, the largest were title to selection (250.12 ms), entering combat
(119.04 ms), entering a location (33.40 ms), entering the overworld from selection
(21.27 ms), and combat to loot (18.32 ms median and 33.95 ms maximum).
The measured tick includes host-side lazy asset and audio work. The transition
timings establish where to profile within those calls.

The first launch took 2,367 ms. Later launches had a median of 2,203 ms.
Child imports dominated at 1,320 ms, followed by session initialization at 322 ms,
launcher and Python overhead at 297 ms, and the first tick at 247 ms. LZSS and
RNC accounted for 292 ms and 166 ms per launch within those phases. ADF mount and
file reads were much smaller at 6 ms and 8 ms.

| Phase | Mean RSS MiB | Largest sampled RSS MiB |
|---|---:|---:|
| Before ADF mount | 56.6 | 57.0 |
| LZSS return | 62.5 | 64.8 |
| Initialized idle | 65.6 | 66.0 |
| Overworld | 78.8 | 80.1 |
| Combat | 78.3 | 78.4 |
| Location | 79.9 | 80.1 |

Three 50-cycle post-GC soaks each replayed 104,750 ticks, equivalent to about
35 minutes of simulation time per worker. They took 43–46 seconds per worker
at uncapped replay speed. RSS changed by −0.1 to −0.3 MiB between the first and
last cycles. The soak replay used the no-audio path and exercised repeated
session lifecycles. Sustained native graphics and audio allocation and
long-lived sessions require their own soak.

## One logical CPU and a 512 MiB commit cap

```powershell
uv run python -m scripts.benchmark_engine --adf-dir disks --audio --cpu-count 1 --memory-limit-mib 512 --output build/benchmark-baseline/restricted
```

| Windows host condition | Median launch ms | Tick P95 ms | Tick P99 ms | Max tick ms | Over 20 ms |
|---|---:|---:|---:|---:|---:|
| Default affinity and memory policy | 2,233 | 0.455 | 0.726 | 258.67 | 13 |
| CPU 0 affinity and 512 MiB per-process commit cap | 3,454 | 0.548 | 1.890 | 642.53 | 18 |

Both runs reached the same campaign state. The restricted case measured 65.4 MiB
idle RSS and a lifetime peak of 79.8 MiB by replay end. The experiment applied
both limits together. Their individual effects and allocation-pressure limits
require an isolated sweep.

## Offscreen presentation

These are steady, uncapped results at 960×768, using 700 synthetic replay ticks.
Each FPS figure includes the final GPU queue drain. CPU wall time measures
composition and submission. GPU elapsed queries run on a separate replay.
The [graphics matrix commands](BENCHMARKING.md#graphics-and-latency-matrix) reproduce
these settings when run with `--ticks 700`.

| Filter | Scaling | Completed FPS | CPU submit P95 ms | GPU query P95 ms |
|---|---|---:|---:|---:|
| Faithful | Integer | 5,414 | 0.278 | 0.057 |
| Scanlines | Integer | 4,925 | 0.308 | 0.061 |
| CRT | Integer | 3,101 | 0.463 | 0.189 |
| Smooth | Integer | 3,151 | 0.498 | 0.284 |
| ScaleFX | Integer | 2,889 | 0.636 | 0.138 |
| Faithful | Sharp bilinear | 4,130 | 0.432 | 0.061 |
| Faithful | Fit | 4,129 | 0.463 | 0.057 |

ScaleFX had the highest measured CPU submission P95 in the filter sweep. Smooth
had the highest GPU P95. In the faithful preset, context creation took 259 ms
and renderer construction took 109 ms per launch at the median.
The host's median clock bracket was 100 ns and median RSS read was 2.2–2.3 µs
in these runs.

### Classic and 2× HD with the original-disk route

The same 2,095-tick campaign ran offscreen with faithful filtering. The HD
case used a single synthetic RGBA picture override. Its other scenes used the
HD compositor's fallback assets where applicable. The first HD worker recorded
4,310 HD draws across warm-up, throughput and GPU query passes.

| Compositor | Completed FPS | CPU submit P95 ms | GPU query P95 ms | Peak process RSS MiB |
|---|---:|---:|---:|---:|
| Classic | 1,166 | 1.304 | 0.209 | 201.4 |
| 2× HD | 766 | 2.791 | 0.231 | 202.2 |

Use the Classic and HD commands from the graphics matrix with `--ticks 700`.
To produce the measured pack, use the following `pack.toml` and write the generated
picture to `pictures/test_8.png` within the pack. The original-disk replay controls
scene selection and performs the normal asset fallback.

```toml
schema_version = 1
name = "Benchmark pattern"
version = "1.0"
scale = 2
default_mode = "rgba"
fallback_filter = "nearest"
```

```python
from pathlib import Path
from PIL import Image

output = Path("build/benchmark-hd-pack/pictures")
output.mkdir(parents=True, exist_ok=True)
pattern = Image.effect_mandelbrot((640, 400), (-3, -2.5, 2, 2.5), 100)
pattern.convert("RGBA").save(output / "test_8.png")
```

## Window cadence and software latency

The window matrix used 550 disk-free replay ticks per worker and the faithful
filter. SDL reported 60 Hz. Run the window commands in the benchmark guide with
`--ticks 550` on the same display. FPS, percentiles and latency use the worker
median. Spike and missed-slot counts are totals across workers.

| Mode | Average FPS | 1% low FPS | Frame P95 ms | Frame P99 ms | Spikes | Estimated missed slots |
|---|---:|---:|---:|---:|---:|---:|
| Window, VSync requested | 59.82 | 30.57 | 18.10 | 20.51 | 13 | 21 |
| Window, VSync off | 49.73 | 26.52 | 21.61 | 23.92 | 15 | 18 |
| Window, VSync off, 30 FPS cap | 28.71 | 18.73 | 39.87 | 49.23 | 10 | 10 |
| Desktop fullscreen, VSync requested | 59.45 | 21.33 | 18.09 | 26.54 | 20 | 36 |
| Exclusive fullscreen, VSync requested | 59.82 | 27.62 | 17.43 | 23.45 | 15 | 21 |

| Mode | Enqueue to tick start P95 ms | Tick end to submit P95 ms | Enqueue to swap return P95 ms |
|---|---:|---:|---:|
| Window, VSync requested | 16.94 | 0.73 | 33.38 |
| Window, VSync off | 20.88 | 0.43 | 21.26 |
| Window, VSync off, 30 FPS cap | 0.07 | 43.82 | 44.24 |
| Desktop fullscreen, VSync requested | 16.76 | 0.75 | 33.90 |
| Exclusive fullscreen, VSync requested | 16.79 | 0.61 | 33.46 |

Swap-return cadence tracks the host loop. The latency probe starts at SDL
enqueue and ends before display scanout. Under these settings, VSync raised
the software enqueue-to-swap P95 by about 12 ms.
The cap moved more of the measured delay after the tick, where it gates
draw submission. Probe timing is phase-locked to the benchmark loop, so
the distribution depends on the event injection point and pacing mode.
The host reported a 1080×1920 surface for both fullscreen requests and
960×768 for windowed runs. Resolution and fullscreen policy both changed.

## Hardware and measurement limits

Physical minimum and recommended configurations require tests on a wider hardware
cohort. This machine establishes one observed configuration. CPU affinity and
Windows process-commit limits model specific resource restrictions on the same host.
Integrated graphics, storage-cold startup and physical input-to-photon timing
require separate measurements using the procedures in the benchmark guide.
