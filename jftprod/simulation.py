"""Simulation step: generator output -> EDM4HEP.

Only Delphes for now. Full simulation (ddsim + reconstruction) would be added here as another
simulation 'type', fed by hepmc/edm4hep generator-level output of the workflows.
"""
from . import cards as cardlib
from .tools import delphes
from .tools.common import StepError


EXECUTABLES = {"pythia8": "DelphesPythia8_EDM4HEP", "stdhep": "DelphesSTDHEP_EDM4HEP"}   # by generator output


def job_cards(texts, seed):
    """The Delphes cards of one job: the detector card with the job's random seed (pure function,
    also used for the output metadata)."""
    return {"delphes_card": cardlib.delphes_seed(texts["delphes_card"], seed),
            "delphes_output_config": texts["delphes_output_config"]}


def run(gen, texts, sample, chunk, workdir, output_name):
    """Run the simulation of one job: set the per-job Delphes seed, then run the Delphes executable
    matching the generator output. Returns the EDM4HEP file.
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
        return delphes.from_pythia8(card, output_config, gen.path, output_name, workdir)
    if gen.kind == "stdhep":
        return delphes.from_stdhep(card, output_config, gen.path, output_name, workdir)
    raise StepError(f"Delphes cannot read generator output of kind {gen.kind}")
