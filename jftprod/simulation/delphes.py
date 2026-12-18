"""
Simulation type 'delphes': Delphes fast simulation, with any Delphes card (default: IDEA).
"""
from .base import Simulation, SimOutput
from .. import cards as cardlib
from ..tools import delphes


class Delphes(Simulation):
    """
    Delphes with EDM4HEP output (k4SimDelphes executables).
    Pythia8 cards are run inside Delphes (DelphesPythia8_EDM4HEP), STDHEP files are read directly.
    """
    name = "delphes"
    description = "Delphes fast simulation"
    defaults = {"card": "fccconfig@pre_summer2026:FCCee/Delphes/card_IDEA.tcl",
                "output_config": "fccconfig@pre_summer2026:FCCee/Delphes/edm4hep_IDEA.tcl"}
    card_keys = {"card": "delphes_card", "output_config": "delphes_output_config"}
    reads = ("pythia8", "stdhep")
    EXECUTABLES = {"pythia8": "DelphesPythia8_EDM4HEP", "stdhep": "DelphesSTDHEP_EDM4HEP"}

    def steps(self, settings, gen_kind):
        """Delphes, with Pythia8 inside for Pythia8 cards."""
        if gen_kind == "pythia8":
            return ["Pythia8 inside Delphes (DelphesPythia8_EDM4HEP): runs the Pythia8 card; "
                    "Delphes -> EDM4HEP"]
        return ["Delphes (DelphesSTDHEP_EDM4HEP) -> EDM4HEP"]

    def job_cards(self, *, texts, seed, n_events, first_event):
        """The Delphes cards of one job: the detector card gets the job's random seed."""
        return {"delphes_card": cardlib.delphes_seed(texts["delphes_card"], seed),
                "delphes_output_config": texts["delphes_output_config"]}

    def run(self, *, gen, texts, sample, chunk, workdir, output_name, keep):
        """Run the Delphes executable matching the generator output."""
        job = self.job_cards(texts=texts, seed=sample.chunk_seed(chunk), n_events=None, first_event=None)
        card = workdir / "delphes_card.tcl"
        card.write_text(job["delphes_card"])
        output_config = workdir / "delphes_output_config.tcl"
        output_config.write_text(job["delphes_output_config"])
        if gen.kind == "pythia8":
            out = delphes.from_pythia8(delphes_card=card, output_config=output_config, pythia_card=gen.path,
                                       output=output_name, workdir=workdir)
        else:
            out = delphes.from_stdhep(delphes_card=card, output_config=output_config, stdhep=gen.path,
                                      output=output_name, workdir=workdir)
        return SimOutput(out)
