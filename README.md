# COMP 435 File Integrity Monitor

A small file integrity monitor used to measure one tradeoff: **what does a
metadata-based "fast" scan cost in detection, and what does it buy in speed?**

## Modes

| mode | skips hashing a file when... | weakness |
|---|---|---|
| `full` | never; hashes every file (SHA-256) | slowest |
| `fast` | size and mtime match the baseline | an attacker can restore mtime with `os.utime` |
| `ctime` | size, mtime **and** ctime match | Linux/macOS: ctime can't be set from user space. **Windows: Python's `st_ctime` is creation time, so this mode adds nothing** |

Renames are detected by matching a deleted path's hash to an added path's hash.

## Reproduce everything (one command)

Requires Python 3.9+.

```
pip install -r requirements.txt
python3 run_all.py
```

A quick smoke test (about 30 seconds) is `python3 run_all.py --quick`.
The full run takes a few minutes and needs about 300 MB of free temp space.

Output goes to `results/<os>/`:

- `env.json`: OS, Python version, seed, ctime semantics on this OS
- `detection_table.md` / `.csv`: every test in every mode
- `timing_raw.csv`: every timed run
- `timing_summary.csv`: median, min, max, stdev, speedup vs full
- `timing.png`: the plot

Run it on each OS you want results for. Results are kept in separate folders,
so a Windows run and a macOS run don't overwrite each other. If matplotlib is
missing, the CSVs are still written; draw the plot later on any machine with
`python3 bench.py --plot-only results/<os>`.

`results/linux` was produced in WSL2 Ubuntu on an ext4 filesystem (not
`/mnt/c`, whose timestamps follow Windows rules).

## Using the monitor directly

```
python3 monitor.py baseline <dir> <baseline.json>
python3 monitor.py scan <dir> <baseline.json> --mode full|fast|ctime
python3 monitor.py selftest
```

Keep `baseline.json` outside the monitored directory. The scan exits 1 if
anything changed.

## Test matrix

Attacks (should be detected): edit, same-size edit, same-size edit with mtime
restored, atomic save with new content, rename, delete, add.

Benign changes (should not alarm): touch, editor-style atomic save with the same
content, chmod, a hardlink created outside the directory, an xattr change.

Benign changes never cause a false alarm in any mode, because a metadata
mismatch only triggers a re-hash and the hash still matches. Their cost shows up
as **extra files hashed**, which the tables report in parentheses.

## Benchmark design

- Shapes: 100, 1k and 10k files of 4 KB, plus 8 files of 32 MB (stat cost scales
  with file count, hash cost scales with bytes).
- Scenarios: nothing changed, and 1% of files rewritten with same-size content.
- One discarded warm-up run, then 10 timed runs per mode, modes interleaved.
- Only `scan()` is timed (`time.perf_counter`). Random content uses seed 435.

## Known limitations

- **Warm cache.** Every timed run reads from the OS page cache, which makes
  hashing cheaper than on a cold disk. The measured speedup is a lower bound.
- **Windows ctime** is creation time (true through at least Python 3.13), so
  ctime results only mean something on Linux or macOS.
- **Windows file-open overhead** (including antivirus scanning on open) makes
  small-file hashing slower than on Linux/macOS, so absolute times differ by OS.
- Symlinks are skipped, so a swapped symlink is invisible.
- Permissions, ownership and xattrs are not tracked, only content.
- A rename combined with an edit shows up as delete + add.
- There is a gap between `stat` and hashing, and scanning is polling, not real time.
- `baseline.json` is not protected. An attacker who can write it can regenerate it.
