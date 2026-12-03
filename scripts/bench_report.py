"""Render benchmark results and compare matched runs against a saved baseline."""

from __future__ import annotations

from statistics import median
from typing import Any


def measurements(runs: list[dict[str, Any]], group: str) -> dict[str, list[dict[str, Any]]]:
    keys = sorted({key for run in runs for key in run[group]})
    return {key: [run[group][key] for run in runs if key in run[group]] for key in keys}


def tables(runs: list[dict[str, Any]]) -> list[str]:
    lines = [
        "Timing values are in milliseconds. Each column is the median of per-run statistics.",
        "The maximum is the worst observed across runs.",
        "",
        "| Phase | Samples | Mean | Median | P95 | P99 | Max | Over 20 ms |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key, rows in measurements(runs, "timings_ns").items():
        count = sum(row["count"] for row in rows)
        values = [
            median(row[field] for row in rows) / 1e6 for field in ("mean", "median", "p95", "p99")
        ]
        values.append(max(row["max"] for row in rows) / 1e6)
        cells = " | ".join(f"{value:.4f}" for value in values)
        misses = sum(run["ticks_over_20_ms"].get(key, 0) for run in runs)
        budget_cell = misses if key.startswith(("tick/", "transition/")) else ""
        lines.append(f"| {key} | {count} | {cells} | {budget_cell} |")
    lines.extend(
        [
            "",
            "## Resident memory",
            "",
            "| Phase | Samples | Mean MiB | Sampled peak MiB | Lifetime peak MiB by phase |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for key, rows in measurements(runs, "rss_bytes").items():
        count = sum(row["count"] for row in rows)
        mean = sum(row["count"] * row["mean"] for row in rows) / count
        peak = max(row["max"] for row in rows)
        lifetime = max(run["lifetime_peak_rss_bytes_at_last_sample"].get(key, 0) for run in runs)
        lines.append(
            f"| {key} | {count} | {mean / 2**20:.1f} | {peak / 2**20:.1f} | "
            f"{lifetime / 2**20:.1f} |"
        )
    return lines


def startup_chart(runs: list[dict[str, Any]]) -> list[str]:
    rows = measurements(runs, "timings_ns")
    startup = {
        key.removeprefix("startup/"): median(row["mean"] * row["count"] / 1e6 for row in values)
        for key, values in rows.items()
        if key.startswith("startup/") and key != "startup/process_to_ready"
    }
    peak = max(startup.values(), default=1) or 1
    chart = [
        f"{key:24} {value:8.2f} ms  {'#' * max(1, round(32 * value / peak))}"
        for key, value in sorted(startup.items(), key=lambda item: -item[1])
    ]
    return [
        "## Startup timings ranked by duration",
        "",
        "Median per-launch elapsed time. Decoder rows overlap their enclosing startup phase.",
        "",
        "```text",
        *chart,
        "```",
        "",
    ]


def window_table(runs: list[dict[str, Any]]) -> list[str]:
    lines = [
        "## Presentation cadence",
        "",
        "| Run | Average FPS | 1% low FPS | P95 ms | P99 ms | Spikes | Estimated missed slots |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for index, run in enumerate(runs, 1):
        row = run.get("frame_stats")
        if row and row.get("count"):
            lines.append(
                f"| {index} | {row['average_fps']:.2f} | {row['one_percent_low_fps']:.2f} | "
                f"{row['p95'] / 1e6:.2f} | {row['p99'] / 1e6:.2f} | "
                f"{row['spikes_over_1_5_periods']} | {row['estimated_missed_intervals']} |"
            )
    return lines


def offscreen_table(runs: list[dict[str, Any]]) -> list[str]:
    lines = [
        "## Offscreen throughput",
        "",
        "| Run | Completed FPS | CPU interval 1% low FPS | CPU P95 ms | CPU P99 ms |",
        "|---|---:|---:|---:|---:|",
    ]
    for index, run in enumerate(runs, 1):
        row = run["offscreen_frame_stats"]
        lines.append(
            f"| {index} | {run['offscreen_completed_fps']:.2f} | "
            f"{row['one_percent_low_fps']:.2f} | {row['p95'] / 1e6:.2f} | "
            f"{row['p99'] / 1e6:.2f} |"
        )
    return lines


def soak_table(runs: list[dict[str, Any]]) -> list[str]:
    lines = [
        "## Soak memory",
        "",
        "| Run | Checkpoint count | Elapsed seconds | First RSS MiB | Last RSS MiB | Change MiB |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for index, run in enumerate(runs, 1):
        series = [point for point in run["soak"] if point["rss_bytes_after_gc"] is not None]
        if series:
            first, last = (point["rss_bytes_after_gc"] / 2**20 for point in (series[0], series[-1]))
            lines.append(
                f"| {index} | {len(series)} | {series[-1]['elapsed_ns'] / 1e9:.2f} | "
                f"{first:.1f} | {last:.1f} | {last - first:+.1f} |"
            )
    return lines


def markdown(report: dict[str, Any]) -> str:
    runs = report["runs"]
    engine = report["environment"]
    first = runs[0]
    warm = report["warm_candidate_startup_ns"]
    config = report["configuration"]
    lines = [
        "# HardDaysEngine performance benchmark",
        "",
        f"- Git revision `{engine['git_commit']}` (dirty tree {engine['git_dirty']})",
        f"- System {engine['os']}",
        f"- CPU {engine['hardware']['cpu']} ({engine['hardware']['logical_cpus']} logical CPUs)",
        f"- Physical RAM {engine['hardware']['physical_ram_bytes']} bytes",
        f"- Worker affinity {first['worker_cpu_affinity'] or 'inherited'}",
        f"- Worker memory cap {config['memory_limit_mib']} MiB "
        f"({first['worker_memory_limit_type']})"
        if config["memory_limit_mib"]
        else "- Worker memory cap inherited",
        f"- Graphics {first.get('gl', 'headless')}",
        f"- Replays of {first['replay_ticks']} ticks, {len(runs)} independent launches",
        f"- Replay state hash `{first['final_hash']}`",
        f"- First launch ({first['startup_cache_condition']}) "
        f"{first['timings_ns']['startup/process_to_ready']['mean'] / 1e6:.2f} ms",
        f"- Later-launch median {warm['median'] / 1e6:.2f} ms"
        if warm["count"]
        else "- Later-launch median unavailable with one repeat",
        "",
        *startup_chart(runs),
        *tables(runs),
    ]
    if "frame_stats" in first:
        lines.extend(["", *window_table(runs)])
        lines.extend(
            [
                "",
                "SDL marker and swap-return times measure software latency.",
                "Missed presentation slots are estimates based on host swap cadence.",
            ]
        )
    if "offscreen_frame_stats" in first:
        lines.extend(["", *offscreen_table(runs)])
    if "soak" in first:
        lines.extend(["", *soak_table(runs)])
    lines.extend(["", "See the benchmark guide for measurement boundaries and reproduction.", ""])
    if "regression" in report:
        lines.extend(
            [
                "## Regression comparison",
                "",
                *(f"- {note}" for note in report["regression"] or ["Within thresholds"]),
                "",
            ]
        )
    return "\n".join(lines)


def compatible(old: dict[str, Any], new: dict[str, Any]) -> bool:
    if any(
        old[key] != new[key] for key in ("schema_version", "configuration", "asset_fingerprints")
    ):
        return False
    if any(
        old["environment"][key] != new["environment"][key]
        for key in ("os", "python", "hardware", "dependencies")
    ):
        return False
    return all(
        old["runs"][0].get(key) == new["runs"][0].get(key)
        for key in ("gl", "size", "refresh_hz_reported_by_sdl")
    )


def timing_regressions(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> list[str]:
    old = measurements(before, "timings_ns")
    new = measurements(after, "timings_ns")
    notes = []
    for key, rows in old.items():
        if not key.startswith(
            (
                "startup/process_to_ready",
                "tick/",
                "render/cpu_submit",
                "render/gpu_elapsed",
                "latency/",
            )
        ):
            continue
        if key not in new:
            notes.append(f"{key} missing")
            continue
        former = median(row["p95"] for row in rows)
        current = median(row["p95"] for row in new[key])
        absolute = 10_000_000 if key.startswith("startup/") else 100_000
        if current > former + max(former * 0.15, absolute):
            notes.append(f"{key} P95 grew from {former / 1e6:.3f} to {current / 1e6:.3f} ms")
    return notes


def resource_regressions(before: list[dict[str, Any]], after: list[dict[str, Any]]) -> list[str]:
    notes = []
    for phase in ("idle", "runtime_end"):
        old = [run["rss_bytes"][phase]["mean"] for run in before if phase in run["rss_bytes"]]
        new = [run["rss_bytes"][phase]["mean"] for run in after if phase in run["rss_bytes"]]
        if old and new and median(new) > median(old) + max(median(old) * 0.15, 16 * 2**20):
            notes.append(
                f"{phase} RSS grew from {median(old) / 2**20:.1f} to {median(new) / 2**20:.1f} MiB"
            )
    for group in ("frame_stats", "offscreen_frame_stats"):
        old_p99 = [run[group]["p99"] for run in before if "p99" in run.get(group, {})]
        new_p99 = [run[group]["p99"] for run in after if "p99" in run.get(group, {})]
        if (
            old_p99
            and new_p99
            and median(new_p99) > median(old_p99) + max(median(old_p99) * 0.15, 1_000_000)
        ):
            notes.append(
                f"{group} P99 grew from {median(old_p99) / 1e6:.2f} "
                f"to {median(new_p99) / 1e6:.2f} ms"
            )
    return notes


def compare(old: dict[str, Any], new: dict[str, Any]) -> list[str]:
    if not compatible(old, new):
        return ["Baseline is incomparable due to differing workload, assets, host, or dependencies"]
    before, after = old["runs"], new["runs"]
    notes = timing_regressions(before, after)
    notes.extend(resource_regressions(before, after))
    if any(before[0][key] != after[0][key] for key in ("final_hash", "stress_hashes")):
        notes.append("Deterministic replay or stress hash changed")
    return notes
