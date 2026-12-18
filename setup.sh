# Set up the environment: source this file (source setup.sh [key4hep release]).

# Notes:
# - The release should match 'key4hep_release' in the production config.
# - Batch jobs set up the release of the production config themselves.

source /cvmfs/sw.hsf.org/key4hep/setup.sh -r "${1:-2026-04-08}"
export OMP_NUM_THREADS=1   # Whizard otherwise uses all cores of the node
