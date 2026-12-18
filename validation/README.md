# Validation

Scripts to check produced samples: quick physics checks, an overview of files and entries, and
an export for the event display. Run them after `source setup.sh`, from the repository root.

| script | input |
|---|---|
| `validate_edm4hep.py` | EDM4HEP files (the output of this repository) |
| `validate_hepmc.py` | HepMC3 files |
| `characterize_samples.py` | directories of `<sample>_<chunk>.root` files (EDM4HEP or ntuples) |
| `compare_events.py` | two EDM4HEP files that should have the same generated events |
| `export_phoenix.py` | one EDM4HEP file from CLD full simulation |

## validate_edm4hep.py

Prints one line per file, from the generator particles and the reconstructed objects:

```bash
python3 validation/validate_edm4hep.py <output>/*/*_0.root            # chunk 0 of every sample
python3 validation/validate_edm4hep.py <output>/wzp8_*/*.root -n 1000  # first 1000 events per file (faster)
```

```
wzp8_ee_nunuH_Hbb_ecm240_0.root  N=10000 H-decay-ok=10000 | E rms 0.281 GeV (1.000 in core) | vtx 9.6um 25nm 0.64mm |
  nch 25.56 K+- 3.076 K0S 1.456 p 1.096 Lam 0.363 gam 27.86 | reco 53.6 jets 2.13 | stable [11, 12, 13, ...]
```

| quantity | meaning | what to look for |
|---|---|---|
| `H-decay-ok` | events where the Higgs decays to the channel in the file name (`_Hbb_`, `_Hcc_`, ...) | equal to `N` |
| `E rms`, `in core` | spread of the total final-state energy around `--ecm` (default 240 GeV), and the fraction of events within 2 GeV of it | the beam energy spread (0.165% per beam: about 0.28 GeV at 240 GeV) |
| `vtx` | spread of the primary vertex in x, y, z | the vertex smearing of the cards (9.7 um, 25.5 nm, 0.64 mm) |
| `nch`, `K+-`, `K0S`, `p`, `Lam`, `gam` | mean multiplicities per event | similar between workflows, up to known generator differences |
| `reco`, `jets` | mean numbers of reconstructed particles and jets | not near zero (an empty reco record means a broken Delphes card or output config); `jets` is 0 for full simulation without jet clustering |
| `stable` | PDG IDs of the final-state particles | K0S, Lambda etc. absent (they decay); pi, K, K0L, n, p present |

Main use: compare workflows or cards on the same process, and check a new setup before a full production.

Notes:

- The Higgs-decay check needs the channel in the file name; otherwise it shows `?`.
- Collection names default to those of the IDEA output config. For other output configs, use
  `--mc`, `--reco` and `--jets`; reco collections that are missing are shown as `-`.
- For CLD full simulation: `--mc MCParticles --reco PandoraPFOs --jets RefinedVertexJets` (the
  jets are only filled with `--enableLCFIJet` in `reconstruction_args`).

## validate_hepmc.py

The same checks as `validate_edm4hep.py` (without reco) on HepMC3 files, e.g. files kept with
`keep: [hepmc]` in the `whizard_pythia6` workflow, or from generator tests outside this
repository:

```bash
python3 validation/validate_hepmc.py <output>/wzp6_ee_nunuH_Hbb_ecm240/extra/*.hepmc
```

## characterize_samples.py

Tables of files and entries per sample. File names are split into `<sample>_<chunk>.root`:

```bash
python3 validation/characterize_samples.py <output>/wzp8_ee_nunuH_Hbb_ecm240 <output>/p8_ee_nunuH_Hbb_ecm240 -t events
python3 validation/characterize_samples.py <ntuple directory> --branches --no-per-file
```

- Directories are read one level deep, not recursively: give one directory per sample.
- `-t events`: the EDM4HEP event tree. Without `-t`, the first tree in each file is used.
- `--branches`: also list the branches, and check that all files have the same ones.
- `--no-per-file`: skip the table with one line per file (useful for many chunks).
- `-j N`: number of files read in parallel (default 8).

It shows gaps in the chunk numbers, entries per file and per sample, and unreadable files.
It does not know how many chunks a sample should have, so missing chunks after the last one go unnoticed.
To check against what a production should contain, use `python3 jftprod.py status <config> -o <output> --check`.

## compare_events.py

Checks that two EDM4HEP files have the same generated events, event by event, e.g. the same
chunk of two samples with `same_events_as` (see docs/production-config.md):

```bash
python3 validation/compare_events.py <output>/p8_ee_nunuH_Hbb_ecm240/p8_ee_nunuH_Hbb_ecm240_0.root \
                                     <output>/p8_ee_nunuH_Hbb_ecm240_CLD/p8_ee_nunuH_Hbb_ecm240_CLD_0.root
```

```
same generated events: 1000 of 1000 compared
```

- It compares the generator final-state particles: an event is the same if it has the same
  particles (PDG IDs) and at least 90% of them have the same momentum (py, pz, within 1e-3).
  Not all of them need to: the full simulation (Geant4) decays particles that fly (K0S, Lambda,
  B, ...) itself, with the decay products of the generator, which can change their momenta a
  little. In tests, 98-100% of the particles matched for the same events, and at most 4% for
  different events.
- px and E are not compared: the full simulation boosts the generated events by the beam
  crossing angle (along x), Delphes does not.
- Works for Delphes and full simulation files: the MC collection is `MCParticles` if the file
  has it, else `Particle` (IDEA output config); give another with `--mc`.
- If the files have different numbers of events, the first events are compared. `-n N` compares
  at most N events. The exit code is 1 if any event differs, and the differing events are listed.

## export_phoenix.py

Exports a few events of a CLD full-simulation file for the Phoenix event display in a web browser:

```bash
python3 validation/export_phoenix.py <output>/p8_ee_nunuH_Hbb_ecm240/p8_ee_nunuH_Hbb_ecm240_0.root -n 5 -o events.edm4hep.json
```

To view the events:

1. Copy the output file to your computer and keep its name. Phoenix only accepts names of the
   form `<name without dots>.edm4hep.json`; the script warns if the name is different.
2. Open https://fccsw.web.cern.ch/fccsw/phoenix/ and click 'Show' on the CLD card (default
   geometry: o2_v07).
3. In the menu bar at the bottom: 'Import and export options' -> 'Load .edm4hep.json'.

Phoenix shows the tracks, calorimeter clusters and primary vertex, but not reconstructed particles
or MC particles. Only a few collections are exported (about 1 MB per event instead of 25 MB).
