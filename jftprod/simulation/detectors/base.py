"""
Detector base class for the full simulation.

The full simulation itself (ddsim + Geant4) works for any DD4hep detector; what is specific to a
detector is its default geometry and ddsim steering file, and above all its reconstruction.

To add a detector: subclass Detector in a new module in this directory, and register it in
detectors/__init__.py.
"""


class Detector:
    """Base class of the detectors of the full simulation."""
    name = None
    description = ""
    defaults = {}      # default 'geometry', 'steering' and 'reconstruction' of the simulation settings

    def check(self, settings):
        """Check the simulation settings for this detector. Returns a list of problems."""
        return []

    def reconstruction_steps(self, settings):
        """What the reconstruction does, in words (recorded in the output metadata)."""
        raise NotImplementedError

    def reconstruct(self, *, sim_file, settings, geometry, n_events, workdir, output):
        """Reconstruct the n_events simulated events of sim_file into the EDM4HEP file output (in workdir)."""
        raise NotImplementedError
