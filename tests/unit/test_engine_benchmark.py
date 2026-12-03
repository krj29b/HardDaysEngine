"""Verify benchmark math, deterministic inputs, and the headless CLI contract."""

import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

from scripts.bench_metrics import distribution, frame_stats
from scripts.bench_report import compare
from scripts.bench_workloads import Samples, make_stress_fight, replay_run, synthetic_replay


def test_timing_and_frame_statistics() -> None:
    assert distribution([]) == {"count": 0}
    summary = distribution(list(range(1, 101)))
    assert summary["median"] == 50.5
    assert summary["p95"] == 95
    assert summary["p99"] == 99
    frames = frame_stats([20_000_000] * 99 + [60_000_000], 20_000_000)
    assert frames["spikes_over_1_5_periods"] == 1
    assert frames["estimated_missed_intervals"] == 2
    assert frames["one_percent_low_fps"] == 1e9 / 60_000_000


def test_synthetic_replay_transitions_and_stress_capacity() -> None:
    recording = synthetic_replay(125)
    samples = Samples()
    before = replay_run(None, recording, {}, samples)
    after = replay_run(None, recording, {}, Samples())
    assert before == after
    assert len(samples.timings["tick/all"]) == 125
    assert len(samples.timings["transition/KNIGHT_SELECT->OVERWORLD"]) == 1
    combat = make_stress_fight(10)
    for tick in range(32):
        combat.step(tick)
        assert sum(job.active and job.running for job in combat.engine.jobs) == 10


def test_headless_benchmark_cli(tmp_path: Path) -> None:
    subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.benchmark_engine",
            "--ticks",
            "65",
            "--warmup",
            "5",
            "--repeats",
            "1",
            "--soak-replays",
            "2",
            "--output",
            str(tmp_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    result = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert result["schema_version"] == 1
    assert result["runs"][0]["replay_ticks"] == 65
    assert result["runs"][0]["timings_ns"]["tick/all"]["count"] == 65
    assert len(result["runs"][0]["soak"]) == 2
    assert compare(result, result) == []
    changed = deepcopy(result)
    changed["runs"][0]["final_hash"] = "changed"
    assert compare(result, changed) == ["Deterministic replay or stress hash changed"]
    changed = deepcopy(result)
    changed["runs"][0]["timings_ns"]["tick/all"]["p95"] += 1_000_000
    assert any("tick/all P95 grew" in note for note in compare(result, changed))
    changed = deepcopy(result)
    changed["configuration"]["ticks"] = 100
    assert any("incomparable" in note for note in compare(result, changed))
    assert "Startup timings ranked by duration" in (tmp_path / "report.md").read_text(
        encoding="utf-8"
    )
