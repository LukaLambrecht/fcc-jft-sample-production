#!/usr/bin/env python3

"""
Quick physics checks of EDM4HEP (Delphes) files, mostly from the generator particles.

The same quantities as validate_hepmc.py, so generator setups can be compared:
  H-decay-ok   events where the Higgs decays to the channel in the file name (e.g. _Hbb_)
  E rms        rms of the visible+invisible final-state energy around sqrt(s) (beam energy spread)
  vtx          spread of the primary vertex (x, y, z), taken from the prompt neutrino of the Z
  nch, K+-, K0S, p, Lam, gam   mean multiplicities per event (K0S, Lambda: produced, then decayed)
  reco         mean number of reconstructed particles and jets

Collection names default to those of the IDEA output config (edm4hep_IDEA.tcl); for other
Delphes output configs, give them with --mc, --reco and --jets. Reco collections that are not
in the file are skipped.

Usage: python3 validation/validate_edm4hep.py file.root [...] [--ecm 240] [-n MAXEVENTS]
"""

import argparse
import os

import awkward as ak
import numpy as np
import uproot

EXPECTED = {"Hbb": 5, "Hcc": 4, "Hss": 3, "Huu": 2, "Hdd": 1, "Hgg": 21, "Htautau": 15}
CHARGED_STABLE = (11, 13, 211, 321, 2212, 3112, 3222, 3312, 3334)
BRANCHES = ["PDG", "generatorStatus", "mass", "momentum.x", "momentum.y", "momentum.z",
            "vertex.x", "vertex.y", "vertex.z", "daughters_begin", "daughters_end"]


def higgs_decay_ok(*, pdg, dbeg, dend, didx, want):
    """Per event: does the last Higgs copy decay to +-want?"""
    ok = np.zeros(len(pdg), dtype=bool)
    for i in range(len(pdg)):
        p, b, e, d = pdg[i], dbeg[i], dend[i], didx[i]
        for j in np.nonzero(p == 25)[0]:
            daughters = np.abs(p[d[b[j]:e[j]]])
            if len(daughters) and 25 not in daughters:
                ok[i] = want in daughters
                break
    return ok


def mean_size(*, tree, collection, n):
    """Mean number of objects per event in a collection, or None if the file does not have it."""
    if collection not in tree:
        return None
    first_branch = tree[collection].keys()[0]
    return float(ak.mean(ak.num(tree[first_branch].array(entry_stop=n))))


def analyse(*, fname, ecm, max_events, mc="Particle", reco="ReconstructedParticles", jets="Jet"):
    """Compute the checks for one file and return them as a one-line summary."""
    with uproot.open(fname) as f:
        t = f["events"]
        n = min(t.num_entries, max_events) if max_events else t.num_entries
        a = t.arrays([f"{mc}.{b}" for b in BRANCHES] + [f"_{mc}_daughters.index"], entry_stop=n, how=dict)
        a = {k.split(".", 1)[1] if k.startswith(f"{mc}.") else "dindex": v for k, v in a.items()}
        n_reco, n_jets = mean_size(tree=t, collection=reco, n=n), mean_size(tree=t, collection=jets, n=n)
    pdg, status = a["PDG"], a["generatorStatus"]
    apdg = abs(pdg)
    final = status == 1
    energy = np.sqrt(a["momentum.x"] ** 2 + a["momentum.y"] ** 2 + a["momentum.z"] ** 2 + a["mass"] ** 2)
    esum = ak.to_numpy(ak.sum(energy[final], axis=1))
    core = esum[np.abs(esum - ecm) < 2]

    nu = (apdg == 14) & final
    first = ak.firsts(ak.local_index(pdg)[nu])
    has = ~ak.is_none(first)
    vtx = [ak.to_numpy(a[f"vertex.{c}"][has][ak.singletons(first[has])][:, 0]) for c in "xyz"]
    sx, sy, sz = (np.std(v) if len(v) else 0 for v in vtx)

    def mult(sel):
        """Mean number per event of the particles selected by the boolean mask sel."""
        return float(ak.mean(ak.sum(sel, axis=1)))
    is_charged = ak.unflatten(np.isin(ak.to_numpy(ak.flatten(apdg)), CHARGED_STABLE), ak.num(apdg))
    charged = mult(final & is_charged)

    want = next((v for k, v in EXPECTED.items() if f"_{k}_" in os.path.basename(fname)), None)
    good = "?"
    if want is not None:
        def as_list(arr):
            """One numpy array per event."""
            return [np.asarray(x) for x in ak.to_list(arr)]
        good = int(higgs_decay_ok(pdg=as_list(pdg), dbeg=as_list(a["daughters_begin"]),
                                  dend=as_list(a["daughters_end"]), didx=as_list(a["dindex"]), want=want).sum())
    stable = sorted(set(ak.to_numpy(ak.flatten(apdg[final])).tolist()))
    return (f"{os.path.basename(fname):40s} N={n} H-decay-ok={good} | E rms {core.std():.3f} GeV "
            f"({len(core) / n:.3f} in core) | vtx {sx * 1e3:.1f}um {sy * 1e6:.0f}nm {sz:.2f}mm | "
            f"nch {charged:.2f} K+- {mult(final & (apdg == 321)):.3f} K0S {mult(apdg == 310):.3f} "
            f"p {mult(final & (apdg == 2212)):.3f} Lam {mult(apdg == 3122):.3f} gam {mult(final & (apdg == 22)):.2f} | "
            f"reco {'-' if n_reco is None else f'{n_reco:.1f}'} jets {'-' if n_jets is None else f'{n_jets:.2f}'} | "
            f"stable {stable}")


def main():
    """Parse the command line and print one summary line per file."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("files", nargs="+")
    p.add_argument("--ecm", type=float, default=240.)
    p.add_argument("-n", "--max-events", type=int)
    p.add_argument("--mc", default="Particle", help="generator particle collection (default: Particle)")
    p.add_argument("--reco", default="ReconstructedParticles",
                   help="reconstructed particle collection (default: ReconstructedParticles)")
    p.add_argument("--jets", default="Jet", help="jet collection (default: Jet)")
    args = p.parse_args()
    for f in args.files:
        print(analyse(fname=f, ecm=args.ecm, max_events=args.max_events, mc=args.mc, reco=args.reco, jets=args.jets),
              flush=True)


if __name__ == "__main__":
    main()
