#!/usr/bin/env python3

"""
Export events of an EDM4HEP file for the Phoenix event display.
Run after sourcing setup.sh.

Usage:
    python3 validation/export_phoenix.py <file.root> -n 5 -o events.edm4hep.json

Viewing the events:
    1. Copy the output file to your computer. Keep its name: Phoenix only accepts files whose name
       is <name without dots>.edm4hep.json (everything after the first dot must be 'edm4hep.json').
    2. Open https://fccsw.web.cern.ch/fccsw/phoenix/ and click 'Show' on the CLD card of the
       geometry version used in the simulation (default: o2_v07).
    3. In the menu bar at the bottom: 'Import and export options' -> 'Load .edm4hep.json', and
       choose the file. The menu bar then lets you switch between the events.

Notes:
- Currently only for CLD FullSim. CLD FastSim should work out of the box in principle,
  but has not yet been tested. Other detectors have also not yet been tested.
- Only a few collections are exported: with all of them, the file is about 25 MB per event.
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

import uproot

SUFFIX = "edm4hep.json"
COLLECTIONS = [
    "EventHeader", 
    "MCParticles",
    "SiTracks_Refitted",
    "VXDTrackerHits",
    "VXDEndcapTrackerHits",
    "ITrackerHits",
    "ITrackerEndcapHits",
    "OTrackerHits",
    "OTrackerEndcapHits",
    "PandoraClusters",
    "PrimaryVertices",
]
INSTRUCTIONS = f"""
To view the events:
  1. copy {{output}} to your computer (keep the name: <name without dots>.{SUFFIX})
  2. open https://fccsw.web.cern.ch/fccsw/phoenix/ -> 'Show' on the CLD card (default geometry: o2_v07)
  3. bottom menu bar: 'Import and export options' -> 'Load .{SUFFIX}' -> choose the file
"""


def has_phoenix_name(path):
    """True if Phoenix accepts this file name: everything after the first dot is 'edm4hep.json'."""
    name = Path(path).name
    return "." in name and name.split(".", 1)[1] == SUFFIX


def main():
    """Check the input and output name, run edm4hep2json, and print how to view the result."""
    
    # read command line arguments
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    p.add_argument("input", help="EDM4HEP file, e.g. <output>/<sample>/<sample>_0.root")
    p.add_argument("-n", "--events", type=int, default=5, help="number of events to export (default: 5)")
    p.add_argument("-o", "--output", required=True, help=f"output file, e.g. events.{SUFFIX}")
    args = p.parse_args()

    # check if environment was set correctly
    if shutil.which("edm4hep2json") is None:
        sys.exit("edm4hep2json not found: run 'source setup.sh' first.")

    # check if output file was set correctly
    if not has_phoenix_name(args.output):
        print(f"WARNING: Phoenix will refuse {Path(args.output).name}: the name must be "
              f"<name without dots>.{SUFFIX}", flush=True)

    # check if required collections are present
    present = set(uproot.open(args.input)["events"].keys(recursive=False))
    collections = [c for c in COLLECTIONS if c in present]
    missing = [c for c in COLLECTIONS if c not in present]
    if missing:
        print(f"WARNING: not in the file, so not exported: {', '.join(missing)} "
              "(this script is made for CLD full simulation output)", flush=True)
    if not collections:
        sys.exit("None of the collections to export is in the file.")

    # run the export
    cmd = ["edm4hep2json", "-n", str(args.events), "-l", ",".join(collections), "-o", args.output, args.input]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        sys.exit(f"edm4hep2json failed (exit code {proc.returncode}):\n{proc.stdout}{proc.stderr}")

    # print size
    size = Path(args.output).stat().st_size / 1e6
    print(f"Wrote {args.output} ({size:.1f} MB, for {args.events} events)")

    # print instructions for visualization
    print(INSTRUCTIONS.format(output=args.output))


if __name__ == "__main__":
    main()
