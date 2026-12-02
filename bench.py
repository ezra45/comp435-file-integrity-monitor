"""
Timing benchmark for monitor.scan() in full / fast / ctime modes.

  python3 bench.py [--quick] [--reps N] [--out results]

For each directory shape it builds a synthetic tree, takes a baseline, then
times scan() in two scenarios:
  unchanged  - nothing touched since the baseline
  1pct       - 1% of files (at least 1) rewritten with same-size new content

Each (shape, scenario, mode) is run once as a discarded warm-up, then --reps
timed runs. Modes are interleaved within each rep so slow drift (thermal,
background load) hits every mode equally. Only scan() is inside the timer.

Caveat: every run after the first reads from a warm OS page cache, so full
mode's hashing is cheaper than it would be on a cold disk. That makes these
numbers a LOWER bound on fast mode's advantage.
"""
import argparse
import csv
import os
import random
import shutil
import statistics
import tempfile
import time

import monitor

SEED = 435

# (label, number of files, bytes per file)
SHAPES = [
    ("100 x 4KB", 100, 4 * 1024),
    ("1k x 4KB", 1_000, 4 * 1024),
    ("10k x 4KB", 10_000, 4 * 1024),
    ("8 x 32MB", 8, 32 * 1024 * 1024),
]
QUICK_SHAPES = [
    ("100 x 4KB", 100, 4 * 1024),
    ("1k x 4KB", 1_000, 4 * 1024),
    ("4 x 8MB", 4, 8 * 1024 * 1024),
]
SCENARIOS = ("unchanged", "1pct")


def build_tree(root, n_files, size, rng):
    # Spread files over subdirectories (100 per dir) like a real tree.
    paths = []
    for i in range(n_files):
        sub = os.path.join(root, f"d{i // 100:03d}")
        os.makedirs(sub, exist_ok=True)
        p = os.path.join(sub, f"f{i:05d}.bin")
        with open(p, "wb") as f:
            f.write(rng.randbytes(size))
        paths.append(p)
    return paths


def mutate(paths, size, rng):
    k = max(1, len(paths) // 100)
    for p in rng.sample(paths, k):
        with open(p, "wb") as f:
            f.write(rng.randbytes(size))
    return k


def time_scan(root, base, mode):
    stats = {}
    t0 = time.perf_counter()
    monitor.scan(root, base, mode, stats)
    return time.perf_counter() - t0, stats["hashed"]


def run(shapes, reps, log=print):
    rng = random.Random(SEED)
    raw = []
    for label, n, size in shapes:
        work = tempfile.mkdtemp(prefix="fim_bench_")
        try:
            root = os.path.join(work, "tree")
            log(f"[bench] building {label} ...")
            paths = build_tree(root, n, size, rng)
            base = monitor.take_baseline(root)
            time.sleep(0.05)
            for scenario in SCENARIOS:
                changed = 0
                if scenario == "1pct":
                    changed = mutate(paths, size, rng)
                for mode in monitor.MODES:  # warm-up, discarded
                    time_scan(root, base, mode)
                for rep in range(reps):
                    for mode in monitor.MODES:
                        secs, hashed = time_scan(root, base, mode)
                        raw.append({
                            "shape": label, "files": n, "file_bytes": size,
                            "scenario": scenario, "changed": changed,
                            "mode": mode, "rep": rep,
                            "seconds": f"{secs:.6f}", "hashed": hashed,
                        })
                log(f"[bench]   {label:10} {scenario:9} done")
        finally:
            shutil.rmtree(work, ignore_errors=True)
    return raw


def summarize(raw):
    groups = {}
    for r in raw:
        groups.setdefault((r["shape"], r["scenario"], r["mode"]), []).append(r)
    out = []
    for (shape, scenario, mode), rs in groups.items():
        t = [float(r["seconds"]) for r in rs]
        out.append({
            "shape": shape, "scenario": scenario, "mode": mode, "n": len(t),
            "median_s": statistics.median(t), "min_s": min(t), "max_s": max(t),
            "stdev_s": statistics.stdev(t) if len(t) > 1 else 0.0,
            "hashed": rs[0]["hashed"], "files": rs[0]["files"],
        })
    # speedup vs full, per shape+scenario
    full = {(o["shape"], o["scenario"]): o["median_s"] for o in out if o["mode"] == "full"}
    for o in out:
        o["speedup_vs_full"] = full[(o["shape"], o["scenario"])] / o["median_s"]
    return out


def write_csv(path, rows):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow({k: (f"{v:.6f}" if isinstance(v, float) else v) for k, v in r.items()})


# Validated categorical slots 1-3 (blue, orange, aqua), fixed per mode.
MODE_COLORS = {"full": "#2a78d6", "fast": "#eb6834", "ctime": "#1baf7a"}


def plot(summary, out_png, shapes):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    labels = [s[0] for s in shapes]
    fig, axes = plt.subplots(1, len(SCENARIOS), figsize=(11, 4.2), sharey=True)
    width = 0.26
    for ax, scenario in zip(axes, SCENARIOS):
        for i, mode in enumerate(monitor.MODES):
            rows = {o["shape"]: o for o in summary if o["scenario"] == scenario and o["mode"] == mode}
            xs = [j + (i - 1) * (width + 0.02) for j in range(len(labels))]
            med = [rows[l]["median_s"] * 1000 for l in labels]
            lo = [(rows[l]["median_s"] - rows[l]["min_s"]) * 1000 for l in labels]
            hi = [(rows[l]["max_s"] - rows[l]["median_s"]) * 1000 for l in labels]
            ax.bar(xs, med, width, color=MODE_COLORS[mode], label=mode, zorder=2)
            ax.errorbar(xs, med, yerr=[lo, hi], fmt="none", ecolor="#555555",
                        elinewidth=1, capsize=2, zorder=3)
        ax.set_yscale("log")
        ax.set_xticks(range(len(labels)))
        ax.set_xticklabels(labels)
        ax.set_title("nothing changed" if scenario == "unchanged" else "1% of files changed",
                     fontsize=11, loc="left")
        ax.grid(axis="y", color="#e5e5e5", linewidth=0.8, zorder=0)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.spines["left"].set_color("#999999")
        ax.spines["bottom"].set_color("#999999")
    axes[0].set_ylabel("scan time, ms (log scale)\nbar = median, whisker = min to max")
    axes[0].legend(title="mode", frameon=False, loc="upper left")
    fig.suptitle("Scan time by mode and directory shape", x=0.06, ha="left", fontsize=13)
    fig.tight_layout()
    fig.savefig(out_png, dpi=160)
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--quick", action="store_true", help="smaller shapes, for a smoke test")
    ap.add_argument("--reps", type=int, default=10)
    ap.add_argument("--out", default="results")
    ap.add_argument("--plot-only", metavar="DIR",
                    help="redraw DIR/timing.png from DIR/timing_summary.csv (e.g. results made on a machine without matplotlib)")
    a = ap.parse_args()
    if a.plot_only:
        with open(os.path.join(a.plot_only, "timing_summary.csv")) as f:
            summary = list(csv.DictReader(f))
        for o in summary:
            for k in ("median_s", "min_s", "max_s"):
                o[k] = float(o[k])
        shapes = [(s,) for s in dict.fromkeys(o["shape"] for o in summary)]
        plot(summary, os.path.join(a.plot_only, "timing.png"), shapes)
        return
    shapes = QUICK_SHAPES if a.quick else SHAPES
    os.makedirs(a.out, exist_ok=True)
    raw = run(shapes, a.reps)
    summary = summarize(raw)
    write_csv(os.path.join(a.out, "timing_raw.csv"), raw)
    write_csv(os.path.join(a.out, "timing_summary.csv"), summary)
    plot(summary, os.path.join(a.out, "timing.png"), shapes)


if __name__ == "__main__":
    main()
