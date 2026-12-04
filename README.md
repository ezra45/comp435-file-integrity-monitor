# COMP 435 File Integrity Monitor

A small file integrity monitor used to measure one tradeoff: what does a metadata-based "fast" scan cost in detection, and what does it buy in speed?

## Modes

| mode | skips hashing a file when... | weakness |
|---|---|---|
| `full` | never; hashes every file (SHA-256) | slowest |
| `fast` | size and mtime match the baseline | an attacker can restore mtime with `os.utime` |
| `ctime` | size, mtime **and** ctime match | Linux/macOS: ctime can't be set from user space. **Windows: Python's `st_ctime` is creation time, so this mode adds nothing** |

Renames are detected by matching a deleted path's hash to an added path's hash.

## Reproduce everything

Requires Python 3.9+.

```
pip install -r requirements.txt
python3 run_all.py
```

A quick smoke test is `python3 run_all.py --quick`.
The full run takes a few minutes and needs about 300mb of free temp space.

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

## Using the monitor directly

```
python3 monitor.py baseline <dir> <baseline.json>
python3 monitor.py scan <dir> <baseline.json> --mode full|fast|ctime
python3 monitor.py selftest
```

Keep `baseline.json` outside the monitored directory. The scan exits 1 if
anything changed.
