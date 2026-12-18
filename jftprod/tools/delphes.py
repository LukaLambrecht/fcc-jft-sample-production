"""Delphes fast simulation with EDM4HEP output (k4SimDelphes executables)."""
from pathlib import Path

from .common import run, require_file


def from_pythia8(*, delphes_card, output_config, pythia_card, output, workdir):
    """Run Pythia8 (card) and Delphes in one go. Pythia8 can read LHE input via Beams:LHEF in its card."""
    run(cmd=["DelphesPythia8_EDM4HEP", delphes_card, output_config, pythia_card, output], cwd=workdir,
        log="delphes.log")
    return require_file(Path(workdir) / output, "EDM4HEP output")


def from_stdhep(*, delphes_card, output_config, stdhep, output, workdir):
    """Run Delphes on a STDHEP file (e.g. from Whizard + Pythia6)."""
    run(cmd=["DelphesSTDHEP_EDM4HEP", delphes_card, output_config, output, stdhep], cwd=workdir, log="delphes.log")
    return require_file(Path(workdir) / output, "EDM4HEP output")
