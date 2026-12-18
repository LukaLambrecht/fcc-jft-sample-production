"""
Workflow definition for 'pythia8': everything with Pythia8."""

from .base import Workflow, GenOutput
from .. import cards as cardlib


class Pythia8(Workflow):
    """
    Pure Pythia8: the card only gets the number of events and the seed;
    Pythia8 is run by the simulation step (inside Delphes, or standalone for full simulation).
    """
    name = "pythia8"
    description = "Pythia8 for the hard process, shower, hadronization and decays"
    card_roles = ("pythia8",)
    keepable = ()
    gen_kind = "pythia8"
    steps = ("Pythia8 card (run by the simulation step): hard process, ISR, beam spread, shower, "
             "hadronization, decays",)

    def job_cards(self, *, cards, sample, seed, n_events, keep, workdir="<work dir>"):
        """Make the final Pythia8 card with the number of events and the seed of the job."""
        return {"pythia8": cardlib.pythia8_settings(
                            cards["pythia8"], {
                                "Main:numberOfEvents": n_events,
                                "Random:setSeed": "on",
                                "Random:seed": seed})}

    def generate(self, *, cards, sample, chunk, n_events, workdir, keep, integration=None):
        """Write the Pythia8 card of this job; the simulation step runs it."""
        job = self.job_cards(cards=cards, sample=sample, seed=sample.chunk_seed(chunk), n_events=n_events, keep=keep,
                             workdir=workdir)
        path = workdir / "pythia8.cmd"
        path.write_text(job["pythia8"])
        return GenOutput(self.gen_kind, path)
