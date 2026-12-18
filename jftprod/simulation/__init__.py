"""Registry of simulation types. Add new simulation types here.

MAINTENANCE: simulation types and their settings are documented in docs/production-config.md
(and docs/tutorial.md); update those when adding or changing a simulation type.
"""
from .delphes import Delphes
from .fullsim import FullSim

SIMULATIONS = {s.name: s for s in (Delphes, FullSim)}


def get(name):
    """Return an instance of the simulation type with this name."""
    try:
        return SIMULATIONS[name]()
    except KeyError:
        raise KeyError(f"unknown simulation type '{name}'; available: {', '.join(SIMULATIONS)}") from None
