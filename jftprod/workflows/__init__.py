"""Registry of generation workflows. Add new workflows here.

MAINTENANCE: workflow names, their card roles and what they can keep are documented in
docs/production-config.md (and docs/tutorial.md); update those when adding or changing a workflow.
"""
from .pythia8 import Pythia8
from .whizard_pythia6 import WhizardPythia6
from .whizard_pythia8 import WhizardPythia8

WORKFLOWS = {w.name: w for w in (Pythia8, WhizardPythia6, WhizardPythia8)}


def get(name):
    """Return an instance of the workflow with this name."""
    try:
        return WORKFLOWS[name]()
    except KeyError:
        raise KeyError(f"unknown workflow '{name}'; available: {', '.join(WORKFLOWS)}") from None
