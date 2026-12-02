"""
Usage:
  python3 monitor.py baseline <dir> <baseline.json>
  python3 monitor.py scan <dir> <baseline.json> [--mode full|fast|ctime]
  python3 monitor.py selftest

Keep baseline.json outside the monitored directory
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

MODES = ("full", "fast", "ctime")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def walk(root):
    """Yield (relative_path, absolute_path) for every regular file."""
    for dirpath, _, names in os.walk(root):
        for name in names:
            full = os.path.join(dirpath, name)
            if os.path.isfile(full) and not os.path.islink(full):
                yield os.path.relpath(full, root), full


def take_baseline(root):
    snap = {}
    for rel, full in walk(root):
        st = os.stat(full)
        snap[rel] = {
            "size": st.st_size,
            "mtime_ns": st.st_mtime_ns,
            "ctime_ns": st.st_ctime_ns,
            "sha256": sha256(full),
        }
    return snap


def scan(root, baseline, mode="full", stats=None):
    """Compare directory to baseline. Returns dict of added/deleted/renamed/modified.

    full:  hash every file.
    fast:  skip hashing when size and mtime match the baseline.
    ctime: like fast, but ctime must also match. On Linux/macOS ctime is the
           inode-change time and cannot be set from user space. On Windows,
           Python's st_ctime is the creation time, so this mode adds nothing there.
    If `stats` is a dict, stats["hashed"] is set to the number of files hashed.
    """
    current = {}
    hashed = 0
    for rel, full in walk(root):
        old = baseline.get(rel)
        if mode in ("fast", "ctime") and old is not None:
            st = os.stat(full)
            same = st.st_size == old["size"] and st.st_mtime_ns == old["mtime_ns"]
            if mode == "ctime":
                same = same and st.st_ctime_ns == old["ctime_ns"]
            if same:
                current[rel] = old["sha256"]
                continue
        current[rel] = sha256(full)
        hashed += 1
    if stats is not None:
        stats["hashed"] = hashed

    modified = sorted(p for p in current if p in baseline and current[p] != baseline[p]["sha256"])
    added = {p for p in current if p not in baseline}
    deleted = {p for p in baseline if p not in current}

    # A rename = a deleted path and an added path with identical content hash.
    renamed = []
    for d in sorted(deleted):
        for a in sorted(added):
            if current[a] == baseline[d]["sha256"]:
                renamed.append((d, a))
                added.discard(a)
                deleted.discard(d)
                break

    return {
        "modified": modified,
        "added": sorted(added),
        "deleted": sorted(deleted),
        "renamed": renamed,
    }


def has_changes(report):
    return any(report.values())


# ---------------------------------------------------------------- self-test

def _write(path, data):
    with open(path, "wb") as f:
        f.write(data)


def _t_edit(d):
    _write(os.path.join(d, "a.txt"), b"hello world, this is changed and longer")


def _t_edit_same_size(d):
    _write(os.path.join(d, "a.txt"), b"HELLO WORLD") 


def _t_edit_same_size_restore_mtime(d):
    p = os.path.join(d, "a.txt")
    st = os.stat(p)
    _write(p, b"HELLO WORLD")
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))


def _t_rename(d):
    os.rename(os.path.join(d, "a.txt"), os.path.join(d, "renamed.txt"))


def _t_delete(d):
    os.remove(os.path.join(d, "a.txt"))


def _t_add(d):
    _write(os.path.join(d, "new.txt"), b"new file")


def _t_touch(d):
    os.utime(os.path.join(d, "a.txt"))


class Unsupported(Exception):
    """Raised by a test action this OS or filesystem cannot perform."""


def _t_atomic_save_same(d):
    # How most editors save: write a temp file, then rename it over the original.
    # Content is unchanged, so this must not alarm.
    p = os.path.join(d, "a.txt")
    tmp = os.path.join(d, ".a.txt.swp")
    _write(tmp, b"hello world")
    os.replace(tmp, p)


def _t_atomic_save_changed(d):
    p = os.path.join(d, "a.txt")
    tmp = os.path.join(d, ".a.txt.swp")
    _write(tmp, b"HELLO WORLD")
    os.replace(tmp, p)


def _t_chmod(d):
    os.chmod(os.path.join(d, "a.txt"), 0o600)


def _t_hardlink(d):
    # Link lives outside the monitored dir, so only a.txt's metadata (nlink, ctime) changes.
    try:
        os.link(os.path.join(d, "a.txt"), os.path.join(os.path.dirname(d), "outside_link"))
    except (OSError, AttributeError) as e:
        raise Unsupported(str(e))


def _t_xattr(d):
    p = os.path.join(d, "a.txt")
    if hasattr(os, "setxattr"):  # Linux
        try:
            os.setxattr(p, "user.fim_test", b"1")
            return
        except OSError as e:
            raise Unsupported(str(e))
    if shutil.which("xattr"):  # macOS
        r = subprocess.run(["xattr", "-w", "user.fim_test", "1", p], capture_output=True)
        if r.returncode == 0:
            return
        raise Unsupported(r.stderr.decode(errors="replace").strip())
    raise Unsupported("no xattr support on this platform")


# (name, action, is_attack)
TESTS = [
    ("edit contents", _t_edit, True),
    ("edit, same size", _t_edit_same_size, True),
    ("edit, same size, restore mtime", _t_edit_same_size_restore_mtime, True),
    ("atomic save, changed content", _t_atomic_save_changed, True),
    ("rename", _t_rename, True),
    ("delete", _t_delete, True),
    ("add", _t_add, True),
    ("touch", _t_touch, False),
    ("editor atomic save, same content", _t_atomic_save_same, False),
    ("chmod", _t_chmod, False),
    ("hardlink (outside dir)", _t_hardlink, False),
    ("xattr change", _t_xattr, False),
]


def run_selftest(modes=MODES):
    """Run every test in every mode. Returns a list of dicts, one per test.

    Each row: name, attack (bool), and per mode a result ("detected", "MISSED",
    "ok", "FALSE ALARM", or "n/a") plus "<mode>_hashed": files hashed by that scan.
    """
    rows = []
    for name, action, is_attack in TESTS:
        row = {"test": name, "attack": is_attack}
        for mode in modes:
            workdir = tempfile.mkdtemp()
            target = os.path.join(workdir, "target")
            os.mkdir(target)
            try:
                _write(os.path.join(target, "a.txt"), b"hello world")
                _write(os.path.join(target, "b.txt"), b"untouched")
                base = take_baseline(target)
                # Let the clock move on: Linux timestamps can be tick-coarse, and an
                # action in the same tick as the baseline would leave ctime unchanged.
                time.sleep(0.05)
                try:
                    action(target)
                except Unsupported:
                    row[mode], row[mode + "_hashed"] = "n/a", ""
                    continue
                stats = {}
                changed = has_changes(scan(target, base, mode, stats))
                if is_attack:
                    row[mode] = "detected" if changed else "MISSED"
                else:
                    row[mode] = "FALSE ALARM" if changed else "ok"
                row[mode + "_hashed"] = stats["hashed"]
            finally:
                shutil.rmtree(workdir, ignore_errors=True)
        rows.append(row)
    return rows


def selftest():
    rows = run_selftest()
    print(f"{'test':34}" + "".join(f"{m:>17}" for m in MODES))
    print("-" * (34 + 17 * len(MODES)))
    for r in rows:
        cells = ""
        for m in MODES:
            cell = r[m] if r[m] == "n/a" else f"{r[m]} ({r[m + '_hashed']})"
            cells += f"{cell:>17}"
        print(f"{r['test']:34}{cells}")
    print("\n(n) = files hashed by that scan, out of 2.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("baseline")
    b.add_argument("dir")
    b.add_argument("baseline")

    s = sub.add_parser("scan")
    s.add_argument("dir")
    s.add_argument("baseline")
    s.add_argument("--mode", choices=list(MODES), default="full")

    sub.add_parser("selftest")
    args = ap.parse_args()

    if args.cmd == "baseline":
        snap = take_baseline(args.dir)
        with open(args.baseline, "w") as f:
            json.dump(snap, f, indent=2)
        print(f"Baseline of {len(snap)} files written to {args.baseline}")
    elif args.cmd == "scan":
        with open(args.baseline) as f:
            base = json.load(f)
        report = scan(args.dir, base, args.mode)
        for kind in ("modified", "added", "deleted", "renamed"):
            for item in report[kind]:
                print(f"{kind.upper():9} {item}")
        if not has_changes(report):
            print("No changes detected.")
        sys.exit(1 if has_changes(report) else 0)
    elif args.cmd == "selftest":
        selftest()


if __name__ == "__main__":
    main()