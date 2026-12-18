# Production config reference

A production config is a YAML file (usually in `production-configs/`) that lists the samples to
produce. This page documents every key it accepts. For a guided introduction, see the
[tutorial](tutorial.md); for a complete example, see `production-configs/example_nunuH_ecm240.yaml`.

Unknown keys are refused at every level, so a typo stops the production with an error instead
of being ignored. To check a config without running anything, use
`python3 jftprod.py inspect <config>`.

<!-- MAINTENANCE: keep this page in sync with jftprod/config.py, jftprod/cards.py and the
     workflows (card_roles, keepable). tests/test_basics.py checks that every key is mentioned. -->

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
| `output` | no | string | Default output directory: a path (e.g. `/eos/user/...`) or an xrootd URL (`root://...`). `-o/--output` on the command line takes precedence. If neither is given, `run`, `submit` and `status` refuse to start. `status` and `submit --missing` need a path, not a URL. Besides the samples, it gets a `metadata/` folder with a copy of this config and the cards (see [Output metadata](tutorial.md#output-metadata)). |
| `defaults` | no | mapping | Sample settings applied to every sample (see [Sample settings](#sample-settings)). A sample's own settings take precedence. |
| `condor` | no | mapping | HTCondor settings (see [condor](#condor)). |
| `samples` | yes | mapping | Sample name → sample settings. At least one sample. |

## Sample settings

These keys can be used per sample, and (all of them) in `defaults`.

| key | required | type | default | meaning |
|---|---|---|---|---|
| `workflow` | yes | string | — | Generator chain: `pythia8`, `whizard_pythia6` or `whizard_pythia8` (see [Workflows](#workflows)). |
| `n_events` | yes | integer > 0 | — | Total number of events of the sample. |
| `events_per_job` | no | integer > 0 | `10000` | Events per job (chunk). The sample is split into `ceil(n_events / events_per_job)` chunks, at most 99999; the last chunk can be smaller. |
| `cards` | yes | mapping | — | Generator cards: card role → [card reference](#card-references). The required roles depend on the workflow. |
| `simulation` | no | mapping | IDEA Delphes | Detector simulation (see [simulation](#simulation)). |
| `keep` | no | list | `[]` | Extra outputs to copy besides the EDM4HEP file (see [keep](#keep)). |
| `patches` | no | mapping | `{}` | Changes to cards without copying them: card role → patch (see [patches](#patches)). |
| `channels` | no | list | — | Expands the sample into one sample per channel (see [channels](#channels)). |
| `seed_offset` | no | integer 1..8999 | from the name | Sets the random seeds (see [Seeds](#seeds)). |

**Merging.** For each sample, the built-in defaults, then `defaults`, then the sample's own
settings are merged. Mappings (`simulation`, `patches`, `cards`, and the patch of one card role)
are merged key by key, so a sample only needs to give the keys it changes. Lists (e.g. `keep`,
`channels`, a patch's `replace` list) and plain values replace the earlier value as a whole.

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

### simulation

| key | type | default | meaning |
|---|---|---|---|
| `type` | string | `delphes` | Simulation type. Only `delphes` exists for now. |
| `card` | card reference | `fccconfig@pre_summer2026:FCCee/Delphes/card_IDEA.tcl` | Delphes detector card. Any Delphes card works; IDEA is only the default. |
| `output_config` | card reference | `fccconfig@pre_summer2026:FCCee/Delphes/edm4hep_IDEA.tcl` | EDM4HEP output config: which Delphes output arrays become which EDM4HEP collections. It refers to the branch names of the card's `TreeWriter`, so it must match the card. |

For patches, the Delphes card has the role `delphes_card` and the output config the role
`delphes_output_config`.

Note: `card_IDEA.tcl` from `pre_summer2026` needs a patch with key4hep 2026-04-08 (see
[Known issues](tutorial.md#known-issues)).

### keep

By default, only the final EDM4HEP file of each job is copied to the output directory. Each
`keep` entry copies one more file per job to `<output>/<sample>/extra/<sample>_<chunk>.<extension>`:

| entry | workflows | file |
|---|---|---|
| `stdhep` | `whizard_pythia6` | Whizard's STDHEP output (the Delphes input) |
| `hepmc` | `whizard_pythia6` | HepMC output, which Whizard then also writes |
| `lhe` | `whizard_pythia8` | LHE file after `fix_lhe`, as read by Pythia8 |
| `logs` | all | tarball with the logs of all steps of the job |

Entries the workflow does not support are refused.

### patches

A patch changes a card without copying it. The patches of one card are applied in the order
`replace`, `prepend`, `append`.

```yaml
patches:
  <card role>:                     # a role from 'cards', or delphes_card / delphes_output_config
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
- Patches in `defaults` apply to every sample, even to a sample that uses another card for that
  role. If such a patch does not fit the other card, clear it in the sample, e.g.
  `patches: {delphes_card: {replace: []}}`.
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

### Seeds

Each sample has a `seed_offset` between 1 and 8999. Unless given, it is derived from the sample
name (so renaming a sample changes its seeds). Then:

- chunk `c` uses seed `seed_offset * 100000 + c + 1` (generator and Delphes);
- the Whizard integration uses `seed_offset * 100000`.

Seeds are reproducible, stay below Pythia8's maximum (900000000), and loading a config fails if
two samples have the same `seed_offset`. In that case set `seed_offset` explicitly for one of
them. Do not set `seed_offset` in `defaults` or in a sample with `channels`: all those samples
would get the same offset, which is refused.

## Card references

Wherever a card is expected (`cards`, `simulation.card`, `simulation.output_config`):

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
| `max_retries` | integer ≥ 0 | `2` | how often DAGMan retries a failed job |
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

  p8_ee_nunuH_Hbb_ecm240_trkCov:               # same physics, another Delphes card
    workflow: pythia8
    n_events: 100000
    seed_offset: 4242
    cards:
      pythia8: cards/pythia8/p8_ee_nunuH_Hbb_ecm240.cmd
    simulation:
      card: fccconfig@pre_summer2026:FCCee/Delphes/delphes_card_IDEAtrkCov.tcl
    patches:
      delphes_card: {replace: []}              # the default patch is for card_IDEA.tcl only
```
