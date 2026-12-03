"""Optional process restrictions for low-resource experiments."""

from __future__ import annotations

import atexit
import ctypes
import os
import sys


def native_structure(name: str, fields: list[tuple[str, type]]) -> type:
    """Define a ctypes structure with the native alignment of its C fields."""
    return type(name, (ctypes.Structure,), {"_fields_": fields})


BasicJobLimits = native_structure(
    "BasicJobLimits",
    [
        ("process_time", ctypes.c_int64),
        ("job_time", ctypes.c_int64),
        ("flags", ctypes.c_uint32),
        ("min_working_set", ctypes.c_size_t),
        ("max_working_set", ctypes.c_size_t),
        ("active_process_limit", ctypes.c_uint32),
        ("affinity", ctypes.c_size_t),
        ("priority", ctypes.c_uint32),
        ("scheduling", ctypes.c_uint32),
    ],
)


ExtendedJobLimits = native_structure(
    "ExtendedJobLimits",
    [
        ("basic", BasicJobLimits),
        ("io_counters", ctypes.c_uint64 * 6),
        ("process_memory_limit", ctypes.c_size_t),
        ("job_memory_limit", ctypes.c_size_t),
        ("peak_process_memory", ctypes.c_size_t),
        ("peak_job_memory", ctypes.c_size_t),
    ],
)


def windows_affinity() -> int:
    process_mask, system_mask = ctypes.c_size_t(), ctypes.c_size_t()
    kernel = ctypes.windll.kernel32
    if not kernel.GetProcessAffinityMask(
        ctypes.c_void_p(-1), ctypes.byref(process_mask), ctypes.byref(system_mask)
    ):
        raise ctypes.WinError()
    return process_mask.value


def set_affinity(cpus: int) -> list[int]:
    if sys.platform == "win32":
        mask = windows_affinity()
        cores = [index for index in range(mask.bit_length()) if mask & (1 << index)][:cpus]
        if len(cores) != cpus:
            raise ValueError(f"requested {cpus} CPUs, only {len(cores)} available in process mask")
        requested = sum(1 << index for index in cores)
        if not ctypes.windll.kernel32.SetProcessAffinityMask(
            ctypes.c_void_p(-1), ctypes.c_size_t(requested)
        ):
            raise ctypes.WinError()
        return cores
    if hasattr(os, "sched_setaffinity"):
        cores = sorted(os.sched_getaffinity(0))[:cpus]
        if len(cores) != cpus:
            raise ValueError(f"requested {cpus} CPUs, only {len(cores)} available in process mask")
        os.sched_setaffinity(0, cores)
        return cores
    raise RuntimeError("CPU affinity is unavailable on this platform")


def windows_memory_limit(limit: int) -> None:
    kernel = ctypes.windll.kernel32
    kernel.CreateJobObjectW.restype = ctypes.c_void_p
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError()
    try:
        limits = ExtendedJobLimits()
        limits.basic.flags = 0x100  # JOB_OBJECT_LIMIT_PROCESS_MEMORY
        limits.process_memory_limit = limit
        if not kernel.SetInformationJobObject(
            ctypes.c_void_p(job), 9, ctypes.byref(limits), ctypes.sizeof(limits)
        ):
            raise ctypes.WinError()
        if not kernel.AssignProcessToJobObject(ctypes.c_void_p(job), ctypes.c_void_p(-1)):
            raise ctypes.WinError()
    except BaseException:
        kernel.CloseHandle(ctypes.c_void_p(job))
        raise
    atexit.register(kernel.CloseHandle, ctypes.c_void_p(job))


def set_memory_limit(mib: int) -> str:
    limit = mib * 2**20
    if sys.platform == "win32":
        windows_memory_limit(limit)
        return "windows_job_process_commit_bytes"
    if sys.platform == "linux":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
        return "linux_process_virtual_address_space_bytes"
    raise RuntimeError("address-space or commit limits are unavailable on this platform")
