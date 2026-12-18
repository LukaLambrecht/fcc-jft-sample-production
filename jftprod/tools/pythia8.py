"""Pythia8 run standalone, writing HepMC3 (for simulations that cannot run Pythia8 themselves)."""
from pathlib import Path

from .common import run, require_file


def to_hepmc(*, card, output, workdir):
    """
    Run a Pythia8 card with pythiaRunner (k4GeneratorsConfig) and write the events as HepMC3.
    The card is used as it is, plus the two settings that make pythiaRunner write HepMC3.
    Returns the HepMC3 file.
    """
    workdir = Path(workdir)
    runner_card = workdir / "pythia8_hepmc.cmd"
    runner_card.write_text(Path(card).read_text().rstrip("\n")
                           + f"\n\n! ---- HepMC3 output (pythiaRunner) ----\n"
                             f"Main:writeHepMC = on\nMain:HepMCFile = {output}\n")
    run(cmd=["pythiaRunner", "-f", runner_card.name], cwd=workdir, log="pythia8.log")
    return require_file(workdir / output, "HepMC3 output of Pythia8")
