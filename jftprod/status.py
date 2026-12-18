"""Which chunks of a production exist in the output directory."""
import os
import re
import subprocess

from .tools.common import xrootd_url


def ranges(numbers):
    """[0, 1, 2, 5, 7, 8] -> '0-2,5,7-8'"""
    out, numbers = [], sorted(numbers)
    i = 0
    while i < len(numbers):
        j = i
        while j + 1 < len(numbers) and numbers[j + 1] == numbers[j] + 1:
            j += 1
        out.append(str(numbers[i]) if i == j else f"{numbers[i]}-{numbers[j]}")
        i = j + 1
    return ",".join(out)


def parse_ranges(text, n_max):
    """'0-2,5' -> [0, 1, 2, 5]; 'all' -> range(n_max)."""
    if text == "all":
        return list(range(n_max))
    out = set()
    for part in text.split(","):
        a, _, b = part.partition("-")
        out.update(range(int(a), int(b or a) + 1))
    bad = [c for c in out if not 0 <= c < n_max]
    if bad:
        raise ValueError(f"chunks {ranges(bad)} out of range 0..{n_max - 1}")
    return sorted(out)


def list_dir(d):
    """File names in directory d (not recursive). On EOS, via xrootd: the FUSE mount can show
    stale listings that miss files written shortly before by batch jobs."""
    url = xrootd_url(d)
    if url:
        server, path = url[len("root://"):].split("/", 1)
        proc = subprocess.run(["xrdfs", f"root://{server}", "ls", "/" + path.lstrip("/")],
                              capture_output=True, text=True)
        if proc.returncode == 0:
            return [line.rstrip("/").rsplit("/", 1)[-1] for line in proc.stdout.split()], url
        if "No such file or directory" in proc.stderr:
            return [], url
        print(f"WARNING: xrdfs ls failed ({proc.stderr.strip()}); falling back to the FUSE mount")
    try:
        return os.listdir(d), d
    except FileNotFoundError:
        return [], d


def count_events(path):
    """Number of events in an EDM4HEP file (local path or xrootd URL), or None if it is unreadable."""
    import ROOT   # reads xrootd URLs natively (uproot would need fsspec-xrootd)
    ROOT.gErrorIgnoreLevel = ROOT.kError
    f = ROOT.TFile.Open(str(path))
    tree = f.Get("events") if f and not f.IsZombie() else None
    n = tree.GetEntries() if tree else None
    if f:
        f.Close()
    return n


def done_chunks(*, sample, output, check_events=False):
    """Return {chunk: problem or None} for the files of a sample that exist."""
    names, d = list_dir(os.path.join(output, sample.name))
    pattern = re.compile(rf"^{re.escape(sample.name)}_(\d+)\.root$")
    found = {}
    for name in names:
        m = pattern.match(name)
        if m and int(m[1]) < sample.n_chunks:
            found[int(m[1])] = None
    if check_events:
        for c in found:
            n = count_events(f"{d.rstrip('/')}/{sample.name}_{c}.root")
            if n is None:
                found[c] = "unreadable, or no 'events' tree"
            elif n != sample.chunk_events(c):
                found[c] = f"{n} events instead of {sample.chunk_events(c)}"
    return found


def report(*, production, samples, output, check_events=False):
    """Print a table; return {Sample: [missing or bad chunks]}."""
    todo = {}
    print(f"{'sample':45s} {'done':>7s} {'total':>7s}  missing / bad")
    for s in samples:
        found = done_chunks(sample=s, output=output, check_events=check_events)
        good = [c for c, problem in found.items() if problem is None]
        missing = sorted(set(range(s.n_chunks)) - set(good))
        print(f"{s.name:45s} {len(good):7d} {s.n_chunks:7d}  {ranges(missing) or '-'}")
        for c, problem in sorted(found.items()):
            if problem:
                print(f"    chunk {c}: {problem}")
        if missing:
            todo[s] = missing
    return todo
