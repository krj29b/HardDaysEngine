# Engine benchmarking

Run from the repository root with the development environment installed by `uv sync`.
The harness writes `results.json` and `report.md` to `build/benchmark` by default.
Each repeat launches a fresh worker. Use distinct output directories for different configurations.
Run the jobs sequentially on an otherwise idle machine, with a fixed power plan and display mode.
Use `--help` for the argument reference.

See the [measured baseline](PERFORMANCE_BASELINE.md) for the initial host results.

```powershell
uv run python -m scripts.benchmark_engine --output build/benchmark/synthetic
uv run python -m scripts.benchmark_engine --adf-dir disks --audio --soak-replays 100 --output build/benchmark/campaign
uv run python -m scripts.benchmark_engine --cpu-count 1 --memory-limit-mib 512 --output build/benchmark/restricted
uv run python -m scripts.benchmark_engine --baseline build/benchmark/synthetic/results.json --output build/benchmark/compare
```

The default workload uses 2,000 ticks, 120 warm-up ticks, and three fresh workers.
Raise `--repeats` to five or more for comparisons, and repeat the comparison on a second occasion.
With `--adf-dir`, the application plays the existing campaign acceptance route
from architecture §12.41. It records that route before measurement and verifies the final
state against an independent replay that validates the recorded checkpoints. All workers
also compare full workload and stress digests. The synthetic replay visits title, selection,
and overworld, where it runs the disk-free path. Synthetic combat runs the VM directly
with 2 and 10 occupied jobs, overlapping body and weapon draws. The 10-job case saturates
the current pool under controlled script and contact work. More expensive original scripts,
asset misses, and rendering work can produce larger costs. The stress case runs a combat
frame on every measured iteration so per-frame costs are visible.

## What the recording measures

| Metric | Measurement boundary |
|---|---|
| Startup | Parent launch to a neutral tick in headless mode, or to first completed draw and swap where applicable. Child import and launcher timings include their own Python setup. |
| Asset loading | ADF mount is an elapsed phase. ADF file reads, LZSS and RNC are nested durations inside session initialization, the first tick, or first draw. Startup decoder statistics cover observed calls. Lazy gameplay loading also appears in affected tick and draw timings. |
| Simulation initialization | Session construction includes deterministic state construction and any disk-backed map and audio setup. The synthetic session gives the asset-free initialization figure. |
| Tick | Wall-clock time inside `GameSession.step_tick`, including lazy decoding and optional headless PCM. Rows use the scene at tick entry. A transition gets its own row as well. |
| Resident memory | Windows working set or Linux VmRSS, with lifetime peak from the OS. Samples at initialization stages, decoder returns, transitions and every 50 replay ticks. The idle row samples the initialized process over roughly 100 ms. Peak-by-phase is the lifetime high-water mark reached by that point. Sample means weight each sample equally. |
| Soak | Repeated complete campaigns in the same worker, with each session discarded and cyclic GC run before sampling. The series includes elapsed time and post-GC RSS. This detects growth retained across campaign lifecycles. Extend the run and record a long uninterrupted interactive campaign to diagnose in-session retention. |
| Render CPU | Wall time spent in engine scene composition, texture upload and draw submission. Drivers can stall submission. The SDL swap call has its own row. |
| Render GPU | Optional OpenGL elapsed queries in a separate pass. GPU timestamps can span idle gaps between commands in a frame. Invalid zero/saturated results are counted separately. Query readback timing shows the cost of synchronizing with the GPU. |
| Frame cadence | Window mode records raw successive swap-return intervals. Steady offscreen mode records CPU frame-loop intervals and measures total completed throughput including the final GPU queue drain. |
| Software input latency | The window harness posts an SDL user event carrying a deterministic input index. The index is routed to its simulation tick, then the harness records tick end, render entry, CPU submission, and swap return. It samples roughly every 13 ticks when the host loop sees the probe tick. |

Tick and render summaries use nearest-rank percentiles. The 1% low is the reciprocal of the
mean duration of the slowest 1% of intervals, rounded up to at least one interval.
Window spikes exceed 1.5 times the reference period. Estimated missed slots use the rounded
ratio to that period. The reference is the SDL refresh estimate with VSync requested, the
50 Hz engine pace with VSync off, or a lower explicit cap. Compositor and driver policy can
affect actual presentation. A single long interval can represent multiple missed slots.
Use PresentMon, compositor tracing, or display capture for actual display delivery.

The first launch starts with fresh process state and uncontrolled filesystem caches. Subsequent
launches are warm-cache candidates. For storage-cold measurements, reboot and launch this
command before opening the assets, or use a platform-specific filesystem cache procedure.
Record that procedure and pass `--storage-cold-first` for the resulting sample. The harness
hashes asset files after all workers finish. Repeat preparation and startup on several boots.

The worker calibrates empty clock brackets and RSS reads. Timing statistics exclude summary
generation, hashing, and RSS reads at tick boundaries. The frame-interval series naturally
includes instrumentation executed between frames. The startup decoder wrappers also take RSS
samples, so whole-startup totals include that sampling. Track environment and calibration
before comparing submillisecond changes. JSON includes sample counts, build revision and dirty
state, Python, dependencies, CPU, available memory metadata, OpenGL driver when used, asset
fingerprints and workload configuration. Memory on unsupported platforms is absent.

## Graphics and latency matrix

The GL paths require OpenGL 3.3. On Windows use `standalone` for offscreen results.
On Linux without a display server try `egl`. The usual display-connected GL backend is
available as `standalone`. Run the following variants on the same display and driver.

```powershell
foreach ($preset in 'faithful','scanlines','crt','smooth','scalefx') {
    uv run python -m scripts.benchmark_engine --backend standalone --gpu-timers --filter $preset --output "build/benchmark/filter-$preset"
}
foreach ($scaling in 'integer','sharp-bilinear','fit') {
    uv run python -m scripts.benchmark_engine --backend standalone --gpu-timers --scaling $scaling --output "build/benchmark/scale-$scaling"
}
uv run python -m scripts.benchmark_engine --backend standalone --adf-dir disks --gpu-timers --output build/benchmark/classic
uv run python -m scripts.benchmark_engine --backend standalone --adf-dir disks --hd-pack PATH_TO_PACK --gpu-timers --output build/benchmark/hd
uv run python -m scripts.benchmark_engine --backend window --vsync --output build/benchmark/vsync
uv run python -m scripts.benchmark_engine --backend window --no-vsync --output build/benchmark/no-vsync
uv run python -m scripts.benchmark_engine --backend window --no-vsync --fps-cap 30 --output build/benchmark/cap30
uv run python -m scripts.benchmark_engine --backend window --fullscreen desktop --output build/benchmark/desktop
uv run python -m scripts.benchmark_engine --backend window --fullscreen exclusive --output build/benchmark/exclusive
```

HD comparisons need an actual pack and disk-backed scenes. Check the recorded count of HD-composited frames
and document the pack scale and scene coverage. Use the same dimensions, replay, and filtering for
both configurations. The window harness uses the engine context, refresh pacer, tick and renderer.
It omits debugger, save and preview overlays and uses optional headless PCM in place of device audio.
Window flags describe requested VSync and fullscreen settings. Validate behavior using the reported
cadence and the OS/display configuration.

SDL synthetic events begin at application enqueue time. To measure a physical keyboard or controller,
record a trigger reference and the first visible frame together using a high-speed camera or hardware
input-to-photon tool. Keep the display, polling hardware, output settings and response location fixed.
Use a visibly distinct input action and collect repeated samples across refresh phases. A production
hot-path input trace can separately measure routing from actual SDL event timestamps to the tick and
the next present. Swap return excludes unknown driver, compositor, scanout and panel delay.

## Resource limits and budgets

`--cpu-count` restricts worker affinity to the first allowed logical CPUs. `--memory-limit-mib`
uses a per-process committed-memory Job Object on Windows and `RLIMIT_AS` on Linux.
Linux virtual address space includes driver mappings and thread stacks. An allocation failure under
one of these limits represents an observed failure for that limit mechanism. On Linux, a cgroup memory
limit can also be applied externally to observe reclaim and pressure. Record the exact external
configuration with `--constraint-label`. CPU affinity retains the performance of the selected cores,
and a memory cap retains the original host and storage. Validate requirements on physical low-end
hardware with the same suite, including a real integrated GPU. Record its driver, shared memory
configuration and power limits. The selected GPU is recorded in GL metadata.
For GPU memory, collect per-process dedicated and shared residency from the OS or
driver profiler over the same replay. Compare idle, first draw, combat, and
post-soak residency on the same adapter. The RSS series covers process RAM.

The simulation has a 20 ms hard tick budget. A provisional investigation threshold is 10 ms P99
in steady gameplay, allowing time for input and rendering. At 60 Hz the full frame interval budget
is 16.67 ms, and at 50 Hz it is 20 ms. Judge swap cadence against the selected mode and investigate
reproducible overshoots or a deteriorating 1% low. Start with a provisional P95 comparison trigger
of a 15% increase with a 0.1 ms absolute floor for tick, CPU/GPU and software latency.
Startup uses the same relative threshold with a 10 ms floor. Confirm outliers in a fresh run before
treating timing changes as regressions. Frame cadence uses P99 with a 1 ms floor. Idle and
end-of-runtime RSS use the same relative trigger with a 16 MiB floor. Use the post-warm-up RSS
trend and phase peaks to investigate abnormal memory growth.

`--baseline` compares a saved JSON with matching workload, assets, hardware, dependencies and
display metadata. It returns 1 for an incomparable run, a deterministic hash change, or a threshold
breach and writes the findings to both outputs. A functional change can legitimately change a replay
hash. Review these changes before replacing the baseline.
