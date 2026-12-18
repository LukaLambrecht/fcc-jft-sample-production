"""Whizard: integration (once per sample) and event generation (per job)."""
import hashlib
import tarfile
from pathlib import Path

from .. import cards as cardlib
from .common import run, require_file, StepError

# Files from an integration run that a later event-generation run must not see.
_NOT_PACKED = (".log", ".sin", ".lhe", ".stdhep", ".hepmc", ".evx", ".tar.gz")


def integration_key(card_text, integration_seed):
    """Identifies an integration: the integration-only card. Used to name (and reuse) grid tarballs."""
    text = cardlib.whizard_card(text=card_text, integration_seed=integration_seed)
    return hashlib.sha1(text.encode()).hexdigest()[:12]


def integrate(*, card_text, integration_seed, workdir, tarball):
    """Run the integration only, and pack everything Whizard needs to reuse it into tarball."""
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "integrate.sin").write_text(cardlib.whizard_card(text=card_text, integration_seed=integration_seed))
    run(cmd=["whizard", "integrate.sin"], cwd=workdir, log="integrate.stdout.log")
    tmp = Path(str(tarball) + ".part")
    with tarfile.open(tmp, "w:gz") as tar:
        for p in sorted(workdir.iterdir()):
            if not p.name.endswith(_NOT_PACKED):
                tar.add(p, arcname=p.name)
    tmp.rename(tarball)
    return tarball


SAMPLE_NAME = "events"   # Whizard's $sample: output files are events.<extension>


def job_card(*, card_text, integration_seed, n_events, event_seed, formats):
    """The Whizard card of one job: the sample's card with events, seed, output name and formats set."""
    return cardlib.whizard_card(text=card_text, integration_seed=integration_seed, n_events=n_events,
                                event_seed=event_seed, sample=SAMPLE_NAME, formats=formats)


def generate(*, card, workdir, formats, integration=None):
    """Run a job card (see job_card) in workdir. Returns {format: path}.
    integration: tarball from integrate() to unpack first, or None.
    """
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    if integration:
        with tarfile.open(integration) as tar:
            tar.extractall(workdir, filter="data")
    (workdir / "generate.sin").write_text(card)
    log = run(cmd=["whizard", "generate.sin"], cwd=workdir, log="generate.stdout.log")
    if integration and "using grids and results from file" not in log.read_text(errors="replace"):
        # not fatal, but means the grids were not reused (and every job integrates again)
        print("WARNING: Whizard integrated again despite the provided integration grids", flush=True)
    ext = {"lhef": "lhe", "stdhep": "stdhep", "hepmc": "hepmc"}
    out = {}
    for fmt in formats:
        if fmt not in ext:
            raise StepError(f"unsupported Whizard output format {fmt}")
        out[fmt] = require_file(workdir / f"{SAMPLE_NAME}.{ext[fmt]}", f"Whizard {fmt} output")
    return out
