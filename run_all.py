"""
One command to reproduce every result in the report.

  python3 run_all.py            # full run (10 reps, up to 10k files / 256MB)
  python3 run_all.py --quick    # smoke test, about a minute

Writes to results/<os>/ :
  env.json              OS, Python, filesystem notes, seed, timestamp
  detection_table.md    tests x modes (detected / MISSED / ok / FALSE ALARM)
  detection_table.csv   same, plus files hashed per scan
  timing_raw.csv        every timed run
  timing_summary.csv    median, min, max, stdev, speedup vs full
  timing.png            the plot
"""
import argparse
import csv
import datetime
import json
import os
import platform
import sys

import bench
import monitor


def env_info(args):
    return {
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
        "os": platform.platform(),
        "system": platform.system(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "python": sys.version,
        "seed": bench.SEED,
        "reps": args.reps,
        "quick": args.quick,
        "ctime_semantics": (
            "creation time (Python st_ctime on Windows); ctime mode adds no protection"
            if platform.system() == "Windows"
            else "inode change time; not settable from user space"
        ),
        "cache_note": "OS page cache is warm for all timed runs (warm-up run discarded)",
    }


def write_detection(rows, outdir):
    modes = monitor.MODES
    with open(os.path.join(outdir, "detection_table.csv"), "w", newline="") as f:
        fields = ["test", "attack"] + [c for m in modes for c in (m, m + "_hashed")]
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    lines = [
        f"Detection results on {platform.system()} (Python {platform.python_version()}).",
        "",
        "Cells show the result and, in parentheses, how many of the 2 files the scan hashed.",
        "",
        "| test | type | " + " | ".join(modes) + " |",
        "|---|---|" + "---|" * len(modes),
    ]
    for r in rows:
        kind = "attack" if r["attack"] else "benign"
        cells = []
        for m in modes:
            v = r[m]
            if v in ("MISSED", "FALSE ALARM"):
                v = f"**{v}**"
            cells.append(v if r[m] == "n/a" else f"{v} ({r[m + '_hashed']})")
        lines.append(f"| {r['test']} | {kind} | " + " | ".join(cells) + " |")
    with open(os.path.join(outdir, "detection_table.md"), "w") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--reps", type=int, default=10)
    ap.add_argument("--skip-bench", action="store_true", help="detection tests only")
    args = ap.parse_args()

    outdir = os.path.join("results", platform.system().lower())
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, "env.json"), "w") as f:
        json.dump(env_info(args), f, indent=2)

    print("[run_all] detection tests")
    rows = monitor.run_selftest()
    write_detection(rows, outdir)
    with open(os.path.join(outdir, "detection_table.md")) as f:
        print(f.read())

    if args.skip_bench:
        return
    print("[run_all] timing benchmark")
    shapes = bench.QUICK_SHAPES if args.quick else bench.SHAPES
    raw = bench.run(shapes, args.reps)
    summary = bench.summarize(raw)
    bench.write_csv(os.path.join(outdir, "timing_raw.csv"), raw)
    bench.write_csv(os.path.join(outdir, "timing_summary.csv"), summary)
    try:
        bench.plot(summary, os.path.join(outdir, "timing.png"), shapes)
    except ImportError:
        print("[run_all] matplotlib not installed; skipping timing.png (CSVs still written)")

    print(f"\n{'shape':10} {'scenario':9} {'mode':6} {'median ms':>10} {'speedup':>8} {'hashed':>7}")
    for o in summary:
        print(f"{o['shape']:10} {o['scenario']:9} {o['mode']:6} {o['median_s'] * 1000:10.2f} "
              f"{o['speedup_vs_full']:7.1f}x {o['hashed']:>4}/{o['files']}")
    print(f"\n[run_all] results written to {outdir}/")


if __name__ == "__main__":
    main()
