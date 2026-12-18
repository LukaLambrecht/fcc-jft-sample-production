#!/usr/bin/env python3

"""
Check that two EDM4HEP files contain the same generated events, event by event.

Made for samples with 'same_events_as' (see docs/production-config.md): chunk c of the one
sample should have the same generated events as chunk c of the other, whatever their simulation.
Run after sourcing setup.sh.

Usage:
    python3 validation/compare_events.py <sampleA>/<sampleA>_0.root <sampleB>/<sampleB>_0.root

Compared per event: the PDG IDs and the momenta (py, pz) of the generator final-state particles
(generatorStatus 1), each particle matched to the closest one with the same PDG ID (the order of
the particles can differ between files). px and E are not compared: the full simulation (ddsim)
boosts the generated events by the beam crossing angle along x (CLD: 15 mrad), Delphes does not.
If one file has fewer events, only those are compared (e.g. a smaller sample sharing the events).

An event counts as 'same' if it has the same final-state particles (PDG IDs), and at least 90% of
them have the same momentum within 1e-3 relative (absolute in GeV below 1 GeV). Not all of them
need to: in the full simulation, Geant4 transports particles that the generator decayed and then
decays them as the generator did, so the daughters of particles that fly (K0S, Lambda, B, ...,
especially charged ones, which bend in the magnetic field) can differ a little. In tests, 98-100%
of the particles matched for the same events between Delphes and CLD, and at most 4% for
different events.
"""

import argparse
import sys

import numpy as np
import uproot

MC_COLLECTIONS = ("MCParticles", "Particle")   # full simulation, Delphes (IDEA output config)
TOLERANCE = 1e-3        # momentum agreement of a matching particle
MIN_MATCHING = 0.9      # fraction of matching particles for the same event


def final_state(*, fname, mc, n):
    """Per event: array of (PDG, py, pz) of the generator final-state particles."""
    with uproot.open(fname) as f:
        t = f["events"]
        if mc is None:
            mc = next((c for c in MC_COLLECTIONS if c in t), None)
            if mc is None:
                sys.exit(f"{fname}: none of the MC collections {MC_COLLECTIONS} found; give one with --mc")
        n = min(t.num_entries, n) if n else t.num_entries
        a = t.arrays([f"{mc}.{b}" for b in ("PDG", "generatorStatus", "momentum.y", "momentum.z")],
                     entry_stop=n, library="np")
    events = []
    for pdg, status, py, pz in zip(*(a[f"{mc}.{b}"] for b in ("PDG", "generatorStatus", "momentum.y",
                                                               "momentum.z"))):
        sel = status == 1
        events.append(np.stack([pdg[sel].astype(float), py[sel].astype(float), pz[sel].astype(float)], axis=1))
    return mc, events


def n_matching(a, b):
    """
    Number of particles with the same momentum (within TOLERANCE) in two lists of (py, pz) of
    particles with the same PDG ID, pairing each particle with the closest one left.
    """
    dev = (np.abs(a[:, None, :] - b[None, :, :]) / np.maximum(1.0, np.abs(a[:, None, :]))).max(axis=2)
    n, free_a, free_b = 0, set(range(len(a))), set(range(len(b)))
    for flat in np.argsort(dev, axis=None):
        i, j = np.unravel_index(flat, dev.shape)
        if i in free_a and j in free_b:
            n += dev[i, j] <= TOLERANCE
            free_a.remove(i)
            free_b.remove(j)
    return n


def compare(a, b):
    """'same', or why the two events differ."""
    if len(a) != len(b):
        return f"{len(a)} vs {len(b)} final-state particles"
    if not np.array_equal(np.sort(a[:, 0]), np.sort(b[:, 0])):
        return "different particles (PDG IDs)"
    n = sum(n_matching(a[a[:, 0] == pdg, 1:], b[b[:, 0] == pdg, 1:]) for pdg in np.unique(a[:, 0]))
    fraction = n / len(a) if len(a) else 1.0
    return "same" if fraction >= MIN_MATCHING else f"only {fraction:.0%} of the particles have the same momentum"


def main():
    """Compare the events of two files and print a summary (exit code 1 if any event differs)."""
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    p.add_argument("file_a")
    p.add_argument("file_b")
    p.add_argument("-n", "--events", type=int, default=None, help="compare at most this many events")
    p.add_argument("--mc", default=None, help=f"MC particle collection (default: the first of {MC_COLLECTIONS} "
                                              "in each file)")
    args = p.parse_args()

    mc_a, a = final_state(fname=args.file_a, mc=args.mc, n=args.events)
    mc_b, b = final_state(fname=args.file_b, mc=args.mc, n=args.events)
    n = min(len(a), len(b))
    print(f"A: {args.file_a} ({len(a)} events, {mc_a})\nB: {args.file_b} ({len(b)} events, {mc_b})")
    results = [compare(a[i], b[i]) for i in range(n)]
    n_same = results.count("same")
    print(f"same generated events: {n_same} of {n} compared")
    for i, r in enumerate(results):
        if r != "same":
            print(f"  event {i}: {r}")
    sys.exit(0 if n_same == n else 1)


if __name__ == "__main__":
    main()
