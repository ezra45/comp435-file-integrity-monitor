# COMP 435 File Integrity Monitor

A simple file integrity monitor for testing one tradeoff: how much faster is a
metadata-based "fast" scan than hashing every file, and what does it miss?

## Modes

| mode | skips hashing a file when... |
|---|---|
| `full` | never, hashes every file |
| `fast` | size and mtime match the baseline |
| `ctime` | size, mtime and ctime match the baseline |

An attacker can set mtime back with `os.utime` or `touch -d`, which fools fast
mode. On Linux and macOS, ctime is set by the kernel and can't be set back, so
ctime mode catches this. On Windows, Python's `st_ctime` is the file's creation
time, so ctime mode doesn't help there.

## Usage

Needs Python 3.9 or later. No extra packages.

```
python3 monitor.py baseline <dir> <baseline.json>
python3 monitor.py scan <dir> <baseline.json> --mode full|fast|ctime
python3 monitor.py selftest
python3 bench.py
```

Keep `baseline.json` outside the monitored directory. `scan` exits with 1 if
anything changed.

- `selftest` runs each attack and harmless change in every mode and prints
  whether it was detected.
- `bench.py` times each mode on folders of 100, 1k and 10k small files and 8 large
  files, with nothing changed and with 1% changed (1 warm-up run, then 10 timed
  runs). It takes a few minutes and about 300 MB of temp space.

Our output is in `results_windows.txt` and `results_linux.txt` (Linux was WSL2
Ubuntu on ext4).

## Limitations

- Timed runs read from the OS cache, so hashing is faster than from disk.
- Symlinks are skipped, and permissions and owners aren't tracked.
- A rename plus an edit shows up as a delete and an add.
- `baseline.json` isn't protected, so an attacker who can write it can re-baseline.
