"""
Workflow definition for 'whizard_pythia8': Whizard for the hard process, Pythia8 for the rest.
"""

from .base import Workflow, GenOutput
from .. import cards as cardlib
from ..tools import whizard, lhe


class WhizardPythia8(Workflow):
    """
    Whizard writes LHE, which is rewritten by tools/lhe.py so that Pythia8 keeps its kinematics.
    The Pythia8 card must be set up to read LHE (Beams:frameType = 4); Beams:LHEF is set per job.
    Whizard's own Pythia8 interface is not used: it removed the beam energy spread and was ~3x slower.
    """
    name = "whizard_pythia8"
    description = "Whizard for the hard process, ISR and beam spread (LHE); Pythia8 for shower, hadronization, decays"
    card_roles = ("whizard", "pythia8")
    keepable = ("lhe",)
    gen_kind = "pythia8"
    steps = ("Whizard integration: once per sample, grids reused by all jobs (if the card has 'integrate')",
             "Whizard: hard process, ISR, beam spread -> LHE",
             "fix_lhe (jftprod/tools/lhe.py): beams rewritten as collinear e+e- balancing all outgoing particles "
             "(ISR photons included), photons below 1 keV and Whizard's <weights> dropped",
             "Pythia8 card reading the fixed LHE (run by the simulation step): shower, hadronization, decays")

    def needs_integration(self, cards):
        """Integrate once per sample if the card has an explicit 'integrate'."""
        return cardlib.whizard_has_integrate(cards["whizard"])

    def integrate(self, *, cards, sample, workdir, tarball):
        """Integrate once per sample (Whizard), packing the grids into tarball."""
        return whizard.integrate(card_text=cards["whizard"], integration_seed=sample.integration_seed, workdir=workdir,
                                 tarball=tarball)

    def job_cards(self, *, cards, sample, seed, n_events, keep, workdir="<work dir>"):
        """Make the final cards for this job."""
        return {
            "whizard": whizard.job_card(
                            card_text=cards["whizard"],
                            integration_seed=sample.integration_seed,
                            n_events=n_events, 
                            event_seed=seed,
                            formats=["lhef"]),
            "pythia8": cardlib.pythia8_settings(
                            cards["pythia8"], {
                                "Beams:frameType": 4,
                                "Beams:LHEF": f"{workdir}/events.lhe",
                                "Main:numberOfEvents": n_events,
                                "Random:setSeed": "on",
                                "Random:seed": seed})}

    def generate(self, *, cards, sample, chunk, n_events, workdir, keep, integration=None):
        """
        Run Whizard to LHE, make the LHE readable for Pythia8, and write a Pythia8 card that reads it.
        """
        workdir = workdir.resolve()
        job = self.job_cards(cards=cards, sample=sample, seed=sample.chunk_seed(chunk), n_events=n_events, keep=keep,
                             workdir=workdir)
        out = whizard.generate(card=job["whizard"], workdir=workdir / "whizard", formats=["lhef"],
                               integration=integration)
        fixed = workdir / "events.lhe"
        n = lhe.fix_lhe(out["lhef"], fixed)
        print(f"fix_lhe: {n} events -> {fixed}", flush=True)
        out["lhef"].unlink()   # not needed anymore, and can be large
        path = workdir / "pythia8.cmd"
        path.write_text(job["pythia8"])
        return GenOutput(self.gen_kind, path, intermediates={"lhe": fixed})
