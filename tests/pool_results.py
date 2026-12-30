"""Validate and summarize a complete one-process pool comparison."""
import argparse
import csv
import itertools
import json
import math
from pathlib import Path
from statistics import median
import sys

from pool_bench import ACTIVE, COUNT, DELAY, PROGRAMS, PROFILES, SIZE, WAITS


def summarize(rows):
    programs, profiles = (ACTIVE, WAITS) if any(r["program"] == "next" for r in rows) else (PROGRAMS, PROFILES)
    assert len(rows) == 2 * len(profiles) * 6 * len(programs)
    table = []
    for mode in ("plain", "tls"):
        for profile in profiles:
            cell = [r for r in rows if r["protocol"] == mode and r["profile"] == profile]
            assert len(cell) == 18, (mode, profile)
            for i, order in enumerate(itertools.permutations(programs), 1):
                group = sorted((r for r in cell if r["trial"] == i), key=lambda r: r["position"])
                assert [r["position"] for r in group] == [1, 2, 3]
                assert tuple(r["program"] for r in group) == order
            for name in programs:
                sample = [r for r in cell if r["program"] == name]
                assert len(sample) == 6
                for r in sample:
                    assert (r["files"], r["connections"], r["requests"], r["bytes"]) == (
                        3, 3, 3 * COUNT, 3 * COUNT * SIZE)
                    assert 0 < r["first_ms"] <= r["client_ms"] <= r["wall_s"] * 1000 + .001
                    assert len(r["gaps_ms"]) == COUNT and min(r["gaps_ms"]) >= 0
                    assert r["opening_ms"] == r["gaps_ms"][0]
                    assert r["spread_ms"] == median(r["gaps_ms"][1:])
                    assert abs(r["wall_s"] * r["mib_s"] - r["bytes"] / 2**20) < .003
                    assert min(r["mib_s"], r["cpu_ms"], r["rss_mib"]) > 0
                    if profile in ("hold-head", "hold-body"):
                        seen = r["progress"]
                        assert r["client_ms"] >= COUNT * DELAY * 1000 - 1
                        assert len(seen) == 2 * COUNT and all(type(n) is int and 0 <= n <= SIZE for n in seen)
                        assert r["other_complete"] == seen.count(SIZE)
                        assert r["other_mib"] == sum(seen) / 2**20
                        if name == "start":
                            assert sum(seen) == 0
                    if profile == "delay":
                        assert r["client_ms"] >= COUNT * 25 - 1
                        if name == "get":
                            assert min(r["gaps_ms"]) >= 49
                    if profile == "paced":
                        assert r["client_ms"] >= COUNT * SIZE / (16 * 2**20) * 1000 - 1
                    if profile == "skew":
                        assert r["client_ms"] >= COUNT * 35 - 1
                result = dict(protocol=mode, profile=profile, program=name, trials=len(sample))
                for key in ("mib_s", "wall_s", "first_ms", "client_ms", "opening_ms", "spread_ms",
                            "cpu_ms", "rss_mib", "footprint_mib", "wakeups", "energy_mj",
                            "other_complete", "other_mib"):
                    if key not in sample[0]:
                        assert all(key not in r for r in sample)
                        continue
                    assert all(math.isfinite(r[key]) and r[key] >= 0 for r in sample)
                    result[key] = round(median(r[key] for r in sample), 6)
                table.append(result)
    return table


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path)
    args = parser.parse_args()
    readings = [json.loads(s) for s in args.data.read_text().splitlines() if s.startswith("{")]
    medians = summarize(readings)
    columns = dict.fromkeys(k for row in medians for k in row)
    writer = csv.DictWriter(sys.stdout, fieldnames=columns.keys())
    writer.writeheader()
    writer.writerows(medians)
