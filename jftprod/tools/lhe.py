"""Rewrite a Whizard e+e- LHE file so that Pythia8 can shower it with unchanged kinematics.

Whizard writes the beams as extra status -9 entries, with the ISR photons attached to them;
Pythia8 8.315 crashes on that, and without them it adds its own beam remnants. Here each event
becomes e+ e- -> (everything outgoing, ISR photons included), with massless collinear incoming
e+e- carrying the total E and pz. The total pT is zero, because the ISR recoil is included.
Photons below 1 keV are dropped, as are Whizard's <weights> (matrix elements, not event weights;
events are unweighted).

Standalone use: python3 -m jftprod.tools.lhe in.lhe out.lhe
"""
import sys

MIN_PHOTON_ENERGY = 1e-6   # GeV


def fix_event(block):
    """block: lines between <event> and </event>. Returns the rewritten event (with tags)."""
    head = block[0].split()
    parts = [line.split() for line in block[1:1 + int(head[0])]]
    out = [p for p in parts if p[1] == "1" and not (p[0] == "22" and float(p[9]) < MIN_PHOTON_ENERGY)]
    energy = sum(float(p[9]) for p in out)
    pz = sum(float(p[8]) for p in out)
    e_minus, e_plus = (energy + pz) / 2, (energy - pz) / 2
    head[0] = str(2 + len(out))
    lines = [" ".join(head),
             f"11 -1 0 0 0 0 0. 0. {e_minus:.10E} {e_minus:.10E} 0. 0. 9.",
             f"-11 -1 0 0 0 0 0. 0. {-e_plus:.10E} {e_plus:.10E} 0. 0. 9."]
    lines += [" ".join(p[:2] + ["1", "2"] + p[4:]) for p in out]
    return "<event>\n " + "\n ".join(lines) + "\n</event>\n"


def fix_lhe(fin, fout):
    """Rewrite all events of fin into fout. Returns the number of events."""
    n, block = 0, None
    with open(fin) as f, open(fout, "w") as g:
        for line in f:
            tag = line.strip()
            if tag == "<event>":
                block = []
            elif tag == "</event>":
                g.write(fix_event(block))
                n, block = n + 1, None
            elif block is not None:
                block.append(line)
            else:
                g.write(line)
    return n


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    print(f"fix_lhe: {fix_lhe(*sys.argv[1:])} events -> {sys.argv[2]}")
