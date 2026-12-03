"""
Times monitor.scan() in full, fast and ctime mode.

  python3 bench.py [--reps N]

Builds a few test folders of random files, takes a baseline, then times each
mode with nothing changed and with 1% of files changed. One warm-up run is
thrown out, then each mode runs --reps times. Prints the median, min and max.

Note: files are in the OS cache after the warm-up, so hashing is faster than
it would be from disk.
"""
import argparse
import os
import random
import shutil
import statistics
import tempfile
import time

import monitor

# (label, number of files, size of each file)
FOLDERS = [
    ("100 x 4KB", 100, 4 * 1024),
    ("1k x 4KB", 1_000, 4 * 1024),
    ("10k x 4KB", 10_000, 4 * 1024),
    ("8 x 32MB", 8, 32 * 1024 * 1024),
]

rng = random.Random(435)


def make_folder(root, n, size):
    paths = []
    for i in range(n):
        sub = os.path.join(root, f"d{i // 100:03d}")  # 100 files per subfolder
        os.makedirs(sub, exist_ok=True)
        p = os.path.join(sub, f"f{i:05d}.bin")
        with open(p, "wb") as f:
            f.write(rng.randbytes(size))
        paths.append(p)
    return paths


def change_some(paths, size):
    for p in rng.sample(paths, max(1, len(paths) // 100)):
        with open(p, "wb") as f:
            f.write(rng.randbytes(size))


def time_scan(root, base, mode):
    start = time.perf_counter()
    monitor.scan(root, base, mode)
    return (time.perf_counter() - start) * 1000  # ms


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=10)
    reps = ap.parse_args().reps

    print(f"{'folder':10} {'scenario':10} {'mode':6} {'median ms':>10} {'min':>9} {'max':>9} {'speedup':>8}")
    for label, n, size in FOLDERS:
        work = tempfile.mkdtemp()
        try:
            paths = make_folder(work, n, size)
            base = monitor.take_baseline(work)
            time.sleep(0.05)
            for scenario in ("unchanged", "1% changed"):
                if scenario == "1% changed":
                    change_some(paths, size)
                for mode in monitor.MODES:  # warm-up
                    time_scan(work, base, mode)
                times = {m: [] for m in monitor.MODES}
                for _ in range(reps):
                    for mode in monitor.MODES:  # alternate modes so they share any slowdowns
                        times[mode].append(time_scan(work, base, mode))
                full = statistics.median(times["full"])
                for mode in monitor.MODES:
                    t = times[mode]
                    med = statistics.median(t)
                    print(f"{label:10} {scenario:10} {mode:6} {med:10.2f} {min(t):9.2f} {max(t):9.2f} {full / med:7.1f}x")
        finally:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
