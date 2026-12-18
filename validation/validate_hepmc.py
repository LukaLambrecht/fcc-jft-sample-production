#!/usr/bin/env python3

"""
Generator-level checks and mean multiplicities for HepMC3 files (run after sourcing setup.sh).
Usage: python3 validation/validate_hepmc.py file.hepmc [...]
"""

import sys
import os
import numpy as np
from pyHepMC3 import HepMC3

EXPECTED = {"Hbb": 5, "Hcc": 4, "Hss": 3, "Huu": 2, "Hdd": 1, "Hgg": 21, "Htautau": 15}


def analyse(fname):
    """Compute the checks for one HepMC3 file (same quantities as validate_edm4hep.py) and return a
    one-line summary.
    """
    reader = HepMC3.deduce_reader(fname)
    event = HepMC3.GenEvent()
    n, good, badw, leaf = 0, 0, 0, 0
    count, energy, vertex = {}, [], []
    want = next((v for k, v in EXPECTED.items() if f"_{k}_" in os.path.basename(fname)), None)
    while True:
        reader.read_event(event)
        if reader.failed():
            break
        n += 1
        event.set_units(HepMC3.Units.GEV, HepMC3.Units.MM)
        weights = event.weights()
        badw += bool(len(weights)) and weights[0] != 1
        esum, decay = 0., None
        for p in event.particles():
            pid, end = p.abs_pid(), p.end_vertex()
            if p.status() == 1:
                esum += p.momentum().e()
                count[pid] = count.get(pid, 0) + 1
            elif not (end and len(end.particles_out())):
                leaf += 1
            if pid in (310, 3122) and p.status() == 2:
                count[-pid] = count.get(-pid, 0) + 1
            if pid == 25 and end and decay is None:
                out = [q.abs_pid() for q in end.particles_out()]
                if 25 not in out:
                    decay = out
                    x = end.position()
                    vertex.append((x.x(), x.y(), x.z()))
        good += decay is not None and want in decay
        energy.append(esum)
    energy = np.array(energy)
    core = energy[np.abs(energy - 240) < 2]
    sx, sy, sz = np.std(vertex, axis=0) if vertex else (0, 0, 0)
    c = lambda k: count.get(k, 0) / n
    charged = sum(c(k) for k in (13, 211, 321, 2212, 3112, 3222, 3312, 3334))
    return (f"{os.path.basename(fname):36s} N={n} H-decay-ok={good} w!=1:{badw} dangling:{leaf} | "
            f"E rms {core.std():.3f} GeV ({len(core)/n:.3f} in core) | vtx {sx*1e3:.1f}um {sy*1e6:.0f}nm {sz:.2f}mm | "
            f"nch {charged:.2f} K+- {c(321):.3f} K0S {c(-310):.3f} p {c(2212):.3f} Lam {c(-3122):.3f} gam {c(22):.2f} | "
            f"stable {sorted(k for k in count if k > 0)}")


for f in sys.argv[1:]:
    print(analyse(f), flush=True)
