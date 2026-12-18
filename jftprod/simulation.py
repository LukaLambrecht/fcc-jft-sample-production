"""
Simulation step: generator output -> EDM4HEP.

Only Delphes for now. Full simulation (ddsim + reconstruction) would be added here as another
simulation 'type', fed by hepmc/edm4hep generator-level output of the workflows.
"""

from . import cards as cardlib
from .tools import delphes
from .tools.common import StepError


EXECUTABLES = {"pythia8": "DelphesPythia8_EDM4HEP", "stdhep": "DelphesSTDHEP_EDM4HEP"}


def job_cards(texts, seed):
    """
    Make the Delphes cards of one job.
    The detector card is modified with the job's random seed.
    """
    return {"delphes_card": cardlib.delphes_seed(texts["delphes_card"], seed),
            "delphes_output_config": texts["delphes_output_config"]}


def run(*, gen, texts, sample, chunk, workdir, output_name):
    """
    Run the simulation of one job.
    Set the per-job Delphes seed, then run the Delphes executable on the generator output.
    Returns the EDM4HEP file.
    """
    sim = sample.simulation["type"]
    if sim != "delphes":
        raise StepError(f"simulation type {sim} not supported (yet)")
    job = job_cards(texts, sample.chunk_seed(chunk))
    card = workdir / "delphes_card.tcl"
    card.write_text(job["delphes_card"])
    output_config = workdir / "delphes_output_config.tcl"
    output_config.write_text(job["delphes_output_config"])
    if gen.kind == "pythia8":
        return delphes.from_pythia8(delphes_card=card, output_config=output_config, pythia_card=gen.path,
                                    output=output_name, workdir=workdir)
    if gen.kind == "stdhep":
        return delphes.from_stdhep(delphes_card=card, output_config=output_config, stdhep=gen.path,
                                   output=output_name, workdir=workdir)
    raise StepError(f"Delphes cannot read generator output of kind {gen.kind}")
