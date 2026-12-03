"""Statistical summaries and host measurements for the engine benchmark."""

from __future__ import annotations

import ctypes
import math
import os
import platform
import statistics
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path
from time import perf_counter_ns

from scripts.bench_limits import native_structure, windows_affinity


def percentile(ordered: list[int], fraction: float) -> int:
    """Nearest-rank quantile of a nonempty sorted sample."""
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)]


def distribution(samples: list[int]) -> dict[str, int | float]:
    if not samples:
        return {"count": 0}
    ordered = sorted(samples)
    return {
        "count": len(ordered),
        "min": ordered[0],
        "mean": statistics.mean(ordered),
        "median": statistics.median(ordered),
        "p95": percentile(ordered, 0.95),
        "p99": percentile(ordered, 0.99),
        "max": ordered[-1],
    }


def frame_stats(samples: list[int], period_ns: int) -> dict[str, int | float]:
    summary = distribution(samples)
    if not samples or not sum(samples):
        return summary
    slowest = sorted(samples, reverse=True)[: math.ceil(len(samples) / 100)]
    return summary | {
        "average_fps": 1e9 / statistics.mean(samples),
        "one_percent_low_fps": 1e9 / statistics.mean(slowest),
        "spikes_over_1_5_periods": sum(2 * value > 3 * period_ns for value in samples),
        "estimated_missed_intervals": sum(
            max(0, (value + period_ns // 2) // period_ns - 1) for value in samples
        ),
        "reference_period_ns": period_ns,
    }


ProcessMemory = native_structure(
    "PROCESS_MEMORY_COUNTERS",
    [
        ("cb", ctypes.c_uint32),
        ("PageFaultCount", ctypes.c_uint32),
        *[
            (name, ctypes.c_size_t)
            for name in (
                "PeakWorkingSetSize",
                "WorkingSetSize",
                "QuotaPeakPagedPoolUsage",
                "QuotaPagedPoolUsage",
                "QuotaPeakNonPagedPoolUsage",
                "QuotaNonPagedPoolUsage",
                "PagefileUsage",
                "PeakPagefileUsage",
            )
        ],
    ],
)


def memory() -> tuple[int | None, int | None]:
    """Current and lifetime peak resident bytes, where supported."""
    if sys.platform == "win32":
        counters = ProcessMemory()
        counters.cb = ctypes.sizeof(counters)
        api = ctypes.windll.kernel32
        if api.K32GetProcessMemoryInfo(ctypes.c_void_p(-1), ctypes.byref(counters), counters.cb):
            return counters.WorkingSetSize, counters.PeakWorkingSetSize
        raise ctypes.WinError()
    status = Path("/proc/self/status")
    if status.is_file():
        rows = dict(line.split(":", 1) for line in status.read_text().splitlines())
        return int(rows["VmRSS"].split()[0]) * 1024, int(rows["VmHWM"].split()[0]) * 1024
    return None, None


def git(*args: str) -> str | None:
    try:
        proc = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return None
    return proc.stdout.strip() if proc.returncode == 0 else None


MemoryStatus = native_structure(
    "MEMORYSTATUSEX",
    [
        ("length", ctypes.c_uint32),
        ("memory_load", ctypes.c_uint32),
        ("total_physical", ctypes.c_uint64),
        ("remaining", ctypes.c_uint64 * 6),
    ],
)


def windows_hardware() -> dict[str, object]:
    import winreg

    cpu_key = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, cpu_key) as key:
        model, _ = winreg.QueryValueEx(key, "ProcessorNameString")
    state = MemoryStatus()
    state.length = ctypes.sizeof(state)
    has_ram = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(state))
    mask = windows_affinity()
    return {
        "cpu": model,
        "affinity": [index for index in range(mask.bit_length()) if mask & (1 << index)],
        "physical_ram_bytes": state.total_physical if has_ram else None,
    }


def hardware() -> dict[str, object]:
    details: dict[str, object] = {
        "cpu": platform.processor() or platform.machine(),
        "logical_cpus": os.cpu_count(),
        "affinity": sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
    }
    if sys.platform == "win32":
        details.update(windows_hardware())
    elif hasattr(os, "sysconf"):
        details["physical_ram_bytes"] = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
        cpuinfo = Path("/proc/cpuinfo")
        if cpuinfo.is_file():
            details["cpu"] = next(
                (
                    line.split(":", 1)[1].strip()
                    for line in cpuinfo.read_text().splitlines()
                    if line.startswith("model name")
                ),
                details["cpu"],
            )
    return details


def environment() -> dict[str, object]:
    status = git("status", "--porcelain")
    return {
        "os": platform.platform(),
        "python": sys.version,
        "hardware": hardware(),
        "git_commit": git("rev-parse", "HEAD"),
        "git_dirty": None if status is None else bool(status),
        "dependencies": {
            name: version(name)
            for name in (
                "harddaysengine",
                "numpy",
                "moderngl",
                "glcontext",
                "pygame-ce",
                "pillow",
                "pydantic",
            )
        },
    }


def overhead() -> dict[str, object]:
    clock = []
    rss = []
    for _ in range(1000):
        start = perf_counter_ns()
        clock.append(perf_counter_ns() - start)
    for _ in range(50):
        start = perf_counter_ns()
        memory()
        rss.append(perf_counter_ns() - start)
    return {"clock_bracket_ns": distribution(clock), "rss_read_ns": distribution(rss)}
