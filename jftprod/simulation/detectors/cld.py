"""
Detector 'CLD': ddsim steering and reconstruction from CLDConfig (part of key4hep).
"""
import shutil
from pathlib import Path

from .base import Detector
from ...tools.common import run, require_file, expand_path

# Options of CLDReconstruction.py that the code sets itself
_RESERVED_ARGS = ("--inputFiles", "--outputBasename", "--compactFile", "-n", "--num-events")


class CLD(Detector):
    """
    CLD: silicon tracking, high-granularity calorimeters, reconstruction with CLDConfig
    (conformal tracking, Pandora particle flow, LCFIPlus vertexing and optionally jets).
    """
    name = "CLD"
    description = "CLD, reconstructed with CLDConfig (tracking, Pandora particle flow, vertexing)"
    defaults = {"geometry": "$K4GEO/FCCee/CLD/compact/CLD_o2_v07/CLD_o2_v07.xml",
                "steering": "$CLDCONFIG/share/CLDConfig/cld_steer.py",
                "reconstruction": "$CLDCONFIG/share/CLDConfig"}
    SCRIPT = "CLDReconstruction.py"

    def check(self, settings):
        """The reconstruction needs the collision energy (--cms), for the beam spot size in vertexing."""
        args = settings["reconstruction_args"]
        problems = []
        if "--cms" not in args:
            problems.append("CLD reconstruction needs the collision energy: add e.g. ['--cms', '240'] "
                            "to 'reconstruction_args' (allowed: 91, 160, 240, 365)")
        reserved = [a for a in args if a.split("=")[0] in _RESERVED_ARGS]
        if reserved:
            problems.append(f"'reconstruction_args' must not set {reserved}: these are set by the code")
        return problems

    def reconstruction_steps(self, settings):
        """CLDReconstruction.py with the given arguments."""
        return [f"reconstruction: k4run {self.SCRIPT} {' '.join(settings['reconstruction_args'])} "
                f"(CLDConfig from {settings['reconstruction']}) -> EDM4HEP"]

    def reconstruct(self, *, sim_file, settings, geometry, n_events, workdir, output):
        """
        Run CLDReconstruction.py on the simulated events, in a copy of the CLDConfig directory
        (the script finds its other files relative to the current directory). The number of
        events must be given: the script's own default is 3.
        """
        recodir = Path(workdir) / "reconstruction"
        shutil.copytree(expand_path(settings["reconstruction"], "CLD reconstruction directory"), recodir)
        run(cmd=["k4run", self.SCRIPT, "-n", n_events, "--inputFiles", sim_file, "--outputBasename", "reco",
                 "--compactFile", geometry, *settings["reconstruction_args"]],
            cwd=recodir, log="reconstruction.log")
        result = require_file(recodir / "reco_REC.edm4hep.root", "reconstruction output")
        return Path(shutil.move(result, Path(workdir) / output))
