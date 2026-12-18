#!/usr/bin/env python3

"""
Characterize a directory of ROOT sample chunks.

Files are expected to be named like <process>_<chunk>.root
(e.g. stage2_Hbb_12.root -> process "stage2_Hbb", chunk 12).

Prints:
  - number of files (chunks) per process
  - number of entries per file (individually, optional)
  - number of entries per process (total / mean / std / min / max)
  - optionally, the list of branches (checked for consistency across files)

Usage:
  python characterize_samples.py <dir_or_files> [...] [--branches] [--no-per-file]
"""

import argparse
import re
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import uproot
from tabulate import tabulate

CHUNK_RE = re.compile(r"^(?P<process>.+?)_(?P<chunk>\d+)\.root$")


def parse_args():
    """Parse the command line."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("inputs", nargs="+", help="Directories (non-recursive) and/or individual .root files")
    p.add_argument("-t", "--tree", default=None,
                   help="TTree name (default: the first TTree found in each file, latest cycle)")
    p.add_argument("-b", "--branches", action="store_true", help="Also print the list of branches")
    p.add_argument("--no-per-file", action="store_true", help="Skip the per-file entries table")
    p.add_argument("-j", "--workers", type=int, default=8, help="Number of parallel file readers (default: 8)")
    p.add_argument("--fmt", default="simple_outline", help="tabulate table format (default: simple_outline)")
    return p.parse_args()


def collect_files(inputs):
    """Return the .root files given directly or found (non-recursively) in the given directories.
    """
    files = []
    for inp in inputs:
        path = Path(inp)
        if path.is_dir():
            files.extend(sorted(path.glob("*.root")))  # non-recursive on purpose
        elif path.is_file():
            files.append(path)
        else:
            print(f"WARNING: skipping non-existent input {inp}", file=sys.stderr)
    return files


def split_name(path):
    """Split '<process>_<chunk>.root' into (process, chunk); chunk is None if the name has no chunk
    number.
    """
    m = CHUNK_RE.match(path.name)
    if m:
        return m["process"], int(m["chunk"])
    return path.stem, None


def find_tree_name(f, requested):
    # classnames() lists cycles like "tree;19"; strip the cycle, uproot then resolves the latest one
    """Return the name of the requested TTree (checking it exists), or of the first TTree in the
    file.
    """
    names = list(dict.fromkeys(k.split(";")[0] for k, c in f.classnames().items() if c == "TTree"))
    if requested is None:
        if not names:
            raise RuntimeError("no TTree found in file")
        return names[0]
    if requested.split(";")[0] not in names:
        available = ", ".join(names) if names else "none"
        raise RuntimeError(f"no TTree named '{requested}' (available TTrees: {available})")
    return requested


def inspect_file(*, path, tree_name, want_branches):
    """Read entries (and optionally branches) of one file; errors are recorded instead of raised.
    """
    process, chunk = split_name(path)
    info = {"path": path, "process": process, "chunk": chunk, "entries": None, "branches": None, "error": None}
    try:
        with uproot.open(path) as f:
            tname = find_tree_name(f, tree_name)
            tree = f[tname]
            info["tree"] = tname
            info["entries"] = tree.num_entries
            info["n_cycles"] = sum(1 for k in f.keys() if k.split(";")[0] == tname.split(";")[0])
            if want_branches:
                info["branches"] = tuple((b.name, b.typename) for b in tree.branches)
    except Exception as e:  # report and carry on
        info["error"] = f"{type(e).__name__}: {e}"
    return info


def main():
    """Scan all files in parallel and print the summary tables."""
    args = parse_args()
    files = collect_files(args.inputs)
    if not files:
        sys.exit("No .root files found.")

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        infos = list(pool.map(lambda p: inspect_file(path=p, tree_name=args.tree, want_branches=args.branches), files))

    infos.sort(key=lambda i: (i["process"], i["chunk"] if i["chunk"] is not None else -1, i["path"].name))
    good = [i for i in infos if i["error"] is None]
    bad = [i for i in infos if i["error"] is not None]

    if not good:
        errors = defaultdict(list)
        for i in bad:
            errors[i["error"]].append(i["path"].name)
        print(f"ERROR: none of the {len(files)} file(s) could be read.", file=sys.stderr)
        for err, names in errors.items():
            print(f"  {err}  [{len(names)} file(s), e.g. {names[0]}]", file=sys.stderr)
        sys.exit(1)

    by_proc = defaultdict(list)
    for i in good:
        by_proc[i["process"]].append(i)

    print(f"\nScanned {len(files)} file(s) from: {', '.join(args.inputs)}")
    print(f"Tree name(s): {', '.join(sorted({i['tree'] for i in good}))}")
    multi = [i for i in good if i.get("n_cycles", 1) > 1]
    if multi:
        print(f"Note: {len(multi)} file(s) contain several cycles of the tree (older ones are AutoSave "
              "snapshots of the same data); entries are taken from the latest cycle.")

    # --- Files / chunks per process ---
    rows = []
    for proc, items in sorted(by_proc.items()):
        chunks = sorted(i["chunk"] for i in items if i["chunk"] is not None)
        missing, rng = "", "n/a"
        if chunks:
            gaps = sorted(set(range(chunks[0], chunks[-1] + 1)) - set(chunks))
            missing = ", ".join(map(str, gaps)) if gaps else "-"
            rng = f"{chunks[0]}-{chunks[-1]}"
        rows.append([proc, len(items), rng, missing])
    rows.append(["TOTAL", len(good), "", ""])
    print("\n== Files / chunks per process ==")
    print(tabulate(rows, headers=["Process", "Files", "Chunk range", "Missing chunks"], tablefmt=args.fmt))

    # --- Entries per file ---
    if not args.no_per_file:
        rows = [[i["process"], i["chunk"], i["path"].name, f"{i['entries']:,}"] for i in good]
        print("\n== Entries per file ==")
        print(tabulate(rows, headers=["Process", "Chunk", "File", "Entries"], tablefmt=args.fmt,
                       colalign=("left", "right", "left", "right")))

    # --- Entries per process ---
    rows = []
    grand = 0
    for proc, items in sorted(by_proc.items()):
        n = np.array([i["entries"] for i in items], dtype=np.int64)
        grand += int(n.sum())
        rows.append([proc, len(n), f"{n.sum():,}", f"{n.mean():,.1f}", f"{n.std():,.1f}", f"{n.min():,}", f"{n.max():,}"])
    rows.append(["TOTAL", len(good), f"{grand:,}", "", "", "", ""])
    print("\n== Entries per process ==")
    print(tabulate(rows, headers=["Process", "Files", "Total", "Mean", "Std", "Min", "Max"], tablefmt=args.fmt,
                   colalign=("left",) + ("right",) * 6))

    # --- Branches ---
    if args.branches and good:
        ref = good[0]
        print(f"\n== Branches (from {ref['path'].name}) ==")
        rows = [[k, name, typ] for k, (name, typ) in enumerate(ref["branches"])]
        print(tabulate(rows, headers=["#", "Branch", "Type"], tablefmt=args.fmt))
        differing = [i for i in good if i["branches"] != ref["branches"]]
        if differing:
            print(f"WARNING: {len(differing)} file(s) have a different branch list, e.g.:")
            ref_set = set(ref["branches"])
            for i in differing[:5]:
                s = set(i["branches"])
                print(f"  {i['path'].name}: +{sorted(n for n, _ in s - ref_set)} -{sorted(n for n, _ in ref_set - s)}")
        else:
            print(f"All {len(good)} file(s) have identical branches ({len(ref['branches'])}).")

    # --- Errors ---
    if bad:
        print(f"\n== {len(bad)} file(s) could not be read ==")
        print(tabulate([[i["path"].name, i["error"]] for i in bad], headers=["File", "Error"], tablefmt=args.fmt))

    print()


if __name__ == "__main__":
    main()
