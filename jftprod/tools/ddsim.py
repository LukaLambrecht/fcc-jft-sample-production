"""Geant4 full simulation of any DD4hep detector with ddsim (EDM4HEP output)."""
from pathlib import Path

from .common import run, require_file


def simulate(*, steering, geometry, input_file, output, workdir):
    """
    Run ddsim with a steering file on a generator file (STDHEP, HepMC, ...), for the detector
    described by the geometry (compact XML file). The number of events and the seeds are taken
    from the steering file. Returns the EDM4HEP file with the simulated hits.
    """
    run(cmd=["ddsim", "--steeringFile", steering, "--compactFile", geometry, "--inputFiles", input_file,
             "--outputFile", output], cwd=workdir, log="ddsim.log")
    return require_file(Path(workdir) / output, "ddsim output")
