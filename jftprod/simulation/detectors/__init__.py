"""Registry of the detectors of the full simulation. Add new detectors here.

MAINTENANCE: detector names and their defaults are documented in docs/production-config.md
(and docs/tutorial.md); update those when adding or changing a detector.
"""
from .cld import CLD

DETECTORS = {d.name: d for d in (CLD,)}


def get(name):
    """Return an instance of the detector with this name."""
    try:
        return DETECTORS[name]()
    except KeyError:
        raise KeyError(f"unknown detector '{name}'; available: {', '.join(DETECTORS)}") from None
