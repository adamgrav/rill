"""Verify the comparison grid and summarize tests/bench.py JSONL."""
import argparse
import collections
import csv
import json
import math
from pathlib import Path
import statistics
import sys

from bench import CASES


def read(paths):
    groups = collections.defaultdict(dict)
    for path in paths:
        for number, line in enumerate(path.read_text().splitlines(), 1):
            if not line.startswith("{"):
                continue
            row = json.loads(line)
            if "case" not in row:
                continue
            case, client, trial = row["case"], row["program"], row["trial"]
            lanes, count, size, _, _, tls = CASES[case]
            where = f"{path.name} line {number}"
            if client not in ("rill", "curl", "nix", "blood", "buffered") or (tls and client == "blood"):
                raise ValueError(f"{where} unexpected client")
            if (client, trial) in groups[case]:
                raise ValueError(f"{where} repeated measurement")
            if (row["files"], row["connections"], row["requests"], row["bytes"], row["cap_mib_s"]) != (
                    lanes, lanes, count * lanes, size * count * lanes, 64 if case.startswith("paced") else 0):
                raise ValueError(f"{where} unmatched amount of work")
            if not all(math.isfinite(row[k]) and row[k] > 0 for k in
                       ("mib_s", "wall_s", "cpu_ms", "first_ms", "max_client_ms", "max_rss_mib")):
                raise ValueError(f"{where} invalid measurement")
            if not math.isclose(row["bytes"] / (1024**2) / row["wall_s"], row["mib_s"],
                                rel_tol=0.001, abs_tol=0.01):
                raise ValueError(f"{where} inconsistent rate")
            groups[case][client, trial] = row
    if not groups:
        raise ValueError("no measurements")
    for case, rows in groups.items():
        clients = {c for c, _ in rows}
        trials = {t for _, t in rows}
        if ("rill" not in clients or len(clients) < 2 or trials != set(range(1, len(trials)+1))
                or len(rows) != len(clients)*len(trials)):
            raise ValueError(f"{case} incomplete comparison")
    return groups


def summarize(groups):
    for case in CASES:
        if case not in groups:
            continue
        rows = groups[case]
        clients = sorted({c for c, _ in rows})
        trials = sorted({t for _, t in rows})
        for name in clients:
            def column(key):
                return [rows[name, t][key] for t in trials]

            rates = column("mib_s")
            ratios = [rows["rill", t]["mib_s"] / rows[name, t]["mib_s"] for t in trials]
            result = dict(case=case, program=name, trials=len(trials), files=column("files")[0],
                          requests=column("requests")[0], bytes=column("bytes")[0],
                          min_mib_s=min(rates), max_mib_s=max(rates),
                          median_rill_ratio=round(statistics.median(ratios), 4))
            for key in ("mib_s", "wall_s", "first_ms", "max_client_ms", "cpu_ms", "max_rss_mib",
                        "footprint_mib", "wakeups", "energy_mj"):
                result[key] = (round(statistics.median(column(key)), 6)
                               if all(key in r for r in rows.values()) else "")
            yield result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs="+", type=Path)
    parser.add_argument("--expect", type=int, help="required number of completed measurement rows")
    args = parser.parse_args()
    groups = read(args.logs)
    if args.expect is not None and sum(map(len, groups.values())) != args.expect:
        parser.error("unexpected number of measurements")
    rows = list(summarize(groups))
    out = csv.DictWriter(sys.stdout, list(rows[0]), lineterminator="\n")
    out.writeheader()
    out.writerows(rows)


if __name__ == "__main__":
    main()
