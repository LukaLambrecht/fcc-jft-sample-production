# Production config reference

A production config is a YAML file (usually in `production-configs/`) that lists the samples to
produce. This page documents every key it accepts. For a guided introduction, see the
[tutorial](tutorial.md); for complete examples, see `production-configs/example_nunuH_ecm240.yaml`
(Delphes) and `production-configs/example_nunuH_ecm240_CLD.yaml` (CLD full simulation).

Note: to check a config without running anything, use
`python3 jftprod.py inspect <config>`.

<!-- MAINTENANCE: keep this page in sync with jftprod/config.py, jftprod/cards.py, the workflows
     (card_roles, keepable), the simulation types (defaults, card_keys, keepable) and the detectors.
     tests/test_basics.py checks that every key is mentioned. -->

## Overview

```yaml
production: <name>                # required
key4hep_release: "<YYYY-MM-DD>"   # required
output: <directory>               # optional
defaults:                         # optional: settings shared by all samples
  <sample setting>: <value>
condor:                           # optional: HTCondor settings
  <condor setting>: <value>
samples:                          # required
  <sample name>:
    <sample setting>: <value>
```

## Top-level keys

| key | required | type | meaning |
|---|---|---|---|
| `production` | yes | string | Name of the production. Used for the submission directory (`~/jft-submissions/<production>/...`), the HTCondor batch name and the local scratch directory. |
| `key4hep_release` | yes | string | key4hep release used by the batch jobs (`source /cvmfs/sw.hsf.org/key4hep/setup.sh -r <release>`). Interactive runs use the release set up in the shell, and warn if it differs. Quote it (`"2026-04-08"`). |
| `output` | no | string | Default output directory: a path (e.g. `/eos/user/...`) or an xrootd URL (`root://...`). `-o/--output` on the command line takes precedence. If neither is given, `run`, `submit` and `status` refuse to start. Besides the samples, it gets a `metadata/` folder with a copy of this config and the cards (see [Output metadata](tutorial.md#output-metadata)). |
| `defaults` | no | mapping | Sample settings applied to every sample (see [Sample settings](#sample-settings)). A sample's own settings take precedence. |
| `condor` | no | mapping | HTCondor settings (see [condor](#condor)). |
| `samples` | yes | mapping | Sample name -> sample settings. At least one sample. |

## Sample settings

These keys can be used per sample, and (all except `same_events_as`) in `defaults`.

| key | required | type | default | meaning |
|---|---|---|---|---|
| `workflow` | yes | string | - | Generator chain: `pythia8`, `whizard_pythia6` or `whizard_pythia8` (see [Workflows](#workflows)). |
| `n_events` | yes | integer > 0 | - | Total number of events of the sample. |
| `events_per_job` | no | integer > 0 | `10000` | Events per job (chunk). The sample is split into `ceil(n_events / events_per_job)` chunks, at most 99999; the last chunk can be smaller. |
| `cards` | yes | mapping | - | Generator cards: card role -> [card reference](#card-references). The required roles depend on the workflow. |
| `simulation` | no | mapping | Delphes, IDEA card | Detector simulation: Delphes or full simulation (see [simulation](#simulation)). |
| `keep` | no | list | `[]` | Extra outputs to copy besides the EDM4HEP file (see [keep](#keep)). |
| `patches` | no | mapping | `{}` | Changes to cards without copying them: card role -> patch (see [patches](#patches)). |
| `channels` | no | list | - | Expands the sample into one sample per channel (see [channels](#channels)). |
| `seed_offset` | no | integer 1..8999 | from the name | Sets the random seeds (see [Seeds](#seeds)). |
| `same_events_as` | no | sample name | - | Takes the generated events of another sample of this config, to simulate them differently (see [same_events_as](#same_events_as)). |

**Merging.** For each sample, the built-in defaults, then `defaults`, then the sample's own
settings are merged. Mappings (`simulation`, `patches`, `cards`, and the patch of one card role)
are merged key by key, so a sample only needs to give the keys it changes. Lists (e.g. `keep`,
`channels`, a patch's `replace` list) and plain values replace the earlier value as a whole.
Two exceptions: a `simulation` with another `type` than the earlier one replaces it as a whole
(settings of one type mean nothing for another), and patches from `defaults` are skipped for
samples that do not have that card role (e.g. a Delphes card patch for a full simulation sample).
A patch in `defaults` that no sample uses at all is an error.

**Sample names** become directory and file names (`<output>/<name>/<name>_<chunk>.root`). Use
letters, digits and underscores. Names must be unique within a production (after channel
expansion).

### Workflows

| `workflow` | required `cards` roles | can `keep` |
|---|---|---|
| `pythia8` | `pythia8`: complete Pythia8 card | `logs` |
| `whizard_pythia6` | `whizard`: Whizard card with Pythia6 shower and hadronization (as the FCC-config `wzp6` cards) | `stdhep`, `hepmc`, `logs` |
| `whizard_pythia8` | `whizard`: Whizard card for the hard process only, without shower or hadronization; `pythia8`: Pythia8 card for LHE input | `lhe`, `logs` |

A workflow refuses cards of roles it does not use, and missing roles.

Requirements on the cards:

- Whizard cards must contain a `simulate (...)` command. With an explicit `integrate (...)`
  command, the integration runs once per sample and all jobs reuse it. Without one, every job
  integrates itself.
- In `whizard_pythia8`, the Pythia8 card must be set up to read LHE (see the cards in
  `cards/whizard_pythia8/`). `Beams:frameType = 4` and `Beams:LHEF` are set per job.

Set per job, so not needed in the cards (any value there is overridden):

| card | settings |
|---|---|
| Pythia8 | `Main:numberOfEvents`, `Random:setSeed = on`, `Random:seed` (and in `whizard_pythia8`: `Beams:frameType = 4`, `Beams:LHEF`) |
| Whizard | `seed` (at the top: Whizard only uses a seed set before `integrate`), `?check_grid_file = false` (to reuse the grids made with the integration seed), `n_events`, `$sample`, `sample_format` (+ `$extension_stdhep`) |
| Delphes card | `set RandomSeed` |
| ddsim steering file | `SIM.numberOfEvents`, `SIM.random.seed`, `SIM.meta.eventNumberOffset` (`chunk * events_per_job`, so event numbers are unique within the sample), and the neutrinos (PDG 12, 14, 16) are added to `SIM.physics.rejectPDGs` (see [fullsim](#fullsim)) |

### simulation

The detector simulation turns the generator output into the final EDM4HEP file. Its `type`
selects which other keys are accepted:

| `type` | what it does | keys |
|---|---|---|
| `delphes` (default) | Delphes fast simulation, any Delphes card | `card`, `output_config` |
| `fullsim` | Geant4 full simulation with ddsim, then the reconstruction of the detector | `detector`, `geometry`, `steering`, `reconstruction`, `reconstruction_args` |

All workflows work with both types. The workflows `pythia8` and `whizard_pythia8` end with a
Pythia8 card: Delphes runs it inside (`DelphesPythia8_EDM4HEP`), the full simulation runs it
standalone first (`pythiaRunner`, writing HepMC3). `whizard_pythia6` gives a STDHEP file, which
both read directly.

#### delphes

| key | type | default | meaning |
|---|---|---|---|
| `card` | card reference | `fccconfig@pre_summer2026:FCCee/Delphes/card_IDEA.tcl` | Delphes detector card. Any Delphes card works; IDEA is only the default. |
| `output_config` | card reference | `fccconfig@pre_summer2026:FCCee/Delphes/edm4hep_IDEA.tcl` | EDM4HEP output config: which Delphes output arrays become which EDM4HEP collections. It refers to the branch names of the card's `TreeWriter`, so it must match the card. |

For patches, the Delphes card has the role `delphes_card` and the output config the role
`delphes_output_config`.

Note: `card_IDEA.tcl` from `pre_summer2026` needs a patch with key4hep 2026-04-08 (see
[Known issues](tutorial.md#known-issues)).

#### fullsim

| key | type | default | meaning |
|---|---|---|---|
| `detector` | string | required | Detector: selects the reconstruction and the defaults below. Only `CLD` for now. |
| `geometry` | path | per detector | Main compact XML file of the detector geometry (DD4hep), used by ddsim and the reconstruction. Environment variables are expanded. Used in place, not copied: it includes other files. |
| `steering` | card reference | per detector | ddsim steering file (Python). Its card role, e.g. for patches, is `ddsim_steering`. |
| `reconstruction` | path | per detector | Directory with the reconstruction configuration. Environment variables are expanded; copied into the work directory of each job. |
| `reconstruction_args` | list of strings | `[]` | Extra options of the reconstruction script. |

The paths must be readable from the batch nodes (e.g. CVMFS, AFS or EOS). They are checked when
the production is prepared.

| `detector` | `geometry` | `steering` | `reconstruction` |
|---|---|---|---|
| `CLD` | `$K4GEO/FCCee/CLD/compact/CLD_o2_v07/CLD_o2_v07.xml` | `$CLDCONFIG/share/CLDConfig/cld_steer.py` | `$CLDCONFIG/share/CLDConfig` (runs `CLDReconstruction.py`) |

For `CLD`, `reconstruction_args` must contain the collision energy, `--cms <91|160|240|365>`,
which sets the beam spot size used in the vertexing. Other useful options are
`--enableLCFIJet` (LCFIPlus jet clustering and flavour tagging) and `--trackingOnly`. The code
sets `--inputFiles`, `--outputBasename`, `--compactFile` and the number of events itself.

Whizard lists some neutrinos twice in its event record, the first copy having the second as its
daughter, which ddsim refuses. Since neutrinos do not interact, the code adds them to
`SIM.physics.rejectPDGs` of every job: they are not given to Geant4, and stay in `MCParticles`.

Full simulation takes about 10 s per event for CLD (simulation plus reconstruction), so use
much smaller `events_per_job` than with Delphes (e.g. 1000).

### keep

By default, only the final EDM4HEP file of each job is copied to the output directory. Each
`keep` entry copies one more file per job to `<output>/<sample>/extra/<sample>_<chunk>.<extension>`:

| entry | available with | file |
|---|---|---|
| `stdhep` | workflow `whizard_pythia6` | Whizard's STDHEP output (the input of the simulation) |
| `hepmc` | workflow `whizard_pythia6` | HepMC output, which Whizard then also writes |
| `hepmc` | workflows `pythia8`, `whizard_pythia8` with simulation `fullsim` | HepMC3 output of the standalone Pythia8 run |
| `lhe` | workflow `whizard_pythia8` | LHE file after `fix_lhe`, as read by Pythia8 |
| `sim` | simulation `fullsim` | ddsim output: simulated hits, before reconstruction (large) |
| `logs` | all | tarball with the logs of all steps of the job |

Entries that the workflow and simulation of a sample do not support are refused.

### patches

A patch changes a card without copying it. The patches of one card are applied in the order
`replace`, `prepend`, `append`.

```yaml
patches:
  <card role>:                     # a role from 'cards', or of the simulation (delphes_card,
                                   # delphes_output_config, or ddsim_steering)
    replace:                       # list of replacements
      - old: <text>                # must occur exactly once in the card, or the production refuses to start
        new: <text>
    prepend: <line or list of lines>   # put at the top of the card
    append: <line or list of lines>    # put at the end of the card
```

- Each `replace` entry has `old` (the text to replace) and `new` (its replacement); this is
  exact text replacement (no regular expressions). Requiring exactly one match
  makes a patch fail loudly when a central card changes.
- In Pythia8 cards, later settings override earlier ones, so `append` can change any setting.
- Patches of the same card role from `defaults` and from a sample are merged by key: a sample's
  `replace` list replaces the default `replace` list of that role; it is not added to it.
- Patches in `defaults` apply to every sample that has that card role, even to a sample that
  uses another card for that role. If such a patch does not fit the other card, clear it in the
  sample, e.g. `patches: {delphes_card: {replace: []}}`. Samples without that role skip it.
- `python3 jftprod.py inspect <config> -s <sample> --cards <role>` shows the patched card.

### channels

```yaml
samples:
  p8_ee_nunuH_{channel}_ecm240:
    channels: [Hbb, Hcc, Hgg]
    cards:
      pythia8: cards/pythia8/p8_ee_nunuH_{channel}_ecm240.cmd
```

This gives one sample per channel. `{channel}` is replaced in the sample name and in every string
of its settings (card references, patches, ...). The name must contain `{channel}`. Other braces,
e.g. in Delphes (Tcl) or Whizard code inside patches, are left as they are. Other settings can only be
changed per channel by writing the samples separately.

### same_events_as

```yaml
samples:
  p8_ee_nunuH_{channel}_ecm240:              # Delphes (the default simulation)
    workflow: pythia8
    channels: [Hbb, Hcc]
    n_events: 100000
    events_per_job: 1000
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

The sample gets the same generated events as the sample it names, which must be in the same
config and must not use `same_events_as` itself. The events are generated again with the same
seeds (not copied), so the two samples can be run separately, in any order, or only one of
them. This is how one set of generated events goes through different detector simulations:
other Delphes cards, Delphes and full simulation, or other full simulation settings.

- **Taken from the other sample** (and refused in the sample itself, so that the events cannot
  differ by mistake): `workflow`, `cards`, the patches of the generator cards, `events_per_job`
  and the seeds (`seed_offset`). `events_per_job` must be the same because each chunk has its own
  seed: chunk `c` of both samples contains the same events.
- **Free:** `simulation` (with its card patches), `keep`, `n_events` (default: that of the other
  sample) and the sample name. With fewer events, the sample has the first events of the other one.
- Choose `events_per_job` for the slower simulation: full simulation needs about 1000 events per
  job (see [fullsim](#fullsim)), so the Delphes sample then also has jobs of 1000 events.
- With `channels`, `{channel}` is filled in `same_events_as` too.
- The detector simulation uses the same seed in both samples; this does not matter, since the
  simulations are different.
- The Whizard integration runs again for the sample too, with the same seed, which gives the same
  grids.
- `validation/compare_events.py` checks that two files have the same generated events (see
  `validation/README.md`); worth doing for a few chunks, since the jobs of the two samples run
  on different machines. Note that the full simulation boosts the generated particles by the
  beam crossing angle (CLD: 15 mrad, along x), and Delphes does not.

### Seeds

Each sample has a `seed_offset` between 1 and 8999. Unless given, it is derived from the sample
name (so renaming a sample changes its seeds). Then:

- chunk `c` uses seed `seed_offset * 100000 + c + 1` (generator and detector simulation);
- the Whizard integration uses `seed_offset * 100000`.

Seeds are reproducible, stay below Pythia8's maximum (900000000), and loading a config fails if
two samples have the same `seed_offset`. In that case set `seed_offset` explicitly for one of
them. Samples with [`same_events_as`](#same_events_as) are the exception: they take the seeds of
the other sample on purpose. Do not set `seed_offset` in `defaults` or in a sample with `channels`: all those samples
would get the same offset, which is refused.

## Card references

Wherever a card is expected (`cards`, `simulation.card`, `simulation.output_config`,
`simulation.steering`):

| form | example | meaning |
|---|---|---|
| relative path | `cards/pythia8/my_card.cmd` | file in this repository (relative to the repository root, not to the config) |
| absolute path | `/afs/cern.ch/user/u/user/card.cmd`, `~/card.cmd` | any file; `~` is expanded |
| environment variable | `$FCCCONFIG/Delphes/card_IDEA.tcl` | variables are expanded; undefined ones are an error |
| FCC-config | `fccconfig@<ref>:<path>` | file `<path>` in [HEP-FCC/FCC-config](https://github.com/HEP-FCC/FCC-config) at `<ref>` (branch, tag or full commit hash) |
| GitHub | `github:<org>/<repo>@<ref>:<path>` | the same for any public GitHub repository |

Remote cards are downloaded when the production is prepared (at `run` or `submit`, not in the
jobs), and cached in `~/.cache/fcc-jft-sample-production` (or `$JFT_CACHE`). A branch or tag is
resolved to its commit then, and the commit is recorded in `sample.json`. Use a full commit hash
to make sure a production can be repeated with exactly the same cards.

## condor

Settings for `jftprod.py submit`. All are optional.

| key | type | default | meaning |
|---|---|---|---|
| `flavour` | string | `workday` | `+JobFlavour` of the chunk jobs: maximum run time (`espresso` 20 min, `microcentury` 1 h, `longlunch` 2 h, `workday` 8 h, `tomorrow` 1 day, `testmatch` 3 days, `nextweek` 1 week) |
| `integration_flavour` | string | `workday` | `+JobFlavour` of the Whizard integration jobs |
| `max_retries` | integer >= 0 | `2` | how often DAGMan retries a failed job |
| `request_memory` | string | none | e.g. `"4 GB"`; HTCondor's default if not given |
| `accounting_group` | string | none | `+AccountingGroup`, e.g. `group_u_FCC.local_gen` |
| `extra` | mapping | `{}` | any other submit-file lines, written as `key = value` (e.g. `requirements: '(OpSysAndVer =?= "AlmaLinux9")'`) |

## Complete example

```yaml
production: nunuH_ecm240_v1
key4hep_release: "2026-04-08"
output: /eos/user/u/user/samples/nunuH_ecm240_v1

defaults:
  events_per_job: 10000
  simulation:
    card: fccconfig@pre_summer2026:FCCee/Delphes/card_IDEA.tcl
    output_config: fccconfig@pre_summer2026:FCCee/Delphes/edm4hep_IDEA.tcl
  patches:
    delphes_card:                              # phi-bin fix for card_IDEA.tcl (see Known issues)
      replace:
        - old: 'set PhiBins [expr {int($pi/$EtaPhiRes) * 2}]'
          new: |-
            set nphi [expr {int($pi/$EtaPhiRes)}]
                set PhiBins {}
                for {set i -$nphi} {$i <= $nphi} {incr i} { add PhiBins [expr {$i * $pi/$nphi}] }

condor:
  flavour: longlunch
  max_retries: 3

samples:
  wzp8_ee_nunuH_{channel}_ecm240:
    workflow: whizard_pythia8
    channels: [Hbb, Hcc, Hss, Huu, Hdd, Hgg, Htautau]
    n_events: 1000000
    keep: [logs]
    cards:
      whizard: cards/whizard/wz_ee_nunuH_ecm240.sin
      pythia8: cards/whizard_pythia8/wzp8_ee_nunuH_{channel}_ecm240.cmd

  wzp6_ee_nunuH_Hbb_ecm240:
    workflow: whizard_pythia6
    n_events: 500000
    events_per_job: 20000
    cards:
      whizard: fccconfig@pre_summer2026:FCCee/Generator/Whizard/v3.1.5/wzp6_ee_nunuH_Hbb_ecm240.sin

  p8_ee_nunuH_Hbb_ecm240:
    workflow: pythia8
    n_events: 100000
    events_per_job: 1000                       # small enough for the full simulation sharing these events
    seed_offset: 4242
    cards:
      pythia8: cards/pythia8/p8_ee_nunuH_Hbb_ecm240.cmd

  p8_ee_nunuH_Hbb_ecm240_trkCov:               # the same events, another Delphes card
    same_events_as: p8_ee_nunuH_Hbb_ecm240
    simulation:
      card: fccconfig@pre_summer2026:FCCee/Delphes/delphes_card_IDEAtrkCov.tcl
    patches:
      delphes_card: {replace: []}              # the default patch is for card_IDEA.tcl only

  p8_ee_nunuH_Hbb_ecm240_CLD:                  # the first 10000 of the same events, CLD full simulation
    same_events_as: p8_ee_nunuH_Hbb_ecm240
    n_events: 10000
    keep: [sim]
    simulation:                                # another type: the Delphes settings above are not used
      type: fullsim
      detector: CLD
      reconstruction_args: [--cms, "240"]
```
