"""
Simulation type 'fullsim': Geant4 full simulation with ddsim, followed by the reconstruction of the
detector (see detectors/).
"""
from .base import Simulation, SimOutput
from . import detectors
from ..tools import ddsim, pythia8
from ..tools.common import expand_path

STEERING_BLOCK = """
# ---- set by fcc-jft-sample-production ----
SIM.numberOfEvents = {n_events}
SIM.random.seed = {seed}
SIM.meta.eventNumberOffset = {first_event}
# Whizard lists some neutrinos twice, the first copy having the second as 'daughter', which ddsim
# refuses. Neutrinos do not interact, so they are not passed to Geant4 (they stay in MCParticles).
SIM.physics.rejectPDGs = set(SIM.physics.rejectPDGs) | {{12, 14, 16}}
"""


class FullSim(Simulation):
    """
    Full simulation: Pythia8 cards are first run standalone (HepMC3), STDHEP files are read
    directly; ddsim simulates the detector, then the detector's reconstruction runs.
    """
    name = "fullsim"
    description = "Geant4 full simulation (ddsim) and reconstruction"
    defaults = {"detector": None, "geometry": None, "steering": None, "reconstruction": None,
                "reconstruction_args": []}
    card_keys = {"steering": "ddsim_steering"}
    reads = ("pythia8", "stdhep")

    def complete(self, settings):
        """Fill in the defaults, including those of the detector (geometry, steering, reconstruction)."""
        settings = super().complete(settings)
        if settings["detector"] in detectors.DETECTORS:
            for key, value in detectors.get(settings["detector"]).defaults.items():
                if settings.get(key) is None:
                    settings[key] = value
        return settings

    def check(self, settings):
        """The detector must be known, and its own checks must pass."""
        if settings["detector"] not in detectors.DETECTORS:
            return [f"'detector' must be one of {sorted(detectors.DETECTORS)} (got {settings['detector']!r})"]
        args = settings["reconstruction_args"]
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            return ["'reconstruction_args' must be a list of strings, e.g. ['--cms', '240']"]
        return detectors.get(settings["detector"]).check(settings)

    def check_files(self, settings):
        """The geometry and the reconstruction directory are used in place."""
        expand_path(settings["geometry"], "detector geometry")
        expand_path(settings["reconstruction"], "reconstruction directory")

    def keepable(self, gen_kind):
        """The ddsim output ('sim'), and the HepMC3 file of Pythia8 ('hepmc') if Pythia8 is run here."""
        return ("hepmc", "sim") if gen_kind == "pythia8" else ("sim",)

    def steps(self, settings, gen_kind):
        """Pythia8 (if needed), ddsim, reconstruction."""
        steps = []
        if gen_kind == "pythia8":
            steps.append("Pythia8 standalone (pythiaRunner): runs the Pythia8 card -> HepMC3")
        steps.append(f"ddsim (Geant4): detector {settings['detector']}, geometry {settings['geometry']} "
                     f"-> simulated hits (EDM4HEP)")
        return steps + detectors.get(settings["detector"]).reconstruction_steps(settings)

    def job_cards(self, *, texts, seed, n_events, first_event):
        """The ddsim steering file of one job: events, seed and event numbers of the job."""
        block = STEERING_BLOCK.format(n_events=n_events, seed=seed, first_event=first_event)
        return {"ddsim_steering": texts["ddsim_steering"].rstrip("\n") + "\n" + block}

    def run(self, *, gen, texts, sample, chunk, workdir, output_name, keep):
        """Run Pythia8 if needed, then ddsim, then the reconstruction."""
        settings = sample.simulation
        n_events = sample.chunk_events(chunk)
        job = self.job_cards(texts=texts, seed=sample.chunk_seed(chunk), n_events=n_events,
                             first_event=chunk * sample.events_per_job)
        steering = workdir / "ddsim_steering.py"
        steering.write_text(job["ddsim_steering"])
        intermediates = {}
        events = gen.path
        if gen.kind == "pythia8":
            events = intermediates["hepmc"] = pythia8.to_hepmc(card=gen.path, output="events.hepmc3",
                                                               workdir=workdir)
        geometry = expand_path(settings["geometry"], "detector geometry")
        sim = intermediates["sim"] = ddsim.simulate(steering=steering, geometry=geometry, input_file=events,
                                                    output="events.sim.edm4hep.root", workdir=workdir)
        out = detectors.get(settings["detector"]).reconstruct(sim_file=sim, settings=settings, geometry=geometry,
                                                              n_events=n_events, workdir=workdir,
                                                              output=output_name)
        return SimOutput(out, intermediates)
