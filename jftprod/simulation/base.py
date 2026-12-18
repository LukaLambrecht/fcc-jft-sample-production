"""
Simulation base class.

The simulation step turns the generator output of a workflow (a GenOutput, see
workflows/base.py) into the final EDM4HEP file of a job. GenOutput kinds:

    "pythia8": a ready-to-run Pythia8 card; the simulation runs Pythia8 (Delphes runs it inside,
               full simulation runs it standalone to HepMC first)
    "stdhep":  a STDHEP event file

To add a simulation type: subclass Simulation in a new module in this directory, and register it
in simulation/__init__.py.
"""
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class SimOutput:
    """What the simulation produced for one job: the final EDM4HEP file, and intermediate files that
    can be kept.
    """
    path: Path
    intermediates: dict = field(default_factory=dict)   # keep-name -> file, for the 'keep' option


class Simulation:
    """
    Base class of the simulation types: their settings in the production config, which cards
    they need, what can be kept, and how to run one job.
    """
    name = None
    description = ""
    defaults = {}              # all accepted settings ('type' excluded) with their defaults
    card_keys = {}             # settings that are card references: setting -> card role
    reads = ()                 # GenOutput kinds this simulation can read

    def complete(self, settings):
        """The settings of a sample with the defaults filled in."""
        return {**self.defaults, **settings}

    def check(self, settings):
        """
        Check the settings (defaults already applied).
        Returns a list of problems (empty if all is fine).
        """
        return []

    def check_files(self, settings):
        """
        Check that files the simulation uses in place (not as cards) exist; raise StepError if not.
        Run when preparing a sample, so that a batch submission fails early instead of in every job.
        """

    def keepable(self, gen_kind):
        """Intermediate outputs of this simulation that can be kept, for a given GenOutput kind."""
        return ()

    def steps(self, settings, gen_kind):
        """What the simulation does in a job, in words (recorded in the output metadata)."""
        raise NotImplementedError

    def job_cards(self, *, texts, seed, n_events, first_event):
        """
        The simulation cards of one job, as role -> text: the sample's cards with the per-job
        settings. Pure function, also used to record these settings in the output metadata, so
        run() must build its cards with it.
        """
        raise NotImplementedError

    def run(self, *, gen, texts, sample, chunk, workdir, output_name, keep):
        """Simulate (and reconstruct) one job. Returns a SimOutput."""
        raise NotImplementedError
