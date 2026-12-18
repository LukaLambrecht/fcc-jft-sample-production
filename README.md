# fcc-jft-sample-production

Private sample production for FCC-ee jet flavour tagging studies.

Events are generated with one of several generator workflows, passed through Delphes fast
simulation, and written as EDM4HEP files, the input of an FCCAnalyses-based ntuplizer
(not yet integrated in this repository).

Currently supported generation workflows:

| workflow          | hard process, ISR, beam spread | shower, hadronization, decays |
|-------------------|--------------------------------|-------------------------------|
| `pythia8`         | Pythia8                        | Pythia8                       |
| `whizard_pythia6` | Whizard                        | Pythia6 (inside Whizard)      |
| `whizard_pythia8` | Whizard (LHE)                  | Pythia8                       |

Any Delphes detector card can be used. The default is IDEA (`card_IDEA.tcl` from FCC-config
`pre_summer2026`); another card can be specified in the production configuration file.

What to produce is described in a short YAML file per production (`production-configs/`).
Generator and Delphes cards are either provided by the user (`cards/`) or referenced directly from
[FCC-config](https://github.com/HEP-FCC/FCC-config), without copying them.

## Quick start

```bash
source setup.sh
python3 jftprod.py inspect production-configs/example_nunuH_ecm240.yaml                       # inspect a production config
python3 jftprod.py run     production-configs/example_nunuH_ecm240.yaml -o <dir> -s '*_Hbb_*' -n 100   # quick local test
python3 jftprod.py submit  production-configs/example_nunuH_ecm240.yaml -o /eos/<dir>         # HTCondor submission
python3 jftprod.py status  production-configs/example_nunuH_ecm240.yaml -o /eos/<dir>         # check status
```

Output: `<dir>/<sample>/<sample>_<chunk>.root`, plus `<dir>/metadata/` with the production config,
the exact cards and a `metadata.yaml` (card sources and commits, seeds, settings, software
versions), for reproducibility.

**See [docs/tutorial.md](docs/tutorial.md) for the full tutorial**, from a first test to
a production on HTCondor, writing production configs, using central or own cards, and
extending the code. [docs/production-config.md](docs/production-config.md) is the complete
reference of the production config syntax.

## Layout

```
jftprod.py          command line (inspect, card, run, submit, status)
setup.sh            environment (key4hep)
production-configs/ production configs
cards/              own generator cards (central cards are referenced, not copied)
jftprod/            the code: config, cards, jobs, workflows/, simulation, tools/, local and condor runners
validation/         checks of the produced files
tests/              unit tests (python3 -m pytest tests)
docs/               tutorial, production config reference
```

## Known issues

- `card_IDEA.tcl` from FCC-config `pre_summer2026` does not work as is with the Delphes in
  key4hep 2026-04-08 (all tracks and towers are lost). The example production contains a patch;
  see [the tutorial](docs/tutorial.md#known-issues).

## Limitations and planned extensions

- **FullSim support**: Producing samples with full simulation as opposed to Delphes is planned,
  but not yet supported in this repository.
- **Ntuplizer**: To produce training-ready ntuples, an additional ntuplizing step needs to be run
  on top of the EDM4HEP output produced here.
  The integration of the ntuplizer in this repository is planned but not yet done.
