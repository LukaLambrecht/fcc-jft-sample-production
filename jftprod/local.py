"""Run jobs interactively, on the current machine."""
import contextlib
import dataclasses
import shutil
import sys
import traceback
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from . import jobs, metadata
from .tools import whizard


def _run_one(sample_dir, chunk, workdir, output_dir, keep_workdir, quiet):
    """Run one job in its own work directory; never raises. With quiet, its output goes to job.log.
    Returns (ok, workdir, log).
    """
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    log = workdir / "job.log"
    with open(log, "w") if quiet else contextlib.nullcontext() as f:
        with contextlib.redirect_stdout(f) if quiet else contextlib.nullcontext():
            try:
                jobs.run_job(sample_dir, chunk, workdir, output_dir)
            except Exception:  # noqa: BLE001 (report any failure, continue with other jobs)
                traceback.print_exc(file=sys.stdout)
                return False, workdir, log
    if not keep_workdir:
        jobs.clean(workdir)
    return True, workdir, log


def prepare(production, samples, output, workroot, events=None, integration_cache=None):
    """Prepare sample directories (and integrate where needed). Returns {sample name: sample_dir}."""
    integration_cache = Path(integration_cache or workroot / "integrations")
    dirs = {}
    for sample in samples:
        if events:   # quick tests: override the number of events per job
            sample = dataclasses.replace(sample, events_per_job=events, n_events=events * sample.n_chunks)
        sample_dir = workroot / sample.name
        info = jobs.prepare_sample(production, sample, sample_dir, output)
        if info["needs_integration"]:
            _, s, texts = jobs.load_sample_dir(sample_dir)
            # integration grids are cached by (card, seed), so repeated test runs skip the integration
            cached = integration_cache / f"{whizard.integration_key(texts['whizard'], s.integration_seed)}.tar.gz"
            if not cached.exists():
                cached.parent.mkdir(parents=True, exist_ok=True)
                jobs.run_integration(sample_dir, workroot / f"integration_{s.name}", cached)
                jobs.clean(workroot / f"integration_{s.name}")
            else:
                print(f"{s.name}: reusing integration grids {cached}")
            shutil.copyfile(cached, sample_dir / jobs.INTEGRATION_TARBALL)
        dirs[sample.name] = sample_dir
    return dirs


def run(production, chunks, output, workroot, events=None, n_parallel=1, keep_workdir=False, integration_cache=None,
        overwrite_metadata=False):
    """Prepare the samples, write the output metadata, and run the jobs.
    chunks: {Sample: [chunk numbers]}. integration_cache: where Whizard grids are kept between runs.
    """
    sample_dirs = prepare(production, list(chunks), output, workroot, events, integration_cache)
    metadata.write(production, sample_dirs, {s.name: cs for s, cs in chunks.items()}, output, "local run",
                   overwrite=overwrite_metadata)
    tasks = [(sample_dirs[s.name], c, workroot / s.name / f"job_{c}", None, keep_workdir, n_parallel > 1)
             for s, cs in chunks.items() for c in cs]
    print(f"running {len(tasks)} job(s), {n_parallel} in parallel; scratch: {workroot}", flush=True)
    if n_parallel > 1:
        with ProcessPoolExecutor(n_parallel) as pool:
            results = list(pool.map(_run_one, *zip(*tasks)))
    else:
        results = [_run_one(*t) for t in tasks]
    failed = [(w, log) for ok, w, log in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} jobs succeeded")
    for w, log in failed:
        print(f"FAILED: work directory kept: {w}" + (f" (log: {log})" if n_parallel > 1 else ""))
    return not failed
