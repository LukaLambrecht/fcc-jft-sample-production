# Tutorial: producing EDM4HEP samples with fcc-jft-sample-production

This tutorial goes from a first 100-event test to a full production on HTCondor, and then
explains how to write your own production configs, use central or own cards (generator and
Delphes detector cards), run the full simulation instead of Delphes, and extend the code.

Contents

1. [Concepts](#1-concepts)
2. [Setup](#2-setup)
3. [A first test](#3-a-first-test)
4. [Inspecting a production](#4-inspecting-a-production)
5. [Running on HTCondor](#5-running-on-htcondor)
6. [Following a production and resubmitting](#6-following-a-production-and-resubmitting)
7. [Checking the output](#7-checking-the-output) (and [Output metadata](#output-metadata))
8. [Writing a production config](#8-writing-a-production-config)
9. [Cards: central, own, and patches](#9-cards-central-own-and-patches)
10. [What happens in a job](#10-what-happens-in-a-job)
11. [Extending the code](#11-extending-the-code)
12. [Reference](#12-reference)
13. [Troubleshooting](#13-troubleshooting)
14. [Known issues](#known-issues)

---

## 1. Concepts

- **Production**: a YAML file in `production-configs/` listing the samples to make. It describes *what*
  to produce; the code knows *how*.
- **Sample**: one physics sample, e.g. `wzp8_ee_nunuH_Hbb_ecm240`, with a workflow, cards and a
  number of events. Samples that only differ by decay channel are written once, with `{channel}`.
- **Workflow**: the generator chain. It hands a Pythia8 card or a STDHEP file to the simulation:

  | workflow          | generation                                                    | hands over   |
  |-------------------|---------------------------------------------------------------|--------------|
  | `pythia8`         | Pythia8 does everything                                       | Pythia8 card |
  | `whizard_pythia6` | Whizard (hard process, ISR, beam spread) + Pythia6 inside it   | STDHEP file  |
  | `whizard_pythia8` | Whizard to LHE, then Pythia8 for shower, hadronization, decays | Pythia8 card |

- **Simulation**: the detector simulation, which writes the final EDM4HEP file. Every workflow
  works with every simulation:

  | simulation `type`   | what it does |
  |---------------------|--------------|
  | `delphes` (default) | Delphes fast simulation with any Delphes card (default: IDEA from FCC-config, see [Choosing the Delphes card](#choosing-the-delphes-card)); Pythia8 cards run inside Delphes |
  | `fullsim`           | Geant4 full simulation (ddsim) and reconstruction of a detector, for now CLD (see [Full simulation](#full-simulation)); Pythia8 cards run standalone first |

- **Chunk**: one job. A sample of `n_events` is split into chunks of `events_per_job` events.
  Chunk `c` of sample `S` gives the file `<output>/S/S_c.root`.
- **Card reference**: where a card comes from: a file in this repository, or a file in
  FCC-config (or any GitHub repository) at a given branch or commit. Central cards are used
  without copying them.

## 2. Setup

On lxplus (or any machine with CVMFS):

```bash
git clone <this repository>
cd fcc-jft-sample-production
source setup.sh
```

`setup.sh` sets up the key4hep release (default `2026-04-08`; `source setup.sh <release>` for
another one). It should match `key4hep_release` in the production config; `jftprod.py` warns if not.
HTCondor jobs set up the release of the production config by themselves.

There is nothing to install: everything is run with `python3 jftprod.py <command>`.
`python3 jftprod.py -h` and `python3 jftprod.py <command> -h` list all commands and options.

## 3. A first test

Run 100 events of chunk 0 of the three Hbb samples of the example production, three jobs in
parallel, with the output in a local directory:

```bash
python3 jftprod.py run production-configs/example_nunuH_ecm240.yaml -o ~/jft-test -s '*_Hbb_*' -n 100 -j 3
```

- `-s '*_Hbb_*'` selects samples by name (glob patterns; several can be given). Default: all.
- `-n 100` overrides the number of events per job, for quick tests.
- `-j 3` runs three jobs at the same time.
- Without `-c`, only chunk 0 of each sample runs (`-c 0-4`, `-c 0,3,7` or `-c all` for more).

The two Whizard samples first integrate the cross section (about 30 s each here). The grids are
cached, so a second test with the same cards skips this step. Then the jobs run in scratch
(`$JFT_WORKDIR`, else `$TMPDIR`, else `/tmp/$USER`; never on EOS), and only the final files are
copied:

```
~/jft-test/p8_ee_nunuH_Hbb_ecm240/p8_ee_nunuH_Hbb_ecm240_0.root
~/jft-test/wzp6_ee_nunuH_Hbb_ecm240/wzp6_ee_nunuH_Hbb_ecm240_0.root
~/jft-test/wzp8_ee_nunuH_Hbb_ecm240/wzp8_ee_nunuH_Hbb_ecm240_0.root
```

A failed job keeps its work directory and prints where it is, with the logs of every step
(`*.log`). Use `--keep-workdir` to also keep the work directories of successful jobs.

Look at the result:

```bash
python3 validation/validate_edm4hep.py ~/jft-test/*/*.root
```

## 4. Inspecting a production

Before running anything large, check what a production will do:

```bash
python3 jftprod.py inspect production-configs/example_nunuH_ecm240.yaml -s '*_Hbb_*'
```

```
wzp6_ee_nunuH_Hbb_ecm240
    workflow whizard_pythia6, 100000 events = 10 chunks of 10000, seeds 591900001..591900010
    whizard                fccconfig@pre_summer2026:FCCee/Generator/Whizard/v3.1.5/wzp6_ee_nunuH_Hbb_ecm240.sin   (patched)
    delphes_card           fccconfig@pre_summer2026:FCCee/Delphes/card_IDEA.tcl   (patched)
    delphes_output_config  fccconfig@pre_summer2026:FCCee/Delphes/edm4hep_IDEA.tcl
```

To see the cards exactly as the jobs get them (after patches; only the number of events, seeds
and file names are still set per job), add `--cards` with the card roles, or `all`:

```bash
python3 jftprod.py inspect production-configs/example_nunuH_ecm240.yaml -s wzp6_ee_nunuH_Hbb_ecm240 --cards whizard
```

A single card reference can be printed with `card`:

```bash
python3 jftprod.py card fccconfig@pre_summer2026:FCCee/Generator/Pythia8/p8_ee_ZH_ecm240.cmd
```

## 5. Running on HTCondor

From lxplus:

```bash
python3 jftprod.py submit production-configs/example_nunuH_ecm240.yaml -o /eos/user/<u>/<user>/samples/nunuH
```

This prepares a **submission directory** and submits everything as one HTCondor DAG:

- Whizard samples get one **integration job**; their chunk jobs only start once it has
  succeeded, and reuse its grids. No manual step is needed in between.
- Every chunk is one job; failed jobs are retried automatically (`condor.max_retries`, default 2).
- Jobs copy their output to EOS with `xrdcp`, and only once it is complete, so a file that
  exists in the output directory is always complete.

Useful options:

| option | meaning |
|---|---|
| `-s PATTERN ...` | only these samples |
| `-c 0-99` | only these chunks (default: all) |
| `--dry-run` | write the submission directory, but do not submit (to look at it first) |
| `--submit-dir DIR` | where to put the submission directory |
| `--max-idle N` | limit the number of idle jobs in the queue (for very large productions) |

The submission directory defaults to `~/jft-submissions/<production>/<date-time>` (or under
`$JFT_SUBMIT_DIR`). It must not be on EOS: HTCondor cannot write its logs there. It contains:

```
production.dag          the DAG (integration and chunk jobs, dependencies, retries)
generate.sub            submit file of the chunk jobs
integrate.sub           submit file of the integration jobs
job.sh                  wrapper: sets up key4hep and runs 'python3 code/jftprod.py ...'
code/                   a copy of the code: editing the repository does not affect running jobs
samples/<sample>/       sample.json, the final cards, and the integration grids once available
logs/<sample>/          stdout/stderr of every job; logs/condor.log
```

## 6. Following a production and resubmitting

```bash
condor_q -dag -nobatch                                            # the jobs
python3 jftprod.py status production-configs/example_nunuH_ecm240.yaml -o /eos/.../nunuH
```

```
sample                                           done   total  missing / bad
p8_ee_nunuH_Hbb_ecm240                             10      10  -
wzp6_ee_nunuH_Hbb_ecm240                            8      10  3,7
```

`status --check` also opens every file and compares its number of events with what was asked.

If jobs fail even after their retries, there are two ways to rerun them:

1. **Rescue DAG**: in the submission directory, run `condor_submit_dag production.dag` again.
   DAGMan reruns only the jobs that failed.
2. **Missing chunks**: submit only what is not in the output directory yet (also works days
   later, or after you deleted bad files):

   ```bash
   python3 jftprod.py submit production-configs/example_nunuH_ecm240.yaml -o /eos/.../nunuH --missing [--check]
   ```

   With `--check`, files with the wrong number of events are resubmitted too.

To find out why a job failed, look at `logs/<sample>/job_<chunk>.err`: it ends with the error,
including the last lines of the log of the step that failed (`.out` shows the steps that ran). To reproduce a job interactively:

```bash
python3 jftprod.py run production-configs/example_nunuH_ecm240.yaml -o /tmp/debug -s <sample> -c <chunk> --keep-workdir
```

(this uses the same seeds as the batch job, so it gives the same events).

## 7. Checking the output

- `validation/validate_edm4hep.py FILES`: physics checks from the generator particles in the
  EDM4HEP files: correct Higgs decay, beam energy spread, vertex spread, multiplicities
  (charged, K, K0S, protons, Lambdas, photons), and mean numbers of reconstructed particles and jets.
  Useful to compare workflows. With an output config that names the collections differently,
  give their names with `--mc`, `--reco` and `--jets`; missing reco collections are skipped.
- `validation/characterize_samples.py DIR`: files, chunks, entries and branches per sample (also
  for ntuples).
- `validation/validate_hepmc.py FILES`: the same physics checks on HepMC3 files (e.g. kept with
  `keep: [hepmc]` in `whizard_pythia6`).
- `validation/compare_events.py FILE_A FILE_B`: checks that two files have the same generated
  events, e.g. a chunk of two samples sharing their events (see
  [The same events with different simulations](#the-same-events-with-different-simulations)).
- `validation/export_phoenix.py FILE -o NAME.edm4hep.json`: exports a few full-simulation (CLD)
  events for the Phoenix event display in a web browser.

See `validation/README.md` for details.

### Output metadata

Every `run` and `submit` (not `--dry-run`) writes a `metadata` folder into the output directory
before any job starts, so you can always tell later exactly how a sample was made:

```
<output>/metadata/metadata.yaml                     what is described below
<output>/metadata/production_<hash>.yaml            exact copy of each production config used
<output>/metadata/cards/<sample>/<role>__<file>     the cards as the jobs got them (after patches)
<output>/metadata/cards/<sample>/original/...       the unpatched cards, for card roles with patches
```

`metadata.yaml` has one entry per sample under `samples:`, with:

| key | content |
|---|---|
| `production`, `production_config` | production name, and which `production_<hash>.yaml` defined the sample |
| `workflow` | name, description and the steps of a job (e.g. what `fix_lhe` does) |
| `simulation` | simulation type, description, the steps of a job, and the settings that are not cards (e.g. detector, geometry, reconstruction options) |
| `events` | `n_events`, `events_per_job`, `n_chunks` |
| `seeds` | `seed_offset`, the seed of each chunk, the Whizard integration seed, and `same_events_as` if the sample shares the events of another one |
| `whizard_integration` | whether the integration ran once per sample or in every job |
| `cards` | per card role: file in `cards/`, the reference from the config, where it came from (GitHub repository, branch, **commit** and path, or local file), SHA-1, and whether it was patched (then also the original) |
| `per_job_settings` | the lines the code adds or changes in each card for every job (events, seeds, file names, ...), with placeholders such as `<seed of the chunk>` |
| `fix_lhe` | parameters of the LHE rewriting (`whizard_pythia8`) |
| `keep`, `outputs` | which files a job writes |
| `key4hep_release`, `code_version` | software versions (`code_version` is `git describe` of this repository; `-dirty` means uncommitted changes) |
| `fingerprint`, `first_written` | see below; when the sample was first written |

and under `runs:` a log of every run and submission into this output directory: date, mode
(local or HTCondor), user, host, full command, production config, code version, key4hep
release, submission directory, and the chunks of each sample.

**Protection against mixed samples.** The `fingerprint` of a sample covers everything that
determines its events: cards, seeds, events per job, workflow and per-job settings. If the
output already has a sample with another fingerprint, `run` and `submit` refuse to start, since
the new files would mix with the old ones (or repeat the same events). This catches, for
example, a `run -n 100` test into a production directory, or a card changed between two
submissions. Use another output directory, or `--overwrite-metadata` if you are sure, e.g.
after deleting the old files. Increasing `n_events` of a sample (and then `submit --missing`) is
allowed: it does not change the fingerprint.

## 8. Writing a production config

Copy `production-configs/example_nunuH_ecm240.yaml` and adapt it. The full structure:

```yaml
production: my_production         # name: used for the submission directory and job batch name
key4hep_release: "2026-04-08"     # release the jobs use
output: /eos/...                  # optional: the default output directory (otherwise -o is required)

defaults:                         # settings for all samples; each sample can override any of them
  events_per_job: 10000           # events per job (chunk)
  simulation:                     # Delphes (shown: the built-in defaults, IDEA) or full simulation, see below
    type: delphes
    card: fccconfig@pre_summer2026:FCCee/Delphes/card_IDEA.tcl          # detector card
    output_config: fccconfig@pre_summer2026:FCCee/Delphes/edm4hep_IDEA.tcl  # what goes into EDM4HEP
  keep: []                        # extra outputs to copy, see below
  patches: {}                     # card patches, see section 9

condor:                           # all optional
  flavour: workday                # +JobFlavour of the chunk jobs (espresso, microcentury, longlunch, workday, tomorrow, ...)
  integration_flavour: workday    # +JobFlavour of the integration jobs
  max_retries: 2                  # automatic retries of failed jobs
  request_memory: null            # e.g. "4 GB"
  accounting_group: null          # e.g. group_u_FCC.local_gen
  extra: {}                       # any other submit-file lines, key: value

samples:
  <sample name>:
    workflow: pythia8 | whizard_pythia6 | whizard_pythia8
    n_events: 1000000
    cards: {<role>: <card reference>, ...}
    channels: [...]               # optional: expand into one sample per channel
    events_per_job, simulation, keep, patches   # optional: override the defaults
    seed_offset: 1234             # optional: set the seeds explicitly (see below)
```

Settings are merged: a sample's `simulation` or `patches` only needs the keys it changes.
All keys, their values and the merge rules are listed in the
[production config reference](production-config.md).

**Cards per workflow** (the `cards:` roles):

| workflow          | roles                | notes |
|-------------------|----------------------|-------|
| `pythia8`         | `pythia8`            | a complete Pythia8 card |
| `whizard_pythia6` | `whizard`            | a Whizard card with Pythia6 shower and hadronization |
| `whizard_pythia8` | `whizard`, `pythia8` | Whizard card for the hard process only (no shower, no hadronization); Pythia8 card set up to read LHE (`Beams:frameType = 4`, see `cards/whizard_pythia8/`) |

The Delphes cards have the roles `delphes_card` and `delphes_output_config`, and the ddsim
steering file of the full simulation the role `ddsim_steering` (for patches).

### Choosing the Delphes card

Any Delphes detector card can be used; IDEA is only the default. Give the card and its EDM4HEP
output config under `simulation`, in `defaults` (whole production) or per sample:

```yaml
defaults:
  simulation:
    card: cards/delphes/my_detector.tcl                      # or fccconfig@..., any card reference
    output_config: cards/delphes/edm4hep_my_detector.tcl
samples:
  p8_ee_nunuH_Hbb_ecm240_IDEAtrkCov:                        # this sample only
    simulation:
      card: fccconfig@pre_summer2026:FCCee/Delphes/delphes_card_IDEAtrkCov.tcl
    patches:
      delphes_card: {replace: []}     # drop a default patch meant for card_IDEA.tcl, if there is one
    ...
```

To run another card on the generated events of an existing sample, see
[The same events with different simulations](#the-same-events-with-different-simulations).

- The **output config** says which Delphes output arrays become which EDM4HEP collections. It
  refers to the branch names of the card's `TreeWriter` module, so it must match the card:
  check both together (e.g. a reconstructed-particle collection that stays empty points to a
  mismatch). The collection names in the output files come from it.
- The card only needs to be a valid Delphes card for the Delphes version of the key4hep release.
  Its `set RandomSeed` is set per job (or added if missing); nothing else is changed.
- Like generator cards, Delphes cards can be patched (roles `delphes_card` and
  `delphes_output_config`), e.g. to change a resolution without copying the card.
- `validation/validate_edm4hep.py` assumes the collection names of the IDEA output config
  (`Particle`, `ReconstructedParticles`, `Jet`); use its `--mc`, `--reco` and `--jets` options
  for other names.

### Full simulation

With `type: fullsim`, the events go through a Geant4 simulation of the detector (ddsim) and the
detector's reconstruction, instead of Delphes. For now the supported detector is CLD, the only
FCC-ee detector whose reconstruction gives reconstructed particles (Pandora particle flow), as
needed for jet flavour tagging. `production-configs/example_nunuH_ecm240_CLD.yaml` has the same
samples as the Delphes example, with CLD:

```yaml
defaults:
  events_per_job: 1000                    # about 10 s per event: much smaller jobs than with Delphes
  simulation:
    type: fullsim
    detector: CLD
    reconstruction_args: [--cms, "240"]   # required for CLD: collision energy (beam spot in vertexing)
```

- The geometry (`$K4GEO/.../CLD_o2_v07.xml`), the ddsim steering file (`cld_steer.py`) and the
  reconstruction (`CLDReconstruction.py` from CLDConfig) default to those of the detector in the
  key4hep release. Set `geometry`, `steering` or `reconstruction` to use others; all options are
  in the [config reference](production-config.md#fullsim).
- A job runs Pythia8 standalone if the workflow gives a Pythia8 card (`pythiaRunner`, writing
  HepMC3), then `ddsim`, then the reconstruction. Whizard + Pythia6 STDHEP files go to ddsim
  directly.
- The output collections are those of the CLD reconstruction, e.g. `MCParticles`,
  `PandoraPFOs` (reconstructed particles), `SiTracks_Refitted`, `PrimaryVertices` and
  `RecoMCTruthLink`. Jets are not made by default (add `--enableLCFIJet` to
  `reconstruction_args` for LCFIPlus jets); jet clustering is left to the ntuplizer, as for Delphes.
- `keep: [sim]` also copies the ddsim output (simulated hits), and `keep: [hepmc]` the HepMC3 file
  of the Pythia8 run.
- To simulate the events of a Delphes sample with CLD as well, see
  [The same events with different simulations](#the-same-events-with-different-simulations).

Why Pythia8 stays inside Delphes for the fast simulation: the Delphes executables of key4hep
cannot read HepMC, and the Gaudi version of Delphes, which can read generator events in EDM4HEP,
does not fill the links between reconstructed and generated particles (`RecoMCLink`).

**Channels**: with `channels: [Hbb, Hcc]`, the sample name and every string in the sample
(card references, patches) has `{channel}` replaced, giving one sample per channel:

```yaml
  p8_ee_nunuH_{channel}_ecm240:
    workflow: pythia8
    channels: [Hbb, Hcc, Hgg]
    n_events: 100000
    cards:
      pythia8: cards/pythia8/p8_ee_nunuH_{channel}_ecm240.cmd
```

**Keeping more than the EDM4HEP file**: by default only `<sample>_<chunk>.root` is copied.
`keep` copies more, into `<output>/<sample>/extra/`:

| workflow          | can keep |
|-------------------|----------|
| `whizard_pythia6` | `stdhep`, `hepmc` (the HepMC file is then also written by Whizard) |
| `whizard_pythia8` | `lhe` (after `fix_lhe`, as read by Pythia8) |
| all               | `logs` (a tarball of all logs of the job) |

**Seeds** are set for every job: chunk `c` uses `seed_offset * 100000 + c + 1`, the Whizard
integration `seed_offset * 100000`. `seed_offset` (1..8999) is derived from the sample name
unless given. Results are reproducible, and loading a config fails if two samples would get the
same seeds (except with `same_events_as`, below). Changing a sample's name changes its seeds.

### The same events with different simulations

To compare detector simulations (Delphes cards, Delphes and full simulation, ...) on the same
generated events, give the other samples `same_events_as`:

```yaml
samples:
  p8_ee_nunuH_{channel}_ecm240:              # Delphes
    workflow: pythia8
    channels: [Hbb, Hcc]
    n_events: 100000
    events_per_job: 1000                     # small enough for the full simulation below
    cards:
      pythia8: cards/pythia8/p8_ee_nunuH_{channel}_ecm240.cmd
  p8_ee_nunuH_{channel}_ecm240_CLD:          # the first 10000 of the same events, with CLD
    same_events_as: p8_ee_nunuH_{channel}_ecm240
    channels: [Hbb, Hcc]
    n_events: 10000
    simulation:
      type: fullsim
      detector: CLD
      reconstruction_args: [--cms, "240"]
```

The sample takes the workflow, generator cards (with their patches), `events_per_job` and seeds
of the sample it names, so the generator produces the same events again in its jobs; only the
simulation, `keep` and the number of events can differ. Chunk `c` of both samples then has the
same events. The samples are still separate samples, with their own output directory and jobs,
so they can be run at different times, or only one of them. `validation/compare_events.py`
compares the generated events of two files, event by event.

Why the events are generated again rather than read from a file: for the Pythia8 workflows,
Delphes runs Pythia8 itself and cannot read the HepMC file that the full simulation uses (see
[Full simulation](#full-simulation)). With the same seeds, the generators and the Whizard
integration are reproducible: this was checked for all three workflows, between Delphes and
CLD, on one machine. On HTCondor the two samples run on different machines with the same software
(from CVMFS), so it is worth checking a few chunks with `validation/compare_events.py`.

## 9. Cards: central, own, and patches

### Card references

| reference | meaning |
|---|---|
| `cards/pythia8/my_card.cmd` | file in this repository |
| `/abs/path/card.cmd`, `~/card.cmd`, `$FCCCONFIG/...` | any file; environment variables are expanded |
| `fccconfig@<branch, tag or commit>:<path>` | file in [HEP-FCC/FCC-config](https://github.com/HEP-FCC/FCC-config) |
| `github:<org>/<repo>@<ref>:<path>` | file in any public GitHub repository |

Examples:

```yaml
whizard: fccconfig@pre_summer2026:FCCee/Generator/Whizard/v3.1.5/wzp6_ee_nunuH_{channel}_ecm240.sin
pythia8: fccconfig@ed1aa568c1320de23c96d64503a332115f831cc7:FCCee/Generator/Pythia8/p8_ee_ZH_ecm240.cmd
```

Remote cards are downloaded once into `~/.cache/fcc-jft-sample-production` (or `$JFT_CACHE`).
A branch is resolved to its commit when a production is prepared, and the commit is written into
`sample.json` (in the submission directory), so you can always tell which cards were used. A
branch can move: use a commit hash to make a production exactly reproducible later.

Note: the FCC-config copy in key4hep (`$FCCCONFIG`) is an older version without Whizard cards,
which is why the cards are taken from GitHub.

### Own cards

Put them under `cards/<generator>/` and commit them, so productions stay reproducible. Write
them as complete cards. The following is set per job and does not need to be in the card
(it would be overridden anyway):

- Pythia8: `Main:numberOfEvents`, `Random:setSeed`, `Random:seed`; in `whizard_pythia8` also
  `Beams:frameType = 4` and `Beams:LHEF`.
- Whizard: `seed` (put at the top: Whizard ignores seeds set after `integrate` for the events),
  `?check_grid_file = false` (so the grids of the integration job are reused despite the other
  seed), `n_events`, `$sample` (the output file name) and `sample_format`. The card
  must contain a `simulate (...)` command, and an explicit `integrate (...)` command for the
  integration to be done once per sample and reused.
- Delphes (any card): `set RandomSeed` (the FCC-config cards hard-code `123`, which would give
  the same detector smearing in every job).
- ddsim steering file (full simulation): `SIM.numberOfEvents`, `SIM.random.seed`,
  `SIM.meta.eventNumberOffset` (event numbers unique within the sample), and the neutrinos are
  not given to Geant4 (`SIM.physics.rejectPDGs`): Whizard lists some neutrinos twice, which
  ddsim refuses, and neutrinos do not interact anyway.

### Patches: small changes without copying a card

```yaml
    patches:
      whizard:                                  # card role
        replace:                                # each 'old' must occur exactly once in the card
          - old: 'MSTP(71)=1"'
            new: 'MSTP(71)=1; MSTP(151)=1; PARP(151)=0.0097; PARP(152)=2.55E-5; PARP(153)=0.64; PARP(154)=0."'
        prepend: ["# first line"]               # lines put at the top
        append: ["# last line"]                 # lines put at the end
```

For Pythia8 cards, `append` is enough to change any setting (later settings win). If a
`replace` does not match exactly once, the production refuses to start instead of silently
producing something else, for example when a central card changed.

Check the result with `python3 jftprod.py inspect <config> -s <sample> --cards <role>`.

## 10. What happens in a job

1. **Preparation** (once per sample, at `run` or `submit`): resolve all card references, apply the
   patches, and write a *sample directory*: `sample.json` (all settings, card provenance, code
   version) and `cards/`. Then write the [output metadata](#output-metadata).
2. **Integration** (Whizard workflows, once per sample): run Whizard up to `integrate`, and pack
   the grids and the compiled process library into `integration.tar.gz`.
3. **Job** (once per chunk), in scratch:
   - `pythia8`: write the Pythia8 card with events and seed;
   - `whizard_pythia6`: unpack the grids, run Whizard (with Pythia6) to STDHEP;
   - `whizard_pythia8`: unpack the grids, run Whizard to LHE, rewrite the LHE with `fix_lhe`
     (Pythia8 cannot read Whizard's beam and ISR records), write a Pythia8 card that reads it;
   - simulation `delphes`: set the Delphes seed and run the Delphes executable (with Pythia8
     inside it for a Pythia8 card);
   - simulation `fullsim`: run Pythia8 standalone for a Pythia8 card (HepMC3), run ddsim with
     the job's steering file, then the reconstruction of the detector;
   - copy `<sample>_<chunk>.root` (and anything in `keep`) to the output directory.

## 11. Extending the code

The code is in `jftprod/`:

| module | what it does |
|---|---|
| `config.py` | reads production configs: defaults, channels, chunks, seeds |
| `cards.py` | card references (local, FCC-config, GitHub), patches, and per-job card settings |
| `jobs.py` | prepares sample directories, runs the integration and single jobs |
| `workflows/` | one module per generator workflow, registered in `workflows/__init__.py` |
| `simulation/` | generator output to EDM4HEP: one module per simulation type (`delphes.py`, `fullsim.py`), registered in `simulation/__init__.py`; the detectors of the full simulation in `simulation/detectors/` |
| `tools/` | wrappers around Whizard, Pythia8, Delphes, ddsim, the LHE fix, running commands, copying files |
| `local.py`, `condor.py` | the two ways of running jobs |
| `status.py` | which chunks are done |
| `metadata.py` | the `metadata` folder in the output directory |

Every function and class has a docstring explaining what it does and why.

`metadata.py` writes the output metadata. The per-job settings it records come from the same
`job_cards()` functions the jobs use (`Workflow.job_cards`, `Simulation.job_cards`): workflows
and simulations must build their job cards with their `job_cards()`, so the record stays correct.

**Keep the documentation in sync.** Any change to what a production config accepts (keys,
defaults, allowed values, workflows, card roles, `keep` entries, card reference syntax) must
update [production-config.md](production-config.md) in the same change, and this tutorial
where relevant. `tests/test_basics.py` fails if an accepted key is not documented there.

**A new workflow** (e.g. MadGraph + Pythia8): add `jftprod/workflows/<name>.py` with a subclass
of `Workflow` (`workflows/base.py`):

- `name`, `description`, `card_roles` (the cards it needs), `keepable` (intermediate files that
  can be kept), `steps` (what a job does, in words, for the metadata), `gen_kind` (what it hands
  to the simulation: `"pythia8"`, a Pythia8 card that the simulation runs, or `"stdhep"`);
- `job_cards(...)`: the cards of one job (the sample's cards plus per-job settings), as a pure
  function;
- `generate(...)`: produce the events of one job using `job_cards()`, and return a `GenOutput`;
- optionally `needs_integration()` and `integrate()`, for a step done once per sample.

Then add it to `WORKFLOWS` in `workflows/__init__.py`. Nothing else changes: local runs, HTCondor,
status and validation work for it.

Code convention: functions with three or more parameters are keyword-only (a bare `*` first in the
signature, e.g. `def generate(self, *, cards, sample, ...)`), so every call names its arguments.
Keep the method signatures of `Workflow` exactly as in `base.py`, since they are called by name.

**A new detector for the full simulation** (e.g. IDEA or ALLEGRO, once their reconstruction
gives reconstructed particles): add `jftprod/simulation/detectors/<name>.py` with a subclass of
`Detector` (`detectors/base.py`): its default `geometry`, `steering` and `reconstruction`, a
`check()` of the settings, and `reconstruct()`, which runs its reconstruction on the ddsim
output. Then add it to `DETECTORS` in `detectors/__init__.py`. ddsim itself works for any DD4hep
detector.

**A new simulation type**: add a subclass of `Simulation` (`simulation/base.py`) in
`jftprod/simulation/<name>.py`, with its settings (`defaults`, `card_keys`), the generator output
kinds it `reads`, `keepable()`, `steps()`, `job_cards()` and `run()`, and add it to
`SIMULATIONS` in `simulation/__init__.py`.

**Tests**: `python3 -m pytest tests` (after `source setup.sh`) runs fast unit tests of the parts
that need no generator. Before a large production, also run a short `run` test of the samples.

## 12. Reference

### Commands

```
python3 jftprod.py inspect CONFIG [-s PATTERN ...] [--cards ROLE ...|all]
python3 jftprod.py card    REF
python3 jftprod.py run     CONFIG -o OUTPUT [-s PATTERN ...] [-c CHUNKS] [-n EVENTS] [-j N] [--workdir DIR] [--keep-workdir] [--overwrite-metadata]
python3 jftprod.py submit  CONFIG -o OUTPUT [-s PATTERN ...] [-c CHUNKS | --missing [--check]] [--submit-dir DIR] [--max-idle N] [--dry-run] [--overwrite-metadata]
python3 jftprod.py status  CONFIG -o OUTPUT [-s PATTERN ...] [--check]
```

`-o` can be left out if the config has `output:`. `CHUNKS`: e.g. `0`, `0-9`, `0-9,15`, `all`.

### Environment variables

| variable | default | meaning |
|---|---|---|
| `JFT_CACHE` | `~/.cache/fcc-jft-sample-production` | cache of remote cards |
| `JFT_WORKDIR` | `$TMPDIR` or `/tmp/$USER` | scratch of interactive runs (and integration grid cache) |
| `JFT_SUBMIT_DIR` | `~/jft-submissions` | where submission directories are created |

### Output layout

```
<output>/<sample>/<sample>_<chunk>.root             EDM4HEP (Delphes: collections as named in the output config; fullsim: reconstruction output)
<output>/<sample>/extra/<sample>_<chunk>.<ext>      only with 'keep'
<output>/metadata/                                  configs, cards and metadata.yaml (see Output metadata)
```

## 13. Troubleshooting

| problem | cause and solution |
|---|---|
| `key4hep is not set up` | run `source setup.sh` first |
| `card not found` / `could not download` | check the path or reference with `jftprod.py card <ref>`; remote cards need internet access when a production is prepared (not in the jobs) |
| `text to replace occurs 0 times` | a patch does not match the card (anymore); look at the card with `jftprod.py card` |
| `same seed_offset` | two sample names give the same seed offset: set `seed_offset` for one of them |
| `already contains samples made with other settings` | the output has these samples with other cards, seeds or events per job; see [Output metadata](#output-metadata) |
| `submission directory ... is on EOS` | use `--submit-dir` on AFS, or the default |
| a job fails | see `logs/<sample>/job_<chunk>.err`; rerun it with `run -c <chunk> --keep-workdir` |
| `status` shows fewer files than `ls` | `status` lists EOS through xrootd, which is up to date; the EOS FUSE mount can lag |
| almost no reconstructed particles | with `card_IDEA.tcl`: see the known issue below; with another card: check that the output config matches the card |

## Known issues

**`card_IDEA.tcl` (FCC-config `pre_summer2026`) loses all tracks and towers** with the Delphes
in key4hep 2026-04-08: it gives the calorimeter phi bins as a number, where this Delphes expects
a list of bin edges. The result is less than one reconstructed particle per event, and almost no
jets. The example production contains this patch, which builds the same 314 phi bins as a list
(then about 52 reconstructed particles per event for nunuH, H -> bb):

```yaml
defaults:
  patches:
    delphes_card:
      replace:
        - old: 'set PhiBins [expr {int($pi/$EtaPhiRes) * 2}]'
          new: |-
            set nphi [expr {int($pi/$EtaPhiRes)}]
                set PhiBins {}
                for {set i -$nphi} {$i <= $nphi} {incr i} { add PhiBins [expr {$i * $pi/$nphi}] }
```

Copy it into other productions that use this card. Nothing warns you when it is missing, but
`validation/validate_edm4hep.py` shows it: almost no reconstructed particles per event (`reco`).
This only concerns this card: other Delphes cards need no patch, unless they use the same construct.
