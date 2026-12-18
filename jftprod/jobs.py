"""
Preparing samples and running jobs.
Shared by the local and the condor runner.

prepare_sample() resolves and patches all cards of a sample once, into a 'sample directory':

    <sample_dir>/sample.json        everything a job needs (sample settings, card files, provenance)
    <sample_dir>/cards/<role>__<file>
    <sample_dir>/integration.tar.gz (Whizard workflows, after run_integration)

run_job() then only needs that directory, a chunk number and a scratch directory.
"""

import dataclasses
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import time
from pathlib import Path

from . import cards as cardlib
from . import simulation
from . import workflows
from .config import Sample, ConfigError
from .status import count_events
from .tools.common import stage_out, StepError

INTEGRATION_TARBALL = "integration.tar.gz"
REPO_DIR = Path(__file__).resolve().parent.parent


def sha1(text):
    """SHA-1 of a text, to identify card contents."""
    return hashlib.sha1(text.encode()).hexdigest()


def git_version():
    """
    Version of this repository ('git describe', '-dirty' if there are uncommitted changes),
    recorded with each sample for traceability.
    """
    try:
        out = subprocess.run(["git", "-C", REPO_DIR, "describe", "--always", "--dirty"],
                             capture_output=True, text=True, timeout=30)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
        return "unknown (no git commit yet, or not a git checkout)"
    except (OSError, subprocess.SubprocessError):
        return "unknown (git not available)"


def check_sample(sample):
    """
    Check that a sample's cards, patches, keep list and simulation fit its workflow.
    Returns the workflow.
    """
    wf = workflows.get(sample.workflow)
    missing = set(wf.card_roles) - set(sample.cards)
    if missing:
        raise ConfigError(f"{sample.name}: workflow {wf.name} needs cards {sorted(missing)}")
    extra = set(sample.cards) - set(wf.card_roles)
    if extra:
        raise ConfigError(f"{sample.name}: workflow {wf.name} does not use cards {sorted(extra)}")
    sim = simulation.get(sample.simulation["type"])
    if wf.gen_kind not in sim.reads:
        raise ConfigError(f"{sample.name}: simulation {sim.name} cannot read the output of workflow {wf.name}")
    keepable = list(wf.keepable) + list(sim.keepable(wf.gen_kind)) + ["logs"]
    bad = set(sample.keep) - set(keepable)
    if bad:
        raise ConfigError(f"{sample.name}: cannot keep {sorted(bad)}; with workflow {wf.name} and simulation "
                          f"{sim.name}, it can keep {keepable}")
    bad = set(sample.patches) - set(sample.all_cards())
    if bad:
        raise ConfigError(f"{sample.name}: patches for unknown card roles {sorted(bad)}")
    return wf


def prepare_sample(*, production, sample, sample_dir, output_dir):
    """Resolve, patch and copy the cards of a sample, and write sample.json."""

    # check the sample, and that the files the simulation uses in place exist
    wf = check_sample(sample)
    try:
        simulation.get(sample.simulation["type"]).check_files(sample.simulation)
    except StepError as e:
        raise ConfigError(f"{sample.name}: {e}") from None
    sample_dir = Path(sample_dir)
    (sample_dir / "cards").mkdir(parents=True, exist_ok=True)

    # loop over all cards for this sample
    card_files, provenance, texts = {}, {}, {}
    for role, ref in sample.all_cards().items():
        # resolve the card path
        resolved = cardlib.resolve(ref)
        original = resolved.path.read_text()
        # apply patches
        text = cardlib.apply_patches(text=original, patches=sample.patches.get(role), name=f"{sample.name}/{role}")
        name = f"{role}__{resolved.path.name}"
        (sample_dir / "cards" / name).write_text(text)
        # set provenance
        provenance[role] = resolved.origin | {"ref": ref, "sha1": sha1(text), "patched": text != original}
        # in case of patches, keep the unpatched card too, for the output metadata
        if text != original:
            (sample_dir / "cards" / "original").mkdir(exist_ok=True)
            (sample_dir / "cards" / "original" / name).write_text(original)
            provenance[role]["original_sha1"] = sha1(original)
        card_files[role], texts[role] = name, text
    
    # gather everything in a dict
    # and write it as json file
    info = {
        "production": production.name,
        "key4hep_release": production.key4hep_release,
        "sample": dataclasses.asdict(sample),
        "output_dir": str(output_dir).rstrip("/") + "/" + sample.name,
        "cards": card_files,
        "card_provenance": provenance,
        "needs_integration": wf.needs_integration(texts),
        "code_version": git_version(),
        "prepared": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    (sample_dir / "sample.json").write_text(json.dumps(info, indent=2))
    return info


def load_sample_dir(sample_dir):
    """
    Read a prepared sample directory. Returns (sample.json content, Sample, {role: card text}).
    """
    sample_dir = Path(sample_dir)
    info = json.loads((sample_dir / "sample.json").read_text())
    sample = Sample(**info["sample"])
    texts = {role: (sample_dir / "cards" / f).read_text() for role, f in info["cards"].items()}
    return info, sample, texts


def run_integration(*, sample_dir, workdir, tarball=None):
    """Integrate once for a sample (Whizard). Writes the grid tarball (default: into the sample dir)."""
    info, sample, texts = load_sample_dir(sample_dir)
    tarball = Path(tarball or Path(sample_dir) / INTEGRATION_TARBALL).resolve()
    if not info["needs_integration"]:
        print(f"{sample.name}: no separate integration needed")
        return None
    start = time.time()
    workflows.get(sample.workflow).integrate(cards=texts, sample=sample, workdir=Path(workdir), tarball=tarball)
    print(f"{sample.name}: integration done in {time.time() - start:.0f} s -> {tarball}", flush=True)
    return tarball


def run_job(*, sample_dir, chunk, workdir, output_dir=None, use_xrootd=False):
    """Run one job (chunk) of a sample in workdir and copy its outputs to output_dir."""
    sample_dir, workdir = Path(sample_dir).resolve(), Path(workdir).resolve()
    info, sample, texts = load_sample_dir(sample_dir)
    output_dir = output_dir or info["output_dir"]
    n_events = sample.chunk_events(chunk)
    workdir.mkdir(parents=True, exist_ok=True)
    wf = workflows.get(sample.workflow)
    integration = None
    if info["needs_integration"]:
        integration = sample_dir / INTEGRATION_TARBALL
        if not integration.is_file():
            raise StepError(f"{sample.name}: integration grids {integration} missing; run the integration first")
    print(f"=== {sample.name} chunk {chunk}: {n_events} events, seed {sample.chunk_seed(chunk)}, "
          f"workflow {wf.name}, workdir {workdir}", flush=True)
    start = time.time()
    gen = wf.generate(cards=texts, sample=sample, chunk=chunk, n_events=n_events, workdir=workdir, keep=sample.keep,
                      integration=integration)
    name = f"{sample.name}_{chunk}"
    sim = simulation.get(sample.simulation["type"]).run(gen=gen, texts=texts, sample=sample, chunk=chunk,
                                                        workdir=workdir, output_name=f"{name}.root",
                                                        keep=sample.keep)
    found = count_events(sim.path)   # catches steps that silently stop early
    if found != n_events:
        raise StepError(f"{sim.path} has {found} events instead of {n_events}")
    copied = [stage_out(src=sim.path, dest_dir=output_dir, use_xrootd=use_xrootd)]
    intermediates = gen.intermediates | sim.intermediates
    for key in sample.keep:
        if key == "logs":
            logs = workdir / f"{name}.logs.tar.gz"
            with tarfile.open(logs, "w:gz") as tar:
                for p in sorted(workdir.rglob("*.log")):
                    tar.add(p, arcname=str(p.relative_to(workdir)))
            src = logs
        else:
            src = intermediates[key]
        copied.append(stage_out(src=src, dest_dir=output_dir.rstrip("/") + "/extra",
                                name=f"{name}{''.join(Path(src).suffixes)}", use_xrootd=use_xrootd))
    print(f"=== {sample.name} chunk {chunk} done in {time.time() - start:.0f} s:", *copied, sep="\n    ", flush=True)
    return copied


def clean(workdir):
    """Remove a work directory (errors are ignored)."""
    shutil.rmtree(workdir, ignore_errors=True)


def scratch_root():
    """Local scratch for interactive runs: $JFT_WORKDIR, else $TMPDIR, else /tmp/$USER (never EOS)."""
    root = os.environ.get("JFT_WORKDIR") or os.environ.get("TMPDIR") or f"/tmp/{os.environ.get('USER', 'jft')}"
    return Path(root) / "jft-work"
