"""Running external programs, and copying files to their final location."""
import os
import shutil
import subprocess
import time
from pathlib import Path


class StepError(Exception):
    """A step of a job failed (program error, missing output, failed copy)."""


def run(*, cmd, cwd, log, env=None):
    """Run a command in cwd, with stdout and stderr going to the file log. Raise StepError on failure."""
    cmd = [str(c) for c in cmd]
    full_env = dict(os.environ, OMP_NUM_THREADS="1")   # Whizard otherwise uses all cores of the node
    full_env.update(env or {})
    log = Path(cwd) / log
    print(f"[{time.strftime('%H:%M:%S')}] {' '.join(cmd)}  (log: {log})", flush=True)
    start = time.time()
    with open(log, "w") as f:
        proc = subprocess.run(cmd, cwd=cwd, stdout=f, stderr=subprocess.STDOUT, env=full_env)
    print(f"[{time.strftime('%H:%M:%S')}] done in {time.time() - start:.0f} s, exit code {proc.returncode}", flush=True)
    if proc.returncode != 0:
        raise StepError(f"{cmd[0]} failed (exit code {proc.returncode}); last lines of {log}:\n{tail(log)}")
    return log


def tail(path, n=25):
    """Return the last n lines of a text file, to show with error messages."""
    try:
        with open(path, errors="replace") as f:
            return "".join(f.readlines()[-n:])
    except OSError:
        return "(no log)"


def require_file(path, what):
    """Return path if it exists and is not empty, else raise StepError: catches programs that
    'succeed' without output.
    """
    path = Path(path)
    if not path.is_file() or path.stat().st_size == 0:
        raise StepError(f"expected {what} {path} was not produced (or is empty)")
    return path


def expand_path(path, what):
    """
    Expand environment variables and ~ in a path setting, and check that it exists.
    Used for settings that point to files in place, e.g. in the key4hep release.
    """
    expanded = Path(os.path.expandvars(os.path.expanduser(str(path))))
    if "$" in str(expanded):
        raise StepError(f"{what}: undefined environment variable in {path} (is key4hep set up?)")
    if not expanded.exists():
        raise StepError(f"{what}: {expanded} does not exist (from {path})")
    return expanded


# ---------------------------------------------------------------- copying outputs

_EOS_INSTANCES = [   # local /eos path prefix -> xrootd server
    ("/eos/user/", "root://eosuser.cern.ch/"),
    ("/eos/home-", "root://eosuser.cern.ch/"),
    ("/eos/experiment/fcc/", "root://eospublic.cern.ch/"),
    ("/eos/project/", "root://eosproject.cern.ch/"),
]


def xrootd_url(path):
    """Map an /eos path to an xrootd URL (for batch jobs, where EOS is better accessed via xrootd)."""
    path = str(path)
    if path.startswith("root://"):
        return path
    for prefix, server in _EOS_INSTANCES:
        if path.startswith(prefix):
            if prefix == "/eos/home-":      # /eos/home-l/llambrec -> /eos/user/l/llambrec
                letter, rest = path[len(prefix):].split("/", 1)
                path = f"/eos/user/{letter}/{rest}"
            return server + path
    return None


def is_eos(path):
    """True if path is on EOS (an /eos path or an xrootd URL)."""
    return str(path).startswith(("/eos/", "root://"))


def stage_out(*, src, dest_dir, name=None, use_xrootd=False):
    """Copy src to dest_dir/name. Writes to a temporary name first, so incomplete files never look done."""
    src = Path(src)
    name = name or src.name
    if use_xrootd and is_eos(dest_dir):
        url = xrootd_url(dest_dir)
        if url is None:
            raise StepError(f"don't know the xrootd server for {dest_dir}; give the output as a root:// URL")
        # --posc: the file only appears on successful completion
        cmd = ["xrdcp", "--force", "--posc", "--path", "--silent", str(src), f"{url.rstrip('/')}/{name}"]
        for attempt in range(3):
            if subprocess.run(cmd).returncode == 0:
                return f"{url.rstrip('/')}/{name}"
            time.sleep(30 * (attempt + 1))
        raise StepError(f"copy failed: {' '.join(cmd)}")
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    tmp = dest_dir / f".{name}.part"
    shutil.copyfile(src, tmp)
    os.replace(tmp, dest_dir / name)
    return dest_dir / name
