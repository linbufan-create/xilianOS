# SPDX-License-Identifier: GPL-3.0-only
"""Check trusted AUR source snapshots in isolated builds and disposable guests."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from aur_auto import validate_name
from xaur import PORTS
from xos_cc import BUILD, ROOT


def check(item, directory, opts):
    name, snapshot = item
    row = dict(name=name, built=False, guest="not-tested", status="build-failed")
    log = directory / (name + ".log")
    cmd = [sys.executable, "-B", ROOT / "scripts/xaur.py", "--auto", name]
    if snapshot:
        cmd += ["--snapshot", snapshot]
    if opts.dep_root:
        cmd += ["--dep-root", opts.dep_root]

    def invoke(argv):
        result = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=240, text=True, errors="replace")
        with log.open("a", encoding="utf-8") as stream:
            stream.write(result.stdout)
        if result.returncode:
            lines = result.stdout.strip().splitlines()
            error = next((line for line in lines if "error:" in line and "xaur.py:" not in line), None)
            raise ValueError(error or (lines[-1] if lines else f"exit {result.returncode}"))
        return result.stdout.splitlines()

    try:
        lines = invoke(cmd)
        prefix = "Automatic package: "
        if not lines or not lines[-1].startswith(prefix):
            raise ValueError("missing output directory")
        path = Path(lines[-1][len(prefix):]).resolve(strict=True)
        if path.parent != BUILD / "auto" / name:
            raise ValueError("unexpected output location")
        info = json.loads((path / "manifest.json").read_bytes())
        row.update(built=True, version=info["version"], status="built", lowered=info["lowered"],
                   output=path.relative_to(BUILD).as_posix(), system=info["projects"][-1]["target"]["system"],
                   dependencies=[p["name"] for p in info["projects"][:-1]])
        if opts.guest:
            row.update(guest="failed", status="guest-failed")
            lines = invoke([sys.executable, "-B", ROOT / "tests/aur_auto_i386.py", path, "--allow-unprobed"])
            if lines and lines[-1] == f"XILIANOS AUTO AUR I386 PASS {name} {info['version']}":
                row.update(guest="execution-tested", status="executed")
            elif lines and lines[-1] == f"XILIANOS AUTO INSTALL ONLY PASS {name} {info['version']}":
                row.update(guest="install-only", status="installed")
            else:
                raise ValueError("missing guest verdict")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        row["error"] = str(exc)[:512]
        with log.open("a", encoding="utf-8") as stream:
            stream.write(str(exc) + "\n")
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("packages", nargs="+", metavar="BASE[=DIR]",
                        help="BASE online, BASE=DIR offline, or BASE with --cache")
    parser.add_argument("--cache", action="store_true", help="use existing reviewed source caches offline")
    parser.add_argument("--dep-root", type=Path, help="trusted local dependency snapshots")
    parser.add_argument("--guest", action="store_true", help="test pacman and available execution probes")
    parser.add_argument("--jobs", type=int, choices=(1, 2, 3, 4), default=2)
    opts = parser.parse_args()
    items = {}
    for spec in opts.packages:
        name, sep, location = spec.partition("=")
        try:
            validate_name(name)
        except ValueError as exc:
            parser.error(str(exc))
        if name in items or (sep and not location):
            parser.error("expected unique package names and nonempty snapshot paths")
        if sep:
            items[name] = Path(location)
        elif opts.cache:
            if name not in PORTS:
                parser.error(f"use {name}=DIR for a non-catalog snapshot")
            items[name] = BUILD / "aur" / PORTS[name].revision
        else:
            items[name] = None
    if BUILD.resolve() != BUILD:
        parser.error("build directory must not be redirected")
    BUILD.mkdir(exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="obj_aur_batch_", dir=BUILD))
    print("Batch logs:", directory, flush=True)
    with ThreadPoolExecutor(max_workers=opts.jobs) as pool:
        rows = list(pool.map(lambda item: check(item, directory, opts), items.items()))
    totals = dict(Counter(r["status"] for r in rows))
    report = directory / "report.json"
    report.write_text(json.dumps(dict(totals=totals, packages=rows), indent=2) + "\n", encoding="ascii")
    for row in rows:
        print(row["name"], row["status"], row.get("error", ""))
    print("Batch report:", report)
    return int(any(row["status"].endswith("-failed") for row in rows))


if __name__ == "__main__":
    sys.exit(main())
