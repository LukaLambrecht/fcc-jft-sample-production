"""Workflow base class.

A workflow is the generator part of the chain. Its generate() returns a GenOutput, which the
simulation step (jftprod/simulation/) turns into EDM4HEP:

    kind "pythia8": a ready-to-run Pythia8 card; the simulation runs it (Delphes runs Pythia8
                    inside, the full simulation runs it standalone first)
    kind "stdhep":  a STDHEP event file

To add a workflow: subclass Workflow in a new module in this directory, and register it in
workflows/__init__.py.
"""
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class GenOutput:
    """What a workflow produced for one job: what the simulation should read (kind, path), and
    intermediate files that can be kept.
    """
    kind: str
    path: Path
    intermediates: dict = field(default_factory=dict)   # keep-name -> file, for the 'keep' option


class Workflow:
    """Base class of the generator workflows: which cards they need, what can be kept, and how to
    generate one job.
    """
    name = None
    description = ""
    card_roles = ()            # required generator cards, e.g. ("whizard", "pythia8")
    keepable = ()              # intermediate outputs that can be kept, e.g. ("lhe",)
    steps = ()                 # what a job does, in words (recorded in the output metadata)
    gen_kind = None            # kind of the GenOutput, i.e. what the simulation reads ("pythia8" or "stdhep")

    def needs_integration(self, cards):
        """cards: role -> card text. True if a separate (shared) integration step should run first."""
        return False

    def integrate(self, *, cards, sample, workdir, tarball):
        """Run the shared integration once, packing what the jobs need into tarball (only if
        needs_integration).
        """
        raise NotImplementedError

    def job_cards(self, *, cards, sample, seed, n_events, keep, workdir="<work dir>"):
        """The cards of one job, as role -> text: the sample's cards with the per-job settings
        (events, seeds, file names). Pure function, also used to record these settings in the
        output metadata, so generate() must build its cards with it.
        """
        raise NotImplementedError

    def generate(self, *, cards, sample, chunk, n_events, workdir, keep, integration=None):
        """Produce events for one job. cards: role -> card text. Returns a GenOutput."""
        raise NotImplementedError
