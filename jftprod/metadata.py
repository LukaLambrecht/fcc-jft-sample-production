"""Metadata in the output directory, for later reference and reproducibility.

Every run or submission writes, before any job starts:

    <output>/metadata/metadata.yaml                   one entry per sample (see sample_entry), and a log of
                                                      all runs and submissions into this output directory
    <output>/metadata/production_<hash>.yaml          copy of each production config used
    <output>/metadata/cards/<sample>/<role>__<file>   the cards as the jobs got them (after patches)
    <output>/metadata/cards/<sample>/original/...     the unpatched cards, for roles with patches

Outputs made with different settings must not end up in the same sample directory (events with
the same seeds would repeat, or samples would mix). So each sample entry has a fingerprint of
everything that determines its events, and writing is refused if the output already has the
sample with another fingerprint (unless overwrite=True).

MAINTENANCE: the content of metadata.yaml is described in docs/tutorial.md; keep it in sync.
"""
import getpass
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import yaml

from . import jobs, simulation, workflows
from .config import ConfigError
from .status import ranges
from .tools import lhe
from .tools.common import stage_out, xrootd_url

DIRNAME = "metadata"
FILENAME = "metadata.yaml"
HEADER = ("# Metadata of the samples in this directory, written by fcc-jft-sample-production\n"
          "# (described in its docs/tutorial.md, section 'Output metadata').\n"
          "# Cards: cards/<sample>/; production configs: production_<hash>.yaml.\n")

# Placeholders for per-job values, when recording what the code sets in the cards of each job
EVENTS, SEED, WORKDIR = "<events in the chunk>", "<seed of the chunk>", "<work dir>"
FIRST_EVENT = "<chunk * events_per_job>"


def per_job_settings(sample, texts):
    """Lines the code adds or changes in each card for every job, as {role: [lines]}.

    Derived from the same functions the jobs use (Workflow.job_cards, Simulation.job_cards), with
    placeholders for the per-job values, so this record cannot drift from what jobs really do.
    """
    wf = workflows.get(sample.workflow)
    job = wf.job_cards(cards=texts, sample=sample, seed=SEED, n_events=EVENTS, keep=sample.keep, workdir=WORKDIR)
    sim = simulation.get(sample.simulation["type"])
    job |= sim.job_cards(texts=texts, seed=SEED, n_events=EVENTS, first_event=FIRST_EVENT)
    out = {}
    for role, text in job.items():
        before = set(texts[role].splitlines())
        added = [line.strip() for line in text.splitlines()
                 if line.strip() and line not in before and not line.strip().startswith(("#", "!"))]
        if added:
            out[role] = added
    return out


def fingerprint(entry):
    """Hash of everything that determines the events of a sample (cards, seeds, chunking, workflow)."""
    key = {
        "workflow": entry["workflow"]["name"],
        "simulation": entry["simulation"]["settings"],
        "cards": {role: c["sha1"] for role, c in entry["cards"].items()},
        "seed_offset": entry["seeds"]["seed_offset"],
        "events_per_job": entry["events"]["events_per_job"],
        "per_job_settings": entry["per_job_settings"],
    }
    return hashlib.sha1(json.dumps(key, sort_keys=True).encode()).hexdigest()[:16]


def sample_entry(*, info, sample, texts, config_file):
    """The metadata.yaml entry of one sample, from its prepared sample directory."""
    wf = workflows.get(sample.workflow)
    sim = simulation.get(sample.simulation["type"])
    cards = {}
    for role, prov in info["card_provenance"].items():
        c = {"file": f"cards/{sample.name}/{info['cards'][role]}", "reference": prov["ref"]}
        if "repo" in prov:
            c["source"] = {"repository": f"https://github.com/{prov['repo']}", "ref": prov["git_ref"],
                           "commit": prov["commit"], "path": prov["path"]}
        else:
            c["source"] = {"local_file": prov["path"]}
        c["sha1"] = prov["sha1"]
        if prov["patched"]:
            c["patched"] = True
            c["original_file"] = f"cards/{sample.name}/original/{info['cards'][role]}"
            c["original_sha1"] = prov["original_sha1"]
        cards[role] = c
    entry = {
        "production": info["production"],
        "production_config": config_file,
        "workflow": {"name": wf.name, "description": wf.description, "steps": list(wf.steps)},
        "simulation": {"type": sim.name, "description": sim.description,
                       "steps": sim.steps(sample.simulation, wf.gen_kind),
                       # settings that are not cards (the cards are listed under 'cards')
                       "settings": {k: v for k, v in sample.simulation.items() if k not in sim.card_keys}},
        "events": {"n_events": sample.n_events, "events_per_job": sample.events_per_job,
                   "n_chunks": sample.n_chunks},
        "seeds": {"seed_offset": sample.seed_offset,
                  "chunk_seed": f"seed_offset * 100000 + chunk + 1 = {sample.chunk_seed(0)}.."
                                f"{sample.chunk_seed(sample.n_chunks - 1)} (generators and simulation)",
                  **({"integration_seed": sample.integration_seed} if info["needs_integration"] else {}),
                  **({"same_events_as": sample.same_events_as} if sample.same_events_as else {})},
        "whizard_integration": ("once per sample, grids reused by all jobs" if info["needs_integration"]
                                else ("in every job" if "whizard" in texts else None)),
        "cards": cards,
        "per_job_settings": per_job_settings(sample, texts),
        "keep": sample.keep,
        "outputs": f"{sample.name}/{sample.name}_<chunk>.root"
                   + (f" (+ extra/ for {', '.join(sample.keep)})" if sample.keep else ""),
        "key4hep_release": info["key4hep_release"],
        "code_version": info["code_version"],
    }
    if wf.name == "whizard_pythia8":
        entry["fix_lhe"] = {"min_photon_energy_GeV": lhe.MIN_PHOTON_ENERGY}
    entry["fingerprint"] = fingerprint(entry)
    return {k: v for k, v in entry.items() if v is not None}


def _read_existing(meta_dir):
    """Current metadata.yaml of an output directory as a dict ({} if there is none).
    EOS is read via xrootd, because the FUSE mount can lag behind recent writes."""
    path = f"{meta_dir}/{FILENAME}"
    url = xrootd_url(path)
    if url:
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp) / FILENAME
            proc = subprocess.run(["xrdcp", "--silent", url, str(local)], capture_output=True, text=True)
            if proc.returncode != 0:
                if "No such file" in proc.stderr or "not found" in proc.stderr.lower():
                    return {}
                raise ConfigError(f"cannot read {url}: {proc.stderr.strip()}")
            return yaml.safe_load(local.read_text()) or {}
    if Path(path).is_file():
        return yaml.safe_load(Path(path).read_text()) or {}
    return {}


def write(*, production, sample_dirs, chunks, output, mode, submit_dir=None, overwrite=False):
    """Write (or update) the metadata of the given samples in <output>/metadata.

    sample_dirs: {sample name: prepared sample directory}; chunks: {sample name: [chunks]};
    mode: 'local run' or 'condor submission'. Raises ConfigError if a sample already in the
    output was made with other settings (fingerprint), unless overwrite.
    """
    meta_dir = f"{str(output).rstrip('/')}/{DIRNAME}"
    use_xrootd = str(output).startswith("root://")
    existing = _read_existing(meta_dir)
    old_samples = existing.get("samples", {})

    config_bytes = Path(production.source).read_bytes()
    config_file = f"production_{hashlib.sha1(config_bytes).hexdigest()[:8]}.yaml"

    entries, conflicts = {}, []
    for name, sample_dir in sample_dirs.items():
        info, sample, texts = jobs.load_sample_dir(sample_dir)
        entry = sample_entry(info=info, sample=sample, texts=texts, config_file=config_file)
        old = old_samples.get(name)
        if old and old.get("fingerprint") != entry["fingerprint"] and not overwrite:
            changed = [k for k in ("cards", "seeds", "events", "workflow", "per_job_settings")
                       if old.get(k) != entry.get(k)]
            conflicts.append(f"  {name}: differs in {', '.join(changed) or 'settings'}")
        entry["first_written"] = (old or {}).get("first_written", time.strftime("%Y-%m-%d %H:%M:%S"))
        entries[name] = (entry, sample_dir, info)
    if conflicts:
        raise ConfigError(
            f"{output} already contains samples made with other settings (cards, seeds, events per job, "
            "...). Their outputs would mix:\n" + "\n".join(conflicts) +
            f"\nSee {meta_dir}/{FILENAME}. Use another output directory, or --overwrite-metadata if "
            "you are sure (e.g. after deleting the old outputs).")

    runs = existing.get("runs", [])
    runs.append({
        "date": time.strftime("%Y-%m-%d %H:%M:%S"),
        "mode": mode,
        "user": getpass.getuser(),
        "host": platform.node(),
        "command": " ".join([Path(sys.argv[0]).name] + sys.argv[1:]),
        "production_config": f"{config_file} (from {Path(production.source).resolve()})",
        "code_version": jobs.git_version(),
        "key4hep": os.environ.get("KEY4HEP_STACK") if mode == "local run" else production.key4hep_release,
        "submission_dir": str(submit_dir) if submit_dir else None,
        "samples": {name: ranges(cs) for name, cs in chunks.items()},
    })
    content = {"samples": {**old_samples, **{n: e for n, (e, _, _) in entries.items()}}, "runs": runs}

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (tmp / config_file).write_bytes(config_bytes)
        stage_out(src=tmp / config_file, dest_dir=meta_dir, use_xrootd=use_xrootd)
        for name, (entry, sample_dir, info) in entries.items():
            for f in sorted((Path(sample_dir) / "cards").rglob("*")):
                if f.is_file():
                    rel = f.parent.relative_to(Path(sample_dir) / "cards")   # '.' or 'original'
                    dest = f"{meta_dir}/cards/{name}" + ("" if str(rel) == "." else f"/{rel}")
                    stage_out(src=f, dest_dir=dest, use_xrootd=use_xrootd)
        (tmp / FILENAME).write_text(HEADER + yaml.safe_dump(content, sort_keys=False, width=110))
        stage_out(src=tmp / FILENAME, dest_dir=meta_dir, use_xrootd=use_xrootd)
    print(f"metadata: {meta_dir}/{FILENAME}")
    return meta_dir
