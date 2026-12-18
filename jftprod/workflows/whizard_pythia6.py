"""
Workflow definition for 'whizard_pythia6': Whizard with Pythia6 inside
(as in the central FCC 'wzp6' samples).
"""

from .base import Workflow, GenOutput
from .. import cards as cardlib
from ..tools import whizard


class WhizardPythia6(Workflow):
    """
    Whizard with its internal Pythia6 shower and hadronization,
    writing STDHEP output for Delphes.
    """
    name = "whizard_pythia6"
    description = "Whizard for the hard process, ISR and beam spread; Pythia6 (inside Whizard) for the rest"
    card_roles = ("whizard",)
    keepable = ("stdhep", "hepmc")
    gen_kind = "stdhep"
    steps = ("Whizard integration: once per sample, grids reused by all jobs (if the card has 'integrate')",
             "Whizard with Pythia6 inside: hard process, ISR, beam spread, shower, hadronization, decays -> STDHEP",
             "Delphes (DelphesSTDHEP_EDM4HEP) -> EDM4HEP")

    def needs_integration(self, cards):
        """Integrate once per sample if the card has an explicit 'integrate'."""
        return cardlib.whizard_has_integrate(cards["whizard"])

    def integrate(self, *, cards, sample, workdir, tarball):
        """Integrate once per sample (Whizard), packing the grids into tarball."""
        return whizard.integrate(card_text=cards["whizard"], integration_seed=sample.integration_seed, workdir=workdir,
                                 tarball=tarball)

    @staticmethod
    def formats(keep):
        """Whizard output formats: STDHEP for Delphes, plus HepMC if it is kept."""
        return ["stdhep"] + (["hepmc"] if "hepmc" in keep else [])

    def job_cards(self, *, cards, sample, seed, n_events, keep, workdir="<work dir>"):
        """Make the final cards with events, seed, output name and formats of the job."""
        return {"whizard": whizard.job_card(
                    card_text=cards["whizard"],
                    integration_seed=sample.integration_seed,
                    n_events=n_events,
                    event_seed=seed,
                    formats=self.formats(keep))}

    def generate(self, *, cards, sample, chunk, n_events, workdir, keep, integration=None):
        """Run Whizard for this job (reusing the integration grids) and return its STDHEP file."""
        job = self.job_cards(cards=cards, sample=sample, seed=sample.chunk_seed(chunk), n_events=n_events, keep=keep,
                             workdir=workdir)
        out = whizard.generate(card=job["whizard"], workdir=workdir / "whizard", formats=self.formats(keep),
                               integration=integration)
        return GenOutput(self.gen_kind, out["stdhep"], intermediates=out)
